// sa-earth runtime plugin (stub).
//
// Loaded into the game by an ASI loader. For now it only proves the toolchain: it
// writes a log line when it is loaded and another when the game has initialised.
// Later it will read a map's runtime JSON (backdrop, boundary rules, mission deck).

#include <plugin.h>

#include <CGame.h>
#include <CMenuManager.h>

#include <windows.h>

#include <audiopolicy.h>
#include <mmdeviceapi.h>

#include <cstdio>
#include <string>
#include <thread>

namespace {

const char kLogName[] = "saearth-runtime.log";
const char kVersion[] = "0.0.1";

// The log sits next to the game executable, which for us is always the work copy.
std::string LogPath() {
    char buffer[MAX_PATH] = {};
    const DWORD length = GetModuleFileNameA(nullptr, buffer, MAX_PATH);
    std::string path(buffer, length);
    const std::size_t slash = path.find_last_of("\\/");
    path = (slash == std::string::npos) ? std::string() : path.substr(0, slash + 1);
    return path + kLogName;
}

void Log(const char* message, bool truncate = false) {
    std::FILE* file = nullptr;
    if (fopen_s(&file, LogPath().c_str(), truncate ? "w" : "a") != 0 || file == nullptr) {
        return;
    }
    std::fprintf(file, "[saearth] %s\n", message);
    std::fclose(file);
}

// Crash diagnostics: log where the game faulted, so a crash during a spike points at
// a function instead of just closing the window. First-chance handler, log only.
volatile LONG g_faultsLogged = 0;
const LONG kMaxFaultsLogged = 8;

LONG CALLBACK OnException(EXCEPTION_POINTERS* info) {
    const EXCEPTION_RECORD* record = info->ExceptionRecord;
    const DWORD code = record->ExceptionCode;
    const bool fatal = code == EXCEPTION_ACCESS_VIOLATION || code == EXCEPTION_STACK_OVERFLOW ||
                       code == EXCEPTION_ILLEGAL_INSTRUCTION ||
                       code == EXCEPTION_INT_DIVIDE_BY_ZERO || code == EXCEPTION_PRIV_INSTRUCTION;
    if (!fatal || InterlockedIncrement(&g_faultsLogged) > kMaxFaultsLogged) {
        return EXCEPTION_CONTINUE_SEARCH;
    }
    char module[MAX_PATH] = "?";
    DWORD_PTR base = 0;
    MEMORY_BASIC_INFORMATION memory = {};
    if (VirtualQuery(record->ExceptionAddress, &memory, sizeof(memory)) != 0 &&
        memory.AllocationBase != nullptr) {
        base = reinterpret_cast<DWORD_PTR>(memory.AllocationBase);
        GetModuleFileNameA(static_cast<HMODULE>(memory.AllocationBase), module, MAX_PATH);
    }
    const CONTEXT* c = info->ContextRecord;
    char line[1024];
    std::snprintf(
        line, sizeof(line),
        "FAULT code=%08lX addr=%p module=%s base=%08lX %s target=%08lX | eax=%08lX ebx=%08lX "
        "ecx=%08lX edx=%08lX esi=%08lX edi=%08lX ebp=%08lX esp=%08lX",
        code, record->ExceptionAddress, module, static_cast<unsigned long>(base),
        record->NumberParameters >= 2 ? (record->ExceptionInformation[0] ? "write" : "read") : "",
        record->NumberParameters >= 2 ? static_cast<unsigned long>(record->ExceptionInformation[1])
                                      : 0UL,
        c->Eax, c->Ebx, c->Ecx, c->Edx, c->Esi, c->Edi, c->Ebp, c->Esp);
    Log(line);

    // Raw stack words that look like code addresses in the game exe: a rough call trail.
    std::string trail = "STACK";
    const DWORD* stack = reinterpret_cast<const DWORD*>(c->Esp);
    int found = 0;
    for (int i = 0; i < 256 && found < 16; ++i) {
        if (IsBadReadPtr(stack + i, sizeof(DWORD))) {
            break;
        }
        const DWORD value = stack[i];
        if (value >= 0x00401000 && value < 0x00857000) {
            char item[16];
            std::snprintf(item, sizeof(item), " %08lX", value);
            trail += item;
            ++found;
        }
    }
    Log(trail.c_str());
    return EXCEPTION_CONTINUE_SEARCH;
}

// Test mode: if a file named saearth-autostart sits next to the game executable, start
// a new game as soon as the main menu is reached, with no input. This lets spikes and
// the later smoke test run unattended. The game state numbers are the exe's own:
// 7 is the front-end menu, 9 is in game.
const char kAutostartFile[] = "saearth-autostart";
const int kStateFrontEnd = 7;
// The exe's "our window is in the foreground" flag (1.0 US). The main loop idles
// while it is 0, and an unattended launch never gets focus from Windows.
int& gForegroundApp = *reinterpret_cast<int*>(0x8D621C);

bool AutostartRequested() {
    std::string path = LogPath();
    path.resize(path.size() - (sizeof(kLogName) - 1));
    return GetFileAttributesA((path + kAutostartFile).c_str()) != INVALID_FILE_ATTRIBUTES;
}

// The exe shows a "Device Selection" dialog before creating its window when more than
// one adapter or display mode qualifies. Test mode accepts whatever is preselected.
BOOL CALLBACK AcceptDeviceDialog(HWND window, LPARAM) {
    DWORD process = 0;
    GetWindowThreadProcessId(window, &process);
    char title[64] = {};
    GetWindowTextA(window, title, sizeof(title));
    if (process == GetCurrentProcessId() && std::string(title) == "Device Selection") {
        PostMessageA(window, WM_COMMAND, IDOK, 0);
    }
    return TRUE;
}

// Mute or unmute this process in the Windows volume mixer. Test mode runs silent so
// unattended launches make no noise. Windows remembers the setting per executable,
// so a normal launch sets it back to audible. Returns false until the audio session
// can be reached.
bool SetProcessMuted(bool muted) {
    bool done = false;
    const HRESULT init = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    IMMDeviceEnumerator* devices = nullptr;
    IMMDevice* device = nullptr;
    IAudioSessionManager* sessions = nullptr;
    ISimpleAudioVolume* volume = nullptr;
    if (SUCCEEDED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                   __uuidof(IMMDeviceEnumerator),
                                   reinterpret_cast<void**>(&devices))) &&
        SUCCEEDED(devices->GetDefaultAudioEndpoint(eRender, eConsole, &device)) &&
        SUCCEEDED(device->Activate(__uuidof(IAudioSessionManager), CLSCTX_ALL, nullptr,
                                   reinterpret_cast<void**>(&sessions))) &&
        SUCCEEDED(sessions->GetSimpleAudioVolume(nullptr, FALSE, &volume))) {
        done = SUCCEEDED(volume->SetMute(muted ? TRUE : FALSE, nullptr));
    }
    if (volume) volume->Release();
    if (sessions) sessions->Release();
    if (device) device->Release();
    if (devices) devices->Release();
    if (SUCCEEDED(init)) CoUninitialize();
    return done;
}

void WatchGameState() {
    const bool autostart = AutostartRequested();
    Log(autostart ? "autostart requested" : "autostart off");
    Log(SetProcessMuted(autostart) ? (autostart ? "audio muted" : "audio on")
                                   : "could not set the audio mute state");
    int last = -1;
    for (;;) {
        const int state = gGameState;
        if (state != last) {
            char line[64];
            std::snprintf(line, sizeof(line), "game state %d", state);
            Log(line);
            last = state;
        }
        if (autostart) {
            gForegroundApp = 1;
            if (state == 0) {
                EnumWindows(AcceptDeviceDialog, 0);
            }
        }
        if (autostart && state == kStateFrontEnd) {
            FrontEndMenuManager.m_bMenuActive = false;
        }
        Sleep(50);
    }
}

class Runtime {
public:
    Runtime() {
        Log((std::string("plugin loaded, version ") + kVersion).c_str(), true);
        AddVectoredExceptionHandler(1, OnException);
        std::thread(WatchGameState).detach();
        plugin::Events::initGameEvent += [] { Log("game initialised"); };
    }
} runtime;

}  // namespace
