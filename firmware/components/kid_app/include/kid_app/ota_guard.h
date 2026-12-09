#pragma once

#include "kid_app/json_lite.h"

#include <cstddef>
#include <cstdint>

namespace kid_app {

// Hardware Flash Redline: ONLY ota_1 at 0x410000 (max 0x3F0000 = 4,128,768 B)
// may ever be targeted by Wi-Fi OTA. Bootloader (0x0), partition table (0x8000),
// NVS (0x9000), otadata (0xd000), and ota_0 (0x20000) are strictly off-limits.
constexpr uint32_t kOtaSlotOffset = 0x410000u;
constexpr uint32_t kOtaMaxBytes = 0x3F0000u;
constexpr uint8_t kOtaMinBatteryPct = 40u;

constexpr size_t kOtaVersionMaxLen = 32u;
constexpr size_t kOtaSlotMaxLen = 16u;
constexpr size_t kOtaSha256HexLen = 64u;
constexpr size_t kOtaUrlMaxLen = 256u;

struct Semver {
    uint32_t major = 0;
    uint32_t minor = 0;
    uint32_t patch = 0;
};

enum class OtaGuardVerdict : uint8_t {
    Allow = 0,
    UpToDate,
    InvalidSlot,
    SizeExceedsOta1,
    InvalidSha256,
    InsecureUrl,
    LowBattery,
    DowngradeBlocked,
    OriginMismatch,
};

struct OtaManifest {
    bool update_available = false;
    bool has_latest = false;
    char version[kOtaVersionMaxLen] = {};
    char target_slot[kOtaSlotMaxLen] = {};
    uint32_t target_offset = kOtaSlotOffset;
    uint32_t size_bytes = 0;
    uint8_t min_battery_pct = kOtaMinBatteryPct;
    char sha256[kOtaSha256HexLen + 1] = {};
    char download_url[kOtaUrlMaxLen] = {};
};

struct OtaDeviceStatus {
    const char* current_version = nullptr;
    uint8_t battery_pct = 0;
    const char* allowed_origin = nullptr;
};

bool IsSafeOtaFlashRange(uint32_t offset, uint32_t size);
bool ParseSemver(const char* s, Semver* out);
int CompareSemver(const Semver& a, const Semver& b);
bool IsValidSha256Hex(const char* s);
bool ParseOtaManifest(const char* json, size_t len, JsonDoc* doc, OtaManifest* out);
OtaGuardVerdict EvaluateOtaSafety(const OtaManifest& manifest, const OtaDeviceStatus& device);
const char* OtaGuardVerdictName(OtaGuardVerdict verdict);

}  // namespace kid_app
