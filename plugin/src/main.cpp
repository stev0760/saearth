// sa-earth runtime plugin (stub).
//
// Loaded into the game by an ASI loader. For now it only proves the toolchain: it
// writes a log line when it is loaded and another when the game has initialised.
// Later it will read a map's runtime JSON (backdrop, boundary rules, mission deck).

#include <plugin.h>

#include <windows.h>

#include <cstdio>
#include <string>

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

class Runtime {
public:
    Runtime() {
        Log((std::string("plugin loaded, version ") + kVersion).c_str(), true);
        plugin::Events::initGameEvent += [] { Log("game initialised"); };
    }
} runtime;

}  // namespace
