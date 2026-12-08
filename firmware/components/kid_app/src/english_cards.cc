#include "kid_app/english_cards.h"

#include "kid_app/selftest_clock.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <new>

#ifndef _MSC_VER
#include <dirent.h>
#endif

namespace kid_app {
namespace {

constexpr uint32_t kSynthRate = 24000;
constexpr double kTwoPi = 6.28318530717958647692;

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

void CopyStr(char* dst, size_t dst_size, const char* src) {
    if (!dst || dst_size == 0) return;
    if (!src) {
        dst[0] = '\0';
        return;
    }
    std::snprintf(dst, dst_size, "%s", src);
}

void CopyFixedAscii(char* dst, size_t dst_size, const uint8_t* src, size_t src_len) {
    if (!dst || dst_size == 0) return;
    size_t n = 0;
    while (n < src_len && n + 1 < dst_size && src[n] != '\0') {
        dst[n] = static_cast<char>(src[n]);
        ++n;
    }
    dst[n] = '\0';
}

uint16_t FallbackMenuArtForCategory(EnglishCategory cat) {
    return static_cast<uint16_t>(static_cast<uint16_t>(MenuArt::EngAnimals) +
                                 static_cast<uint8_t>(cat));
}

struct ChimeSpec {
    uint16_t f1;
    uint16_t f2;
    uint16_t f3;
    uint16_t note_ms;
};

ChimeSpec ChimeForClip(uint16_t clip_id) {
    switch (clip_id) {
        case kEngKepClipIntro:     return {523, 659, 0, 110};
        case kEngClipQuizInvite:   return {523, 659, 784, 130};
        case kEngClipQuizRight:    return {523, 659, 1047, 120};
        case kEngClipQuizTryAgain: return {587, 523, 587, 130};
        case kEngClipQuizReveal:   return {659, 784, 659, 130};
        case kEngClipQuizDone:     return {523, 784, 1047, 150};
        default: break;
    }
    static constexpr uint16_t kScale[8] = {523, 587, 659, 698, 784, 880, 988, 1047};
    if ((clip_id >= kEngClipZhBase && clip_id < kEngClipZhBase + kEnglishTotalWords) ||
        (clip_id >= kEngKepClipZhBase && clip_id < kEngKepClipZhBase + kKepMaxWords)) {
        const size_t idx = clip_id >= kEngKepClipZhBase ? (clip_id - kEngKepClipZhBase)
                                                        : (clip_id - kEngClipZhBase);
        return {kScale[(idx + 4) % 8], kScale[(idx + 2) % 8], 0, 125};
    }
    if ((clip_id >= kEngClipQuizBase && clip_id < kEngClipQuizBase + kEnglishTotalWords) ||
        (clip_id >= kEngKepClipQuizBase && clip_id < kEngKepClipQuizBase + kKepMaxWords)) {
        const size_t idx = clip_id >= kEngKepClipQuizBase ? (clip_id - kEngKepClipQuizBase)
                                                          : (clip_id - kEngClipQuizBase);
        return {kScale[idx % 8], kScale[(idx + 2) % 8], kScale[(idx + 4) % 8], 115};
    }
    const size_t idx = clip_id >= kEngKepClipEnBase ? (clip_id - kEngKepClipEnBase)
                     : clip_id >= kEngClipEnBase    ? (clip_id - kEngClipEnBase)
                                                    : clip_id;
    return {kScale[idx % 8], kScale[(idx + 3) % 8], 0, 120};
}

size_t SynthTotalSamples(uint16_t clip_id) {
    const ChimeSpec spec = ChimeForClip(clip_id);
    const size_t notes = spec.f3 ? 3 : 2;
    return notes * (static_cast<size_t>(spec.note_ms) * kSynthRate / 1000u);
}

size_t RenderSynthChime(uint16_t clip_id, size_t offset, int16_t* out, size_t max) {
    if (!out || max == 0) return 0;
    const ChimeSpec spec = ChimeForClip(clip_id);
    const uint16_t freqs[3] = {spec.f1, spec.f2, spec.f3};
    const size_t notes = spec.f3 ? 3 : 2;
    const size_t per_note = static_cast<size_t>(spec.note_ms) * kSynthRate / 1000u;
    const size_t total = notes * per_note;
    if (offset >= total) return 0;
    const size_t count = (total - offset < max) ? (total - offset) : max;
    for (size_t i = 0; i < count; ++i) {
        const size_t pos = offset + i;
        const size_t note_idx = pos / per_note;
        const size_t local = pos % per_note;
        const double t = static_cast<double>(local) / static_cast<double>(kSynthRate);
        const double norm = static_cast<double>(local) / static_cast<double>(per_note);
        const double attack = (local < 120) ? (static_cast<double>(local) / 120.0) : 1.0;
        const double env = attack * std::exp(-4.5 * norm);
        const double f = static_cast<double>(freqs[note_idx]);
        const double wave = 0.78 * std::sin(kTwoPi * f * t) + 0.22 * std::sin(kTwoPi * 2.0 * f * t);
        out[i] = static_cast<int16_t>(std::lround(env * wave * 8200.0));
    }
    return count;
}

bool ValidPackStem(const char* name, size_t len) {
    if (len < 3 || len > 63) return false;
    for (size_t i = 0; i < len; ++i) {
        const char c = name[i];
        const bool ok = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
                        (i > 0 && (c == '_' || c == '-'));
        if (!ok) return false;
    }
    return true;
}

}  // namespace

// ---- EnglishPackReader ----

bool EnglishPackReader::Open(StoryPackFile& file) {
    Close();
    if (!ValidateEnglishPackHeader(file)) return false;

    uint8_t hdr[kKepHeaderBytes];
    if (!file.ReadAt(0, hdr, sizeof(hdr))) return false;
    category_order_ = KepReadLe16(hdr + 6);
    const uint16_t word_count = KepReadLe16(hdr + 8);
    audio_codec_ = KepReadLe16(hdr + 10);
    revision_ = KepReadLe32(hdr + 12);
    CopyFixedAscii(slug_, sizeof(slug_), hdr + 16, 24);
    CopyFixedAscii(title_en_, sizeof(title_en_), hdr + 40, 24);

    uint8_t meta_head[4];
    if (!file.ReadAt(kKepHeaderBytes, meta_head, sizeof(meta_head))) return false;
    title_zh_w_ = KepReadLe16(meta_head);
    uint32_t off = kKepHeaderBytes + 4;
    if (!file.ReadAt(off, title_zh_bits_, kKepTitleZhBytes)) return false;
    off += static_cast<uint32_t>(kKepTitleZhBytes);
    if (!file.ReadAt(off, cover_hero_bits_, kKepHeroBytes)) return false;
    off += static_cast<uint32_t>(kKepHeroBytes);
    if (!file.ReadAt(off, cover_card_bits_, kKepCardBytes)) return false;
    off += static_cast<uint32_t>(kKepCardBytes);

    uint8_t slices_buf[6 * 16];
    if (!file.ReadAt(off, slices_buf, sizeof(slices_buf))) return false;
    intro_clip_ = KepReadSlice(slices_buf);
    for (size_t i = 0; i < 5; ++i) {
        cue_clips_[i] = KepReadSlice(slices_buf + (i + 1) * 16);
    }

    words_.resize(word_count);
    uint8_t rec_buf[kKepWordRecBytes];
    for (uint16_t i = 0; i < word_count; ++i) {
        const uint32_t rec_off = kKepDirectoryOffset + static_cast<uint32_t>(i) * kKepWordRecBytes;
        if (!file.ReadAt(rec_off, rec_buf, sizeof(rec_buf))) {
            Close();
            return false;
        }
        KepWordRecord& r = words_[i];
        CopyFixedAscii(r.word_en, sizeof(r.word_en), rec_buf, 24);
        CopyFixedAscii(r.sub_en, sizeof(r.sub_en), rec_buf + 24, 40);
        r.zh_w = KepReadLe16(rec_buf + 64);
        r.flags = KepReadLe16(rec_buf + 66);
        r.art_offset = KepReadLe32(rec_buf + 68);
        r.art_crc32 = KepReadLe32(rec_buf + 72);
        r.en_clip = KepReadSlice(rec_buf + 80);
        r.zh_clip = KepReadSlice(rec_buf + 96);
        r.quiz_clip = KepReadSlice(rec_buf + 112);
    }

    file_ = &file;
    return true;
}

void EnglishPackReader::Close() {
    file_ = nullptr;
    category_order_ = 0;
    audio_codec_ = kKepCodecImaAdpcm;
    revision_ = 0;
    slug_[0] = '\0';
    title_en_[0] = '\0';
    title_zh_w_ = 0;
    intro_clip_ = {};
    cue_clips_ = {};
    words_.clear();
}

bool EnglishPackReader::ReadWordVisual(size_t word_idx, uint8_t* hero_out,
                                       uint8_t* card_out, uint8_t* zh_out) {
    if (!file_ || word_idx >= words_.size()) return false;
    const KepWordRecord& r = words_[word_idx];
    std::unique_ptr<uint8_t[]> buf(new (std::nothrow) uint8_t[kKepWordArtBytes]);
    if (!buf) return false;
    if (!file_->ReadAt(r.art_offset, buf.get(), kKepWordArtBytes)) return false;
    if (EnglishPackCrc32(buf.get(), kKepWordArtBytes) != r.art_crc32) return false;
    if (hero_out) std::memcpy(hero_out, buf.get(), kKepHeroBytes);
    if (card_out) std::memcpy(card_out, buf.get() + kKepHeroBytes, kKepCardBytes);
    if (zh_out) std::memcpy(zh_out, buf.get() + kKepHeroBytes + kKepCardBytes, kKepWordZhBytes);
    return true;
}

bool EnglishPackReader::ReadWordCardArt(size_t word_idx, uint8_t* card_out) {
    if (!file_ || !card_out || word_idx >= words_.size()) return false;
    const KepWordRecord& r = words_[word_idx];
    return file_->ReadAt(r.art_offset + static_cast<uint32_t>(kKepHeroBytes), card_out, kKepCardBytes);
}

bool EnglishPackReader::ReadAudioBytes(const EngAudioSlice& slice, uint32_t rel_offset, void* out,
                                       size_t bytes) {
    if (!file_ || !out || bytes == 0) return false;
    if (rel_offset > slice.bytes || bytes > slice.bytes - rel_offset) return false;
    return file_->ReadAt(slice.offset + rel_offset, out, bytes);
}

bool EnglishPackReader::VerifyAudioSlice(const EngAudioSlice& slice) {
    if (!file_ || slice.bytes == 0 || slice.samples == 0) return false;
    uint8_t buf[512];
    uint32_t crc = 0;
    uint32_t pos = 0;
    while (pos < slice.bytes) {
        const size_t want = (slice.bytes - pos < sizeof(buf)) ? (slice.bytes - pos) : sizeof(buf);
        if (!file_->ReadAt(slice.offset + pos, buf, want)) return false;
        crc = EnglishPackCrc32(buf, want, crc);
        pos += static_cast<uint32_t>(want);
    }
    return crc == slice.crc32;
}

// ---- ScanEnglishDecks ----

size_t ScanEnglishDecks(const char* dir, std::vector<EnglishDeckSummary>* out) {
    if (!out) return 0;
    out->clear();
    if (!dir || !dir[0]) return 0;

#ifndef _MSC_VER
    DIR* d = ::opendir(dir);
    if (!d) return 0;
    while (struct dirent* ent = ::readdir(d)) {
        const char* name = ent->d_name;
        const size_t len = std::strlen(name);
        if (len <= 4 || std::strcmp(name + len - 4, ".kep") != 0) continue;
        const size_t stem_len = len - 4;
        if (!ValidPackStem(name, stem_len)) continue;
        char stem[64]{};
        std::memcpy(stem, name, stem_len);
        stem[stem_len] = '\0';

        SoundPackFilePort file;
        if (!file.Open(dir, stem, "kep")) continue;
        if (!ValidateEnglishPackHeader(file)) continue;

        uint8_t hdr[kKepHeaderBytes];
        uint8_t meta_head[4];
        if (!file.ReadAt(0, hdr, sizeof(hdr)) || !file.ReadAt(kKepHeaderBytes, meta_head, 4))
            continue;

        EnglishDeckSummary sum{};
        sum.is_kep = true;
        CopyStr(sum.pack_id, sizeof(sum.pack_id), stem);
        CopyFixedAscii(sum.slug, sizeof(sum.slug), hdr + 16, 24);
        CopyFixedAscii(sum.title_en, sizeof(sum.title_en), hdr + 40, 24);
        sum.category_order = KepReadLe16(hdr + 6);
        sum.word_count = KepReadLe16(hdr + 8);
        sum.unit_count = static_cast<uint8_t>((sum.word_count + kKepWordsPerUnit - 1) / kKepWordsPerUnit);
        sum.title_zh_w = KepReadLe16(meta_head);
        if (!file.ReadAt(kKepHeaderBytes + 4, sum.title_zh_bits, kKepTitleZhBytes)) continue;
        if (!file.ReadAt(kKepHeaderBytes + 4 + static_cast<uint32_t>(kKepTitleZhBytes + kKepHeroBytes),
                         sum.cover_card_bits, kKepCardBytes))
            continue;
        out->push_back(sum);
    }
    ::closedir(d);

    std::sort(out->begin(), out->end(), [](const EnglishDeckSummary& a, const EnglishDeckSummary& b) {
        if (a.category_order != b.category_order) return a.category_order < b.category_order;
        return std::strcmp(a.pack_id, b.pack_id) < 0;
    });
    if (out->size() > kMaxEnglishDecks) out->resize(kMaxEnglishDecks);
#endif
    return out->size();
}

// ---- EnglishProgressStore ----

void EnglishProgressStore::Clear() {
    count_ = 0;
    entries_ = {};
}

int EnglishProgressStore::FindIndex(const char* slug) const {
    if (!slug || !slug[0]) return -1;
    for (size_t i = 0; i < count_; ++i) {
        if (std::strcmp(entries_[i].slug, slug) == 0) return static_cast<int>(i);
    }
    return -1;
}

int EnglishProgressStore::EnsureIndex(const char* slug) {
    if (!slug || !slug[0]) return -1;
    const int idx = FindIndex(slug);
    if (idx >= 0) return idx;
    if (count_ >= kMaxSlugs) return -1;
    Entry& e = entries_[count_];
    e = Entry{};
    CopyStr(e.slug, sizeof(e.slug), slug);
    return static_cast<int>(count_++);
}

uint8_t EnglishProgressStore::LastUnit(const char* slug) const {
    const int idx = FindIndex(slug);
    return idx >= 0 ? entries_[idx].last_unit : 0;
}

uint32_t EnglishProgressStore::CompletedMask(const char* slug) const {
    const int idx = FindIndex(slug);
    return idx >= 0 ? entries_[idx].completed_mask : 0;
}

uint8_t EnglishProgressStore::CompletedCount(const char* slug, uint8_t unit_count) const {
    const uint32_t mask = CompletedMask(slug);
    uint8_t done = 0;
    const uint8_t limit = unit_count > 32 ? 32 : unit_count;
    for (uint8_t u = 0; u < limit; ++u) {
        if (mask & (1u << u)) ++done;
    }
    return done;
}

void EnglishProgressStore::SetLastUnit(const char* slug, uint8_t unit) {
    const int idx = EnsureIndex(slug);
    if (idx >= 0) entries_[idx].last_unit = unit;
}

void EnglishProgressStore::MarkUnitCompleted(const char* slug, uint8_t unit, uint8_t unit_count) {
    const int idx = EnsureIndex(slug);
    if (idx < 0) return;
    if (unit < 32) entries_[idx].completed_mask |= (1u << unit);
    if (unit_count > 1) {
        entries_[idx].last_unit = static_cast<uint8_t>((unit + 1) % unit_count);
    } else {
        entries_[idx].last_unit = 0;
    }
}

bool EnglishProgressStore::Load(const char* dir) {
    if (!dir || !dir[0]) return false;
    char path[224];
    std::snprintf(path, sizeof(path), "%s/progress.dat", dir);
    FILE* f = std::fopen(path, "rb");
    if (!f) return false;
    uint8_t buf[8 + kMaxSlugs * 32 + 4];
    const size_t got = std::fread(buf, 1, sizeof(buf), f);
    std::fclose(f);
    if (got < 12 || std::memcmp(buf, "KEPR", 4) != 0) return false;
    const uint16_t ver = KepReadLe16(buf + 4);
    const uint16_t cnt = KepReadLe16(buf + 6);
    if (ver != 1 || cnt > kMaxSlugs) return false;
    const size_t expected = 8u + static_cast<size_t>(cnt) * 32u + 4u;
    if (got != expected) return false;
    const uint32_t stored = KepReadLe32(buf + expected - 4);
    if (EnglishPackCrc32(buf, expected - 4) != stored) return false;

    Clear();
    for (uint16_t i = 0; i < cnt; ++i) {
        const uint8_t* p = buf + 8 + i * 32;
        Entry& e = entries_[count_++];
        CopyFixedAscii(e.slug, sizeof(e.slug), p, 24);
        e.last_unit = p[24];
        e.completed_mask = KepReadLe32(p + 28);
    }
    return true;
}

bool EnglishProgressStore::Save(const char* dir) const {
    if (!dir || !dir[0]) return false;
    char tmp_path[224];
    char dst_path[224];
    std::snprintf(tmp_path, sizeof(tmp_path), "%s/progress.tmp", dir);
    std::snprintf(dst_path, sizeof(dst_path), "%s/progress.dat", dir);
    uint8_t buf[8 + kMaxSlugs * 32 + 4]{};
    std::memcpy(buf, "KEPR", 4);
    buf[4] = 1;
    buf[5] = 0;
    buf[6] = static_cast<uint8_t>(count_ & 0xFF);
    buf[7] = static_cast<uint8_t>((count_ >> 8) & 0xFF);
    for (size_t i = 0; i < count_; ++i) {
        uint8_t* p = buf + 8 + i * 32;
        std::memcpy(p, entries_[i].slug, 24);
        p[24] = entries_[i].last_unit;
        const uint32_t m = entries_[i].completed_mask;
        p[28] = static_cast<uint8_t>(m & 0xFF);
        p[29] = static_cast<uint8_t>((m >> 8) & 0xFF);
        p[30] = static_cast<uint8_t>((m >> 16) & 0xFF);
        p[31] = static_cast<uint8_t>((m >> 24) & 0xFF);
    }
    const size_t body = 8u + count_ * 32u;
    const uint32_t crc = EnglishPackCrc32(buf, body);
    buf[body] = static_cast<uint8_t>(crc & 0xFF);
    buf[body + 1] = static_cast<uint8_t>((crc >> 8) & 0xFF);
    buf[body + 2] = static_cast<uint8_t>((crc >> 16) & 0xFF);
    buf[body + 3] = static_cast<uint8_t>((crc >> 24) & 0xFF);

    FILE* f = std::fopen(tmp_path, "wb");
    if (!f) return false;
    const bool ok = std::fwrite(buf, 1, body + 4, f) == body + 4 && std::fflush(f) == 0;
    const bool closed = std::fclose(f) == 0;
    if (!ok || !closed) {
        std::remove(tmp_path);
        return false;
    }
    std::remove(dst_path);
    if (std::rename(tmp_path, dst_path) != 0) {
        std::remove(tmp_path);
        return false;
    }
    return true;
}

// ---- EnglishCardClip ----

bool EnglishCardClip::ResetAdpcm() {
    if (!kep_ || kep_slice_.bytes < 4 || kep_slice_.samples == 0) return false;
    uint8_t hdr[4];
    if (!kep_->ReadAudioBytes(kep_slice_, 0, hdr, 4)) return false;
    adpcm_predictor_ = static_cast<int16_t>(KepReadLe16(hdr));
    adpcm_step_index_ = hdr[2] <= 88 ? hdr[2] : 88;
    adpcm_pos_ = 0;
    adpcm_byte_pos_ = 4;
    adpcm_high_nibble_ = false;
    adpcm_cur_byte_ = 0;
    return true;
}

bool LoadEnglishCardClip(uint16_t clip_id, SoundPackReader* pack, EnglishPackReader* kep,
                         EnglishCardClip* out) {
    if (!out || clip_id == 0) return false;
    *out = EnglishCardClip{};

    // 1. Try active KEP1 pack first for KEP virtual IDs & session cues (10..14).
    if (kep && kep->Ready()) {
        EngAudioSlice sl{};
        bool matched = false;
        if (clip_id == kEngKepClipIntro) {
            sl = kep->IntroClip();
            matched = true;
        } else if (clip_id >= kEngClipQuizInvite && clip_id <= kEngClipQuizDone) {
            sl = kep->CueClip(clip_id - kEngClipQuizInvite);
            matched = true;
        } else if (clip_id >= kEngKepClipEnBase && clip_id < kEngKepClipEnBase + kKepMaxWords) {
            const KepWordRecord* w = kep->Word(clip_id - kEngKepClipEnBase);
            if (w) {
                sl = w->en_clip;
                matched = true;
            }
        } else if (clip_id >= kEngKepClipZhBase && clip_id < kEngKepClipZhBase + kKepMaxWords) {
            const KepWordRecord* w = kep->Word(clip_id - kEngKepClipZhBase);
            if (w) {
                sl = w->zh_clip;
                matched = true;
            }
        } else if (clip_id >= kEngKepClipQuizBase && clip_id < kEngKepClipQuizBase + kKepMaxWords) {
            const KepWordRecord* w = kep->Word(clip_id - kEngKepClipQuizBase);
            if (w) {
                sl = w->quiz_clip;
                matched = true;
            }
        }
        if (matched && sl.samples > 0 && sl.bytes > 0) {
            out->kep_ = kep;
            out->kep_slice_ = sl;
            out->samples = sl.samples;
            out->clip_id_ = clip_id;
            if (kep->AudioCodec() == kKepCodecImaAdpcm) {
                out->source = EnglishCardClip::Source::KepAdpcm;
                if (out->ResetAdpcm()) return true;
            } else {
                out->source = EnglishCardClip::Source::KepPcm;
                return true;
            }
            *out = EnglishCardClip{};
        }
    }

    // 2. Fallback to legacy KPS1 pack (/sdcard/sounds/english_cards.kps).
    if (pack && pack->Ready()) {
        SoundClipInfo info{};
        if (pack->FindVerified(clip_id, &info) && info.Samples() > 0) {
            out->source = EnglishCardClip::Source::Pack;
            out->samples = info.Samples();
            out->clip_id_ = clip_id;
            out->pack_ = pack;
            out->info_ = info;
            return true;
        }
    }

    // 3. Gentle marimba/chime synthesis fallback when no SD pack is present.
    out->source = EnglishCardClip::Source::Synth;
    out->samples = SynthTotalSamples(clip_id);
    out->clip_id_ = clip_id;
    return out->samples > 0;
}

size_t EnglishCardClip::Copy(size_t offset, int16_t* out, size_t max) {
    if (!out || max == 0 || offset >= samples) return 0;
    if (source == Source::KepAdpcm && kep_) {
        if (offset < adpcm_pos_) {
            if (!ResetAdpcm()) return 0;
        }
        const size_t left = samples - offset;
        const size_t want = left < max ? left : max;
        const size_t target_end = offset + want;

        // Decode chunked bytes from file to minimize ReadAt calls.
        uint8_t in_buf[256];
        size_t in_idx = 0;
        size_t in_len = 0;
        auto next_byte = [&](uint8_t* b) -> bool {
            if (in_idx >= in_len) {
                if (adpcm_byte_pos_ >= kep_slice_.bytes) return false;
                const uint32_t rem = kep_slice_.bytes - adpcm_byte_pos_;
                const size_t req = rem < sizeof(in_buf) ? rem : sizeof(in_buf);
                if (!kep_->ReadAudioBytes(kep_slice_, adpcm_byte_pos_, in_buf, req)) return false;
                adpcm_byte_pos_ += static_cast<uint32_t>(req);
                in_idx = 0;
                in_len = req;
            }
            *b = in_buf[in_idx++];
            return true;
        };

        size_t written = 0;
        while (adpcm_pos_ < target_end) {
            int16_t sample = 0;
            if (adpcm_pos_ == 0) {
                sample = static_cast<int16_t>(adpcm_predictor_);
            } else {
                uint8_t code = 0;
                if (!adpcm_high_nibble_) {
                    if (!next_byte(&adpcm_cur_byte_)) break;
                    code = static_cast<uint8_t>(adpcm_cur_byte_ & 0x0Fu);
                    adpcm_high_nibble_ = true;
                } else {
                    code = static_cast<uint8_t>((adpcm_cur_byte_ >> 4) & 0x0Fu);
                    adpcm_high_nibble_ = false;
                }
                const int32_t step = kImaStepTable[adpcm_step_index_];
                int32_t vpdiff = step >> 3;
                if (code & 4u) vpdiff += step;
                if (code & 2u) vpdiff += step >> 1;
                if (code & 1u) vpdiff += step >> 2;
                if (code & 8u) adpcm_predictor_ -= vpdiff;
                else adpcm_predictor_ += vpdiff;
                if (adpcm_predictor_ > 32767) adpcm_predictor_ = 32767;
                else if (adpcm_predictor_ < -32768) adpcm_predictor_ = -32768;
                adpcm_step_index_ += kImaIndexTable[code];
                if (adpcm_step_index_ < 0) adpcm_step_index_ = 0;
                else if (adpcm_step_index_ > 88) adpcm_step_index_ = 88;
                sample = static_cast<int16_t>(adpcm_predictor_);
            }
            if (adpcm_pos_ >= offset) {
                out[written++] = sample;
            }
            ++adpcm_pos_;
        }
        // Rewind unused buffered bytes in adpcm_byte_pos_ so next Copy() starts seamlessly.
        if (in_idx < in_len) {
            adpcm_byte_pos_ -= static_cast<uint32_t>(in_len - in_idx);
        }
        return written;
    }
    if (source == Source::KepPcm && kep_) {
        const size_t left = samples - offset;
        const size_t want = left < max ? left : max;
        return kep_->ReadAudioBytes(kep_slice_, static_cast<uint32_t>(offset * 2u), out, want * 2u)
                   ? want
                   : 0;
    }
    if (source == Source::Pack && pack_) {
        const size_t left = samples - offset;
        const size_t want = left < max ? left : max;
        return pack_->ReadPcm(info_, static_cast<uint32_t>(offset * 2u), out, want * 2u) ? want : 0;
    }
    if (source == Source::Synth) {
        return RenderSynthChime(clip_id_, offset, out, max);
    }
    return 0;
}

const char* EnglishClipSourceName(EnglishCardClip::Source source) {
    switch (source) {
        case EnglishCardClip::Source::KepAdpcm: return "kep_adpcm";
        case EnglishCardClip::Source::KepPcm:   return "kep_pcm";
        case EnglishCardClip::Source::Pack:     return "pack";
        case EnglishCardClip::Source::Synth:    return "synth";
        case EnglishCardClip::Source::None:     break;
    }
    return "none";
}

// ---- EnglishCardSession ----

uint32_t EnglishCardSession::NextRng() {
    uint32_t x = rng_ ? rng_ : 0x9E3779B9u;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    rng_ = x;
    return x;
}

void EnglishCardSession::EnsureSnapRing() {
    if (!snap_ring_) {
        snap_ring_.reset(new (std::nothrow) EnglishVisualSnap[kSnapRingSize]);
    }
}

void EnglishCardSession::ClosePack() {
    if (open_pack_) open_pack_->Close();
    if (open_file_) open_file_->Close();
    opened_deck_idx_ = -1;
}

const char* EnglishCardSession::ActiveSlug() const {
    if (shelf_mode_ && deck_idx_ < decks_.size()) {
        return decks_[deck_idx_].slug;
    }
    return EnglishCategoryName(category_);
}

uint16_t EnglishCardSession::ActiveWordIndex(uint8_t unit_local_idx) const {
    return static_cast<uint16_t>(static_cast<uint16_t>(unit_idx_) * kKepWordsPerUnit + unit_local_idx);
}

uint16_t EnglishCardSession::WordEnClipId(uint8_t unit_local_idx) const {
    if (UsingKepPack()) {
        return static_cast<uint16_t>(kEngKepClipEnBase + ActiveWordIndex(unit_local_idx));
    }
    const EnglishWordEntry* w = EnglishWordAt(category_, unit_local_idx);
    return w ? w->en_clip_id : 0;
}

uint16_t EnglishCardSession::WordZhClipId(uint8_t unit_local_idx) const {
    if (UsingKepPack()) {
        return static_cast<uint16_t>(kEngKepClipZhBase + ActiveWordIndex(unit_local_idx));
    }
    const EnglishWordEntry* w = EnglishWordAt(category_, unit_local_idx);
    return w ? w->zh_clip_id : 0;
}

uint16_t EnglishCardSession::WordQuizClipId(uint8_t unit_local_idx) const {
    if (UsingKepPack()) {
        return static_cast<uint16_t>(kEngKepClipQuizBase + ActiveWordIndex(unit_local_idx));
    }
    const EnglishWordEntry* w = EnglishWordAt(category_, unit_local_idx);
    return w ? w->quiz_clip_id : 0;
}

bool EnglishCardSession::OpenDeckPack(uint8_t idx) {
    if (idx >= decks_.size()) return false;
    if (opened_deck_idx_ == static_cast<int>(idx) &&
        (!decks_[idx].is_kep || (open_pack_ && open_pack_->Ready()))) {
        return true;
    }
    ClosePack();
    const EnglishDeckSummary& d = decks_[idx];
    if (!d.is_kep) {
        category_ = d.fallback_cat;
        unit_count_ = 1;
        unit_words_ = kEnglishWordsPerCategory;
        opened_deck_idx_ = idx;
        return true;
    }
    if (!open_file_) open_file_.reset(new (std::nothrow) SoundPackFilePort());
    if (!open_pack_) open_pack_.reset(new (std::nothrow) EnglishPackReader());
    if (!open_file_ || !open_pack_) return false;
    if (!open_file_->Open(english_dir_, d.pack_id, "kep") || !open_pack_->Open(*open_file_)) {
        ClosePack();
        return false;
    }
    unit_count_ = open_pack_->UnitCount();
    opened_deck_idx_ = idx;
    return true;
}

bool EnglishCardSession::Start(EnglishCategory category, uint32_t seed, uint32_t now_ms,
                               EnglishCardOutput* out) {
    if (static_cast<size_t>(category) >= kEnglishCategoryCount) return false;
    EnsureSnapRing();
    ClosePack();
    decks_.clear();
    shelf_mode_ = false;
    english_dir_[0] = '\0';
    progress_ = &local_progress_;
    category_ = category;
    deck_idx_ = static_cast<uint8_t>(category);
    unit_idx_ = 0;
    unit_count_ = 1;
    unit_words_ = kEnglishWordsPerCategory;
    mode_ = Mode::Browse;
    card_index_ = 0;
    zh_shown_ = false;
    intro_pending_ = false;
    rng_ = seed ? seed : 0x517CC1B7u;
    last_input_ms_ = now_ms;
    quiz_round_idx_ = 0;
    quiz_phase_ = QuizPhase::Asking;
    quiz_feedback_ = GameFeedback::None;
    result_ = GameResult{};
    result_.game_id = EnglishGameId(category);
    PublishSnap();
    if (out) {
        *out = EnglishCardOutput{};
        out->redraw = true;
        out->stop_audio = true;
        out->play_clip = WordEnClipId(0);
    }
    return true;
}

bool EnglishCardSession::StartShelf(const char* english_dir, EnglishProgressStore* progress,
                                    uint32_t seed, uint32_t now_ms, EnglishCardOutput* out) {
    EnsureSnapRing();
    ClosePack();
    shelf_mode_ = true;
    CopyStr(english_dir_, sizeof(english_dir_), english_dir ? english_dir : "");
    progress_ = progress ? progress : &local_progress_;
    if (english_dir_[0]) {
        progress_->Load(english_dir_);
    }

    decks_.clear();
    if (english_dir_[0]) {
        ScanEnglishDecks(english_dir_, &decks_);
    }
    if (decks_.empty()) {
        // Offline / no-SD fallback: populate shelf from the 6 built-in ROM categories.
        for (uint8_t c = 0; c < kEnglishCategoryCount; ++c) {
            const auto cat = static_cast<EnglishCategory>(c);
            EnglishDeckSummary s{};
            s.is_kep = false;
            s.fallback_cat = cat;
            s.category_order = static_cast<uint16_t>(c + 1);
            s.word_count = kEnglishWordsPerCategory;
            s.unit_count = 1;
            CopyStr(s.pack_id, sizeof(s.pack_id), EnglishCategoryName(cat));
            CopyStr(s.slug, sizeof(s.slug), EnglishCategoryName(cat));
            CopyStr(s.title_en, sizeof(s.title_en), EnglishCategoryTitleEn(cat));
            decks_.push_back(s);
        }
    }

    if (deck_idx_ >= decks_.size()) deck_idx_ = 0;
    rng_ = seed ? seed : 0x517CC1B7u;
    last_input_ms_ = now_ms;
    result_ = GameResult{};
    result_.game_id = kEnglishBaseGameId;
    EnterCategorySelect(now_ms, out);
    return true;
}

void EnglishCardSession::EnterCategorySelect(uint32_t now_ms, EnglishCardOutput* out) {
    mode_ = Mode::CategorySelect;
    last_input_ms_ = now_ms;
    OpenDeckPack(deck_idx_);
    intro_pending_ = false;
    PublishSnap();
    if (out) {
        *out = EnglishCardOutput{};
        out->redraw = true;
        out->stop_audio = true;
        out->play_clip = UsingKepPack() ? kEngKepClipIntro : 0;
    }
}

void EnglishCardSession::EnterUnitSelect(uint32_t now_ms, EnglishCardOutput* out) {
    OpenDeckPack(deck_idx_);
    const char* slug = ActiveSlug();
    unit_count_ = UsingKepPack() ? open_pack_->UnitCount() : 1;
    if (unit_count_ <= 1) {
        EnterBrowseUnit(0, now_ms, out);
        return;
    }
    uint8_t saved = progress_ ? progress_->LastUnit(slug) : 0;
    if (saved >= unit_count_) saved = 0;
    unit_idx_ = saved;
    mode_ = Mode::UnitSelect;
    intro_pending_ = false;
    last_input_ms_ = now_ms;
    PublishSnap();
    if (out) {
        *out = EnglishCardOutput{};
        out->redraw = true;
        out->stop_audio = true;
        out->tone_clip = kGameTonePrompt;
    }
}

void EnglishCardSession::EnterBrowseUnit(uint8_t unit_idx, uint32_t now_ms, EnglishCardOutput* out) {
    OpenDeckPack(deck_idx_);
    if (UsingKepPack()) {
        unit_count_ = open_pack_->UnitCount();
        unit_idx_ = unit_idx < unit_count_ ? unit_idx : 0;
        const size_t start = static_cast<size_t>(unit_idx_) * kKepWordsPerUnit;
        const size_t rem = open_pack_->WordCount() > start ? (open_pack_->WordCount() - start) : 0;
        unit_words_ = static_cast<uint8_t>(rem > kKepWordsPerUnit ? kKepWordsPerUnit : rem);
        if (progress_) {
            progress_->SetLastUnit(ActiveSlug(), unit_idx_);
            if (english_dir_[0]) progress_->Save(english_dir_);
        }
    } else {
        unit_count_ = 1;
        unit_idx_ = 0;
        unit_words_ = kEnglishWordsPerCategory;
    }
    mode_ = Mode::Browse;
    card_index_ = 0;
    zh_shown_ = false;
    intro_pending_ = false;
    last_input_ms_ = now_ms;
    PublishSnap();
    if (out) {
        *out = EnglishCardOutput{};
        out->redraw = true;
        out->stop_audio = true;
        out->play_clip = WordEnClipId(0);
    }
}

void EnglishCardSession::StartQuiz(uint32_t now_ms, EnglishCardOutput* out) {
    const uint8_t n = unit_words_ >= 3 ? unit_words_ : 3;
    std::array<uint8_t, kKepWordsPerUnit> pool{};
    for (uint8_t i = 0; i < n; ++i) pool[i] = i;
    for (size_t i = n - 1; i > 0; --i) {
        const size_t j = NextRng() % (i + 1);
        const uint8_t tmp = pool[i];
        pool[i] = pool[j];
        pool[j] = tmp;
    }
    for (uint8_t r = 0; r < kQuizRounds; ++r) {
        const uint8_t target = pool[r % n];
        uint8_t d1 = static_cast<uint8_t>((target + 1 + (NextRng() % (n - 1))) % n);
        uint8_t d2 = static_cast<uint8_t>((target + 1 + (NextRng() % (n - 1))) % n);
        while (d2 == target || d2 == d1) {
            d2 = static_cast<uint8_t>((d2 + 1) % n);
        }
        const uint8_t slot = static_cast<uint8_t>(NextRng() % 3);
        QuizRound qr{};
        qr.target_word = target;
        qr.correct_slot = slot;
        uint8_t di = 0;
        const uint8_t dists[2] = {d1, d2};
        for (uint8_t s = 0; s < 3; ++s) {
            qr.option_words[s] = (s == slot) ? target : dists[di++];
        }
        quiz_rounds_[r] = qr;
    }
    mode_ = Mode::Quiz;
    quiz_round_idx_ = 0;
    result_ = GameResult{};
    result_.game_id = shelf_mode_ ? static_cast<uint16_t>(kEnglishBaseGameId + (deck_idx_ % 6))
                                  : EnglishGameId(category_);
    result_.rounds = kQuizRounds;
    BeginQuizRound(now_ms, out);
}

void EnglishCardSession::BeginQuizRound(uint32_t now_ms, EnglishCardOutput* out) {
    quiz_phase_ = QuizPhase::Asking;
    quiz_feedback_ = GameFeedback::None;
    quiz_tries_ = 0;
    quiz_repeated_ = false;
    quiz_choice_.Reset(3);
    last_input_ms_ = now_ms;
    phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRepeatPromptMs);
    PublishSnap();
    if (out) {
        out->redraw = true;
        out->stop_audio = true;
        out->play_clip = WordQuizClipId(quiz_rounds_[quiz_round_idx_].target_word);
    }
}

void EnglishCardSession::Finish(GameEnd end, EnglishCardOutput* out) {
    mode_ = Mode::Done;
    intro_pending_ = false;
    result_.end = end;
    if (out) {
        out->stop_audio = true;
        out->finished = true;
        if (end == GameEnd::Completed) {
            out->quiz_completed = true;
            out->play_clip = kEngClipQuizDone;
        }
    }
}

void EnglishCardSession::PublishSnap() {
    EnsureSnapRing();
    if (!snap_ring_) return;
    ++snap_seq_;
    EnglishVisualSnap& s = snap_ring_[snap_seq_ & (kSnapRingSize - 1)];
    s = EnglishVisualSnap{};

    if (mode_ == Mode::CategorySelect) {
        s.view_mode = EnglishViewMode::CategorySelect;
        const uint8_t total = static_cast<uint8_t>(decks_.size());
        CopyStr(s.title_zh_fallback, sizeof(s.title_zh_fallback), "学英语");
        std::snprintf(s.header_ascii, sizeof(s.header_ascii), "%u / %u",
                      static_cast<unsigned>(deck_idx_ + 1), static_cast<unsigned>(total));
        if (deck_idx_ < total) {
            const EnglishDeckSummary& cur = decks_[deck_idx_];
            s.hero_present = true;
            CopyStr(s.hero_title_en, sizeof(s.hero_title_en), cur.title_en);
            std::snprintf(s.hero_sub_en, sizeof(s.hero_sub_en), "%u Words",
                          static_cast<unsigned>(cur.word_count));
            if (cur.is_kep && UsingKepPack()) {
                s.has_hero_bits = true;
                std::memcpy(s.hero_bits, open_pack_->CoverHeroBits(), kKepHeroBytes);
            } else {
                s.hero_fallback_art = FallbackMenuArtForCategory(cur.fallback_cat);
            }
        }
        const uint8_t visible = total < 3 ? total : 3;
        uint8_t first = 0;
        if (total > 3 && deck_idx_ > 0) {
            first = (deck_idx_ + 1 >= total) ? static_cast<uint8_t>(total - 3)
                                             : static_cast<uint8_t>(deck_idx_ - 1);
        }
        s.rail_count = visible;
        s.rail_highlight = static_cast<uint8_t>(deck_idx_ - first);
        for (uint8_t i = 0; i < visible; ++i) {
            const EnglishDeckSummary& d = decks_[first + i];
            EnglishCardThumb& c = s.rail_cards[i];
            c.present = true;
            const uint8_t done = progress_ ? progress_->CompletedCount(d.slug, d.unit_count) : 0;
            c.starred = (d.unit_count > 0 && done >= d.unit_count);
            if (d.unit_count > 1) {
                std::snprintf(c.top_ascii, sizeof(c.top_ascii), "%u/%u",
                              static_cast<unsigned>(done), static_cast<unsigned>(d.unit_count));
            }
            if (d.is_kep) {
                c.has_art_bits = true;
                std::memcpy(c.art_bits, d.cover_card_bits, kKepCardBytes);
                c.has_zh_bits = true;
                c.zh_w = d.title_zh_w;
                std::memcpy(c.zh_bits, d.title_zh_bits, kKepTitleZhBytes);
            } else {
                c.fallback_art = FallbackMenuArtForCategory(d.fallback_cat);
                CopyStr(c.zh_fallback, sizeof(c.zh_fallback),
                        EnglishCategoryTitleZh(d.fallback_cat));
            }
        }
        cur_snap_ = &s;
        return;
    }

    if (mode_ == Mode::UnitSelect) {
        s.view_mode = EnglishViewMode::UnitSelect;
        const char* slug = ActiveSlug();
        const uint32_t mask = progress_ ? progress_->CompletedMask(slug) : 0;
        if (UsingKepPack()) {
            s.has_title_zh_bits = true;
            s.title_zh_w = open_pack_->TitleZhW();
            std::memcpy(s.title_zh_bits, open_pack_->TitleZhBits(), kKepTitleZhBytes);
        } else {
            CopyStr(s.title_zh_fallback, sizeof(s.title_zh_fallback),
                    EnglishCategoryTitleZh(category_));
        }
        std::snprintf(s.header_ascii, sizeof(s.header_ascii), "Unit %u / %u",
                      static_cast<unsigned>(unit_idx_ + 1), static_cast<unsigned>(unit_count_));

        // Upper hero preview shows highlighted unit's first word illustration + range.
        const size_t start_word = static_cast<size_t>(unit_idx_) * kKepWordsPerUnit;
        const size_t total_w = UsingKepPack() ? open_pack_->WordCount() : kEnglishWordsPerCategory;
        const size_t end_word =
            (start_word + kKepWordsPerUnit < total_w) ? (start_word + kKepWordsPerUnit) : total_w;
        s.hero_present = true;
        std::snprintf(s.hero_title_en, sizeof(s.hero_title_en), "Unit %u",
                      static_cast<unsigned>(unit_idx_ + 1));
        std::snprintf(s.hero_sub_en, sizeof(s.hero_sub_en), "Words %u - %u",
                      static_cast<unsigned>(start_word + 1), static_cast<unsigned>(end_word));
        if (UsingKepPack() && start_word < open_pack_->WordCount()) {
            s.has_hero_bits = open_pack_->ReadWordVisual(start_word, s.hero_bits, nullptr, nullptr);
        }

        const uint8_t visible = unit_count_ < 3 ? unit_count_ : 3;
        uint8_t first = 0;
        if (unit_count_ > 3 && unit_idx_ > 0) {
            first = (unit_idx_ + 1 >= unit_count_) ? static_cast<uint8_t>(unit_count_ - 3)
                                                   : static_cast<uint8_t>(unit_idx_ - 1);
        }
        s.rail_count = visible;
        s.rail_highlight = static_cast<uint8_t>(unit_idx_ - first);
        for (uint8_t i = 0; i < visible; ++i) {
            const uint8_t u = static_cast<uint8_t>(first + i);
            EnglishCardThumb& c = s.rail_cards[i];
            c.present = true;
            c.starred = (u < 32) && ((mask & (1u << u)) != 0);
            std::snprintf(c.bot_ascii, sizeof(c.bot_ascii), "Unit %u", static_cast<unsigned>(u + 1));
            const size_t u_start = static_cast<size_t>(u) * kKepWordsPerUnit;
            const size_t u_cnt = (u_start + kKepWordsPerUnit <= total_w) ? kKepWordsPerUnit
                                 : (total_w > u_start ? total_w - u_start : 0);
            std::snprintf(c.top_ascii, sizeof(c.top_ascii), "%uW", static_cast<unsigned>(u_cnt));
            if (UsingKepPack() && u_start < open_pack_->WordCount()) {
                c.has_art_bits = open_pack_->ReadWordCardArt(u_start, c.art_bits);
            }
        }
        cur_snap_ = &s;
        return;
    }

    if (mode_ == Mode::Browse) {
        s.view_mode = EnglishViewMode::Browse;
        s.deck_words = unit_words_;
        s.deck_cursor = card_index_;
        s.is_quiz_card = (card_index_ >= unit_words_);
        s.zh_active = zh_shown_ && !s.is_quiz_card;
        if (UsingKepPack()) {
            s.has_title_zh_bits = true;
            s.title_zh_w = open_pack_->TitleZhW();
            std::memcpy(s.title_zh_bits, open_pack_->TitleZhBits(), kKepTitleZhBytes);
        } else {
            CopyStr(s.title_zh_fallback, sizeof(s.title_zh_fallback),
                    EnglishCategoryTitleZh(category_));
        }
        if (!s.is_quiz_card) {
            if (unit_count_ > 1) {
                std::snprintf(s.header_ascii, sizeof(s.header_ascii), "U%u  %u / %u",
                              static_cast<unsigned>(unit_idx_ + 1),
                              static_cast<unsigned>(card_index_ + 1),
                              static_cast<unsigned>(unit_words_));
            } else {
                std::snprintf(s.header_ascii, sizeof(s.header_ascii), "%u / %u",
                              static_cast<unsigned>(card_index_ + 1),
                              static_cast<unsigned>(unit_words_));
            }
            if (UsingKepPack()) {
                const uint16_t wi = ActiveWordIndex(card_index_);
                const KepWordRecord* w = open_pack_->Word(wi);
                if (w) {
                    s.hero_present = true;
                    CopyStr(s.word_en, sizeof(s.word_en), w->word_en);
                    CopyStr(s.sub_en, sizeof(s.sub_en), w->sub_en);
                    s.word_zh_w = w->zh_w;
                    if (open_pack_->ReadWordVisual(wi, s.hero_bits, nullptr, s.word_zh_bits)) {
                        s.has_hero_bits = true;
                        s.has_word_zh_bits = (w->zh_w > 0);
                    }
                }
            } else {
                const EnglishWordEntry* w = EnglishWordAt(category_, card_index_);
                if (w) {
                    s.hero_present = true;
                    s.hero_fallback_art = w->art;
                    CopyStr(s.word_en, sizeof(s.word_en), w->word_en);
                    CopyStr(s.word_zh_fallback, sizeof(s.word_zh_fallback), w->word_zh);
                }
            }
        }
        cur_snap_ = &s;
        return;
    }

    if (mode_ == Mode::Quiz) {
        s.view_mode = EnglishViewMode::Quiz;
        const QuizRound& qr = quiz_rounds_[quiz_round_idx_];
        s.quiz_round = static_cast<uint8_t>(quiz_round_idx_ + 1);
        s.quiz_rounds = kQuizRounds;
        s.quiz_feedback = quiz_feedback_;
        s.rail_count = 3;
        s.rail_highlight = quiz_choice_.Index();
        std::snprintf(s.header_ascii, sizeof(s.header_ascii), "Quiz  %u / %u",
                      static_cast<unsigned>(s.quiz_round), static_cast<unsigned>(s.quiz_rounds));

        // On Right or Reveal, populate target word's English & Chinese so upper card reveals it!
        if (quiz_feedback_ == GameFeedback::Right || quiz_feedback_ == GameFeedback::Reveal) {
            if (UsingKepPack()) {
                const uint16_t twi = ActiveWordIndex(qr.target_word);
                const KepWordRecord* tw = open_pack_->Word(twi);
                if (tw) {
                    CopyStr(s.word_en, sizeof(s.word_en), tw->word_en);
                    s.word_zh_w = tw->zh_w;
                    if (open_pack_->ReadWordVisual(twi, nullptr, nullptr, s.word_zh_bits)) {
                        s.has_word_zh_bits = (tw->zh_w > 0);
                    }
                }
            } else {
                const EnglishWordEntry* tw = EnglishWordAt(category_, qr.target_word);
                if (tw) {
                    CopyStr(s.word_en, sizeof(s.word_en), tw->word_en);
                    CopyStr(s.word_zh_fallback, sizeof(s.word_zh_fallback), tw->word_zh);
                }
            }
        }

        for (uint8_t i = 0; i < 3; ++i) {
            EnglishCardThumb& c = s.rail_cards[i];
            c.present = true;
            if (UsingKepPack()) {
                const uint16_t wi = ActiveWordIndex(qr.option_words[i]);
                c.has_art_bits = open_pack_->ReadWordCardArt(wi, c.art_bits);
            } else {
                const EnglishWordEntry* ow = EnglishWordAt(category_, qr.option_words[i]);
                c.fallback_art = ow ? ow->art : 0;
            }
        }
        cur_snap_ = &s;
    }
}

EnglishCardOutput EnglishCardSession::Input(GameInput input, uint32_t now_ms) {
    EnglishCardOutput out{};
    if (!Active()) return out;
    last_input_ms_ = now_ms;

    if (mode_ == Mode::CategorySelect) {
        const uint8_t n = static_cast<uint8_t>(decks_.size());
        if (n == 0) {
            Finish(GameEnd::Home, &out);
            return out;
        }
        switch (input) {
            case GameInput::Up:
            case GameInput::Down:
                deck_idx_ = input == GameInput::Up
                                ? static_cast<uint8_t>((deck_idx_ + n - 1) % n)
                                : static_cast<uint8_t>((deck_idx_ + 1) % n);
                OpenDeckPack(deck_idx_);
                PublishSnap();
                out.redraw = true;
                out.stop_audio = true;
                out.tone_clip = kGameTonePrompt;
                intro_pending_ = UsingKepPack();
                intro_due_ms_ = now_ms + SelfTestClock::Scaled(kIntroSettleMs);
                break;
            case GameInput::Press:
                EnterUnitSelect(now_ms, &out);
                break;
            case GameInput::Long:
                Finish(GameEnd::Home, &out);
                break;
        }
        return out;
    }

    if (mode_ == Mode::UnitSelect) {
        const uint8_t n = unit_count_ > 0 ? unit_count_ : 1;
        switch (input) {
            case GameInput::Up:
            case GameInput::Down:
                unit_idx_ = input == GameInput::Up
                                ? static_cast<uint8_t>((unit_idx_ + n - 1) % n)
                                : static_cast<uint8_t>((unit_idx_ + 1) % n);
                if (progress_) progress_->SetLastUnit(ActiveSlug(), unit_idx_);
                PublishSnap();
                out.redraw = true;
                out.tone_clip = kGameTonePrompt;
                break;
            case GameInput::Press:
                EnterBrowseUnit(unit_idx_, now_ms, &out);
                break;
            case GameInput::Long:
                EnterCategorySelect(now_ms, &out);
                break;
        }
        return out;
    }

    if (mode_ == Mode::Browse) {
        const uint8_t slots = static_cast<uint8_t>(unit_words_ + 1);
        switch (input) {
            case GameInput::Up:
            case GameInput::Down: {
                card_index_ = input == GameInput::Up
                                  ? static_cast<uint8_t>((card_index_ + slots - 1) % slots)
                                  : static_cast<uint8_t>((card_index_ + 1) % slots);
                zh_shown_ = false;
                PublishSnap();
                out.redraw = true;
                out.stop_audio = true;
                out.play_clip = (card_index_ < unit_words_) ? WordEnClipId(card_index_)
                                                            : kEngClipQuizInvite;
                break;
            }
            case GameInput::Press: {
                if (card_index_ >= unit_words_) {
                    StartQuiz(now_ms, &out);
                } else {
                    zh_shown_ = !zh_shown_;
                    PublishSnap();
                    out.redraw = true;
                    out.stop_audio = true;
                    out.play_clip = zh_shown_ ? WordZhClipId(card_index_)
                                              : WordEnClipId(card_index_);
                }
                break;
            }
            case GameInput::Long:
                if (shelf_mode_) {
                    if (unit_count_ >= 2) EnterUnitSelect(now_ms, &out);
                    else EnterCategorySelect(now_ms, &out);
                } else {
                    Finish(GameEnd::Home, &out);
                }
                break;
        }
        return out;
    }

    // Quiz mode
    if (input == GameInput::Long) {
        mode_ = Mode::Browse;
        card_index_ = 0;
        zh_shown_ = false;
        PublishSnap();
        out.redraw = true;
        out.stop_audio = true;
        out.play_clip = WordEnClipId(0);
        return out;
    }

    if (quiz_phase_ != QuizPhase::Asking) return out;

    const QuizRound& qr = quiz_rounds_[quiz_round_idx_];
    if (input == GameInput::Up || input == GameInput::Down) {
        if (quiz_choice_.Move(input == GameInput::Up ? -1 : 1)) {
            PublishSnap();
            out.redraw = true;
            if (!UsingKepPack()) {
                const EnglishWordEntry* opt =
                    EnglishWordAt(category_, qr.option_words[quiz_choice_.Index()]);
                out.tone_clip = opt ? GameArtTone(opt->art) : kGameTonePrompt;
            } else {
                out.tone_clip = kGameTonePrompt;
            }
        }
        return out;
    }

    // Short Press: submit answer
    if (quiz_choice_.Index() == qr.correct_slot) {
        ++result_.correct;
        ++result_.played;
        quiz_phase_ = QuizPhase::Right;
        quiz_feedback_ = GameFeedback::Right;
        phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRightMs);
        PublishSnap();
        out.redraw = true;
        out.right = true;
        out.stop_audio = true;
        out.tone_clip = kGameClipRight;
        out.play_clip = WordEnClipId(qr.target_word);
        if (out.play_clip == 0) out.play_clip = kEngClipQuizRight;
        out.clip_after_tone = true;
        return out;
    }

    ++quiz_tries_;
    if (quiz_tries_ < kMaxTries) {
        quiz_feedback_ = GameFeedback::TryAgain;
        quiz_repeated_ = false;
        phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRepeatPromptMs);
        PublishSnap();
        out.redraw = true;
        out.stop_audio = true;
        out.tone_clip = kGameClipTryAgain;
        out.play_clip = WordQuizClipId(qr.target_word);
        if (out.play_clip == 0) out.play_clip = kEngClipQuizTryAgain;
        out.clip_after_tone = true;
        return out;
    }

    // Second miss: reveal the right card and play its English word so the child learns.
    ++result_.played;
    quiz_phase_ = QuizPhase::Reveal;
    quiz_feedback_ = GameFeedback::Reveal;
    quiz_choice_.Reset(3, qr.correct_slot);
    phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRevealMs);
    PublishSnap();
    out.redraw = true;
    out.stop_audio = true;
    out.tone_clip = kGameClipReveal;
    out.play_clip = WordEnClipId(qr.target_word);
    if (out.play_clip == 0) out.play_clip = kEngClipQuizReveal;
    out.clip_after_tone = true;
    return out;
}

EnglishCardOutput EnglishCardSession::Tick(uint32_t now_ms) {
    EnglishCardOutput out{};
    if (!Active()) return out;

    if (mode_ == Mode::CategorySelect && intro_pending_ && Reached(now_ms, intro_due_ms_)) {
        intro_pending_ = false;
        if (UsingKepPack()) {
            out.play_clip = kEngKepClipIntro;
        }
        return out;
    }

    if (mode_ == Mode::Quiz && (quiz_phase_ == QuizPhase::Right || quiz_phase_ == QuizPhase::Reveal)) {
        if (Reached(now_ms, phase_until_ms_)) {
            ++quiz_round_idx_;
            if (quiz_round_idx_ >= kQuizRounds) {
                if (progress_) {
                    progress_->MarkUnitCompleted(ActiveSlug(), unit_idx_, unit_count_);
                    if (english_dir_[0]) progress_->Save(english_dir_);
                }
                if (shelf_mode_ && unit_count_ >= 2) {
                    // Return smoothly to UnitSelect highlighting the next unit!
                    EnterUnitSelect(now_ms, &out);
                    out.quiz_completed = true;
                    out.tone_clip = 0;
                    out.play_clip = kEngClipQuizDone;
                } else {
                    Finish(GameEnd::Completed, &out);
                }
            } else {
                BeginQuizRound(now_ms, &out);
            }
        }
        return out;
    }

    if (Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kIdleExitMs))) {
        Finish(GameEnd::Idle, &out);
        return out;
    }

    if (mode_ == Mode::Quiz && quiz_phase_ == QuizPhase::Asking && !quiz_repeated_ &&
        Reached(now_ms, phase_until_ms_)) {
        quiz_repeated_ = true;
        out.play_clip = WordQuizClipId(quiz_rounds_[quiz_round_idx_].target_word);
    }
    return out;
}

void EnglishCardSession::Interrupt() {
    if (!Active()) return;
    mode_ = Mode::Done;
    intro_pending_ = false;
    result_.end = GameEnd::Interrupted;
}

GameView EnglishCardSession::View() const {
    GameView v{};
    if (!Active()) return v;
    v.sound = kSoundEnglish;
    v.eng_snap = cur_snap_;
    v.eng_token = snap_seq_;

    if (mode_ == Mode::CategorySelect) {
        v.sd = static_cast<uint8_t>(EnglishViewMode::CategorySelect);
        v.sa = deck_idx_;
        v.sb = cur_snap_ ? cur_snap_->rail_highlight : 0;
        v.sc = 0;
        return v;
    }
    if (mode_ == Mode::UnitSelect) {
        v.sd = static_cast<uint8_t>(EnglishViewMode::UnitSelect);
        v.sa = deck_idx_;
        v.sb = unit_idx_;
        v.sc = 0;
        return v;
    }
    if (mode_ == Mode::Browse) {
        v.sd = static_cast<uint8_t>(EnglishViewMode::Browse);
        v.sa = shelf_mode_ ? deck_idx_ : static_cast<uint8_t>(category_);
        v.sb = card_index_;
        v.sc = zh_shown_ ? 1 : 0;
        return v;
    }

    // Quiz mode
    const QuizRound& qr = quiz_rounds_[quiz_round_idx_];
    v.sd = static_cast<uint8_t>(EnglishViewMode::Quiz);
    v.sa = shelf_mode_ ? deck_idx_ : static_cast<uint8_t>(category_);
    v.sb = quiz_round_idx_;
    v.sc = quiz_choice_.Index();
    v.round = static_cast<uint8_t>(quiz_round_idx_ + 1);
    v.rounds = kQuizRounds;
    v.option_count = 3;
    v.highlight = quiz_choice_.Index();
    v.feedback = quiz_feedback_;
    v.question_art = static_cast<uint16_t>(GameArt::Listen);
    if (!UsingKepPack()) {
        for (uint8_t s = 0; s < 3; ++s) {
            const EnglishWordEntry* w = EnglishWordAt(category_, qr.option_words[s]);
            v.options[s] = w ? w->art : 0;
        }
    }
    return v;
}

}  // namespace kid_app
