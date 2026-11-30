#include "kid_app/nvs_save_archive_store.h"

#include "esp_err.h"
#include "nvs.h"

namespace kid_app {
namespace {
constexpr const char* kNamespace = "kid_save";  // <= NVS max 15 bytes.
constexpr const char* kKeys[2] = {"save_a", "save_b"};

esp_err_t SetSaveBlob(const char* ns, const char* key, const void* data, size_t size) {
    nvs_handle_t nvs;
    const esp_err_t opened = nvs_open(ns, NVS_READWRITE, &nvs);
    if (opened != ESP_OK) return opened;
    const esp_err_t set = nvs_set_blob(nvs, key, data, size);
    const esp_err_t commit = set == ESP_OK ? nvs_commit(nvs) : set;
    nvs_close(nvs);
    return commit;
}
}  // namespace

BlobReadStatus NvsSaveArchiveStore::Read(unsigned slot, Blob* out, size_t* length) {
    if (!out || !length || slot > 1) return BlobReadStatus::Error;
    nvs_handle_t nvs;
    const esp_err_t opened = nvs_open(kNamespace, NVS_READONLY, &nvs);
    if (opened == ESP_ERR_NVS_NOT_FOUND) return BlobReadStatus::NotFound;
    if (opened != ESP_OK) {
        last_error_ = opened;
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
        last_error_ = queried;
        return BlobReadStatus::Error;
    }
    if (len < PetSaveArchive::kMinBytes || len > out->size()) {
        out->fill(0);  // wrong size -> corrupt; never erase NVS automatically.
        *length = 0;
        nvs_close(nvs);
        return BlobReadStatus::Ok;
    }
    out->fill(0);
    const esp_err_t read = nvs_get_blob(nvs, kKeys[slot], out->data(), &len);
    nvs_close(nvs);
    *length = len;
    if (read != ESP_OK) last_error_ = read;
    return read == ESP_OK ? BlobReadStatus::Ok : BlobReadStatus::Error;
}

bool NvsSaveArchiveStore::Write(unsigned slot, const Blob& value, size_t length) {
    if (slot > 1 || length < PetSaveArchive::kMinBytes || length > value.size()) return false;
    const esp_err_t result = SetSaveBlob(kNamespace, kKeys[slot], value.data(), length);
    if (result != ESP_OK) last_error_ = result;
    return result == ESP_OK;
}

}  // namespace kid_app
