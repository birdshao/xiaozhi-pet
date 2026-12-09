#include "kid_app/ota_guard.h"

#include <cassert>
#include <cstdio>
#include <cstring>

using namespace kid_app;

namespace {

static JsonDoc g_doc;

constexpr const char* kValidSha256 =
    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

OtaManifest MakeValidManifest() {
    OtaManifest m{};
    m.update_available = true;
    m.has_latest = true;
    std::strcpy(m.version, "2.6.0");
    std::strcpy(m.target_slot, "ota_1");
    m.target_offset = kOtaSlotOffset;
    m.size_bytes = 1843200u;
    m.min_battery_pct = 40u;
    std::strcpy(m.sha256, kValidSha256);
    std::strcpy(m.download_url, "https://ota.example.com/fw/2.6.0.bin");
    return m;
}

void TestFlashRedline() {
    // Hardware flash redline: protected regions must NEVER be writable.
    assert(!IsSafeOtaFlashRange(0x0u, 4096u));       // bootloader
    assert(!IsSafeOtaFlashRange(0x8000u, 4096u));    // partition table
    assert(!IsSafeOtaFlashRange(0x9000u, 4096u));    // NVS
    assert(!IsSafeOtaFlashRange(0xd000u, 4096u));    // otadata
    assert(!IsSafeOtaFlashRange(0x20000u, 4096u));   // ota_0
    assert(!IsSafeOtaFlashRange(0x40FFFFu, 1u));     // 1 byte below ota_1

    // Zero size, overflow, and wraparound.
    assert(!IsSafeOtaFlashRange(kOtaSlotOffset, 0u));
    assert(!IsSafeOtaFlashRange(kOtaSlotOffset, kOtaMaxBytes + 1u));
    assert(!IsSafeOtaFlashRange(kOtaSlotOffset + 1u, kOtaMaxBytes));
    assert(!IsSafeOtaFlashRange(kOtaSlotOffset + kOtaMaxBytes, 1u));
    assert(!IsSafeOtaFlashRange(0x7FFFFFu, 2u));
    assert(!IsSafeOtaFlashRange(0xFFFFFFFFu, 1u));
    assert(!IsSafeOtaFlashRange(0xFFFFFF00u, 0x200u));

    // Valid ranges strictly within ota_1 [0x410000, 0x800000).
    assert(IsSafeOtaFlashRange(kOtaSlotOffset, 1u));
    assert(IsSafeOtaFlashRange(kOtaSlotOffset, 1843200u));
    assert(IsSafeOtaFlashRange(kOtaSlotOffset, kOtaMaxBytes));
    assert(IsSafeOtaFlashRange(0x7FFFFFu, 1u));
}

void TestSemver() {
    Semver a{}, b{};
    assert(ParseSemver("0.0.0", &a) && a.major == 0 && a.minor == 0 && a.patch == 0);
    assert(ParseSemver("2.6.0", &a) && a.major == 2 && a.minor == 6 && a.patch == 0);
    assert(ParseSemver("10.20.30", &b) && b.major == 10 && b.minor == 20 && b.patch == 30);
    assert(CompareSemver(a, b) < 0);
    assert(CompareSemver(b, a) > 0);
    assert(CompareSemver(a, a) == 0);

    Semver c{};
    assert(ParseSemver("2.6.1", &c));
    assert(CompareSemver(a, c) < 0);
    assert(ParseSemver("2.7.0", &c));
    assert(CompareSemver(a, c) < 0);

    const char* bad[] = {
        nullptr, "", "2", "2.6", "2.6.0.1", "v2.6.0", "2.6.0-rc1",
        "01.2.3", "1.02.3", "1.2.03", "1.-2.3", "1.2.3 ", " 1.2.3",
        "1.2.a", "1234567.0.0", "1..2",
    };
    for (const char* s : bad) {
        assert(!ParseSemver(s, &c));
    }
    assert(!ParseSemver("2.6.0", nullptr));
}

void TestSha256() {
    assert(IsValidSha256Hex(kValidSha256));
    assert(!IsValidSha256Hex(nullptr));
    assert(!IsValidSha256Hex(""));
    assert(!IsValidSha256Hex("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcde"));    // 63
    assert(!IsValidSha256Hex("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef0"));  // 65
    assert(!IsValidSha256Hex("0123456789ABCDEF0123456789abcdef0123456789abcdef0123456789abcdef"));   // upper
    assert(!IsValidSha256Hex("0123456789abcdeg0123456789abcdef0123456789abcdef0123456789abcdef"));   // non-hex
}

void TestParseOtaManifest() {
    const char* valid_json =
        "{\"update_available\":true,\"blocked_reason\":null,\"current_version\":\"2.5.0\","
        "\"latest\":{\"id\":3,\"channel\":\"stable\",\"version\":\"2.6.0\","
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\","
        "\"size_bytes\":1843200,\"target_slot\":\"ota_1\",\"target_offset\":4259840,"
        "\"max_bytes\":4128768,\"min_battery_pct\":45,"
        "\"download_url\":\"https://ota.example.com/fw/2.6.0.bin\","
        "\"notes\":\"修复无线重连\",\"active\":true,\"created_at\":1793600000,\"created_by\":\"parent:1\"}}";

    OtaManifest m{};
    assert(ParseOtaManifest(valid_json, std::strlen(valid_json), &g_doc, &m));
    assert(m.update_available);
    assert(m.has_latest);
    assert(std::strcmp(m.version, "2.6.0") == 0);
    assert(std::strcmp(m.target_slot, "ota_1") == 0);
    assert(m.target_offset == kOtaSlotOffset);
    assert(m.size_bytes == 1843200u);
    assert(m.min_battery_pct == 45u);
    assert(std::strcmp(m.sha256, kValidSha256) == 0);
    assert(std::strcmp(m.download_url, "https://ota.example.com/fw/2.6.0.bin") == 0);

    OtaDeviceStatus dev{"2.5.0", 60u, "https://ota.example.com"};
    assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::Allow);

    // Null latest (no active release yet).
    const char* empty_json =
        "{\"update_available\":false,\"blocked_reason\":null,\"current_version\":\"2.5.0\",\"latest\":null}";
    assert(ParseOtaManifest(empty_json, std::strlen(empty_json), &g_doc, &m));
    assert(!m.update_available);
    assert(!m.has_latest);
    assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::UpToDate);

    // Tampered target_offset pointing at ota_0 (0x20000 = 131072).
    const char* tampered_offset_json =
        "{\"update_available\":true,\"latest\":{\"version\":\"2.6.0\",\"target_slot\":\"ota_1\","
        "\"target_offset\":131072,\"size_bytes\":1024,\"min_battery_pct\":40,"
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\","
        "\"download_url\":\"https://ota.example.com/fw/2.6.0.bin\"}}";
    assert(ParseOtaManifest(tampered_offset_json, std::strlen(tampered_offset_json), &g_doc, &m));
    assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::InvalidSlot);

    // Omitted target_offset defaults to kOtaSlotOffset.
    const char* no_offset_json =
        "{\"update_available\":true,\"latest\":{\"version\":\"2.6.0\",\"target_slot\":\"ota_1\","
        "\"size_bytes\":1024,\"min_battery_pct\":40,"
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\","
        "\"download_url\":\"https://ota.example.com/fw/2.6.0.bin\"}}";
    assert(ParseOtaManifest(no_offset_json, std::strlen(no_offset_json), &g_doc, &m));
    assert(m.target_offset == kOtaSlotOffset);
    assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::Allow);

    // Invalid JSON / missing required fields.
    assert(!ParseOtaManifest(nullptr, 0, &g_doc, &m));
    assert(!ParseOtaManifest("{bad", 4, &g_doc, &m));
    const char* missing_latest = "{\"update_available\":false}";
    assert(!ParseOtaManifest(missing_latest, std::strlen(missing_latest), &g_doc, &m));
    const char* bad_bat =
        "{\"update_available\":true,\"latest\":{\"version\":\"2.6.0\",\"target_slot\":\"ota_1\","
        "\"size_bytes\":1024,\"min_battery_pct\":101,"
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\","
        "\"download_url\":\"https://ota.example.com/fw/2.6.0.bin\"}}";
    assert(!ParseOtaManifest(bad_bat, std::strlen(bad_bat), &g_doc, &m));
}

void TestEvaluateAllVerdicts() {
    OtaDeviceStatus dev{"2.5.0", 50u, "https://ota.example.com"};

    // Allow: normal upgrade.
    {
        OtaManifest m = MakeValidManifest();
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::Allow);
        // Trailing slash on allowed_origin still matches.
        OtaDeviceStatus dev_slash{"2.5.0", 50u, "https://ota.example.com/"};
        assert(EvaluateOtaSafety(m, dev_slash) == OtaGuardVerdict::Allow);
        // Legacy non-semver current version is allowed to upgrade.
        OtaDeviceStatus dev_legacy{"pet-2026.11.04", 50u, nullptr};
        assert(EvaluateOtaSafety(m, dev_legacy) == OtaGuardVerdict::Allow);
    }

    // UpToDate: equal version.
    {
        OtaManifest m = MakeValidManifest();
        OtaDeviceStatus same{"2.6.0", 80u, "https://ota.example.com"};
        assert(EvaluateOtaSafety(m, same) == OtaGuardVerdict::UpToDate);
    }

    // InvalidSlot: non-ota_1 slot or protected flash offsets.
    {
        const char* bad_slots[] = {"ota_0", "nvs", "factory", "bootloader", ""};
        for (const char* bad_slot : bad_slots) {
            OtaManifest m = MakeValidManifest();
            std::strcpy(m.target_slot, bad_slot);
            assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::InvalidSlot);
        }
        const uint32_t redline_offsets[] = {0x0u, 0x8000u, 0x9000u, 0xd000u, 0x20000u, 0x40FFFFu};
        for (uint32_t off : redline_offsets) {
            OtaManifest m = MakeValidManifest();
            m.target_offset = off;
            assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::InvalidSlot);
        }
    }

    // SizeExceedsOta1: zero or > 0x3F0000.
    {
        OtaManifest m = MakeValidManifest();
        m.size_bytes = 0u;
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::SizeExceedsOta1);
        m.size_bytes = kOtaMaxBytes + 1u;
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::SizeExceedsOta1);
        m.size_bytes = kOtaMaxBytes;
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::Allow);
    }

    // InvalidSha256.
    {
        OtaManifest m = MakeValidManifest();
        std::strcpy(m.sha256, "deadbeef");
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::InvalidSha256);
        std::strcpy(m.sha256, kValidSha256);
        m.sha256[0] = 'A';
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::InvalidSha256);
    }

    // InsecureUrl.
    {
        const char* bad_urls[] = {
            "http://ota.example.com/fw/2.6.0.bin",
            "https://",
            "https://ota.example.com/fw/2.6.0.bin?a=1 b=2",
            "https://user@ota.example.com/fw/2.6.0.bin",
            "https://ota.example.com:99999/fw.bin",
            "https://..evil.com/fw.bin",
        };
        for (const char* u : bad_urls) {
            OtaManifest m = MakeValidManifest();
            std::strcpy(m.download_url, u);
            assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::InsecureUrl);
        }
    }

    // OriginMismatch (including prefix-spoof domain attack).
    {
        OtaManifest m = MakeValidManifest();
        std::strcpy(m.download_url, "https://evil.example.com/fw/2.6.0.bin");
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::OriginMismatch);

        std::strcpy(m.download_url, "https://ota.example.com.evil.com/fw/2.6.0.bin");
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::OriginMismatch);

        std::strcpy(m.download_url, "https://ota.example.com:8443/fw/2.6.0.bin");
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::OriginMismatch);
    }

    // DowngradeBlocked.
    {
        OtaManifest m = MakeValidManifest();
        OtaDeviceStatus newer{"2.7.0", 80u, "https://ota.example.com"};
        assert(EvaluateOtaSafety(m, newer) == OtaGuardVerdict::DowngradeBlocked);
        std::strcpy(m.version, "2.4.9");
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::DowngradeBlocked);
        std::strcpy(m.version, "invalid");
        assert(EvaluateOtaSafety(m, dev) == OtaGuardVerdict::DowngradeBlocked);
    }

    // LowBattery: manifest threshold AND 40% firmware safety floor.
    {
        OtaManifest m = MakeValidManifest();
        m.min_battery_pct = 60u;
        OtaDeviceStatus bat59{"2.5.0", 59u, "https://ota.example.com"};
        assert(EvaluateOtaSafety(m, bat59) == OtaGuardVerdict::LowBattery);
        OtaDeviceStatus bat60{"2.5.0", 60u, "https://ota.example.com"};
        assert(EvaluateOtaSafety(m, bat60) == OtaGuardVerdict::Allow);

        // Tampered manifest with min_battery_pct = 10 still enforces 40% floor.
        m.min_battery_pct = 10u;
        OtaDeviceStatus bat39{"2.5.0", 39u, "https://ota.example.com"};
        assert(EvaluateOtaSafety(m, bat39) == OtaGuardVerdict::LowBattery);
        OtaDeviceStatus bat40{"2.5.0", 40u, "https://ota.example.com"};
        assert(EvaluateOtaSafety(m, bat40) == OtaGuardVerdict::Allow);
    }

    assert(std::strcmp(OtaGuardVerdictName(OtaGuardVerdict::Allow), "Allow") == 0);
    assert(std::strcmp(OtaGuardVerdictName(OtaGuardVerdict::OriginMismatch), "OriginMismatch") == 0);
}

}  // namespace

int main() {
    TestFlashRedline();
    TestSemver();
    TestSha256();
    TestParseOtaManifest();
    TestEvaluateAllVerdicts();
    std::printf("test_ota_guard: all assertions passed\n");
    return 0;
}
