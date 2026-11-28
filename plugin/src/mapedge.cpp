// The map edge guard: puts the player back inside the playable area of a generated map
// (docs/spikes/34-map-edges-and-water-exits.md). Kept apart from main.cpp; main.cpp only
// calls the two functions at the bottom (namespace saearth_edge).
//
// The boundary is readable state written by the build into saearth-map.ini, [edge]:
// the playable box, margins, the sides left open to the stock ocean, a floor height and
// a few safe places on the roads inside the roadblocks. Nothing here knows a place.
//
// The rule, checked every frame in game:
//   - out: past the box by margin_m (on foot, in a car, a bike or a boat), past an
//     open-sea side by sea_margin_m, past the box by air_margin_m in an aircraft, or
//     below floor_z anywhere (fell through the world);
//   - then the player goes back to the last safe place: the last position at least
//     safe_inset_m inside the box where the player stood on the ground (or a boat sat
//     on the water), with its heading, in the same vehicle; with none yet, the nearest
//     safe place of the ini; with none of those, the map centre's ground;
//   - an aircraft is not put on the ground: it is turned round where it is, brought
//     back inside the box, keeping its height and its speed, nose to the map centre;
//   - a short help message says so, in the game's own tone (our wording).
// Not checked: in an interior (area code not 0), in a train (trains run past the edge
// and come back, docs/spikes/17-railway.md), dead, busted, in a cutscene, while the
// test harness moves the player (the caller passes that), or with a file named
// saearth-noedge beside the exe (edge tests of the harness).

#include <plugin.h>

#include <CCutsceneMgr.h>
#include <CHud.h>
#include <CPlayerPed.h>
#include <CPools.h>
#include <CTimer.h>
#include <CVehicle.h>
#include <CWorld.h>
#include <extensions/ScriptCommands.h>

#include <windows.h>

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace {

enum : int {
    kSetCharCoordinates = 0x00A1,
    kSetCarCoordinates = 0x00AB,
    kSetCharHeading = 0x0173,
    kSetCarHeading = 0x0175,
    kRestoreCameraJumpcut = 0x02EB,
    kSetCameraBehindPlayer = 0x0373,
};

const char kDisableFile[] = "saearth-noedge";
const unsigned kRecordEveryMs = 500;
const unsigned kCooldownMs = 1500;
const float kOnGroundM = 2.5f;
const float kAircraftInsetM = 120.0f;

struct SafePlace {
    float x = 0.0f, y = 0.0f, z = 0.0f, heading = 0.0f;
    bool valid = false;
};

struct Edge {
    bool enabled = false;
    float minX = -3000.0f, minY = -3000.0f, maxX = 3000.0f, maxY = 3000.0f;
    float margin = 25.0f, airMargin = 150.0f, seaMargin = 1500.0f;
    float safeInset = 60.0f, floorZ = -100.0f;
    bool sea[4] = {false, false, false, false};  // south, east, north, west
    std::vector<SafePlace> places;
    SafePlace lastLand;
    SafePlace lastBoat;
    unsigned nextRecord = 0;
    unsigned quietUntil = 0;
    unsigned count = 0;
} gEdge;

float ReadFloat(const std::string& ini, const char* key, float fallback) {
    char text[64] = {};
    GetPrivateProfileStringA("edge", key, "", text, sizeof(text), ini.c_str());
    if (text[0] == '\0') {
        return fallback;
    }
    char* end = nullptr;
    const float v = std::strtof(text, &end);
    return (end != text && std::isfinite(v)) ? v : fallback;
}

bool IsSide(const char* list, const char* side) {
    const std::size_t n = std::strlen(side);
    for (const char* p = list; *p;) {
        if (std::strncmp(p, side, n) == 0 && (p[n] == ',' || p[n] == '\0' || p[n] == ' ')) {
            return true;
        }
        p = std::strchr(p, ',');
        if (p == nullptr) {
            break;
        }
        ++p;
    }
    return false;
}

const char* const kMessages[] = {
    "Nothing out there but paperwork. Back you go.",
    "The rest of the world is closed for repairs.",
    "This is as far as the map goes. It is not getting any bigger.",
};
const char kAirMessage[] = "Air traffic control says no. Turning you round.";

// How far outside the allowed area a point is (0 or less: inside), for a margin per side.
float Outside(float x, float y, float margin, float seaMargin) {
    const float m[4] = {gEdge.sea[0] ? seaMargin : margin, gEdge.sea[1] ? seaMargin : margin,
                        gEdge.sea[2] ? seaMargin : margin, gEdge.sea[3] ? seaMargin : margin};
    float out = -1e9f;
    out = std::fmax(out, (gEdge.minY - m[0]) - y);  // south
    out = std::fmax(out, x - (gEdge.maxX + m[1]));  // east
    out = std::fmax(out, y - (gEdge.maxY + m[2]));  // north
    out = std::fmax(out, (gEdge.minX - m[3]) - x);  // west
    return out;
}

bool InsideSafe(float x, float y) {
    return x > gEdge.minX + gEdge.safeInset && x < gEdge.maxX - gEdge.safeInset &&
           y > gEdge.minY + gEdge.safeInset && y < gEdge.maxY - gEdge.safeInset;
}

float GroundBelow(float x, float y, float z, bool& found) {
    found = false;
    CEntity* surface = nullptr;
    return CWorld::FindGroundZFor3DCoord(x, y, z + 2.0f, &found, &surface);
}

float HeadingDeg(CPlaceable* p) {
    return p->GetHeading() * 57.2957795f;
}

void Place(CPlayerPed* ped, CVehicle* vehicle, const SafePlace& at) {
    if (vehicle != nullptr) {
        const int handle = CPools::GetVehicleRef(vehicle);
        plugin::Command<kSetCarCoordinates>(handle, at.x, at.y, at.z);
        plugin::Command<kSetCarHeading>(handle, at.heading);
        vehicle->m_vecMoveSpeed = CVector(0.0f, 0.0f, 0.0f);
        vehicle->m_vecTurnSpeed = CVector(0.0f, 0.0f, 0.0f);
    } else {
        const int handle = CPools::GetPedRef(ped);
        plugin::Command<kSetCharCoordinates>(handle, at.x, at.y, at.z);
        plugin::Command<kSetCharHeading>(handle, at.heading);
    }
    plugin::Command<kRestoreCameraJumpcut>();
    plugin::Command<kSetCameraBehindPlayer>();
}

SafePlace Fallback(float x, float y) {
    SafePlace best;
    float bestD = 1e30f;
    for (const SafePlace& p : gEdge.places) {
        const float d = (p.x - x) * (p.x - x) + (p.y - y) * (p.y - y);
        if (d < bestD) {
            bestD = d;
            best = p;
        }
    }
    if (!best.valid) {
        best.x = (gEdge.minX + gEdge.maxX) / 2.0f;
        best.y = (gEdge.minY + gEdge.maxY) / 2.0f;
        bool found = false;
        const float g = GroundBelow(best.x, best.y, 1500.0f, found);
        best.z = (found ? g : 300.0f) + 1.0f;
        best.valid = true;
    }
    return best;
}

std::string TurnAircraftRound(CVehicle* vehicle, float x, float y, float z) {
    const float cx = (gEdge.minX + gEdge.maxX) / 2.0f;
    const float cy = (gEdge.minY + gEdge.maxY) / 2.0f;
    const float nx = std::fmin(std::fmax(x, gEdge.minX + kAircraftInsetM), gEdge.maxX - kAircraftInsetM);
    const float ny = std::fmin(std::fmax(y, gEdge.minY + kAircraftInsetM), gEdge.maxY - kAircraftInsetM);
    float dx = cx - nx, dy = cy - ny;
    const float len = std::sqrt(dx * dx + dy * dy);
    if (len > 1.0f) {
        dx /= len;
        dy /= len;
    } else {
        dx = 0.0f;
        dy = 1.0f;
    }
    const CVector speed = vehicle->m_vecMoveSpeed;
    const float flat = std::sqrt(speed.x * speed.x + speed.y * speed.y);
    const int handle = CPools::GetVehicleRef(vehicle);
    plugin::Command<kSetCarCoordinates>(handle, nx, ny, z);
    // Heading 0 is north; the nose points along (-sin h, cos h).
    const float heading = std::atan2(-dx, dy) * 57.2957795f;
    plugin::Command<kSetCarHeading>(handle, heading);
    vehicle->m_vecMoveSpeed = CVector(dx * flat, dy * flat, speed.z);
    vehicle->m_vecTurnSpeed = CVector(0.0f, 0.0f, 0.0f);
    char line[200];
    std::snprintf(line, sizeof(line),
                  "edge: aircraft at (%.0f, %.0f, %.0f) turned round to (%.0f, %.0f), heading %.0f",
                  x, y, z, nx, ny, heading);
    return line;
}

}  // namespace

namespace saearth_edge {

// At plugin load: read [edge]. Returns the log line.
std::string Load(const std::string& iniPath, const std::string& gameFolder) {
    gEdge = Edge();
    if (GetFileAttributesA((gameFolder + kDisableFile).c_str()) != INVALID_FILE_ATTRIBUTES) {
        return "edge: off (saearth-noedge beside the exe)";
    }
    if (GetPrivateProfileIntA("edge", "enabled", 0, iniPath.c_str()) == 0) {
        return "edge: off (no [edge] in the map settings)";
    }
    gEdge.minX = ReadFloat(iniPath, "min_x", gEdge.minX);
    gEdge.minY = ReadFloat(iniPath, "min_y", gEdge.minY);
    gEdge.maxX = ReadFloat(iniPath, "max_x", gEdge.maxX);
    gEdge.maxY = ReadFloat(iniPath, "max_y", gEdge.maxY);
    gEdge.margin = std::fmax(ReadFloat(iniPath, "margin_m", gEdge.margin), 0.0f);
    gEdge.airMargin = std::fmax(ReadFloat(iniPath, "air_margin_m", gEdge.airMargin), 0.0f);
    gEdge.seaMargin = std::fmax(ReadFloat(iniPath, "sea_margin_m", gEdge.seaMargin), 0.0f);
    gEdge.safeInset = std::fmax(ReadFloat(iniPath, "safe_inset_m", gEdge.safeInset), 0.0f);
    gEdge.floorZ = ReadFloat(iniPath, "floor_z", gEdge.floorZ);
    if (!(gEdge.minX < gEdge.maxX && gEdge.minY < gEdge.maxY)) {
        return "edge: off (bad box in [edge])";
    }
    char sides[64] = {};
    GetPrivateProfileStringA("edge", "sea_sides", "", sides, sizeof(sides), iniPath.c_str());
    const char* names[4] = {"south", "east", "north", "west"};
    for (int k = 0; k < 4; ++k) {
        gEdge.sea[k] = IsSide(sides, names[k]);
    }
    const int count = GetPrivateProfileIntA("edge", "safe_count", 0, iniPath.c_str());
    for (int k = 1; k <= count && k <= 64; ++k) {
        char key[16];
        char text[96] = {};
        std::snprintf(key, sizeof(key), "safe%d", k);
        GetPrivateProfileStringA("edge", key, "", text, sizeof(text), iniPath.c_str());
        float v[4] = {};
        const char* q = text;
        int got = 0;
        for (; got < 4; ++got) {
            char* end = nullptr;
            v[got] = std::strtof(q, &end);
            if (end == q || !std::isfinite(v[got])) {
                break;
            }
            q = (*end == ',') ? end + 1 : end;
        }
        if (got == 4) {
            SafePlace p;
            p.x = v[0];
            p.y = v[1];
            p.z = v[2];
            p.heading = v[3];
            p.valid = true;
            gEdge.places.push_back(p);
        }
    }
    gEdge.enabled = true;
    char line[300];
    std::snprintf(line, sizeof(line),
                  "edge: box (%.0f, %.0f)..(%.0f, %.0f), margin %.0f, aircraft %.0f, sea %.0f on "
                  "[%s], floor z %.1f, %u safe places",
                  gEdge.minX, gEdge.minY, gEdge.maxX, gEdge.maxY, gEdge.margin, gEdge.airMargin,
                  gEdge.seaMargin, sides, gEdge.floorZ, static_cast<unsigned>(gEdge.places.size()));
    return line;
}

// Every game frame. ``harnessBusy``: the test harness is moving the player. Returns a
// log line when the player was put back, else an empty string.
std::string Process(bool harnessBusy) {
    if (!gEdge.enabled || harnessBusy || CCutsceneMgr::ms_running) {
        return std::string();
    }
    CPlayerPed* ped = FindPlayerPed();
    if (ped == nullptr || ped->m_fHealth <= 0.0f || ped->m_nAreaCode != 0 ||
        CWorld::Players[0].m_nPlayerState != PLAYERSTATE_PLAYING) {
        return std::string();
    }
    CVehicle* vehicle = ped->bInVehicle ? ped->m_pVehicle : nullptr;
    if (vehicle != nullptr && vehicle->m_nVehicleSubClass == VEHICLE_TRAIN) {
        return std::string();
    }
    const unsigned now = CTimer::m_snTimeInMilliseconds;
    const bool aircraft = vehicle != nullptr && (vehicle->m_nVehicleSubClass == VEHICLE_PLANE ||
                                                 vehicle->m_nVehicleSubClass == VEHICLE_HELI);
    const bool boat = vehicle != nullptr && vehicle->m_nVehicleSubClass == VEHICLE_BOAT;
    const CVector pos = vehicle != nullptr ? vehicle->GetPosition() : ped->GetPosition();

    // Remember where the player last stood (or floated) safely inside.
    if (now >= gEdge.nextRecord && !aircraft && InsideSafe(pos.x, pos.y) && pos.z > gEdge.floorZ) {
        gEdge.nextRecord = now + kRecordEveryMs;
        SafePlace here;
        here.x = pos.x;
        here.y = pos.y;
        here.z = pos.z + 0.5f;
        here.heading = vehicle != nullptr ? HeadingDeg(vehicle) : HeadingDeg(ped);
        here.valid = true;
        if (boat) {
            if (vehicle->bTouchingWater) {
                gEdge.lastBoat = here;
            }
        } else {
            bool found = false;
            const float g = GroundBelow(pos.x, pos.y, pos.z, found);
            const bool standing = vehicle != nullptr ? (found && pos.z - g < kOnGroundM)
                                                     : ped->bIsStanding;
            if (standing && !ped->bSubmergedInWater) {
                gEdge.lastLand = here;
            }
        }
    }
    if (now < gEdge.quietUntil) {
        return std::string();
    }
    const bool fell = pos.z < gEdge.floorZ;
    const float out = Outside(pos.x, pos.y, aircraft ? gEdge.airMargin : gEdge.margin,
                              aircraft ? gEdge.airMargin : gEdge.seaMargin);
    if (!fell && out <= 0.0f) {
        return std::string();
    }
    gEdge.quietUntil = now + kCooldownMs;
    ++gEdge.count;
    std::string line;
    if (aircraft && !fell) {
        line = TurnAircraftRound(vehicle, pos.x, pos.y, pos.z);
        CHud::SetHelpMessage(kAirMessage, true, false, false);
        return line;
    }
    SafePlace to = (boat && gEdge.lastBoat.valid) ? gEdge.lastBoat : gEdge.lastLand;
    const char* from = (boat && gEdge.lastBoat.valid) ? "last boat place" : "last safe place";
    if (!to.valid) {
        to = Fallback(pos.x, pos.y);
        from = "nearest safe place";
    }
    Place(ped, vehicle, to);
    CHud::SetHelpMessage(kMessages[(gEdge.count - 1) % (sizeof(kMessages) / sizeof(kMessages[0]))],
                         true, false, false);
    char text[260];
    std::snprintf(text, sizeof(text),
                  "edge: %s at (%.1f, %.1f, %.1f)%s put back at the %s (%.1f, %.1f, %.1f) "
                  "heading %.0f%s",
                  fell ? "fell below the floor" : "out of bounds", pos.x, pos.y, pos.z,
                  vehicle != nullptr ? " in a vehicle" : " on foot", from, to.x, to.y, to.z,
                  to.heading, vehicle != nullptr ? ", with the vehicle" : "");
    return text;
}

}  // namespace saearth_edge
