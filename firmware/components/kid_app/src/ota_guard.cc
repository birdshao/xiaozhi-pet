#include "kid_app/ota_guard.h"

#include <cstring>

namespace kid_app {
namespace {

bool IsAsciiDigit(char c) {
    return c >= '0' && c <= '9';
}

bool IsLowerHex(char c) {
    return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f');
}

bool IsHostChar(char c) {
    return (c >= 'A' && c <= 'Z') ||
           (c >= 'a' && c <= 'z') ||
           (c >= '0' && c <= '9') ||
           c == '.' || c == '-';
}

bool ParseDecimalPart(const char** cursor, uint32_t* out) {
    const char* p = *cursor;
    if (!IsAsciiDigit(*p)) return false;
    if (*p == '0') {
        ++p;
        if (IsAsciiDigit(*p)) return false;  // reject leading zero
        *out = 0u;
        *cursor = p;
        return true;
    }
    uint32_t val = 0u;
    int digits = 0;
    while (IsAsciiDigit(*p)) {
        if (++digits > 6) return false;
        val = val * 10u + static_cast<uint32_t>(*p - '0');
        ++p;
    }
    *out = val;
    *cursor = p;
    return true;
}

bool IsValidHttpsUrl(const char* url) {
    if (!url) return false;
    static constexpr char kScheme[] = "https://";
    static constexpr size_t kSchemeLen = 8u;
    if (std::strncmp(url, kScheme, kSchemeLen) != 0) return false;

    const size_t len = std::strlen(url);
    if (len <= kSchemeLen || len >= kOtaUrlMaxLen) return false;

    for (size_t i = 0; i < len; ++i) {
        const unsigned char ch = static_cast<unsigned char>(url[i]);
        if (ch <= 0x20u || ch == 0x7Fu) return false;
    }

    size_t auth_end = kSchemeLen;
    while (auth_end < len && url[auth_end] != '/' && url[auth_end] != '?' && url[auth_end] != '#') {
        ++auth_end;
    }
    if (auth_end == kSchemeLen) return false;

    size_t colon_pos = auth_end;
    for (size_t i = kSchemeLen; i < auth_end; ++i) {
        if (url[i] == '@') return false;
        if (url[i] == ':') {
            if (colon_pos != auth_end) return false;  // multiple colons
            colon_pos = i;
        }
    }

    const size_t host_len = colon_pos - kSchemeLen;
    if (host_len == 0u) return false;
    if (url[kSchemeLen] == '.' || url[kSchemeLen] == '-' ||
        url[colon_pos - 1] == '.' || url[colon_pos - 1] == '-') {
        return false;
    }
    for (size_t i = kSchemeLen; i < colon_pos; ++i) {
        if (!IsHostChar(url[i])) return false;
        if (url[i] == '.' && i + 1u < colon_pos && url[i + 1u] == '.') return false;
    }

    if (colon_pos < auth_end) {
        const size_t port_start = colon_pos + 1u;
        const size_t port_len = auth_end - port_start;
        if (port_len == 0u || port_len > 5u) return false;
        uint32_t port = 0u;
        for (size_t i = port_start; i < auth_end; ++i) {
            if (!IsAsciiDigit(url[i])) return false;
            port = port * 10u + static_cast<uint32_t>(url[i] - '0');
        }
        if (port == 0u || port > 65535u) return false;
    }
    return true;
}

bool OriginMatches(const char* url, const char* allowed_origin) {
    if (!url || !allowed_origin) return false;
    size_t origin_len = std::strlen(allowed_origin);
    while (origin_len > 8u && allowed_origin[origin_len - 1u] == '/') {
        --origin_len;
    }
    if (origin_len <= 8u || std::strncmp(allowed_origin, "https://", 8u) != 0) {
        return false;
    }
    if (std::strncmp(url, allowed_origin, origin_len) != 0) {
        return false;
    }
    const char boundary = url[origin_len];
    return boundary == '\0' || boundary == '/' || boundary == '?' || boundary == '#';
}

}  // namespace

bool IsSafeOtaFlashRange(uint32_t offset, uint32_t size) {
    if (size == 0u || size > kOtaMaxBytes) return false;
    if (offset < kOtaSlotOffset) return false;
    const uint32_t max_start = kOtaSlotOffset + kOtaMaxBytes - size;
    return offset <= max_start;
}

bool ParseSemver(const char* s, Semver* out) {
    if (!s || !out) return false;
    Semver parsed{};
    const char* p = s;
    if (!ParseDecimalPart(&p, &parsed.major)) return false;
    if (*p != '.') return false;
    ++p;
    if (!ParseDecimalPart(&p, &parsed.minor)) return false;
    if (*p != '.') return false;
    ++p;
    if (!ParseDecimalPart(&p, &parsed.patch)) return false;
    if (*p != '\0') return false;
    *out = parsed;
    return true;
}

int CompareSemver(const Semver& a, const Semver& b) {
    if (a.major != b.major) return a.major < b.major ? -1 : 1;
    if (a.minor != b.minor) return a.minor < b.minor ? -1 : 1;
    if (a.patch != b.patch) return a.patch < b.patch ? -1 : 1;
    return 0;
}

bool IsValidSha256Hex(const char* s) {
    if (!s) return false;
    for (size_t i = 0; i < kOtaSha256HexLen; ++i) {
        if (!IsLowerHex(s[i])) return false;
    }
    return s[kOtaSha256HexLen] == '\0';
}

bool ParseOtaManifest(const char* json, size_t len, JsonDoc* doc, OtaManifest* out) {
    if (!json || len == 0u || !doc || !out) return false;
    *out = OtaManifest{};
    if (!doc->Parse(json, len)) return false;

    const int root = doc->Root();
    if (!doc->Is(root, JsonDoc::Type::Object)) return false;

    const int avail_node = doc->Get(root, "update_available");
    if (!doc->Bool(avail_node, &out->update_available)) return false;

    const int latest = doc->Get(root, "latest");
    if (latest < 0) return false;
    if (doc->Is(latest, JsonDoc::Type::Null)) {
        out->has_latest = false;
        return true;
    }
    if (!doc->Is(latest, JsonDoc::Type::Object)) return false;

    out->has_latest = true;
    if (!doc->String(doc->Get(latest, "version"), out->version, sizeof(out->version))) {
        return false;
    }
    if (!doc->String(doc->Get(latest, "target_slot"), out->target_slot, sizeof(out->target_slot))) {
        return false;
    }
    if (!doc->String(doc->Get(latest, "sha256"), out->sha256, sizeof(out->sha256))) {
        return false;
    }
    if (!doc->String(doc->Get(latest, "download_url"), out->download_url, sizeof(out->download_url))) {
        return false;
    }

    uint64_t size_u64 = 0;
    if (!doc->Uint(doc->Get(latest, "size_bytes"), &size_u64) || size_u64 > 0xFFFFFFFFull) {
        return false;
    }
    out->size_bytes = static_cast<uint32_t>(size_u64);

    uint64_t min_bat_u64 = 0;
    if (!doc->Uint(doc->Get(latest, "min_battery_pct"), &min_bat_u64) || min_bat_u64 > 100ull) {
        return false;
    }
    out->min_battery_pct = static_cast<uint8_t>(min_bat_u64);

    const int offset_node = doc->Get(latest, "target_offset");
    if (offset_node >= 0) {
        uint64_t offset_u64 = 0;
        if (!doc->Uint(offset_node, &offset_u64) || offset_u64 > 0xFFFFFFFFull) {
            return false;
        }
        out->target_offset = static_cast<uint32_t>(offset_u64);
    } else {
        out->target_offset = kOtaSlotOffset;
    }
    return true;
}

OtaGuardVerdict EvaluateOtaSafety(const OtaManifest& manifest, const OtaDeviceStatus& device) {
    if (!manifest.has_latest && manifest.version[0] == '\0') {
        return OtaGuardVerdict::UpToDate;
    }
    if (std::strcmp(manifest.target_slot, "ota_1") != 0 ||
        manifest.target_offset != kOtaSlotOffset) {
        return OtaGuardVerdict::InvalidSlot;
    }
    if (manifest.size_bytes == 0u || manifest.size_bytes > kOtaMaxBytes ||
        !IsSafeOtaFlashRange(manifest.target_offset, manifest.size_bytes)) {
        return OtaGuardVerdict::SizeExceedsOta1;
    }
    if (!IsValidSha256Hex(manifest.sha256)) {
        return OtaGuardVerdict::InvalidSha256;
    }
    if (!IsValidHttpsUrl(manifest.download_url)) {
        return OtaGuardVerdict::InsecureUrl;
    }
    if (device.allowed_origin != nullptr && device.allowed_origin[0] != '\0') {
        if (!OriginMatches(manifest.download_url, device.allowed_origin)) {
            return OtaGuardVerdict::OriginMismatch;
        }
    }

    Semver target_sv{};
    if (!ParseSemver(manifest.version, &target_sv)) {
        return OtaGuardVerdict::DowngradeBlocked;
    }
    if (device.current_version != nullptr && device.current_version[0] != '\0') {
        Semver current_sv{};
        if (ParseSemver(device.current_version, &current_sv)) {
            const int cmp = CompareSemver(target_sv, current_sv);
            if (cmp < 0) return OtaGuardVerdict::DowngradeBlocked;
            if (cmp == 0) return OtaGuardVerdict::UpToDate;
        } else if (std::strcmp(manifest.version, device.current_version) == 0) {
            return OtaGuardVerdict::UpToDate;
        }
    }

    const uint8_t required_battery =
        manifest.min_battery_pct > kOtaMinBatteryPct ? manifest.min_battery_pct : kOtaMinBatteryPct;
    if (device.battery_pct < required_battery) {
        return OtaGuardVerdict::LowBattery;
    }
    return OtaGuardVerdict::Allow;
}

const char* OtaGuardVerdictName(OtaGuardVerdict verdict) {
    switch (verdict) {
        case OtaGuardVerdict::Allow: return "Allow";
        case OtaGuardVerdict::UpToDate: return "UpToDate";
        case OtaGuardVerdict::InvalidSlot: return "InvalidSlot";
        case OtaGuardVerdict::SizeExceedsOta1: return "SizeExceedsOta1";
        case OtaGuardVerdict::InvalidSha256: return "InvalidSha256";
        case OtaGuardVerdict::InsecureUrl: return "InsecureUrl";
        case OtaGuardVerdict::LowBattery: return "LowBattery";
        case OtaGuardVerdict::DowngradeBlocked: return "DowngradeBlocked";
        case OtaGuardVerdict::OriginMismatch: return "OriginMismatch";
    }
    return "Unknown";
}

}  // namespace kid_app
