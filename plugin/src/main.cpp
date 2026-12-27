// sa-earth runtime plugin.
//
// Loaded into the game by an ASI loader. It writes saearth-runtime.log next to the
// game executable (crash addresses included), sets the plant flags our terrain needs,
// provides the play-testing aids (teleport and report keys) and, when a marker file is
// present, the unattended test mode. Later it will read a map's runtime JSON
// (backdrop, boundary rules, mission deck).

#include <plugin.h>

#include <CCamera.h>
#include <CClock.h>
#include <CFont.h>
#include <CGameLogic.h>
#include <CCutsceneMgr.h>
#include <CGame.h>
#include <CGangWars.h>
#include <CGenericGameStorage.h>
#include <CHud.h>
#include <CText.h>
#include <CTheCarGenerators.h>
#include <CMenuManager.h>
#include <CModelInfo.h>
#include <CPools.h>
#include <CVehicle.h>
#include <CAutomobile.h>
#include <CWanted.h>
#include <CScene.h>
#include <CStats.h>
#include <CStreaming.h>
#include <CTheZones.h>
#include <CWorld.h>
#include <CColModel.h>
#include <CColPoint.h>
#include <CTheScripts.h>
#include <CTimer.h>
#include <CTrain.h>
#include <CObject.h>
#include <CPad.h>
#include <CPickups.h>
#include <CRenderer.h>
#include <CStuntJumpManager.h>
#include <CWeaponInfo.h>
#include <CTxdStore.h>
#include <CWeather.h>
#include <CFireManager.h>
#include <CRadar.h>
#include <CWeapon.h>
#include <extensions/ScriptCommands.h>

#include <windows.h>

#include <audiopolicy.h>
#include <d3d9.h>
#include <mmdeviceapi.h>
#include <mmsystem.h>

#include <cctype>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>
#include <algorithm>
#include <atomic>
#include <map>

// Per-map weather and save folder (mapgame.cpp).
namespace saearth_map {
std::string ApplyWeather(const std::string& iniPath);
std::string RedirectUserFolder(const std::string& gameFolder, bool mapActive);
std::string PrepareSaves(const std::string& iniPath, const std::string& gameFolder, bool mapActive);
std::string KeepSaves();
unsigned UserFolderCalls();
std::string UserFolderCallers();
std::string UserFolderEntryNote();
}  // namespace saearth_map

// The stock gang war on our maps (gangwars.cpp, docs/spikes/69).
namespace saearth_gangwars {
std::string Install();
void SetOn(bool on);
std::string Status();
std::string State(float x, float y);
std::string Nodes(float x, float y);
std::string ForceAttack(float x, float y);
std::string AttackSoon();
}  // namespace saearth_gangwars

// Left-hand traffic by mirroring the lanes (lanes.cpp, BL-9b).
namespace saearth_lanes {
std::string Install(const std::string& iniPath);
std::string Recheck();
std::string Status();
void Watch();
std::vector<std::string> TurnsReport();
}  // namespace saearth_lanes

// The game's bottom clouds kept off the map's ground (clouds.cpp, docs/spikes/94).
namespace saearth_clouds {
std::string Install(const std::string& iniPath);
std::string Recheck();
}  // namespace saearth_clouds

// Test mode with no audio device: a silent DirectSound (nullsound.cpp).
namespace saearth_nullsound {
std::string Install();
std::string Report();
}  // namespace saearth_nullsound

// The map edge guard (mapedge.cpp, docs/spikes/34).
namespace saearth_edge {
std::string Load(const std::string& iniPath, const std::string& gameFolder);
std::string Process(bool harnessBusy);
}  // namespace saearth_edge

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

// Set when the shot list restarts the game (a newgame line): the first game is then
// started the way the menu's "Start new game" does (the exe's start-game-loading flag,
// plugin-sdk's m_bWantToRestart at +0x5D), so the exe's main loop has used up its
// first-start path and a later restart takes the ordinary restart path
// (CGame::ShutDownForRestart, CGame::InitialiseWhenRestarting), as for a player.
bool gMenuLikeStart = false;

// The save slot the start-up menu test loads (MenuLoadStep below); -1 not read yet, 0 off.
int gMenuLoadSlot = -1;
// Test mode: menu key steps at the start-up menu (saearth-menukeys, MenuKeysStep below);
// then autostart does not start a game.
bool gMenuKeysStartup = false;

BOOL CALLBACK FindGameWindow(HWND window, LPARAM found) {
    DWORD process = 0;
    GetWindowThreadProcessId(window, &process);
    if (process == GetCurrentProcessId() && IsWindowVisible(window) &&
        GetWindow(window, GW_OWNER) == nullptr) {
        *reinterpret_cast<HWND*>(found) = window;
        return FALSE;
    }
    return TRUE;
}

// Test mode: a start that stops before the game says what the game was doing (frames
// counted, the window's state, the foreground), once every 20 s.
void LogStall(int state, unsigned seconds) {
    HWND window = nullptr;
    EnumWindows(FindGameWindow, reinterpret_cast<LPARAM>(&window));
    WINDOWPLACEMENT placement = {};
    placement.length = sizeof(placement);
    RECT client = {};
    char title[64] = {};
    if (window != nullptr) {
        GetWindowPlacement(window, &placement);
        GetClientRect(window, &client);
        GetWindowTextA(window, title, sizeof(title));
        // A message box keeps its text in the static control 0xFFFF.
        char text[96] = {};
        if (GetDlgItemTextA(window, 0xFFFF, text, sizeof(text)) > 0) {
            Log((std::string("stall: the window says: ") + text).c_str());
        }
    }
    char line[320];
    std::snprintf(line, sizeof(line),
                  "stall: game state %d for %u s; frame counter %u; window \"%s\" %s show %u "
                  "client %ldx%ld iconic %d; foreground %s; menu active %d",
                  state, seconds, CTimer::m_FrameCounter, title, window ? "found" : "not found",
                  placement.showCmd, client.right, client.bottom,
                  window ? (IsIconic(window) ? 1 : 0) : -1,
                  GetForegroundWindow() == nullptr  ? "none"
                  : GetForegroundWindow() == window ? "the game"
                                                    : "another window",
                  FrontEndMenuManager.m_bMenuActive ? 1 : 0);
    Log(line);
}

void WatchGameState() {
    const bool autostart = AutostartRequested();
    Log(autostart ? "autostart requested" : "autostart off");
    Log(SetProcessMuted(autostart) ? (autostart ? "audio muted" : "audio on")
                                   : "could not set the audio mute state");
    int last = -1;
    DWORD since = GetTickCount();
    DWORD stallLogged = since;
    for (;;) {
        const int state = gGameState;
        if (state != last) {
            char line[64];
            std::snprintf(line, sizeof(line), "game state %d", state);
            Log(line);
            last = state;
            since = GetTickCount();
            stallLogged = since;
        }
        if (autostart && state != 9 && GetTickCount() - stallLogged >= 20000) {
            stallLogged = GetTickCount();
            LogStall(state, (stallLogged - since) / 1000);
        }
        if (autostart) {
            gForegroundApp = 1;
            if (state == 9) {
                // Leaving the menu by flag leaves the game in "user pause", which
                // freezes the camera and blanks the screen.
                CTimer::m_UserPause = false;
                if (gMenuLikeStart) {
                    // That start leaves the pause menu up in game; nobody is there to
                    // close it.
                    FrontEndMenuManager.m_bMenuActive = false;
                }
            }
            if (state == 0) {
                EnumWindows(AcceptDeviceDialog, 0);
            }
        }
        if (autostart && state == kStateFrontEnd && gMenuLoadSlot <= 0 && !gMenuKeysStartup) {
            FrontEndMenuManager.m_bMenuActive = false;
            if (gMenuLikeStart) {
                FrontEndMenuManager.m_bFirstTime = false;  // the exe's menu game state
                FrontEndMenuManager.m_bWantToRestart = true;
            }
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
    kCreateCar = 0x00A5,
    kSetCarCoordinates = 0x00AB,
    kSetTimeOfDay = 0x00C0,
    kSetFixedCameraPosition = 0x015F,
    kPointCameraAtPoint = 0x0160,
    kDoFade = 0x016A,
    kSetPlayerControl = 0x01B4,
    kForceWeatherNow = 0x01B6,
    kSetCharHeading = 0x0173,
    kSetCarHeading = 0x0175,
    kSetCharHealth = 0x0223,
    kRequestModel = 0x0247,
    kMarkModelAsNoLongerNeeded = 0x0249,
    kMarkCarAsNoLongerNeeded = 0x01C3,
    kSwitchWidescreen = 0x02A3,
    kRestoreCameraJumpcut = 0x02EB,
    kWarpCharFromCarToCoord = 0x0362,
    kWarpCharIntoCar = 0x036A,
    kSetCameraBehindPlayer = 0x0373,
    kLoadAllModelsNow = 0x038B,
    kLoadScene = 0x03CB,
    kFreezeCharPosition = 0x04D7,
    kRequestCollision = 0x04E4,
    kFreezeCarPosition = 0x0519,
    kSetIntStat = 0x0629,
    kDisplayRadar = 0x0581,
    kDisplayHud = 0x0826,
    kCreateMissionTrain = 0x06D8,
    kSetTrainSpeed = 0x06DC,
    kSetTrainCruiseSpeed = 0x06DD,
    kTaskGoStraightToCoord = 0x05D3,
    kExplodeCharHead = 0x0321,
    kWarpCharIntoCarAsPassenger = 0x0430,
    kCarGotoCoordinates = 0x00A7,
    kSetCarCruiseSpeed = 0x00AD,
    kSetCarDrivingStyle = 0x00AE,
    kCreateCharInsideCar = 0x0129,
    kCarGotoCoordinatesRacing = 0x0704,
    kSetCarDensityMultiplier = 0x01EB,
};

// A place to put the player: x y, and z either as given or, with `ground`, that many
// metres above the ground found at x y.
struct Place {
    std::string name;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    bool ground = false;
    bool hasHeading = false;
    float heading = 0.0f;  // degrees
};

struct Shot {
    std::string name;
    float x = 0.0f, y = 0.0f, z = 0.0f, lookX = 0.0f, lookY = 0.0f, lookZ = 0.0f;
    unsigned waitMs = 0;  // at least this much game time between setup and picture
    // A probe drops the player at x y z, unfrozen, with the normal follow camera, and
    // logs where the player ended up: a test of collision.
    bool probe = false;
    // A command line (see ShotRunner::Load): the keyword, its place and numbers.
    std::string command;
    Place place;
    int placeIndex = -1;
    int value = 0;
    int value2 = 0;
    float radius = 0.0f;
    bool freeze = false;
    bool picture = false;  // take a picture with the follow camera when it is done
    // rays / near / vscan / push numbers (see ShotRunner::LoadCommand)
    float a = 0.0f, b = 0.0f, c = 0.0f, d = 0.0f, e = 0.0f;
    float sweepSeconds = 0.0f;  // sweep: duration; value = picture interval, value2 = first id
    int sweepCount = 0;         // sweep: map tile count (stand-ins follow the tiles)
    std::vector<CVector2D> route;  // drive: the points to drive through
};

std::string GameFolder() {
    std::string path = LogPath();
    path.resize(path.size() - (sizeof(kLogName) - 1));
    return path;
}

// Save the Direct3D back buffer as a half-size 24-bit BMP (in test mode full size when
// the screen is under 1280 wide, as on a small or disconnected remote desktop; the
// report key's pictures in a player's game stay half size). The exe's own screenshot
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
        static const bool testMode = AutostartRequested();
        const int scale = (testMode && desc.Width < 1280) ? 1 : 2;
        const int width = static_cast<int>(desc.Width) / scale;
        const int height = static_cast<int>(desc.Height) / scale;
        const int stride = (width * 3 + 3) & ~3;
        std::vector<unsigned char> pixels(static_cast<std::size_t>(stride) * height);
        const bool tenBit = desc.Format == D3DFMT_A2R10G10B10;
        const bool tenBitBgr = desc.Format == D3DFMT_A2B10G10R10;
        for (int y = 0; y < height; ++y) {
            const DWORD* row = reinterpret_cast<const DWORD*>(
                static_cast<const unsigned char*>(locked.pBits) + locked.Pitch * (y * scale));
            unsigned char* out = &pixels[static_cast<std::size_t>(stride) * (height - 1 - y)];
            for (int x = 0; x < width; ++x) {
                const DWORD value = row[x * scale];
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

struct AddressSpace {
    double freeMb = 0;
    double largestFreeMb = 0;
    double privateMb = 0;
};

AddressSpace MeasureAddressSpace() {
    AddressSpace a;
    SYSTEM_INFO si = {};
    GetSystemInfo(&si);
    auto* p = static_cast<unsigned char*>(si.lpMinimumApplicationAddress);
    auto* end = static_cast<unsigned char*>(si.lpMaximumApplicationAddress);
    MEMORY_BASIC_INFORMATION mbi = {};
    SIZE_T largest = 0, total = 0;
    while (p < end && VirtualQuery(p, &mbi, sizeof(mbi)) == sizeof(mbi)) {
        if (mbi.State == MEM_FREE) {
            total += mbi.RegionSize;
            if (mbi.RegionSize > largest) largest = mbi.RegionSize;
        }
        p = static_cast<unsigned char*>(mbi.BaseAddress) + mbi.RegionSize;
    }
    a.freeMb = total / 1048576.0;
    a.largestFreeMb = largest / 1048576.0;
    // K32GetProcessMemoryInfo lives in kernel32 from Windows 7 on (no psapi.lib needed);
    // the layout is PROCESS_MEMORY_COUNTERS_EX.
    struct Counters {
        DWORD cb;
        DWORD pageFaults;
        SIZE_T peakWorkingSet, workingSet, peakPagedPool, pagedPool, peakNonPaged, nonPaged,
            pagefile, peakPagefile, privateUsage;
    } c = {};
    c.cb = sizeof(c);
    using Fn = BOOL(WINAPI*)(HANDLE, void*, DWORD);
    static Fn fn = reinterpret_cast<Fn>(
        GetProcAddress(GetModuleHandleA("kernel32.dll"), "K32GetProcessMemoryInfo"));
    if (fn != nullptr && fn(GetCurrentProcess(), &c, sizeof(c))) {
        a.privateMb = c.privateUsage / 1048576.0;
    }
    return a;
}

std::string AddressSpaceText() {
    const AddressSpace a = MeasureAddressSpace();
    char text[160];
    std::snprintf(text, sizeof(text),
                  "address space free %.0f MB largest block %.0f MB private %.0f MB", a.freeMb,
                  a.largestFreeMb, a.privateMb);
    return text;
}

// Buildings-pool slots all the stock interior files take together (4,434, counted from
// the stock files; docs/spikes/87), rounded up: free slots the game should start with.
constexpr unsigned kInteriorBuildings = 4500;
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
    const int buildingsFree = CPools::ms_pBuildingPool->m_nSize -
                              static_cast<int>(CPools::ms_pBuildingPool->GetNoOfUsedSpaces());
    // At game init only: later the interiors themselves hold some of the slots.
    if (std::strcmp(when, "at game init") == 0 &&
        buildingsFree < static_cast<int>(kInteriorBuildings)) {
        std::snprintf(line, sizeof(line),
                      "pools %s: PROBLEM: %d building slots free, and the shop interiors "
                      "can need up to %u; walking into a shop may close the game (install "
                      "the runtime plugin that comes with the app)",
                      when, buildingsFree, kInteriorBuildings);
        Log(line);
    }
    std::snprintf(line, sizeof(line),
                  "pools %s: txd %u/%d streaming memory %.1f/%.1f MB models requested %u "
                  "lod multiplier %.2f %s",
                  when, CTxdStore::ms_pTxdPool->GetNoOfUsedSpaces(), CTxdStore::ms_pTxdPool->m_nSize,
                  CStreaming::ms_memoryUsed / 1048576.0f, CStreaming::ms_memoryAvailable / 1048576.0f,
                  CStreaming::ms_numModelsRequested, TheCamera.m_fLODDistMultiplier,
                  AddressSpaceText().c_str());
    Log(line);
}

// The pause-menu map picture (shot command pausemap): the menu runs while the game is
// paused, so the steps happen in the menu drawing event. 0 idle, 1 menu asked for,
// 2 on the map page, 3 picture taken, 4 menu closed.
int gPauseMapState = 0;
int gPauseMapFrames = 0;
std::string gPauseMapPath;

void PauseMapStep() {
    if (gPauseMapState == 1 && FrontEndMenuManager.m_bMenuActive) {
        FrontEndMenuManager.SwitchToNewScreen(5);  // MENUPAGE_MAP
        gPauseMapFrames = 0;
        gPauseMapState = 2;
    } else if (gPauseMapState == 2 && ++gPauseMapFrames > 400) {
        const bool ok = SaveBackBuffer(gPauseMapPath);
        Log(("pausemap picture " + gPauseMapPath + (ok ? " saved" : " FAILED")).c_str());
        gPauseMapState = 3;
    } else if (gPauseMapState == 3) {
        FrontEndMenuManager.m_bShutDownFrontEndRequested = true;
        gPauseMapState = 4;
    }
}

// Map model ids for the hand-over counters (sweep): tiles and stand-ins of the map, as
// realterrain.py numbers them (first id, tile count; stand-ins follow the tiles).
struct HandoverCount {
    int tilesFading = 0, lodsFading = 0, tilesLoaded = 0, lodsLoaded = 0;
};

HandoverCount CountHandover(int firstId, int count) {
    HandoverCount out;
    for (int i = 0; i < 2 * count; ++i) {
        const int id = firstId + i;
        const CBaseModelInfo* info = CModelInfo::ms_modelInfoPtrs[id];
        if (info == nullptr) {
            continue;
        }
        const bool loaded = CStreaming::ms_aInfoForModel[id].m_nLoadState == 1;
        const bool fading = loaded && info->m_nAlpha != 255;
        if (i < count) {
            out.tilesLoaded += loaded ? 1 : 0;
            out.tilesFading += fading ? 1 : 0;
        } else {
            out.lodsLoaded += loaded ? 1 : 0;
            out.lodsFading += fading ? 1 : 0;
        }
    }
    return out;
}

// Raised limits (RaiseLimits, below).
constexpr unsigned kPtrSinglePool = 140000;
// Dummys pool (placed objects with an object.dat row: lamp posts, knock-over sign
// posts; docs/spikes/44-knock-over-signs.md). Stock 2500, CPools::Initialise.
// The map's own placements may fill 5,000 of it (roadsignglue.DUMMY_MAP_SHARE in the
// engine); the rest is for the stock interiors, whose props are dummies too and arrive
// a whole file of interiors at a time. With 4,785 of 5,000 used at game start, walking
// into a barber left no slot for them and the game faulted in
// CFileLoader::LoadObjectInstance (0x538103, a null new CDummyObject). The pool's
// indices are stored as int16 in places, so it must stay below 32,768.
constexpr unsigned kDummyPoolStock = 2500;
constexpr unsigned kDummyPool = 8000;
// Buildings pool (every static placement whose model has no object.dat row). Stock
// 13,000, CPools::Initialise. The build lets a map's own placements fill 12,400 of it
// (poolguard.BUILDING_BUDGET in the engine), and a dense city is thinned to exactly
// that. The stock interiors' static pieces are buildings too and arrive several files
// at a time: every interior file whose box holds the door's point loads at once
// (CIplStore::SetIplsRequired). With 12,400 of 13,000 used at game start, walking into
// a Burger Shot left no slot and the game faulted in CFileLoader::LoadObjectInstance
// (0x5381A5, a null new CBuilding); with room, the same walk took 1,601 slots
// (docs/spikes/87). All 26 interior files of the stock game together hold 4,434
// buildings, so a pool of 18,000 has room for every one of them above the build's
// budget, whatever the game loads together. IplDef stores building indices as int16,
// so the pool must stay below 32,768.
constexpr unsigned kBuildingPoolStock = 13000;
constexpr unsigned kBuildingPool = 18000;
// Double-link pointer nodes: each dummy, object, vehicle and ped in a world sector list
// takes one (gta-reversed PtrNodeDoubleLink). Stock 3200; a map with 2,900 dummies left
// fewer than 100 at game init, before any car or ped streamed in (docs/spikes/49).
constexpr unsigned kPtrDoublePoolStock = 3200;
constexpr unsigned kPtrDoublePool = 10000;
constexpr unsigned kRenderListSize = 4000;
CEntity* gVisibleLods[kRenderListSize];
CEntity* gVisibleEntities[kRenderListSize];
bool gLimitsRaised = false;

// The renderer's lists as the last frame built them (CRenderer::ConstructRenderList):
// visible entities and visible stand-ins hold 1,000 each, super stand-ins 50, the
// invisible list 150 (docs/research/stock-streaming-and-standins.md, section 4.3).
struct RenderCounts {
    unsigned visible = 0, lods = 0, superLods = 0, invisible = 0;
    bool sky = false;
};

RenderCounts ReadRenderCounts() {
    RenderCounts out;
    out.visible = CRenderer::ms_nNoOfVisibleEntities;
    out.lods = CRenderer::ms_nNoOfVisibleLods;
    out.superLods = CRenderer::ms_nNoOfVisibleSuperLods;
    out.invisible = CRenderer::ms_nNoOfInVisibleEntities;
    out.sky = CRenderer::ms_bInTheSky;
    return out;
}

void KeepMax(RenderCounts& most, const RenderCounts& now) {
    most.visible = now.visible > most.visible ? now.visible : most.visible;
    most.lods = now.lods > most.lods ? now.lods : most.lods;
    most.superLods = now.superLods > most.superLods ? now.superLods : most.superLods;
    most.invisible = now.invisible > most.invisible ? now.invisible : most.invisible;
    most.sky = most.sky || now.sky;
}

// Draw calls per frame (test mode only, docs/spikes/28-town-draw-calls.md): the
// Direct3D 9 device's draw methods are counted through its method table, which every
// draw of the game passes (RenderWare's D3D9 driver calls the device directly). Present
// closes a frame: gDrawLast holds the last whole frame's counts.
struct DrawCounts {
    unsigned draws = 0, triangles = 0, textures = 0;
};
DrawCounts gDrawNow, gDrawLast;
IDirect3DBaseTexture9* gLastTexture = nullptr;
bool gDrawCounting = false;

// Frame times of the bench command (test mode, docs/spikes/29-benchmark.md): while
// gBenchRecording is set, each Present (or, without the device hook, each game frame)
// appends the milliseconds since the one before. The buffer is reserved before the
// timed run, so nothing is allocated while it records.
std::vector<float> gBenchFrames;
LARGE_INTEGER gBenchLast = {};
LARGE_INTEGER gBenchFreq = {};
bool gBenchRecording = false;

void BenchStamp() {
    LARGE_INTEGER now;
    QueryPerformanceCounter(&now);
    if (gBenchLast.QuadPart != 0 && gBenchFrames.size() < gBenchFrames.capacity()) {
        gBenchFrames.push_back(static_cast<float>(
            static_cast<double>(now.QuadPart - gBenchLast.QuadPart) * 1000.0 /
            static_cast<double>(gBenchFreq.QuadPart)));
    }
    gBenchLast = now;
}

using DrawPrimitiveFn = HRESULT(__stdcall*)(IDirect3DDevice9*, D3DPRIMITIVETYPE, UINT, UINT);
using DrawIndexedFn = HRESULT(__stdcall*)(IDirect3DDevice9*, D3DPRIMITIVETYPE, INT, UINT, UINT,
                                          UINT, UINT);
using DrawPrimitiveUpFn = HRESULT(__stdcall*)(IDirect3DDevice9*, D3DPRIMITIVETYPE, UINT,
                                              const void*, UINT);
using DrawIndexedUpFn = HRESULT(__stdcall*)(IDirect3DDevice9*, D3DPRIMITIVETYPE, UINT, UINT,
                                            UINT, const void*, D3DFORMAT, const void*, UINT);
using SetTextureFn = HRESULT(__stdcall*)(IDirect3DDevice9*, DWORD, IDirect3DBaseTexture9*);
using PresentFn = HRESULT(__stdcall*)(IDirect3DDevice9*, const RECT*, const RECT*, HWND,
                                      const RGNDATA*);
DrawPrimitiveFn gDrawPrimitive = nullptr;
DrawIndexedFn gDrawIndexed = nullptr;
DrawPrimitiveUpFn gDrawPrimitiveUp = nullptr;
DrawIndexedUpFn gDrawIndexedUp = nullptr;
SetTextureFn gSetTexture = nullptr;
PresentFn gPresent = nullptr;

unsigned TrianglesOf(D3DPRIMITIVETYPE type, UINT count) {
    return (type == D3DPT_TRIANGLELIST || type == D3DPT_TRIANGLESTRIP ||
            type == D3DPT_TRIANGLEFAN)
               ? count
               : 0u;
}

HRESULT __stdcall CountDrawPrimitive(IDirect3DDevice9* d, D3DPRIMITIVETYPE t, UINT s, UINT n) {
    ++gDrawNow.draws;
    gDrawNow.triangles += TrianglesOf(t, n);
    return gDrawPrimitive(d, t, s, n);
}

HRESULT __stdcall CountDrawIndexed(IDirect3DDevice9* d, D3DPRIMITIVETYPE t, INT b, UINT mi,
                                   UINT nv, UINT si, UINT n) {
    ++gDrawNow.draws;
    gDrawNow.triangles += TrianglesOf(t, n);
    return gDrawIndexed(d, t, b, mi, nv, si, n);
}

HRESULT __stdcall CountDrawPrimitiveUp(IDirect3DDevice9* d, D3DPRIMITIVETYPE t, UINT n,
                                       const void* v, UINT stride) {
    ++gDrawNow.draws;
    gDrawNow.triangles += TrianglesOf(t, n);
    return gDrawPrimitiveUp(d, t, n, v, stride);
}

HRESULT __stdcall CountDrawIndexedUp(IDirect3DDevice9* d, D3DPRIMITIVETYPE t, UINT mi, UINT nv,
                                     UINT n, const void* i, D3DFORMAT f, const void* v,
                                     UINT stride) {
    ++gDrawNow.draws;
    gDrawNow.triangles += TrianglesOf(t, n);
    return gDrawIndexedUp(d, t, mi, nv, n, i, f, v, stride);
}

HRESULT __stdcall CountSetTexture(IDirect3DDevice9* d, DWORD stage, IDirect3DBaseTexture9* t) {
    if (stage == 0 && t != gLastTexture) {
        ++gDrawNow.textures;
        gLastTexture = t;
    }
    return gSetTexture(d, stage, t);
}

HRESULT __stdcall CountPresent(IDirect3DDevice9* d, const RECT* a, const RECT* b, HWND w,
                               const RGNDATA* r) {
    gDrawLast = gDrawNow;
    gDrawNow = DrawCounts();
    gLastTexture = nullptr;
    if (gBenchRecording) {
        BenchStamp();
    }
    return gPresent(d, a, b, w, r);
}

void HookSlot(void** table, int slot, void* hook, void** original) {
    DWORD old = 0;
    if (!VirtualProtect(&table[slot], sizeof(void*), PAGE_EXECUTE_READWRITE, &old)) {
        return;
    }
    *original = table[slot];
    table[slot] = hook;
    VirtualProtect(&table[slot], sizeof(void*), old, &old);
}

// IDirect3DDevice9 method slots: Present 17, SetTexture 65, DrawPrimitive 81,
// DrawIndexedPrimitive 82, DrawPrimitiveUP 83, DrawIndexedPrimitiveUP 84.
void StartDrawCounting() {
    if (gDrawCounting) {
        return;
    }
    auto* device = *reinterpret_cast<IDirect3DDevice9**>(0xC97C28);  // RwD3D9Device
    if (device == nullptr) {
        Log("draw counting: no device");
        return;
    }
    void** table = *reinterpret_cast<void***>(device);
    HookSlot(table, 17, reinterpret_cast<void*>(&CountPresent), reinterpret_cast<void**>(&gPresent));
    HookSlot(table, 65, reinterpret_cast<void*>(&CountSetTexture),
             reinterpret_cast<void**>(&gSetTexture));
    HookSlot(table, 81, reinterpret_cast<void*>(&CountDrawPrimitive),
             reinterpret_cast<void**>(&gDrawPrimitive));
    HookSlot(table, 82, reinterpret_cast<void*>(&CountDrawIndexed),
             reinterpret_cast<void**>(&gDrawIndexed));
    HookSlot(table, 83, reinterpret_cast<void*>(&CountDrawPrimitiveUp),
             reinterpret_cast<void**>(&gDrawPrimitiveUp));
    HookSlot(table, 84, reinterpret_cast<void*>(&CountDrawIndexedUp),
             reinterpret_cast<void**>(&gDrawIndexedUp));
    gDrawCounting = gPresent != nullptr && gDrawIndexed != nullptr;
    Log(gDrawCounting ? "draw counting: on" : "draw counting: FAILED");
}

// Sampling profiler (test mode, shot-list command "profile 1"; docs/spikes/28): while a
// sweep runs, a thread stops the game's main thread about every millisecond, notes
// where it is (the instruction pointer, by module and in 16-byte buckets of the exe)
// and which exe functions are on its stack (return addresses just after a call
// instruction, a stack scan), and lets it go on. Nothing is allocated while the main
// thread is stopped. At the sweep's end the counts go to the log; addresses are
// resolved to functions offline (gta-reversed's address list).
class Profiler {
public:
    void Start() {
        if (running_.load()) {
            return;
        }
        HANDLE h = nullptr;
        DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &h,
                        THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT | THREAD_QUERY_INFORMATION,
                        FALSE, 0);
        target_ = h;
        samples_ = 0;
        excl_.clear();
        incl_.clear();
        outside_.clear();
        modules_.clear();
        running_ = true;
        worker_ = std::thread([this] { Loop(); });
    }

    void Stop(const std::string& name) {
        if (!running_.load()) {
            return;
        }
        running_ = false;
        worker_.join();
        CloseHandle(target_);
        target_ = nullptr;
        Report(name);
    }

private:
    static constexpr unsigned kTextLo = 0x401000, kTextHi = 0x858000;
    static constexpr int kStackDwords = 1024;

    static bool AfterCall(unsigned a) {
        if (a < kTextLo + 8 || a >= kTextHi) {
            return false;
        }
        const unsigned char* b = reinterpret_cast<const unsigned char*>(a);
        if (b[-5] == 0xE8) {
            return true;  // call rel32
        }
        if (b[-2] == 0xFF && (b[-1] & 0x38) == 0x10) {
            return true;  // call reg / [reg]
        }
        if (b[-3] == 0xFF && (b[-2] & 0x38) == 0x10) {
            return true;  // call [reg+disp8]
        }
        if (b[-6] == 0xFF && (b[-5] & 0x38) == 0x10) {
            return true;  // call [disp32] / [reg+disp32]
        }
        return false;
    }

    void Loop() {
        timeBeginPeriod(1);
        static unsigned stack[kStackDwords];
        unsigned seen[256];
        while (running_.load()) {
            Sleep(1);
            if (SuspendThread(target_) == static_cast<DWORD>(-1)) {
                continue;
            }
            CONTEXT ctx = {};
            ctx.ContextFlags = CONTEXT_CONTROL;
            const bool ok = GetThreadContext(target_, &ctx) != 0;
            SIZE_T got = 0;
            if (ok) {
                if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(ctx.Esp), stack,
                                       sizeof(stack), &got)) {
                    got = 0;
                    ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(ctx.Esp), stack,
                                      256, &got);
                }
            }
            ResumeThread(target_);
            if (!ok) {
                continue;
            }
            ++samples_;
            const unsigned eip = ctx.Eip;
            const bool inExe = eip >= kTextLo && eip < kTextHi;
            if (inExe) {
                ++excl_[eip >> 4];
                ++modules_["gta_sa.exe"];
            } else {
                ++modules_[ModuleOf(eip)];
            }
            int n_seen = 0;
            const int dwords = static_cast<int>(got / 4);
            for (int i = 0; i < dwords; ++i) {
                const unsigned a = stack[i];
                if (!AfterCall(a)) {
                    continue;
                }
                const unsigned bucket = a >> 4;
                bool dup = false;
                for (int j = 0; j < n_seen; ++j) {
                    if (seen[j] == bucket) {
                        dup = true;
                        break;
                    }
                }
                if (dup) {
                    continue;
                }
                if (n_seen == 0 && !inExe) {
                    ++outside_[bucket];  // the exe function that called out of it
                }
                if (n_seen < 256) {
                    seen[n_seen++] = bucket;
                }
                ++incl_[bucket];
            }
        }
        timeEndPeriod(1);
    }

    std::string ModuleOf(unsigned address) {
        HMODULE m = nullptr;
        if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                                    GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                                reinterpret_cast<LPCSTR>(static_cast<uintptr_t>(address)), &m)) {
            return "?";
        }
        char path[MAX_PATH] = {};
        GetModuleFileNameA(m, path, MAX_PATH);
        std::string s(path);
        const std::size_t slash = s.find_last_of("\\/");
        return slash == std::string::npos ? s : s.substr(slash + 1);
    }

    template <typename Map>
    static std::string Top(const Map& counts, std::size_t limit) {
        std::vector<std::pair<unsigned, unsigned>> v(counts.begin(), counts.end());
        std::sort(v.begin(), v.end(), [](const auto& a, const auto& b) {
            return a.second != b.second ? a.second > b.second : a.first < b.first;
        });
        std::string out;
        char item[32];
        for (std::size_t i = 0; i < v.size() && i < limit; ++i) {
            std::snprintf(item, sizeof(item), " %X:%u", v[i].first << 4, v[i].second);
            out += item;
        }
        return out;
    }

    void Report(const std::string& name) {
        std::string line = "profile " + name + ": samples " + std::to_string(samples_) + "; modules";
        std::vector<std::pair<std::string, unsigned>> mods(modules_.begin(), modules_.end());
        std::sort(mods.begin(), mods.end(),
                  [](const auto& a, const auto& b) { return a.second > b.second; });
        for (const auto& m : mods) {
            line += " " + m.first + "=" + std::to_string(m.second);
        }
        Log(line.c_str());
        Log(("profile " + name + " exclusive:" + Top(excl_, 60)).c_str());
        Log(("profile " + name + " inclusive:" + Top(incl_, 160)).c_str());
        Log(("profile " + name + " outside:" + Top(outside_, 40)).c_str());
    }

    std::atomic<bool> running_{false};
    std::thread worker_;
    HANDLE target_ = nullptr;
    unsigned samples_ = 0;
    std::map<unsigned, unsigned> excl_, incl_, outside_;
    std::map<std::string, unsigned> modules_;
};

Profiler gProfiler;
bool gProfileSweeps = false;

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

// Play-testing aids, for a person at the machine (the unattended mode reaches the same
// code through shot-list commands). A normal launch behaves as before unless these
// files exist or the keys are pressed:
// - saearth-places.txt next to the executable: one place per line,
//   "name x y z [heading]", where z is a number or "ground" / "ground+N" (N metres
//   above the ground found there). A line "keys previous=F6 next=F7 report=F8" sets
//   the keys. The next / previous keys cycle through the places, loading the area's
//   collision first and showing the place name on screen.
// - saearth-keys.ini ([keys] previous=, next=, report=) sets the keys too, and wins.
// - the report key appends a line to saearth-reports.txt and saves a picture of the
//   screen as saearth-reports\report-NNNN.bmp.
const char kPlacesFile[] = "saearth-places.txt";
const char kKeysFile[] = "saearth-keys.ini";
const char kReportsFile[] = "saearth-reports.txt";
const char kReportsFolder[] = "saearth-reports";

// Map text (street names and the like) can end up in a place name: keep only plain
// characters, since '~' starts a formatting code in the game's font.
std::string PlainText(const std::string& text, std::size_t limit = 48) {
    std::string out;
    for (const char c : text) {
        if (out.size() >= limit) {
            break;
        }
        const bool plain = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                           (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.' ||
                           c == ',' || c == '(' || c == ')' || c == ' ' || c == '/';
        out += plain ? c : ' ';
    }
    return out;
}

bool ParseHeight(const std::string& text, Place& place) {
    const char* start = text.c_str();
    char* end = nullptr;
    if (text.rfind("ground", 0) == 0) {
        place.ground = true;
        place.z = 0.0f;
        if (text.size() == 6) {
            return true;
        }
        place.z = std::strtof(start + 6, &end);
        return end != start + 6 && *end == '\0';
    }
    place.ground = false;
    place.z = std::strtof(start, &end);
    return end != start && *end == '\0';
}

// The fields after the name: "x y z [heading]".
bool ParsePlace(std::istringstream& fields, Place& place) {
    std::string height;
    if (!(fields >> place.x >> place.y >> height) || !ParseHeight(height, place)) {
        return false;
    }
    float heading = 0.0f;
    if (fields >> heading) {
        place.hasHeading = true;
        place.heading = heading;
    }
    return true;
}

// "F6", "NUMPAD5", "A", "0x75", "none". Returns -1 for an unknown name, 0 for none.
int KeyCode(std::string name) {
    for (char& c : name) {
        c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    }
    if (name == "NONE" || name == "OFF") {
        return 0;
    }
    if (name.size() >= 2 && name[0] == 'F' && std::isdigit(static_cast<unsigned char>(name[1]))) {
        const int n = std::atoi(name.c_str() + 1);
        return n >= 1 && n <= 24 ? VK_F1 + n - 1 : -1;
    }
    if (name.rfind("NUMPAD", 0) == 0 && name.size() == 7 &&
        std::isdigit(static_cast<unsigned char>(name[6]))) {
        return VK_NUMPAD0 + (name[6] - '0');
    }
    if (name.rfind("0X", 0) == 0 && name.size() > 2) {
        char* end = nullptr;
        const long value = std::strtol(name.c_str() + 2, &end, 16);
        return *end == '\0' && value > 0 && value < 256 ? static_cast<int>(value) : -1;
    }
    if (name.size() == 1 && std::isalnum(static_cast<unsigned char>(name[0]))) {
        return name[0];
    }
    if (name == "HOME") return VK_HOME;
    if (name == "END") return VK_END;
    if (name == "INSERT") return VK_INSERT;
    if (name == "DELETE") return VK_DELETE;
    if (name == "PAGEUP") return VK_PRIOR;
    if (name == "PAGEDOWN") return VK_NEXT;
    return -1;
}

std::string KeyName(int code) {
    if (code == 0) {
        return "none";
    }
    if (code >= VK_F1 && code <= VK_F24) {
        return "F" + std::to_string(code - VK_F1 + 1);
    }
    if (code >= VK_NUMPAD0 && code <= VK_NUMPAD9) {
        return "NUMPAD" + std::to_string(code - VK_NUMPAD0);
    }
    if ((code >= '0' && code <= '9') || (code >= 'A' && code <= 'Z')) {
        return std::string(1, static_cast<char>(code));
    }
    char hex[8];
    std::snprintf(hex, sizeof(hex), "0x%02X", code);
    return hex;
}

// Hour of day forced by camera shots (the clock command changes it).
static int gShotHour = 12;

// A short line of text near the bottom of the screen.
class Overlay {
public:
    void Show(const std::string& text, unsigned ms = 3000) {
        text_ = PlainText(text, 96);
        until_ = CTimer::m_snTimeInMillisecondsPauseMode + ms;
    }

    void Draw() {
        if (text_.empty()) {
            return;
        }
        if (CTimer::m_snTimeInMillisecondsPauseMode > until_) {
            text_.clear();
            return;
        }
        const float w = static_cast<float>(RsGlobal.maximumWidth);
        const float h = static_cast<float>(RsGlobal.maximumHeight);
        CFont::SetBackground(false, false);
        CFont::SetProportional(true);
        CFont::SetJustify(false);
        CFont::SetOrientation(ALIGN_CENTER);
        CFont::SetCentreSize(w * 0.9f);
        CFont::SetFontStyle(FONT_SUBTITLES);
        CFont::SetScale(w / 640.0f * 0.6f, h / 448.0f * 1.2f);
        CFont::SetDropShadowPosition(1);
        CFont::SetDropColor(CRGBA(0, 0, 0, 255));
        CFont::SetColor(CRGBA(255, 255, 200, 255));
        CFont::PrintString(w * 0.5f, h * 0.78f, text_.c_str());
    }

private:
    std::string text_;
    unsigned until_ = 0;
};

Overlay overlay;

// Car generators in the game's array (500 slots): used, and switched on (a generate
// count other than 0). Text IPL generators are made at the first game start only.
std::string GeneratorStatus() {
    int used = 0, on = 0, fixed = 0, ignore = 0, force = 0;
    for (int i = 0; i < 500; ++i) {
        const CCarGenerator& g = CTheCarGenerators::CarGeneratorArray[i];
        if (!g.m_bIsUsed) {
            continue;
        }
        ++used;
        on += g.m_nGenerateCount != 0 ? 1 : 0;
        fixed += g.m_nModelId >= 400 ? 1 : 0;
        ignore += g.bIgnorePopulationLimit ? 1 : 0;
        force += g.bHighPriority ? 1 : 0;
    }
    char line[200];
    std::snprintf(line, sizeof(line),
                  "generators used=%d on=%d fixed_model=%d force_spawn=%d ignore_limit=%d count=%u",
                  used, on, fixed, force, ignore, CTheCarGenerators::NumOfCarGenerators);
    return line;
}

// Vehicles within `radius` of a point: the count, then per vehicle
// model/created-by (1 traffic, 2 mission, 3 parked, 4 permanent)/distance/heading/
// height above the given z.
// The game's garages near a point (docs/spikes/37): name, type, door state, flags, the
// box, every vehicle within the radius with whether the garage counts its centre as
// inside (CGarage::IsPointInsideGarage, 0x448740), and for a hide-out the cars it holds
// (CGarages::aCarsInSafeHouse by FindSafeHouseIndexForGarageType, 0x4489F0). Read only.
// Layout of CGarage (0xD8 bytes) and the addresses from gta-reversed, read as docs.
std::string GaragesNear(float x, float y, float radius) {
    const int count = *reinterpret_cast<int*>(0x96C024);
    unsigned char* const base = reinterpret_cast<unsigned char*>(0x96C048);
    std::string out;
    char line[400];
    std::snprintf(line, sizeof(line), "%d garages;", count);
    out += line;
    for (int i = 0; i < count && i < 50; ++i) {
        unsigned char* g = base + i * 0xD8;
        const float* f = reinterpret_cast<const float*>(g);
        const float cx = f[0] + 0.5f * (f[3] * f[8] + f[5] * f[9]);
        const float cy = f[1] + 0.5f * (f[4] * f[8] + f[6] * f[9]);
        const float dx = cx - x, dy = cy - y;
        if (dx * dx + dy * dy > radius * radius) {
            continue;
        }
        char name[9] = {};
        std::memcpy(name, g + 0x44, 8);
        const int type = g[0x4C];
        const int index = plugin::CallAndReturn<int, 0x4489F0, int>(type);
        std::snprintf(line, sizeof(line),
                      " [%d %s type=%d door=%d flags=0x%02X doorpos=%.2f corner=(%.1f, %.1f, %.1f) "
                      "a=(%.2f, %.2f) b=(%.2f, %.2f) top=%.1f w=%.1f h=%.1f centre=(%.1f, %.1f) safehouse=%d stored=",
                      i, name, type, g[0x4D], g[0x4E], f[14], f[0], f[1], f[2], f[3], f[4], f[5],
                      f[6], f[7], f[8], f[9], cx, cy, index);
        out += line;
        if (index > 0 && index < 20) {
            const unsigned char* cars = reinterpret_cast<const unsigned char*>(0x96ABD8) + index * 4 * 0x40;
            for (int k = 0; k < 4; ++k) {
                unsigned short model = 0;
                std::memcpy(&model, cars + k * 0x40 + 0x12, 2);
                std::snprintf(line, sizeof(line), "%s%u", k ? "," : "", model);
                out += line;
            }
        }
        for (int v = 0; v < CPools::ms_pVehiclePool->m_nSize; ++v) {
            CVehicle* veh = CPools::ms_pVehiclePool->GetAt(v);
            if (veh == nullptr) {
                continue;
            }
            const CVector p = veh->GetPosition();
            if ((p.x - cx) * (p.x - cx) + (p.y - cy) * (p.y - cy) > 400.0f) {
                continue;
            }
            const bool inside = plugin::CallMethodAndReturn<bool, 0x448740, void*, CVector>(g, p);
            // CGarage::EntityHasASphereWayOutsideGarage(entity, 1.0) at 0x449050: a car the
            // hide-out removes is only stored when this is false (gta-reversed, as docs).
            const bool sticksOut =
                plugin::CallMethodAndReturn<bool, 0x449050, void*, CEntity*, float>(g, veh, 1.0f);
            std::snprintf(line, sizeof(line), " car %d/%d at (%.1f, %.1f, %.1f) inside=%d sticks_out=%d",
                          static_cast<int>(veh->m_nModelIndex), static_cast<int>(veh->m_nCreatedBy),
                          p.x, p.y, p.z, inside ? 1 : 0, sticksOut ? 1 : 0);
            out += line;
        }
        out += "]";
    }
    return out;
}

std::string VehiclesNear(float x, float y, float z, float radius) {
    std::string list;
    int count = 0, parked = 0;
    auto* pool = CPools::ms_pVehiclePool;
    for (int i = 0; pool != nullptr && i < pool->m_nSize; ++i) {
        CVehicle* veh = pool->GetAt(i);
        if (veh == nullptr) {
            continue;
        }
        const CVector p = veh->GetPosition();
        const float dx = p.x - x, dy = p.y - y;
        const float d = std::sqrt(dx * dx + dy * dy);
        if (d > radius) {
            continue;
        }
        ++count;
        parked += veh->m_nCreatedBy == 3 ? 1 : 0;
        if (list.size() < 4200) {
            char one[160];
            const CVector& v = veh->m_vecMoveSpeed;
            const float kmh = std::sqrt(v.x * v.x + v.y * v.y) * 50.0f * 3.6f;
            // Then the pool slot (to follow one car from log to log), the lane its
            // autopilot drives in (0 next to the path line; BL-9b), its temporary action
            // (0 none, 1 wait, 12 stuck in traffic, 19 head-on collision, 20 and 21 the
            // swerves for a siren), its mission (1 cruise), its status (the entity's: 3
            // simple, 4 physics, 5 abandoned, 6 wrecked) and whether it has a driver.
            std::snprintf(one, sizeof(one),
                          " %d/%d/%.0fm/%.0fdeg/%+.1f@%.1f,%.1f/%.0fkmh/#%d/L%d/A%d/M%d/S%d/D%d",
                          static_cast<int>(veh->m_nModelIndex), static_cast<int>(veh->m_nCreatedBy),
                          d, veh->GetHeading() * 57.29578f, p.z - z, p.x, p.y, kmh, i,
                          static_cast<int>(veh->m_autoPilot.m_nCurrentLane),
                          static_cast<int>(veh->m_autoPilot.m_nTempAction),
                          static_cast<int>(veh->m_autoPilot.m_nCarMission),
                          static_cast<int>(veh->m_nStatus), veh->m_pDriver != nullptr ? 1 : 0);
            list += one;
        }
    }
    char head[200];
    std::snprintf(head, sizeof(head),
                  "vehicles within %.0f m of (%.0f, %.0f): %d (%d parked), pool %d/%d:", radius, x,
                  y, count, parked, pool != nullptr ? static_cast<int>(pool->GetNoOfUsedSpaces()) : 0,
                  pool != nullptr ? pool->m_nSize : 0);
    return head + list;
}

// sa-earth maps make their parked-vehicle generators in main.scm (014B), which has no
// argument for the generator flag "ignore the parked-car population limit" that a
// placement file's flags column has (bit 1). Without it the game shows no more than 5
// parked cars by day; the parking stage caps density itself. In the 1.0 exe the flag
// was seen already set on script-made generators (docs/spikes/12); this is a guard that
// sets it on every generator in use, a few times a second (a pass over 500 records).
void LetGeneratorsIgnoreThePopulationLimit() {
    static unsigned frame = 0;
    static int lastChanged = -1;
    if (++frame % 15 != 0) {
        return;
    }
    int changed = 0;
    for (int i = 0; i < 500; ++i) {
        CCarGenerator& g = CTheCarGenerators::CarGeneratorArray[i];
        if (g.m_bIsUsed && !g.bIgnorePopulationLimit) {
            g.bIgnorePopulationLimit = 1;
            ++changed;
        }
    }
    if (changed > 0 && changed != lastChanged) {
        char line[96];
        std::snprintf(line, sizeof(line), "generators: %d set to ignore the population limit",
                      changed);
        Log(line);
    }
    if (changed > 0) {
        lastChanged = changed;
    }
}

// Level-crossing arms and poles stay where they are when a car touches them. The arm
// (traincross2) has no object.dat entry, so it takes the default object data: an uproot
// limit of 0, so the first car that touches it while it swings (a car waiting on the
// crossing, or one pulling off as it rises) knocks it loose, and the loose arm then
// drops through the map (docs/spikes/19-hillside-roads.md). With the collision force
// disabled the game treats the object as fixed in a collision and never uproots it;
// the arm still swings, the game sets its matrix directly.
void KeepCrossingArmsFixed() {
    static unsigned frame = 0;
    static int models[2] = {-2, -2};
    static int logged = -1;
    if (++frame % 10 != 0) {
        return;
    }
    if (models[0] == -2) {
        const char* names[2] = {"traincross1", "traincross2"};
        for (int k = 0; k < 2; ++k) {
            int id = -1;
            CModelInfo::GetModelInfo(names[k], &id);
            models[k] = id;
        }
    }
    auto* pool = CPools::ms_pObjectPool;
    int count = 0;
    for (int i = 0; i < pool->m_nSize; ++i) {
        if (pool->m_byteMap[i].bEmpty) {
            continue;
        }
        CObject* object = pool->GetAt(i);
        if (object == nullptr) {
            continue;
        }
        const int model = object->m_nModelIndex;
        if (model >= 0 && (model == models[0] || model == models[1])) {
            object->bDisableCollisionForce = true;
            ++count;
        }
    }
    if (count != logged) {
        char line[96];
        std::snprintf(line, sizeof(line), "crossing arms and poles held fixed: %d", count);
        Log(line);
        logged = count;
    }
}

// ---- Trains -------------------------------------------------------------------------
// Track files, random trains and level crossings (docs/research/trains.md). The game's
// train state is read through plugin-sdk's CTrain (1.0 US offsets validated there);
// addresses that plugin-sdk does not name are given with their source.

// Per-map runtime settings from saearth-map.ini next to the exe, written by the build.
// With no file every value is stock.
//   [trains]
//   freight_only=0|1      rows 1, 2, 4, 5 and 7 of the random train set table (the five
//                         Brown Streak sets) become freight sets
//   boxcars=0|1           with freight_only: box cars (freibox, 590) mixed into them
//   max_speed_mps=<n>     cap for random trains in metres per second (the cruise speed
//                         byte is in m/s; 0 = stock, which draws 15..44); max_speed
//                         is read as the same key if max_speed_mps is missing
struct MapSettings {
    bool freightOnly = false;
    bool boxcars = false;
    float maxSpeed = 0.0f;
    bool present = false;
} gMap;

const char kMapSettingsFile[] = "saearth-map.ini";

// int32 model ids, 16 sets of 16 (0x8D44F8, read from the exe). Sets 0..7 are the
// random train rotation; 8, 9 trams; 10..15 mission sets.
int (*const kTrainSets)[16] = reinterpret_cast<int (*)[16]>(0x8D44F8);
// float arrTotalTrackLength[4] just before GenTrain_Track (0xC37FFC) in gta-reversed's
// layout; logged next to the last node's distance as a check.
const float* const kTrackLength = reinterpret_cast<const float*>(0xC37FEC);

// Streaming budget settings (see the streaming memory section below).
const unsigned kDefaultStreamingMb = 384;
const unsigned kFloorStreamingMb = 256;
const unsigned kDefaultReserveMb = 384;
const unsigned kMinFreeBlockMb = 96;
unsigned gStreamingMb = kDefaultStreamingMb;
unsigned gReserveMb = kDefaultReserveMb;
void LoadStreamingSettings(const std::string& path);

// [limits] of saearth-map.ini (saearth.writers.mapsettings): the Dummys pool the map was
// built for and the dummies it places. Logs whether the running pool holds them; a map
// placing more dummies than the pool holds fails while it loads.
void CheckMapLimits(const std::string& path) {
    const unsigned built = GetPrivateProfileIntA("limits", "dummy_pool", 0, path.c_str());
    const unsigned dummies = GetPrivateProfileIntA("limits", "dummies", 0, path.c_str());
    if (built == 0 && dummies == 0) {
        return;
    }
    const unsigned running = gLimitsRaised ? kDummyPool : kDummyPoolStock;
    char line[300];
    if (dummies > running || built > running) {
        std::snprintf(line, sizeof(line),
                      "limits: PROBLEM: the map was built for a dummy pool of %u and places "
                      "about %u dummies, but the running pool holds %u; the game will fail "
                      "loading it (install the runtime plugin that comes with the app)",
                      built, dummies, running);
    } else {
        std::snprintf(line, sizeof(line),
                      "limits: the map places about %u dummies (built for a pool of %u); "
                      "running pool %u: ok",
                      dummies, built, running);
    }
    Log(line);
}

void LoadMapSettings() {
    const std::string path = GameFolder() + kMapSettingsFile;
    gMap.present = GetFileAttributesA(path.c_str()) != INVALID_FILE_ATTRIBUTES;
    LoadStreamingSettings(path);
    if (!gMap.present) {
        Log("map settings: none (stock trains)");
        return;
    }
    gMap.freightOnly = GetPrivateProfileIntA("trains", "freight_only", 0, path.c_str()) != 0;
    gMap.boxcars = GetPrivateProfileIntA("trains", "boxcars", 0, path.c_str()) != 0;
    char text[32] = {};
    GetPrivateProfileStringA("trains", "max_speed_mps", "", text, sizeof(text), path.c_str());
    if (text[0] == '\0') {
        GetPrivateProfileStringA("trains", "max_speed", "0", text, sizeof(text), path.c_str());
    }
    gMap.maxSpeed = static_cast<float>(std::atof(text));
    if (gMap.freightOnly) {
        DWORD old = 0;
        VirtualProtect(kTrainSets, 16 * 16 * sizeof(int), PAGE_READWRITE, &old);
        // freight engine 537, freiflat 569, freibox 590
        const int f = 537, c = 569, b = gMap.boxcars ? 590 : 569;
        const int rows[5][6] = {{1, f, c, b, c, 0},   // engine + 3 (was streak + 2)
                                {2, f, b, c, 0, 0},   // engine + 2
                                {4, f, c, b, b, c},   // engine + 4
                                {5, f, b, c, b, 0},   // engine + 3
                                {7, f, c, c, 0, 0}};  // engine + 2
        for (const auto& row : rows) {
            int* set = kTrainSets[row[0]];
            for (int k = 0; k < 16; ++k) {
                set[k] = k < 5 ? row[k + 1] : 0;
            }
        }
        VirtualProtect(kTrainSets, 16 * 16 * sizeof(int), old, &old);
    }
    char line[400];
    std::snprintf(line, sizeof(line),
                  "map settings: %s freight_only=%d boxcars=%d max_speed_mps=%.1f "
                  "streaming memory_mb=%u reserve_mb=%u",
                  path.c_str(), gMap.freightOnly ? 1 : 0, gMap.boxcars ? 1 : 0, gMap.maxSpeed,
                  gStreamingMb, gReserveMb);
    Log(line);
    CheckMapLimits(path);
}

std::string TrainSetText(int set) {
    std::string out;
    for (int k = 0; k < 16 && kTrainSets[set][k] != 0; ++k) {
        out += (k ? "+" : "") + std::to_string(kTrainSets[set][k]);
    }
    return out;
}

float NodeDistance(const CTrainNode& node) { return node.m_nDistanceFromStart / 3.0f; }

void LogTracks(const char* when) {
    for (int t = 0; t < 4; ++t) {
        const unsigned n = NumTrackNodes[t];
        const CTrainNode* nodes = pTrackNodes[t];
        char line[300];
        if (nodes == nullptr || n == 0) {
            std::snprintf(line, sizeof(line), "tracks %s: track %d not loaded (nodes %u)", when, t,
                          n);
        } else {
            const CTrainNode& a = nodes[0];
            const CTrainNode& z = nodes[n - 1];
            std::snprintf(line, sizeof(line),
                          "tracks %s: track %d nodes %u first (%.2f, %.2f, %.2f) last (%.2f, "
                          "%.2f, %.2f) last distance %.1f m total %.1f m",
                          when, t, n, a.x / 8.0f, a.y / 8.0f, a.z / 8.0f, z.x / 8.0f, z.y / 8.0f,
                          z.z / 8.0f, NodeDistance(z), kTrackLength[t]);
        }
        Log(line);
    }
    std::string sets;
    for (int s = 0; s < 8; ++s) {
        sets += " " + std::to_string(s) + ":" + TrainSetText(s);
    }
    Log((std::string("train sets") + sets + "; random trains " +
         (CTrain::bDisableRandomTrains ? "DISABLED" : "enabled"))
            .c_str());
}

bool IsTrain(const CVehicle* v) { return v != nullptr && v->m_nVehicleSubClass == VEHICLE_TRAIN; }

// The track height under a carriage: the node z interpolated by rail distance.
bool TrackZAt(const CTrain* t, float& z) {
    const int track = t->m_nTrackId;
    if (track < 0 || track > 3 || pTrackNodes[track] == nullptr || NumTrackNodes[track] == 0) {
        return false;
    }
    const unsigned n = NumTrackNodes[track];
    const int i = t->m_nNodeIndex;
    if (i < 0 || static_cast<unsigned>(i) >= n) {
        return false;
    }
    const CTrainNode& a = pTrackNodes[track][i];
    const unsigned j = (static_cast<unsigned>(i) + 1) % n;
    const CTrainNode& b = pTrackNodes[track][j];
    const float da = NodeDistance(a);
    const float db = j == 0 ? kTrackLength[track] : NodeDistance(b);
    float f = db > da ? (t->m_fCurrentRailDistance - da) / (db - da) : 0.0f;
    f = f < 0.0f ? 0.0f : (f > 1.0f ? 1.0f : f);
    z = (a.z + (b.z - a.z) * f) / 8.0f;
    return true;
}

bool FiniteMatrix(CVehicle* v) {
    if (v->m_matrix == nullptr) {
        return false;
    }
    const CVector* parts[] = {&v->m_matrix->GetRight(), &v->m_matrix->GetForward(),
                              &v->m_matrix->GetUp(), &v->m_matrix->GetPosition()};
    for (const CVector* p : parts) {
        if (!std::isfinite(p->x) || !std::isfinite(p->y) || !std::isfinite(p->z)) {
            return false;
        }
    }
    return true;
}

// One line about a train set (given its first carriage).
std::string TrainText(CTrain* head) {
    std::string models;
    int carriages = 0;
    float bottomMinusTrack = 0.0f;
    bool haveTrack = false;
    for (CTrain* c = head; c != nullptr && carriages < 20; c = c->m_pNextCarriage) {
        models += (carriages ? "+" : "") + std::to_string(c->m_nModelIndex);
        if (carriages == 0) {
            float tz = 0.0f;
            CColModel* col = c->GetColModel();
            if (col != nullptr && TrackZAt(c, tz)) {
                bottomMinusTrack = c->GetPosition().z + col->m_boundBox.m_vecMin.z - tz;
                haveTrack = true;
            }
        }
        ++carriages;
    }
    const CVector p = head->GetPosition();
    const CVector cam = TheCamera.GetPosition();
    bool found = false;
    CEntity* surface = nullptr;
    const float ground = CWorld::FindGroundZFor3DCoord(p.x, p.y, p.z + 1.0f, &found, &surface);
    float tz = 0.0f;
    const bool haveTz = TrackZAt(head, tz);
    const CVector& f = head->GetForward();
    char line[600];
    std::snprintf(
        line, sizeof(line),
        "models=%s front=%d track=%d node=%d rail=%.1f speed=%.4f cruise=%d status=%d mission=%d "
        "stopped=%d stops=%d derailed=%d clockwise=%d pos=(%.1f, %.1f, %.2f) heading=%.0f "
        "cam_dist=%.0f track_z=%s%.2f ground_z=%s%.2f wheels_minus_track=%s%.2f matrix=%s "
        "driver=%d",
        models.c_str(), static_cast<int>(head->m_nTrainFlags.bIsFrontCarriage),
        static_cast<int>(head->m_nTrackId), static_cast<int>(head->m_nNodeIndex),
        head->m_fCurrentRailDistance, head->m_fTrainSpeed,
        static_cast<int>(head->m_autoPilot.m_nCruiseSpeed), static_cast<int>(head->m_nStatus),
        static_cast<int>(head->m_nTrainFlags.bMissionTrain),
        static_cast<int>(head->m_nTrainFlags.bStoppedAtStation),
        static_cast<int>(head->m_nTrainFlags.bStopsAtStations),
        static_cast<int>(head->m_nTrainFlags.bNotOnARailRoad),
        static_cast<int>(head->m_nTrainFlags.bClockwiseDirection), p.x, p.y, p.z,
        std::atan2(-f.x, f.y) * 57.29578f,
        std::sqrt((p.x - cam.x) * (p.x - cam.x) + (p.y - cam.y) * (p.y - cam.y)),
        haveTz ? "" : "none ", haveTz ? tz : 0.0f, found ? "" : "none ", found ? ground : 0.0f,
        haveTrack ? "" : "none ", bottomMinusTrack, FiniteMatrix(head) ? "ok" : "NAN",
        head->m_pDriver != nullptr ? (head->m_pDriver == FindPlayerPed() ? 2 : 1) : 0);
    return line;
}

// Watches every train: spawn and removal events, a line per set once a second (test
// mode), a measured speed from the first carriage's movement, and the speed cap.
class TrainMonitor {
public:
    void OnProcess(bool logging) {
        if (!tracksLogged_ && FindPlayerPed() != nullptr) {
            tracksLogged_ = true;
            LogTracks("in game");
        }
        const unsigned now = CTimer::m_snTimeInMilliseconds;
        {
            // The game's random train generator state (DoTrainGenerationAndRemoval):
            // logged when it changes (test mode), to see why a train does or does not
            // appear; its age drives RequestStuckTrainModels in every launch.
            const unsigned gen[5] = {CTrain::GenTrain_Status, CTrain::GenTrain_Track,
                                     CTrain::GenTrain_TrainConfig, CTrain::GenTrain_GenerationNode,
                                     CTrain::GenTrain_Direction};
            const bool changed = std::memcmp(gen, lastGen_, sizeof(gen)) != 0;
            if (changed) {
                std::memcpy(lastGen_, gen, sizeof(gen));
                genSince_ = now;
            }
            if (changed && logging) {
                const CVector cam = TheCamera.GetPosition();
                char line[240];
                std::snprintf(line, sizeof(line),
                              "train generator: status=%u track=%u config=%u node=%u dir=%u "
                              "disabled=%d camera=(%.0f, %.0f) t=%u",
                              gen[0], gen[1], gen[2], gen[3], gen[4],
                              CTrain::bDisableRandomTrains ? 1 : 0, cam.x, cam.y, now);
                Log(line);
            }
        }
        RequestStuckTrainModels(now);
        std::vector<CTrain*> heads;
        auto* pool = CPools::ms_pVehiclePool;
        for (int i = 0; pool != nullptr && i < pool->m_nSize; ++i) {
            CVehicle* v = pool->GetAt(i);
            if (!IsTrain(v)) {
                continue;
            }
            CTrain* t = static_cast<CTrain*>(v);
            if (gMap.maxSpeed > 0.0f && !t->m_nTrainFlags.bMissionTrain &&
                t->m_nStatus != STATUS_PLAYER) {
                // Random trains only: the cruise speed every carriage carries, and the
                // current speed (cruise units / 50 per frame step) held under it.
                const int cap = static_cast<int>(gMap.maxSpeed + 0.5f);
                if (t->m_autoPilot.m_nCruiseSpeed > cap) {
                    t->m_autoPilot.m_nCruiseSpeed = static_cast<char>(cap);
                }
                const float top = gMap.maxSpeed / 50.0f;
                if (t->m_fTrainSpeed > top) {
                    t->m_fTrainSpeed = top;
                } else if (t->m_fTrainSpeed < -top) {
                    t->m_fTrainSpeed = -top;
                }
            }
            if (t->m_pPrevCarriage == nullptr) {
                heads.push_back(t);
            }
        }
        for (CTrain* h : heads) {
            bool known = false;
            for (const Seen& s : seen_) {
                known = known || s.head == h;
            }
            if (!known) {
                seen_.push_back({h, now, h->GetPosition(), now, h->GetPosition()});
                if (logging) {
                    Log(("train new: " + TrainText(h)).c_str());
                }
            }
        }
        for (std::size_t k = 0; k < seen_.size();) {
            bool alive = false;
            for (CTrain* h : heads) {
                alive = alive || h == seen_[k].head;
            }
            if (alive) {
                ++k;
                continue;
            }
            if (logging) {
                const CVector cam = TheCamera.GetPosition();
                const CVector& p = seen_[k].framePos;
                char line[200];
                std::snprintf(line, sizeof(line),
                              "train gone after %.1f s, last at (%.1f, %.1f, %.1f), camera %.0f m "
                              "away (2-D)",
                              (now - seen_[k].born) / 1000.0f, p.x, p.y, p.z,
                              std::sqrt((p.x - cam.x) * (p.x - cam.x) +
                                        (p.y - cam.y) * (p.y - cam.y)));
                Log(line);
            }
            seen_.erase(seen_.begin() + static_cast<std::ptrdiff_t>(k));
        }
        const bool due = now >= nextLog_;
        if (due) {
            nextLog_ = now + 1000;
        }
        for (CTrain* h : heads) {
            for (Seen& s : seen_) {
                if (s.head != h) {
                    continue;
                }
                const CVector p = h->GetPosition();
                s.framePos = p;
                if (!due) {
                    continue;
                }
                const float dt = (now - s.lastTime) / 1000.0f;
                const float d = std::sqrt((p.x - s.lastPos.x) * (p.x - s.lastPos.x) +
                                          (p.y - s.lastPos.y) * (p.y - s.lastPos.y));
                if (logging) {
                    char head[80];
                    std::snprintf(head, sizeof(head), "train t=%.0f measured=%.1f m/s ",
                                  (now - s.born) / 1000.0f, dt > 0.05f ? d / dt : 0.0f);
                    Log((head + TrainText(h)).c_str());
                }
                s.lastPos = p;
                s.lastTime = now;
            }
        }
    }

    // The nearest carriage of any train to a point (2-D), or nullptr.
    static CTrain* Nearest(float x, float y, float& distance) {
        CTrain* best = nullptr;
        distance = 1e9f;
        auto* pool = CPools::ms_pVehiclePool;
        for (int i = 0; pool != nullptr && i < pool->m_nSize; ++i) {
            CVehicle* v = pool->GetAt(i);
            if (!IsTrain(v)) {
                continue;
            }
            const CVector p = v->GetPosition();
            const float d = std::sqrt((p.x - x) * (p.x - x) + (p.y - y) * (p.y - y));
            if (d < distance) {
                distance = d;
                best = static_cast<CTrain*>(v);
            }
        }
        return best;
    }

    static CTrain* Head(CTrain* t) {
        for (int k = 0; t != nullptr && t->m_pPrevCarriage != nullptr && k < 20; ++k) {
            t = t->m_pPrevCarriage;
        }
        return t;
    }

private:
    struct Seen {
        CTrain* head;
        unsigned born;
        CVector lastPos;
        unsigned lastTime;
        CVector framePos;
    };
    std::vector<Seen> seen_;
    unsigned lastGen_[5] = {~0u, ~0u, ~0u, ~0u, ~0u};
    unsigned genSince_ = 0;
    unsigned genAskedAt_ = 0;

    // The game's generator asks for a train set's models once (status 1) and then waits
    // for them. Seen in game on the Lock Haven map: the models never arrived and the
    // generator waited for good (20 minutes without a train). Asking
    // again with no flags was tried: the models loaded and were thrown out again (the
    // map's parked cars and traffic keep the streamer's vehicle slots full). So when it
    // has waited 3 s, ask again as GAME_REQUIRED: the few train models stay loaded.
    void RequestStuckTrainModels(unsigned now) {
        const unsigned status = CTrain::GenTrain_Status;
        const unsigned config = CTrain::GenTrain_TrainConfig;
        if (status != 1 || config >= 16 || now - genSince_ < 3000 || now - genAskedAt_ < 3000) {
            return;
        }
        genAskedAt_ = now;
        int asked = 0;
        for (int k = 0; k < 16 && kTrainSets[config][k] != 0; ++k) {
            const int id = kTrainSets[config][k];
            if (CStreaming::ms_aInfoForModel[id].m_nLoadState != 1) {
                CStreaming::RequestModel(id, 0x2);  // GAME_REQUIRED: not evicted again
                ++asked;
            }
        }
        char line[160];
        std::snprintf(line, sizeof(line),
                      "train generator: waited %.1f s for set %u, asked again for %d models",
                      (now - genSince_) / 1000.0f, config, asked);
        Log(line);
    }
    unsigned nextLog_ = 0;
    bool tracksLogged_ = false;
} trainMonitor;

// Level crossing state near a point: the barrier objects (models 1373 and 1374) with
// their forward and up vectors' z (the arm model turns the whole object), and every
// car within 40 m with whether the game would stop it for a crossing
// (CTrafficLights::ShouldCarStopForBridge, 0x49D420) and how far it stands from the
// point (a car within stand_m of the crossing point is counted as on the track).
std::string CrossingText(float x, float y, float standM) {
    int barriers = 0;
    std::string arms;
    auto* objects = CPools::ms_pObjectPool;
    for (int i = 0; objects != nullptr && i < objects->m_nSize; ++i) {
        CObject* o = objects->GetAt(i);
        if (o == nullptr || (o->m_nModelIndex != 1373 && o->m_nModelIndex != 1374)) {
            continue;
        }
        const CVector p = o->GetPosition();
        if ((p.x - x) * (p.x - x) + (p.y - y) * (p.y - y) > 40.0f * 40.0f) {
            continue;
        }
        ++barriers;
        char one[120];
        const CVector& f = o->GetForward();
        const CVector& u = o->GetUp();
        std::snprintf(one, sizeof(one), " %d@(%.1f,%.1f,%.1f) fwd_z=%.2f up_z=%.2f",
                      static_cast<int>(o->m_nModelIndex), p.x, p.y, p.z, f.z, u.z);
        if (arms.size() < 600) {
            arms += one;
        }
    }
    int cars = 0, stopping = 0, onTrack = 0, still = 0;
    std::string nearText;
    auto* pool = CPools::ms_pVehiclePool;
    for (int i = 0; pool != nullptr && i < pool->m_nSize; ++i) {
        CVehicle* v = pool->GetAt(i);
        if (v == nullptr || IsTrain(v)) {
            continue;
        }
        const CVector p = v->GetPosition();
        const float d = std::sqrt((p.x - x) * (p.x - x) + (p.y - y) * (p.y - y));
        if (d > 40.0f) {
            continue;
        }
        ++cars;
        const bool stop = plugin::CallAndReturn<bool, 0x49D420, CVehicle*>(v);
        const float sp = v->m_vecMoveSpeed.Magnitude() * 50.0f;
        stopping += stop ? 1 : 0;
        onTrack += d < standM ? 1 : 0;
        still += sp < 0.5f ? 1 : 0;
        if (nearText.size() < 900) {
            char one[96];
            std::snprintf(one, sizeof(one), " [%d d=%.1f v=%.1f stop=%d]",
                          static_cast<int>(v->m_nModelIndex), d, sp, stop ? 1 : 0);
            nearText += one;
        }
    }
    float td = 0.0f;
    CTrain* t = TrainMonitor::Nearest(x, y, td);
    char line[900];
    std::snprintf(line, sizeof(line),
                  "train %s%.0f m; barriers %d:%s; cars within 40 m %d, %d stopping for the "
                  "crossing, %d standing still, %d within %.0f m of the point:",
                  t != nullptr ? "" : "none ", t != nullptr ? td : 0.0f, barriers, arms.c_str(),
                  cars, stopping, still, onTrack, standM);
    return line + nearText;
}

// What the player is doing, for the log and the reports.
std::string PlayerStatus() {
    CPlayerPed* ped = FindPlayerPed();
    if (ped == nullptr) {
        return "no player";
    }
    CVector pos = ped->GetPosition();
    const CVehicle* vehicle = ped->bInVehicle ? ped->m_pVehicle : nullptr;
    const CWanted* wanted = FindPlayerWanted();
    const CZone* zone = CTheZones::FindSmallestZoneForPosition(pos, false);
    char label[9] = "none";
    char key[9] = "none";
    if (zone != nullptr) {
        std::memcpy(label, zone->m_szLabel, 8);
        label[8] = '\0';
        std::memcpy(key, zone->m_szTextKey, 8);
        key[8] = '\0';
    }
    // The name the game would show for this zone, and the one the HUD holds now.
    const char* name = zone != nullptr ? TheText.Get(key) : nullptr;
    const char* hud = CHud::m_pZoneName;
    char line[600];
    std::snprintf(line, sizeof(line),
                  "player=(%.1f, %.1f, %.1f) heading=%.0f health=%.0f pedstate=%d "
                  "playerstate=%d logic=%d vehicle=%d wanted=%u zone=%s zonekey=%s "
                  "zonename=\"%s\" hudzone=\"%s\" level=%d stat181=%.0f "
                  "clock=%02d:%02d timer=%u area=%d money=%d weapon=%d ammo=%u",
                  pos.x, pos.y, pos.z, ped->GetHeading() * 57.29578f, ped->m_fHealth,
                  static_cast<int>(ped->m_ePedState),
                  static_cast<int>(CWorld::Players[0].m_nPlayerState),
                  static_cast<int>(CGameLogic::GameState),
                  vehicle != nullptr ? static_cast<int>(vehicle->m_nModelIndex) : -1,
                  wanted != nullptr ? wanted->m_nWantedLevel : 0u, PlainText(label, 8).c_str(),
                  PlainText(key, 8).c_str(), PlainText(name != nullptr ? name : "", 40).c_str(),
                  PlainText(hud != nullptr ? hud : "", 40).c_str(),
                  static_cast<int>(CTheZones::GetLevelFromPosition(&pos)),
                  CStats::GetStatValue(181), CClock::ms_nGameClockHours,
                  CClock::ms_nGameClockMinutes, CTimer::m_snTimeInMilliseconds,
                  static_cast<int>(ped->m_nAreaCode), CWorld::Players[0].m_nMoney,
                  static_cast<int>(ped->m_aWeapons[ped->m_nSelectedWepSlot].m_eWeaponType),
                  ped->m_aWeapons[ped->m_nSelectedWepSlot].m_nAmmoTotal);
    return line;
}

// ---- Pad presses and script state (shop tests) ----------------------------------------

// A pad button held for the shop tests: set after the game reads the pads and before
// the scripts run (processScriptsEvent.before), so IS_BUTTON_PRESSED and the menus
// see it. Button numbers are the script's (CControllerState order: 15 triangle,
// 16 cross, 8 d-pad up, 9 d-pad down).
struct PadPress {
    int button = -1;
    short value = 255;
    unsigned until = 0;
    int frames = 0;
    int button2 = -1;     // aimfire: a second button held from `from2` until `until`
    unsigned from2 = 0;
};
PadPress gPadPress;

void ApplyPadPress() {
    if (gPadPress.button < 0) {
        return;
    }
    if (CTimer::m_snTimeInMilliseconds >= gPadPress.until) {
        gPadPress.button = -1;
        gPadPress.button2 = -1;
        return;
    }
    short* state = reinterpret_cast<short*>(&CPad::GetPad(0)->NewState);
    state[gPadPress.button] = gPadPress.value;
    if (gPadPress.button2 >= 0 && CTimer::m_snTimeInMilliseconds >= gPadPress.from2) {
        state[gPadPress.button2] = gPadPress.value;
    }
    ++gPadPress.frames;
    if (gPadPress.frames == 1) {
        char line[96];
        std::snprintf(line, sizeof(line), "pad: button %d set to %d before the scripts ran",
                      gPadPress.button, gPadPress.value);
        Log(line);
    }
}

// A keyboard key held for the shop tests, written into the game's own keyboard state
// (CPad::TempKeyState at 0xB72CB0, gta-reversed Pad.h), which the game copies and
// maps to the pad as if the key were pressed: the menus see a fresh press.
CKeyboardState& TempKeyState = *reinterpret_cast<CKeyboardState*>(0xB72CB0);

short* KeyField(const std::string& name) {
    CKeyboardState& k = TempKeyState;
    if (name == "space") return &k.standardKeys[' '];
    if (name == "enter") return &k.extenter;
    if (name == "tab") return &k.tab;  // the stock "buy property" key
    if (name == "esc") return &k.esc;
    if (name == "back") return &k.back;
    if (name == "up") return &k.up;
    if (name == "down") return &k.down;
    if (name == "left") return &k.left;
    if (name == "right") return &k.right;
    if (name.size() == 1) return &k.standardKeys[static_cast<unsigned char>(name[0])];
    return nullptr;
}

// Test mode: load a save from the start-up main menu (docs/spikes/37). With a file
// saearth-menuload beside the exe (it holds the slot number) autostart does not start a
// new game. At the main menu the plugin works the menu with key presses written into
// the game's keyboard state, as a player would: Enter on Start Game, Down, Enter on
// Load Game, Down to the slot, Enter, Down to Yes, Enter. Pictures of the slot list and the question go to saearth-shots.
const char kMenuLoadFile[] = "saearth-menuload";

int MenuLoadSlot() {
    std::ifstream file(GameFolder() + kMenuLoadFile);
    int slot = 0;
    if (!(file >> slot) || slot < 1 || slot > 8) {
        return 0;
    }
    return slot;
}

struct MenuLoadStepDef {
    char action;  // 'S' open the load page, 'D' key down, 'U' key up, 'P' picture, 'W' wait
    const char* arg;
    int frames;   // frames to wait after the action
};

std::vector<MenuLoadStepDef> gMenuLoadSteps;
std::size_t gMenuLoadNext = 0;
int gMenuLoadWait = 0;

void MenuLoadStep() {
    if (gMenuLoadSlot <= 0 || gGameState != 7 || !FrontEndMenuManager.m_bMenuActive ||
        gMenuLoadNext >= gMenuLoadSteps.size()) {
        return;
    }
    if (gMenuLoadWait > 0) {
        --gMenuLoadWait;
        return;
    }
    const MenuLoadStepDef& step = gMenuLoadSteps[gMenuLoadNext++];
    gMenuLoadWait = step.frames;
    char line[160];
    switch (step.action) {
    case 'S':
        FrontEndMenuManager.SwitchToNewScreen(9);  // SCREEN_LOAD_GAME, "Select save file to load:"
        Log("menu load: Load Game page opened");
        break;
    case 'D':
        *KeyField(step.arg) = 255;
        break;
    case 'U':
        *KeyField(step.arg) = 0;
        std::snprintf(line, sizeof(line), "menu load: key %s pressed (page %d, item %d)", step.arg,
                      static_cast<int>(FrontEndMenuManager.m_nCurrentMenuPage),
                      static_cast<int>(FrontEndMenuManager.m_nCurrentMenuEntry));
        Log(line);
        break;
    case 'P': {
        CreateDirectoryA((GameFolder() + kShotsFolder).c_str(), nullptr);
        const std::string path = GameFolder() + kShotsFolder + "\\" + step.arg + ".bmp";
        const bool ok = SaveBackBuffer(path);
        std::snprintf(line, sizeof(line), "menu load: picture %s %s", step.arg, ok ? "saved" : "FAILED");
        Log(line);
        break;
    }
    default:
        break;
    }
}

void PrepareMenuLoad() {
    gMenuLoadSlot = MenuLoadSlot();
    if (gMenuLoadSlot <= 0) {
        return;
    }
    // Main menu: Enter on Start Game, Down to Load Game, Enter: the Load Game page, its
    // slots read by the game itself on the way.
    gMenuLoadSteps.push_back({'W', "", 240});
    gMenuLoadSteps.push_back({'P', "menuload_main", 20});
    gMenuLoadSteps.push_back({'D', "enter", 6});
    gMenuLoadSteps.push_back({'U', "enter", 60});
    gMenuLoadSteps.push_back({'P', "menuload_game", 20});
    gMenuLoadSteps.push_back({'D', "down", 6});
    gMenuLoadSteps.push_back({'U', "down", 40});
    gMenuLoadSteps.push_back({'D', "enter", 6});
    gMenuLoadSteps.push_back({'U', "enter", 90});
    for (int i = 1; i < gMenuLoadSlot; ++i) {
        gMenuLoadSteps.push_back({'D', "down", 6});
        gMenuLoadSteps.push_back({'U', "down", 40});
    }
    gMenuLoadSteps.push_back({'P', "menuload_list", 20});
    gMenuLoadSteps.push_back({'D', "enter", 6});
    gMenuLoadSteps.push_back({'U', "enter", 90});
    gMenuLoadSteps.push_back({'P', "menuload_ask", 20});
    gMenuLoadSteps.push_back({'D', "down", 6});
    gMenuLoadSteps.push_back({'U', "down", 40});
    gMenuLoadSteps.push_back({'P', "menuload_yes", 20});
    gMenuLoadSteps.push_back({'D', "enter", 6});
    gMenuLoadSteps.push_back({'U', "enter", 60});
    gMenuLoadSteps.push_back({'P', "menuload_after", 0});
    char line[96];
    std::snprintf(line, sizeof(line), "menu load: slot %d from the start-up menu, no new game", gMenuLoadSlot);
    Log(line);
}

// Test mode: menu key steps (docs/spikes/48-redefine-controls-crash.md). A list of
// tokens worked through in the menu drawing event, as a player would press keys: a key
// name (up, down, left, right, enter, esc, space, back, tab or one character) is held 6
// frames and released for 40; "pic:<label>" saves a picture; "wait:<frames>" waits;
// "close" asks the menu to shut. The page and entry are logged after every key and on
// every page change. From the shot command "menu <name> <tokens...>" (the pause menu,
// opened as the pausemap command opens it) or, at the start-up menu, from the file
// saearth-menukeys beside the exe (tokens separated by blanks; no game is started).
const char kMenuKeysFile[] = "saearth-menukeys";
std::vector<std::string> gMenuTokens;
std::size_t gMenuTokenNext = 0;
int gMenuTokenWait = 0;
int gMenuKeyHeld = 0;  // frames the current key is still held
std::string gMenuKeyName;
std::string gMenuLabel = "menu";
bool gMenuRunning = false;
bool gMenuDone = false;
int gMenuLastPage = -99;

void MenuLogPage(const std::string& why) {
    char line[200];
    std::snprintf(line, sizeof(line), "menu %s: %s, page %d entry %d", gMenuLabel.c_str(),
                  why.c_str(), static_cast<int>(FrontEndMenuManager.m_nCurrentMenuPage),
                  static_cast<int>(FrontEndMenuManager.m_nCurrentMenuEntry));
    Log(line);
}

void MenuKeysStep() {
    if (!gMenuRunning || !FrontEndMenuManager.m_bMenuActive) {
        return;
    }
    if (FrontEndMenuManager.m_nCurrentMenuPage != gMenuLastPage) {
        gMenuLastPage = FrontEndMenuManager.m_nCurrentMenuPage;
        MenuLogPage("page change");
    }
    if (gMenuKeyHeld > 0) {
        if (--gMenuKeyHeld == 0) {
            short* key = KeyField(gMenuKeyName);
            if (key != nullptr) {
                *key = 0;
            }
            MenuLogPage("key " + gMenuKeyName + " released");
            gMenuTokenWait = 40;
        }
        return;
    }
    if (gMenuTokenWait > 0) {
        --gMenuTokenWait;
        return;
    }
    if (gMenuTokenNext >= gMenuTokens.size()) {
        gMenuRunning = false;
        gMenuDone = true;
        MenuLogPage("steps done");
        return;
    }
    const std::string token = gMenuTokens[gMenuTokenNext++];
    if (token.rfind("pic:", 0) == 0) {
        CreateDirectoryA((GameFolder() + kShotsFolder).c_str(), nullptr);
        const std::string path = GameFolder() + kShotsFolder + "\\" + token.substr(4) + ".bmp";
        const bool ok = SaveBackBuffer(path);
        MenuLogPage("picture " + token.substr(4) + (ok ? " saved" : " FAILED"));
        gMenuTokenWait = 10;
    } else if (token.rfind("wait:", 0) == 0) {
        gMenuTokenWait = std::atoi(token.c_str() + 5);
    } else if (token == "close") {
        FrontEndMenuManager.m_bShutDownFrontEndRequested = true;
        MenuLogPage("close asked for");
        gMenuTokenWait = 30;
    } else {
        short* key = KeyField(token);
        if (key == nullptr) {
            MenuLogPage("unknown token " + token);
            return;
        }
        gMenuKeyName = token;
        *key = 255;
        gMenuKeyHeld = 6;
        MenuLogPage("key " + token + " down");
    }
}

void StartMenuKeys(const std::string& label, const std::vector<std::string>& tokens) {
    gMenuTokens = tokens;
    gMenuTokenNext = 0;
    gMenuTokenWait = 60;
    gMenuKeyHeld = 0;
    gMenuLabel = label;
    gMenuRunning = true;
    gMenuDone = false;
    gMenuLastPage = -99;
}

void PrepareMenuKeys() {
    std::ifstream file(GameFolder() + kMenuKeysFile);
    if (!file) {
        return;
    }
    std::vector<std::string> tokens;
    std::string token;
    while (file >> token) {
        tokens.push_back(token);
    }
    gMenuKeysStartup = true;
    StartMenuKeys("startup", tokens);
    gMenuTokenWait = 240;
    char line[96];
    std::snprintf(line, sizeof(line), "menu keys: %u steps at the start-up menu, no new game",
                  static_cast<unsigned>(tokens.size()));
    Log(line);
}

// Script globals the shop scripts share with the main script, the running scripts,
// and the player's weapons: one log line each.
std::string ScriptText(int offset, int length) {
    std::string out;
    for (int k = 0; k < length; ++k) {
        const char c = CTheScripts::ScriptSpace[offset + k];
        if (c == 0) {
            break;
        }
        out += (c >= 32 && c < 127) ? c : '?';
    }
    return out;
}

int ScriptInt(int offset) {
    int value = 0;
    std::memcpy(&value, CTheScripts::ScriptSpace + offset, sizeof(value));
    return value;
}

float ScriptFloat(int offset) {
    float value = 0.0f;
    std::memcpy(&value, CTheScripts::ScriptSpace + offset, sizeof(value));
    return value;
}


// ---- Pickups, collectibles, stunt jumps and tags (docs/spikes/25-pickups-in-game.md) ----
// Read only: nothing here files a report.

// CTagManager statics (gta-reversed TagManager.h; plugin-sdk declares but does not
// define them).
struct TagDescRaw {
    CEntity* entity;
    unsigned char alpha;
};
TagDescRaw* const gTagDesc = reinterpret_cast<TagDescRaw*>(0xA9A8C0);
int& gNumTags = *reinterpret_cast<int*>(0xA9AD70);
int& gNumTagged = *reinterpret_cast<int*>(0xA9AD74);

// Stats, money, health, armour, the selected weapon, the tag and stunt jump counters.
std::string CollectibleStatus(const std::string& ids) {
    std::string out;
    std::istringstream list(ids);
    std::string item;
    while (std::getline(list, item, ',')) {
        if (item.empty()) {
            continue;
        }
        const int id = std::atoi(item.c_str());
        char part[48];
        std::snprintf(part, sizeof(part), "stat%d=%g ", id,
                      CStats::GetStatValue(static_cast<unsigned short>(id)));
        out += part;
    }
    CPlayerPed* ped = FindPlayerPed();
    int jumps = 0;
    if (CStuntJumpManager::mp_poolStuntJumps != nullptr) {
        for (int i = 0; i < CStuntJumpManager::mp_poolStuntJumps->m_nSize; ++i) {
            jumps += CStuntJumpManager::mp_poolStuntJumps->GetAt(i) != nullptr ? 1 : 0;
        }
    }
    const int weapon =
        ped != nullptr ? static_cast<int>(ped->m_aWeapons[ped->m_nSelectedWepSlot].m_eWeaponType)
                       : -1;
    const unsigned ammo = ped != nullptr ? ped->m_aWeapons[ped->m_nSelectedWepSlot].m_nAmmoTotal : 0u;
    char line[400];
    std::snprintf(line, sizeof(line),
                  "money=%d health=%.0f armour=%.0f weapon=%d ammo=%u tags=%d tagged=%d "
                  "jumps=%d (pool %d) jumps_done=%u jump_state=%d",
                  CWorld::Players[0].m_nMoney, ped != nullptr ? ped->m_fHealth : -1.0f,
                  ped != nullptr ? ped->m_fArmour : -1.0f, weapon, ammo, gNumTags, gNumTagged,
                  CStuntJumpManager::m_iNumJumps, jumps, CStuntJumpManager::m_iNumCompleted,
                  static_cast<int>(CStuntJumpManager::m_jumpState));
    return out + line;
}

// Every pickup within radius of the player (and the count of live pickups).
std::string PickupsNear(float radius) {
    CPlayerPed* ped = FindPlayerPed();
    const CVector p = ped != nullptr ? ped->GetPosition() : CVector(0.0f, 0.0f, 0.0f);
    int live = 0;
    std::string listed;
    const unsigned now = CTimer::m_snTimeInMilliseconds;
    for (int i = 0; i < 620; ++i) {
        CPickup& k = CPickups::aPickUps[i];
        if (k.m_nPickupType == 0) {
            continue;
        }
        ++live;
        const float x = k.m_vecPos.x / 8.0f, y = k.m_vecPos.y / 8.0f, z = k.m_vecPos.z / 8.0f;
        const float d =
            std::sqrt((x - p.x) * (x - p.x) + (y - p.y) * (y - p.y) + (z - p.z) * (z - p.z));
        if (d > radius) {
            continue;
        }
        char part[260];
        std::snprintf(part, sizeof(part),
                      " [%d type=%d model=%d ammo=%u at (%.1f, %.1f, %.1f) %.1f m disabled=%d "
                      "visible=%d object=%d regen_in=%d ms]",
                      i, static_cast<int>(k.m_nPickupType), static_cast<int>(k.m_nModelIndex),
                      k.m_nAmmo, x, y, z, d, k.m_nFlags.bDisabled ? 1 : 0,
                      k.m_nFlags.bVisible ? 1 : 0, k.m_pObject != nullptr ? 1 : 0,
                      k.m_nRegenerationTime > now ? static_cast<int>(k.m_nRegenerationTime - now)
                                                  : 0);
        listed += part;
    }
    return "live=" + std::to_string(live) + listed;
}

// Stunt jumps whose start box centre is within radius of the player.
std::string JumpsNear(float radius) {
    CPlayerPed* ped = FindPlayerPed();
    const CVector p = ped != nullptr ? ped->GetPosition() : CVector(0.0f, 0.0f, 0.0f);
    std::string out;
    if (CStuntJumpManager::mp_poolStuntJumps == nullptr) {
        return "no pool";
    }
    for (int i = 0; i < CStuntJumpManager::mp_poolStuntJumps->m_nSize; ++i) {
        CStuntJump* j = CStuntJumpManager::mp_poolStuntJumps->GetAt(i);
        if (j == nullptr) {
            continue;
        }
        const CVector a = j->start.m_vecMin, b = j->start.m_vecMax;
        const float cx = (a.x + b.x) / 2.0f, cy = (a.y + b.y) / 2.0f;
        if (std::hypot(cx - p.x, cy - p.y) > radius) {
            continue;
        }
        const CVector e = j->end.m_vecMin, f = j->end.m_vecMax;
        char part[400];
        std::snprintf(part, sizeof(part),
                      " [%d start (%.1f, %.1f, %.1f)-(%.1f, %.1f, %.1f) end (%.1f, %.1f, %.1f)-"
                      "(%.1f, %.1f, %.1f) camera (%.1f, %.1f, %.1f) reward=%d found=%d done=%d]",
                      i, a.x, a.y, a.z, b.x, b.y, b.z, e.x, e.y, e.z, f.x, f.y, f.z, j->camera.x,
                      j->camera.y, j->camera.z, j->reward, j->found ? 1 : 0, j->done ? 1 : 0);
        out += part;
    }
    return out.empty() ? std::string("none near") : out;
}

// Registered tags within radius of the player: model, position, facing, alpha.
std::string TagsNear(float radius) {
    CPlayerPed* ped = FindPlayerPed();
    const CVector p = ped != nullptr ? ped->GetPosition() : CVector(0.0f, 0.0f, 0.0f);
    std::string out;
    for (int i = 0; i < gNumTags && i < 150; ++i) {
        CEntity* e = gTagDesc[i].entity;
        if (e == nullptr) {
            continue;
        }
        const CVector q = e->GetPosition();
        const float d = std::hypot(q.x - p.x, q.y - p.y);
        if (d > radius) {
            continue;
        }
        CVector xaxis(1.0f, 0.0f, 0.0f);
        if (e->m_matrix != nullptr) {
            xaxis = e->m_matrix->right;
        }
        char part[220];
        std::snprintf(part, sizeof(part),
                      " [%d model=%d at (%.2f, %.2f, %.2f) %.1f m x_axis=(%.2f, %.2f) alpha=%d]",
                      i, static_cast<int>(e->m_nModelIndex), q.x, q.y, q.z, d, xaxis.x, xaxis.y,
                      static_cast<int>(gTagDesc[i].alpha));
        out += part;
    }
    return out.empty() ? std::string("none near") : out;
}

// The spot the stock gun and food shop scripts wait for the player to stand still on
// (script globals 2712, 2716, 2720: the counter).
CVector ShopCounter(int base = 2712) {
    return CVector(ScriptFloat(base), ScriptFloat(base + 4), ScriptFloat(base + 8));
}

std::string ScriptState() {
    std::string out = "loaded_shop=\"" + ScriptText(2824, 8) + "\" door_used=\"" +
                      ScriptText(5008, 16) + "\"";
    char nums[300];
    const CVector counter = ShopCounter();
    std::snprintf(nums, sizeof(nums),
                  " area_var=%d entered=%d running=%d closed=%d dm=%d,%d tier=%d menu=%d "
                  "counter=(%.2f, %.2f, %.2f)",
                  ScriptInt(5000), ScriptInt(5004), ScriptInt(5044), ScriptInt(4996),
                  ScriptInt(5024), ScriptInt(5028), ScriptInt(2388), ScriptInt(9672),
                  counter.x, counter.y, counter.z);
    out += nums;
    // The weather (docs/spikes/32): old and new type, forced type, list position.
    std::snprintf(nums, sizeof(nums), " weather=%d>%d forced=%d list=%u",
                  CWeather::OldWeatherType, CWeather::NewWeatherType,
                  CWeather::ForcedWeatherType, CWeather::WeatherTypeInList);
    out += nums;
    char head[64];
    std::snprintf(head, sizeof(head), " controls_disabled=%d active_head=%p scripts=",
                  CPad::GetPad(0)->DisablePlayerControls ? 1 : 0,
                  static_cast<void*>(CTheScripts::pActiveScripts));
    out += head;
    int count = 0;
    for (CRunningScript* script = CTheScripts::pActiveScripts; script != nullptr && count < 80;
         script = script->m_pNext, ++count) {
        char name[9] = {};
        std::memcpy(name, script->m_szName, 8);
        out += (count ? "," : "") + PlainText(name, 8);
    }
    CPlayerPed* ped = FindPlayerPed();
    if (ped != nullptr) {
        out += " weapons=";
        for (int k = 0; k < 13; ++k) {
            const CWeapon& w = ped->m_aWeapons[k];
            if (w.m_eWeaponType != 0) {
                char item[32];
                std::snprintf(item, sizeof(item), "%d:%u ", static_cast<int>(w.m_eWeaponType),
                              w.m_nAmmoTotal);
                out += item;
            }
        }
    }
    return out;
}

// ---- Collision probes ---------------------------------------------------------------
// What the game's own collision tests find: line tests along a direction (each hit
// logged, the line carried on past it), vertical lines, and the entities whose
// collision box is near a point. Used by the shot-list commands rays, near and vscan
// and by the "what is ahead" key. The game keeps only a hash of model names, so lines
// carry the model id; map ids to names with the IDE files.

const char* EntityTypeName(const CEntity* e) {
    switch (e->m_nType) {
        case ENTITY_TYPE_BUILDING: return "building";
        case ENTITY_TYPE_VEHICLE: return "vehicle";
        case ENTITY_TYPE_PED: return "ped";
        case ENTITY_TYPE_OBJECT: return "object";
        case ENTITY_TYPE_DUMMY: return "dummy";
        default: return "other";
    }
}

// One entity: type, model, position, whether it is drawn now, its LOD, draw distance,
// placement file index and its collision (box in world terms, shape counts).
std::string EntityInfo(CEntity* e) {
    if (e == nullptr) {
        return "entity=none";
    }
    const CVector p = e->GetPosition();
    CBaseModelInfo* mi = CModelInfo::GetModelInfo(e->m_nModelIndex);
    const float draw = mi != nullptr ? mi->m_fDrawDistance : -1.0f;
    const unsigned key = mi != nullptr ? mi->m_nKey : 0u;
    int lod = -1;
    if (e->m_nType == ENTITY_TYPE_BUILDING && e->m_pLod != nullptr &&
        reinterpret_cast<unsigned>(e->m_pLod) > 0x10000u) {
        lod = e->m_pLod->m_nModelIndex;
    }
    char col[200] = "col=none";
    CColModel* cm = mi != nullptr ? mi->m_pColModel : nullptr;
    if (cm != nullptr) {
        const CVector& lo = cm->m_boundBox.m_vecMin;
        const CVector& hi = cm->m_boundBox.m_vecMax;
        const CCollisionData* d = cm->m_pColData;
        std::snprintf(col, sizeof(col),
                      "colbox=(%.1f..%.1f, %.1f..%.1f, %.1f..%.1f) spheres=%d boxes=%d faces=%d",
                      p.x + lo.x, p.x + hi.x, p.y + lo.y, p.y + hi.y, p.z + lo.z, p.z + hi.z,
                      d != nullptr ? d->m_nNumSpheres : -1, d != nullptr ? d->m_nNumBoxes : -1,
                      d != nullptr ? d->m_nNumTriangles : -1);
    }
    char line[420];
    std::snprintf(line, sizeof(line),
                  "%s model=%d key=%08X pos=(%.1f, %.1f, %.1f) drawn=%d visible=%d collides=%d "
                  "area=%d ipl=%d lod=%d draw=%.0f big=%d %s",
                  EntityTypeName(e), static_cast<int>(e->m_nModelIndex), key, p.x, p.y, p.z,
                  e->m_pRwObject != nullptr ? 1 : 0, e->bIsVisible ? 1 : 0,
                  e->bUsesCollision ? 1 : 0, static_cast<int>(e->m_nAreaCode),
                  static_cast<int>(e->m_nIplIndex), lod, draw, e->bIsBIGBuilding ? 1 : 0, col);
    return line;
}

struct RayHit {
    float distance;
    CVector point;
    CVector normal;
    int surface;
    CEntity* entity;
};

// Every hit along a line, nearest first: the line test returns the nearest hit only,
// so it is repeated from just past each hit.
std::vector<RayHit> HitsAlong(const CVector& from, const CVector& to, bool buildings,
                              bool vehicles, bool peds, bool objects, bool dummies,
                              int maxHits = 6) {
    std::vector<RayHit> hits;
    CVector dir = to - from;
    const float length = dir.Magnitude();
    if (length <= 0.0f) {
        return hits;
    }
    dir *= 1.0f / length;
    float travelled = 0.0f;
    CVector start = from;
    for (int i = 0; i < maxHits && travelled < length; ++i) {
        CColPoint point;
        CEntity* entity = nullptr;
        if (!CWorld::ProcessLineOfSight(start, to, point, entity, buildings, vehicles, peds,
                                        objects, dummies, false, false, false)) {
            break;
        }
        const CVector d = point.m_vecPoint - from;
        const float along = d.x * dir.x + d.y * dir.y + d.z * dir.z;
        hits.push_back({along, point.m_vecPoint, point.m_vecNormal,
                        static_cast<int>(point.m_nSurfaceTypeB), entity});
        travelled = along + 0.05f;
        start = from + dir * travelled;
    }
    return hits;
}

std::string HitText(const RayHit& h) {
    char line[600];
    std::snprintf(line, sizeof(line),
                  "hit at %.2f m point=(%.2f, %.2f, %.2f) normal=(%.2f, %.2f, %.2f) surface=%d %s",
                  h.distance, h.point.x, h.point.y, h.point.z, h.normal.x, h.normal.y, h.normal.z,
                  h.surface, EntityInfo(h.entity).c_str());
    return line;
}

// Game heading in degrees (0 north, 90 west) to a unit direction.
CVector HeadingDirection(float degrees) {
    const float r = degrees * 0.01745329f;
    return CVector(-std::sin(r), std::cos(r), 0.0f);
}

// A fan of lines from (x, y, z) at three heights above z: headings heading-spread to
// heading+spread every step degrees, plus (unless quiet) the four axis directions.
// Logs every hit with the prefix (quiet: only lines that hit). Peds are left out (the
// player stands at the start). Returns the first hit that is not ground (a normal
// steeper than 45 degrees) on the middle height straight ahead, if any.
bool RayFan(const std::string& prefix, float x, float y, float z, float heading, float length,
            float spread, float step, bool quiet, RayHit* ahead) {
    bool found = false;
    static const float kHeights[] = {0.4f, 1.0f, 2.0f};
    std::vector<float> headings;
    for (float a = -spread; a <= spread + 0.01f; a += (step > 0.0f ? step : 1000.0f)) {
        headings.push_back(heading + a);
    }
    const std::size_t fan = headings.size();
    if (!quiet) {
        for (float axis : {0.0f, 90.0f, 180.0f, 270.0f}) {
            headings.push_back(axis);
        }
    }
    int lines = 0, blocked = 0;
    for (float h : kHeights) {
        for (std::size_t i = 0; i < headings.size(); ++i) {
            const CVector from(x, y, z + h);
            const CVector to = from + HeadingDirection(headings[i]) * length;
            const auto hits = HitsAlong(from, to, true, true, false, true, true);
            ++lines;
            bool wall = false;
            for (const RayHit& hit : hits) {
                if (std::fabs(hit.normal.z) < 0.7071f) {
                    if (!wall && ahead != nullptr && !found && h == 1.0f &&
                        std::fabs(headings[i] - heading) < 0.01f) {
                        *ahead = hit;
                        found = true;
                    }
                    wall = true;
                }
            }
            blocked += wall ? 1 : 0;
            if (quiet && hits.empty()) {
                continue;
            }
            char head[200];
            std::snprintf(head, sizeof(head), "%s ray z+%.1f heading=%.0f%s: %zu hits%s",
                          prefix.c_str(), h, headings[i], i >= fan ? " (axis)" : "", hits.size(),
                          wall ? ", steep" : "");
            Log(head);
            for (const RayHit& hit : hits) {
                Log((prefix + "   " + HitText(hit)).c_str());
            }
        }
    }
    char summary[200];
    std::snprintf(summary, sizeof(summary),
                  "%s rays from (%.2f, %.2f, %.2f) heading %.0f, %.0f m: %d lines, %d with a "
                  "steep hit",
                  prefix.c_str(), x, y, z, heading, length, lines, blocked);
    Log(summary);
    return found;
}

// The entities whose collision box (in world terms) meets a cube around a point, from
// the game's own cube search; every pool type.
void LogNear(const std::string& prefix, float x, float y, float z, float radius) {
    const CVector a(x - radius, y - radius, z - radius);
    const CVector b(x + radius, y + radius, z + radius);
    static CEntity* found[512];
    short count = 0;
    CWorld::FindObjectsIntersectingCube(a, b, &count, 512, found, true, true, true, true, true);
    char head[160];
    std::snprintf(head, sizeof(head), "%s near (%.1f, %.1f, %.1f) within %.1f m: %d entities",
                  prefix.c_str(), x, y, z, radius, count);
    Log(head);
    for (short i = 0; i < count; ++i) {
        Log((prefix + "   " + EntityInfo(found[i])).c_str());
    }
}

// Vertical lines (buildings only, from z 1500 down to -100) every step metres from
// (x0, y0) to (x1, y1); logs every miss and a summary.
void VerticalScan(const std::string& prefix, float x0, float y0, float x1, float y1, float step) {
    const float dx = x1 - x0, dy = y1 - y0;
    const float length = std::sqrt(dx * dx + dy * dy);
    const int count = step > 0.0f ? static_cast<int>(length / step) + 1 : 1;
    int misses = 0;
    float lowest = 1e9f, highest = -1e9f;
    for (int i = 0; i < count; ++i) {
        const float t = count > 1 ? static_cast<float>(i) / (count - 1) : 0.0f;
        const float x = x0 + dx * t, y = y0 + dy * t;
        CColPoint point;
        CEntity* entity = nullptr;
        const bool hit = CWorld::ProcessVerticalLine(CVector(x, y, 1500.0f), -100.0f, point,
                                                     entity, true, false, false, false, false,
                                                     false, nullptr);
        if (!hit) {
            ++misses;
            char line[160];
            std::snprintf(line, sizeof(line), "%s vscan MISS at (%.3f, %.3f)", prefix.c_str(), x,
                          y);
            Log(line);
            continue;
        }
        lowest = point.m_vecPoint.z < lowest ? point.m_vecPoint.z : lowest;
        highest = point.m_vecPoint.z > highest ? point.m_vecPoint.z : highest;
    }
    char line[240];
    std::snprintf(line, sizeof(line),
                  "%s vscan (%.2f, %.2f) to (%.2f, %.2f) every %.2f m: %d lines, %d missed, "
                  "ground z %.1f..%.1f",
                  prefix.c_str(), x0, y0, x1, y1, step, count, misses, lowest, highest);
    Log(line);
}

// Vertical lines (buildings only, as vscan) every step metres from (x0, y0) to
// (x1, y1); logs the height and the face normal's vertical part of every hit, so the
// collision surface can be compared with the built mesh (road cross-sections).
void HeightLine(const std::string& prefix, float x0, float y0, float x1, float y1, float step) {
    const float dx = x1 - x0, dy = y1 - y0;
    const float length = std::sqrt(dx * dx + dy * dy);
    const int count = step > 0.0f ? static_cast<int>(length / step) + 1 : 1;
    for (int i = 0; i < count; ++i) {
        const float t = count > 1 ? static_cast<float>(i) / (count - 1) : 0.0f;
        const float x = x0 + dx * t, y = y0 + dy * t;
        CColPoint point;
        CEntity* entity = nullptr;
        const bool hit = CWorld::ProcessVerticalLine(CVector(x, y, 1500.0f), -100.0f, point,
                                                     entity, true, false, false, false, false,
                                                     false, nullptr);
        char line[200];
        if (hit) {
            std::snprintf(line, sizeof(line), "%s zline %d at (%.2f, %.2f) z=%.3f nz=%.4f surface=%d",
                          prefix.c_str(), i, x, y, point.m_vecPoint.z, point.m_vecNormal.z,
                          point.m_nSurfaceTypeB);
        } else {
            std::snprintf(line, sizeof(line), "%s zline %d at (%.2f, %.2f) MISS", prefix.c_str(),
                          i, x, y);
        }
        Log(line);
    }
}

// Puts the player, or the vehicle the player is in, at a place with the area loaded
// first: collision is requested and the scene loaded at the target while the player
// is held still there, then the ground is looked for and the player put just above it.
class Teleporter {
public:
    void Start(const Place& place, bool freeze) {
        if (FindPlayerPed() == nullptr) {
            return;
        }
        place_ = place;
        freeze_ = freeze;
        frames_ = 0;
        busy_ = true;
        // For "ground", wait high up (held still) until the ground is known.
        hold_ = place.ground ? 1000.0f : place.z;
        Move(hold_, true);
        plugin::Command<kRequestCollision>(place.x, place.y);
        plugin::Command<kLoadScene>(place.x, place.y, hold_);
    }

    bool Busy() const { return busy_; }
    const std::string& Result() const { return result_; }

    void Process() {
        if (!busy_) {
            return;
        }
        ++frames_;
        if (FindPlayerPed() == nullptr) {
            busy_ = false;
            return;
        }
        bool found = false;
        CEntity* surface = nullptr;
        // For "ground", look straight down, also a fraction of a metre to the side:
        // a line exactly on a terrain tile seam (x or y a multiple of 250) used to find
        // nothing, because the game treats a collision box as open at its faces; the
        // writer now pads the boxes (docs/spikes/13-invisible-walls.md), and the nudge
        // stays as a fallback for maps built before that. Lower starts are a further
        // fallback.
        float ground = 0.0f;
        float from = place_.z + 2.0f;
        if (place_.ground) {
            static const float kNudge[][2] = {{0.0f, 0.0f}, {0.4f, 0.3f}, {-0.4f, -0.3f}};
            for (float start = 1500.0f; !found && start > -150.0f;
                 start -= (start > 800.0f ? 350.0f : 50.0f)) {
                for (const auto& nudge : kNudge) {
                    from = start;
                    ground = CWorld::FindGroundZFor3DCoord(place_.x + nudge[0], place_.y + nudge[1],
                                                           from, &found, &surface);
                    if (found) {
                        break;
                    }
                }
            }
        } else {
            ground = CWorld::FindGroundZFor3DCoord(place_.x, place_.y, from, &found, &surface);
        }
        if (frames_ < 3 || (!found && frames_ < kMaxFrames)) {
            Move(hold_, true);  // stay where the scene is loading
            if (frames_ % 30 == 0) {
                plugin::Command<kRequestCollision>(place_.x, place_.y);
                plugin::Command<kLoadScene>(place_.x, place_.y, hold_);
            }
            return;
        }
        const float fallback = 300.0f;
        float z = place_.z;
        if (place_.ground) {
            z = (found ? ground : fallback) + place_.z + 0.3f;
        } else if (found && z < ground + 0.3f) {
            z = ground + 0.3f;
        }
        Move(z, freeze_);
        CPlayerPed* ped = FindPlayerPed();
        CVehicle* vehicle = ped->bInVehicle ? ped->m_pVehicle : nullptr;
        if (place_.hasHeading) {
            if (vehicle != nullptr) {
                plugin::Command<kSetCarHeading>(CPools::GetVehicleRef(vehicle), place_.heading);
            } else {
                plugin::Command<kSetCharHeading>(CPools::GetPedRef(ped), place_.heading);
            }
        }
        plugin::Command<kRestoreCameraJumpcut>();
        plugin::Command<kSetCameraBehindPlayer>();
        char line[320];
        std::snprintf(line, sizeof(line),
                      "teleport %s: to (%.1f, %.1f, %.1f), ground %s%.1f (looking down from "
                      "%.0f, surface model %d) after %u frames, %s%s",
                      place_.name.c_str(), place_.x, place_.y, z,
                      found ? "at " : "NOT FOUND, used ", found ? ground : fallback, from,
                      found && surface != nullptr ? static_cast<int>(surface->m_nModelIndex) : -1,
                      frames_,
                      vehicle != nullptr ? "with the vehicle" : "on foot",
                      freeze_ ? ", held still" : "");
        result_ = line;
        Log(line);
        overlay.Show(found ? place_.name : place_.name + " (no ground found)");
        busy_ = false;
    }

private:
    static constexpr unsigned kMaxFrames = 120;

    void Move(float z, bool still) {
        CPlayerPed* ped = FindPlayerPed();
        CVehicle* vehicle = ped->bInVehicle ? ped->m_pVehicle : nullptr;
        if (vehicle != nullptr) {
            const int handle = CPools::GetVehicleRef(vehicle);
            plugin::Command<kFreezeCarPosition>(handle, still);
            plugin::Command<kSetCarCoordinates>(handle, place_.x, place_.y, z);
            vehicle->m_vecMoveSpeed = CVector(0.0f, 0.0f, 0.0f);
            vehicle->m_vecTurnSpeed = CVector(0.0f, 0.0f, 0.0f);
        } else {
            const int handle = CPools::GetPedRef(ped);
            plugin::Command<kFreezeCharPosition>(handle, still);
            plugin::Command<kSetCharCoordinates>(handle, place_.x, place_.y, z);
        }
    }

    Place place_;
    bool freeze_ = false;
    bool busy_ = false;
    unsigned frames_ = 0;
    float hold_ = 0.0f;
    std::string result_;
};

Teleporter teleporter;

class PlayAids {
public:
    // At plugin load: read the places and the keys.
    void Load() {
        std::ifstream file(GameFolder() + kPlacesFile);
        std::string line;
        int bad = 0;
        while (std::getline(file, line)) {
            std::istringstream fields(line);
            std::string first;
            if (!(fields >> first) || first[0] == '#') {
                continue;
            }
            if (first == "keys") {
                std::string item;
                while (fields >> item) {
                    const std::size_t eq = item.find('=');
                    if (eq != std::string::npos) {
                        SetKey(item.substr(0, eq), item.substr(eq + 1));
                    }
                }
                continue;
            }
            Place place;
            place.name = PlainText(first);
            if (ParsePlace(fields, place)) {
                places_.push_back(place);
            } else {
                ++bad;
            }
        }
        const std::string ini = GameFolder() + kKeysFile;
        const bool haveIni = GetFileAttributesA(ini.c_str()) != INVALID_FILE_ATTRIBUTES;
        if (haveIni) {
            for (const char* action : {"previous", "next", "report", "ahead"}) {
                char value[32] = {};
                GetPrivateProfileStringA("keys", action, "", value, sizeof(value), ini.c_str());
                if (value[0] != '\0') {
                    SetKey(action, value);
                }
            }
        }
        char note[200];
        std::snprintf(note, sizeof(note),
                      "play aids: %zu places (%d bad lines), keys previous=%s next=%s report=%s "
                      "ahead=%s%s",
                      places_.size(), bad, KeyName(previous_).c_str(), KeyName(next_).c_str(),
                      KeyName(report_).c_str(), KeyName(ahead_).c_str(), haveIni ? " (keys set in saearth-keys.ini)" : "");
        Log(note);
    }

    const std::vector<Place>& Places() const { return places_; }

    int Find(const std::string& name) const {
        for (std::size_t i = 0; i < places_.size(); ++i) {
            if (places_[i].name == name) {
                return static_cast<int>(i);
            }
        }
        return -1;
    }

    // What the next / previous keys do.
    void Cycle(int step) {
        if (places_.empty() || teleporter.Busy()) {
            return;
        }
        const int count = static_cast<int>(places_.size());
        const int index = current_ < 0 ? (step > 0 ? 0 : count - 1)
                                       : ((current_ + step) % count + count) % count;
        GoTo(index, false);
    }

    void GoTo(int index, bool freeze) {
        if (index < 0 || index >= static_cast<int>(places_.size())) {
            return;
        }
        current_ = index;
        char line[160];
        std::snprintf(line, sizeof(line), "place %d of %zu: %s", index + 1, places_.size(),
                      places_[index].name.c_str());
        Log(line);
        teleporter.Start(places_[index], freeze);
    }

    void RequestReport() { reportPending_ = true; }
    // A report with a line test of what is straight ahead of the player (the ahead key).
    void RequestAhead() {
        aheadPending_ = true;
        reportPending_ = true;
    }
    bool ReportPending() const { return reportPending_; }

    // Once per game frame, in every launch.
    void OnProcess() {
        teleporter.Process();
        if (gGameState != 9 || FrontEndMenuManager.m_bMenuActive || !Foreground()) {
            return;
        }
        if (Pressed(next_)) {
            Cycle(1);
        }
        if (Pressed(previous_)) {
            Cycle(-1);
        }
        if (Pressed(report_)) {
            RequestReport();
        }
        if (Pressed(ahead_)) {
            RequestAhead();
        }
    }

    // While a frame is drawn. The picture is the last presented frame, taken before the
    // confirmation is shown, so the confirmation is not in it.
    void OnDraw() {
        if (reportPending_) {
            reportPending_ = false;
            WriteReport();
        }
        overlay.Draw();
    }

private:
    void SetKey(const std::string& action, const std::string& name) {
        const int code = KeyCode(name);
        if (code < 0) {
            Log(("play aids: unknown key name " + PlainText(name, 16)).c_str());
            return;
        }
        if (action == "previous") {
            previous_ = code;
        } else if (action == "next") {
            next_ = code;
        } else if (action == "report") {
            report_ = code;
        } else if (action == "ahead") {
            ahead_ = code;
        }
    }

    static bool Foreground() {
        DWORD process = 0;
        GetWindowThreadProcessId(GetForegroundWindow(), &process);
        return process == GetCurrentProcessId();
    }

    bool Pressed(int code) {
        if (code <= 0 || code >= 256) {
            return false;
        }
        const bool down = (GetAsyncKeyState(code) & 0x8000) != 0;
        const bool pressed = down && !down_[code];
        down_[code] = down;
        return pressed;
    }

    // The ahead key: line tests from the player's feet straight ahead (and a fan of
    // 15 degrees either side) at three heights, 30 m; every hit goes to the log, the
    // first steep one straight ahead into the reports file and onto the screen.
    void WriteAhead(int number, char* shown, std::size_t size) {
        CPlayerPed* ped = FindPlayerPed();
        if (ped == nullptr) {
            return;
        }
        CVehicle* vehicle = ped->bInVehicle ? ped->m_pVehicle : nullptr;
        CEntity* self = vehicle != nullptr ? static_cast<CEntity*>(vehicle) : ped;
        const CVector p = self->GetPosition();
        const float heading = self->GetHeading() * 57.29578f;
        bool found = false;
        CEntity* surface = nullptr;
        float z = CWorld::FindGroundZFor3DCoord(p.x, p.y, p.z + 1.0f, &found, &surface);
        if (!found) {
            z = p.z - 1.0f;
        }
        CEntity* ignored = CWorld::pIgnoreEntity;
        CWorld::pIgnoreEntity = self;
        char prefix[32];
        std::snprintf(prefix, sizeof(prefix), "  ahead %d", number);
        RayHit hit = {};
        const bool wall = RayFan(prefix, p.x, p.y, z, heading, 30.0f, 15.0f, 15.0f, true, &hit);
        CWorld::pIgnoreEntity = ignored;
        char line[800];
        if (wall) {
            std::snprintf(line, sizeof(line), "ahead %d heading=%.0f first steep %s", number,
                          heading, HitText(hit).c_str());
            std::snprintf(shown, size, "Report %d: %s model %d %.1f m ahead%s", number,
                          EntityTypeName(hit.entity != nullptr ? hit.entity : self),
                          hit.entity != nullptr ? static_cast<int>(hit.entity->m_nModelIndex) : -1,
                          hit.distance,
                          hit.entity != nullptr && hit.entity->m_pRwObject == nullptr
                              ? " (not drawn)"
                              : "");
        } else {
            std::snprintf(line, sizeof(line), "ahead %d heading=%.0f nothing steep within 30 m",
                          number, heading);
            std::snprintf(shown, size, "Report %d: nothing ahead", number);
        }
        std::FILE* out = nullptr;
        if (fopen_s(&out, (GameFolder() + kReportsFile).c_str(), "a") == 0 && out != nullptr) {
            std::fprintf(out, "%s\n", line);
            std::fclose(out);
        }
        Log(line);
    }

    // The running number continues from the reports already in the file.
    int NextReportNumber() {
        if (reportNumber_ == 0) {
            std::ifstream file(GameFolder() + kReportsFile);
            std::string line;
            while (std::getline(file, line)) {
                int n = 0;
                if (sscanf_s(line.c_str(), "report %d", &n) == 1 && n > reportNumber_) {
                    reportNumber_ = n;
                }
            }
        }
        return ++reportNumber_;
    }

    void WriteReport() {
        const int number = NextReportNumber();
        CreateDirectoryA((GameFolder() + kReportsFolder).c_str(), nullptr);
        char picture[64];
        std::snprintf(picture, sizeof(picture), "%s\\report-%04d.bmp", kReportsFolder, number);
        const bool saved = SaveBackBuffer(GameFolder() + picture);
        const CCam& cam = TheCamera.m_aCams[TheCamera.m_nActiveCam];
        SYSTEMTIME now = {};
        GetLocalTime(&now);
        const std::string place = current_ >= 0 && current_ < static_cast<int>(places_.size())
                                      ? places_[current_].name
                                      : "-";
        char line[900];
        std::snprintf(line, sizeof(line),
                      "report %d game=%02d:%02d last_place=%s %s camera=(%.1f, %.1f, %.1f) "
                      "look=(%.3f, %.3f, %.3f) picture=%s wall=%04d-%02d-%02d %02d:%02d:%02d",
                      number, CClock::ms_nGameClockHours, CClock::ms_nGameClockMinutes,
                      place.c_str(), PlayerStatus().c_str(), cam.m_vecSource.x, cam.m_vecSource.y,
                      cam.m_vecSource.z, cam.m_vecFront.x, cam.m_vecFront.y, cam.m_vecFront.z,
                      saved ? picture : "FAILED", now.wYear, now.wMonth, now.wDay, now.wHour,
                      now.wMinute, now.wSecond);
        std::FILE* out = nullptr;
        if (fopen_s(&out, (GameFolder() + kReportsFile).c_str(), "a") == 0 && out != nullptr) {
            std::fprintf(out, "%s\n", line);
            std::fclose(out);
        }
        Log(line);
        char shown[160];
        std::snprintf(shown, sizeof(shown), "Report %d saved", number);
        const bool ahead = aheadPending_;
        if (ahead) {
            aheadPending_ = false;
            WriteAhead(number, shown, sizeof(shown));
        }
        overlay.Show(shown, ahead ? 5000 : 2000);
        ++reportsWritten_;
    }

public:
    int ReportsWritten() const { return reportsWritten_; }

private:
    std::vector<Place> places_;
    int current_ = -1;
    int previous_ = VK_F6;
    int next_ = VK_F7;
    int report_ = VK_F8;
    int ahead_ = VK_F9;
    bool aheadPending_ = false;
    bool down_[256] = {};
    bool reportPending_ = false;
    int reportNumber_ = 0;
    int reportsWritten_ = 0;
} playAids;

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
            if (LoadCommand(first, fields)) {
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
        for (const Shot& one : shots_) {
            gMenuLikeStart = gMenuLikeStart || one.command == "newgame";
        }
        if (!shots_.empty()) {
            CreateDirectoryA((GameFolder() + kShotsFolder).c_str(), nullptr);
            char line2[64];
            std::snprintf(line2, sizeof(line2), "shot list: %zu shots", shots_.size());
            Log(line2);
        }
    }

    void OnGameInit() {
        Log(("text SAN_AND=\"" + PlainText(TheText.Get("SAN_AND"), 40) + "\"; " + GeneratorStatus())
                .c_str());
        if (restarting_) {
            // A restart asked for by the newgame command: carry on with the list.
            Log("shots: game restarted, carrying on");
            return;
        }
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
        if (!scriptsParked_ && keepScripts_) {
            Log("shots: script threads left running (keepscripts)");
            scriptsParked_ = true;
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
        if (!shot.command.empty()) {
            RunCommand(shot);
            return;
        }
        if (!prepared_) {
            const int handle = CPools::GetPedRef(player);
            plugin::Command<kSetPlayerControl>(0, false);
            plugin::Command<kDisplayHud>(false);
            plugin::Command<kDisplayRadar>(false);
            plugin::Command<kSwitchWidescreen>(false);
            plugin::Command<kSetTimeOfDay>(gShotHour, 0);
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
        if (!sweepPicture_.empty()) {
            const bool ok =
                SaveBackBuffer(GameFolder() + kShotsFolder + "\\" + sweepPicture_ + ".bmp");
            Log(("shot " + sweepPicture_ + (ok ? " saved" : " FAILED")).c_str());
            sweepPicture_.clear();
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
            const CWanted* wanted = FindPlayerWanted();
            const RenderCounts rc = ReadRenderCounts();
            char state[480];
            std::snprintf(state, sizeof(state),
                          "  %s fps=%.0f clock=%02d:%02d camera=(%.1f, %.1f, %.1f) "
                          "player=(%.2f, %.2f, %.2f) building=%d dummy=%d object=%d wanted=%u "
                          "render visible=%u lods=%u superlods=%u invisible=%u sky=%d "
                          "streaming=%.1f draws=%u triangles=%u textures=%u",
                          shot.probe ? "probe" : (shot.command.empty() ? "state" : shot.command.c_str()),
                          CTimer::game_FPS,
                          CClock::ms_nGameClockHours, CClock::ms_nGameClockMinutes, cam.x, cam.y,
                          cam.z, pos.x, pos.y, pos.z, CPools::ms_pBuildingPool->GetNoOfUsedSpaces(),
                          CPools::ms_pDummyPool->GetNoOfUsedSpaces(),
                          CPools::ms_pObjectPool->GetNoOfUsedSpaces(),
                          wanted != nullptr ? wanted->m_nWantedLevel : 0u, rc.visible, rc.lods,
                          rc.superLods, rc.invisible, rc.sky ? 1 : 0,
                          CStreaming::ms_memoryUsed / 1048576.0f, gDrawLast.draws,
                          gDrawLast.triangles, gDrawLast.textures);
            Log(state);
        }
        if (!shot.probe && shot.command.empty()) {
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

    // Command lines in the shot list, run in order with the shots. Each logs what it
    // did; those that take a picture save it as <name>.bmp with the follow camera.
    //   place <name|number|all>      teleport as the keys do (all: every place in
    //                                turn); picture place_<name>
    //   hold <name> <x> <y> <z> <seconds> [freeze]
    //                                put the player there (z may be ground or
    //                                ground+N) and log the status every second;
    //                                freeze holds the player (or vehicle) still
    //   kill <name> <seconds>        health 0, then log every second
    //   arrest <name> <seconds>      put the player in the arrested state, then log
    //   vehicle <model>              create a vehicle at the player, put them in it
    //   leave                        take the player out of the vehicle
    //   stat <id> <value>            set an integer stat
    //   wanted <level>               set the wanted level
    //   report                       what the report key does
    //   wait <ms>                    let game time pass
    //   hud <0|1>                    radar and HUD (area names) off or on
    //   cars <name> <radius> [x y]   log the vehicles within radius of the player (or
    //                                of x y) and the car generators; no picture
    //   newgame                      start a new game as the menu does (test of what
    //                                survives a restart), then log the generators
    //   gens                         let every car generator in range spawn now, as
    //                                the game does after a start or a respawn
    //                                (GenerateEvenIfPlayerIsCloseCounter = 20)
    //   zonescan <step>              ask the game for the zone at every step metres
    //                                over -3000..3000 and log each name with a count
    // Returns false if the word is not a command.
    bool LoadCommand(const std::string& word, std::istringstream& fields) {
        if (word == "keepscripts") {
            // keepscripts: do not park the script threads (the map's own script runs
            // the shops and garages under test)
            keepScripts_ = true;
            return true;
        }
        static const char* const kCommands[] = {"place", "hold",  "kill",   "arrest", "vehicle",
                                                "leave", "stat",  "wanted", "report", "wait",
                                                "hud",   "clock", "cars", "profile", "limiter", "bottomclouds", "weather",  "newgame", "zonescan", "gens",
                                                "rays",  "near",  "vscan",  "push", "walk",
                                                "ahead", "sweep", "bench", "pausemap", "zline",
                                                "drive",
                                                "trainwait", "trainmake", "trainspeed",
                                                "trainride", "traindrive", "xing",
                                                "money", "pad", "scripts", "counter", "control", "key",
                                                "stats", "pickups", "jumps", "tags", "give",
                                                "aimfire", "photo", "loadgame", "globals", "release", "garages",
                                                "menu", "carat", "tofire", "extinguish", "blips", "toblip",
                                                "killblip", "loadblip", "setglobal", "peds",
                                                "gwstate", "gwnodes", "gwforce", "gwattack",
                                                "gwguard", "killgang", "holdattack", "lanes",
                                                "siren", "racer", "traffic"};
        bool known = false;
        for (const char* command : kCommands) {
            known = known || word == command;
        }
        if (!known) {
            return false;
        }
        Shot shot;
        shot.command = word;
        bool ok = true;
        if (word == "place") {
            std::string which;
            ok = static_cast<bool>(fields >> which);
            const auto& places = playAids.Places();
            if (ok && which == "all") {
                for (std::size_t i = 0; i < places.size(); ++i) {
                    shot.placeIndex = static_cast<int>(i);
                    shot.name = "place_" + FileName(places[i].name);
                    shot.picture = true;
                    shots_.push_back(shot);
                }
                return true;
            }
            int index = ok ? playAids.Find(which) : -1;
            if (ok && index < 0) {
                index = std::atoi(which.c_str()) - 1;
            }
            ok = ok && index >= 0 && index < static_cast<int>(places.size());
            if (ok) {
                shot.placeIndex = index;
                shot.name = "place_" + FileName(places[index].name);
                shot.picture = true;
            }
        } else if (word == "hold") {
            std::string height, option;
            ok = static_cast<bool>(fields >> shot.name >> shot.place.x >> shot.place.y >> height >>
                                   shot.value) &&
                 ParseHeight(height, shot.place);
            shot.place.name = shot.name;
            shot.freeze = (fields >> option) && option == "freeze";
            shot.picture = true;
        } else if (word == "kill" || word == "arrest") {
            ok = static_cast<bool>(fields >> shot.name >> shot.value);
            shot.picture = true;
        } else if (word == "counter") {
            // counter <name> <seconds> [global]: stand still on the spot a stock shop
            // script waits at (three float globals from global, default 2712: the gun
            // and food counters; the clothes shops use 40032)
            ok = static_cast<bool>(fields >> shot.name >> shot.value);
            if (!(fields >> shot.value2)) {
                shot.value2 = 2712;
            }
            shot.picture = true;
        } else if (word == "money" || word == "control") {
            // money <amount>: set the player's cash
            // control <0|1>: player control off or on (camera shots leave it off, and
            // with it off the game shows no door markers and lets none be used)
            ok = static_cast<bool>(fields >> shot.value);
        } else if (word == "pad") {
            // pad <button> <ms> [value]: hold a pad button (script numbering) for ms
            ok = static_cast<bool>(fields >> shot.value >> shot.value2) && shot.value >= 0 &&
                 shot.value < 20;
            if (!(fields >> shot.a)) {
                shot.a = 255.0f;
            }
        } else if (word == "stats") {
            // stats <name> [id,id,...]: log stats and the collectible counters (read only)
            std::string ids;
            ok = static_cast<bool>(fields >> shot.name);
            shot.place.name =
                (fields >> ids) ? ids : std::string("144,145,182,231,232,233,241,242,243,244,322");
        } else if (word == "pickups" || word == "jumps" || word == "tags" || word == "garages") {
            // pickups|jumps|tags <name> <radius>: log those near the player (read only)
            ok = static_cast<bool>(fields >> shot.name >> shot.radius);
        } else if (word == "blips" || word == "toblip" || word == "killblip" || word == "loadblip") {
            // Test only (docs/spikes/61), the game's radar blips as the targets:
            // blips <name> <r>              log every blip within r m (type, sprite, place)
            // toblip <name> <dist> [kind]   put the player's vehicle dist m from the nearest
            //                               car, char or coord blip (kind any|car|char|coord),
            //                               facing it; dist 0 puts it on the blip
            // killblip <name> <r>           kill every blipped ped, and everyone in a
            //                               blipped car, within r m
            // loadblip <name> <r>           put the nearest blipped ped on foot within r m
            //                               into the player's vehicle as a passenger
            // killblip <name> <r> red           only peds and cars with a red blip (enemies;
            //                               a protected ped's blue blip is spared)
            std::string kind;
            ok = static_cast<bool>(fields >> shot.name >> shot.a) && shot.a >= 0.0f;
            shot.value = 0;
            if (word == "toblip" && (fields >> kind)) {
                shot.value = kind == "car" ? 1 : kind == "char" ? 2 : kind == "coord" ? 4 : 0;
            }
            if (word == "killblip" && (fields >> kind) && kind == "red") {
                shot.value2 = 1;
            }
            shot.picture = true;
        } else if (word == "setglobal") {
            // setglobal <byte offset> <int>: test only: write a script global (docs/spikes/69)
            ok = static_cast<bool>(fields >> shot.value >> shot.value2) && shot.value >= 0 &&
                 shot.value % 4 == 0;
        } else if (word == "peds") {
            // peds <name> <x> <y> <r>: log every ped within r m of the point (read only)
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c);
        } else if (word == "gwstate" || word == "gwnodes" || word == "gwforce") {
            // Test only (docs/spikes/69), the stock gang war:
            // gwstate <name> [x y]   log the war state, the zone there (else at the
            //                        player) and its gang strengths, the guard counts,
            //                        the last mission passed (the name of the next save)
            // gwnodes <name> <x> <y> the three car nodes an enemy attack's defending group
            //                        asks for there, at height 10 and on the ground
            // gwforce <name> <x> <y> an enemy attack on the zone at the point, as the
            //                        stock attack leaves it (point at the box centre, 10 m)
            ok = static_cast<bool>(fields >> shot.name);
            shot.value = (fields >> shot.a >> shot.b) ? 1 : 0;
            ok = ok && (word == "gwstate" || shot.value == 1);
        } else if (word == "gwattack") {
            // gwattack <name>: test only: wars on and the next enemy attack now (stock path)
            ok = static_cast<bool>(fields >> shot.name);
        } else if (word == "gwguard") {
            // gwguard <0|1>: test only: the gang-war guard acts or not (docs/spikes/69)
            ok = static_cast<bool>(fields >> shot.value);
        } else if (word == "lanes") {
            // lanes <name>: log whether the lanes are mirrored and the turn choices seen
            // (lanes.cpp, BL-9b; read only)
            ok = static_cast<bool>(fields >> shot.name);
        } else if (word == "killgang") {
            // killgang <name> <r>: test only: a pistol hit from the player on every gang
            // member (ped types 7 to 16) and attack-wave ped within r m of the player
            ok = static_cast<bool>(fields >> shot.name >> shot.a) && shot.a > 0.0f;
            shot.picture = true;
        } else if (word == "holdattack") {
            // holdattack <name> <dist> <seconds>: test only: as hold, dist m east of the
            // current enemy attack point (on the ground there)
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.value);
            shot.place.name = shot.name;
            shot.place.ground = true;
            shot.picture = true;
        } else if (word == "tofire" || word == "extinguish") {
            // tofire <name> <dist>: test only: put the player's vehicle dist m from the
            // nearest script fire, facing it (docs/spikes/56 step 4).
            // extinguish <name> <r>: test only: put out every fire within r m of the
            // player, logging each (as if the water cannon had reached them).
            ok = static_cast<bool>(fields >> shot.name >> shot.a) && shot.a > 0.0f;
            shot.picture = true;
        } else if (word == "carat") {
            // carat <name> <x> <y> <z> <heading>: test only: put the vehicle the player is
            // in at that point, facing heading, at rest (garage tests, docs/spikes/53)
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c >> shot.d);
            shot.picture = true;
        } else if (word == "loadgame") {
            // loadgame <slot 1..8>: load that save slot as the pause menu's Load Game does
            ok = static_cast<bool>(fields >> shot.value) && shot.value >= 1 && shot.value <= 8;
        } else if (word == "globals") {
            // globals <name> <byte offset> <count> [stride]: log script globals (read only)
            ok = static_cast<bool>(fields >> shot.name >> shot.value >> shot.value2) &&
                 shot.value >= 0 && shot.value % 4 == 0 && shot.value2 > 0 && shot.value2 <= 64;
            if (!(fields >> shot.a)) {
                shot.a = 4.0f;
            }
        } else if (word == "give") {
            // give <weapon type> <ammo>: give the player a weapon and select it
            ok = static_cast<bool>(fields >> shot.value >> shot.value2) && shot.value > 0 &&
                 shot.value < 47;
        } else if (word == "aimfire") {
            // aimfire <total_ms> <fire_after_ms>: hold aim (pad 6) for total_ms and fire
            // (pad 17) from fire_after_ms until the end
            ok = static_cast<bool>(fields >> shot.value2 >> shot.value) &&
                 shot.value < shot.value2;
        } else if (word == "photo") {
            // photo <name>: what the exe does when a camera picture is taken
            ok = static_cast<bool>(fields >> shot.name);
        } else if (word == "key") {
            // key <space|enter|up|down|left|right|letter> <ms>: hold a keyboard key
            std::string key;
            ok = static_cast<bool>(fields >> key >> shot.value2) && KeyField(key) != nullptr;
            shot.name = key;
        } else if (word == "scripts") {
            // scripts <name> [picture]: log the shop globals, running scripts, weapons
            std::string option;
            ok = static_cast<bool>(fields >> shot.name);
            shot.picture = (fields >> option) && option == "picture";
        } else if (word == "vehicle" || word == "wanted" || word == "wait" || word == "hud" ||
                   word == "clock" || word == "profile" || word == "limiter" || word == "weather" ||
                   word == "zonescan" || word == "bottomclouds" || word == "siren") {
            // siren <0|1>: test only: the siren of the vehicle the player is in, off or on
            ok = static_cast<bool>(fields >> shot.value);
        } else if (word == "cars") {
            ok = static_cast<bool>(fields >> shot.name >> shot.radius);
            shot.value = (fields >> shot.place.x >> shot.place.y) ? 1 : 0;
        } else if (word == "stat") {
            ok = static_cast<bool>(fields >> shot.value >> shot.value2);
        } else if (word == "rays") {
            // rays <name> <x> <y> <z|ground|ground+N> <heading> <length> [spread step]
            std::string height;
            ok = static_cast<bool>(fields >> shot.name >> shot.place.x >> shot.place.y >> height >>
                                   shot.a >> shot.b) &&
                 ParseHeight(height, shot.place);
            if (!(fields >> shot.c >> shot.d)) {
                shot.c = 60.0f;
                shot.d = 15.0f;
            }
            shot.place.name = shot.name;
            shot.picture = true;
        } else if (word == "near") {
            // near <name> <x> <y> <z|ground|ground+N> <radius>
            std::string height;
            ok = static_cast<bool>(fields >> shot.name >> shot.place.x >> shot.place.y >> height >>
                                   shot.a) &&
                 ParseHeight(height, shot.place);
            shot.place.name = shot.name;
        } else if (word == "vscan") {
            // vscan <name> <x0> <y0> <x1> <y1> <step>
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c >> shot.d >>
                                   shot.e);
        } else if (word == "zline") {
            // zline <name> <x0> <y0> <x1> <y1> <step>: every hit height along the line
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c >> shot.d >>
                                   shot.e);
        } else if (word == "drive") {
            // drive <name> <metres per second> <x0> <y0> <x1> <y1> ...: steer the player's
            // vehicle through the points at that speed, logging its tilt every 0.25 s
            float x = 0.0f, y = 0.0f;
            ok = static_cast<bool>(fields >> shot.name >> shot.a);
            while (ok && (fields >> x >> y)) {
                shot.route.push_back(CVector2D(x, y));
            }
            ok = ok && shot.route.size() >= 2 && shot.a > 0.0f;
            shot.picture = true;
        } else if (word == "ahead") {
            // ahead <name> <x> <y> <z|ground|ground+N> <heading>: what the ahead key does
            std::string height;
            ok = static_cast<bool>(fields >> shot.name >> shot.place.x >> shot.place.y >> height >>
                                   shot.place.heading) &&
                 ParseHeight(height, shot.place);
            shot.place.hasHeading = true;
            shot.place.name = shot.name;
        } else if (word == "menu") {
            // menu <name> <tokens...>: key steps in the pause menu (MenuKeysStep)
            ok = static_cast<bool>(fields >> shot.name);
            std::string token;
            std::string all;
            while (fields >> token) {
                all += (all.empty() ? "" : " ") + token;
            }
            shot.place.name = all;
            ok = ok && !all.empty();
        } else if (word == "pausemap") {
            // pausemap <name> [reveal]: reveal marks every map area explored first
            std::string option;
            ok = static_cast<bool>(fields >> shot.name);
            shot.value = (fields >> option) && option == "reveal" ? 1 : 0;
        } else if (word == "bench") {
            // bench <name> <m/s> <height> <pitch> <every_ms> <x0> <y0> <x1> <y1> ...: a
            // fixed camera moved along the route at that speed, height metres above the
            // ground, looking 60 m ahead along the route and pitch degrees down; the
            // frame times go to <name>.frames.txt (docs/spikes/29-benchmark.md)
            float x = 0.0f, y = 0.0f;
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c >>
                                   shot.value);
            while (ok && (fields >> x >> y)) {
                shot.route.push_back(CVector2D(x, y));
            }
            ok = ok && shot.route.size() >= 2 && shot.a > 0.0f;
            shot.picture = true;
        } else if (word == "sweep") {
            // sweep <name> <x0> <y0> <z0> <x1> <y1> <z1> <seconds> <every_ms> <first_id>
            //       <tile_count>: a fixed camera flown in a straight line, looking ahead
            //       and down; a picture every every_ms of game time
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c >>
                                   shot.d >> shot.e >> shot.radius >> shot.sweepSeconds >>
                                   shot.value >> shot.value2 >> shot.sweepCount);
        } else if (word == "walk") {
            // walk <name> <x> <y> <z> <seconds>: the player walks (on foot, the ped's own
            // go-straight task) towards the point; logs position and ground every 0.5 s
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c >>
                                   shot.d);
            shot.picture = true;
        } else if (word == "push") {
            // push <name> <heading> <metres per second> <seconds>
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c);
            shot.picture = true;
        } else if (word == "traffic") {
            // traffic <multiplier>: test only: the game's car density (script 01EB; 0 none)
            ok = static_cast<bool>(fields >> shot.a);
        } else if (word == "racer") {
            // racer <name> <0|1> <heading> <speed> <x> <y> <z> <seconds>: test only: a car
            // with a driver at the player, the player beside the driver; the driver is
            // sent to x y z along the roads (0: CAR_GOTO_COORDINATES, 1: the racing kind)
            ok = static_cast<bool>(fields >> shot.name >> shot.value >> shot.a >> shot.b >>
                                   shot.place.x >> shot.place.y >> shot.place.z >> shot.c);
            shot.picture = true;
        } else if (word == "trainwait") {
            // trainwait <name> <x> <y> <z|ground|ground+N> <seconds> <pictures> <every_ms>
            std::string height;
            ok = static_cast<bool>(fields >> shot.name >> shot.place.x >> shot.place.y >> height >>
                                   shot.value >> shot.value2 >> shot.a) &&
                 ParseHeight(height, shot.place);
            shot.place.name = shot.name;
        } else if (word == "trainmake") {
            // trainmake <set> <x> <y> <z> <clockwise 0|1>
            ok = static_cast<bool>(fields >> shot.value >> shot.a >> shot.b >> shot.c >>
                                   shot.value2) &&
                 shot.value >= 0 && shot.value < 16;
        } else if (word == "trainspeed") {
            // trainspeed <speed>: script speed units (the cruise speed scale)
            ok = static_cast<bool>(fields >> shot.a);
        } else if (word == "traindrive") {
            // traindrive <name> <metres per second> <seconds>
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.c);
            shot.picture = true;
        } else if (word == "xing") {
            // xing <name> <x> <y> <z> <lookx> <looky> <lookz> <seconds> <pictures> <stand_m>
            ok = static_cast<bool>(fields >> shot.name >> shot.x >> shot.y >> shot.z >>
                                   shot.lookX >> shot.lookY >> shot.lookZ >> shot.value >>
                                   shot.value2 >> shot.a);
            shot.place.name = shot.name;
            shot.place.x = shot.x;
            shot.place.y = shot.y;
            shot.place.z = shot.z - 3.0f;
        }
        if (shot.name.empty()) {
            shot.name = word;
        }
        if (ok) {
            shots_.push_back(shot);
        } else {
            Log(("shot list: bad " + word + " line skipped").c_str());
        }
        return true;
    }

    static std::string FileName(const std::string& text) {
        std::string out;
        for (const char c : text) {
            out += std::isalnum(static_cast<unsigned char>(c)) || c == '-' ? c : '_';
        }
        return out;
    }

    void LogCommand(const Shot& shot, const char* what) {
        Log(("  " + shot.command + " " + shot.name + " " + what + ": " + PlayerStatus()).c_str());
    }

    // One frame of a command line. Shots that are commands skip the camera set-up
    // (no fixed camera, no forced time of day, the player is not frozen).
    void RunCommand(const Shot& shot) {
        const unsigned now = CTimer::m_snTimeInMilliseconds;
        CPlayerPed* player = FindPlayerPed();
        const int handle = CPools::GetPedRef(player);
        const std::string& c = shot.command;
        if (!prepared_) {
            prepared_ = true;
            started_ = false;
            maxWanted_ = 0;
            lastPlayerState_ = CWorld::Players[0].m_nPlayerState;
            arrestFallback_ = false;
            stateChanged_ = false;
            if (c == "place") {
                playAids.GoTo(shot.placeIndex, false);
            } else if (c == "hold") {
                teleporter.Start(shot.place, shot.freeze);
            } else if (c == "holdattack") {
                Place place = shot.place;
                place.x = CGangWars::PointOfAttack.x + shot.a;
                place.y = CGangWars::PointOfAttack.y;
                place.z = 0.3f;
                char what[128];
                std::snprintf(what, sizeof(what), "to (%.1f, %.1f), the attack point (%.1f, %.1f, %.1f)",
                              place.x, place.y, CGangWars::PointOfAttack.x, CGangWars::PointOfAttack.y,
                              CGangWars::PointOfAttack.z);
                LogCommand(shot, what);
                teleporter.Start(place, false);
            } else if (c == "setglobal") {
                char what[64];
                if (CTheScripts::ScriptSpace != nullptr && shot.value + 4 <= 43800) {
                    std::memcpy(CTheScripts::ScriptSpace + shot.value, &shot.value2, 4);
                    std::snprintf(what, sizeof(what), "%d=%d", shot.value, shot.value2);
                } else {
                    std::snprintf(what, sizeof(what), "%d OUT OF RANGE", shot.value);
                }
                LogCommand(shot, what);
            } else if (c == "peds") {
                std::string list;
                int count = 0;
                for (int i = 0; i < CPools::ms_pPedPool->m_nSize; ++i) {
                    CPed* ped = CPools::ms_pPedPool->GetAt(i);
                    if (ped == nullptr) {
                        continue;
                    }
                    const CVector at = ped->GetPosition();
                    const float d = std::sqrt((at.x - shot.a) * (at.x - shot.a) + (at.y - shot.b) * (at.y - shot.b));
                    if (d > shot.c) {
                        continue;
                    }
                    char one[200];
                    std::snprintf(one, sizeof(one),
                                  " [ref=%d model=%d type=%d by=%d health=%.0f wave=%d %s at (%.1f, %.1f, %.1f) %.0f m]",
                                  CPools::GetPedRef(ped), static_cast<int>(ped->m_nModelIndex), ped->m_nPedType,
                                  static_cast<int>(ped->m_nCreatedBy), ped->m_fHealth,
                                  ped->bPartOfAttackWave ? 1 : 0, ped == player ? "player" : "ped", at.x,
                                  at.y, at.z, d);
                    list += one;
                    ++count;
                }
                Log(("  peds " + shot.name + ": " + std::to_string(count) + " within " +
                     std::to_string(static_cast<int>(shot.c)) + " m" + list)
                        .c_str());
            } else if (c == "gwstate") {
                const CVector p = player->GetPosition();
                LogCommand(shot, saearth_gangwars::State(shot.value ? shot.a : p.x, shot.value ? shot.b : p.y)
                                     .c_str());
            } else if (c == "gwnodes") {
                LogCommand(shot, saearth_gangwars::Nodes(shot.a, shot.b).c_str());
            } else if (c == "gwforce") {
                LogCommand(shot, saearth_gangwars::ForceAttack(shot.a, shot.b).c_str());
            } else if (c == "gwattack") {
                LogCommand(shot, saearth_gangwars::AttackSoon().c_str());
            } else if (c == "gwguard") {
                saearth_gangwars::SetOn(shot.value != 0);
                LogCommand(shot, saearth_gangwars::Status().c_str());
            } else if (c == "lanes") {
                LogCommand(shot, saearth_lanes::Status().c_str());
                for (const std::string& line : saearth_lanes::TurnsReport()) {
                    Log(line.c_str());
                }
            } else if (c == "traffic") {
                plugin::Command<kSetCarDensityMultiplier>(shot.a);
                char what[48];
                std::snprintf(what, sizeof(what), "car density x%.2f", shot.a);
                LogCommand(shot, what);
            } else if (c == "siren") {
                CVehicle* mine = player->bInVehicle ? player->m_pVehicle : nullptr;
                if (mine != nullptr) {
                    mine->bSirenOrAlarm = shot.value != 0;
                }
                LogCommand(shot, mine == nullptr ? "no vehicle" : (shot.value != 0 ? "on" : "off"));
            } else if (c == "killgang") {
                const CVector me = player->GetPosition();
                int acted = 0;
                std::string list;
                for (int i = 0; i < CPools::ms_pPedPool->m_nSize; ++i) {
                    CPed* ped = CPools::ms_pPedPool->GetAt(i);
                    if (ped == nullptr || ped == player || ped->m_fHealth <= 0.0f) {
                        continue;
                    }
                    const bool gang = ped->m_nPedType >= 7 && ped->m_nPedType <= 16;
                    if (!gang && !ped->bPartOfAttackWave) {
                        continue;
                    }
                    const CVector at = ped->GetPosition();
                    if ((at - me).Magnitude() > shot.a) {
                        continue;
                    }
                    CWeapon::GenerateDamageEvent(ped, player, WEAPONTYPE_PISTOL, 1000,
                                                 static_cast<ePedPieceTypes>(3), 0);
                    char one[96];
                    std::snprintf(one, sizeof(one), " [type=%d wave=%d (%.1f, %.1f)]", ped->m_nPedType,
                                  ped->bPartOfAttackWave ? 1 : 0, at.x, at.y);
                    list += one;
                    ++acted;
                }
                LogCommand(shot, (std::to_string(acted) + " hit within " +
                                  std::to_string(static_cast<int>(shot.a)) + " m" + list)
                                     .c_str());
                teleporter.Start(shot.place, true);
            } else if (c == "vscan") {
                VerticalScan("  vscan " + shot.name, shot.a, shot.b, shot.c, shot.d, shot.e);
            } else if (c == "zline") {
                HeightLine("  " + shot.name, shot.a, shot.b, shot.c, shot.d, shot.e);
            } else if (c == "drive") {
                plugin::Command<kFreezeCharPosition>(handle, false);
                if (player->bInVehicle && player->m_pVehicle != nullptr) {
                    plugin::Command<kFreezeCarPosition>(CPools::GetVehicleRef(player->m_pVehicle),
                                                        false);
                }
                plugin::Command<kRestoreCameraJumpcut>();
                plugin::Command<kSetCameraBehindPlayer>();
                routeIndex_ = 1;
                nextLog_ = now;
                LogCommand(shot, "start");
            } else if (c == "menu") {
                std::vector<std::string> tokens;
                std::istringstream words(shot.place.name);
                std::string token;
                while (words >> token) {
                    tokens.push_back(token);
                }
                StartMenuKeys(shot.name, tokens);
                FrontEndMenuManager.m_bStartUpFrontEndRequested = true;
                LogCommand(shot, "menu asked for");
            } else if (c == "pausemap") {
                gPauseMapPath = GameFolder() + kShotsFolder + "\\" + shot.name + ".bmp";
                if (shot.value == 1) {
                    // CTheZones::ExploredTerritoriesArray (0xBA3730): 10 x 10 flags,
                    // one per 600 m square (gta-reversed ZonesVisited, read only).
                    std::memset(CTheZones::ExploredTerritoriesArray, 1, 10 * 10);
                }
                gPauseMapState = 1;
                FrontEndMenuManager.m_bStartUpFrontEndRequested = true;
                LogCommand(shot, "menu asked for");
            } else if (c == "bench") {
                plugin::Command<kSetPlayerControl>(0, false);
                plugin::Command<kDisplayHud>(false);
                plugin::Command<kDisplayRadar>(false);
                plugin::Command<kSwitchWidescreen>(false);
                plugin::Command<kSetTimeOfDay>(gShotHour, 0);
                plugin::Command<kFreezeCharPosition>(handle, true);
                // The stock opening mission fades the screen out before its thread is
                // parked; fade back in, as camera shots do.
                plugin::Command<kDoFade>(0, 1);
                benchCum_.assign(1, 0.0f);
                for (std::size_t i = 1; i < shot.route.size(); ++i) {
                    benchCum_.push_back(benchCum_.back() +
                                        (shot.route[i] - shot.route[i - 1]).Magnitude());
                }
                const CVector2D& p0 = shot.route[0];
                plugin::Command<kSetCharCoordinates>(handle, p0.x, p0.y, 100.0f);
                plugin::Command<kLoadScene>(p0.x, p0.y, 30.0f);
                benchGround_ = CWorld::FindGroundZForCoord(p0.x, p0.y);
                benchCamZ_ = benchGround_ + shot.b;
                benchPhase_ = 0;
                benchFrame_ = 0;
                benchSamples_ = 0;
                benchStreamSum_ = benchStreamMost_ = 0.0;
                benchVisibleSum_ = benchDrawsSum_ = benchTrianglesSum_ = 0.0;
                benchVisibleMost_ = benchDrawsMost_ = 0;
                benchZMin_ = 1e9f;
                benchZMax_ = -1e9f;
                HMODULE d3d = GetModuleHandleA("d3d9.dll");
                char d3dPath[MAX_PATH] = "none";
                if (d3d != nullptr) {
                    GetModuleFileNameA(d3d, d3dPath, MAX_PATH);
                }
                char what[600];
                std::snprintf(what, sizeof(what),
                              "start: route %.0f m, %.1f m/s (%.1f s), height %.1f m, pitch %.1f; "
                              "settings: frame limiter %d, draw distance %.2f, %dx%d, d3d9 %s, "
                              "frame times from %s, streaming %.1f MB",
                              benchCum_.back(), shot.a, benchCum_.back() / shot.a, shot.b, shot.c,
                              FrontEndMenuManager.m_bPrefsVsync ? 1 : 0,
                              FrontEndMenuManager.m_fPrefsLOD, RsGlobal.maximumWidth,
                              RsGlobal.maximumHeight, d3dPath,
                              gDrawCounting ? "Present" : "game frames",
                              CStreaming::ms_memoryAvailable / 1048576.0f);
                LogCommand(shot, what);
                nextLog_ = now;
            } else if (c == "sweep") {
                plugin::Command<kSetPlayerControl>(0, false);
                plugin::Command<kDisplayHud>(false);
                plugin::Command<kDisplayRadar>(false);
                plugin::Command<kSetTimeOfDay>(gShotHour, 0);
                plugin::Command<kForceWeatherNow>(1);
                plugin::Command<kFreezeCharPosition>(handle, true);
                {
                    const float z0 = shot.c < 0.0f ? 200.0f : shot.c;
                    plugin::Command<kSetCharCoordinates>(handle, shot.a, shot.b, z0 - 3.0f);
                    plugin::Command<kLoadScene>(shot.a, shot.b, z0);
                }
                sweepIndex_ = 0;
                sweepFrames_ = 0;
                sweepFpsSum_ = 0.0f;
                sweepMost_ = RenderCounts();
                sweepDraws_ = sweepTriangles_ = sweepTextures_ = 0.0;
                sweepDrawsMost_ = 0;
                if (gProfileSweeps) {
                    gProfiler.Start();
                }
                if (shot.c < 0.0f) {
                    sweepZ_ = CWorld::FindGroundZForCoord(shot.a, shot.b) - shot.c;
                }
                nextLog_ = now + 1500;  // first picture after the scene settles
                LogPools(("sweep " + shot.name + " start").c_str());
            } else if (c == "walk") {
                plugin::Command<kFreezeCharPosition>(handle, false);
                plugin::Command<kRestoreCameraJumpcut>();
                plugin::Command<kSetCameraBehindPlayer>();
                // Move state 4: walk (the script's TASK_GO_STRAIGHT_TO_COORD).
                plugin::Command<kTaskGoStraightToCoord>(handle, shot.a, shot.b, shot.c, 4,
                                                         static_cast<int>(shot.d * 1000.0f));
                nextLog_ = now;
                LogCommand(shot, "start");
            } else if (c == "racer") {
                // The car model 560 and the driver model 7 are stock ids every map has.
                const int kCar = 560, kDriver = 7;
                plugin::Command<kFreezeCharPosition>(handle, false);
                plugin::Command<kRequestModel>(kCar);
                plugin::Command<kRequestModel>(kDriver);
                plugin::Command<kLoadAllModelsNow>();
                racer_ = nullptr;
                if (CStreaming::ms_aInfoForModel[kCar].m_nLoadState == 1 &&
                    CStreaming::ms_aInfoForModel[kDriver].m_nLoadState == 1) {
                    const CVector p = player->GetPosition();
                    int car = 0, driver = 0;
                    plugin::Command<kCreateCar>(kCar, p.x, p.y, p.z + 1.0f, &car);
                    plugin::Command<kSetCarHeading>(car, shot.a);
                    plugin::Command<kCreateCharInsideCar>(car, 4, kDriver, &driver);
                    plugin::Command<kWarpCharIntoCarAsPassenger>(handle, car, 0);
                    plugin::Command<kSetCarCruiseSpeed>(car, shot.b);
                    plugin::Command<kSetCarDrivingStyle>(car, 2);
                    if (shot.value != 0) {
                        plugin::Command<kCarGotoCoordinatesRacing>(car, shot.place.x, shot.place.y,
                                                                   shot.place.z);
                    } else {
                        plugin::Command<kCarGotoCoordinates>(car, shot.place.x, shot.place.y,
                                                             shot.place.z);
                    }
                    plugin::Command<kMarkModelAsNoLongerNeeded>(kCar);
                    plugin::Command<kMarkModelAsNoLongerNeeded>(kDriver);
                    racer_ = CPools::GetVehicle(car);
                }
                plugin::Command<kRestoreCameraJumpcut>();
                plugin::Command<kSetCameraBehindPlayer>();
                nextLog_ = now;
                LogCommand(shot, racer_ != nullptr ? "start" : "MODELS NOT LOADED");
            } else if (c == "push") {
                plugin::Command<kFreezeCharPosition>(handle, false);
                if (player->bInVehicle && player->m_pVehicle != nullptr) {
                    plugin::Command<kFreezeCarPosition>(CPools::GetVehicleRef(player->m_pVehicle),
                                                        false);
                    plugin::Command<kSetCarHeading>(CPools::GetVehicleRef(player->m_pVehicle),
                                                    shot.a);
                } else {
                    plugin::Command<kSetCharHeading>(handle, shot.a);
                }
                plugin::Command<kRestoreCameraJumpcut>();
                plugin::Command<kSetCameraBehindPlayer>();
                LogCommand(shot, "start");
            } else if (c == "trainwait" || c == "xing") {
                teleporter.Start(shot.place, true);
                camSet_ = false;
                pictures_ = 0;
                lastPicture_ = 0;
            } else if (c == "trainmake") {
                // The set's models must be loaded first, as missions do.
                for (int k = 0; k < 16 && kTrainSets[shot.value][k] != 0; ++k) {
                    plugin::Command<kRequestModel>(kTrainSets[shot.value][k]);
                }
                plugin::Command<kLoadAllModelsNow>();
                int train = 0;
                plugin::Command<kCreateMissionTrain>(shot.value, shot.a, shot.b, shot.c,
                                                     shot.value2 != 0, &train);
                madeTrain_ = train;
                CVehicle* made = train != 0 ? CPools::GetVehicle(train) : nullptr;
                const std::string text =
                    IsTrain(made) ? TrainText(static_cast<CTrain*>(made)) : "NOT MADE";
                char what[800];
                std::snprintf(what, sizeof(what), "set %d (%s) handle %d: %s", shot.value,
                              TrainSetText(shot.value).c_str(), train, text.c_str());
                LogCommand(shot, what);
            } else if (c == "trainspeed") {
                CTrain* t = ChosenTrain();
                if (t != nullptr) {
                    const int ref = CPools::GetVehicleRef(t);
                    plugin::Command<kSetTrainSpeed>(ref, shot.a);
                    plugin::Command<kSetTrainCruiseSpeed>(ref, shot.a);
                }
                const std::string text = t != nullptr ? TrainText(t) : "NO TRAIN";
                char what[800];
                std::snprintf(what, sizeof(what), "%.1f: %s", shot.a, text.c_str());
                LogCommand(shot, what);
            } else if (c == "trainride") {
                plugin::Command<kFreezeCharPosition>(handle, false);
                plugin::Command<kSetPlayerControl>(0, true);
                rideTrain_ = ChosenTrain();
                if (rideTrain_ != nullptr) {
                    plugin::Command<kWarpCharIntoCar>(handle, CPools::GetVehicleRef(rideTrain_));
                }
                plugin::Command<kRestoreCameraJumpcut>();
                plugin::Command<kSetCameraBehindPlayer>();
                LogCommand(shot, rideTrain_ != nullptr ? "warp asked" : "NO TRAIN");
            } else if (c == "traindrive") {
                plugin::Command<kRestoreCameraJumpcut>();
                plugin::Command<kSetCameraBehindPlayer>();
                CTrain* t = ChosenTrain();
                const std::string text = t != nullptr ? "start " + TrainText(t) : "NO TRAIN";
                LogCommand(shot, text.c_str());
            } else if (c == "kill" || c == "arrest") {
                plugin::Command<kFreezeCharPosition>(handle, false);
                plugin::Command<kRestoreCameraJumpcut>();
                plugin::Command<kSetCameraBehindPlayer>();
                LogCommand(shot, "before");
                if (c == "kill") {
                    plugin::Command<kSetCharHealth>(handle, 0);
                } else {
                    player->SetPedState(PEDSTATE_ARRESTED);
                }
            } else if (c == "vehicle") {
                const int model = shot.value;
                plugin::Command<kRequestModel>(model);
                plugin::Command<kLoadAllModelsNow>();
                const bool loaded = model > 0 && model < 20000 &&
                                    CStreaming::ms_aInfoForModel[model].m_nLoadState == 1;
                if (loaded) {
                    const CVector p = player->GetPosition();
                    int car = 0;
                    plugin::Command<kCreateCar>(model, p.x, p.y, p.z + 2.0f, &car);
                    plugin::Command<kWarpCharIntoCar>(handle, car);
                    plugin::Command<kMarkModelAsNoLongerNeeded>(model);
                }
                LogCommand(shot, loaded ? "created" : "MODEL NOT LOADED");
            } else if (c == "release") {
                // As a script does with a car it no longer needs (MARK_CAR_AS_NO_LONGER_NEEDED):
                // the vehicle made by the vehicle command stops being a mission car, so the
                // game treats it as any car (streams it out, a garage may store it).
                if (player->bInVehicle && player->m_pVehicle != nullptr) {
                    plugin::Command<kMarkCarAsNoLongerNeeded>(CPools::GetVehicleRef(player->m_pVehicle));
                    char what[48];
                    std::snprintf(what, sizeof(what), "created by %d now",
                                  static_cast<int>(player->m_pVehicle->m_nCreatedBy));
                    LogCommand(shot, what);
                } else {
                    LogCommand(shot, "NOT IN A VEHICLE");
                }
            } else if (c == "blips" || c == "toblip" || c == "killblip" || c == "loadblip") {
                // Test only (docs/spikes/61): the game's radar blips stand in for a
                // player's eyes on job targets.
                const CVector me = player->bInVehicle && player->m_pVehicle != nullptr
                                       ? player->m_pVehicle->GetPosition()
                                       : player->GetPosition();
                const int want = shot.value;  // 0 any, 1 car, 2 char, 4 coord
                std::string list;
                int best = -1;
                float bestDist = 1e9f;
                CVector bestAt;
                int acted = 0;
                for (unsigned i = 0; i < MAX_RADAR_TRACES; ++i) {
                    tRadarTrace& t = CRadar::ms_RadarTrace[i];
                    if (!t.m_bInUse) {
                        continue;
                    }
                    const int type = t.m_nBlipType;
                    CVector at = t.m_vecPos;
                    CVehicle* car = nullptr;
                    CPed* ped = nullptr;
                    if (type == 1) {
                        car = CPools::GetVehicle(static_cast<int>(t.m_nEntityHandle));
                        if (car != nullptr) {
                            at = car->GetPosition();
                        }
                    } else if (type == 2) {
                        ped = CPools::GetPed(static_cast<int>(t.m_nEntityHandle));
                        if (ped != nullptr) {
                            at = ped->GetPosition();
                        }
                    }
                    if ((type == 5 || type == 7) && c != "blips") {
                        continue;  // contact points and pickups: not job targets
                    }
                    const float dist = (at - me).Magnitude();
                    char one[200];
                    std::snprintf(one, sizeof(one),
                                  " [%u type=%d sprite=%d colour=%u at (%.1f, %.1f, %.1f) %.0f m%s%s]", i,
                                  type, static_cast<int>(t.m_nRadarSprite), t.m_nColour, at.x, at.y, at.z,
                                  dist, car != nullptr ? " car" : "",
                                  ped != nullptr ? (ped->m_fHealth <= 0.0f ? " ped dead" : " ped") : "");
                    if (c == "blips") {
                        if (dist <= shot.a) {
                            list += one;
                        }
                        continue;
                    }
                    list += one;
                    const bool kind = want == 0 || want == type;
                    // coord blips: only the plain ones a job sets (sprite 0), not map icons
                    const bool target = type == 1 || type == 2 || (type == 4 && t.m_nRadarSprite == 0);
                    if (c == "toblip" && kind && target && dist < bestDist) {
                        best = static_cast<int>(i);
                        bestDist = dist;
                        bestAt = at;
                    }
                    // A pistol hit from the player (a damage event, as the game makes for
                    // a shot), so the kill counts as the player's.
                    if (c == "killblip" && shot.value2 == 1 && t.m_nColour != 0 && t.m_nColour != 7) {
                        // red only (red 0, or threat 7 for a ped not marked friendly): friends (blue)
                        // and other colours are spared
                    } else if (c == "killblip" && dist <= shot.a) {
                        if (ped != nullptr && ped->m_fHealth > 0.0f) {
                            CWeapon::GenerateDamageEvent(ped, player, WEAPONTYPE_PISTOL, 1000, static_cast<ePedPieceTypes>(3), 0);
                            ++acted;
                        }
                        if (car != nullptr) {
                            CPed* in[9] = {car->m_pDriver};
                            for (int k = 0; k < 8; ++k) {
                                in[k + 1] = car->m_apPassengers[k];
                            }
                            for (CPed* p : in) {
                                if (p != nullptr && p != player && p->m_fHealth > 0.0f) {
                                    CWeapon::GenerateDamageEvent(p, player, WEAPONTYPE_PISTOL, 1000, static_cast<ePedPieceTypes>(3), 0);
                                    ++acted;
                                }
                            }
                        }
                    }
                    if (c == "loadblip" && ped != nullptr && ped->m_fHealth > 0.0f && !ped->bInVehicle &&
                        dist <= shot.a && dist < bestDist && player->bInVehicle &&
                        player->m_pVehicle != nullptr) {
                        best = static_cast<int>(i);
                        bestDist = dist;
                    }
                }
                char what[120];
                if (c == "blips") {
                    std::snprintf(what, sizeof(what), "blips within %.0f m:", shot.a);
                } else if (c == "killblip") {
                    std::snprintf(what, sizeof(what), "%d killed within %.0f m;", acted, shot.a);
                } else if (best < 0) {
                    std::snprintf(what, sizeof(what), "NO TARGET;");
                } else if (c == "loadblip") {
                    CPed* ped = CPools::GetPed(static_cast<int>(CRadar::ms_RadarTrace[best].m_nEntityHandle));
                    plugin::Command<kWarpCharIntoCarAsPassenger>(CPools::GetPedRef(ped),
                                                                 CPools::GetVehicleRef(player->m_pVehicle), -1);
                    std::snprintf(what, sizeof(what), "blip %d: ped put into the vehicle;", best);
                } else if (!player->bInVehicle || player->m_pVehicle == nullptr) {
                    std::snprintf(what, sizeof(what), "NOT IN A VEHICLE;");
                } else {
                    CVector2D dir(me.x - bestAt.x, me.y - bestAt.y);
                    const float len = dir.Magnitude();
                    if (len < 0.1f) {
                        dir = CVector2D(1.0f, 0.0f);
                    } else {
                        dir.x /= len;
                        dir.y /= len;
                    }
                    const float x = bestAt.x + dir.x * shot.a;
                    const float y = bestAt.y + dir.y * shot.a;
                    bool found = false;
                    CEntity* surface = nullptr;
                    float z = CWorld::FindGroundZFor3DCoord(x, y, bestAt.z + 3.0f, &found, &surface);
                    if (!found) {
                        z = bestAt.z;
                    }
                    const float heading = std::atan2(dir.x, -dir.y) * 57.29578f;
                    CVehicle* car = player->m_pVehicle;
                    const int ref = CPools::GetVehicleRef(car);
                    plugin::Command<kSetCarCoordinates>(ref, x, y, z + 1.0f);
                    plugin::Command<kSetCarHeading>(ref, heading);
                    car->m_vecMoveSpeed = CVector(0.0f, 0.0f, 0.0f);
                    car->m_vecTurnSpeed = CVector(0.0f, 0.0f, 0.0f);
                    std::snprintf(what, sizeof(what), "blip %d: vehicle at (%.1f, %.1f, %.1f) heading %.0f;",
                                  best, x, y, z + 1.0f, heading);
                }
                LogCommand(shot, (std::string(what) + list).c_str());
            } else if (c == "tofire" || c == "extinguish") {
                const CVector me = player->bInVehicle && player->m_pVehicle != nullptr
                                       ? player->m_pVehicle->GetPosition()
                                       : player->GetPosition();
                std::string list;
                int nearest = -1;
                float best = 1e9f;
                int out = 0;
                for (int i = 0; i < MAX_NUM_FIRES; ++i) {
                    CFire& f = gFireManager.m_aFires[i];
                    if (!f.m_nFlags.bActive) {
                        continue;
                    }
                    const CVector d = f.m_vecPosition - me;
                    const float dist = d.Magnitude();
                    char one[160];
                    std::snprintf(one, sizeof(one), " [%d %s at (%.1f, %.1f, %.1f) %.0f m target=%s]", i,
                                  f.m_nFlags.bCreatedByScript ? "script" : "other", f.m_vecPosition.x,
                                  f.m_vecPosition.y, f.m_vecPosition.z, dist,
                                  f.m_pEntityTarget == nullptr ? "none"
                                  : f.m_pEntityTarget->m_nType == ENTITY_TYPE_VEHICLE ? "vehicle"
                                  : f.m_pEntityTarget->m_nType == ENTITY_TYPE_PED   ? "ped"
                                                                                    : "other");
                    list += one;
                    if (c == "tofire" && f.m_nFlags.bCreatedByScript && dist < best) {
                        best = dist;
                        nearest = i;
                    }
                    if (c == "extinguish" && dist <= shot.a) {
                        f.Extinguish();
                        ++out;
                    }
                }
                char what[96];
                if (c == "extinguish") {
                    std::snprintf(what, sizeof(what), "%d fires put out within %.0f m;", out, shot.a);
                } else if (nearest < 0) {
                    std::snprintf(what, sizeof(what), "NO SCRIPT FIRE;");
                } else if (!player->bInVehicle || player->m_pVehicle == nullptr) {
                    std::snprintf(what, sizeof(what), "NOT IN A VEHICLE;");
                } else {
                    const CVector at = gFireManager.m_aFires[nearest].m_vecPosition;
                    CVector2D dir(me.x - at.x, me.y - at.y);
                    const float len = dir.Magnitude();
                    if (len < 0.1f) {
                        dir = CVector2D(1.0f, 0.0f);
                    } else {
                        dir.x /= len;
                        dir.y /= len;
                    }
                    const float x = at.x + dir.x * shot.a;
                    const float y = at.y + dir.y * shot.a;
                    bool found = false;
                    CEntity* surface = nullptr;
                    float z = CWorld::FindGroundZFor3DCoord(x, y, at.z + 20.0f, &found, &surface);
                    if (!found) {
                        z = at.z;
                    }
                    // facing the fire: heading 0 is north, counter-clockwise
                    const float heading = std::atan2(-(-dir.x), -dir.y) * 57.29578f;
                    CVehicle* car = player->m_pVehicle;
                    const int ref = CPools::GetVehicleRef(car);
                    plugin::Command<kSetCarCoordinates>(ref, x, y, z + 1.0f);
                    plugin::Command<kSetCarHeading>(ref, heading);
                    car->m_vecMoveSpeed = CVector(0.0f, 0.0f, 0.0f);
                    car->m_vecTurnSpeed = CVector(0.0f, 0.0f, 0.0f);
                    std::snprintf(what, sizeof(what), "fire %d: vehicle at (%.1f, %.1f, %.1f) heading %.0f;",
                                  nearest, x, y, z + 1.0f, heading);
                }
                LogCommand(shot, (std::string(what) + list).c_str());
            } else if (c == "carat") {
                if (player->bInVehicle && player->m_pVehicle != nullptr) {
                    CVehicle* car = player->m_pVehicle;
                    const int ref = CPools::GetVehicleRef(car);
                    plugin::Command<kSetCarCoordinates>(ref, shot.a, shot.b, shot.c);
                    plugin::Command<kSetCarHeading>(ref, shot.d);
                    car->m_vecMoveSpeed = CVector(0.0f, 0.0f, 0.0f);
                    car->m_vecTurnSpeed = CVector(0.0f, 0.0f, 0.0f);
                    const CVector p = car->GetPosition();
                    char what[96];
                    std::snprintf(what, sizeof(what), "vehicle %d at (%.2f, %.2f, %.2f) heading %.1f",
                                  static_cast<int>(car->m_nModelIndex), p.x, p.y, p.z, shot.d);
                    LogCommand(shot, what);
                } else {
                    LogCommand(shot, "NOT IN A VEHICLE");
                }
            } else if (c == "leave") {
                if (player->bInVehicle && player->m_pVehicle != nullptr) {
                    const CVector p = player->GetPosition();
                    plugin::Command<kWarpCharFromCarToCoord>(handle, p.x + 5.0f, p.y, p.z);
                }
                LogCommand(shot, "done");
            } else if (c == "counter") {
                const CVector spot = ShopCounter(shot.value2);
                if (spot.x != 0.0f || spot.y != 0.0f) {
                    plugin::Command<kSetCharCoordinates>(handle, spot.x, spot.y, spot.z);
                    LogCommand(shot, "on the counter spot");
                } else {
                    LogCommand(shot, "NO COUNTER SPOT (shop script not running)");
                }
            } else if (c == "control") {
                plugin::Command<kSetPlayerControl>(0, shot.value != 0);
                LogCommand(shot, shot.value != 0 ? "on" : "off");
            } else if (c == "money") {
                CWorld::Players[0].m_nMoney = shot.value;
                CWorld::Players[0].m_nDisplayMoney = shot.value;
                LogCommand(shot, "set");
            } else if (c == "pad") {
                gPadPress.button = shot.value;
                gPadPress.frames = 0;
                gPadPress.value = static_cast<short>(shot.a);
                gPadPress.until = now + static_cast<unsigned>(shot.value2);
                char what[64];
                std::snprintf(what, sizeof(what), "button %d held %d ms", shot.value,
                              shot.value2);
                LogCommand(shot, what);
            } else if (c == "key") {
                *KeyField(shot.name) = 255;
                LogCommand(shot, "down");
            } else if (c == "stats") {
                Log(("  stats " + shot.name + ": " + CollectibleStatus(shot.place.name) + " " +
                     PlayerStatus())
                        .c_str());
            } else if (c == "garages") {
                const CVector p = player->GetPosition();
                Log(("  garages " + shot.name + ": " + GaragesNear(p.x, p.y, shot.radius)).c_str());
            } else if (c == "pickups") {
                Log(("  pickups " + shot.name + ": " + PickupsNear(shot.radius)).c_str());
            } else if (c == "jumps") {
                Log(("  jumps " + shot.name + ": " + JumpsNear(shot.radius)).c_str());
            } else if (c == "tags") {
                Log(("  tags " + shot.name + ": " + TagsNear(shot.radius)).c_str());
            } else if (c == "give") {
                CWeaponInfo* info =
                    CWeaponInfo::GetWeaponInfo(static_cast<eWeaponType>(shot.value), 1);
                const int model = info != nullptr ? info->m_nModelId : -1;
                if (model > 0) {
                    plugin::Command<kRequestModel>(model);
                    plugin::Command<kLoadAllModelsNow>();
                }
                player->GiveWeapon(static_cast<eWeaponType>(shot.value), shot.value2, true);
                player->SetCurrentWeapon(static_cast<eWeaponType>(shot.value));
                char what[64];
                std::snprintf(what, sizeof(what), "weapon %d ammo %d (model %d)", shot.value,
                              shot.value2, model);
                LogCommand(shot, what);
            } else if (c == "aimfire") {
                plugin::Command<kFreezeCharPosition>(handle, false);
                gPadPress.button = 6;
                gPadPress.button2 = 17;
                gPadPress.frames = 0;
                gPadPress.value = 255;
                gPadPress.from2 = now + static_cast<unsigned>(shot.value);
                gPadPress.until = now + static_cast<unsigned>(shot.value2);
                LogCommand(shot, "aim held, fire later");
            } else if (c == "photo") {
                CPickups::PictureTaken();
                LogCommand(shot, "picture taken (CPickups::PictureTaken)");
            } else if (c == "scripts") {
                Log(("  scripts " + shot.name + ": " + ScriptState() + " " + PlayerStatus())
                        .c_str());
            } else if (c == "stat") {
                plugin::Command<kSetIntStat>(shot.value, shot.value2);
                char what[48];
                std::snprintf(what, sizeof(what), "stat %d set to %d", shot.value, shot.value2);
                LogCommand(shot, what);
            } else if (c == "wanted") {
                player->SetWantedLevel(shot.value);
                LogCommand(shot, "set");
            } else if (c == "report") {
                reportsBefore_ = playAids.ReportsWritten();
                playAids.RequestReport();
            } else if (c == "clock") {
                // clock <hour>: the hour camera shots force from now on (default 12)
                gShotHour = shot.value < 0 ? 0 : shot.value % 24;
                plugin::Command<kSetTimeOfDay>(gShotHour, 0);
                LogCommand(shot, "set");
            } else if (c == "weather") {
                // weather <id>: the game's weather forced from now on (-1 releases it),
                // so pictures compared across runs share their light (docs/spikes/28)
                if (shot.value < 0) {
                    CWeather::ReleaseWeather();
                } else {
                    CWeather::ForceWeatherNow(static_cast<short>(shot.value));
                }
                LogCommand(shot, shot.value < 0 ? "released" : "forced");
            } else if (c == "limiter") {
                // limiter <ms>: test only (docs/spikes/28): the minimum frame time of the
                // wait loop at the top of Idle (0x53E920, "cmp eax, 14"); the byte is
                // checked before it is changed.
                unsigned char* imm = reinterpret_cast<unsigned char*>(0x53E94C);
                char what[96];
                if (imm[-2] == 0x83 && imm[-1] == 0xF8) {
                    const unsigned char before = *imm;
                    const unsigned char value = static_cast<unsigned char>(shot.value & 0x7F);
                    DWORD old = 0;
                    VirtualProtect(imm, 1, PAGE_EXECUTE_READWRITE, &old);
                    *imm = value;
                    VirtualProtect(imm, 1, old, &old);
                    FlushInstructionCache(GetCurrentProcess(), imm, 1);
                    std::snprintf(what, sizeof(what), "wait loop %u -> %u ms", before, value);
                } else {
                    const unsigned char* at = reinterpret_cast<const unsigned char*>(0x53E920);
                    std::string hex;
                    char b3[4];
                    for (int i = 0; i < 0x50; ++i) {
                        std::snprintf(b3, sizeof(b3), "%02x", at[i]);
                        hex += b3;
                    }
                    Log(("limiter: Idle bytes in memory " + hex).c_str());
                    std::snprintf(what, sizeof(what), "wait loop not found, nothing changed");
                }
                LogCommand(shot, what);
            } else if (c == "bottomclouds") {
                // bottomclouds <0|1>: test only (the beige haze, PLAN 2026-12-04): 0 skips the
                // game's bottom clouds (the call to CClouds::RenderBottomFromHeight, 0x7154B0,
                // from RenderScene at 0x53E121), 1 puts the call back. The five bytes are
                // checked before they are changed.
                unsigned char* at = reinterpret_cast<unsigned char*>(0x53E121);
                static const unsigned char kCall[5] = {0xE8, 0x8A, 0x73, 0x1D, 0x00};
                static const unsigned char kNops[5] = {0x90, 0x90, 0x90, 0x90, 0x90};
                const bool isCall = std::memcmp(at, kCall, 5) == 0;
                const bool isNops = std::memcmp(at, kNops, 5) == 0;
                const char* what = "call not found, nothing changed";
                if (isCall || isNops) {
                    DWORD old = 0;
                    VirtualProtect(at, 5, PAGE_EXECUTE_READWRITE, &old);
                    std::memcpy(at, shot.value != 0 ? kCall : kNops, 5);
                    VirtualProtect(at, 5, old, &old);
                    FlushInstructionCache(GetCurrentProcess(), at, 5);
                    what = shot.value != 0 ? "bottom clouds on" : "bottom clouds off";
                }
                LogCommand(shot, what);
            } else if (c == "profile") {
                // profile <0|1>: sample the main thread during the following sweeps
                gProfileSweeps = shot.value != 0;
                LogCommand(shot, gProfileSweeps ? "on" : "off");
            } else if (c == "hud") {
                plugin::Command<kDisplayHud>(shot.value != 0);
                plugin::Command<kDisplayRadar>(shot.value != 0);
                LogCommand(shot, shot.value != 0 ? "on" : "off");
            } else if (c == "cars") {
                const CVector p = player->GetPosition();
                const float x = shot.value ? shot.place.x : p.x;
                const float y = shot.value ? shot.place.y : p.y;
                Log(("  cars " + shot.name + ": " + VehiclesNear(x, y, p.z, shot.radius)).c_str());
                Log(("  cars " + shot.name + ": " + GeneratorStatus()).c_str());
            } else if (c == "gens") {
                CTheCarGenerators::GenerateEvenIfPlayerIsCloseCounter = 20;
                LogCommand(shot, "spawn as after a respawn");
            } else if (c == "zonescan") {
                ZoneScan(shot.value > 0 ? static_cast<float>(shot.value) : 100.0f);
            } else if (c == "newgame") {
                LogCommand(shot, ("before, " + GeneratorStatus()).c_str());
                restarting_ = true;
                restartFrame_ = frame_;
                FrontEndMenuManager.m_bWantToRestart = true;
            } else if (c == "loadgame") {
                // The pause menu's load path (CMenuManager::ProcessFileActions, load
                // screen, read in gta-reversed): the slot's file must pass the game's
                // own check (CheckSlotDataValid, which reads it through the save-name
                // buffer), then the settings for starting a game, the slot, and the
                // load flag; the main loop then restarts and loads (GenericLoad).
                const int slot = shot.value - 1;
                if (CGenericGameStorage::CheckSlotDataValid(slot, false)) {
                    FrontEndMenuManager.m_nSelectedSaveGame = static_cast<char>(slot);
                    CGame::bMissionPackGame = 0;
                    FrontEndMenuManager.DoSettingsBeforeStartingAGame();
                    FrontEndMenuManager.m_bWantToLoad = true;
                    restarting_ = true;
                    restartFrame_ = frame_;
                    LogCommand(shot, "slot valid, loading");
                } else {
                    LogCommand(shot, "SLOT NOT VALID, nothing loaded");
                }
            } else if (c == "globals") {
                std::string text;
                char one[48];
                const int stride = shot.a >= 4.0f ? static_cast<int>(shot.a) : 4;
                for (int i = 0; i < shot.value2; ++i) {
                    const int offset = shot.value + i * stride;
                    int v = 0;
                    if (CTheScripts::ScriptSpace != nullptr && offset >= 0 && offset + 4 <= 43800) {
                        std::memcpy(&v, CTheScripts::ScriptSpace + offset, 4);
                    }
                    std::snprintf(one, sizeof(one), "%s%d=%d", i ? " " : "", offset, v);
                    text += one;
                }
                Log(("  globals " + shot.name + ": " + text).c_str());
            }
            return;
        }
        if (teleporter.Busy()) {
            return;
        }
        if (!started_) {
            // Timing starts once any teleport is done.
            started_ = true;
            startTime_ = now;
            nextLog_ = now;
        }
        const unsigned elapsed = now - startTime_;
        const unsigned wanted = FindPlayerWanted() != nullptr ? FindPlayerWanted()->m_nWantedLevel : 0;
        maxWanted_ = wanted > maxWanted_ ? wanted : maxWanted_;
        bool done = true;
        if (c == "place") {
            done = elapsed >= 2000;
            if (done) {
                LogCommand(shot, "arrived");
            }
        } else if (c == "hold" || c == "holdattack" || c == "kill" || c == "arrest") {
            const unsigned char state = CWorld::Players[0].m_nPlayerState;
            if (state != lastPlayerState_) {
                char what[64];
                std::snprintf(what, sizeof(what), "player state %d -> %d at %u ms",
                              lastPlayerState_, state, elapsed);
                LogCommand(shot, what);
                lastPlayerState_ = state;
            }
            if (state != 0) {
                stateChanged_ = true;
            }
            // Only while the arrest has not taken at all (not again after the respawn).
            if (c == "arrest" && !stateChanged_ && !arrestFallback_) {
                if (elapsed < 2000) {
                    player->SetPedState(PEDSTATE_ARRESTED);
                } else {
                    // The ped state alone did not take: do what CGameLogic::Update does
                    // when it sees an arrested player (CPlayerInfo::ArrestPlayer at
                    // 0x56E5D0 per gta-reversed; game logic state 2 is "busted").
                    plugin::CallMethod<0x56E5D0, CPlayerInfo*>(&CWorld::Players[0]);
                    CGameLogic::GameState = 2;
                    CGameLogic::TimeOfLastEvent = now;
                    arrestFallback_ = true;
                    LogCommand(shot, "ped state did not take, called ArrestPlayer");
                }
            }
            if (now >= nextLog_) {
                char what[48];
                std::snprintf(what, sizeof(what), "t=%u", elapsed / 1000);
                LogCommand(shot, what);
                nextLog_ += 1000;
            }
            done = elapsed >= static_cast<unsigned>(shot.value) * 1000u;
            if (done) {
                char what[48];
                std::snprintf(what, sizeof(what), "done, highest wanted level %u", maxWanted_);
                LogCommand(shot, what);
            }
        } else if (c == "rays" || c == "near") {
            // Let objects and dummies near the spot appear first.
            done = elapsed >= 1500;
            if (done) {
                const CVector p = player->GetPosition();
                float z = shot.place.z;
                if (shot.place.ground) {
                    bool found = false;
                    CEntity* surface = nullptr;
                    z = CWorld::FindGroundZFor3DCoord(shot.place.x, shot.place.y, p.z + 1.0f,
                                                      &found, &surface) +
                        shot.place.z;
                }
                LogCommand(shot, "at");
                if (c == "rays") {
                    RayFan("  rays " + shot.name, shot.place.x, shot.place.y, z, shot.a, shot.b,
                           shot.c, shot.d, false, nullptr);
                } else {
                    LogNear("  near " + shot.name, shot.place.x, shot.place.y, z + 1.0f, shot.a);
                }
            }
        } else if (c == "ahead") {
            if (!aheadAsked_ && elapsed >= 1000) {
                aheadAsked_ = true;
                reportsBefore_ = playAids.ReportsWritten();
                playAids.RequestAhead();
            }
            done = aheadAsked_ && (playAids.ReportsWritten() > reportsBefore_ || elapsed > 6000);
            if (done) {
                aheadAsked_ = false;
            }
        } else if (c == "menu") {
            const unsigned long long wall = GetTickCount64();
            if (pauseMapStart_ == 0) {
                pauseMapStart_ = wall;
            }
            if (gMenuRunning && !FrontEndMenuManager.m_bMenuActive && gMenuTokenNext == 0 &&
                (wall - pauseMapStart_) % 2000 < 20) {
                FrontEndMenuManager.m_bStartUpFrontEndRequested = true;
            }
            done = gMenuDone || wall - pauseMapStart_ > 120000;
            if (done) {
                pauseMapStart_ = 0;
                LogCommand(shot, gMenuDone ? "done" : "GAVE UP");
                gMenuRunning = false;
                gMenuDone = false;
                if (FrontEndMenuManager.m_bMenuActive) {
                    FrontEndMenuManager.m_bShutDownFrontEndRequested = true;
                }
            }
        } else if (c == "pausemap") {
            // Wall-clock limit: game time can stand still while a menu is pending. The
            // menu is asked for again every 2 s until it shows.
            const unsigned long long wall = GetTickCount64();
            if (pauseMapStart_ == 0) {
                pauseMapStart_ = wall;
            }
            if (gPauseMapState == 1 && !FrontEndMenuManager.m_bMenuActive &&
                (wall - pauseMapStart_) % 2000 < 20) {
                FrontEndMenuManager.m_bStartUpFrontEndRequested = true;
            }
            done = gPauseMapState == 4 || wall - pauseMapStart_ > 20000;
            if (done) {
                pauseMapStart_ = 0;
                LogCommand(shot, gPauseMapState == 4 ? "done" : "GAVE UP");
                if (FrontEndMenuManager.m_bMenuActive) {
                    FrontEndMenuManager.m_bShutDownFrontEndRequested = true;
                }
                gPauseMapState = 0;
            }
        } else if (c == "bench") {
            done = BenchFrame(shot, handle, now, elapsed);
        } else if (c == "sweep") {
            // 1.5 s settle at the start point, then fly to the end point.
            const float settle = 1500.0f;
            float t = (static_cast<float>(elapsed) - settle) / (shot.sweepSeconds * 1000.0f);
            t = t < 0.0f ? 0.0f : (t > 1.0f ? 1.0f : t);
            const float x = shot.a + (shot.d - shot.a) * t;
            const float y = shot.b + (shot.e - shot.b) * t;
            float z = shot.c + (shot.radius - shot.c) * t;
            if (shot.c < 0.0f) {
                // Terrain following: -z0 metres above the ground ahead, smoothed.
                bool found = false;
                CEntity* surface = nullptr;
                float ground = -1000.0f;
                for (int k = 0; k <= 4; ++k) {
                    const float f = static_cast<float>(k) / 4.0f;
                    const float gx = shot.a + (shot.d - shot.a) * t + (shot.d - shot.a) /
                        (std::sqrt((shot.d - shot.a) * (shot.d - shot.a) + (shot.e - shot.b) * (shot.e - shot.b)) + 1e-3f) * 60.0f * f;
                    const float gy = shot.b + (shot.e - shot.b) * t + (shot.e - shot.b) /
                        (std::sqrt((shot.d - shot.a) * (shot.d - shot.a) + (shot.e - shot.b) * (shot.e - shot.b)) + 1e-3f) * 60.0f * f;
                    const float g = CWorld::FindGroundZForCoord(gx, gy);
                    ground = g > ground ? g : ground;
                }
                (void)found;
                (void)surface;
                const float want = ground - shot.c;
                sweepZ_ = sweepFrames_ == 0 && t <= 0.0f ? want : sweepZ_ + (want - sweepZ_) * 0.08f;
                sweepZ_ = sweepZ_ < want - 5.0f ? want - 5.0f : sweepZ_;
                z = sweepZ_;
            }
            float dx = shot.d - shot.a, dy = shot.e - shot.b;
            const float len = std::sqrt(dx * dx + dy * dy) + 1e-3f;
            dx /= len;
            dy /= len;
            // In a vehicle the player rides 25 m under the camera, so the camera is not
            // inside the vehicle (the aerial check of docs/spikes/27).
            plugin::Command<kSetCharCoordinates>(handle, x, y,
                                                 z - (FindPlayerVehicle() ? 25.0f : 3.0f));
            plugin::Command<kSetFixedCameraPosition>(x, y, z, 0.0f, 0.0f, 0.0f);
            plugin::Command<kPointCameraAtPoint>(x + dx * 200.0f, y + dy * 200.0f, z - 28.0f, 2);
            TheCamera.m_fFadeAlpha = 0.0f;
            if (static_cast<float>(elapsed) > settle) {
                if (sweepFrames_ == 0) {
                    sweepWallStart_ = GetTickCount64();
                }
                ++sweepFrames_;
                KeepMax(sweepMost_, ReadRenderCounts());
                sweepDraws_ += gDrawLast.draws;
                sweepTriangles_ += gDrawLast.triangles;
                sweepTextures_ += gDrawLast.textures;
                sweepDrawsMost_ = gDrawLast.draws > sweepDrawsMost_ ? gDrawLast.draws
                                                                    : sweepDrawsMost_;
            }
            if (now >= nextLog_ && sweepPicture_.empty()) {
                const HandoverCount h = CountHandover(shot.value2, shot.sweepCount);
                char name[96];
                std::snprintf(name, sizeof(name), "%s_%02d", shot.name.c_str(), sweepIndex_++);
                char what[600];
                const AddressSpace as = MeasureAddressSpace();
                const RenderCounts rc = ReadRenderCounts();
                std::snprintf(what, sizeof(what),
                              "%s t=%.2f fps=%.0f cam=(%.0f, %.0f, %.0f) tiles loaded %d fading %d, "
                              "stand-ins loaded %d fading %d, streaming %.1f/%.1f MB, address space "
                              "free %.0f largest %.0f private %.0f MB, render visible %u lods %u "
                              "superlods %u invisible %u sky %d draws %u triangles %u textures %u",
                              name, t, CTimer::game_FPS, x, y, z, h.tilesLoaded, h.tilesFading,
                              h.lodsLoaded, h.lodsFading, CStreaming::ms_memoryUsed / 1048576.0f,
                              CStreaming::ms_memoryAvailable / 1048576.0f, as.freeMb,
                              as.largestFreeMb, as.privateMb, rc.visible, rc.lods, rc.superLods,
                              rc.invisible, rc.sky ? 1 : 0, gDrawLast.draws, gDrawLast.triangles,
                              gDrawLast.textures);
                LogCommand(shot, what);
                sweepPicture_ = name;
                nextLog_ = now + static_cast<unsigned>(shot.value);
            }
            done = t >= 1.0f && sweepPicture_.empty();
            if (done) {
                char what[440];
                const double wall = (GetTickCount64() - sweepWallStart_) / 1000.0;
                const double frames = sweepFrames_ > 0 ? sweepFrames_ : 1;
                std::snprintf(what, sizeof(what),
                              "done, %d frames in %.1f s wall clock: %.1f fps (pictures included); "
                              "most in the render lists: visible %u of %u, lods %u of %u, "
                              "superlods %u of 50, invisible %u of 150; in the sky %d; "
                              "per frame: draws %.0f (most %u), triangles %.0f, texture changes %.0f",
                              sweepFrames_, wall, wall > 0 ? sweepFrames_ / wall : 0.0,
                              sweepMost_.visible, gLimitsRaised ? kRenderListSize : 1000u,
                              sweepMost_.lods, gLimitsRaised ? kRenderListSize : 1000u,
                              sweepMost_.superLods,
                              sweepMost_.invisible, sweepMost_.sky ? 1 : 0, sweepDraws_ / frames,
                              sweepDrawsMost_, sweepTriangles_ / frames, sweepTextures_ / frames);
                LogCommand(shot, what);
                gProfiler.Stop(shot.name);
                LogPools(("sweep " + shot.name + " end").c_str());
            }
        } else if (c == "walk") {
            const CVector p = player->GetPosition();
            if (now >= nextLog_) {
                bool found = false;
                CEntity* surface = nullptr;
                const float ground =
                    CWorld::FindGroundZFor3DCoord(p.x, p.y, p.z + 2.0f, &found, &surface);
                char what[160];
                std::snprintf(what, sizeof(what), "t=%.1f ground below %s%.2f (model %d)",
                              elapsed / 1000.0f, found ? "at " : "NONE ", found ? ground : 0.0f,
                              found && surface != nullptr ? surface->m_nModelIndex : -1);
                LogCommand(shot, what);
                nextLog_ += 500;
            }
            const float dx = p.x - shot.a;
            const float dy = p.y - shot.b;
            done = elapsed >= static_cast<unsigned>(shot.d * 1000.0f) ||
                   (elapsed > 1000 && dx * dx + dy * dy < 0.8f * 0.8f);
        } else if (c == "racer") {
            CVehicle* car = racer_;
            bool alive = false;
            for (int i = 0; car != nullptr && i < CPools::ms_pVehiclePool->m_nSize; ++i) {
                alive = alive || CPools::ms_pVehiclePool->GetAt(i) == car;
            }
            if (!alive) {
                LogCommand(shot, "no car");
                done = true;
            } else {
                const CVector p = car->GetPosition();
                const float left = std::sqrt((p.x - shot.place.x) * (p.x - shot.place.x) +
                                             (p.y - shot.place.y) * (p.y - shot.place.y));
                const bool arrived = left < 20.0f;
                done = arrived || elapsed >= static_cast<unsigned>(shot.c * 1000.0f);
                if (now >= nextLog_ || done) {
                    const CVector& v = car->m_vecMoveSpeed;
                    char what[200];
                    std::snprintf(what, sizeof(what),
                                  "t=%.1f at (%.1f, %.1f, %.1f) %.0fdeg %.0fkmh L%d mission %d, %.0f m "
                                  "to go%s",
                                  elapsed / 1000.0f, p.x, p.y, p.z, car->GetHeading() * 57.29578f,
                                  std::sqrt(v.x * v.x + v.y * v.y) * 50.0f * 3.6f,
                                  static_cast<int>(car->m_autoPilot.m_nCurrentLane),
                                  static_cast<int>(car->m_autoPilot.m_nCarMission), left,
                                  arrived ? " ARRIVED" : (done ? " TIME UP" : ""));
                    LogCommand(shot, what);
                    nextLog_ = now + 500;
                }
            }
        } else if (c == "push") {
            // Drive or walk the player along a heading at a set speed (map edge tests).
            // A negative speed launches: the speed is set for the first 250 ms only, then
            // the physics run free (barrier and parapet tests).
            CVehicle* vehicle = player->bInVehicle ? player->m_pVehicle : nullptr;
            const bool launch = shot.b < 0.0f;
            const CVector dir = HeadingDirection(shot.a) * (std::fabs(shot.b) / 50.0f);
            if (launch && elapsed >= 250) {
                // free
            } else if (vehicle != nullptr) {
                vehicle->m_vecMoveSpeed.x = dir.x;
                vehicle->m_vecMoveSpeed.y = dir.y;
            } else if (CWorld::Players[0].m_nPlayerState == 0) {
                player->m_vecMoveSpeed.x = dir.x;
                player->m_vecMoveSpeed.y = dir.y;
            }
            const unsigned char state = CWorld::Players[0].m_nPlayerState;
            if (state != lastPlayerState_) {
                char what[64];
                std::snprintf(what, sizeof(what), "player state %d -> %d at %u ms",
                              lastPlayerState_, state, elapsed);
                LogCommand(shot, what);
                lastPlayerState_ = state;
            }
            if (now >= nextLog_) {
                const CVector p = player->GetPosition();
                bool found = false;
                CEntity* surface = nullptr;
                const float ground =
                    CWorld::FindGroundZFor3DCoord(p.x, p.y, p.z + 2.0f, &found, &surface);
                char what[160];
                std::snprintf(what, sizeof(what), "t=%.1f ground below %s%.1f (model %d)",
                              elapsed / 1000.0f, found ? "at " : "NONE ", found ? ground : 0.0f,
                              found && surface != nullptr ? surface->m_nModelIndex : -1);
                LogCommand(shot, what);
                nextLog_ += 500;
            }
            done = elapsed >= static_cast<unsigned>(shot.c * 1000.0f);
        } else if (c == "drive") {
            // Steer by the speed vector and the yaw rate only: roll and pitch are the
            // physics' own, so the logged tilt is what the road does to the car.
            CVehicle* vehicle = player->bInVehicle ? player->m_pVehicle : nullptr;
            float total = 0.0f;
            for (std::size_t k = 1; k < shot.route.size(); ++k) {
                total += (shot.route[k] - shot.route[k - 1]).Magnitude();
            }
            const unsigned limit = static_cast<unsigned>((total / shot.a * 2.0f + 8.0f) * 1000.0f);
            if (vehicle == nullptr) {
                LogCommand(shot, "no vehicle");
                done = true;
            } else {
                const CVector p = vehicle->GetPosition();
                std::size_t& k = routeIndex_;
                while (k + 1 < shot.route.size() &&
                       (CVector2D(p.x, p.y) - shot.route[k]).Magnitude() < 4.0f) {
                    ++k;
                }
                const CVector2D to = shot.route[k] - CVector2D(p.x, p.y);
                const float dist = to.Magnitude();
                const bool arrived = k + 1 == shot.route.size() && dist < 4.0f;
                if (!arrived && dist > 1e-3f) {
                    const float vx = to.x / dist, vy = to.y / dist;
                    vehicle->m_vecMoveSpeed.x = vx * shot.a / 50.0f;
                    vehicle->m_vecMoveSpeed.y = vy * shot.a / 50.0f;
                    const CVector f = vehicle->GetForward();
                    const float want = std::atan2(vy, vx);
                    const float have = std::atan2(f.y, f.x);
                    float err = want - have;
                    while (err > 3.14159265f) err -= 6.2831853f;
                    while (err < -3.14159265f) err += 6.2831853f;
                    float turn = err / 15.0f;
                    turn = turn > 0.08f ? 0.08f : (turn < -0.08f ? -0.08f : turn);
                    vehicle->m_vecTurnSpeed.z = turn;
                }
                if (now >= nextLog_) {
                    const CVector r = vehicle->GetRight();
                    const CVector f = vehicle->GetForward();
                    bool found = false;
                    CEntity* surface = nullptr;
                    const float ground =
                        CWorld::FindGroundZFor3DCoord(p.x, p.y, p.z + 2.0f, &found, &surface);
                    int wheels = -1;
                    if (vehicle->m_nVehicleClass == VEHICLE_AUTOMOBILE) {
                        wheels = static_cast<CAutomobile*>(vehicle)->m_nNumContactWheels;
                    }
                    char what[240];
                    std::snprintf(what, sizeof(what),
                                  "t=%.2f pos=(%.2f, %.2f, %.3f) ground=%.3f roll=%.2f pitch=%.2f "
                                  "vz=%.3f wheels=%d point=%u",
                                  elapsed / 1000.0f, p.x, p.y, p.z, found ? ground : -999.0f,
                                  std::asin(r.z) * 57.29578f, std::asin(f.z) * 57.29578f,
                                  vehicle->m_vecMoveSpeed.z * 50.0f, wheels,
                                  static_cast<unsigned>(k));
                    LogCommand(shot, what);
                    nextLog_ += 250;
                }
                done = arrived || elapsed >= limit;
                if (done) {
                    LogCommand(shot, arrived ? "arrived" : "time limit");
                }
            }
        } else if (c == "trainwait" || c == "xing") {
            const bool xing = c == "xing";
            if (!camSet_) {
                camSet_ = true;
                plugin::Command<kSetPlayerControl>(0, false);
                plugin::Command<kDisplayHud>(false);
                plugin::Command<kDisplayRadar>(false);
                plugin::Command<kSetTimeOfDay>(gShotHour, 0);
                plugin::Command<kForceWeatherNow>(1);
                const CVector p = player->GetPosition();
                camPos_ = xing ? CVector(shot.x, shot.y, shot.z) : CVector(p.x, p.y, p.z + 2.5f);
                plugin::Command<kSetFixedCameraPosition>(camPos_.x, camPos_.y, camPos_.z, 0.0f,
                                                         0.0f, 0.0f);
                plugin::Command<kPointCameraAtPoint>(xing ? shot.lookX : camPos_.x + 50.0f,
                                                     xing ? shot.lookY : camPos_.y,
                                                     xing ? shot.lookZ : camPos_.z - 2.0f, 2);
                LogCommand(shot, "camera set");
            }
            TheCamera.m_fFadeAlpha = 0.0f;
            const float px = xing ? shot.lookX : camPos_.x;
            const float py = xing ? shot.lookY : camPos_.y;
            float td = 0.0f;
            CTrain* closest = TrainMonitor::Nearest(px, py, td);
            const unsigned every = xing ? 2000u : static_cast<unsigned>(shot.a);
            const float reach = xing ? 150.0f : 160.0f;
            if (!xing && closest != nullptr && td < 400.0f) {
                // Look at the nearest carriage.
                const CVector q = closest->GetPosition();
                plugin::Command<kSetFixedCameraPosition>(camPos_.x, camPos_.y, camPos_.z, 0.0f,
                                                         0.0f, 0.0f);
                plugin::Command<kPointCameraAtPoint>(q.x, q.y, q.z, 2);
            }
            if (xing && now >= nextLog_) {
                nextLog_ = now + 1000;
                char head[64];
                std::snprintf(head, sizeof(head), "t=%u ", elapsed / 1000);
                Log(("  xing " + shot.name + " " + head +
                     CrossingText(shot.lookX, shot.lookY, shot.a))
                        .c_str());
            }
            const bool wantPicture = closest != nullptr && td < reach && pictures_ < shot.value2 &&
                                     (pictures_ == 0 || now >= lastPicture_ + every);
            if (wantPicture && sweepPicture_.empty()) {
                char name[96];
                std::snprintf(name, sizeof(name), "%s_%02d", shot.name.c_str(), pictures_++);
                sweepPicture_ = name;
                lastPicture_ = now;
                const std::string text = TrainText(TrainMonitor::Head(closest));
                char what[800];
                std::snprintf(what, sizeof(what), "picture %s, carriage %.0f m: %s", name, td,
                              text.c_str());
                LogCommand(shot, what);
            }
            const bool timeUp = elapsed >= static_cast<unsigned>(shot.value) * 1000u;
            if (timeUp && pictures_ == 0 && sweepPicture_.empty()) {
                // Nothing came: one picture of the empty view.
                sweepPicture_ = shot.name + "_none";
                pictures_ = -1;
                LogCommand(shot, closest != nullptr ? "time up, train too far" : "time up, NO TRAIN");
            }
            done = sweepPicture_.empty() &&
                   (timeUp || (shot.value2 > 0 && pictures_ >= shot.value2));
            if (done) {
                LogCommand(shot, "done");
            }
        } else if (c == "trainmake" || c == "trainspeed") {
            done = elapsed >= 500;
        } else if (c == "trainride") {
            done = elapsed >= 1500;
            if (done) {
                const bool in = player->bInVehicle && IsTrain(player->m_pVehicle);
                if (!in && rideTrain_ != nullptr) {
                    // Fallback: stand the player on top of the carriage.
                    CColModel* col = rideTrain_->GetColModel();
                    const CVector q = rideTrain_->GetPosition();
                    const float top = col != nullptr ? col->m_boundBox.m_vecMax.z : 4.0f;
                    plugin::Command<kSetCharCoordinates>(handle, q.x, q.y, q.z + top + 1.0f);
                }
                const std::string text =
                    in ? TrainText(TrainMonitor::Head(static_cast<CTrain*>(player->m_pVehicle)))
                       : std::string();
                char what[800];
                std::snprintf(what, sizeof(what), "%s; %s",
                              in ? "IN THE TRAIN" : "warp did not take, put on top", text.c_str());
                LogCommand(shot, what);
            }
        } else if (c == "traindrive") {
            // Hold the train at a speed (metres per second; the game's train speed is
            // per 1/50 s step) and log it every 0.5 s.
            CTrain* t = ChosenTrain();
            if (t != nullptr) {
                for (CTrain* k = TrainMonitor::Head(t); k != nullptr; k = k->m_pNextCarriage) {
                    k->m_fTrainSpeed = shot.a / 50.0f;
                }
            }
            if (now >= nextLog_) {
                nextLog_ = now + 500;
                const std::string text =
                    t != nullptr ? TrainText(TrainMonitor::Head(t)) : std::string("NO TRAIN");
                char what[800];
                std::snprintf(what, sizeof(what), "t=%.1f in_train=%d %s", elapsed / 1000.0f,
                              player->bInVehicle && IsTrain(player->m_pVehicle) ? 1 : 0,
                              text.c_str());
                LogCommand(shot, what);
            }
            done = elapsed >= static_cast<unsigned>(shot.c * 1000.0f);
        } else if (c == "report") {
            done = playAids.ReportsWritten() > reportsBefore_ || elapsed > 5000;
        } else if (c == "wait") {
            done = elapsed >= static_cast<unsigned>(shot.value);
        } else if (c == "counter") {
            done = elapsed >= static_cast<unsigned>(shot.value) * 1000u;
            if (done) {
                Log(("  counter " + shot.name + ": " + ScriptState()).c_str());
            }
        } else if (c == "key") {
            if (elapsed >= static_cast<unsigned>(shot.value2)) {
                *KeyField(shot.name) = 0;
            }
            done = elapsed >= static_cast<unsigned>(shot.value2) + 300u;
        } else if (c == "pad" || c == "aimfire") {
            // The press, then 300 ms released, so the next press is a new one.
            done = elapsed >= static_cast<unsigned>(shot.value2) + 300u;
        } else if (c == "newgame") {
            // Done some time after the restart has gone through.
            done = !FrontEndMenuManager.m_bWantToRestart && frame_ > restartFrame_ + 600;
            if (done) {
                restarting_ = false;
                LogCommand(shot, ("after, " + GeneratorStatus()).c_str());
            }
        } else if (c == "loadgame") {
            // Done some time after the load has gone through (or at once if it was refused).
            done = !restarting_ || (!FrontEndMenuManager.m_bWantToLoad &&
                                    !FrontEndMenuManager.m_bWantToRestart &&
                                    frame_ > restartFrame_ + 600);
            if (done && restarting_) {
                restarting_ = false;
                LogCommand(shot, "after the load");
            }
        }
        if (!done) {
            return;
        }
        if (shot.picture) {
            plugin::Command<kDoFade>(0, 1);
            TheCamera.m_fFadeAlpha = 0.0f;
            capture_ = true;
        } else {
            prepared_ = false;
            ++next_;
        }
    }

private:
    // The zone and name the game reports at points over the whole map: one log line
    // per text key with the name, the number of points and one label, and a count of
    // labels that are not ours (stock zones would be "not SZ").
    static void ZoneScan(float step) {
        struct Seen {
            std::string key, name, label;
            int count;
        };
        std::vector<Seen> seen;
        int points = 0, ours = 0, outside = 0;
        for (float y = -3000.0f + step / 2; y < 3000.0f; y += step) {
            for (float x = -3000.0f + step / 2; x < 3000.0f; x += step) {
                CVector pos(x, y, 50.0f);
                const CZone* zone = CTheZones::FindSmallestZoneForPosition(pos, false);
                ++points;
                char label[9] = "none";
                char key[9] = "none";
                if (zone != nullptr) {
                    std::memcpy(label, zone->m_szLabel, 8);
                    label[8] = '\0';
                    std::memcpy(key, zone->m_szTextKey, 8);
                    key[8] = '\0';
                }
                if (label[0] == 'S' && label[1] == 'Z') {
                    ++ours;
                } else {
                    ++outside;
                }
                bool found = false;
                for (Seen& one : seen) {
                    if (one.key == key) {
                        ++one.count;
                        found = true;
                        break;
                    }
                }
                if (!found) {
                    const char* name = zone != nullptr ? TheText.Get(key) : "";
                    seen.push_back({key, PlainText(name != nullptr ? name : "", 40), label, 1});
                }
            }
        }
        char head[160];
        std::snprintf(head, sizeof(head),
                      "  zonescan: %d points every %.0f m, %d in SZ boxes, %d elsewhere, %zu names",
                      points, step, ours, outside, seen.size());
        Log(head);
        for (const Seen& one : seen) {
            char line[160];
            std::snprintf(line, sizeof(line), "  zonescan %s \"%s\" %d (e.g. %s)", one.key.c_str(),
                          one.name.c_str(), one.count, PlainText(one.label, 8).c_str());
            Log(line);
        }
    }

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
        const float lz = shot.lookZ;
        Log(("  near " + shot.name + ": " + VehiclesNear(shot.lookX, shot.lookY, lz, 60.0f)).c_str());
    }

    std::vector<Shot> shots_;
    unsigned waitUntil_ = 0;
    unsigned frame_ = 0;
    unsigned settle_ = 0;
    std::size_t next_ = 0;
    bool prepared_ = false;
    bool capture_ = false;
    bool done_ = false;
    std::size_t routeIndex_ = 1;
    bool sawDraw_ = false;
    bool scriptsParked_ = false;
    bool keepScripts_ = false;  // a "keepscripts" line: leave the script threads running
    // Command lines
    bool started_ = false;
    unsigned startTime_ = 0;
    unsigned nextLog_ = 0;
    CVehicle* racer_ = nullptr;  // racer: the car made for the test
    unsigned long long pauseMapStart_ = 0;  // pausemap: wall clock at the start
    std::string sweepPicture_;  // sweep: save this picture at the next draw
    RenderCounts sweepMost_;    // sweep: the largest render list counts seen
    double sweepDraws_ = 0.0, sweepTriangles_ = 0.0, sweepTextures_ = 0.0;  // sums per frame
    unsigned sweepDrawsMost_ = 0;
    int sweepIndex_ = 0;
    int sweepFrames_ = 0;
    float sweepFpsSum_ = 0.0f;
    float sweepZ_ = 0.0f;
    // bench (docs/spikes/29-benchmark.md)
    std::vector<float> benchCum_;  // route length up to each point
    int benchPhase_ = 0;           // 0 settle, 1 start picture, 2 timed run
    unsigned benchFrame_ = 0, benchMoveStart_ = 0, benchSamples_ = 0;
    float benchGround_ = 0.0f, benchCamZ_ = 0.0f, benchZMin_ = 0.0f, benchZMax_ = 0.0f;
    double benchStreamSum_ = 0.0, benchStreamMost_ = 0.0, benchVisibleSum_ = 0.0;
    double benchDrawsSum_ = 0.0, benchTrianglesSum_ = 0.0;
    unsigned benchVisibleMost_ = 0, benchDrawsMost_ = 0;
    LARGE_INTEGER benchWallStart_ = {};

    // The point at distance s along the route.
    void BenchPoint(const Shot& shot, float s, float& x, float& y) const {
        std::size_t i = 1;
        while (i + 1 < shot.route.size() && benchCum_[i] < s) {
            ++i;
        }
        const CVector2D& a = shot.route[i - 1];
        const CVector2D& b = shot.route[i];
        const float leg = benchCum_[i] - benchCum_[i - 1];
        float f = leg > 1e-3f ? (s - benchCum_[i - 1]) / leg : 0.0f;
        f = f > 1.0f ? 1.0f : f;
        x = a.x + (b.x - a.x) * f;
        y = a.y + (b.y - a.y) * f;
    }

    // One frame of a bench line; true when it is done.
    bool BenchFrame(const Shot& shot, int handle, unsigned now, unsigned elapsed) {
        const float length = benchCum_.back();
        float s = 0.0f;
        if (benchPhase_ == 0 && elapsed >= 3000) {
            benchPhase_ = 1;
            sweepPicture_ = shot.name + "_start";
        } else if (benchPhase_ == 1 && sweepPicture_.empty()) {
            benchPhase_ = 2;
            benchMoveStart_ = now;
            nextLog_ = now + 1000;
            gBenchFrames.clear();
            gBenchFrames.reserve(200000);
            gBenchLast.QuadPart = 0;
            QueryPerformanceFrequency(&gBenchFreq);
            QueryPerformanceCounter(&benchWallStart_);
            gBenchRecording = true;
            LogCommand(shot, "timed run starts");
        }
        if (benchPhase_ == 2) {
            s = shot.a * static_cast<float>(now - benchMoveStart_) / 1000.0f;
            s = s > length ? length : s;
            if (!gDrawCounting) {
                BenchStamp();
            }
        }
        float x = 0.0f, y = 0.0f, lx = 0.0f, ly = 0.0f;
        BenchPoint(shot, s, x, y);
        BenchPoint(shot, s + 60.0f, lx, ly);
        if (s + 60.0f > length) {
            // Past the end: carry the last leg on.
            const CVector2D& a = shot.route[shot.route.size() - 2];
            const CVector2D& b = shot.route.back();
            const float leg = (b - a).Magnitude() + 1e-3f;
            lx = b.x + (b.x - a.x) / leg * (s + 60.0f - length);
            ly = b.y + (b.y - a.y) / leg * (s + 60.0f - length);
        }
        // The ground under the camera, from at most 30 m above the last ground found (so
        // a bridge or a roof high above is not taken), every fourth frame once moving.
        if (benchPhase_ < 2 || benchFrame_ % 4 == 0) {
            bool found = false;
            CEntity* surface = nullptr;
            const float g =
                CWorld::FindGroundZFor3DCoord(x, y, benchGround_ + 30.0f, &found, &surface);
            if (found) {
                benchGround_ = g;
            }
        }
        ++benchFrame_;
        const float want = benchGround_ + shot.b;
        benchCamZ_ = benchPhase_ < 2 ? want : benchCamZ_ + (want - benchCamZ_) * 0.1f;
        benchCamZ_ = benchCamZ_ < want - 2.0f ? want - 2.0f : benchCamZ_;
        const float drop = std::tan(shot.c * 0.0174533f) * 60.0f;
        // The player rides 4 m above the camera, out of the view and out of the traffic.
        plugin::Command<kSetCharCoordinates>(handle, x, y, benchCamZ_ + 4.0f);
        plugin::Command<kSetFixedCameraPosition>(x, y, benchCamZ_, 0.0f, 0.0f, 0.0f);
        plugin::Command<kPointCameraAtPoint>(lx, ly, benchCamZ_ - drop, 2);
        TheCamera.m_fFadeAlpha = 0.0f;
        if (benchPhase_ != 2) {
            return false;
        }
        benchZMin_ = benchCamZ_ < benchZMin_ ? benchCamZ_ : benchZMin_;
        benchZMax_ = benchCamZ_ > benchZMax_ ? benchCamZ_ : benchZMax_;
        if (now >= nextLog_) {
            // Once a second of game time: streaming, render list, draws.
            const double mb = CStreaming::ms_memoryUsed / 1048576.0;
            const RenderCounts rc = ReadRenderCounts();
            ++benchSamples_;
            benchStreamSum_ += mb;
            benchStreamMost_ = mb > benchStreamMost_ ? mb : benchStreamMost_;
            benchVisibleSum_ += rc.visible;
            benchVisibleMost_ = rc.visible > benchVisibleMost_ ? rc.visible : benchVisibleMost_;
            benchDrawsSum_ += gDrawLast.draws;
            benchDrawsMost_ =
                gDrawLast.draws > benchDrawsMost_ ? gDrawLast.draws : benchDrawsMost_;
            benchTrianglesSum_ += gDrawLast.triangles;
            nextLog_ = now + 1000;
            const unsigned every = static_cast<unsigned>((shot.value + 999) / 1000);
            if (shot.value > 0 && (benchSamples_ - 1) % every == 0 && sweepPicture_.empty()) {
                // Look runs only: pictures during the timed run cost frame time.
                char name[96];
                std::snprintf(name, sizeof(name), "%s_%02u", shot.name.c_str(), benchSamples_);
                sweepPicture_ = name;
                char what[200];
                std::snprintf(what, sizeof(what), "picture %s at s=%.0f cam=(%.0f, %.0f, %.0f)",
                              name, s, x, y, benchCamZ_);
                LogCommand(shot, what);
            }
        }
        if (s < length || !sweepPicture_.empty()) {
            return false;
        }
        gBenchRecording = false;
        LARGE_INTEGER end;
        QueryPerformanceCounter(&end);
        const double wall = static_cast<double>(end.QuadPart - benchWallStart_.QuadPart) /
                            static_cast<double>(gBenchFreq.QuadPart);
        std::vector<float> sorted = gBenchFrames;
        std::sort(sorted.begin(), sorted.end());
        double total = 0.0;
        for (float ms : sorted) {
            total += ms;
        }
        const std::size_t n = sorted.size();
        auto at = [&](double q) {
            return n == 0 ? 0.0
                          : static_cast<double>(sorted[static_cast<std::size_t>(q * (n - 1))]);
        };
        const double samples = benchSamples_ > 0 ? benchSamples_ : 1;
        char what[700];
        std::snprintf(what, sizeof(what),
                      "done: %u frames in %.2f s wall clock, %.1f fps; frame ms median %.2f "
                      "p99 %.2f p99.9 %.2f worst %.2f; streaming mean %.1f most %.1f MB; "
                      "visible mean %.0f most %u; draws mean %.0f most %u; triangles mean %.0f; "
                      "camera z %.1f to %.1f; %u samples",
                      static_cast<unsigned>(n), wall, total > 0 ? n * 1000.0 / total : 0.0,
                      at(0.5), at(0.99), at(0.999), n ? static_cast<double>(sorted.back()) : 0.0,
                      benchStreamSum_ / samples, benchStreamMost_, benchVisibleSum_ / samples,
                      benchVisibleMost_, benchDrawsSum_ / samples, benchDrawsMost_,
                      benchTrianglesSum_ / samples, benchZMin_, benchZMax_, benchSamples_);
        LogCommand(shot, what);
        CreateDirectoryA((GameFolder() + kShotsFolder).c_str(), nullptr);
        const std::string path = GameFolder() + kShotsFolder + "\\" + shot.name + ".frames.txt";
        std::ofstream file(path, std::ios::trunc);
        if (file) {
            char line[32];
            for (float ms : gBenchFrames) {
                std::snprintf(line, sizeof(line), "%.4f\n", ms);
                file << line;
            }
        } else {
            LogCommand(shot, "could not write the frame times");
        }
        return true;
    }
    unsigned long long sweepWallStart_ = 0;
    unsigned maxWanted_ = 0;
    unsigned char lastPlayerState_ = 0;
    bool arrestFallback_ = false;
    bool stateChanged_ = false;
    int reportsBefore_ = 0;
    bool aheadAsked_ = false;
    unsigned lastObjects_ = 0;
    bool restarting_ = false;
    unsigned restartFrame_ = 0;
    // Train commands
    int madeTrain_ = 0;  // trainmake: script handle of the first carriage
    CTrain* rideTrain_ = nullptr;
    bool camSet_ = false;
    CVector camPos_;
    int pictures_ = 0;
    unsigned lastPicture_ = 0;

    // The train a command acts on: the player's, else the one trainmake made, else the
    // nearest within 300 m of the player.
    CTrain* ChosenTrain() {
        CPlayerPed* ped = FindPlayerPed();
        if (ped != nullptr && ped->bInVehicle && IsTrain(ped->m_pVehicle)) {
            return static_cast<CTrain*>(ped->m_pVehicle);
        }
        if (madeTrain_ != 0) {
            CVehicle* v = CPools::GetVehicle(madeTrain_);
            if (IsTrain(v)) {
                return static_cast<CTrain*>(v);
            }
        }
        if (ped == nullptr) {
            return nullptr;
        }
        const CVector p = ped->GetPosition();
        float d = 0.0f;
        CTrain* t = TrainMonitor::Nearest(p.x, p.y, d);
        return t != nullptr && d < 300.0f ? TrainMonitor::Head(t) : nullptr;
    }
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

// Streaming memory and long-range stand-ins. The stock game streams models into 50 MB.
// A generated map fills that (textured tiles, detailed stand-ins), and the streaming
// then throws out stand-ins; when one is needed again it streams back in and fades
// in from transparent, which shows as hills turning see-through for a moment
// (docs/spikes/16-textures-and-radar.md). So: a bigger streaming budget, as limit
// adjusters set it, and every long-range model (draw distance above 300) loaded once
// and kept (GAME_REQUIRED, never removed). A file saearth-stock-streaming next to the
// exe switches both off, for comparisons.
//
// The budget is a per-map setting (docs/spikes/26-businesses-and-signs.md):
//   [streaming]
//   memory_mb=<n>    the streaming budget asked for (default kDefaultStreamingMb)
//   reserve_mb=<n>   address space kept free (default kDefaultReserveMb)
// The exe is a 32-bit program without the large-address flag: 2 GB of address space
// for the game, its renderer (DXVK here) and every mod. The budget is only a cap on
// what the streamer keeps; the crash risk is an allocation failing when the address
// space runs out (measured in spike 26: the 256 MB the streamer filled cost about 440 MB
// of address space with DXVK). So every 300 frames the budget is the setting, lowered
// to what is loaded (never below kFloorStreamingMb, the value proven in spikes 16 to 25)
// while less than reserve_mb of address space is free or the largest free block is
// under kMinFreeBlockMb, and every change is logged.
unsigned gStreamingClampMb = 0;  // 0: not clamped

void LoadStreamingSettings(const std::string& path) {
    gStreamingMb = static_cast<unsigned>(
        GetPrivateProfileIntA("streaming", "memory_mb", kDefaultStreamingMb, path.c_str()));
    gReserveMb = static_cast<unsigned>(
        GetPrivateProfileIntA("streaming", "reserve_mb", kDefaultReserveMb, path.c_str()));
    if (gStreamingMb < 50) gStreamingMb = 50;      // the stock budget
    if (gStreamingMb > 1536) gStreamingMb = 1536;  // more than the address space can hold
}

bool StockStreamingRequested() {
    return GetFileAttributesA((GameFolder() + "saearth-stock-streaming").c_str()) !=
           INVALID_FILE_ATTRIBUTES;
}

// The budget for now: the setting, or lower while address space is short (see above).
void ApplyStreamingBudget(const char* when) {
    const AddressSpace a = MeasureAddressSpace();
    unsigned target = gStreamingMb;
    if ((a.freeMb < gReserveMb || a.largestFreeMb < kMinFreeBlockMb) && target > kFloorStreamingMb) {
        // Keep what is loaded, stop the growth: the streamer frees models to stay under.
        const unsigned used = static_cast<unsigned>(CStreaming::ms_memoryUsed / 1048576u);
        target = used > kFloorStreamingMb ? used : kFloorStreamingMb;
        if (target > gStreamingMb) target = gStreamingMb;
    }
    const unsigned now = CStreaming::ms_memoryAvailable / 1048576u;
    const bool init = std::strcmp(when, "game init") == 0;
    if (now != target || init) {
        CStreaming::ms_memoryAvailable = target * 1048576u;
        const unsigned clamp = target < gStreamingMb ? target : 0;
        // Log the switch into and out of the lowered state, not every step.
        if ((clamp != 0) != (gStreamingClampMb != 0) || init) {
            char line[360];
            std::snprintf(line, sizeof(line),
                          "streaming: memory %u -> %u MB (%s; setting %u MB, reserve %u MB%s), %s",
                          now, target, when, gStreamingMb, gReserveMb,
                          clamp ? ", lowered: address space short" : "",
                          AddressSpaceText().c_str());
            Log(line);
        }
        gStreamingClampMb = clamp;
    }
}

void KeepStandIns() {
    if (StockStreamingRequested()) {
        Log("streaming: stock (saearth-stock-streaming present)");
        return;
    }
    ApplyStreamingBudget("game init");
}

// Once, a few frames into the game (asking for models and loading them at game init
// hangs the game): every long-range model requested as GAME_REQUIRED, which the
// streamer loads over the next frames and never removes.
int gStandInFrames = 0;  // frames since game init; reset by every new game

// From 30 frames into a game and then every 300 frames: every long-range model that is
// not marked GAME_REQUIRED is asked for again with that flag. The check is cheap and
// also covers a restart or a loaded save, which flush the streamer without going
// through game init (seen: after a second new game the flags were gone).
void RequestStandIns() {
    int& frames = gStandInFrames;
    ++frames;
    if (frames < 30 || (frames - 30) % 300 != 0 || StockStreamingRequested()) {
        return;
    }
    ApplyStreamingBudget("every 300 frames");
    int kept = 0;
    int already = 0;
    int skipped = 0;
    for (int id = 0; id < 20000; ++id) {
        CBaseModelInfo* info = CModelInfo::ms_modelInfoPtrs[id];
        if (info == nullptr || info->GetModelType() != MODEL_INFO_ATOMIC ||
            info->m_fDrawDistance <= 300.0f) {
            continue;
        }
        // Only models whose file (and texture dictionary) is in an archive: asking for
        // one without a file stalls the streamer for good (a stock model whose file
        // the slim base leaves out did exactly that).
        const int txd = 20000 + info->m_nTxdIndex;
        if (CStreaming::ms_aInfoForModel[id].m_nCdSize == 0 ||
            (info->m_nTxdIndex >= 0 && CStreaming::ms_aInfoForModel[txd].m_nCdSize == 0 &&
             CStreaming::ms_aInfoForModel[txd].m_nLoadState != 1)) {
            ++skipped;
            continue;
        }
        if (CStreaming::ms_aInfoForModel[id].m_nFlags & 0x2) {
            ++already;
            continue;
        }
        CStreaming::RequestModel(id, 0x2);  // GAME_REQUIRED: not removed by the streamer
        ++kept;
    }
    if (kept > 0) {
        char line[200];
        std::snprintf(line, sizeof(line),
                      "streaming: %d long-range models requested and kept (%d already kept, %d "
                      "without a file left), frame %d",
                      kept, already, skipped, frames);
        Log(line);
    }
}

// Limits a generated map needs raised, patched in the executable's code as limit
// adjusters do (decision 0006: the exe file is never changed, only its code in memory
// at start, before the game runs CPools::Initialise). Each patch first checks that
// the bytes are those of the 1.0 US executable and leaves everything as it is
// otherwise (docs/spikes/27-performance-and-distance.md).
//
// - The single-link pointer node pool (CPools::Initialise: push 70000 at 0x550F45): every
//   building costs one node per 50 m world cell its bounds touch; a map with its
//   ground, streetscape and forest as separate models per tile needs more than 70,000.
// - The renderer's visible-entity and visible-stand-in lists (1,000 entries each,
//   CRenderer::ms_aVisibleEntityPtrs 0xB75898 and ms_aVisibleLodPtrs 0xB748F8). The
//   game does not check their bounds; an overflowing stand-in list writes into the
//   entity list. The lists move to arrays of kRenderListSize entries: the code reads
//   and writes them only through absolute addresses in AddEntityToRenderList
//   (0x5534B0), PreRender (0x553910), RenderRoads (0x553A10) and
//   RenderEverythingBarRoads (0x553AA0): seven operands, found by scanning the code
//   section for the two base addresses; the counters stay where they are.

bool WriteCode(unsigned address, const void* bytes, std::size_t size) {
    DWORD old = 0;
    if (!VirtualProtect(reinterpret_cast<void*>(address), size, PAGE_EXECUTE_READWRITE, &old)) {
        return false;
    }
    std::memcpy(reinterpret_cast<void*>(address), bytes, size);
    VirtualProtect(reinterpret_cast<void*>(address), size, old, &old);
    FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(address), size);
    return true;
}

void RaiseLimits() {
    struct Site {
        unsigned address;  // the 4-byte operand
        unsigned expected;
        unsigned value;
    };
    const unsigned lods = reinterpret_cast<unsigned>(&gVisibleLods[0]);
    const unsigned ents = reinterpret_cast<unsigned>(&gVisibleEntities[0]);
    const Site sites[] = {
        {0x550F46, 70000u, kPtrSinglePool},
        // push 3200 before new CPtrNodeDoubleLinkPool in CPools::Initialise (0x550F81,
        // read from the 1.0 US exe).
        {0x550F82, kPtrDoublePoolStock, kPtrDoublePool},
        // push 2500 before new CDummyPool in CPools::Initialise (0x5510CE, read from the
        // 1.0 US exe; gta-reversed Pools.cpp). The pool's arrays are allocated from it;
        // dummy indices are stored as int16 (IplDef) and int32 (script saves).
        {0x5510CF, kDummyPoolStock, kDummyPool},
        // push 13000 before new CBuildingPool in CPools::Initialise (0x55105E, read from
        // the 1.0 US exe: the only dword 13000 in its code section).
        {0x55105F, kBuildingPoolStock, kBuildingPool},
        {0x5534F5, 0xB748F8u, lods},
        {0x553923, 0xB748F8u, lods},
        {0x553CB3, 0xB748F8u, lods},
        {0x553529, 0xB75898u, ents},
        {0x553944, 0xB75898u, ents},
        {0x553A53, 0xB75898u, ents},
        {0x553B03, 0xB75898u, ents},
    };
    for (const Site& site : sites) {
        unsigned now = 0;
        std::memcpy(&now, reinterpret_cast<const void*>(site.address), 4);
        if (now != site.expected) {
            char line[160];
            std::snprintf(line, sizeof(line),
                          "limits: unexpected bytes at 0x%X (0x%X, wanted 0x%X); nothing raised",
                          site.address, now, site.expected);
            Log(line);
            return;
        }
    }
    for (const Site& site : sites) {
        if (!WriteCode(site.address, &site.value, 4)) {
            Log("limits: VirtualProtect failed; limits partly raised");
            return;
        }
    }
    gLimitsRaised = true;
    char line[260];
    std::snprintf(line, sizeof(line),
                  "limits: pointer node pool %u (stock 70000), double-link nodes %u (stock "
                  "%u), dummy pool %u (stock %u), building pool %u (stock %u), visible "
                  "entity and stand-in lists %u each (stock 1000)",
                  kPtrSinglePool, kPtrDoublePool, kPtrDoublePoolStock, kDummyPool,
                  kDummyPoolStock, kBuildingPool, kBuildingPoolStock, kRenderListSize);
    Log(line);
}

// A car left sticking out of a hide-out garage stays where it is (docs/spikes/46
// follow-up E, docs/spikes/53). When a hide-out's door has closed with the player away
// (and before a save), CGarage::StoreAndRemoveCarsForThisHideOut (0x449900; read from
// the 1.0 US exe, gta-reversed as documentation) takes every non-mission vehicle whose
// centre is inside the box: it stores it only when no part sticks out
// (EntityHasASphereWayOutsideGarage(car, 1.0) at 0x449050), then removes and deletes
// it, stored or not. So a car parked half in vanished. The plugin changes the jump
// taken when the sphere test says "sticks out" (jne at 0x4499C1, to the store step's
// end at 0x4499D9) to go to the loop's next vehicle (0x449A03, the same spot the
// "not inside" and "mission car" tests jump to, the stack the same), so that car is
// neither stored nor removed: it stays parked as any car, and the stock streaming
// rules may still take it once the player is far away; a save does not keep it.
// Cars fully inside are stored as before; past four stored cars the rest are still
// deleted (stock). One byte, written after checking the function's bytes; anything
// else there: nothing written. [garages] keep_sticking_out=0 in saearth-map.ini keeps
// the stock rule.
std::string KeepCarsStickingOutOfGarages(const std::string& iniPath) {
    if (GetPrivateProfileIntA("garages", "keep_sticking_out", 1, iniPath.c_str()) == 0) {
        return "garages: stock rule (keep_sticking_out=0): a car sticking out of a hide-out "
               "is deleted when it closes";
    }
    static const unsigned char kEntry[] = {0x83, 0xEC, 0x0C, 0x8B, 0x54, 0x24, 0x10, 0x53, 0x55, 0x56};
    // 0x449991: test al,al; je 0x449A03 (not inside); cmp [esi+4A4h],2; je 0x449A03
    // (mission car); the slot count; push 1.0; push esi; call 0x449050; test al,al;
    // jne 0x4499D9; mov ecx,[esp+10h]; push esi; call 0x449760 (CStoredCar::StoreCar).
    static const unsigned char kTests[] = {
        0x84, 0xC0, 0x74, 0x6E, 0x80, 0xBE, 0xA4, 0x04, 0x00, 0x00, 0x02, 0x74, 0x65, 0x8B, 0x44,
        0x24, 0x24, 0x83, 0xF8, 0x04, 0x7C, 0x05, 0xB8, 0x04, 0x00, 0x00, 0x00, 0x3B, 0xD8, 0x7D,
        0x29, 0x8B, 0x4C, 0x24, 0x14, 0x68, 0x00, 0x00, 0x80, 0x3F, 0x56, 0xE8, 0x91, 0xF6, 0xFF,
        0xFF, 0x84, 0xC0, 0x75, 0x16, 0x8B, 0x4C, 0x24, 0x10, 0x56, 0xE8, 0x93, 0xFD, 0xFF, 0xFF};
    static const unsigned char kNext[] = {0x8B, 0x44, 0x24, 0x18, 0x85, 0xFF};  // 0x449A03
    const unsigned jneOperand = 0x4499C2;  // 0x16 -> 0x40: 0x4499C3 + 0x40 = 0x449A03
    if (std::memcmp(reinterpret_cast<const void*>(0x449900), kEntry, sizeof(kEntry)) != 0 ||
        std::memcmp(reinterpret_cast<const void*>(0x449991), kTests, sizeof(kTests)) != 0 ||
        std::memcmp(reinterpret_cast<const void*>(0x449A03), kNext, sizeof(kNext)) != 0) {
        return "garages: StoreAndRemoveCarsForThisHideOut (0x449900) is not the 1.0 US one; "
               "left as it is (a car sticking out of a hide-out is deleted when it closes)";
    }
    const unsigned char skip = 0x40;
    if (!WriteCode(jneOperand, &skip, 1)) {
        return "garages: VirtualProtect failed; stock rule kept";
    }
    return "garages: a car sticking out of a hide-out stays parked when it closes (not stored); "
           "cars fully inside are stored as before";
}

// Test mode on a small desktop (docs/dev-setup.md section 6, docs/spikes/117).
// psSelectDevice (0x746190, 1.0 US; gta-reversed as documentation) first
// takes the video mode remembered in gta_sa.set (m_nDisplayVideoMode, 0xBA6820) if the
// menu's mode list (GetVideoModeList, 0x745AF0) has an entry at that index; the list
// only holds modes of at least 640x480 with a 4:3 or wide ratio and is as long as the
// display's mode count, so an index remembered from a larger desktop is read past its
// end. Otherwise it searches the modes for 800x600x32 exclusive (the loop at 0x746362,
// with 800, 600 and 32 as immediates in ebp, ebx, esi) and, with none, shows "Cannot
// find 800x600x32 video mode" and the game quits. A remote desktop of 1080x528 offers
// one mode only, so no test could start. In test mode, and only when the display
// offers no 800x600x32 mode, the plugin makes the remembered-mode test always go to
// the search (je 0x746362 at 0x7462AB becomes jmp) and makes the search look for the
// desktop's current mode instead of 800x600, so the game runs full screen at the
// desktop's own size and the display mode does not change. Bytes are checked first;
// anything else there: nothing written. A player's game (no saearth-autostart) and a
// test on a desktop with an 800x600 mode are untouched. The menu's list still leaves
// out a mode of an odd ratio such as 1080x528, so a test must not open Display Setup
// on such a desktop. Below 640x480 nothing is written: untested.
std::string FitTestRunToSmallDesktop() {
    DEVMODEA current = {};
    current.dmSize = sizeof(current);
    if (!EnumDisplaySettingsA(nullptr, ENUM_CURRENT_SETTINGS, &current)) {
        return "video (test mode): could not read the desktop mode; stock mode choice";
    }
    bool has800x600 = false;
    DEVMODEA mode = {};
    mode.dmSize = sizeof(mode);
    for (DWORD i = 0; EnumDisplaySettingsA(nullptr, i, &mode); ++i) {
        if (mode.dmPelsWidth == 800 && mode.dmPelsHeight == 600 && mode.dmBitsPerPel == 32) {
            has800x600 = true;
            break;
        }
    }
    char line[256];
    if (has800x600) {
        std::snprintf(line, sizeof(line),
                      "video (test mode): desktop %lux%lux%lu, an 800x600x32 mode is offered; "
                      "stock mode choice",
                      current.dmPelsWidth, current.dmPelsHeight, current.dmBitsPerPel);
        return line;
    }
    if (current.dmBitsPerPel != 32 || current.dmPelsWidth < 640 || current.dmPelsHeight < 480) {
        std::snprintf(line, sizeof(line),
                      "video (test mode): desktop %lux%lux%lu offers no 800x600x32 mode and is "
                      "not at least 640x480x32 (untested); stock mode choice, the game will "
                      "likely not start",
                      current.dmPelsWidth, current.dmPelsHeight, current.dmBitsPerPel);
        return line;
    }
    // 0x7462A1: mov ecx,[0xBA6820]; cmp [eax+ecx*4],0; je 0x746362; test ecx,ecx;
    // je 0x746362.
    static const unsigned char kRemembered[] = {0x8B, 0x0D, 0x20, 0x68, 0xBA, 0x00, 0x83, 0x3C,
                                                0x88, 0x00, 0x0F, 0x84, 0xB1, 0x00, 0x00, 0x00,
                                                0x85, 0xC9, 0x0F, 0x84, 0xA9, 0x00, 0x00, 0x00};
    // 0x746362: mov ebp,800; mov ebx,600; mov esi,32; call 0x7F2CC0
    // (RwEngineGetNumVideoModes); mov ecx,[0x8D6220] (the selected mode).
    static const unsigned char kSearch[] = {0xBD, 0x20, 0x03, 0x00, 0x00, 0xBB, 0x58, 0x02, 0x00,
                                            0x00, 0xBE, 0x20, 0x00, 0x00, 0x00, 0xE8, 0x4A, 0xC9,
                                            0x0A, 0x00, 0x8B, 0x0D, 0x20, 0x62, 0x8D, 0x00};
    // 0x74639B: the width, height, depth and exclusive tests of each mode.
    static const unsigned char kTests[] = {0x39, 0x6C, 0x24, 0x14, 0x75, 0x17, 0x39, 0x5C,
                                           0x24, 0x18, 0x75, 0x11, 0x39, 0x74, 0x24, 0x1C,
                                           0x75, 0x0B, 0xF6, 0x44, 0x24, 0x20, 0x01};
    if (std::memcmp(reinterpret_cast<const void*>(0x7462A1), kRemembered, sizeof(kRemembered)) !=
            0 ||
        std::memcmp(reinterpret_cast<const void*>(0x746362), kSearch, sizeof(kSearch)) != 0 ||
        std::memcmp(reinterpret_cast<const void*>(0x74639B), kTests, sizeof(kTests)) != 0) {
        return "video (test mode): psSelectDevice (0x746190) is not the 1.0 US one; left as it "
               "is (the game needs an 800x600x32 mode)";
    }
    // jmp 0x746362 (0x7462AB + 5 + 0xB2) and a nop, over the 6-byte je.
    static const unsigned char kJump[] = {0xE9, 0xB2, 0x00, 0x00, 0x00, 0x90};
    const DWORD width = current.dmPelsWidth;
    const DWORD height = current.dmPelsHeight;
    if (!WriteCode(0x7462AB, kJump, sizeof(kJump)) ||
        !WriteCode(0x746363, &width, sizeof(width)) ||
        !WriteCode(0x746368, &height, sizeof(height))) {
        return "video (test mode): VirtualProtect failed; stock mode choice";
    }
    std::snprintf(line, sizeof(line),
                  "video (test mode): desktop %lux%lu offers no 800x600x32 mode; the game "
                  "takes the desktop's own mode, %lux%lux32 full screen (pictures that size)",
                  width, height, width, height);
    return line;
}

// Test mode: the remembered video mode only when the display still has it. psSelectDevice
// reads the menu's mode list at the index remembered in gta_sa.set (0xBA6820) right
// after GetVideoModeList (the call at 0x74629C), with no test against the list's length.
// A display with fewer modes than when the index was saved (a remote session that
// shrank or disconnected) makes that a read past the list's end, and when the word
// found there is not zero the game sets a mode that does not exist and quits at once
// (spike 117). In test mode the call goes through CheckedVideoModeList, which asks the
// game for its mode count (RwEngineGetNumVideoModes, 0x7F2CC0) and, if the remembered
// index is not below it, sets the index to 0, which the stock code (test ecx,ecx at
// 0x7462B1) treats as "none remembered": it searches for 800x600x32 as on a first start.
std::atomic<int> gDroppedVideoMode{-1};

char** __cdecl CheckedVideoModeList() {
    char** list = reinterpret_cast<char** (__cdecl*)()>(0x745AF0)();
    int& remembered = *reinterpret_cast<int*>(0xBA6820);
    const int count = reinterpret_cast<int(__cdecl*)()>(0x7F2CC0)();
    if (remembered < 0 || remembered >= count) {
        gDroppedVideoMode = remembered;
        char line[160];
        std::snprintf(line, sizeof(line),
                      "video (test mode): the remembered mode %d is not among the display's %d "
                      "modes; choosing as on a first start",
                      remembered, count);
        Log(line);
        remembered = 0;
    }
    return list;
}

std::string GuardRememberedVideoMode() {
    // 0x74629C: call 0x745AF0 (GetVideoModeList); mov ecx,[0xBA6820]; cmp [eax+ecx*4],0.
    static const unsigned char kCall[] = {0xE8, 0x4F, 0xF8, 0xFF, 0xFF, 0x8B, 0x0D, 0x20,
                                          0x68, 0xBA, 0x00, 0x83, 0x3C, 0x88, 0x00};
    if (std::memcmp(reinterpret_cast<const void*>(0x74629C), kCall, sizeof(kCall)) != 0) {
        return "video (test mode): psSelectDevice's mode-list call is not the 1.0 US one; the "
               "remembered mode is used unchecked";
    }
    const unsigned char* target = reinterpret_cast<const unsigned char*>(&CheckedVideoModeList);
    const int rel = static_cast<int>(reinterpret_cast<intptr_t>(target) - (0x74629C + 5));
    if (!WriteCode(0x74629D, &rel, sizeof(rel))) {
        return "video (test mode): VirtualProtect failed; the remembered mode is used unchecked";
    }
    return "video (test mode): the remembered mode is checked against the display's modes";
}

// Test mode in a disconnected session: one Direct3D adapter per GPU. DXVK's d3d9 makes
// one adapter per display attached to the GPU by default. In a disconnected remote
// desktop session the only display belongs to the remote display driver, not to the
// GPU, so DXVK reported no adapter at all, the game found no RenderWare subsystem
// (GnumSubSystems, 0xC920F0, stayed 0) and psSelectDevice returned at once (spike 117;
// Windows still counts one monitor there, so that count is no guide). DXVK reads extra
// settings from the DXVK_CONFIG environment variable when the game creates Direct3D (a
// delay-loaded import, long after this plugin loads), so in test mode, and only when
// the session is disconnected (WTSQuerySessionInformation, loaded at run time), the
// plugin sets d3d9.enumerateByDisplays = False for this process: one adapter per GPU.
// Without DXVK nobody reads the variable.
std::string OneAdapterPerGpuWhenDisconnected() {
    typedef BOOL(WINAPI * QueryFn)(HANDLE, DWORD, int, LPSTR*, DWORD*);
    typedef void(WINAPI * FreeFn)(PVOID);
    const int kConnectState = 8;   // WTSConnectState
    const int kDisconnected = 4;   // WTSDisconnected
    int state = -1;
    if (HMODULE wts = LoadLibraryA("wtsapi32.dll")) {
        auto query = reinterpret_cast<QueryFn>(GetProcAddress(wts, "WTSQuerySessionInformationA"));
        auto release = reinterpret_cast<FreeFn>(GetProcAddress(wts, "WTSFreeMemory"));
        LPSTR buffer = nullptr;
        DWORD bytes = 0;
        if (query && release &&
            query(nullptr, static_cast<DWORD>(-1), kConnectState, &buffer, &bytes) && buffer) {
            if (bytes >= sizeof(int)) {
                state = *reinterpret_cast<int*>(buffer);
            }
            release(buffer);
        }
    }
    char line[220];
    if (state != kDisconnected) {
        std::snprintf(line, sizeof(line),
                      "display (test mode): session state %d (not disconnected); Direct3D "
                      "adapters as usual",
                      state);
        return line;
    }
    std::string config = "d3d9.enumerateByDisplays = False";
    char existing[512] = {};
    const DWORD length = GetEnvironmentVariableA("DXVK_CONFIG", existing, sizeof(existing));
    if (length > 0 && length < sizeof(existing)) {
        config = std::string(existing) + "; " + config;
    }
    if (!SetEnvironmentVariableA("DXVK_CONFIG", config.c_str())) {
        return "display (test mode): disconnected session, and DXVK_CONFIG could not be set";
    }
    return "display (test mode): disconnected session; DXVK makes one adapter per GPU "
           "(DXVK_CONFIG d3d9.enumerateByDisplays = False)";
}

// Test mode: no logo or intro movie. The exe's flag at 0xC920CC (gta-reversed's
// "Windowed"; 1.0 US) is read only by the start-up states: LOGO plays Logo.mpg only
// while it is 0 (0x748AF2) and the PLAYING_LOGO/PLAYING_INTRO state leaves at once
// while it is 1 (0x748B1C); the exe itself sets it when it loses focus at start-up full
// screen (0x748178). With the remote desktop's display not drawn (the client in the
// background) the movies never end, and a test waited at game state 4 for good.
std::string SkipStartMovies() {
    static const unsigned char kLogo[] = {0x39, 0x1D, 0xCC, 0x20, 0xC9, 0x00, 0x75, 0x0E};
    static const unsigned char kPlaying[] = {0x39, 0x1D, 0xCC, 0x20, 0xC9, 0x00, 0x0F, 0x85};
    if (std::memcmp(reinterpret_cast<const void*>(0x748AF2), kLogo, sizeof(kLogo)) != 0 ||
        std::memcmp(reinterpret_cast<const void*>(0x748B1C), kPlaying, sizeof(kPlaying)) != 0) {
        return "movies (test mode): the start-up states are not the 1.0 US ones; movies play";
    }
    *reinterpret_cast<int*>(0xC920CC) = 1;
    return "movies (test mode): logo and intro skipped";
}

class Runtime {
public:
    Runtime() {
        Log((std::string("plugin loaded, version ") + kVersion).c_str(), true);
        AddVectoredExceptionHandler(1, OnException);
        RaiseLimits();
        if (AutostartRequested()) {
            Log(OneAdapterPerGpuWhenDisconnected().c_str());
            Log(GuardRememberedVideoMode().c_str());
            Log(FitTestRunToSmallDesktop().c_str());
            Log(SkipStartMovies().c_str());
            Log(saearth_nullsound::Install().c_str());
        }
        std::thread(WatchGameState).detach();
        LoadMapSettings();
        if (gMap.present) {
            Log(KeepCarsStickingOutOfGarages(GameFolder() + kMapSettingsFile).c_str());
            Log(saearth_gangwars::Install().c_str());
            Log(saearth_lanes::Install(GameFolder() + kMapSettingsFile).c_str());
            Log(saearth_clouds::Install(GameFolder() + kMapSettingsFile).c_str());
        }
        Log(saearth_map::ApplyWeather(GameFolder() + kMapSettingsFile).c_str());
        Log(saearth_map::RedirectUserFolder(GameFolder(), gMap.present).c_str());
        Log(saearth_map::PrepareSaves(GameFolder() + kMapSettingsFile, GameFolder(), gMap.present)
                .c_str());
        Log(saearth_edge::Load(GameFolder() + kMapSettingsFile, GameFolder()).c_str());
        plugin::Events::menuDrawingEvent += [] {
            const std::string gate = saearth_map::KeepSaves();
            if (!gate.empty()) {
                Log(gate.c_str());
            }
        };
        plugin::Events::gameProcessEvent += [] {
            const std::string gate = saearth_map::KeepSaves();
            if (!gate.empty()) {
                Log(gate.c_str());
            }
            // Test mode: say when the game asked for its user folder again (a settings
            // write, a save), and from where (docs/spikes/37).
            static unsigned folderCalls = 0;
            if (saearth_map::UserFolderCalls() != folderCalls && AutostartRequested()) {
                folderCalls = saearth_map::UserFolderCalls();
                char calls[64];
                std::snprintf(calls, sizeof(calls), "user files: %u calls, callers ",
                              folderCalls);
                Log((calls + saearth_map::UserFolderCallers()).c_str());
            }
        };
        plugin::Events::initGameEvent += [] {
            Log("game initialised");
            {
                const std::string sound = saearth_nullsound::Report();
                if (!sound.empty()) {
                    Log(sound.c_str());
                }
            }
            {
                char calls[96];
                std::snprintf(calls, sizeof(calls),
                              "user files: the game asked for its user folder %u times so far",
                              saearth_map::UserFolderCalls());
                Log(calls);
                Log(("user files: callers " + saearth_map::UserFolderCallers()).c_str());
                Log(saearth_map::UserFolderEntryNote().c_str());
            }
            {
                const std::string lanes = saearth_lanes::Recheck();
                if (!lanes.empty()) {
                    Log(lanes.c_str());
                }
                const std::string clouds = saearth_clouds::Recheck();
                if (!clouds.empty()) {
                    Log(clouds.c_str());
                }
            }
            LogPools("at game init");
            LogTracks("at game init");
            SetPlantFriendlyFlags();
            KeepStandIns();
            gStandInFrames = 0;  // ask for the stand-ins again a few frames into this game
            if (AutostartRequested()) {
                StartDrawCounting();
            }
            shotRunner.OnGameInit();
        };
        // The play-testing aids are on in every launch; they do nothing until their
        // keys are pressed.
        playAids.Load();
        plugin::Events::processScriptsEvent.before += [] { ApplyPadPress(); };
        plugin::Events::gameProcessEvent += [] { playAids.OnProcess(); };
        plugin::Events::gameProcessEvent += [] { RequestStandIns(); };
        plugin::Events::gameProcessEvent += [] { LetGeneratorsIgnoreThePopulationLimit(); };
        plugin::Events::gameProcessEvent += [] { KeepCrossingArmsFixed(); };
        plugin::Events::gameProcessEvent += [] {
            const std::string edge = saearth_edge::Process(teleporter.Busy());
            if (!edge.empty()) {
                Log(edge.c_str());
            }
        };
        // The speed cap in every launch; the train log in test mode only.
        static const bool trainLog = AutostartRequested();
        plugin::Events::gameProcessEvent += [] { trainMonitor.OnProcess(trainLog); };
        plugin::Events::drawingEvent += [] { playAids.OnDraw(); };
        if (AutostartRequested()) {
            shotRunner.Load();
            plugin::Events::gameProcessEvent += [] { shotRunner.OnProcess(); };
            // Counts of what the traffic does (turns by lane, swerves for a siren); reads only.
            plugin::Events::gameProcessEvent += [] { saearth_lanes::Watch(); };
            // Several mods patch the same call sites, so listen at more than one point
            // of the frame; whichever comes first after a shot is ready takes it.
            plugin::Events::drawingEvent += [] { shotRunner.OnDraw("drawing"); };
            plugin::Events::drawHudEvent += [] { shotRunner.OnDraw("hud"); };
            plugin::Events::drawAfterFadeEvent += [] { shotRunner.OnDraw("after fade"); };
            plugin::Events::drawFontsEvent += [] { shotRunner.OnDraw("fonts"); };
            plugin::Events::menuDrawingEvent += [] { PauseMapStep(); };
            PrepareMenuLoad();
            plugin::Events::menuDrawingEvent += [] { MenuLoadStep(); };
            PrepareMenuKeys();
            plugin::Events::menuDrawingEvent += [] { MenuKeysStep(); };
        }
    }
} runtime;

}  // namespace
