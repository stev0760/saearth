// Test mode with no audio device: a silent stand-in for DirectSound (docs/spikes/117).
//
// A disconnected remote desktop session has no audio device. The 1.0 US exe then stops
// at start-up: psInitialize calls CheckDirectSound (0x745840), which calls
// DirectSoundCreate8 (dsound.dll ordinal 11, a delay-loaded import: the call at 0x74585A
// goes to the thunk at 0x81803B, jmp [0x8E3ECC]); when that fails it shows "cannot find
// Audio card installed" and the game quits. Past that, CAEAudioHardware::Initialise
// (0x4D9930) creates its device with EAXDirectSoundCreate8 from eax.dll (import slot
// 0x85801C, called at 0x4D99F0); failing that, CAudioEngine::Initialise and
// CGame::InitialiseEssentialsAfterRW fail and the game quits (gta-reversed as
// documentation; addresses read from the 1.0 US exe).
//
// In test mode only, the plugin points those two import slots at its own functions.
// Each calls the real one first and returns its device whenever there is one, so a test
// on a machine with sound runs exactly as before. Only when the real call fails does it
// hand the game this file's silent device. The device keeps the semantics the game's
// audio code relies on: buffers hold their data, a playing buffer's play cursor moves
// with real time at the buffer's frequency (wrapping when looped, stopping at the end
// when not), and status, volume, pan and frequency read back what was set. The game's
// streaming thread, fades, speech and mission audio therefore run their normal course
// in silence. Effects (SetFX, the EQ), EAX property sets and hardware 3D mixing are
// reported missing, which the game already handles (it falls back to 48 software
// channels and no bass EQ). No game bytes are kept here, only addresses.

#include <windows.h>

#include <initguid.h>
#include <mmsystem.h>
#include <dsound.h>

#include <atomic>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace {

const unsigned kDsoundSlot = 0x8E3ECC;  // delay-load slot of DSOUND.dll ordinal 11
const unsigned kDsoundThunk = 0x81803B; // jmp [0x8E3ECC]
const unsigned kDsoundStub = 0x818020;  // the slot's value before the first call (mov eax, 0x8E3ECC; to the delay-load helper)
const unsigned kCheckCall = 0x74585A;   // CheckDirectSound: call 0x81803B
const unsigned kEaxSlot = 0x85801C;     // import slot of EAX.DLL ordinal 6
const unsigned kEaxCall = 0x4D99F0;     // CAEAudioHardware::Initialise: call [0x85801C]

std::atomic<int> gDevicesMade{0};
std::atomic<int> gBuffersMade{0};
std::atomic<int> gRealDevices{0};
CRITICAL_SECTION gLock;

typedef HRESULT(WINAPI* CreateFn)(LPCGUID, LPDIRECTSOUND8*, LPUNKNOWN);
CreateFn gRealEax = nullptr;

struct Locked {
    Locked() { EnterCriticalSection(&gLock); }
    ~Locked() { LeaveCriticalSection(&gLock); }
};

double Now() {
    static LARGE_INTEGER frequency = [] {
        LARGE_INTEGER f;
        QueryPerformanceFrequency(&f);
        return f;
    }();
    LARGE_INTEGER count;
    QueryPerformanceCounter(&count);
    return static_cast<double>(count.QuadPart) / static_cast<double>(frequency.QuadPart);
}

bool IsUnknown(REFIID riid) { return IsEqualGUID(riid, IID_IUnknown) != 0; }

class NullBuffer;

// The 3D side of a buffer: every setting is kept and read back; it shares the
// buffer's reference count, as DirectSound's own interfaces on one buffer do.
class Null3DBuffer final : public IDirectSound3DBuffer {
public:
    explicit Null3DBuffer(NullBuffer* owner) : owner_(owner) {}
    STDMETHOD(QueryInterface)(REFIID riid, LPVOID* out) override;
    STDMETHOD_(ULONG, AddRef)() override;
    STDMETHOD_(ULONG, Release)() override;
    STDMETHOD(GetAllParameters)(LPDS3DBUFFER p) override {
        if (!p) return DSERR_INVALIDPARAM;
        *p = params_;
        p->dwSize = sizeof(DS3DBUFFER);
        return DS_OK;
    }
    STDMETHOD(GetConeAngles)(LPDWORD in, LPDWORD out) override {
        if (in) *in = params_.dwInsideConeAngle;
        if (out) *out = params_.dwOutsideConeAngle;
        return DS_OK;
    }
    STDMETHOD(GetConeOrientation)(D3DVECTOR* v) override {
        if (v) *v = params_.vConeOrientation;
        return DS_OK;
    }
    STDMETHOD(GetConeOutsideVolume)(LPLONG v) override {
        if (v) *v = params_.lConeOutsideVolume;
        return DS_OK;
    }
    STDMETHOD(GetMaxDistance)(D3DVALUE* v) override {
        if (v) *v = params_.flMaxDistance;
        return DS_OK;
    }
    STDMETHOD(GetMinDistance)(D3DVALUE* v) override {
        if (v) *v = params_.flMinDistance;
        return DS_OK;
    }
    STDMETHOD(GetMode)(LPDWORD v) override {
        if (v) *v = params_.dwMode;
        return DS_OK;
    }
    STDMETHOD(GetPosition)(D3DVECTOR* v) override {
        if (v) *v = params_.vPosition;
        return DS_OK;
    }
    STDMETHOD(GetVelocity)(D3DVECTOR* v) override {
        if (v) *v = params_.vVelocity;
        return DS_OK;
    }
    STDMETHOD(SetAllParameters)(LPCDS3DBUFFER p, DWORD) override {
        if (!p) return DSERR_INVALIDPARAM;
        params_ = *p;
        return DS_OK;
    }
    STDMETHOD(SetConeAngles)(DWORD in, DWORD out, DWORD) override {
        params_.dwInsideConeAngle = in;
        params_.dwOutsideConeAngle = out;
        return DS_OK;
    }
    STDMETHOD(SetConeOrientation)(D3DVALUE x, D3DVALUE y, D3DVALUE z, DWORD) override {
        params_.vConeOrientation = {x, y, z};
        return DS_OK;
    }
    STDMETHOD(SetConeOutsideVolume)(LONG v, DWORD) override {
        params_.lConeOutsideVolume = v;
        return DS_OK;
    }
    STDMETHOD(SetMaxDistance)(D3DVALUE v, DWORD) override {
        params_.flMaxDistance = v;
        return DS_OK;
    }
    STDMETHOD(SetMinDistance)(D3DVALUE v, DWORD) override {
        params_.flMinDistance = v;
        return DS_OK;
    }
    STDMETHOD(SetMode)(DWORD v, DWORD) override {
        params_.dwMode = v;
        return DS_OK;
    }
    STDMETHOD(SetPosition)(D3DVALUE x, D3DVALUE y, D3DVALUE z, DWORD) override {
        params_.vPosition = {x, y, z};
        return DS_OK;
    }
    STDMETHOD(SetVelocity)(D3DVALUE x, D3DVALUE y, D3DVALUE z, DWORD) override {
        params_.vVelocity = {x, y, z};
        return DS_OK;
    }

private:
    NullBuffer* owner_;
    DS3DBUFFER params_ = {sizeof(DS3DBUFFER), {0, 0, 0}, {0, 0, 0}, 360, 360, {0, 0, 1},
                          0,                  1.0f,      1e9f,      DS3DMODE_NORMAL};
};

// The listener, on the primary buffer: kept and read back, nothing heard.
class NullListener final : public IDirectSound3DListener {
public:
    STDMETHOD(QueryInterface)(REFIID riid, LPVOID* out) override {
        if (!out) return E_POINTER;
        if (IsUnknown(riid) || IsEqualGUID(riid, IID_IDirectSound3DListener)) {
            *out = this;
            AddRef();
            return S_OK;
        }
        *out = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHOD_(ULONG, AddRef)() override { return ++refs_; }
    STDMETHOD_(ULONG, Release)() override {
        const ULONG left = --refs_;
        if (left == 0) delete this;
        return left;
    }
    STDMETHOD(GetAllParameters)(LPDS3DLISTENER p) override {
        if (!p) return DSERR_INVALIDPARAM;
        *p = params_;
        p->dwSize = sizeof(DS3DLISTENER);
        return DS_OK;
    }
    STDMETHOD(GetDistanceFactor)(D3DVALUE* v) override {
        if (v) *v = params_.flDistanceFactor;
        return DS_OK;
    }
    STDMETHOD(GetDopplerFactor)(D3DVALUE* v) override {
        if (v) *v = params_.flDopplerFactor;
        return DS_OK;
    }
    STDMETHOD(GetOrientation)(D3DVECTOR* front, D3DVECTOR* top) override {
        if (front) *front = params_.vOrientFront;
        if (top) *top = params_.vOrientTop;
        return DS_OK;
    }
    STDMETHOD(GetPosition)(D3DVECTOR* v) override {
        if (v) *v = params_.vPosition;
        return DS_OK;
    }
    STDMETHOD(GetRolloffFactor)(D3DVALUE* v) override {
        if (v) *v = params_.flRolloffFactor;
        return DS_OK;
    }
    STDMETHOD(GetVelocity)(D3DVECTOR* v) override {
        if (v) *v = params_.vVelocity;
        return DS_OK;
    }
    STDMETHOD(SetAllParameters)(LPCDS3DLISTENER p, DWORD) override {
        if (!p) return DSERR_INVALIDPARAM;
        params_ = *p;
        return DS_OK;
    }
    STDMETHOD(SetDistanceFactor)(D3DVALUE v, DWORD) override {
        params_.flDistanceFactor = v;
        return DS_OK;
    }
    STDMETHOD(SetDopplerFactor)(D3DVALUE v, DWORD) override {
        params_.flDopplerFactor = v;
        return DS_OK;
    }
    STDMETHOD(SetOrientation)(D3DVALUE fx, D3DVALUE fy, D3DVALUE fz, D3DVALUE tx, D3DVALUE ty,
                              D3DVALUE tz, DWORD) override {
        params_.vOrientFront = {fx, fy, fz};
        params_.vOrientTop = {tx, ty, tz};
        return DS_OK;
    }
    STDMETHOD(SetPosition)(D3DVALUE x, D3DVALUE y, D3DVALUE z, DWORD) override {
        params_.vPosition = {x, y, z};
        return DS_OK;
    }
    STDMETHOD(SetRolloffFactor)(D3DVALUE v, DWORD) override {
        params_.flRolloffFactor = v;
        return DS_OK;
    }
    STDMETHOD(SetVelocity)(D3DVALUE x, D3DVALUE y, D3DVALUE z, DWORD) override {
        params_.vVelocity = {x, y, z};
        return DS_OK;
    }
    STDMETHOD(CommitDeferredSettings)() override { return DS_OK; }

private:
    std::atomic<ULONG> refs_{1};
    DS3DLISTENER params_ = {sizeof(DS3DLISTENER), {0, 0, 0}, {0, 0, 0}, {0, 0, 1},
                            {0, 1, 0},            1.0f,      1.0f,      1.0f};
};

class NullBuffer final : public IDirectSoundBuffer8 {
public:
    NullBuffer(const DSBUFFERDESC& desc) : flags_(desc.dwFlags), threeD_(this) {
        primary_ = (desc.dwFlags & DSBCAPS_PRIMARYBUFFER) != 0;
        if (desc.lpwfxFormat) {
            format_ = *desc.lpwfxFormat;
            format_.cbSize = 0;
        } else {
            format_ = {WAVE_FORMAT_PCM, 2, 22050, 88200, 4, 16, 0};
        }
        if (format_.nBlockAlign == 0) format_.nBlockAlign = 1;
        frequency_ = format_.nSamplesPerSec;
        data_.assign(primary_ ? 4096 : desc.dwBufferBytes, 0);
        ++gBuffersMade;
    }

    // IUnknown
    STDMETHOD(QueryInterface)(REFIID riid, LPVOID* out) override {
        if (!out) return E_POINTER;
        if (IsUnknown(riid) || IsEqualGUID(riid, IID_IDirectSoundBuffer) ||
            IsEqualGUID(riid, IID_IDirectSoundBuffer8)) {
            *out = static_cast<IDirectSoundBuffer8*>(this);
            AddRef();
            return S_OK;
        }
        if (IsEqualGUID(riid, IID_IDirectSound3DBuffer) && (flags_ & DSBCAPS_CTRL3D) &&
            !primary_) {
            *out = &threeD_;
            AddRef();
            return S_OK;
        }
        if (IsEqualGUID(riid, IID_IDirectSound3DListener) && primary_) {
            *out = new NullListener();
            return S_OK;
        }
        *out = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHOD_(ULONG, AddRef)() override { return ++refs_; }
    STDMETHOD_(ULONG, Release)() override {
        const ULONG left = --refs_;
        if (left == 0) delete this;
        return left;
    }

    // IDirectSoundBuffer
    STDMETHOD(GetCaps)(LPDSBCAPS caps) override {
        if (!caps || caps->dwSize < sizeof(DSBCAPS)) return DSERR_INVALIDPARAM;
        caps->dwFlags = flags_ | DSBCAPS_LOCSOFTWARE;
        caps->dwBufferBytes = static_cast<DWORD>(data_.size());
        caps->dwUnlockTransferRate = 0;
        caps->dwPlayCpuOverhead = 0;
        return DS_OK;
    }
    STDMETHOD(GetCurrentPosition)(LPDWORD play, LPDWORD write) override {
        Locked lock;
        Update();
        const DWORD size = static_cast<DWORD>(data_.size());
        if (play) *play = position_;
        if (write) {
            // DirectSound's write cursor runs about 10 ms ahead of the play cursor.
            DWORD ahead = playing_ ? (frequency_ * format_.nBlockAlign / 100) : 0;
            ahead -= ahead % format_.nBlockAlign;
            *write = size ? (position_ + ahead) % size : 0;
        }
        return DS_OK;
    }
    STDMETHOD(GetFormat)(LPWAVEFORMATEX format, DWORD size, LPDWORD written) override {
        if (written) *written = sizeof(WAVEFORMATEX);
        if (format) {
            if (size < sizeof(WAVEFORMATEX)) return DSERR_INVALIDPARAM;
            *format = format_;
        }
        return DS_OK;
    }
    STDMETHOD(GetVolume)(LPLONG volume) override {
        if (!volume) return DSERR_INVALIDPARAM;
        *volume = volume_;
        return DS_OK;
    }
    STDMETHOD(GetPan)(LPLONG pan) override {
        if (!pan) return DSERR_INVALIDPARAM;
        *pan = pan_;
        return DS_OK;
    }
    STDMETHOD(GetFrequency)(LPDWORD frequency) override {
        if (!frequency) return DSERR_INVALIDPARAM;
        *frequency = frequency_;
        return DS_OK;
    }
    STDMETHOD(GetStatus)(LPDWORD status) override {
        if (!status) return DSERR_INVALIDPARAM;
        Locked lock;
        Update();
        *status = playing_ ? (DSBSTATUS_PLAYING | (looping_ ? DSBSTATUS_LOOPING : 0)) : 0;
        return DS_OK;
    }
    STDMETHOD(Initialize)(LPDIRECTSOUND, LPCDSBUFFERDESC) override { return DSERR_ALREADYINITIALIZED; }
    STDMETHOD(Lock)(DWORD offset, DWORD bytes, LPVOID* p1, LPDWORD n1, LPVOID* p2, LPDWORD n2,
                    DWORD flags) override {
        if (!p1 || !n1) return DSERR_INVALIDPARAM;
        Locked lock;
        const DWORD size = static_cast<DWORD>(data_.size());
        if (size == 0) return DSERR_INVALIDPARAM;
        if (flags & DSBLOCK_FROMWRITECURSOR) {
            DWORD write = 0;
            Update();
            DWORD ahead = playing_ ? (frequency_ * format_.nBlockAlign / 100) : 0;
            ahead -= ahead % format_.nBlockAlign;
            write = (position_ + ahead) % size;
            offset = write;
        }
        if (flags & DSBLOCK_ENTIREBUFFER) bytes = size;
        if (offset >= size || bytes > size) return DSERR_INVALIDPARAM;
        const DWORD first = (offset + bytes <= size) ? bytes : size - offset;
        *p1 = data_.data() + offset;
        *n1 = first;
        if (p2) *p2 = (bytes > first) ? data_.data() : nullptr;
        if (n2) *n2 = bytes - first;
        return DS_OK;
    }
    STDMETHOD(Play)(DWORD, DWORD, DWORD flags) override {
        Locked lock;
        Update();
        looping_ = (flags & DSBPLAY_LOOPING) != 0 || primary_;
        if (!playing_) {
            playing_ = true;
            start_ = Now();
            startPosition_ = position_;
        }
        return DS_OK;
    }
    STDMETHOD(SetCurrentPosition)(DWORD position) override {
        Locked lock;
        const DWORD size = static_cast<DWORD>(data_.size());
        if (size == 0) return DS_OK;
        position %= size;
        position -= position % format_.nBlockAlign;
        position_ = position;
        start_ = Now();
        startPosition_ = position_;
        return DS_OK;
    }
    STDMETHOD(SetFormat)(LPCWAVEFORMATEX format) override {
        if (!format) return DSERR_INVALIDPARAM;
        if (!primary_) return DSERR_INVALIDCALL;
        format_ = *format;
        format_.cbSize = 0;
        if (format_.nBlockAlign == 0) format_.nBlockAlign = 1;
        frequency_ = format_.nSamplesPerSec;
        return DS_OK;
    }
    STDMETHOD(SetVolume)(LONG volume) override {
        if (volume < DSBVOLUME_MIN || volume > DSBVOLUME_MAX) return DSERR_INVALIDPARAM;
        volume_ = volume;
        return DS_OK;
    }
    STDMETHOD(SetPan)(LONG pan) override {
        if (pan < DSBPAN_LEFT || pan > DSBPAN_RIGHT) return DSERR_INVALIDPARAM;
        pan_ = pan;
        return DS_OK;
    }
    STDMETHOD(SetFrequency)(DWORD frequency) override {
        Locked lock;
        Update();
        start_ = Now();
        startPosition_ = position_;
        if (frequency == DSBFREQUENCY_ORIGINAL) frequency = format_.nSamplesPerSec;
        if (frequency < DSBFREQUENCY_MIN) frequency = DSBFREQUENCY_MIN;
        if (frequency > 200000) frequency = 200000;
        frequency_ = frequency;
        return DS_OK;
    }
    STDMETHOD(Stop)() override {
        Locked lock;
        Update();
        playing_ = false;
        return DS_OK;
    }
    STDMETHOD(Unlock)(LPVOID, DWORD, LPVOID, DWORD) override { return DS_OK; }
    STDMETHOD(Restore)() override { return DS_OK; }

    // IDirectSoundBuffer8: no effects on this device.
    STDMETHOD(SetFX)(DWORD count, LPDSEFFECTDESC, LPDWORD results) override {
        if (count == 0) return DS_OK;
        if (results) {
            for (DWORD i = 0; i < count; ++i) results[i] = DSFXR_UNKNOWN;
        }
        return DSERR_CONTROLUNAVAIL;
    }
    STDMETHOD(AcquireResources)(DWORD, DWORD count, LPDWORD results) override {
        if (results) {
            for (DWORD i = 0; i < count; ++i) results[i] = DSFXR_UNKNOWN;
        }
        return DS_OK;
    }
    STDMETHOD(GetObjectInPath)(REFGUID, DWORD, REFGUID, LPVOID* out) override {
        if (out) *out = nullptr;
        return DSERR_OBJECTNOTFOUND;
    }

private:
    // Moves the play cursor on by the time since the last start at the current
    // frequency; a buffer played once stops at its end.
    void Update() {
        if (!playing_ || primary_) return;
        const DWORD size = static_cast<DWORD>(data_.size());
        if (size == 0) return;
        const double bytes =
            (Now() - start_) * static_cast<double>(frequency_) * format_.nBlockAlign;
        const unsigned long long moved = static_cast<unsigned long long>(bytes);
        const unsigned long long at = startPosition_ + moved;
        if (looping_) {
            position_ = static_cast<DWORD>(at % size);
        } else if (at >= size) {
            playing_ = false;
            position_ = 0;
        } else {
            position_ = static_cast<DWORD>(at);
        }
        position_ -= position_ % format_.nBlockAlign;
    }

    std::atomic<ULONG> refs_{1};
    DWORD flags_;
    bool primary_ = false;
    WAVEFORMATEX format_ = {};
    std::vector<unsigned char> data_;
    DWORD frequency_ = 22050;
    LONG volume_ = 0;
    LONG pan_ = 0;
    bool playing_ = false;
    bool looping_ = false;
    DWORD position_ = 0;
    DWORD startPosition_ = 0;
    double start_ = 0.0;
    Null3DBuffer threeD_;

    friend class Null3DBuffer;
};

STDMETHODIMP Null3DBuffer::QueryInterface(REFIID riid, LPVOID* out) {
    if (!out) return E_POINTER;
    if (IsEqualGUID(riid, IID_IDirectSound3DBuffer)) {
        *out = this;
        AddRef();
        return S_OK;
    }
    return owner_->QueryInterface(riid, out);
}
STDMETHODIMP_(ULONG) Null3DBuffer::AddRef() { return owner_->AddRef(); }
STDMETHODIMP_(ULONG) Null3DBuffer::Release() { return owner_->Release(); }

class NullDevice final : public IDirectSound8 {
public:
    NullDevice() { ++gDevicesMade; }
    STDMETHOD(QueryInterface)(REFIID riid, LPVOID* out) override {
        if (!out) return E_POINTER;
        if (IsUnknown(riid) || IsEqualGUID(riid, IID_IDirectSound) ||
            IsEqualGUID(riid, IID_IDirectSound8)) {
            *out = static_cast<IDirectSound8*>(this);
            AddRef();
            return S_OK;
        }
        *out = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHOD_(ULONG, AddRef)() override { return ++refs_; }
    STDMETHOD_(ULONG, Release)() override {
        const ULONG left = --refs_;
        if (left == 0) delete this;
        return left;
    }
    STDMETHOD(CreateSoundBuffer)(LPCDSBUFFERDESC desc, LPDIRECTSOUNDBUFFER* out,
                                 LPUNKNOWN) override {
        if (!desc || !out) return DSERR_INVALIDPARAM;
        *out = nullptr;
        if (!(desc->dwFlags & DSBCAPS_PRIMARYBUFFER) &&
            (desc->dwBufferBytes < DSBSIZE_MIN || desc->dwBufferBytes > DSBSIZE_MAX ||
             !desc->lpwfxFormat)) {
            return DSERR_INVALIDPARAM;
        }
        *out = new NullBuffer(*desc);
        return DS_OK;
    }
    STDMETHOD(GetCaps)(LPDSCAPS caps) override {
        if (!caps || caps->dwSize < sizeof(DSCAPS)) return DSERR_INVALIDPARAM;
        const DWORD size = caps->dwSize;
        std::memset(caps, 0, sizeof(DSCAPS));
        caps->dwSize = size;
        caps->dwFlags = DSCAPS_PRIMARYMONO | DSCAPS_PRIMARYSTEREO | DSCAPS_PRIMARY8BIT |
                        DSCAPS_PRIMARY16BIT | DSCAPS_CONTINUOUSRATE | DSCAPS_SECONDARYMONO |
                        DSCAPS_SECONDARYSTEREO | DSCAPS_SECONDARY8BIT |
                        DSCAPS_SECONDARY16BIT;
        caps->dwMinSecondarySampleRate = DSBFREQUENCY_MIN;
        caps->dwMaxSecondarySampleRate = 200000;
        caps->dwPrimaryBuffers = 1;
        // No hardware 3D buffers: the game takes its software path (48 channels).
        return DS_OK;
    }
    STDMETHOD(DuplicateSoundBuffer)(LPDIRECTSOUNDBUFFER, LPDIRECTSOUNDBUFFER* out) override {
        if (out) *out = nullptr;
        return DSERR_UNSUPPORTED;
    }
    STDMETHOD(SetCooperativeLevel)(HWND, DWORD) override { return DS_OK; }
    STDMETHOD(Compact)() override { return DS_OK; }
    STDMETHOD(GetSpeakerConfig)(LPDWORD config) override {
        if (!config) return DSERR_INVALIDPARAM;
        *config = DSSPEAKER_COMBINED(DSSPEAKER_STEREO, DSSPEAKER_GEOMETRY_WIDE);
        return DS_OK;
    }
    STDMETHOD(SetSpeakerConfig)(DWORD) override { return DS_OK; }
    STDMETHOD(Initialize)(LPCGUID) override { return DSERR_ALREADYINITIALIZED; }
    STDMETHOD(VerifyCertification)(LPDWORD certified) override {
        if (certified) *certified = DS_UNCERTIFIED;
        return DS_OK;
    }

private:
    std::atomic<ULONG> refs_{1};
};

// DirectSoundCreate8 for CheckDirectSound: the system's, or the silent device.
HRESULT WINAPI CreateForCheck(LPCGUID device, LPDIRECTSOUND8* out, LPUNKNOWN outer) {
    if (!out) return DSERR_INVALIDPARAM;
    if (HMODULE dsound = LoadLibraryA("dsound.dll")) {
        if (auto real = reinterpret_cast<CreateFn>(GetProcAddress(dsound, MAKEINTRESOURCEA(11)))) {
            const HRESULT result = real(device, out, outer);
            if (SUCCEEDED(result) && *out) {
                ++gRealDevices;
                return result;
            }
        }
    }
    *out = new NullDevice();
    return DS_OK;
}

// EAXDirectSoundCreate8 for CAEAudioHardware::Initialise: eax.dll's, or the silent device.
HRESULT WINAPI CreateForGame(LPCGUID device, LPDIRECTSOUND8* out, LPUNKNOWN outer) {
    if (!out) return DSERR_INVALIDPARAM;
    if (gRealEax) {
        const HRESULT result = gRealEax(device, out, outer);
        if (SUCCEEDED(result) && *out) {
            ++gRealDevices;
            return result;
        }
    }
    *out = new NullDevice();
    return DS_OK;
}

bool WriteSlot(unsigned address, const void* value) {
    DWORD old = 0;
    if (!VirtualProtect(reinterpret_cast<void*>(address), 4, PAGE_READWRITE, &old)) {
        return false;
    }
    std::memcpy(reinterpret_cast<void*>(address), value, 4);
    VirtualProtect(reinterpret_cast<void*>(address), 4, old, &old);
    return true;
}

}  // namespace

namespace saearth_nullsound {

// Test mode only (the caller checks for saearth-autostart).
std::string Install() {
    InitializeCriticalSection(&gLock);
    // call 0x81803B (E8 rel32) in CheckDirectSound; the thunk jmp [0x8E3ECC]; the slot
    // still holding the delay-load stub; call [0x85801C] in CAEAudioHardware::Initialise.
    static const unsigned char kCheck[] = {0xE8, 0xDC, 0x27, 0x0D, 0x00};
    static const unsigned char kThunk[] = {0xFF, 0x25, 0xCC, 0x3E, 0x8E, 0x00};
    static const unsigned char kGame[] = {0xFF, 0x15, 0x1C, 0x80, 0x85, 0x00};
    const unsigned slotValue = *reinterpret_cast<const unsigned*>(kDsoundSlot);
    const unsigned eaxValue = *reinterpret_cast<const unsigned*>(kEaxSlot);
    const bool checkOk =
        std::memcmp(reinterpret_cast<const void*>(kCheckCall), kCheck, sizeof(kCheck)) == 0;
    const bool thunkOk =
        std::memcmp(reinterpret_cast<const void*>(kDsoundThunk), kThunk, sizeof(kThunk)) == 0;
    const bool gameOk =
        std::memcmp(reinterpret_cast<const void*>(kEaxCall), kGame, sizeof(kGame)) == 0;
    if (!checkOk || !thunkOk || !gameOk || slotValue != kDsoundStub || eaxValue == 0) {
        char line[256];
        std::snprintf(line, sizeof(line),
                      "sound (test mode): the DirectSound calls are not the 1.0 US ones (check "
                      "call %d, thunk %d, game call %d, dsound slot %08X, eax slot %08X); left "
                      "as they are (no audio device: the game will not start)",
                      checkOk, thunkOk, gameOk, slotValue, eaxValue);
        return line;
    }
    gRealEax = reinterpret_cast<CreateFn>(eaxValue);
    const void* check = reinterpret_cast<const void*>(&CreateForCheck);
    const void* game = reinterpret_cast<const void*>(&CreateForGame);
    if (!WriteSlot(kDsoundSlot, &check) || !WriteSlot(kEaxSlot, &game)) {
        return "sound (test mode): VirtualProtect failed; DirectSound left as it is";
    }
    return "sound (test mode): a silent stand-in device is used if the system has no audio "
           "device";
}

// What happened, for the log once the game is up; "" when nothing was created yet.
std::string Report() {
    if (gDevicesMade == 0 && gRealDevices == 0) return "";
    char line[200];
    std::snprintf(line, sizeof(line),
                  "sound (test mode): %d real device(s), %d silent stand-in device(s), %d "
                  "silent buffers so far",
                  gRealDevices.load(), gDevicesMade.load(), gBuffersMade.load());
    return line;
}

}  // namespace saearth_nullsound
