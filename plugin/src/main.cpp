// sa-earth runtime plugin (stub).
//
// Loaded into the game by an ASI loader. For now it only proves the toolchain: it
// writes a log line when it is loaded and another when the game has initialised.
// Later it will read a map's runtime JSON (backdrop, boundary rules, mission deck).

#include <plugin.h>

#include <CCamera.h>
#include <CClock.h>
#include <CCutsceneMgr.h>
#include <CGame.h>
#include <CMenuManager.h>
#include <CModelInfo.h>
#include <CPools.h>
#include <CVehicle.h>
#include <CScene.h>
#include <CTheScripts.h>
#include <CTimer.h>
#include <extensions/ScriptCommands.h>

#include <windows.h>

#include <audiopolicy.h>
#include <d3d9.h>
#include <mmdeviceapi.h>

#include <cmath>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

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
            if (state == 9) {
                // Leaving the menu by flag leaves the game in "user pause", which
                // freezes the camera and blanks the screen.
                CTimer::m_UserPause = false;
            }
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

// Test mode, part two: a shot list. If saearth-shots.txt sits next to the game
// executable (and autostart is on), then once in game the plugin skips the opening
// cutscene, and for each line "name x y z lookx looky lookz [wait_ms]" puts a fixed
// camera at x y z looking at the other point, waits for the scene to settle (and at
// least wait_ms of game time) and saves saearth-shots\<name>.bmp. Each picture's log
// line gives the game timer, the two car light phases and the cars near the look
// point (moving, stopped, and stopped by a traffic light). It logs "shots done" at
// the end.
const char kShotsFile[] = "saearth-shots.txt";
const char kShotsFolder[] = "saearth-shots";
const int kSettleFrames = 240;
const int kWarmUpFrames = 200;

// Script command ids (the exe's own opcodes).
enum : int {
    kSetCharCoordinates = 0x00A1,
    kSetTimeOfDay = 0x00C0,
    kSetFixedCameraPosition = 0x015F,
    kPointCameraAtPoint = 0x0160,
    kDoFade = 0x016A,
    kSetPlayerControl = 0x01B4,
    kForceWeatherNow = 0x01B6,
    kSwitchWidescreen = 0x02A3,
    kRestoreCameraJumpcut = 0x02EB,
    kLoadScene = 0x03CB,
    kFreezeCharPosition = 0x04D7,
    kDisplayRadar = 0x0581,
    kDisplayHud = 0x0826,
};

struct Shot {
    std::string name;
    float x, y, z, lookX, lookY, lookZ;
    unsigned waitMs = 0;  // at least this much game time between setup and picture
    // A probe drops the player at x y z, unfrozen, with the normal follow camera, and
    // logs where the player ended up: a test of collision.
    bool probe = false;
};

std::string GameFolder() {
    std::string path = LogPath();
    path.resize(path.size() - (sizeof(kLogName) - 1));
    return path;
}

// Save the Direct3D back buffer as a half-size 24-bit BMP. The exe's own screenshot
// function returns black under translation layers such as DXVK, so read the render
// target into system memory ourselves.
bool SaveBackBuffer(const std::string& path) {
    IDirect3DDevice9* device = static_cast<IDirect3DDevice9*>(RwD3D9GetCurrentD3DDevice());
    if (device == nullptr) {
        return false;
    }
    IDirect3DSurface9* target = nullptr;
    IDirect3DSurface9* copy = nullptr;
    bool saved = false;
    D3DSURFACE_DESC desc = {};
    D3DLOCKED_RECT locked = {};
    // The front buffer is what was last presented. It is always 32-bit ARGB and the
    // size of the screen, whatever the back buffer format is (reading a 10-bit back
    // buffer through GetRenderTargetData came back black under DXVK).
    D3DDISPLAYMODE mode = {};
    if (SUCCEEDED(device->GetDisplayMode(0, &mode)) &&
        SUCCEEDED(device->CreateOffscreenPlainSurface(mode.Width, mode.Height, D3DFMT_A8R8G8B8,
                                                      D3DPOOL_SYSTEMMEM, &copy, nullptr)) &&
        SUCCEEDED(device->GetFrontBufferData(0, copy)) && SUCCEEDED(copy->GetDesc(&desc)) &&
        SUCCEEDED(copy->LockRect(&locked, nullptr, D3DLOCK_READONLY))) {
        const int width = static_cast<int>(desc.Width / 2);
        const int height = static_cast<int>(desc.Height / 2);
        const int stride = (width * 3 + 3) & ~3;
        std::vector<unsigned char> pixels(static_cast<std::size_t>(stride) * height);
        const bool tenBit = desc.Format == D3DFMT_A2R10G10B10;
        const bool tenBitBgr = desc.Format == D3DFMT_A2B10G10R10;
        for (int y = 0; y < height; ++y) {
            const DWORD* row = reinterpret_cast<const DWORD*>(
                static_cast<const unsigned char*>(locked.pBits) + locked.Pitch * (y * 2));
            unsigned char* out = &pixels[static_cast<std::size_t>(stride) * (height - 1 - y)];
            for (int x = 0; x < width; ++x) {
                const DWORD value = row[x * 2];
                unsigned char r, g, b;
                if (tenBit) {
                    r = static_cast<unsigned char>((value >> 22) & 0xFF);
                    g = static_cast<unsigned char>((value >> 12) & 0xFF);
                    b = static_cast<unsigned char>((value >> 2) & 0xFF);
                } else if (tenBitBgr) {
                    b = static_cast<unsigned char>((value >> 22) & 0xFF);
                    g = static_cast<unsigned char>((value >> 12) & 0xFF);
                    r = static_cast<unsigned char>((value >> 2) & 0xFF);
                } else {  // X8R8G8B8 / A8R8G8B8
                    r = static_cast<unsigned char>((value >> 16) & 0xFF);
                    g = static_cast<unsigned char>((value >> 8) & 0xFF);
                    b = static_cast<unsigned char>(value & 0xFF);
                }
                out[x * 3 + 0] = b;
                out[x * 3 + 1] = g;
                out[x * 3 + 2] = r;
            }
        }
        copy->UnlockRect();
        BITMAPFILEHEADER file = {};
        BITMAPINFOHEADER info = {};
        file.bfType = 0x4D42;
        file.bfOffBits = sizeof(file) + sizeof(info);
        file.bfSize = file.bfOffBits + static_cast<DWORD>(pixels.size());
        info.biSize = sizeof(info);
        info.biWidth = width;
        info.biHeight = height;
        info.biPlanes = 1;
        info.biBitCount = 24;
        info.biSizeImage = static_cast<DWORD>(pixels.size());
        std::FILE* out = nullptr;
        if (fopen_s(&out, path.c_str(), "wb") == 0 && out != nullptr) {
            std::fwrite(&file, sizeof(file), 1, out);
            std::fwrite(&info, sizeof(info), 1, out);
            std::fwrite(pixels.data(), 1, pixels.size(), out);
            std::fclose(out);
            saved = true;
        }
    }
    if (copy) copy->Release();
    if (target) target->Release();
    return saved;
}

// How full the fixed-size pools are. The collision model pool is the one a generated
// map runs out of first on the stock map.
// The list-node pools are not exported by plugin-sdk, so read them through the exe's
// own pool pointers (1.0 US). Every pool starts with: objects, flag bytes, size.
struct RawPool {
    void* objects;
    unsigned char* flags;
    int size;
};

void RawPoolUse(unsigned address, unsigned& used, int& size) {
    const RawPool* pool = *reinterpret_cast<RawPool**>(address);
    used = 0;
    size = 0;
    if (pool == nullptr || pool->flags == nullptr) {
        return;
    }
    size = pool->size;
    for (int i = 0; i < pool->size; ++i) {
        if ((pool->flags[i] & 0x80) == 0) {  // top bit set means the slot is free
            ++used;
        }
    }
}

void LogPools(const char* when) {
    unsigned singleUsed, doubleUsed, entryUsed;
    int singleSize, doubleSize, entrySize;
    RawPoolUse(0xB74484, singleUsed, singleSize);
    RawPoolUse(0xB74488, doubleUsed, doubleSize);
    RawPoolUse(0xB7448C, entryUsed, entrySize);
    char line[512];
    std::snprintf(
        line, sizeof(line),
        "pools %s: colmodel %u/%d building %u/%d dummy %u/%d object %u/%d ped %u/%d "
        "vehicle %u/%d ptrsingle %u/%d ptrdouble %u/%d entryinfo %u/%d",
        when, CPools::ms_pColModelPool->GetNoOfUsedSpaces(), CPools::ms_pColModelPool->m_nSize,
        CPools::ms_pBuildingPool->GetNoOfUsedSpaces(), CPools::ms_pBuildingPool->m_nSize,
        CPools::ms_pDummyPool->GetNoOfUsedSpaces(), CPools::ms_pDummyPool->m_nSize,
        CPools::ms_pObjectPool->GetNoOfUsedSpaces(), CPools::ms_pObjectPool->m_nSize,
        CPools::ms_pPedPool->GetNoOfUsedSpaces(), CPools::ms_pPedPool->m_nSize,
        CPools::ms_pVehiclePool->GetNoOfUsedSpaces(), CPools::ms_pVehiclePool->m_nSize,
        singleUsed, singleSize, doubleUsed, doubleSize, entryUsed, entrySize);
    Log(line);
}

// Which dynamic objects exist and what models they use.
void LogObjects(const char* when) {
    std::string line = std::string("objects ") + when + ":";
    auto* pool = CPools::ms_pObjectPool;
    int listed = 0;
    for (int i = 0; i < pool->m_nSize && listed < 40; ++i) {
        if (pool->m_byteMap[i].bEmpty) {
            continue;
        }
        CObject* object = pool->GetAt(i);
        if (object == nullptr) {
            continue;
        }
        const CVector position = object->GetPosition();
        char item[80];
        std::snprintf(item, sizeof(item), " [model %d at %.0f,%.0f,%.0f]", object->m_nModelIndex,
                      position.x, position.y, position.z);
        line += item;
        ++listed;
    }
    Log(line.c_str());
}

class ShotRunner {
public:
    void Load() {
        std::ifstream file(GameFolder() + kShotsFile);
        std::string line;
        while (std::getline(file, line)) {
            std::istringstream fields(line);
            Shot shot;
            std::string first;
            if (!(fields >> first) || first[0] == '#') {
                continue;
            }
            if (first == "probe") {
                shot.probe = true;
                shot.lookX = shot.lookY = shot.lookZ = 0.0f;
                if (fields >> shot.name >> shot.x >> shot.y >> shot.z) {
                    shots_.push_back(shot);
                }
                continue;
            }
            shot.name = first;
            if (fields >> shot.x >> shot.y >> shot.z >> shot.lookX >> shot.lookY >> shot.lookZ) {
                unsigned wait = 0;
                if (fields >> wait) {
                    shot.waitMs = wait;
                }
                shots_.push_back(shot);
            }
        }
        if (!shots_.empty()) {
            CreateDirectoryA((GameFolder() + kShotsFolder).c_str(), nullptr);
            char line2[64];
            std::snprintf(line2, sizeof(line2), "shot list: %zu shots", shots_.size());
            Log(line2);
        }
    }

    void OnGameInit() {
        frame_ = 0;
        next_ = 0;
        prepared_ = false;
        capture_ = false;
        done_ = false;
        scriptsParked_ = false;
    }

    // Once per game frame.
    void OnProcess() {
        if (shots_.empty() || done_) {
            return;
        }
        ++frame_;
        const unsigned objects = CPools::ms_pObjectPool->GetNoOfUsedSpaces();
        if (objects != lastObjects_) {
            lastObjects_ = objects;
            char when[32];
            std::snprintf(when, sizeof(when), "frame %u", frame_);
            LogObjects(when);
        }
        if (frame_ % 300 == 1) {
            char line[96];
            std::snprintf(line, sizeof(line), "shots: frame %u cutscene=%d processing=%d player=%d",
                          frame_, CCutsceneMgr::ms_running ? 1 : 0,
                          CCutsceneMgr::ms_cutsceneProcessing ? 1 : 0,
                          FindPlayerPed() != nullptr ? 1 : 0);
            Log(line);
        }
        if (CCutsceneMgr::ms_running) {
            if (frame_ % 30 == 0) {
                CCutsceneMgr::SkipCutscene();
            }
            settle_ = frame_ + kWarmUpFrames;
            return;
        }
        if (frame_ < kWarmUpFrames || frame_ < settle_ || capture_) {
            return;
        }
        CPed* player = FindPlayerPed();
        if (player == nullptr) {
            return;
        }
        if (next_ >= shots_.size()) {
            LogPools("after shots");
            Log("shots done");
            done_ = true;
            return;
        }
        if (!scriptsParked_) {
            // The stock script starts the story's opening mission, which owns the camera
            // and keeps the screen black. Park every running script thread so the world
            // is left alone. Test mode only; a generated map ships its own script.
            int parked = 0;
            while (CRunningScript* script = CTheScripts::pActiveScripts) {
                script->RemoveScriptFromList(&CTheScripts::pActiveScripts);
                script->AddScriptToList(&CTheScripts::pIdleScripts);
                ++parked;
            }
            char line[64];
            std::snprintf(line, sizeof(line), "shots: parked %d script threads", parked);
            Log(line);
            scriptsParked_ = true;
        }
        const Shot& shot = shots_[next_];
        if (!prepared_) {
            const int handle = CPools::GetPedRef(player);
            plugin::Command<kSetPlayerControl>(0, false);
            plugin::Command<kDisplayHud>(false);
            plugin::Command<kDisplayRadar>(false);
            plugin::Command<kSwitchWidescreen>(false);
            plugin::Command<kSetTimeOfDay>(12, 0);
            plugin::Command<kForceWeatherNow>(1);
            if (shot.probe) {
                plugin::Command<kFreezeCharPosition>(handle, false);
                plugin::Command<kSetCharCoordinates>(handle, shot.x, shot.y, shot.z);
                plugin::Command<kLoadScene>(shot.x, shot.y, shot.z);
                plugin::Command<kRestoreCameraJumpcut>();
            } else {
                plugin::Command<kFreezeCharPosition>(handle, true);
                plugin::Command<kSetCharCoordinates>(handle, shot.x, shot.y, shot.z - 3.0f);
                plugin::Command<kLoadScene>(shot.x, shot.y, shot.z);
                plugin::Command<kSetFixedCameraPosition>(shot.x, shot.y, shot.z, 0.0f, 0.0f,
                                                         0.0f);
                plugin::Command<kPointCameraAtPoint>(shot.lookX, shot.lookY, shot.lookZ, 2);
            }
            plugin::Command<kDoFade>(0, 1);
            prepared_ = true;
            settle_ = frame_ + kSettleFrames;
            waitUntil_ = CTimer::m_snTimeInMilliseconds + shot.waitMs;
            return;
        }
        if (CTimer::m_snTimeInMilliseconds < waitUntil_) {
            return;
        }
        // The opening mission likes to fade the screen out; undo that for the picture.
        plugin::Command<kDoFade>(0, 1);
        TheCamera.m_fFadeAlpha = 0.0f;
        capture_ = true;
    }

    // While the frame is being drawn, after the 3D scene.
    void OnDraw(const char* hook) {
        if (!sawDraw_) {
            sawDraw_ = true;
            Log((std::string("shots: first draw callback from ") + hook).c_str());
        }
        if (!capture_) {
            return;
        }
        const Shot& shot = shots_[next_];
        const std::string path = GameFolder() + kShotsFolder + "\\" + shot.name + ".bmp";
        const bool saved = SaveBackBuffer(path);
        {
            const CVector cam = TheCamera.GetPosition();
            const CPed* ped = FindPlayerPed();
            const CVector pos = ped ? ped->GetPosition() : CVector(0.0f, 0.0f, 0.0f);
            char state[280];
            std::snprintf(state, sizeof(state),
                          "  %s fps=%.0f clock=%02d:%02d camera=(%.1f, %.1f, %.1f) "
                          "player=(%.2f, %.2f, %.2f) building=%d dummy=%d object=%d",
                          shot.probe ? "probe" : "state", CTimer::game_FPS,
                          CClock::ms_nGameClockHours, CClock::ms_nGameClockMinutes, cam.x, cam.y,
                          cam.z, pos.x, pos.y, pos.z, CPools::ms_pBuildingPool->GetNoOfUsedSpaces(),
                          CPools::ms_pDummyPool->GetNoOfUsedSpaces(),
                          CPools::ms_pObjectPool->GetNoOfUsedSpaces());
            Log(state);
        }
        if (!shot.probe) {
            LogTraffic(shot);
        }
        char note[160];
        std::snprintf(note, sizeof(note), "shot %s %s (hook: %s, fade alpha %.0f, fade status %d)",
                      shot.name.c_str(), saved ? "saved" : "FAILED", hook, TheCamera.m_fFadeAlpha,
                      TheCamera.GetScreenFadeStatus());
        Log(note);
        capture_ = false;
        prepared_ = false;
        ++next_;
    }

private:
    // Light phases as CTrafficLights::LightForCars1/2 compute them (0 green, 1 amber,
    // 2 red; gta-reversed, read only), and the cars within 40 m of the look point.
    static void LogTraffic(const Shot& shot) {
        const unsigned t = (CTimer::m_snTimeInMilliseconds / 2) & 16383;
        const int cars1 = t < 5000 ? 0 : (t < 6000 ? 1 : 2);
        const int cars2 = t < 6000 ? 2 : (t < 11000 ? 0 : (t < 12000 ? 1 : 2));
        int nearby = 0, stopped = 0, held = 0;
        float heldMin = 0.0f, heldMax = 0.0f;  // distance of held cars from the look point
        auto* pool = CPools::ms_pVehiclePool;
        for (int i = 0; pool != nullptr && i < pool->m_nSize; ++i) {
            CVehicle* veh = pool->GetAt(i);
            if (veh == nullptr) {
                continue;
            }
            const CVector pos = veh->GetPosition();
            const float dx = pos.x - shot.lookX, dy = pos.y - shot.lookY;
            if (dx * dx + dy * dy > 40.0f * 40.0f) {
                continue;
            }
            ++nearby;
            const CVector& v = veh->m_vecMoveSpeed;
            if (v.x * v.x + v.y * v.y < 0.0001f) {
                ++stopped;
                // CTrafficLights::ShouldCarStopForLight(vehicle, false)
                if (plugin::CallAndReturn<bool, 0x49D610, CVehicle*, bool>(veh, false)) {
                    const float d = std::sqrt(dx * dx + dy * dy);
                    heldMin = held == 0 || d < heldMin ? d : heldMin;
                    heldMax = held == 0 || d > heldMax ? d : heldMax;
                    ++held;
                }
            }
        }
        char line[240];
        std::snprintf(line, sizeof(line),
                      "  traffic %s: timer=%u cycle=%u cars1=%s cars2=%s; within 40 m: %d cars, "
                      "%d stopped, %d of them held by a light (%.1f to %.1f m from the look point)",
                      shot.name.c_str(), CTimer::m_snTimeInMilliseconds, t,
                      cars1 == 0 ? "green" : (cars1 == 1 ? "amber" : "red"),
                      cars2 == 0 ? "green" : (cars2 == 1 ? "amber" : "red"), nearby, stopped, held,
                      heldMin, heldMax);
        Log(line);
    }

    std::vector<Shot> shots_;
    unsigned waitUntil_ = 0;
    unsigned frame_ = 0;
    unsigned settle_ = 0;
    std::size_t next_ = 0;
    bool prepared_ = false;
    bool capture_ = false;
    bool done_ = false;
    bool sawDraw_ = false;
    bool scriptsParked_ = false;
    unsigned lastObjects_ = 0;
} shotRunner;

// The game scatters grass and procedural objects only on models flagged "plant
// friendly". It sets that flag when a collision archive is streamed from an IMG, but
// not for collision loaded through a COLFILE line of gta.dat, which is how our terrain
// tiles get theirs. Recompute the flag for every atomic model whose collision is
// loaded at game init (CPlantMgr::SetPlantFriendlyFlagInAtomicMI, 0x5DB650, 1.0 US):
// models whose collision streams later are unchanged, stock models get the same
// answer they already have.
void SetPlantFriendlyFlags() {
    using SetFlag = void(__cdecl*)(CBaseModelInfo*);
    const auto setFlag = reinterpret_cast<SetFlag>(0x5DB650);
    int checked = 0;
    int changed = 0;
    int changedOurs = 0;
    for (int id = 0; id < 20000; ++id) {
        CBaseModelInfo* info = CModelInfo::ms_modelInfoPtrs[id];
        if (info == nullptr || info->GetModelType() != MODEL_INFO_ATOMIC) {
            continue;
        }
        if (info->m_pColModel == nullptr || info->m_pColModel->m_pColData == nullptr) {
            continue;
        }
        const unsigned short before = info->m_nFlags;
        setFlag(info);
        ++checked;
        if (info->m_nFlags != before) {
            ++changed;
            if (id >= 18631) {  // the map's own definitions start here
                ++changedOurs;
            }
        }
    }
    char line[160];
    std::snprintf(line, sizeof(line),
                  "plant flags: %d atomic models with collision checked, %d changed "
                  "(%d of them id 18631 or above)",
                  checked, changed, changedOurs);
    Log(line);
}

class Runtime {
public:
    Runtime() {
        Log((std::string("plugin loaded, version ") + kVersion).c_str(), true);
        AddVectoredExceptionHandler(1, OnException);
        std::thread(WatchGameState).detach();
        plugin::Events::initGameEvent += [] {
            Log("game initialised");
            LogPools("at game init");
            SetPlantFriendlyFlags();
            shotRunner.OnGameInit();
        };
        if (AutostartRequested()) {
            shotRunner.Load();
            plugin::Events::gameProcessEvent += [] { shotRunner.OnProcess(); };
            // Several mods patch the same call sites, so listen at more than one point
            // of the frame; whichever comes first after a shot is ready takes it.
            plugin::Events::drawingEvent += [] { shotRunner.OnDraw("drawing"); };
            plugin::Events::drawHudEvent += [] { shotRunner.OnDraw("hud"); };
            plugin::Events::drawAfterFadeEvent += [] { shotRunner.OnDraw("after fade"); };
            plugin::Events::drawFontsEvent += [] { shotRunner.OnDraw("fonts"); };
        }
    }
} runtime;

}  // namespace
