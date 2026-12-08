#include "kid_app/wav_clip.h"

#include <cstring>

namespace kid_app {

namespace {
uint32_t Le32(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}
uint16_t Le16(const uint8_t* p) { return static_cast<uint16_t>(p[0] | (p[1] << 8)); }

constexpr int8_t kImaIndexTable[16] = {
    -1, -1, -1, -1, 2, 4, 6, 8,
    -1, -1, -1, -1, 2, 4, 6, 8,
};

constexpr int16_t kImaStepTable[89] = {
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
};

int16_t ImaStep(uint8_t code, int32_t* predictor, int32_t* step_index) {
    const int32_t step = kImaStepTable[*step_index];
    int32_t diff = step >> 3;
    if (code & 4u) diff += step;
    if (code & 2u) diff += step >> 1;
    if (code & 1u) diff += step >> 2;
    if (code & 8u) *predictor -= diff;
    else *predictor += diff;
    if (*predictor > 32767) *predictor = 32767;
    else if (*predictor < -32768) *predictor = -32768;
    *step_index += kImaIndexTable[code];
    if (*step_index < 0) *step_index = 0;
    else if (*step_index > 88) *step_index = 88;
    return static_cast<int16_t>(*predictor);
}
}  // namespace

int16_t WavClip::Sample(size_t i) const {
    if (!data || i >= samples) return 0;
    if (format == kFormatPcm16) {
        return static_cast<int16_t>(data[2 * i] | (data[2 * i + 1] << 8));
    }
    int16_t s = 0;
    Copy(i, &s, 1);
    return s;
}

size_t WavClip::Copy(size_t offset, int16_t* out, size_t max) const {
    if (!data || !out || offset >= samples || max == 0) return 0;
    const size_t n = samples - offset < max ? samples - offset : max;
    if (format == kFormatPcm16) {
        for (size_t i = 0; i < n; ++i) {
            const size_t idx = offset + i;
            out[i] = static_cast<int16_t>(data[2 * idx] | (data[2 * idx + 1] << 8));
        }
        return n;
    }
    if (format != kFormatImaAdpcm || block_align < 8 || samples_per_block == 0) return 0;

    size_t written = 0;
    size_t pos = offset;
    const size_t end = offset + n;
    while (pos < end) {
        const size_t block_idx = pos / samples_per_block;
        const size_t block_off = block_idx * block_align;
        if (block_off + 4 > data_bytes) break;
        const size_t avail_bytes =
            (data_bytes - block_off) < block_align ? (data_bytes - block_off) : block_align;
        const uint8_t* blk = data + block_off;
        int32_t predictor = static_cast<int16_t>(Le16(blk));
        int32_t step_index = blk[2] <= 88 ? blk[2] : 88;

        const size_t block_start = block_idx * samples_per_block;
        const size_t block_samples = 1u + (avail_bytes - 4u) * 2u;
        const size_t in_block_end = (end - block_start < block_samples) ? (end - block_start)
                                                                        : block_samples;
        const size_t in_block_start = pos - block_start;
        if (in_block_start == 0) {
            out[written++] = static_cast<int16_t>(predictor);
        }
        for (size_t s = 1; s < in_block_end; ++s) {
            const uint8_t byte = blk[4u + ((s - 1u) >> 1)];
            const uint8_t code = ((s - 1u) & 1u) ? static_cast<uint8_t>((byte >> 4) & 0x0Fu)
                                                 : static_cast<uint8_t>(byte & 0x0Fu);
            const int16_t sample = ImaStep(code, &predictor, &step_index);
            if (s >= in_block_start) {
                out[written++] = sample;
            }
        }
        pos = block_start + in_block_end;
    }
    return written;
}

void ScalePcm(int16_t* samples, size_t count, uint8_t percent) {
    if (!samples || percent >= 100) return;
    for (size_t i = 0; i < count; ++i)
        samples[i] = static_cast<int16_t>(static_cast<int32_t>(samples[i]) * percent / 100);
}

bool ParseWavClip(const uint8_t* bytes, size_t size, WavClip* clip) {
    if (!clip) return false;
    *clip = WavClip{};
    if (!bytes || size < 12 || std::memcmp(bytes, "RIFF", 4) != 0 ||
        std::memcmp(bytes + 8, "WAVE", 4) != 0)
        return false;

    bool have_fmt = false;
    uint16_t format = 0;
    uint16_t block_align = 0;
    uint16_t samples_per_block = 0;

    bool have_fact = false;
    uint32_t fact_samples = 0;

    bool have_data = false;
    const uint8_t* data_ptr = nullptr;
    uint32_t data_len = 0;

    size_t pos = 12;
    while (pos + 8 <= size) {
        const uint8_t* id = bytes + pos;
        const uint32_t length = Le32(bytes + pos + 4);
        const size_t body = pos + 8;
        if (length > size - body) return false;  // chunk runs past the end
        if (std::memcmp(id, "fmt ", 4) == 0) {
            if (length < 16) return false;
            const uint8_t* f = bytes + body;
            const uint16_t tag = Le16(f);
            const uint16_t channels = Le16(f + 2);
            const uint32_t rate = Le32(f + 4);
            const uint16_t align = Le16(f + 12);
            const uint16_t bits = Le16(f + 14);
            if (channels != 1 || rate != WavClip::kSampleRate) return false;
            if (tag == WavClip::kFormatPcm16) {
                if (bits != 16) return false;
                format = WavClip::kFormatPcm16;
                block_align = 2;
                samples_per_block = 1;
                have_fmt = true;
            } else if (tag == WavClip::kFormatImaAdpcm) {
                if (bits != 4 || align < 8) return false;
                const uint32_t expected_spb = 1u + static_cast<uint32_t>(align - 4u) * 2u;
                if (expected_spb > 0xFFFFu) return false;
                if (length >= 20 && Le16(f + 16) >= 2 && Le16(f + 18) != expected_spb) {
                    return false;
                }
                format = WavClip::kFormatImaAdpcm;
                block_align = align;
                samples_per_block = static_cast<uint16_t>(expected_spb);
                have_fmt = true;
            } else {
                return false;
            }
        } else if (std::memcmp(id, "fact", 4) == 0) {
            if (length >= 4) {
                fact_samples = Le32(bytes + body);
                have_fact = true;
            }
        } else if (std::memcmp(id, "data", 4) == 0) {
            if (!have_fmt) return false;
            data_ptr = bytes + body;
            data_len = length;
            have_data = true;
        }
        pos = body + length + (length & 1);  // chunks are word aligned
    }

    if (!have_fmt || !have_data || data_len == 0) return false;

    size_t total_samples = 0;
    if (format == WavClip::kFormatPcm16) {
        if (data_len % 2 != 0) return false;
        total_samples = data_len / 2u;
    } else {
        const size_t full_blocks = data_len / block_align;
        const size_t rem_bytes = data_len % block_align;
        if (rem_bytes > 0 && rem_bytes < 4) return false;
        const size_t max_samples =
            full_blocks * samples_per_block + (rem_bytes >= 4 ? (1u + (rem_bytes - 4u) * 2u) : 0u);
        if (max_samples == 0) return false;
        if (have_fact) {
            if (fact_samples == 0 || fact_samples > max_samples) return false;
            total_samples = fact_samples;
        } else {
            total_samples = max_samples;
        }
    }
    if (total_samples == 0 || total_samples > WavClip::kMaxSamples) return false;

    clip->data = data_ptr;
    clip->samples = total_samples;
    clip->data_bytes = data_len;
    clip->format = format;
    clip->block_align = block_align;
    clip->samples_per_block = samples_per_block;
    return true;
}

}  // namespace kid_app
