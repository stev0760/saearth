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
// forms.
//
// The siren rule (CCarAI::MakeWayForCarWithSiren, 0x41D660) is a side rule too, though
// it reads no lane: of the cars ahead of a siren, those to the right of its line get the
// action "swerve right, then stop" (temporary action 20: steering -0.25, the sign of
// "turn right") and those to its left only wait; oncoming cars the other way round. The
// code picks 20 or 21 by the side, then turns every 21 into a wait (a compare with 21 at
// 0x41D9A3). The mirror image is to turn every 20 into a wait instead and let 21, "swerve
// left, then stop", through: one operand, the 21 of that compare.
//
// In test mode (the unattended runner) the file also counts what the traffic does, with
// no change to the game: each turn a cruising car is given at a junction, by its lane
// (Watch, TurnsReport), and each swerve for a siren with the way the car moved.

#include <plugin.h>

#include <windows.h>

#include <cmath>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include <CPools.h>
#include <CVehicle.h>

namespace {

const unsigned kLaneWidth = 0x858C50;          // float: the width of one lane (5.4)
const unsigned kBmxNudge = 0x859010;           // float: a BMX's offset toward the kerb (1.458)
const unsigned kFindPathDirection = 0x422090;  // CCarCtrl::FindPathDirection, cdecl
const unsigned kTurnCall = 0x42E0C9;           // its only call (CCarCtrl::PickNextNodeRandomly)
// CCarAI::MakeWayForCarWithSiren: `cmp byte [ecx+0x3BB], 21` (80 B9 disp32 imm8), the
// test that turns "swerve left, then stop" into a wait.
const unsigned kSirenCompare = 0x41D9A3;
const unsigned kTempActionOffset = 0x3BB;      // CVehicle: the autopilot's temporary action
const unsigned char kSwerveRightStop = 20;
const unsigned char kSwerveLeftStop = 21;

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
    const unsigned char* siren = reinterpret_cast<const unsigned char*>(kSirenCompare);
    const unsigned char wantSiren = oursOnly ? kSwerveRightStop : kSwerveLeftStop;
    if (siren[0] != 0x80 || siren[1] != 0xB9 || Operand(kSirenCompare + 2) != kTempActionOffset ||
        (siren[6] != wantSiren && siren[6] != kSwerveRightStop)) {
        char note[120];
        std::snprintf(note, sizeof(note), "0x%06X holds %02X %02X %08X %02X, not 80 B9 %08X %02X",
                      kSirenCompare, siren[0], siren[1], Operand(kSirenCompare + 2), siren[6],
                      kTempActionOffset, kSwerveLeftStop);
        return note;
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

bool WriteBytes(unsigned at, const void* value, unsigned size) {
    void* operand = reinterpret_cast<void*>(at);
    DWORD old = 0;
    if (!VirtualProtect(operand, size, PAGE_EXECUTE_READWRITE, &old)) {
        return false;
    }
    std::memcpy(operand, value, size);
    VirtualProtect(operand, size, old, &old);
    FlushInstructionCache(GetCurrentProcess(), operand, size);
    return true;
}

bool WriteOperand(unsigned at, unsigned value) {
    return WriteBytes(at, &value, 4);
}

// ---- Test-mode counts (read only) ----------------------------------------------------
//
// The path data as CCarCtrl::PickNextNodeRandomly reads it (the exe, read in Ghidra):
// per area a table of nodes (28 bytes: position at +8 and +10 in eighths of a metre, the
// first link's index at +16, the link count in the low four bits of +24), a table of the
// nodes each link leads to (4 bytes: area, node) and one of the navi link each link uses
// (2 bytes: index in the low ten bits, area above), and per area the navi links (14
// bytes: the node it points at, at +4 and +6, and the lanes toward that node in the low
// three bits of +11, the lanes the other way in the next three).
const unsigned kNodes = 0x96F854;
const unsigned kNavi = 0x96F974;
const unsigned kNodeLinks = 0x96FA94;
const unsigned kNaviLinks = 0x96FDF4;
const unsigned kAreas = 72;

template <typename T>
T Read(unsigned at) {
    T value;
    std::memcpy(&value, reinterpret_cast<const void*>(at), sizeof(T));
    return value;
}

// The address of a node, or 0 when its area is not loaded.
unsigned NodeAt(unsigned address) {
    const unsigned area = address & 0xFFFF;
    if (area >= kAreas) {
        return 0;
    }
    const unsigned table = Read<unsigned>(kNodes + area * 4);
    return table == 0 ? 0 : table + (address >> 16) * 28;
}

// The address of a navi link, or 0 when its area is not loaded.
unsigned NaviAt(unsigned short link) {
    const unsigned area = link >> 10;
    if (area >= kAreas) {
        return 0;
    }
    const unsigned table = Read<unsigned>(kNavi + area * 4);
    return table == 0 ? 0 : table + (link & 0x3FF) * 14;
}

// Lanes of a navi link toward the node `to`.
unsigned LanesToward(unsigned navi, unsigned to) {
    const unsigned char lanes = Read<unsigned char>(navi + 11);
    return Read<unsigned>(navi + 4) == to ? (lanes & 7u) : ((lanes >> 3) & 7u);
}

struct Seen {
    const void* vehicle = nullptr;
    unsigned target = 0;       // the node the car drives to
    unsigned after = 0;        // the node after it
    unsigned char action = 0;  // the temporary action last frame
    float x = 0.0f, y = 0.0f;  // where a swerve began
    float rightX = 0.0f, rightY = 0.0f;  // the car's right-hand side when it began
    float sirenSide = 0.0f;    // metres right (+) or left (-) of the player's car then
    bool oncoming = false;     // facing the player's car when it began
};
std::vector<Seen> gSeen;

// Turn choices: key = lanes (travel direction) << 24 | lane << 16 | exits open << 8 |
// exit taken; the exits are FindPathDirection's codes (1 straight, 2 and 4 the turns).
std::map<unsigned, unsigned> gTurnCounts;
unsigned gCodeLeft[5] = {};   // per code: turns that were geometrically to the left
unsigned gCodeRight[5] = {};  // and to the right

struct Swerves {
    unsigned count = 0;
    unsigned movedLeft = 0, movedRight = 0;  // more than 0.5 m to that side of its heading
    double moved = 0.0;                      // sum of the sideways moves, + right
    unsigned leftOfSiren = 0, rightOfSiren = 0, oncoming = 0;
};
Swerves gSwerves[2];  // [0] action 20, [1] action 21
unsigned gSirenWaits = 0;
std::vector<std::string> gSwerveLines;

void CountTurn(const unsigned char* veh) {
    const unsigned from = Read<unsigned>(reinterpret_cast<unsigned>(veh) + 0x398);
    const unsigned at = Read<unsigned>(reinterpret_cast<unsigned>(veh) + 0x390);
    const unsigned to = Read<unsigned>(reinterpret_cast<unsigned>(veh) + 0x394);
    const unsigned node = NodeAt(at);
    const unsigned fromNode = NodeAt(from);
    const unsigned toNode = NodeAt(to);
    const unsigned link = NaviAt(Read<unsigned short>(reinterpret_cast<unsigned>(veh) + 0x3A4));
    if (node == 0 || fromNode == 0 || toNode == 0 || link == 0) {
        return;
    }
    const unsigned count = Read<unsigned char>(node + 24) & 0xFu;
    if (count < 3) {
        return;  // not a junction
    }
    const auto direction = reinterpret_cast<FindPathDirectionFn>(kFindPathDirection);
    const unsigned area = at & 0xFFFF;
    const unsigned linkTable = Read<unsigned>(kNodeLinks + area * 4);
    const unsigned naviTable = Read<unsigned>(kNaviLinks + area * 4);
    if (linkTable == 0 || naviTable == 0) {
        return;
    }
    const int first = Read<short>(node + 16);
    unsigned open = 0;
    for (unsigned i = 0; i < count; ++i) {
        const unsigned other = Read<unsigned>(linkTable + (first + i) * 4);
        if (other == from || NodeAt(other) == 0) {
            continue;
        }
        const unsigned navi = NaviAt(Read<unsigned short>(naviTable + (first + i) * 2));
        if (navi == 0 || LanesToward(navi, other) == 0) {
            continue;  // no lane that way
        }
        bool sharp = false;
        open |= static_cast<unsigned char>(direction(from, at, other, &sharp)) & 7u;
    }
    bool sharp = false;
    const unsigned taken = static_cast<unsigned char>(direction(from, at, to, &sharp)) & 7u;
    const unsigned lanes = LanesToward(link, at);
    const unsigned lane = Read<unsigned char>(reinterpret_cast<unsigned>(veh) + 0x3B7);
    if (taken == 0 || lanes == 0 || lane > 7) {
        return;
    }
    ++gTurnCounts[(lanes << 24) | (lane << 16) | (open << 8) | taken];
    // Which way the turn goes on the map: the cross product of the way in and the way
    // out (x east, y north: positive is a turn to the left).
    const float inX = static_cast<float>(Read<short>(node + 8) - Read<short>(fromNode + 8));
    const float inY = static_cast<float>(Read<short>(node + 10) - Read<short>(fromNode + 10));
    const float outX = static_cast<float>(Read<short>(toNode + 8) - Read<short>(node + 8));
    const float outY = static_cast<float>(Read<short>(toNode + 10) - Read<short>(node + 10));
    const float cross = inX * outY - inY * outX;
    if (taken <= 4) {
        if (cross > 0.0f) {
            ++gCodeLeft[taken];
        } else if (cross < 0.0f) {
            ++gCodeRight[taken];
        }
    }
}

void EndSwerve(Seen& seen, const CVehicle* veh, int slot, const char* how) {
    const unsigned which = seen.action == kSwerveLeftStop ? 1u : 0u;
    Swerves& s = gSwerves[which];
    float moved = 0.0f;
    if (veh != nullptr) {
        const CVector p = veh->GetPosition();
        moved = (p.x - seen.x) * seen.rightX + (p.y - seen.y) * seen.rightY;
    }
    ++s.count;
    s.moved += moved;
    s.movedRight += moved > 0.5f ? 1 : 0;
    s.movedLeft += moved < -0.5f ? 1 : 0;
    s.oncoming += seen.oncoming ? 1 : 0;
    s.rightOfSiren += seen.sirenSide > 0.0f ? 1 : 0;
    s.leftOfSiren += seen.sirenSide < 0.0f ? 1 : 0;
    if (gSwerveLines.size() < 80) {
        char line[200];
        std::snprintf(line, sizeof(line),
                      "    swerve #%d action %u at (%.0f, %.0f): %.1f m %s of the siren car, %s, "
                      "moved %+.1f m (+ right) %s",
                      slot, static_cast<unsigned>(seen.action), seen.x, seen.y,
                      std::fabs(seen.sirenSide), seen.sirenSide > 0.0f ? "right" : "left",
                      seen.oncoming ? "oncoming" : "same way", moved, how);
        gSwerveLines.push_back(line);
    }
}

const char* CodeNames(unsigned open) {
    static const char* const kNames[8] = {"none", "straight", "2", "straight+2", "4",
                                          "straight+4", "2+4", "straight+2+4"};
    return kNames[open & 7u];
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
    ok = ok && WriteBytes(kSirenCompare + 6, &kSwerveRightStop, 1);
    if (!ok) {
        // VirtualProtect refused part way: put back what was written, so no car sees half.
        for (unsigned at : kLaneReads) {
            WriteOperand(at + 2, kLaneWidth);
        }
        for (unsigned at : kBmxReads) {
            WriteOperand(at + 2, kBmxNudge);
        }
        WriteOperand(kTurnCall + 1, kFindPathDirection - (kTurnCall + 5u));
        WriteBytes(kSirenCompare + 6, &kSwerveLeftStop, 1);
        return refused + "VirtualProtect failed; the stock reads put back";
    }
    gInstalled = true;
    char note[300];
    std::snprintf(note, sizeof(note),
                  "lanes: mirrored, traffic keeps left of each path line (%u lane-width reads -> "
                  "%.3f, %u BMX reads -> %.3f, turn codes 2 and 4 swapped at 0x%06X, cars make "
                  "way for a siren to the left at 0x%06X)",
                  static_cast<unsigned>(sizeof(kLaneReads) / sizeof(kLaneReads[0])), gLaneWidth,
                  static_cast<unsigned>(sizeof(kBmxReads) / sizeof(kBmxReads[0])), gBmxNudge, kTurnCall,
                  kSirenCompare);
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

// Test mode, once a game frame: count the turn each cruising traffic car is given at a
// junction and follow the cars that swerve for a siren. Reads only.
void Watch() {
    auto* pool = CPools::ms_pVehiclePool;
    if (pool == nullptr) {
        return;
    }
    if (gSeen.size() != static_cast<std::size_t>(pool->m_nSize)) {
        gSeen.assign(pool->m_nSize, Seen());
    }
    CVehicle* mine = FindPlayerVehicle();
    for (int i = 0; i < pool->m_nSize; ++i) {
        CVehicle* veh = pool->GetAt(i);
        Seen& seen = gSeen[i];
        if (veh == nullptr) {
            if (seen.vehicle != nullptr &&
                (seen.action == kSwerveRightStop || seen.action == kSwerveLeftStop)) {
                EndSwerve(seen, nullptr, i, "(car gone)");
            }
            seen = Seen();
            continue;
        }
        const unsigned char* raw = reinterpret_cast<const unsigned char*>(veh);
        const unsigned base = reinterpret_cast<unsigned>(veh);
        const unsigned target = Read<unsigned>(base + 0x390);
        const unsigned after = Read<unsigned>(base + 0x394);
        const unsigned char action = Read<unsigned char>(base + kTempActionOffset);
        const bool same = seen.vehicle == veh;
        // A new route step: the node after next became the next one. Only traffic the
        // game made itself, cruising (mission 1), is steered by PickNextNodeRandomly.
        if (same && target == seen.after && after != seen.after && veh->m_nCreatedBy == 1 &&
            Read<unsigned char>(base + 0x3BA) == 1) {
            CountTurn(raw);
        }
        const bool swerving = action == kSwerveRightStop || action == kSwerveLeftStop;
        const bool was = same && (seen.action == kSwerveRightStop || seen.action == kSwerveLeftStop);
        if (was && !swerving) {
            EndSwerve(seen, veh, i, "");
        }
        if (swerving && !was) {
            const CVector p = veh->GetPosition();
            const float heading = veh->GetHeading();
            const float fx = -std::sin(heading), fy = std::cos(heading);
            seen.x = p.x;
            seen.y = p.y;
            seen.rightX = fy;
            seen.rightY = -fx;
            seen.sirenSide = 0.0f;
            seen.oncoming = false;
            if (mine != nullptr) {
                const CVector q = mine->GetPosition();
                const float mineHeading = mine->GetHeading();
                const float gx = -std::sin(mineHeading), gy = std::cos(mineHeading);
                seen.sirenSide = (p.x - q.x) * gy - (p.y - q.y) * gx;
                seen.oncoming = fx * gx + fy * gy < 0.0f;
            }
        }
        if (same && action == 1 && seen.action != 1 && !was && mine != nullptr &&
            mine->bSirenOrAlarm) {
            ++gSirenWaits;  // a wait begun while the player's siren was on (any cause)
        }
        seen.vehicle = veh;
        seen.target = target;
        seen.after = after;
        seen.action = action;
    }
}

// For the test command `lanes`: the turns counted so far by lanes, lane, the exits open
// and the exit taken, and the siren swerves. One line each, for the log.
std::vector<std::string> TurnsReport() {
    std::vector<std::string> lines;
    char line[240];
    std::snprintf(line, sizeof(line),
                  "  turn codes on the map: code 4 was a left turn %u times and a right turn %u; "
                  "code 2 left %u, right %u",
                  gCodeLeft[4], gCodeRight[4], gCodeLeft[2], gCodeRight[2]);
    lines.push_back(line);
    unsigned last = 0xFFFFFFFFu;
    std::string row;
    for (const auto& entry : gTurnCounts) {
        const unsigned head = entry.first >> 8;
        if (head != last) {
            if (!row.empty()) {
                lines.push_back(row);
            }
            std::snprintf(line, sizeof(line), "  turns: %u lane%s, lane %u, exits open %s: took",
                          entry.first >> 24, (entry.first >> 24) == 1 ? "" : "s",
                          (entry.first >> 16) & 0xFFu, CodeNames(entry.first >> 8));
            row = line;
            last = head;
        }
        std::snprintf(line, sizeof(line), " %s x%u", CodeNames(entry.first), entry.second);
        row += line;
    }
    if (!row.empty()) {
        lines.push_back(row);
    }
    for (unsigned k = 0; k < 2; ++k) {
        const Swerves& s = gSwerves[k];
        std::snprintf(line, sizeof(line),
                      "  siren: action %u (%s) ended %u times: moved left %u, right %u, mean %+.2f m "
                      "(+ right); began left of the siren car %u, right of it %u; oncoming %u",
                      k == 0 ? 20u : 21u, k == 0 ? "steers right" : "steers left", s.count,
                      s.movedLeft, s.movedRight, s.count != 0 ? s.moved / s.count : 0.0,
                      s.leftOfSiren, s.rightOfSiren, s.oncoming);
        lines.push_back(line);
    }
    std::snprintf(line, sizeof(line), "  siren: waits begun with the player's siren on: %u",
                  gSirenWaits);
    lines.push_back(line);
    lines.insert(lines.end(), gSwerveLines.begin(), gSwerveLines.end());
    gSwerveLines.clear();
    return lines;
}

}  // namespace saearth_lanes
