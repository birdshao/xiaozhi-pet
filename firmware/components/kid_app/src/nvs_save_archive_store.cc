#include "kid_app/nvs_save_archive_store.h"

#include "esp_err.h"
#include "nvs.h"

#include <cstdio>
#include <cstring>
#include <memory>
#include <new>
#include <sys/stat.h>
#include <unistd.h>

namespace kid_app {
namespace {
constexpr const char* kNamespace = "kid_save";  // <= NVS max 15 bytes.
constexpr const char* kKeys[2] = {"save_a", "save_b"};
// Keep NVS mirror bounded so PetSaveArchive never starves PetAtomicLedger inside
// the 16 KiB (378-usable-entry) NVS partition; larger archives persist on SD.
constexpr size_t kMaxNvsMirrorBytes = 512;

constexpr const char* kSdRoot = "/sdcard";
constexpr const char* kSdDirParent = "/sdcard/tuantuan";
constexpr const char* kSdDirSaves = "/sdcard/tuantuan/saves";
constexpr const char* kSdPaths[2] = {
    "/sdcard/tuantuan/saves/_sys_save_a.ksav",
    "/sdcard/tuantuan/saves/_sys_save_b.ksav",
};
constexpr const char* kSdTmpPaths[2] = {
    "/sdcard/tuantuan/saves/_sys_save_a.tmp",
    "/sdcard/tuantuan/saves/_sys_save_b.tmp",
};

bool SdMounted() {
    struct stat st {};
    return stat(kSdRoot, &st) == 0 && S_ISDIR(st.st_mode);
}

uint64_t PeekKsavGeneration(const uint8_t* data, size_t len) {
    if (!data || len < PetSaveArchive::kMinBytes || len > PetSaveArchive::kMaxBytes) return 0;
    if (data[0] != 'K' || data[1] != 'S' || data[2] != 'A' || data[3] != 'V') return 0;
    uint64_t gen = 0;
    for (size_t i = 0; i < 8; ++i) gen |= uint64_t(data[8 + i]) << (8 * i);
    return gen;
}

bool WriteSdSlot(unsigned slot, const uint8_t* data, size_t size) {
    if (slot > 1 || !SdMounted()) return false;
    (void)mkdir(kSdDirParent, 0755);
    (void)mkdir(kSdDirSaves, 0755);
    FILE* f = std::fopen(kSdTmpPaths[slot], "wb");
    if (!f) return false;
    const size_t wrote = std::fwrite(data, 1, size, f);
    const bool flushed = wrote == size && std::fflush(f) == 0 && fsync(fileno(f)) == 0;
    const bool closed = std::fclose(f) == 0;
    if (!flushed || !closed) {
        (void)std::remove(kSdTmpPaths[slot]);
        return false;
    }
    (void)std::remove(kSdPaths[slot]);
    if (std::rename(kSdTmpPaths[slot], kSdPaths[slot]) != 0) {
        (void)std::remove(kSdTmpPaths[slot]);
        return false;
    }
    return true;
}

BlobReadStatus ReadSdSlot(unsigned slot, PetSaveArchive::Store::Blob* out, size_t* length) {
    if (slot > 1 || !SdMounted()) return BlobReadStatus::NotFound;
    FILE* f = std::fopen(kSdPaths[slot], "rb");
    if (!f) return BlobReadStatus::NotFound;
    if (std::fseek(f, 0, SEEK_END) != 0) {
        std::fclose(f);
        return BlobReadStatus::Error;
    }
    const long sz = std::ftell(f);
    if (sz < 0 || std::fseek(f, 0, SEEK_SET) != 0) {
        std::fclose(f);
        return BlobReadStatus::Error;
    }
    const size_t len = static_cast<size_t>(sz);
    if (len < PetSaveArchive::kMinBytes || len > out->size()) {
        out->fill(0);
        *length = 0;
        std::fclose(f);
        return BlobReadStatus::Ok;
    }
    out->fill(0);
    const size_t got = std::fread(out->data(), 1, len, f);
    std::fclose(f);
    if (got != len) return BlobReadStatus::Error;
    *length = len;
    return BlobReadStatus::Ok;
}

esp_err_t EraseSaveKey(const char* ns, const char* key) {
    nvs_handle_t nvs;
    const esp_err_t opened = nvs_open(ns, NVS_READWRITE, &nvs);
    if (opened == ESP_ERR_NVS_NOT_FOUND) return ESP_OK;
    if (opened != ESP_OK) return opened;
    const esp_err_t erased = nvs_erase_key(nvs, key);
    if (erased == ESP_ERR_NVS_NOT_FOUND) {
        nvs_close(nvs);
        return ESP_OK;
    }
    const esp_err_t commit = erased == ESP_OK ? nvs_commit(nvs) : erased;
    nvs_close(nvs);
    return commit;
}

esp_err_t SetSaveBlob(const char* ns, const char* key, const void* data, size_t size) {
    nvs_handle_t nvs;
    const esp_err_t opened = nvs_open(ns, NVS_READWRITE, &nvs);
    if (opened != ESP_OK) return opened;
    const esp_err_t erased = nvs_erase_key(nvs, key);
    if (erased != ESP_OK && erased != ESP_ERR_NVS_NOT_FOUND) {
        nvs_close(nvs);
        return erased;
    }
    const esp_err_t set = nvs_set_blob(nvs, key, data, size);
    const esp_err_t commit = set == ESP_OK ? nvs_commit(nvs) : set;
    nvs_close(nvs);
    return commit;
}

BlobReadStatus ReadNvsSlot(unsigned slot, PetSaveArchive::Store::Blob* out, size_t* length,
                           int* last_error) {
    nvs_handle_t nvs;
    const esp_err_t opened = nvs_open(kNamespace, NVS_READONLY, &nvs);
    if (opened == ESP_ERR_NVS_NOT_FOUND) return BlobReadStatus::NotFound;
    if (opened != ESP_OK) {
        *last_error = opened;
        return BlobReadStatus::Error;
    }
    size_t len = 0;
    const esp_err_t queried = nvs_get_blob(nvs, kKeys[slot], nullptr, &len);
    if (queried == ESP_ERR_NVS_NOT_FOUND) {
        nvs_close(nvs);
        return BlobReadStatus::NotFound;
    }
    if (queried != ESP_OK) {
        nvs_close(nvs);
        *last_error = queried;
        return BlobReadStatus::Error;
    }
    if (len < PetSaveArchive::kMinBytes || len > out->size()) {
        out->fill(0);
        *length = 0;
        nvs_close(nvs);
        return BlobReadStatus::Ok;
    }
    out->fill(0);
    const esp_err_t read = nvs_get_blob(nvs, kKeys[slot], out->data(), &len);
    nvs_close(nvs);
    *length = len;
    if (read != ESP_OK) *last_error = read;
    return read == ESP_OK ? BlobReadStatus::Ok : BlobReadStatus::Error;
}
}  // namespace

BlobReadStatus NvsSaveArchiveStore::Read(unsigned slot, Blob* out, size_t* length) {
    if (!out || !length || slot > 1) return BlobReadStatus::Error;
    // Read NVS directly into *out and heap-allocate the SD scratch Blob so
    // pet_boot_diag's FreeRTOS task stack never holds 2388-byte Blob frames.
    size_t nvs_len = 0;
    const BlobReadStatus nvs_st = ReadNvsSlot(slot, out, &nvs_len, &last_error_);
    const bool has_nvs = nvs_st == BlobReadStatus::Ok;

    std::unique_ptr<Blob> sd_buf(new (std::nothrow) Blob{});
    if (!sd_buf) {
        if (has_nvs) {
            *length = nvs_len;
            return BlobReadStatus::Ok;
        }
        return nvs_st;
    }

    size_t sd_len = 0;
    const BlobReadStatus sd_st = ReadSdSlot(slot, sd_buf.get(), &sd_len);
    const bool has_sd = sd_st == BlobReadStatus::Ok;

    if (has_sd && has_nvs) {
        const uint64_t sd_gen = PeekKsavGeneration(sd_buf->data(), sd_len);
        const uint64_t nvs_gen = PeekKsavGeneration(out->data(), nvs_len);
        if (sd_gen >= nvs_gen) {
            *out = *sd_buf;
            *length = sd_len;
        } else {
            *length = nvs_len;
        }
        return BlobReadStatus::Ok;
    }
    if (has_sd) {
        *out = *sd_buf;
        *length = sd_len;
        return BlobReadStatus::Ok;
    }
    if (has_nvs) {
        *length = nvs_len;
        return BlobReadStatus::Ok;
    }
    if (sd_st == BlobReadStatus::NotFound && nvs_st == BlobReadStatus::NotFound) {
        return BlobReadStatus::NotFound;
    }
    return BlobReadStatus::Error;
}

bool NvsSaveArchiveStore::Write(unsigned slot, const Blob& value, size_t length) {
    if (slot > 1 || length < PetSaveArchive::kMinBytes || length > value.size()) return false;
    const bool sd_ok = WriteSdSlot(slot, value.data(), length);
    bool nvs_ok = false;
    if (length <= kMaxNvsMirrorBytes || !sd_ok) {
        const esp_err_t result = SetSaveBlob(kNamespace, kKeys[slot], value.data(), length);
        if (result != ESP_OK) last_error_ = result;
        nvs_ok = (result == ESP_OK);
    } else {
        // Full archive persisted safely on SD; keep 16 KiB NVS free for PetAtomicLedger.
        (void)EraseSaveKey(kNamespace, kKeys[slot]);
    }
    return sd_ok || nvs_ok;
}

}  // namespace kid_app
