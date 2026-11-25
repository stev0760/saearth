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
#include <CTxdStore.h>
#include <extensions/ScriptCommands.h>

#include <windows.h>

#include <audiopolicy.h>
#include <d3d9.h>
#include <mmdeviceapi.h>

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
        if (autostart && state == kStateFrontEnd) {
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
    std::snprintf(line, sizeof(line),
                  "pools %s: txd %u/%d streaming memory %.1f/%.1f MB models requested %u "
                  "lod multiplier %.2f",
                  when, CTxdStore::ms_pTxdPool->GetNoOfUsedSpaces(), CTxdStore::ms_pTxdPool->m_nSize,
                  CStreaming::ms_memoryUsed / 1048576.0f, CStreaming::ms_memoryAvailable / 1048576.0f,
                  CStreaming::ms_numModelsRequested, TheCamera.m_fLODDistMultiplier);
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
        if (list.size() < 1600) {
            char one[96];
            std::snprintf(one, sizeof(one), " %d/%d/%.0fm/%.0fdeg/%+.1f",
                          static_cast<int>(veh->m_nModelIndex), static_cast<int>(veh->m_nCreatedBy),
                          d, veh->GetHeading() * 57.29578f, p.z - z);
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

void LoadMapSettings() {
    const std::string path = GameFolder() + kMapSettingsFile;
    gMap.present = GetFileAttributesA(path.c_str()) != INVALID_FILE_ATTRIBUTES;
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
    std::snprintf(line, sizeof(line), "map settings: %s freight_only=%d boxcars=%d max_speed_mps=%.1f",
                  path.c_str(), gMap.freightOnly ? 1 : 0, gMap.boxcars ? 1 : 0, gMap.maxSpeed);
    Log(line);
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
                  "clock=%02d:%02d timer=%u",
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
                  CClock::ms_nGameClockMinutes, CTimer::m_snTimeInMilliseconds);
    return line;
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
            char state[300];
            std::snprintf(state, sizeof(state),
                          "  %s fps=%.0f clock=%02d:%02d camera=(%.1f, %.1f, %.1f) "
                          "player=(%.2f, %.2f, %.2f) building=%d dummy=%d object=%d wanted=%u",
                          shot.probe ? "probe" : (shot.command.empty() ? "state" : shot.command.c_str()),
                          CTimer::game_FPS,
                          CClock::ms_nGameClockHours, CClock::ms_nGameClockMinutes, cam.x, cam.y,
                          cam.z, pos.x, pos.y, pos.z, CPools::ms_pBuildingPool->GetNoOfUsedSpaces(),
                          CPools::ms_pDummyPool->GetNoOfUsedSpaces(),
                          CPools::ms_pObjectPool->GetNoOfUsedSpaces(),
                          wanted != nullptr ? wanted->m_nWantedLevel : 0u);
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
        static const char* const kCommands[] = {"place", "hold",  "kill",   "arrest", "vehicle",
                                                "leave", "stat",  "wanted", "report", "wait",
                                                "hud",   "cars",  "newgame", "zonescan", "gens",
                                                "rays",  "near",  "vscan",  "push",
                                                "ahead", "sweep", "pausemap", "zline",
                                                "drive",
                                                "trainwait", "trainmake", "trainspeed",
                                                "trainride", "traindrive", "xing"};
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
        } else if (word == "vehicle" || word == "wanted" || word == "wait" || word == "hud" ||
                   word == "zonescan") {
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
        } else if (word == "pausemap") {
            // pausemap <name> [reveal]: reveal marks every map area explored first
            std::string option;
            ok = static_cast<bool>(fields >> shot.name);
            shot.value = (fields >> option) && option == "reveal" ? 1 : 0;
        } else if (word == "sweep") {
            // sweep <name> <x0> <y0> <z0> <x1> <y1> <z1> <seconds> <every_ms> <first_id>
            //       <tile_count>: a fixed camera flown in a straight line, looking ahead
            //       and down; a picture every every_ms of game time
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c >>
                                   shot.d >> shot.e >> shot.radius >> shot.sweepSeconds >>
                                   shot.value >> shot.value2 >> shot.sweepCount);
        } else if (word == "push") {
            // push <name> <heading> <metres per second> <seconds>
            ok = static_cast<bool>(fields >> shot.name >> shot.a >> shot.b >> shot.c);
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
            } else if (c == "rays" || c == "near" || c == "ahead") {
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
            } else if (c == "sweep") {
                plugin::Command<kSetPlayerControl>(0, false);
                plugin::Command<kDisplayHud>(false);
                plugin::Command<kDisplayRadar>(false);
                plugin::Command<kSetTimeOfDay>(12, 0);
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
                if (shot.c < 0.0f) {
                    sweepZ_ = CWorld::FindGroundZForCoord(shot.a, shot.b) - shot.c;
                }
                nextLog_ = now + 1500;  // first picture after the scene settles
                LogPools(("sweep " + shot.name + " start").c_str());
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
            } else if (c == "leave") {
                if (player->bInVehicle && player->m_pVehicle != nullptr) {
                    const CVector p = player->GetPosition();
                    plugin::Command<kWarpCharFromCarToCoord>(handle, p.x + 5.0f, p.y, p.z);
                }
                LogCommand(shot, "done");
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
        } else if (c == "hold" || c == "kill" || c == "arrest") {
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
            plugin::Command<kSetCharCoordinates>(handle, x, y, z - 3.0f);
            plugin::Command<kSetFixedCameraPosition>(x, y, z, 0.0f, 0.0f, 0.0f);
            plugin::Command<kPointCameraAtPoint>(x + dx * 200.0f, y + dy * 200.0f, z - 28.0f, 2);
            TheCamera.m_fFadeAlpha = 0.0f;
            if (static_cast<float>(elapsed) > settle) {
                if (sweepFrames_ == 0) {
                    sweepWallStart_ = GetTickCount64();
                }
                ++sweepFrames_;
            }
            if (now >= nextLog_ && sweepPicture_.empty()) {
                const HandoverCount h = CountHandover(shot.value2, shot.sweepCount);
                char name[96];
                std::snprintf(name, sizeof(name), "%s_%02d", shot.name.c_str(), sweepIndex_++);
                char what[300];
                std::snprintf(what, sizeof(what),
                              "%s t=%.2f fps=%.0f cam=(%.0f, %.0f, %.0f) tiles loaded %d fading %d, "
                              "stand-ins loaded %d fading %d, streaming %.1f/%.1f MB",
                              name, t, CTimer::game_FPS, x, y, z, h.tilesLoaded, h.tilesFading,
                              h.lodsLoaded, h.lodsFading, CStreaming::ms_memoryUsed / 1048576.0f,
                              CStreaming::ms_memoryAvailable / 1048576.0f);
                LogCommand(shot, what);
                sweepPicture_ = name;
                nextLog_ = now + static_cast<unsigned>(shot.value);
            }
            done = t >= 1.0f && sweepPicture_.empty();
            if (done) {
                char what[160];
                const double wall = (GetTickCount64() - sweepWallStart_) / 1000.0;
                std::snprintf(what, sizeof(what),
                              "done, %d frames in %.1f s wall clock: %.1f fps (pictures included)",
                              sweepFrames_, wall, wall > 0 ? sweepFrames_ / wall : 0.0);
                LogCommand(shot, what);
                LogPools(("sweep " + shot.name + " end").c_str());
            }
        } else if (c == "push") {
            // Drive or walk the player along a heading at a set speed (map edge tests).
            CVehicle* vehicle = player->bInVehicle ? player->m_pVehicle : nullptr;
            const CVector dir = HeadingDirection(shot.a) * (shot.b / 50.0f);
            if (vehicle != nullptr) {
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
                plugin::Command<kSetTimeOfDay>(12, 0);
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
        } else if (c == "newgame") {
            // Done some time after the restart has gone through.
            done = !FrontEndMenuManager.m_bWantToRestart && frame_ > restartFrame_ + 600;
            if (done) {
                restarting_ = false;
                LogCommand(shot, ("after, " + GeneratorStatus()).c_str());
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
    // Command lines
    bool started_ = false;
    unsigned startTime_ = 0;
    unsigned nextLog_ = 0;
    unsigned long long pauseMapStart_ = 0;  // pausemap: wall clock at the start
    std::string sweepPicture_;  // sweep: save this picture at the next draw
    int sweepIndex_ = 0;
    int sweepFrames_ = 0;
    float sweepFpsSum_ = 0.0f;
    float sweepZ_ = 0.0f;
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
const unsigned kStreamingMemoryMb = 256;

bool StockStreamingRequested() {
    return GetFileAttributesA((GameFolder() + "saearth-stock-streaming").c_str()) !=
           INVALID_FILE_ATTRIBUTES;
}

void KeepStandIns() {
    if (StockStreamingRequested()) {
        Log("streaming: stock (saearth-stock-streaming present)");
        return;
    }
    const unsigned before = CStreaming::ms_memoryAvailable;
    if (CStreaming::ms_memoryAvailable < kStreamingMemoryMb * 1048576u) {
        CStreaming::ms_memoryAvailable = kStreamingMemoryMb * 1048576u;
    }
    char line[200];
    std::snprintf(line, sizeof(line), "streaming: memory %.0f -> %.0f MB", before / 1048576.0f,
                  CStreaming::ms_memoryAvailable / 1048576.0f);
    Log(line);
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
    if (CStreaming::ms_memoryAvailable < kStreamingMemoryMb * 1048576u) {
        CStreaming::ms_memoryAvailable = kStreamingMemoryMb * 1048576u;
    }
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

class Runtime {
public:
    Runtime() {
        Log((std::string("plugin loaded, version ") + kVersion).c_str(), true);
        AddVectoredExceptionHandler(1, OnException);
        std::thread(WatchGameState).detach();
        LoadMapSettings();
        plugin::Events::initGameEvent += [] {
            Log("game initialised");
            LogPools("at game init");
            LogTracks("at game init");
            SetPlantFriendlyFlags();
            KeepStandIns();
            gStandInFrames = 0;  // ask for the stand-ins again a few frames into this game
            shotRunner.OnGameInit();
        };
        // The play-testing aids are on in every launch; they do nothing until their
        // keys are pressed.
        playAids.Load();
        plugin::Events::gameProcessEvent += [] { playAids.OnProcess(); };
        plugin::Events::gameProcessEvent += [] { RequestStandIns(); };
        plugin::Events::gameProcessEvent += [] { LetGeneratorsIgnoreThePopulationLimit(); };
        plugin::Events::gameProcessEvent += [] { KeepCrossingArmsFixed(); };
        // The speed cap in every launch; the train log in test mode only.
        static const bool trainLog = AutostartRequested();
        plugin::Events::gameProcessEvent += [] { trainMonitor.OnProcess(trainLog); };
        plugin::Events::drawingEvent += [] { playAids.OnDraw(); };
        if (AutostartRequested()) {
            shotRunner.Load();
            plugin::Events::gameProcessEvent += [] { shotRunner.OnProcess(); };
            // Several mods patch the same call sites, so listen at more than one point
            // of the frame; whichever comes first after a shot is ready takes it.
            plugin::Events::drawingEvent += [] { shotRunner.OnDraw("drawing"); };
            plugin::Events::drawHudEvent += [] { shotRunner.OnDraw("hud"); };
            plugin::Events::drawAfterFadeEvent += [] { shotRunner.OnDraw("after fade"); };
            plugin::Events::drawFontsEvent += [] { shotRunner.OnDraw("fonts"); };
            plugin::Events::menuDrawingEvent += [] { PauseMapStep(); };
        }
    }
} runtime;

}  // namespace
