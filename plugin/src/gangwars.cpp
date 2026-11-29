// The stock gang war on our maps (docs/spikes/69-missions-that-cannot-break.md).
//
// The crash. When wars are on and no mission runs, the game now and then sends an enemy
// attack on a zone the player's gang holds ("Our 'hood is under attack!"): it picks a
// Grove zone next to an enemy zone and puts the point of attack at the centre of that
// zone's box, at height 10 (CGangWars::PickZoneToAttack, read in gta-reversed as
// documentation). When the player comes within 70 m of that point the per-frame war
// update (0x446610) calls CreateDefendingGroup (0x4453D0) at 0x446CA1. That routine asks
// the path finder for the three car nodes nearest the point within 100 m
// (FindNthNodeClosestToCoors, 0x44F8C0, called at 0x4458AB) and reads each node's
// position without checking the answer (0x4458C4, the fault address of the owner's
// crash, read from the exe bytes: movsx ecx, word [eax+edx+0Ah] right after the call).
// Height 10 suits the stock Los Santos streets; our maps stand where the real ground
// is, and a zone box's centre can be far from any road.
//
// The guard. The call at 0x446CA1 is pointed at GuardedDefendingGroup (after checking
// that it is the exe's own call). Before the stock routine runs, the guard puts the
// point of attack on the ground found there (the player is within 70 m, so the
// collision is loaded) and asks the path finder the same three questions the routine
// will ask. Only when all three answers are nodes that are loaded does it let the stock
// routine run; else it moves the point onto the nearest car node and asks again; if
// that still fails it returns "not created yet", as the stock routine itself does when
// the nodes are not loaded, and logs it once. Nothing else of the war changes.

#include <plugin.h>

#include <CGangWars.h>
#include <CPathFind.h>
#include <CPlayerPed.h>
#include <CStats.h>
#include <CTheZones.h>
#include <CTimer.h>
#include <CWorld.h>

#include <windows.h>

#include <cstdio>
#include <cstring>
#include <string>

namespace {

const unsigned kCallSite = 0x446CA1;          // CGangWars::Update: call CreateDefendingGroup
const unsigned kCreateDefendingGroup = 0x4453D0;
const unsigned kFindNthNode = 0x44F8C0;       // CPathFind::FindNthNodeClosestToCoors
const unsigned kFindNode = 0x44F460;          // CPathFind::FindNodeClosestToCoors
const float kStockAttackZ = 10.0f;

bool gInstalled = false;
bool gOn = true;            // the guard acts (test command gwguard 0 switches it off)
unsigned gChecked = 0;      // calls seen
unsigned gFixedZ = 0;       // point of attack put on the ground
unsigned gMoved = 0;        // point of attack moved onto a car node
unsigned gHeld = 0;         // calls answered "not yet" (nodes missing)
std::string gLast;          // the last thing the guard did, for the log

unsigned RelTarget(const unsigned char* at) {
    int rel = 0;
    std::memcpy(&rel, at + 1, 4);
    return static_cast<unsigned>(reinterpret_cast<unsigned>(at) + 5u + static_cast<unsigned>(rel));
}

bool Loaded(const CNodeAddress& a) {
    const unsigned area = a.Region;
    return area < NUM_PATH_MAP_AREAS + NUM_PATH_INTERIOR_AREAS && a.Index != 0xFFFF &&
           ThePaths.m_pPathNodes[area] != nullptr && a.Index < ThePaths.m_dwNumNodes[area];
}

CNodeAddress NthCarNode(const CVector& at, float within, int n) {
    CNodeAddress out;
    plugin::CallMethod<kFindNthNode, CPathFind*, CNodeAddress*, CVector, unsigned char, float, bool,
                       bool, int, bool, bool, CNodeAddress*>(&ThePaths, &out, at, 0, within, false,
                                                              false, n, false, true, nullptr);
    return out;
}

CNodeAddress NearestCarNode(const CVector& at, float within) {
    CNodeAddress out;
    plugin::CallMethod<kFindNode, CPathFind*, CNodeAddress*, CVector, int, float, unsigned short,
                       int, unsigned short, unsigned short, int>(&ThePaths, &out, at, 0, within, 0, 0,
                                                                 0, 0, 1);
    return out;
}

// The three car nodes CreateDefendingGroup will ask for, all there and loaded.
int GoodNodes(const CVector& at) {
    int good = 0;
    for (int n = 0; n < 3; ++n) {
        good += Loaded(NthCarNode(at, 100.0f, n)) ? 1 : 0;
    }
    return good;
}

bool __cdecl GuardedDefendingGroup(int unused) {
    using Create = bool(__cdecl*)(int);
    const Create stock = reinterpret_cast<Create>(kCreateDefendingGroup);
    ++gChecked;
    if (!gOn) {
        return stock(unused);
    }
    CVector& point = CGangWars::PointOfAttack;
    char line[200];
    if (GoodNodes(point) < 3) {
        bool found = false;
        CEntity* surface = nullptr;
        const CVector me = FindPlayerPed() != nullptr ? FindPlayerPed()->GetPosition() : point;
        const float z = CWorld::FindGroundZFor3DCoord(point.x, point.y, me.z + 60.0f, &found, &surface);
        if (found && point.z != z) {
            std::snprintf(line, sizeof(line), "point of attack (%.1f, %.1f) height %.1f -> ground %.1f",
                          point.x, point.y, point.z, z);
            gLast = line;
            point.z = z;
            ++gFixedZ;
        }
    }
    if (GoodNodes(point) < 3) {
        const CNodeAddress closest = NearestCarNode(point, 400.0f);
        if (Loaded(closest)) {
            const CVector to = ThePaths.GetPathNode(closest)->GetNodeCoors();
            std::snprintf(line, sizeof(line), "point of attack (%.1f, %.1f, %.1f) -> car node (%.1f, %.1f, %.1f)",
                          point.x, point.y, point.z, to.x, to.y, to.z);
            gLast = line;
            point = to;
            ++gMoved;
        }
    }
    if (GoodNodes(point) < 3) {
        if (gHeld++ == 0) {
            std::snprintf(line, sizeof(line), "point of attack (%.1f, %.1f, %.1f): fewer than three car nodes; group not made",
                          point.x, point.y, point.z);
            gLast = line;
        }
        return false;
    }
    return stock(unused);
}

std::string Label(const CZone* zone) {
    if (zone == nullptr) {
        return "none";
    }
    char label[9] = {};
    std::memcpy(label, zone->m_szLabel, 8);
    return label;
}

}  // namespace

namespace saearth_gangwars {

// Points the exe's call at the guard. Returns the log line.
std::string Install() {
    unsigned char* site = reinterpret_cast<unsigned char*>(kCallSite);
    if (site[0] != 0xE8 || RelTarget(site) != kCreateDefendingGroup) {
        char line[120];
        std::snprintf(line, sizeof(line),
                      "gang wars: the call at 0x%X is not the exe's own (e8 to 0x%X); stock code kept",
                      kCallSite, site[0] == 0xE8 ? RelTarget(site) : 0u);
        return line;
    }
    const unsigned target = reinterpret_cast<unsigned>(&GuardedDefendingGroup);
    const unsigned rel = target - (kCallSite + 5u);
    DWORD old = 0;
    if (!VirtualProtect(site, 5, PAGE_EXECUTE_READWRITE, &old)) {
        return "gang wars: VirtualProtect failed; stock code kept";
    }
    std::memcpy(site + 1, &rel, 4);
    VirtualProtect(site, 5, old, &old);
    FlushInstructionCache(GetCurrentProcess(), site, 5);
    gInstalled = true;
    return "gang wars: an enemy attack's defending group waits for car nodes at its point "
           "(the point is put on the ground first; docs/spikes/69)";
}

// Test only: the guard on or off (it stays installed).
void SetOn(bool on) {
    gOn = on;
}

std::string Status() {
    char line[400];
    std::snprintf(line, sizeof(line),
                  "guard installed=%d on=%d calls=%u ground=%u moved=%u held=%u last=[%s]",
                  gInstalled ? 1 : 0, gOn ? 1 : 0, gChecked, gFixedZ, gMoved, gHeld, gLast.c_str());
    return line;
}

// Test only: the war's state, the zone at a point and its gang strengths, and the name
// the next save would get (CStats::LastMissionPassedName).
std::string State(float x, float y) {
    CVector at(x, y, 0.0f);
    CZone* zone = nullptr;
    CZoneInfo* info = CTheZones::GetZoneInfo(&at, &zone);
    std::string gangs;
    if (info != nullptr) {
        for (int g = 0; g < 10; ++g) {
            char one[8];
            std::snprintf(one, sizeof(one), "%s%u", g ? "," : "",
                          static_cast<unsigned>(static_cast<unsigned char>(info->m_nGangDensity[g])));
            gangs += one;
        }
    }
    char last[9] = {};
    std::memcpy(last, CStats::LastMissionPassedName, 8);
    const CVector& p = CGangWars::PointOfAttack;
    char line[700];
    std::snprintf(
        line, sizeof(line),
        "zone=%s gangs=[%s] wars=%d state=%d state2=%d provocation=%.2f training=%d "
        "training_zone=%d specific=%d on_mission_kills=%d gang1=%d fight_over=%s "
        "point_of_attack=(%.1f, %.1f, %.1f) fight_timer=%d next_attack_ms=%.0f last_passed=%s; %s",
        Label(zone).c_str(), gangs.c_str(), CGangWars::bGangWarsActive ? 1 : 0,
        static_cast<int>(CGangWars::State), static_cast<int>(CGangWars::State2), CGangWars::Provocation,
        CGangWars::bTrainingMission ? 1 : 0, CGangWars::ZoneInfoForTraining, CGangWars::NumSpecificZones,
        CGangWars::bCanTriggerGangWarWhenOnAMission ? 1 : 0, CGangWars::Gang1,
        Label(CGangWars::pZoneToFightOver).c_str(), p.x, p.y, p.z, CGangWars::FightTimer,
        CGangWars::TimeTillNextAttack, last, Status().c_str());
    return line;
}

// Test only: what the defending group's three node questions answer at (x, y), at the
// stock height 10 and on the ground there.
std::string Nodes(float x, float y) {
    std::string out;
    bool found = false;
    CEntity* surface = nullptr;
    const float ground = CWorld::FindGroundZFor3DCoord(x, y, 1000.0f, &found, &surface);
    const float heights[2] = {kStockAttackZ, found ? ground : kStockAttackZ};
    for (int h = 0; h < 2; ++h) {
        const CVector at(x, y, heights[h]);
        char one[160];
        std::snprintf(one, sizeof(one), "%s z=%.1f:", h ? " ground" : "stock", heights[h]);
        out += one;
        for (int n = 0; n < 3; ++n) {
            const CNodeAddress a = NthCarNode(at, 100.0f, n);
            if (Loaded(a)) {
                const CVector c = ThePaths.GetPathNode(a)->GetNodeCoors();
                std::snprintf(one, sizeof(one), " [%d area=%u node=%u (%.1f, %.1f, %.1f)]", n, a.Region,
                              a.Index, c.x, c.y, c.z);
            } else {
                std::snprintf(one, sizeof(one), " [%d area=%u node=%u NOT A LOADED NODE]", n, a.Region,
                              a.Index);
            }
            out += one;
        }
        const CNodeAddress first = NearestCarNode(at, 400.0f);
        std::snprintf(one, sizeof(one), " nearest-within-400=%s;", Loaded(first) ? "yes" : "no");
        out += one;
    }
    return out;
}

// Test only: an enemy attack on the zone at (x, y), set up as StartDefensiveGangWar
// leaves it (gta-reversed, as documentation): wars on, the zone to fight over, the point
// of attack at the centre of its box at height 10, Ballas attacking, the war notified.
std::string ForceAttack(float x, float y) {
    CVector at(x, y, 0.0f);
    CZone* zone = nullptr;
    CZoneInfo* info = CTheZones::GetZoneInfo(&at, &zone);
    if (zone == nullptr || info == nullptr) {
        return "no zone there";
    }
    if (!CGangWars::bGangWarsActive) {
        CGangWars::SetGangWarsActive(true);
    }
    CGangWars::pZoneToFightOver = zone;
    CGangWars::pZoneInfoToFightOver = info;
    CGangWars::PointOfAttack = CVector((zone->m_fX1 + zone->m_fX2) / 2.0f, (zone->m_fY1 + zone->m_fY2) / 2.0f,
                                       kStockAttackZ);
    CGangWars::Gang1 = 0;
    CGangWars::Difficulty = 0.0f;
    CGangWars::FightTimer = 240000;
    CGangWars::bPlayerIsCloseby = false;
    CGangWars::State2 = WAR_NOTIFIED;
    char line[160];
    std::snprintf(line, sizeof(line), "attack on %s at (%.1f, %.1f, %.1f)", Label(zone).c_str(),
                  CGangWars::PointOfAttack.x, CGangWars::PointOfAttack.y, CGangWars::PointOfAttack.z);
    return line;
}

// Test only: the next enemy attack now, through the stock path (wars on, the timer to 0).
std::string AttackSoon() {
    if (!CGangWars::bGangWarsActive) {
        CGangWars::SetGangWarsActive(true);
    }
    CGangWars::TimeTillNextAttack = 0.0f;
    return "wars on, next attack timer 0";
}

}  // namespace saearth_gangwars
