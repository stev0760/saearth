// Per-map game rules that the runtime plugin applies from saearth-map.ini: the map's own
// weather sequence and the save folder of the map's build. Kept apart from main.cpp;
// main.cpp only calls the four functions at the bottom (namespace saearth_map).
//
// Weather (docs/spikes/32-weather-and-safe-houses.md). The exe changes the weather on
// the hour by stepping along a list of 64 weather type bytes; there is one list per stock
// weather region and the region comes from the camera position by stock city boxes
// (gta-reversed CWeather::FindWeatherRegion, read as documentation). A generated map
// spans those boxes, so the map's list (written by the build, [weather] list=...) goes
// into all five. The lists are checked against the stock bytes (by a hash, the stock
// lists are not copied here) before anything is written. A forced weather (scripts, the
// test mode's sunny shots) still wins over the lists.
//
// Saves. The game builds every save slot's file name from one buffer that holds
// "<user files folder>\GTASAsf" (C_PcSave::DefaultPCSaveFileName, 0xC16F18, set by
// C_PcSave::SetSaveDirectory at 0x619040; both read from the 1.0 US exe: the function
// writes that address). With a map active the buffer is pointed at a folder of the
// work copy named by the map and its build fingerprint ([saves] map=, build=), so:
//   - a save made on our map never lands in, and never overwrites, the owner's own
//     saves in the Documents folder, and the load menu of our map never offers them;
//   - a save of one build is never offered to another build of the map (the game's
//     save holds the script's state by byte position, which a rebuild moves);
//   - saves of older builds are kept in their folders, and a help box says so, once
//     per build (a marker file in the build's save folder).
// Our main.scm only opens the save menu after this plugin has proved, in the same
// session, that the redirect is in place: the plugin writes a magic number into a
// script global ([saves] gate_global=, gate_value=) every frame while the buffer holds
// our folder; the script clears it, waits a frame and checks it is back.

#include <plugin.h>

#include <CHud.h>
#include <CTheScripts.h>
#include <CTimer.h>

#include <windows.h>
#include <shlobj.h>

#pragma comment(lib, "shell32.lib")

#include <intrin.h>

#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace {

// ---- weather ------------------------------------------------------------------------

unsigned char* const kWeatherLists = reinterpret_cast<unsigned char*>(0x8D5EB0);
const unsigned kWeatherListCount = 5;  // default, LA, SF, Vegas, desert (0x40 apart)
const unsigned kWeatherListSize = 64;
const unsigned kStockWeatherHash = 0x835EF5A9u;  // FNV-1a of the 320 stock bytes
const int kMaxWeatherType = 22;

unsigned Fnv1a(const unsigned char* bytes, std::size_t size) {
    unsigned h = 0x811C9DC5u;
    for (std::size_t k = 0; k < size; ++k) {
        h = (h ^ bytes[k]) * 0x01000193u;
    }
    return h;
}

// ---- the user-files folder -------------------------------------------------------------

// InitUserDirectories (0x744FB0) fills these three buffers (Documents\GTA San Andreas
// User Files, its Gallery and User Tracks) and returns the first; every user file goes
// through it: CFileMgr::SetDirMyDocuments (settings gta_sa.set, the stats page,
// screenshots, user tracks), the save directory set at start-up and C_PcSave::SaveSlot.
// The 1.0 US exe's function (read from the work copy's exe, docs/spikes/37) has no
// "already filled" exit, unlike gta-reversed's: on every call it reads the Documents
// path from the registry (HKCU ...\Explorer\Shell Folders, "Personal") into the first
// buffer, appends "\GTA San Andreas User Files", makes the folders and copies the path
// into the other two. Its three callers (0x538860 SetDirMyDocuments, 0x619075 SaveSlot,
// 0x747470 psInitialize) all reach it by a direct call. A buffer filled in advance is
// therefore overwritten by the next call, so the plugin answers those calls itself:
//   - the three call sites are pointed at our function (each must be the exe's own
//     "call 0x744FB0" first), so the game's own calls reach ours whatever another module
//     does to the function's entry;
//   - the entry gets a jump to ours as well, for calls from other modules (SilentPatch's
//     device dialog keeps device_remembered.set in the user folder). It must be the 1.0
//     US entry or SilentPatch's form of it (below).
// Our function fills the three buffers with our folders and returns the first, on
// every call (docs/spikes/37, docs/spikes/53).
//
// SilentPatch (SilentPatchSA.asi, MIT licence; its source read as documentation, nothing
// copied) replaces the same function in its DllMain: a 5-byte jump at 0x744FB0 to its
// own (SHGetFolderPath instead of the registry, the path kept after the first call).
// The ASI loader loads it after this plugin (alphabetical), so its jump lands on ours.
// Recognised by: E9 to code inside a module that exports SilentPatch's GetBuildNumber,
// the stock bytes after the jump untouched. That jump is pointed back at ours the first
// time the game asks for its folder (psInitialize, before the settings are read), when
// every ASI has been loaded. Anything else at the entry: nothing is written there and
// the save gate stays shut (fail closed).
char* const kUserDir = reinterpret_cast<char*>(0xC92368);     // char[256]
char* const kGalleryDir = reinterpret_cast<char*>(0xC92268);  // char[256]
char* const kTracksDir = reinterpret_cast<char*>(0xC92168);   // char[256]
const std::size_t kUserDirSize = 256;
const char kUserFolder[] = "saearth-user";
unsigned char* const kInitUserDirs = reinterpret_cast<unsigned char*>(0x744FB0);
// sub esp,0Ch; lea eax,[esp+0]; push eax; jmp ...: the 1.0 US entry, checked first.
const unsigned char kInitUserDirsStock[] = {0x83, 0xEC, 0x0C, 0x8D, 0x44, 0x24, 0x00, 0x50, 0xE9};
// SetDirMyDocuments, SaveSlot, psInitialize: "call 0x744FB0" (E8 rel32) at each.
const unsigned kInitUserDirsCallers[] = {0x538860, 0x619075, 0x747470};
const unsigned kInitUserDirsCallerCount = 3;
unsigned char gInitUserDirsJump[5] = {};  // our jump at the entry, once written

enum class EntryForm { kStock, kOurs, kSilentPatch, kOther };

struct UserFolders {
    std::string user, gallery, tracks;
    unsigned calls = 0;  // calls of the game's InitUserDirectories answered by ours
    // Who called (return addresses, first 8 distinct) and how often: names any module
    // other than the exe that asks for the user folder (docs/spikes/37).
    unsigned callers[8] = {};
    unsigned callerCounts[8] = {};
    bool callSitesOurs = false;  // the three call sites were pointed at ours
    EntryForm entryAtLoad = EntryForm::kOther;
    unsigned silentPatchTakenBack = 0;  // SilentPatch's jump replaced by ours (count)
    unsigned silentPatchBuild = 0;      // its GetBuildNumber, when seen
    unsigned char silentPatchBytes[5] = {};  // its jump, as found (the first time)
    unsigned silentPatchTarget = 0;          // where it went
} gFolders;

char* __cdecl OurInitUserDirectories();

unsigned RelTarget(const unsigned char* at) {
    int rel = 0;
    std::memcpy(&rel, at + 1, 4);
    return reinterpret_cast<unsigned>(at) + 5u + static_cast<unsigned>(rel);
}

unsigned OurFunction() {
    return reinterpret_cast<unsigned>(&OurInitUserDirectories);
}

// The build number SilentPatch exports, or 0 when the module holding that address is
// not SilentPatch.
unsigned SilentPatchBuildAt(unsigned address) {
    HMODULE module = nullptr;
    if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                                GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            reinterpret_cast<LPCSTR>(address), &module) ||
        module == nullptr || module == GetModuleHandleA(nullptr)) {
        return 0;
    }
    typedef unsigned(__cdecl * GetBuild)();
    const GetBuild get = reinterpret_cast<GetBuild>(GetProcAddress(module, "GetBuildNumber"));
    if (get == nullptr) {
        return 0;
    }
    const unsigned build = get();
    return build != 0 ? build : 1;
}

EntryForm ReadEntry() {
    if (std::memcmp(kInitUserDirs, kInitUserDirsStock, sizeof(kInitUserDirsStock)) == 0) {
        return EntryForm::kStock;
    }
    if (kInitUserDirs[0] != 0xE9) {
        return EntryForm::kOther;
    }
    const unsigned target = RelTarget(kInitUserDirs);
    if (target == OurFunction()) {
        return EntryForm::kOurs;
    }
    // A jump of SilentPatch's: the stock bytes after its 5 bytes are untouched.
    if (std::memcmp(kInitUserDirs + 5, kInitUserDirsStock + 5, sizeof(kInitUserDirsStock) - 5) == 0) {
        const unsigned build = SilentPatchBuildAt(target);
        if (build != 0) {
            gFolders.silentPatchBuild = build;
            return EntryForm::kSilentPatch;
        }
    }
    return EntryForm::kOther;
}

const char* EntryFormName(EntryForm form) {
    switch (form) {
        case EntryForm::kStock: return "the 1.0 US entry";
        case EntryForm::kOurs: return "our jump";
        case EntryForm::kSilentPatch: return "SilentPatch's jump";
        default: return "an unknown patch";
    }
}

bool WriteJumpOrCall(unsigned char* at, unsigned char opcode, unsigned target) {
    const unsigned rel = target - (reinterpret_cast<unsigned>(at) + 5u);
    unsigned char code[5] = {opcode};
    std::memcpy(code + 1, &rel, 4);
    DWORD old = 0;
    if (!VirtualProtect(at, sizeof(code), PAGE_EXECUTE_READWRITE, &old)) {
        return false;
    }
    std::memcpy(at, code, sizeof(code));
    VirtualProtect(at, sizeof(code), old, &old);
    FlushInstructionCache(GetCurrentProcess(), at, sizeof(code));
    return true;
}

// The entry jump: written when the entry is the stock one or SilentPatch's.
bool PointEntryAtOurs(EntryForm form) {
    if (form == EntryForm::kOurs) {
        std::memcpy(gInitUserDirsJump, kInitUserDirs, sizeof(gInitUserDirsJump));
        return true;
    }
    if (form != EntryForm::kStock && form != EntryForm::kSilentPatch) {
        return false;
    }
    if (form == EntryForm::kSilentPatch && gFolders.silentPatchTarget == 0) {
        std::memcpy(gFolders.silentPatchBytes, kInitUserDirs, 5);
        gFolders.silentPatchTarget = RelTarget(kInitUserDirs);
    }
    if (!WriteJumpOrCall(kInitUserDirs, 0xE9, OurFunction())) {
        return false;
    }
    std::memcpy(gInitUserDirsJump, kInitUserDirs, sizeof(gInitUserDirsJump));
    if (form == EntryForm::kSilentPatch) {
        ++gFolders.silentPatchTakenBack;
    }
    return true;
}

// Called whenever the game asks for its folder and by the gate check: a SilentPatch jump
// written over ours after this plugin loaded is replaced by ours again.
void KeepEntry() {
    if (gInitUserDirsJump[0] != 0xE9) {
        return;  // never replaced (no map active, or refused at load)
    }
    if (std::memcmp(kInitUserDirs, gInitUserDirsJump, sizeof(gInitUserDirsJump)) == 0) {
        return;
    }
    const EntryForm form = ReadEntry();
    if (form == EntryForm::kSilentPatch) {
        PointEntryAtOurs(form);
    }
}

bool CallSiteIs(unsigned site, unsigned target) {
    const unsigned char* at = reinterpret_cast<const unsigned char*>(site);
    return at[0] == 0xE8 && RelTarget(at) == target;
}

// The replacement: the same contract as the exe's function (cdecl, no arguments, returns
// the user-folder buffer), with our folders instead of the Documents ones.
char* __cdecl OurInitUserDirectories() {
    const unsigned from = reinterpret_cast<unsigned>(_ReturnAddress());
    for (unsigned k = 0; k < 8; ++k) {
        if (gFolders.callers[k] == from || gFolders.callers[k] == 0) {
            gFolders.callers[k] = from;
            ++gFolders.callerCounts[k];
            break;
        }
    }
    KeepEntry();
    CreateDirectoryA(gFolders.user.c_str(), nullptr);
    CreateDirectoryA(gFolders.gallery.c_str(), nullptr);
    CreateDirectoryA(gFolders.tracks.c_str(), nullptr);
    std::memset(kUserDir, 0, kUserDirSize);
    std::memset(kGalleryDir, 0, kUserDirSize);
    std::memset(kTracksDir, 0, kUserDirSize);
    std::memcpy(kUserDir, gFolders.user.c_str(), gFolders.user.size());
    std::memcpy(kGalleryDir, gFolders.gallery.c_str(), gFolders.gallery.size());
    std::memcpy(kTracksDir, gFolders.tracks.c_str(), gFolders.tracks.size());
    ++gFolders.calls;
    return kUserDir;
}

// Points the three call sites and the entry at ours after checking all of them first.
// False (and nothing written) when any is not a known form or a page cannot be written.
bool ReplaceInitUserDirectories() {
    const unsigned ours = OurFunction();
    for (unsigned k = 0; k < kInitUserDirsCallerCount; ++k) {
        const unsigned site = kInitUserDirsCallers[k];
        if (!CallSiteIs(site, 0x744FB0) && !CallSiteIs(site, ours)) {
            return false;
        }
    }
    gFolders.entryAtLoad = ReadEntry();
    if (gFolders.entryAtLoad == EntryForm::kOther) {
        return false;
    }
    for (unsigned k = 0; k < kInitUserDirsCallerCount; ++k) {
        unsigned char* at = reinterpret_cast<unsigned char*>(kInitUserDirsCallers[k]);
        if (!CallSiteIs(kInitUserDirsCallers[k], ours) && !WriteJumpOrCall(at, 0xE8, ours)) {
            return false;  // partly written: the gate check finds it and stays shut
        }
    }
    gFolders.callSitesOurs = true;
    return PointEntryAtOurs(gFolders.entryAtLoad);
}

bool CallSitesOurs() {
    if (!gFolders.callSitesOurs) {
        return false;
    }
    for (unsigned k = 0; k < kInitUserDirsCallerCount; ++k) {
        if (!CallSiteIs(kInitUserDirsCallers[k], OurFunction())) {
            return false;
        }
    }
    return true;
}

bool EntryOurs() {
    return gInitUserDirsJump[0] == 0xE9 &&
           std::memcmp(kInitUserDirs, gInitUserDirsJump, sizeof(gInitUserDirsJump)) == 0;
}

// ---- saves --------------------------------------------------------------------------

char* const kSaveFileBase = reinterpret_cast<char*>(0xC16F18);  // char[MAX_PATH]
const char kSaveStem[] = "GTASAsf";
const char kSavesFolder[] = "saearth-saves";
const char kToldFile[] = "older-builds-told.txt";

struct SaveRedirect {
    bool active = false;
    std::string base;          // "<work copy>\saearth-saves\<map>\<build>\GTASAsf"
    unsigned gateOffset = 0;   // byte offset of the gate global, 0 = none
    int gateValue = 0;
    bool olderSaves = false;
    std::string toldFile;  // in the build's save folder once the help box was shown
    std::string userDir;  // set by RedirectUserFolder
    bool told = false;
    unsigned replaced = 0;
} gSaves;

std::string Clean(const char* text, bool hexOnly) {
    std::string out;
    for (const char* p = text; *p && out.size() < 48; ++p) {
        const char c = static_cast<char>(std::tolower(static_cast<unsigned char>(*p)));
        if (std::isxdigit(static_cast<unsigned char>(c)) ||
            (!hexOnly && ((c >= 'a' && c <= 'z') || c == '-'))) {
            out += c;
        }
    }
    return out;
}

bool HasSaveFiles(const std::string& folder) {
    WIN32_FIND_DATAA found = {};
    HANDLE h = FindFirstFileA((folder + "\\" + kSaveStem + "*.b").c_str(), &found);
    if (h == INVALID_HANDLE_VALUE) {
        return false;
    }
    FindClose(h);
    return true;
}

// Saves in other build folders of the same map.
bool OlderBuildSaves(const std::string& mapFolder, const std::string& build) {
    WIN32_FIND_DATAA found = {};
    HANDLE h = FindFirstFileA((mapFolder + "\\*").c_str(), &found);
    if (h == INVALID_HANDLE_VALUE) {
        return false;
    }
    bool any = false;
    do {
        if ((found.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && found.cFileName[0] != '.' &&
            build != found.cFileName && HasSaveFiles(mapFolder + "\\" + found.cFileName)) {
            any = true;
        }
    } while (!any && FindNextFileA(h, &found));
    FindClose(h);
    return any;
}

// C_PcSave::SetSaveDirectory (0x619040) writes "<user folder>\GTASAsf" into the save-name
// buffer; its only caller is psInitialize, before the start-up menu reads the slots
// (CMenuManager start-up runs C_PcSave::PopulateSlotInfo). Replaced like
// InitUserDirectories, so the start-up menu's Load Game lists the build's own saves
// (spike 37: with only the per-frame fix the list was read from saearth-user and empty).
unsigned char* const kSetSaveDir = reinterpret_cast<unsigned char*>(0x619040);
// mov eax,[esp+4]; push imm32: the 1.0 US entry, checked first.
const unsigned char kSetSaveDirStock[] = {0x8B, 0x44, 0x24, 0x04, 0x68};

void __cdecl OurSetSaveDirectory(const char*) {
    if (!gSaves.base.empty()) {
        std::memcpy(kSaveFileBase, gSaves.base.c_str(), gSaves.base.size() + 1);
    }
}

bool ReplaceSetSaveDirectory() {
    if (std::memcmp(kSetSaveDir, kSetSaveDirStock, sizeof(kSetSaveDirStock)) != 0) {
        return false;
    }
    const unsigned rel = reinterpret_cast<unsigned>(&OurSetSaveDirectory) -
                         (reinterpret_cast<unsigned>(kSetSaveDir) + 5u);
    unsigned char jump[5] = {0xE9};
    std::memcpy(jump + 1, &rel, 4);
    DWORD old = 0;
    if (!VirtualProtect(kSetSaveDir, sizeof(jump), PAGE_EXECUTE_READWRITE, &old)) {
        return false;
    }
    std::memcpy(kSetSaveDir, jump, sizeof(jump));
    VirtualProtect(kSetSaveDir, sizeof(jump), old, &old);
    FlushInstructionCache(GetCurrentProcess(), kSetSaveDir, sizeof(jump));
    return true;
}

// The load side's two path buffers are short (docs/spikes/53). The function that opens a
// save for reading (0x5D0D20, used by the load menu's slot check at start-up,
// CheckDataNotCorrupt, and by every load) copies the slot's full path into a buffer at
// 0xC15FC8 and also formats it into one at 0xC15F60; each is 104 bytes (the next
// variables are at 0xC15FC8 and 0xC16030, read from the 1.0 US exe). A full path of
// 104 characters or more ("...\GTASAsf2.b") runs the second write into the first
// buffer's start, the file cannot be opened and the load menu shows "SAVE GAME
// CORRUPTED" (seen on Rural Test, whose save path is 105 characters). Nothing else in
// the exe refers to either buffer, so their three operands (mov edx at 0x5D0D28, push
// at 0x5D0D4F, push at 0x5D0D61) are pointed at two buffers of the plugin, after
// checking the instructions. If that is refused, a path that does not fit keeps saving
// off.
const std::size_t kStockLoadPathMax = 103;  // characters, without the terminating 0
char gLoadPath[2 * MAX_PATH] = {};
char gLoadName[2 * MAX_PATH] = {};

bool WidenLoadPathBuffers() {
    struct Site {
        unsigned at;  // instruction address
        unsigned char opcode;
        unsigned stock;
        unsigned target;
    };
    const Site sites[] = {
        {0x5D0D28, 0xBA, 0xC15FC8u, reinterpret_cast<unsigned>(gLoadPath)},  // mov edx, imm32
        {0x5D0D4F, 0x68, 0xC15F60u, reinterpret_cast<unsigned>(gLoadName)},  // push imm32
        {0x5D0D61, 0x68, 0xC15FC8u, reinterpret_cast<unsigned>(gLoadPath)},  // push imm32
    };
    for (const Site& site : sites) {
        const unsigned char* at = reinterpret_cast<const unsigned char*>(site.at);
        unsigned now = 0;
        std::memcpy(&now, at + 1, 4);
        if (at[0] != site.opcode || (now != site.stock && now != site.target)) {
            return false;
        }
    }
    for (const Site& site : sites) {
        unsigned char* operand = reinterpret_cast<unsigned char*>(site.at + 1);
        DWORD old = 0;
        if (!VirtualProtect(operand, 4, PAGE_EXECUTE_READWRITE, &old)) {
            return false;
        }
        std::memcpy(operand, &site.target, 4);
        VirtualProtect(operand, 4, old, &old);
        FlushInstructionCache(GetCurrentProcess(), operand, 4);
    }
    return true;
}

bool EndsWithStem(const char* text) {
    const std::size_t n = std::strlen(text);
    const std::size_t s = sizeof(kSaveStem) - 1;
    return n > s && std::strcmp(text + n - s, kSaveStem) == 0;
}

}  // namespace

namespace saearth_map {

// With one of our maps active: the game's whole user-files folder becomes
// <work copy>\saearth-user (settings, gallery, user tracks), so the game neither reads
// nor writes the owner's Documents folder. The settings file is seeded once by copying
// the owner's gta_sa.set (read only) so controls and video settings carry over. Saves
// go further, to the map's build folder (PrepareSaves). Returns the log line.
std::string RedirectUserFolder(const std::string& gameFolder, bool mapActive) {
    if (!mapActive) {
        return "user files: no map active, the game's own folder";
    }
    const std::string user = gameFolder + kUserFolder;
    const std::string gallery = user + "\\Gallery";
    const std::string tracks = user + "\\User Tracks";
    if (tracks.size() + 1 >= kUserDirSize) {
        gSaves.userDir = "<not redirected>";  // keeps the save gate shut
        return "user files: work copy path too long, the game's own folder (saving stays off)";
    }
    CreateDirectoryA(user.c_str(), nullptr);
    CreateDirectoryA(gallery.c_str(), nullptr);
    CreateDirectoryA(tracks.c_str(), nullptr);
    std::string seeded = "kept";
    const std::string settings = user + "\\gta_sa.set";
    if (GetFileAttributesA(settings.c_str()) == INVALID_FILE_ATTRIBUTES) {
        char docs[MAX_PATH] = {};
        seeded = "new (no settings of the owner found)";
        if (SHGetFolderPathA(nullptr, CSIDL_PERSONAL, nullptr, SHGFP_TYPE_CURRENT, docs) == S_OK) {
            const std::string source =
                std::string(docs) + "\\GTA San Andreas User Files\\gta_sa.set";
            if (CopyFileA(source.c_str(), settings.c_str(), TRUE)) {
                seeded = "copied from the owner's settings";
            }
        }
    }
    const bool early = kUserDir[0] == '\0';
    gFolders.user = user;
    gFolders.gallery = gallery;
    gFolders.tracks = tracks;
    if (!ReplaceInitUserDirectories()) {
        gSaves.userDir = "<not redirected>";  // keeps the save gate shut
        return std::string("user files: InitUserDirectories or its callers are not a known "
                           "form (entry: ") +
               EntryFormName(gFolders.entryAtLoad) +
               ") or cannot be patched; the game's own folder (saving stays off)";
    }
    OurInitUserDirectories();  // the buffers hold ours from now on, before any call
    gFolders.calls = 0;
    gSaves.userDir = user;
    return "user files: " + user + " (settings " + seeded +
           "; InitUserDirectories replaced at its 3 callers and its entry, which was " +
           EntryFormName(gFolders.entryAtLoad) + ")" +
           (early ? "" : "; WARNING: the game had read its user folder before the plugin");
}

// Every frame: the user folder must still be ours: the buffer holds our folder, the
// three call sites call ours and our jump is at the entry (a SilentPatch jump written
// over it after load is taken back first). Empty when it holds, else what failed.
std::string UserFolderFault() {
    if (gSaves.userDir.empty()) {
        return std::string();  // no map active: nothing redirected, nothing to hold
    }
    KeepEntry();
    if (!CallSitesOurs()) {
        return "InitUserDirectories callers not ours";
    }
    if (!EntryOurs()) {
        return std::string("InitUserDirectories entry is ") + EntryFormName(ReadEntry());
    }
    if (std::strcmp(kUserDir, gSaves.userDir.c_str()) != 0) {
        return std::string("buffer ") + kUserDir;
    }
    return std::string();
}

bool UserFolderHolds() {
    return UserFolderFault().empty();
}

// What happened to the entry: SilentPatch seen and its jump taken back (its bytes and
// where it went, as module + offset), for the log.
std::string UserFolderEntryNote() {
    char where[200] = "-";
    if (gFolders.silentPatchTarget != 0) {
        HMODULE module = nullptr;
        char path[MAX_PATH] = "?";
        if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                                   GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                               reinterpret_cast<LPCSTR>(gFolders.silentPatchTarget), &module)) {
            GetModuleFileNameA(module, path, sizeof(path));
        }
        const char* name = std::strrchr(path, '\\');
        const unsigned char* b = gFolders.silentPatchBytes;
        std::snprintf(where, sizeof(where), "%02X %02X %02X %02X %02X -> 0x%X = %s+0x%X", b[0], b[1],
                      b[2], b[3], b[4], gFolders.silentPatchTarget, name != nullptr ? name + 1 : path,
                      gFolders.silentPatchTarget - reinterpret_cast<unsigned>(module));
    }
    char line[400];
    std::snprintf(line, sizeof(line),
                  "user files: entry at load was %s; now %s; SilentPatch %s (build 0x%X), its "
                  "jump (%s) replaced by ours %u times",
                  EntryFormName(gFolders.entryAtLoad), EntryFormName(ReadEntry()),
                  gFolders.silentPatchBuild != 0 ? "seen" : "not seen", gFolders.silentPatchBuild,
                  where, gFolders.silentPatchTakenBack);
    return line;
}

// Calls of the game's InitUserDirectories answered by ours since the plugin loaded.
unsigned UserFolderCalls() {
    return gFolders.calls;
}

// The callers of InitUserDirectories so far: return address, module, count.
std::string UserFolderCallers() {
    std::string out;
    for (unsigned k = 0; k < 8 && gFolders.callers[k] != 0; ++k) {
        HMODULE module = nullptr;
        char path[MAX_PATH] = "?";
        if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                                   GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                               reinterpret_cast<LPCSTR>(gFolders.callers[k]), &module)) {
            GetModuleFileNameA(module, path, sizeof(path));
        }
        const char* name = std::strrchr(path, '\\');
        char one[160];
        std::snprintf(one, sizeof(one), "%s0x%X %s x%u", out.empty() ? "" : ", ",
                      gFolders.callers[k], name != nullptr ? name + 1 : path,
                      gFolders.callerCounts[k]);
        out += one;
    }
    return out.empty() ? "none" : out;
}

// Writes the map's weather list into the exe's five lists. Returns the log line.
std::string ApplyWeather(const std::string& iniPath) {
    char text[512] = {};
    GetPrivateProfileStringA("weather", "list", "", text, sizeof(text), iniPath.c_str());
    if (text[0] == '\0') {
        return "weather: stock lists (no [weather] list in the map settings)";
    }
    unsigned char list[kWeatherListSize] = {};
    unsigned count = 0;
    const char* p = text;
    while (*p && count < kWeatherListSize + 1) {
        char* end = nullptr;
        const long v = std::strtol(p, &end, 10);
        if (end == p || v < 0 || v > kMaxWeatherType) {
            return "weather: bad [weather] list, stock lists kept";
        }
        if (count < kWeatherListSize) {
            list[count] = static_cast<unsigned char>(v);
        }
        ++count;
        p = end;
        while (*p == ',' || *p == ' ') {
            ++p;
        }
    }
    if (count != kWeatherListSize) {
        return "weather: [weather] list needs 64 entries, stock lists kept";
    }
    const unsigned now = Fnv1a(kWeatherLists, kWeatherListCount * kWeatherListSize);
    if (now != kStockWeatherHash) {
        char line[128];
        std::snprintf(line, sizeof(line),
                      "weather: the exe's lists are not the stock ones (hash 0x%08X), kept", now);
        return line;
    }
    DWORD old = 0;
    if (!VirtualProtect(kWeatherLists, kWeatherListCount * kWeatherListSize, PAGE_READWRITE, &old)) {
        return "weather: VirtualProtect failed, stock lists kept";
    }
    for (unsigned r = 0; r < kWeatherListCount; ++r) {
        std::memcpy(kWeatherLists + r * kWeatherListSize, list, kWeatherListSize);
    }
    VirtualProtect(kWeatherLists, kWeatherListCount * kWeatherListSize, old, &old);
    char line[160];
    std::snprintf(line, sizeof(line), "weather: the map's 64-hour list in all 5 regions (first %d)",
                  list[0]);
    return line;
}

// Reads [saves] and prepares the folder. Returns the log line. gameFolder ends in '\'.
std::string PrepareSaves(const std::string& iniPath, const std::string& gameFolder, bool mapActive) {
    if (!mapActive) {
        return "saves: no map active, the game's own save folder";
    }
    char map[96] = {};
    char build[48] = {};
    GetPrivateProfileStringA("saves", "map", "", map, sizeof(map), iniPath.c_str());
    GetPrivateProfileStringA("saves", "build", "", build, sizeof(build), iniPath.c_str());
    std::string mapId = Clean(map, false);
    std::string buildId = Clean(build, true);
    // A map built before saves existed still never sees the owner's saves.
    if (mapId.empty()) {
        mapId = "unnamed";
    }
    if (buildId.empty()) {
        buildId = "unversioned";
    }
    const std::string root = gameFolder + kSavesFolder;
    const std::string mapFolder = root + "\\" + mapId;
    const std::string folder = mapFolder + "\\" + buildId;
    CreateDirectoryA(root.c_str(), nullptr);
    CreateDirectoryA(mapFolder.c_str(), nullptr);
    CreateDirectoryA(folder.c_str(), nullptr);
    if (GetFileAttributesA(folder.c_str()) == INVALID_FILE_ATTRIBUTES) {
        return "saves: cannot make " + folder + "; saving stays off";
    }
    gSaves.base = folder + "\\" + kSaveStem;
    if (gSaves.base.size() + 4 >= MAX_PATH) {
        gSaves.base.clear();
        return "saves: folder path too long; saving stays off";
    }
    // "<base><slot>.b": the slot is one digit (1..8).
    const std::size_t fullPath = gSaves.base.size() + 3;
    const bool widened = WidenLoadPathBuffers();
    if (!widened && fullPath > kStockLoadPathMax) {
        char line[200];
        std::snprintf(line, sizeof(line),
                      "saves: a save's path is %u characters, the game's load buffers hold %u, "
                      "and they could not be widened; saving stays off",
                      static_cast<unsigned>(fullPath), static_cast<unsigned>(kStockLoadPathMax));
        gSaves.base.clear();
        return line;
    }
    gSaves.gateOffset = GetPrivateProfileIntA("saves", "gate_global", 0, iniPath.c_str());
    gSaves.gateValue = GetPrivateProfileIntA("saves", "gate_value", 0, iniPath.c_str());
    if (gSaves.gateOffset % 4 != 0 || gSaves.gateOffset < 8 || gSaves.gateOffset >= 43800) {
        gSaves.gateOffset = 0;
    }
    gSaves.olderSaves = OlderBuildSaves(mapFolder, buildId);
    // The help box about older builds' saves is shown once per build: a marker file in
    // this build's save folder remembers it (not a save, the load menu never lists it).
    gSaves.toldFile = folder + "\\" + kToldFile;
    gSaves.told = GetFileAttributesA(gSaves.toldFile.c_str()) != INVALID_FILE_ATTRIBUTES;
    gSaves.active = true;
    // The buffer holds our name from now on; the per-frame check in KeepSaves stays.
    std::memcpy(kSaveFileBase, gSaves.base.c_str(), gSaves.base.size() + 1);
    const bool replaced = ReplaceSetSaveDirectory();
    char pathNote[120];
    std::snprintf(pathNote, sizeof(pathNote), "; load path %u characters, load buffers %s",
                  static_cast<unsigned>(fullPath), widened ? "widened" : "stock (103)");
    return "saves: redirected to " + folder + (gSaves.olderSaves ? " (older builds have saves)" : "") + pathNote +
           (replaced ? "; SetSaveDirectory replaced" : "; SetSaveDirectory NOT replaced (start-up menu may list no saves)");
}

// The save gate's state when it changes (1: the save name is not the game's own form,
// 2: the user-files folder is not ours, 3: the gate is open) as a log line, so a shut
// gate says why (docs/spikes/36); empty when unchanged.
std::string SaveGateState(int state, const char* detail) {
    static int last = 0;
    if (state == last) {
        return std::string();
    }
    last = state;
    static const char* const kWhy[] = {"", "shut: the save name is not the game's own form",
                                       "shut: the user-files folder is not ours", "open"};
    return std::string("saves: gate ") + kWhy[state] + " (" + detail + ")";
}

// Every frame (menu and game): keep the save file buffer on our folder, then open the
// script's save gate. The buffer is only replaced while it holds a "...\GTASAsf" name
// (the game's own form) or ours.
std::string KeepSaves() {
    if (!gSaves.active || gSaves.base.empty()) {
        return std::string();
    }
    if (std::strcmp(kSaveFileBase, gSaves.base.c_str()) != 0) {
        if (!EndsWithStem(kSaveFileBase)) {
            // Not the stock form: leave it, and keep the gate shut.
            return SaveGateState(1, kSaveFileBase);
        }
        std::memcpy(kSaveFileBase, gSaves.base.c_str(), gSaves.base.size() + 1);
        ++gSaves.replaced;
    }
    const std::string folderFault = UserFolderFault();
    if (!folderFault.empty()) {
        // Keep the gate shut: settings could reach the owner's folder.
        return SaveGateState(2, folderFault.c_str());
    }
    if (gSaves.gateOffset != 0 && CTheScripts::ScriptSpace != nullptr) {
        std::memcpy(CTheScripts::ScriptSpace + gSaves.gateOffset, &gSaves.gateValue, 4);
        return SaveGateState(3, kSaveFileBase);
    }
    return std::string();
}

// In game only: say once per build (the marker file in its save folder) that saves of
// older builds are kept but not offered.
bool TellAboutOlderSaves() {
    if (!gSaves.active || !gSaves.olderSaves || gSaves.told) {
        return false;
    }
    if (CTimer::m_snTimeInMilliseconds < 8000) {
        return false;
    }
    gSaves.told = true;
    std::FILE* marker = nullptr;
    if (fopen_s(&marker, gSaves.toldFile.c_str(), "w") == 0 && marker != nullptr) {
        std::fputs("The \"older builds have saves\" help box was shown for this build.\n", marker);
        std::fclose(marker);
    }
    CHud::SetHelpMessage(
        "This map was rebuilt. Saves of its older builds are kept in saearth-saves but "
        "cannot be loaded into this build.",
        false, false, false);
    return true;
}

}  // namespace saearth_map
