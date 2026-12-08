#pragma once

#include <cstddef>
#include <cstdint>

namespace kid_app {

// A validated 24 kHz mono WAV (16-bit PCM or 4-bit Microsoft IMA-ADPCM,
// decoded to the XiaoZhi AudioService 24 kHz mono PCM16 output format).
// Points into the caller's bytes (e.g. an embedded flash file); samples are
// read byte-wise, so any alignment is fine.
struct WavClip {
    static constexpr uint32_t kSampleRate = 24000;
    static constexpr size_t kMaxSamples = 2 * kSampleRate;  // <= 2 s prompt
    static constexpr uint16_t kFormatPcm16 = 1;
    static constexpr uint16_t kFormatImaAdpcm = 0x0011;

    const uint8_t* data = nullptr;  // first payload byte in "data" chunk
    size_t samples = 0;
    size_t data_bytes = 0;
    uint16_t format = kFormatPcm16;
    uint16_t block_align = 2;
    uint16_t samples_per_block = 1;

    int16_t Sample(size_t i) const;
    // Copies up to max samples starting at offset; returns how many.
    size_t Copy(size_t offset, int16_t* out, size_t max) const;
};

// Software volume for local PCM (0..100 %, larger values clamp to 100).
// Leaves the XiaoZhi codec volume, which XiaoZhi persists in NVS, alone.
void ScalePcm(int16_t* samples, size_t count, uint8_t percent);

// Strict RIFF/WAVE parser; on failure clip is left empty.
bool ParseWavClip(const uint8_t* bytes, size_t size, WavClip* clip);

}  // namespace kid_app
