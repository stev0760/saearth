// Left-hand traffic by mirroring the game's lanes (prototype, PLAN BL-9b,
// docs/research/left-hand-traffic.md).
//
// The exe places every AI car across the road one way: offset = (lane offset of the link
// + lane number) x the lane width, measured to the right of the car's direction of travel
// along the link (read from the 1.0 US exe in Ghidra, never from the install's own file).
// All of the car-control code reads the lane width from one float (5.4 at 0x858C50), in 26
// instructions of eight functions, each an `fmul dword [0x858C50]`. A BMX adds a nudge
// toward the kerb from another float (1.458 at 0x859010), in six `fadd` instructions.
// Pointing those 32 reads at negated copies mirrors every lane across its path line: the
// kerb lane becomes the leftmost, the lane numbers keep their meaning, and the map's path
// files stay ordinary two-way roads. Each read only builds a point beside the line (a
// spawn point, a steering target, the ends of a curve between links, a road edge picked
// by its distance), so the sign flip is a mirror image of the stock behaviour (checked in
// each function's decompiled code, section 5 of the research page).
//
// One more side rule: CCarCtrl::PickNextNodeRandomly prefers, on roads with two or more
// lanes each way, one turn code from the lane next to the centre line and the other from
// the kerb lane. The codes come from CCarCtrl::FindPathDirection (0x422090; 1 straight,
// 2 and 4 the two turns), whose only call is at 0x42E0C9. That call is pointed at a
// wrapper that swaps 2 and 4, the mirror image of the stock preference (whichever of the
// two means left).
//
// Applied only when the active map's saearth-map.ini says [traffic] mirror_lanes=1, and
// only all at once: every instruction is checked first (opcode, operand form, and the
// stock address or ours in its operand), and if any differs nothing is changed and the
// log says which. No bytes of the game are kept here, only addresses and instruction
// forms. Not looked at yet: which way cars swerve for a siren (CCarAI::
// MakeWayForCarWithSiren, 0x41D660), to be seen in game.

#include <plugin.h>

#include <windows.h>

#include <cstdio>
#include <cstring>
#include <string>

namespace {

const unsigned kLaneWidth = 0x858C50;          // float: the width of one lane (5.4)
const unsigned kBmxNudge = 0x859010;           // float: a BMX's offset toward the kerb (1.458)
const unsigned kFindPathDirection = 0x422090;  // CCarCtrl::FindPathDirection, cdecl
const unsigned kTurnCall = 0x42E0C9;           // its only call (CCarCtrl::PickNextNodeRandomly)

// fmul dword [kLaneWidth]: D8 /1 with a 32-bit absolute address (ModR/M 0x0D).
const unsigned char kFmulAbs = 0x0D;
const unsigned kLaneReads[] = {
    0x41BAE4, 0x41BB0F,                          // CAutoPilot::ModifySpeed
    0x4228C7, 0x4228D9, 0x4228EB, 0x422901,      // CCarCtrl::ClipTargetOrientationToLink
    0x427D38, 0x427DB0,                          // CCarCtrl::PickNextNodeToFollowPath
    0x4284A6, 0x4284D7, 0x42850C, 0x42853F,      // CCarCtrl::DealWithBend_Racing
    0x428634, 0x428666, 0x42869B, 0x4286CD,
    0x42EA36, 0x42EAAE,                          // CCarCtrl::PickNextNodeRandomly
    0x431135, 0x431165,                          // CCarCtrl::GenerateOneRandomCar
    0x434AC6, 0x434AF4, 0x434ED3, 0x4353BE,      // CCarCtrl::SteerAICarWithPhysicsFollowPath
    0x43670F, 0x436747,                          // CCarCtrl::UpdateCarOnRails
};
// fadd dword [kBmxNudge]: D8 /0 with a 32-bit absolute address (ModR/M 0x05).
const unsigned char kFaddAbs = 0x05;
const unsigned kBmxReads[] = {
    0x431175, 0x431183,  // CCarCtrl::GenerateOneRandomCar
    0x434B00, 0x434B0A,  // CCarCtrl::SteerAICarWithPhysicsFollowPath
    0x436757, 0x436765,  // CCarCtrl::UpdateCarOnRails
};

// The negated copies the reads point at while the mirror is on.
float gLaneWidth = 0.0f;
float gBmxNudge = 0.0f;

bool gWanted = false;     // the map asks for it
bool gInstalled = false;  // every read and the turn call are ours
unsigned gTurns = 0;      // FindPathDirection answers seen through the wrapper
unsigned gSwapped = 0;    // of them, turns swapped (2 <-> 4)

using FindPathDirectionFn = char(__cdecl*)(unsigned, unsigned, unsigned, bool*);

// The node addresses are 4-byte values passed on the stack, as the caller pushes them.
char __cdecl MirroredPathDirection(unsigned from, unsigned via, unsigned to, bool* sharp) {
    const char turn = reinterpret_cast<FindPathDirectionFn>(kFindPathDirection)(from, via, to, sharp);
    ++gTurns;
    if (turn == 2 || turn == 4) {
        ++gSwapped;
        return static_cast<char>(6 - turn);
    }
    return turn;
}

unsigned Operand(unsigned at) {
    unsigned value = 0;
    std::memcpy(&value, reinterpret_cast<const void*>(at), 4);
    return value;
}

unsigned CallTarget(unsigned at) {
    return at + 5u + Operand(at + 1);
}

// Empty when the instruction at `at` is `<D8> <modrm> <stock or ours>`; else what it holds.
std::string CheckRead(unsigned at, unsigned char modrm, unsigned stock, unsigned ours) {
    const unsigned char* p = reinterpret_cast<const unsigned char*>(at);
    const unsigned operand = Operand(at + 2);
    if (p[0] == 0xD8 && p[1] == modrm && (operand == stock || operand == ours)) {
        return std::string();
    }
    char note[160];
    std::snprintf(note, sizeof(note), "0x%06X holds %02X %02X %08X, not D8 %02X %08X", at, p[0], p[1],
                  operand, modrm, stock);
    return note;
}

std::string CheckAll(bool oursOnly) {
    const unsigned width = reinterpret_cast<unsigned>(&gLaneWidth);
    const unsigned nudge = reinterpret_cast<unsigned>(&gBmxNudge);
    for (unsigned at : kLaneReads) {
        std::string why = CheckRead(at, kFmulAbs, oursOnly ? width : kLaneWidth, width);
        if (!why.empty()) {
            return why;
        }
    }
    for (unsigned at : kBmxReads) {
        std::string why = CheckRead(at, kFaddAbs, oursOnly ? nudge : kBmxNudge, nudge);
        if (!why.empty()) {
            return why;
        }
    }
    const unsigned char* call = reinterpret_cast<const unsigned char*>(kTurnCall);
    const unsigned target = CallTarget(kTurnCall);
    const unsigned wrapper = reinterpret_cast<unsigned>(&MirroredPathDirection);
    if (call[0] != 0xE8 || (target != wrapper && (oursOnly || target != kFindPathDirection))) {
        char note[120];
        std::snprintf(note, sizeof(note), "0x%06X is %02X to 0x%08X, not a call of 0x%06X", kTurnCall,
                      call[0], target, kFindPathDirection);
        return note;
    }
    return std::string();
}

bool WriteOperand(unsigned at, unsigned value) {
    void* operand = reinterpret_cast<void*>(at);
    DWORD old = 0;
    if (!VirtualProtect(operand, 4, PAGE_EXECUTE_READWRITE, &old)) {
        return false;
    }
    std::memcpy(operand, &value, 4);
    VirtualProtect(operand, 4, old, &old);
    FlushInstructionCache(GetCurrentProcess(), operand, 4);
    return true;
}

}  // namespace

namespace saearth_lanes {

// At start-up, with a map active: mirror the lanes if the map asks for it. Returns the
// log line.
std::string Install(const std::string& iniPath) {
    gWanted = GetPrivateProfileIntA("traffic", "mirror_lanes", 0, iniPath.c_str()) != 0;
    if (!gWanted) {
        return "lanes: stock (traffic keeps right of each path line)";
    }
    const std::string refused =
        "lanes: PROBLEM: the map asks for traffic on the left ([traffic] mirror_lanes=1) "
        "but the lanes were NOT mirrored, so its traffic keeps right: ";
    const float width = *reinterpret_cast<const float*>(kLaneWidth);
    const float nudge = *reinterpret_cast<const float*>(kBmxNudge);
    if (!(width > 1.0f && width < 10.0f) || !(nudge > 0.0f && nudge < width)) {
        char note[120];
        std::snprintf(note, sizeof(note), "the lane width %.3f or the BMX nudge %.3f is not the stock kind",
                      width, nudge);
        return refused + note;
    }
    gLaneWidth = -width;
    gBmxNudge = -nudge;
    const std::string why = CheckAll(false);
    if (!why.empty()) {
        return refused + why + " (another mod or another exe; nothing changed)";
    }
    const unsigned widthAt = reinterpret_cast<unsigned>(&gLaneWidth);
    const unsigned nudgeAt = reinterpret_cast<unsigned>(&gBmxNudge);
    const unsigned wrapper = reinterpret_cast<unsigned>(&MirroredPathDirection);
    bool ok = true;
    for (unsigned at : kLaneReads) {
        ok = ok && WriteOperand(at + 2, widthAt);
    }
    for (unsigned at : kBmxReads) {
        ok = ok && WriteOperand(at + 2, nudgeAt);
    }
    ok = ok && WriteOperand(kTurnCall + 1, wrapper - (kTurnCall + 5u));
    if (!ok) {
        // VirtualProtect refused part way: put back what was written, so no car sees half.
        for (unsigned at : kLaneReads) {
            WriteOperand(at + 2, kLaneWidth);
        }
        for (unsigned at : kBmxReads) {
            WriteOperand(at + 2, kBmxNudge);
        }
        WriteOperand(kTurnCall + 1, kFindPathDirection - (kTurnCall + 5u));
        return refused + "VirtualProtect failed; the stock reads put back";
    }
    gInstalled = true;
    char note[200];
    std::snprintf(note, sizeof(note),
                  "lanes: mirrored, traffic keeps left of each path line (%u lane-width reads -> "
                  "%.3f, %u BMX reads -> %.3f, turn codes 2 and 4 swapped at 0x%06X)",
                  static_cast<unsigned>(sizeof(kLaneReads) / sizeof(kLaneReads[0])), gLaneWidth,
                  static_cast<unsigned>(sizeof(kBmxReads) / sizeof(kBmxReads[0])), gBmxNudge, kTurnCall);
    return note;
}

// At game init, after every other ASI has loaded: still in place? Empty when the map did
// not ask for the mirror.
std::string Recheck() {
    if (!gWanted) {
        return std::string();
    }
    if (!gInstalled) {
        return "lanes: PROBLEM: not mirrored (see the start-up line); traffic keeps right";
    }
    const std::string why = CheckAll(true);
    if (!why.empty()) {
        return "lanes: PROBLEM: changed after start-up by something else: " + why;
    }
    return "lanes: still mirrored at game init";
}

// For the test command `lanes`: the state and the turn counts.
std::string Status() {
    char note[160];
    std::snprintf(note, sizeof(note), "lanes: %s; turn choices through the wrapper %u, swapped %u",
                  !gWanted ? "stock" : (gInstalled ? "mirrored" : "asked for, NOT mirrored"), gTurns,
                  gSwapped);
    return note;
}

}  // namespace saearth_lanes
