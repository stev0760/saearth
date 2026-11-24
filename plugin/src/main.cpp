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

class Runtime {
public:
    Runtime() {
        Log((std::string("plugin loaded, version ") + kVersion).c_str(), true);
        AddVectoredExceptionHandler(1, OnException);
        plugin::Events::initGameEvent += [] { Log("game initialised"); };
    }
} runtime;

}  // namespace
