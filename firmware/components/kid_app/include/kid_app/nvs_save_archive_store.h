#pragma once

#include "kid_app/save_archive.h"

#include <cstddef>

namespace kid_app {

// Separate A/B NVS namespace ("kid_save", keys "save_a" / "save_b") for
// PetSaveArchive, keeping PetAtomicLedger ("kid_pet_sync", 1924 B) untouched.
class NvsSaveArchiveStore final : public PetSaveArchive::Store {
public:
    BlobReadStatus Read(unsigned slot, Blob* out, size_t* length) override;
    bool Write(unsigned slot, const Blob& value, size_t length) override;
    int LastError() const { return last_error_; }
    void ClearLastError() { last_error_ = 0; }

private:
    int last_error_ = 0;  // esp_err_t
};

}  // namespace kid_app
