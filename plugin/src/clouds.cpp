// The game's bottom clouds kept off the map's ground (docs/spikes/94).
//
// The exe draws flat cloud sheets every frame (CClouds::RenderBottomFromHeight, 0x7154B0,
// called from RenderScene at 0x53E121; read from the 1.0 US exe in Ghidra, never from the
// install's own file). Each sheet lies at one height in a band that starts at 160 m and
// is 30 m deep while the camera is below 200 m; above that the band rises by
// (camera z - 190 - 10) x 0.3. On the stock map only Mount Chiliad's slopes reach the
// band. A generated map often has its ground there, and the sheets lie on it as beige
// patches. The build picks a base above the highest ground the sheets can reach and
// writes it as [clouds] bottom_base in saearth-map.ini (saearth.generate.clouds).
//
// The band is set in five instructions of that function, the only places in it that
// hold the two heights:
//   0x71557D  mov dword [esp+8], 160.0     (C7 44 24 08 imm32)  the low height
//   0x715585  mov dword [esp+14h], 190.0   (C7 44 24 14 imm32)  the high height
//   0x71559A  fsub dword [0x858A20]        (D8 25 addr)         190.0 in the rise
//   0x7155B9  fld dword [0x858970]         (D9 05 addr)         160.0, the risen low
//   0x7155C5  fadd dword [0x858A20]        (D8 05 addr)         190.0, the risen high
// The two immediates take the map's base and base + 30; the three reads of shared
// constants (other code reads 160.0 and 190.0 too) are pointed at this file's own copies.
// The band then rises with the camera from the new base as the stock one does from 160 m.
//
// Applied only when the active map asks for it, and only all at once: every instruction
// is checked first (opcode bytes, and the stock value or ours), and if any differs
// nothing is changed and the log says which. No bytes of the game are kept here, only
// addresses, instruction forms and the stock values.

#include <plugin.h>

#include <windows.h>

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

namespace {

const unsigned kLowImm = 0x71557D;   // mov dword [esp+8], imm32
const unsigned kHighImm = 0x715585;  // mov dword [esp+14h], imm32
const unsigned kRiseSub = 0x71559A;  // fsub dword [abs]
const unsigned kRiseLow = 0x7155B9;  // fld dword [abs]
const unsigned kRiseAdd = 0x7155C5;  // fadd dword [abs]
const unsigned kStock160 = 0x858970;
const unsigned kStock190 = 0x858A20;
const float kStockLow = 160.0f;
const float kBand = 30.0f;
const float kMaxBase = 3000.0f;

// The copies the three reads point at while the band is moved.
float gLow = 0.0f;
float gHigh = 0.0f;

bool gWanted = false;
bool gInstalled = false;
float gBase = 0.0f;

unsigned Bits(float value) {
    unsigned bits = 0;
    std::memcpy(&bits, &value, 4);
    return bits;
}

unsigned Dword(unsigned at) {
    unsigned value = 0;
    std::memcpy(&value, reinterpret_cast<const void*>(at), 4);
    return value;
}

// Empty when `at` starts with the opcode bytes and its 4-byte operand (after them) is
// `stock` or `ours`; else what it holds.
std::string Check(unsigned at, const unsigned char* opcode, unsigned length, unsigned stock, unsigned ours) {
    const unsigned char* p = reinterpret_cast<const unsigned char*>(at);
    const unsigned operand = Dword(at + length);
    if (std::memcmp(p, opcode, length) == 0 && (operand == stock || operand == ours)) {
        return std::string();
    }
    char note[160];
    std::snprintf(note, sizeof(note), "0x%06X holds %02X %02X %02X %02X %08X, not the stock form", at, p[0],
                  p[1], p[2], p[3], operand);
    return note;
}

const unsigned char kMovLow[4] = {0xC7, 0x44, 0x24, 0x08};
const unsigned char kMovHigh[4] = {0xC7, 0x44, 0x24, 0x14};
const unsigned char kFsub[2] = {0xD8, 0x25};
const unsigned char kFld[2] = {0xD9, 0x05};
const unsigned char kFadd[2] = {0xD8, 0x05};

std::string CheckAll(bool oursOnly) {
    const unsigned low = Bits(gLow);
    const unsigned high = Bits(gHigh);
    const unsigned lowAt = reinterpret_cast<unsigned>(&gLow);
    const unsigned highAt = reinterpret_cast<unsigned>(&gHigh);
    std::string why = Check(kLowImm, kMovLow, 4, oursOnly ? low : Bits(kStockLow), low);
    if (why.empty()) why = Check(kHighImm, kMovHigh, 4, oursOnly ? high : Bits(kStockLow + kBand), high);
    if (why.empty()) why = Check(kRiseSub, kFsub, 2, oursOnly ? highAt : kStock190, highAt);
    if (why.empty()) why = Check(kRiseLow, kFld, 2, oursOnly ? lowAt : kStock160, lowAt);
    if (why.empty()) why = Check(kRiseAdd, kFadd, 2, oursOnly ? highAt : kStock190, highAt);
    return why;
}

bool WriteDword(unsigned at, unsigned value) {
    void* where = reinterpret_cast<void*>(at);
    DWORD old = 0;
    if (!VirtualProtect(where, 4, PAGE_EXECUTE_READWRITE, &old)) {
        return false;
    }
    std::memcpy(where, &value, 4);
    VirtualProtect(where, 4, old, &old);
    FlushInstructionCache(GetCurrentProcess(), where, 4);
    return true;
}

}  // namespace

namespace saearth_clouds {

// At start-up, with a map active: move the bottom clouds' band if the map asks for it.
// Returns the log line.
std::string Install(const std::string& iniPath) {
    char text[64] = {};
    GetPrivateProfileStringA("clouds", "bottom_base", "0", text, sizeof(text), iniPath.c_str());
    char* end = nullptr;
    const float base = std::strtof(text, &end);
    if (end == text || base == 0.0f) {
        return "clouds: stock bottom clouds (band from 160 m)";
    }
    gWanted = true;
    const std::string refused =
        "clouds: PROBLEM: the map asks for the bottom clouds above its ground ([clouds] "
        "bottom_base) but the band was NOT moved, so they can lie on the ground: ";
    if (!std::isfinite(base) || base <= kStockLow || base > kMaxBase) {
        return refused + "bottom_base " + text + " is not above 160 and at most 3000";
    }
    gBase = base;
    gLow = base;
    gHigh = base + kBand;
    const std::string why = CheckAll(false);
    if (!why.empty()) {
        return refused + why + " (another mod or another exe; nothing changed)";
    }
    const unsigned lowAt = reinterpret_cast<unsigned>(&gLow);
    const unsigned highAt = reinterpret_cast<unsigned>(&gHigh);
    bool ok = WriteDword(kLowImm + 4, Bits(gLow));
    ok = ok && WriteDword(kHighImm + 4, Bits(gHigh));
    ok = ok && WriteDword(kRiseSub + 2, highAt);
    ok = ok && WriteDword(kRiseLow + 2, lowAt);
    ok = ok && WriteDword(kRiseAdd + 2, highAt);
    if (!ok) {
        // VirtualProtect refused part way: put the stock band back whole.
        WriteDword(kLowImm + 4, Bits(kStockLow));
        WriteDword(kHighImm + 4, Bits(kStockLow + kBand));
        WriteDword(kRiseSub + 2, kStock190);
        WriteDword(kRiseLow + 2, kStock160);
        WriteDword(kRiseAdd + 2, kStock190);
        return refused + "VirtualProtect failed; the stock band put back";
    }
    gInstalled = true;
    char note[160];
    std::snprintf(note, sizeof(note),
                  "clouds: bottom clouds lifted to %.0f to %.0f m while the camera is below %.0f m "
                  "(stock 160 to 190), rising with it above that",
                  gLow, gHigh, gHigh + 10.0f);
    return note;
}

// At game init, after every other ASI has loaded: still in place? Empty when the map did
// not ask for it.
std::string Recheck() {
    if (!gWanted) {
        return std::string();
    }
    if (!gInstalled) {
        return "clouds: PROBLEM: the bottom clouds were not moved (see the start-up line)";
    }
    const std::string why = CheckAll(true);
    if (!why.empty()) {
        return "clouds: PROBLEM: changed after start-up by something else: " + why;
    }
    char note[96];
    std::snprintf(note, sizeof(note), "clouds: bottom clouds still lifted to %.0f m at game init", gBase);
    return note;
}

}  // namespace saearth_clouds
