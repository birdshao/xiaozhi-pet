#include "kid_app/english_cards.h"
#include "kid_app/memory_store.h"
#include "kid_app/pet_atomic_ledger.h"
#include "kid_app/scene_model.h"
#include "kid_app/sound_pack_reader.h"
#include "kid_app/sound_view.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <iostream>
#include <set>
#include <string>
#include <vector>

using namespace kid_app;
namespace fs = std::filesystem;

namespace {

class MemFile final : public StoryPackFile {
public:
    explicit MemFile(std::vector<uint8_t> data) : data_(std::move(data)) {}
    uint64_t Size() const override { return data_.size(); }
    bool ReadAt(uint32_t offset, void* out, size_t size) override {
        if (!out || offset > data_.size() || size > data_.size() - offset) return false;
        std::memcpy(out, data_.data() + offset, size);
        return true;
    }

private:
    std::vector<uint8_t> data_;
};

void PushU16(std::vector<uint8_t>& b, uint16_t v) {
    b.push_back(static_cast<uint8_t>(v & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
}
void PushU32(std::vector<uint8_t>& b, uint32_t v) {
    b.push_back(static_cast<uint8_t>(v & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 16) & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 24) & 0xFF));
}
void PushFixed(std::vector<uint8_t>& b, const char* s, size_t len) {
    const size_t n = std::strlen(s);
    for (size_t i = 0; i < len; ++i) b.push_back(i < n ? static_cast<uint8_t>(s[i]) : 0);
}

std::vector<uint8_t> BuildKps1(const std::vector<std::pair<uint16_t, std::vector<int16_t>>>& clips) {
    const uint32_t data_off = SoundPackReader::kHeaderBytes +
                              static_cast<uint32_t>(clips.size()) * SoundPackReader::kRecordBytes;
    std::vector<uint8_t> table;
    std::vector<uint8_t> payload;
    uint32_t cur = data_off;
    for (const auto& kv : clips) {
        const uint32_t bytes = static_cast<uint32_t>(kv.second.size() * sizeof(int16_t));
        const auto* raw = reinterpret_cast<const uint8_t*>(kv.second.data());
        const uint32_t crc = SoundPackReader::Crc32(raw, bytes);
        PushU16(table, kv.first);
        PushU16(table, 0);
        PushU32(table, cur);
        PushU32(table, bytes);
        PushU32(table, crc);
        payload.insert(payload.end(), raw, raw + bytes);
        while (payload.size() & 3u) payload.push_back(0);
        cur = data_off + static_cast<uint32_t>(payload.size());
    }
    std::vector<uint8_t> head;
    head.insert(head.end(), {'K', 'P', 'S', '1'});
    PushU16(head, 1);
    PushU16(head, static_cast<uint16_t>(clips.size()));
    PushU32(head, SoundPackReader::kSampleRate);
    PushU32(head, 1);
    PushU32(head, data_off);
    PushU32(head, data_off + static_cast<uint32_t>(payload.size()));
    PushU32(head, SoundPackReader::Crc32(table.data(), table.size()));
    PushU32(head, SoundPackReader::Crc32(head.data(), head.size()));
    std::vector<uint8_t> out = head;
    out.insert(out.end(), table.begin(), table.end());
    out.insert(out.end(), payload.begin(), payload.end());
    return out;
}

// Build a synthetic KEP1 pack using 4-bit IMA ADPCM audio (matching tools/english_pack.py).
std::vector<uint8_t> MakeAdpcmSine(size_t samples) {
    // Valid 4-byte IMA ADPCM header (predictor=1200, step_index=12) + alternating nibbles.
    std::vector<uint8_t> out(4 + (samples / 2), 0);
    const int16_t pred = 1200;
    out[0] = static_cast<uint8_t>(pred & 0xFF);
    out[1] = static_cast<uint8_t>((pred >> 8) & 0xFF);
    out[2] = 12;
    out[3] = 0;
    for (size_t i = 4; i < out.size(); ++i) {
        out[i] = static_cast<uint8_t>((i & 1u) ? 0x3A : 0xB2);
    }
    return out;
}

std::vector<uint8_t> BuildKep1(uint16_t order, const char* slug, const char* title_en,
                               uint16_t word_count) {
    std::vector<uint8_t> hdr;
    hdr.insert(hdr.end(), {'K', 'E', 'P', '1'});
    PushU16(hdr, kKepVersion);
    PushU16(hdr, order);
    PushU16(hdr, word_count);
    PushU16(hdr, kKepCodecImaAdpcm);
    PushU32(hdr, 1);
    PushFixed(hdr, slug, 24);
    PushFixed(hdr, title_en, 24);
    assert(hdr.size() == kKepHeaderBytes);

    const uint32_t payload_base = kKepDirectoryOffset + static_cast<uint32_t>(word_count) * kKepWordRecBytes;
    std::vector<uint8_t> payload;
    auto append_blob = [&](const std::vector<uint8_t>& blob, uint32_t* off_out, uint32_t* crc_out) {
        *off_out = payload_base + static_cast<uint32_t>(payload.size());
        *crc_out = EnglishPackCrc32(blob.data(), blob.size());
        payload.insert(payload.end(), blob.begin(), blob.end());
        while (payload.size() & 3u) payload.push_back(0);
    };
    auto append_audio = [&](size_t samples) -> EngAudioSlice {
        const auto adpcm = MakeAdpcmSine(samples);
        EngAudioSlice sl{};
        sl.bytes = static_cast<uint32_t>(adpcm.size());
        sl.samples = static_cast<uint32_t>(samples);
        append_blob(adpcm, &sl.offset, &sl.crc32);
        return sl;
    };
    auto push_slice = [](std::vector<uint8_t>& b, const EngAudioSlice& s) {
        PushU32(b, s.offset);
        PushU32(b, s.bytes);
        PushU32(b, s.samples);
        PushU32(b, s.crc32);
    };

    const EngAudioSlice intro = append_audio(600);
    EngAudioSlice cues[5];
    for (int i = 0; i < 5; ++i) cues[i] = append_audio(480);

    std::vector<uint8_t> word_table;
    for (uint16_t i = 0; i < word_count; ++i) {
        std::vector<uint8_t> art(kKepWordArtBytes, static_cast<uint8_t>(0x3C + (i & 7)));
        uint32_t art_off = 0, art_crc = 0;
        append_blob(art, &art_off, &art_crc);
        const EngAudioSlice en_sl = append_audio(720);
        const EngAudioSlice zh_sl = append_audio(480);
        const EngAudioSlice qz_sl = append_audio(600);

        char wen[24], sub[40];
        std::snprintf(wen, sizeof(wen), "Word%u", static_cast<unsigned>(i + 1));
        std::snprintf(sub, sizeof(sub), "Sample phrase %u!", static_cast<unsigned>(i + 1));
        PushFixed(word_table, wen, 24);
        PushFixed(word_table, sub, 40);
        PushU16(word_table, 72);  // zh_w
        PushU16(word_table, 0);   // flags
        PushU32(word_table, art_off);
        PushU32(word_table, art_crc);
        PushU32(word_table, 0);
        push_slice(word_table, en_sl);
        push_slice(word_table, zh_sl);
        push_slice(word_table, qz_sl);
    }
    assert(word_table.size() == static_cast<size_t>(word_count) * kKepWordRecBytes);

    std::vector<uint8_t> cat_meta;
    PushU16(cat_meta, 88);  // title_zh_w
    PushU16(cat_meta, 0);
    cat_meta.insert(cat_meta.end(), kKepTitleZhBytes, 0xCC);
    cat_meta.insert(cat_meta.end(), kKepHeroBytes, 0x55);
    cat_meta.insert(cat_meta.end(), kKepCardBytes, 0xAA);
    push_slice(cat_meta, intro);
    for (int i = 0; i < 5; ++i) push_slice(cat_meta, cues[i]);
    cat_meta.insert(cat_meta.end(), 24, 0);
    assert(hdr.size() + cat_meta.size() + 4 == kKepDirectoryOffset);

    uint32_t dir_crc = EnglishPackCrc32(hdr.data(), hdr.size(), 0);
    dir_crc = EnglishPackCrc32(cat_meta.data(), cat_meta.size(), dir_crc);
    dir_crc = EnglishPackCrc32(word_table.data(), word_table.size(), dir_crc);
    PushU32(cat_meta, dir_crc);

    std::vector<uint8_t> out = hdr;
    out.insert(out.end(), cat_meta.begin(), cat_meta.end());
    out.insert(out.end(), word_table.begin(), word_table.end());
    out.insert(out.end(), payload.begin(), payload.end());
    return out;
}

void AssertStatusBoxClean(const MonoFrame& frame) {
    for (int y = 0; y < SceneComposer::kStatusBottom; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            if (SceneComposer::InStatusBox(x, y)) {
                assert(!frame.IsBlack(x, y));
            }
        }
    }
}

void TestVocabularyAndLedgerFreeze() {
    static_assert(PetAtomicLedger::kBytes == 1924, "PetAtomicLedger v5 binary size frozen");
    for (uint8_t c = 0; c < kEnglishCategoryCount; ++c) {
        const auto cat = static_cast<EnglishCategory>(c);
        const uint16_t gid = EnglishGameId(cat);
        assert(gid == 70 + c);
        assert(StarSlotOfGameId(gid) == -1);
        assert(EnglishCategoryOfChoice(ChoiceOfEnglishCategory(cat)) == cat);
        assert(EnglishCategoryName(cat)[0] != '\0');
        assert(EnglishCategoryTitleZh(cat)[0] != '\0');
    }

    std::set<uint16_t> clips;
    std::set<std::string> words;
    for (size_t i = 0; i < kEnglishTotalWords; ++i) {
        const EnglishWordEntry* w = EnglishWordByGlobalIndex(i);
        assert(w != nullptr && w->global_index == i);
        assert(words.insert(w->word_en).second);
        assert(clips.insert(w->en_clip_id).second);
        assert(clips.insert(w->zh_clip_id).second);
        assert(clips.insert(w->quiz_clip_id).second);
    }
    assert(words.size() == 48);
}

void TestBrowseAndShortPressChinese() {
    EnglishCardSession sess;
    EnglishCardOutput out{};
    assert(sess.Start(EnglishCategory::Food, 12345, 1000, &out));
    assert(sess.Active() && sess.CurrentMode() == EnglishCardSession::Mode::Browse);
    assert(sess.CardIndex() == 0 && !sess.ZhHighlighted());
    assert(out.redraw && out.stop_audio && out.play_clip == kEngClipEnBase + 8);

    out = sess.Input(GameInput::Press, 1200);
    assert(out.redraw && out.stop_audio && sess.ZhHighlighted());
    assert(out.play_clip == kEngClipZhBase + 8);

    out = sess.Input(GameInput::Press, 1400);
    assert(out.redraw && out.stop_audio && !sess.ZhHighlighted());
    assert(out.play_clip == kEngClipEnBase + 8);

    sess.Input(GameInput::Press, 1500);
    out = sess.Input(GameInput::Down, 1600);
    assert(sess.CardIndex() == 1 && !sess.ZhHighlighted());
    assert(out.play_clip == kEngClipEnBase + 9);

    out = sess.Input(GameInput::Up, 1700);
    assert(sess.CardIndex() == 0 && out.play_clip == kEngClipEnBase + 8);
    out = sess.Input(GameInput::Up, 1800);
    assert(sess.CardIndex() == kEnglishQuizCardIndex && out.play_clip == kEngClipQuizInvite);

    out = sess.Input(GameInput::Long, 1900);
    assert(out.finished && !sess.Active() && sess.Result().end == GameEnd::Home);
}

void TestCategoryQuizAndMemoryEvent() {
    EnglishCardSession sess;
    EnglishCardOutput out{};
    assert(sess.Start(EnglishCategory::Animals, 999, 1000, &out));
    sess.Input(GameInput::Up, 1100);
    out = sess.Input(GameInput::Press, 1200);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Quiz);
    assert(out.redraw && out.play_clip >= kEngClipQuizBase &&
           out.play_clip < kEngClipQuizBase + kEnglishWordsPerCategory);

    out = sess.Input(GameInput::Long, 1300);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Browse && sess.CardIndex() == 0);

    sess.Input(GameInput::Up, 1400);
    out = sess.Input(GameInput::Press, 1500);
    uint32_t now = 1600;
    for (int r = 0; r < EnglishCardSession::kQuizRounds; ++r) {
        const GameView v = sess.View();
        assert(v.sound == kSoundEnglish && v.sd == static_cast<uint8_t>(EnglishViewMode::Quiz));
        assert(v.round == r + 1 && v.rounds == 3 && v.option_count == 3);
        const uint8_t target_idx = static_cast<uint8_t>(out.play_clip - kEngClipQuizBase);
        const EnglishWordEntry* target = EnglishWordByGlobalIndex(target_idx);
        assert(target != nullptr);
        uint8_t answer_slot = 0;
        bool found = false;
        for (uint8_t s = 0; s < 3; ++s) {
            if (v.options[s] == target->art) {
                answer_slot = s;
                found = true;
                break;
            }
        }
        assert(found);
        while (sess.View().highlight < answer_slot) sess.Input(GameInput::Down, now += 50);
        while (sess.View().highlight > answer_slot) sess.Input(GameInput::Up, now += 50);
        auto rout = sess.Input(GameInput::Press, now += 50);
        assert(rout.right && rout.tone_clip == kGameClipRight && rout.clip_after_tone);
        assert(rout.play_clip == target->en_clip_id);
        out = sess.Tick(now += EnglishCardSession::kRightMs + 10);
    }
    assert(out.finished && out.quiz_completed && out.play_clip == kEngClipQuizDone);
    assert(sess.Result().end == GameEnd::Completed && sess.Result().correct == 3);

    MemoryEvent ev{};
    assert(GameCompletedMemoryEvent(sess.Result(), 1, 123, &ev));
    MemoryStore store;
    assert(store.Apply(ev) == MemoryResult::Applied);
}

void TestKepPackShelfUnitsProgressAndAdpcm() {
    // 1. Validate KEP1 binary + tamper rejection + IMA ADPCM streaming decode.
    auto kep_bytes = BuildKep1(1, "animals", "Animals", 30);
    MemFile mf(kep_bytes);
    assert(ValidateEnglishPackHeader(mf));
    EnglishPackReader reader;
    assert(reader.Open(mf));
    assert(reader.WordCount() == 30 && reader.UnitCount() == 3);
    assert(std::strcmp(reader.Slug(), "animals") == 0);

    // Tamper 1 byte -> must fail ValidateEnglishPackHeader
    auto bad_bytes = kep_bytes;
    bad_bytes[20] ^= 0x01;
    MemFile bad_mf(bad_bytes);
    assert(!ValidateEnglishPackHeader(bad_mf));

    // Stream ADPCM clip in two chunks and verify non-zero PCM output.
    EnglishCardClip clip{};
    assert(LoadEnglishCardClip(kEngKepClipEnBase + 5, nullptr, &reader, &clip));
    assert(clip.source == EnglishCardClip::Source::KepAdpcm && clip.samples == 720);
    std::vector<int16_t> pcm(720, 0);
    assert(clip.Copy(0, pcm.data(), 480) == 480);
    assert(clip.Copy(480, pcm.data() + 480, 240) == 240);
    int64_t energy = 0;
    for (int16_t s : pcm) energy += std::abs(s);
    assert(energy > 50000);

    // 2. Write 2 temp KEP1 packs to disk & test 4-mode shelf + unit persistence + rendering!
    const fs::path tmp_dir = fs::temp_directory_path() / "xiaozhi_test_kep_shelf";
    std::error_code ec;
    fs::remove_all(tmp_dir, ec);
    fs::create_directories(tmp_dir, ec);
    {
        auto b1 = BuildKep1(1, "animals", "Animals", 30);
        auto b2 = BuildKep1(2, "food", "Food", 20);
        FILE* f1 = std::fopen((tmp_dir / "01_animals.kep").string().c_str(), "wb");
        assert(f1 && std::fwrite(b1.data(), 1, b1.size(), f1) == b1.size());
        std::fclose(f1);
        FILE* f2 = std::fopen((tmp_dir / "02_food.kep").string().c_str(), "wb");
        assert(f2 && std::fwrite(b2.data(), 1, b2.size(), f2) == b2.size());
        std::fclose(f2);
    }

    EnglishProgressStore prog;
    EnglishCardSession sess;
    EnglishCardOutput out{};
    assert(sess.StartShelf(tmp_dir.string().c_str(), &prog, 42, 1000, &out));
    assert(sess.CurrentMode() == EnglishCardSession::Mode::CategorySelect);
    assert(sess.DeckCount() == 2 && sess.UsingKepPack());
    assert(out.play_clip == kEngKepClipIntro);

    MonoFrame frame;
    auto check_render = [&]() {
        SceneModel sm{};
        sm.kind = SceneKind::Game;
        sm.game = sess.View();
        SceneComposer::Render(sm, frame);
        AssertStatusBoxClean(frame);
    };
    check_render();  // CategorySelect

    // Dial Down to deck 1 ("food"), verify 320 ms settle emits kEngKepClipIntro.
    out = sess.Input(GameInput::Down, 1100);
    assert(sess.DeckIndex() == 1 && out.tone_clip == kGameTonePrompt && out.play_clip == 0);
    out = sess.Tick(1100 + EnglishCardSession::kIntroSettleMs + 5);
    assert(out.play_clip == kEngKepClipIntro);
    check_render();

    // Press -> enters UnitSelect (food has 20 words = 2 units).
    out = sess.Input(GameInput::Press, 1500);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::UnitSelect);
    assert(sess.UnitCount() == 2 && sess.UnitIndex() == 0);
    check_render();  // UnitSelect

    // Press -> enters Browse Unit 0 (10 words + Quiz card at index 10).
    out = sess.Input(GameInput::Press, 1600);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Browse);
    assert(sess.UnitWordCount() == 10 && out.play_clip == kEngKepClipEnBase + 0);
    check_render();  // Browse EN

    // Short Press -> toggles Chinese pill & plays KEP ZH clip.
    out = sess.Input(GameInput::Press, 1700);
    assert(sess.ZhHighlighted() && out.play_clip == kEngKepClipZhBase + 0);
    check_render();  // Browse ZH

    // Dial Up wraps directly to Quiz entry card (index 10).
    out = sess.Input(GameInput::Up, 1800);
    assert(sess.CardIndex() == 10 && out.play_clip == kEngClipQuizInvite);
    check_render();  // Browse Quiz entry

    // Press -> starts 3-round Unit Quiz.
    out = sess.Input(GameInput::Press, 1900);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Quiz);
    assert(out.play_clip >= kEngKepClipQuizBase && out.play_clip < kEngKepClipQuizBase + 10);
    check_render();  // Quiz

    // Complete 3 rounds (even via reveal/right) -> unit 0 marked completed & auto-advances to unit 1!
    uint32_t now = 2000;
    for (int r = 0; r < EnglishCardSession::kQuizRounds; ++r) {
        // Trigger right or reveal by pressing up to 2 times
        auto r1 = sess.Input(GameInput::Press, now += 50);
        if (!r1.right) {
            auto r2 = sess.Input(GameInput::Press, now += 50);
            (void)r2;
            now += EnglishCardSession::kRevealMs + 10;
        } else {
            now += EnglishCardSession::kRightMs + 10;
        }
        out = sess.Tick(now);
    }
    assert(out.quiz_completed && out.play_clip == kEngClipQuizDone);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::UnitSelect);
    assert(sess.UnitIndex() == 1);  // auto-advanced to next unit!
    assert((prog.CompletedMask("food") & 1u) != 0);

    // Reload progress store from disk and verify persistence!
    EnglishProgressStore reloaded;
    assert(reloaded.Load(tmp_dir.string().c_str()));
    assert(reloaded.LastUnit("food") == 1 && (reloaded.CompletedMask("food") & 1u) != 0);

    // Long press back: UnitSelect -> CategorySelect -> Home.
    out = sess.Input(GameInput::Long, now += 100);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::CategorySelect);
    out = sess.Input(GameInput::Long, now += 100);
    assert(out.finished && sess.Result().end == GameEnd::Home);

    sess.ClosePack();
    fs::remove_all(tmp_dir, ec);
}

void TestAudioPackAndOfflineSynth() {
    EnglishCardClip synth{};
    assert(LoadEnglishCardClip(kEngClipEnBase + 8, nullptr, &synth));
    assert(synth.source == EnglishCardClip::Source::Synth && synth.samples > 1000);

    std::vector<int16_t> tone(2400, 3000);
    auto kps = BuildKps1({{kEngClipZhBase + 8, tone}});
    MemFile mf(kps);
    SoundPackReader reader;
    assert(reader.Open(mf));
    EnglishCardClip pack_clip{};
    assert(LoadEnglishCardClip(kEngClipZhBase + 8, &reader, &pack_clip));
    assert(pack_clip.source == EnglishCardClip::Source::Pack && pack_clip.samples == 2400);
}

void TestAllOfflineFlashcardsRenderCleanly() {
    MonoFrame frame;
    for (uint8_t c = 0; c < kEnglishCategoryCount; ++c) {
        for (uint8_t idx = 0; idx <= kEnglishQuizCardIndex; ++idx) {
            GameView g{};
            g.sound = kSoundEnglish;
            g.sa = c;
            g.sb = idx;
            g.sc = 0;
            g.sd = 0;
            SceneModel sm{};
            sm.kind = SceneKind::Game;
            sm.game = g;
            SceneComposer::Render(sm, frame);
            AssertStatusBoxClean(frame);
        }
    }
}

void WriteLegacyProgressV1(const fs::path& dir, const char magic[4], const char* slug,
                           uint8_t last_unit, uint32_t mask) {
    std::vector<uint8_t> buf(8u + 32u + 4u, 0);
    std::memcpy(buf.data(), magic, 4);
    buf[4] = 1;
    buf[5] = 0;
    buf[6] = 1;
    buf[7] = 0;
    std::memcpy(buf.data() + 8, slug, std::strlen(slug));
    buf[8 + 24] = last_unit;
    buf[8 + 28] = static_cast<uint8_t>(mask & 0xFF);
    buf[8 + 29] = static_cast<uint8_t>((mask >> 8) & 0xFF);
    buf[8 + 30] = static_cast<uint8_t>((mask >> 16) & 0xFF);
    buf[8 + 31] = static_cast<uint8_t>((mask >> 24) & 0xFF);
    const uint32_t crc = EnglishPackCrc32(buf.data(), buf.size() - 4);
    buf[40] = static_cast<uint8_t>(crc & 0xFF);
    buf[41] = static_cast<uint8_t>((crc >> 8) & 0xFF);
    buf[42] = static_cast<uint8_t>((crc >> 16) & 0xFF);
    buf[43] = static_cast<uint8_t>((crc >> 24) & 0xFF);
    FILE* f = std::fopen((dir / "progress.dat").string().c_str(), "wb");
    assert(f && std::fwrite(buf.data(), 1, buf.size(), f) == buf.size());
    std::fclose(f);
}

void TestProgressV1CompatAndEpg2RoundTrip() {
    const fs::path tmp_dir = fs::temp_directory_path() / "xiaozhi_test_epg2_progress";
    std::error_code ec;
    fs::remove_all(tmp_dir, ec);
    fs::create_directories(tmp_dir, ec);

    // 1. Legacy KEPR v1 file loads cleanly.
    WriteLegacyProgressV1(tmp_dir, "KEPR", "animals", 2, 0x05u);
    EnglishProgressStore store;
    assert(store.Load(tmp_dir.string().c_str()));
    assert(store.LastUnit("animals") == 2 && store.CompletedMask("animals") == 0x05u);
    assert(store.ReviewWordCount() == 0);

    // 2. Legacy EPG1 v1 file loads cleanly.
    WriteLegacyProgressV1(tmp_dir, "EPG1", "food", 1, 0x03u);
    assert(store.Load(tmp_dir.string().c_str()));
    assert(store.LastUnit("food") == 1 && store.CompletedMask("food") == 0x03u);
    assert(store.ReviewWordCount() == 0);

    // 3. Record studied & mistakes, verify priority ordering & filtering, save EPG2 & reload.
    store.RecordStudied("animals", 2);
    store.RecordStudied("food", 4);
    store.RecordMistake("animals", 7);
    store.RecordMistake("food", 1);
    store.RecordMistake("food", 1);  // mistake_count == 2 (highest priority)
    store.RecordMistake("missing_slug", 0);  // filtered out by CollectReviewWords
    store.RecordMistake("animals", 99);      // out of bounds for 20-word deck

    assert(store.MistakeCount("food", 1) == 2);
    assert(store.MistakeCount("animals", 7) == 1);
    assert(store.ReviewWordCount() == 6);
    assert(store.Save(tmp_dir.string().c_str()));

    // Verify file header magic is EPG2 v2.
    {
        FILE* f = std::fopen((tmp_dir / "progress.dat").string().c_str(), "rb");
        assert(f != nullptr);
        uint8_t hdr[8]{};
        assert(std::fread(hdr, 1, sizeof(hdr), f) == sizeof(hdr));
        std::fclose(f);
        assert(std::memcmp(hdr, "EPG2", 4) == 0);
        assert(KepReadLe16(hdr + 4) == 2);
    }

    EnglishProgressStore reloaded;
    assert(reloaded.Load(tmp_dir.string().c_str()));
    assert(reloaded.LastUnit("food") == 1 && reloaded.CompletedMask("food") == 0x03u);
    assert(reloaded.ReviewWordCount() == 6);
    assert(reloaded.MistakeCount("food", 1) == 2);
    assert(reloaded.MistakeCount("animals", 7) == 1);

    std::vector<EnglishDeckSummary> decks(2);
    std::snprintf(decks[0].pack_id, sizeof(decks[0].pack_id), "01_animals");
    std::snprintf(decks[0].slug, sizeof(decks[0].slug), "animals");
    decks[0].word_count = 20;
    decks[0].is_kep = true;
    std::snprintf(decks[1].pack_id, sizeof(decks[1].pack_id), "02_food");
    std::snprintf(decks[1].slug, sizeof(decks[1].slug), "food");
    decks[1].word_count = 20;
    decks[1].is_kep = true;

    ReviewWordRef refs[10]{};
    const size_t n = reloaded.CollectReviewWords(decks, refs, 10);
    assert(n == 4);  // missing_slug and out-of-range animals#99 filtered out
    assert(std::strcmp(refs[0].source_slug, "food") == 0 && refs[0].source_word_idx == 1 &&
           refs[0].mistake_count == 2);
    assert(std::strcmp(refs[1].source_slug, "animals") == 0 && refs[1].source_word_idx == 7 &&
           refs[1].mistake_count == 1);
    // Studied words sorted by recency (food#4 more recent than animals#2).
    assert(std::strcmp(refs[2].source_slug, "food") == 0 && refs[2].source_word_idx == 4 &&
           refs[2].mistake_count == 0);
    assert(std::strcmp(refs[3].source_slug, "animals") == 0 && refs[3].source_word_idx == 2 &&
           refs[3].mistake_count == 0);

    // ResolveMistake clears mistake_count to 0.
    reloaded.ResolveMistake("food", 1);
    assert(reloaded.MistakeCount("food", 1) == 0);

    // Tamper 1 byte -> Load must fail.
    {
        FILE* f = std::fopen((tmp_dir / "progress.dat").string().c_str(), "r+b");
        assert(f != nullptr);
        uint8_t b = 0;
        assert(std::fseek(f, 12, SEEK_SET) == 0 && std::fread(&b, 1, 1, f) == 1);
        b ^= 0xFF;
        assert(std::fseek(f, 12, SEEK_SET) == 0 && std::fwrite(&b, 1, 1, f) == 1);
        std::fclose(f);
        EnglishProgressStore bad;
        assert(!bad.Load(tmp_dir.string().c_str()));
    }

    fs::remove_all(tmp_dir, ec);
}

void TestDynamicReviewDeckMultiPackAndMistakeResolve() {
    const fs::path tmp_dir = fs::temp_directory_path() / "xiaozhi_test_review_deck";
    std::error_code ec;
    fs::remove_all(tmp_dir, ec);
    fs::create_directories(tmp_dir, ec);
    {
        auto b1 = BuildKep1(1, "animals", "Animals", 20);
        auto b2 = BuildKep1(2, "food", "Food", 20);
        FILE* f1 = std::fopen((tmp_dir / "01_animals.kep").string().c_str(), "wb");
        assert(f1 && std::fwrite(b1.data(), 1, b1.size(), f1) == b1.size());
        std::fclose(f1);
        FILE* f2 = std::fopen((tmp_dir / "02_food.kep").string().c_str(), "wb");
        assert(f2 && std::fwrite(b2.data(), 1, b2.size(), f2) == b2.size());
        std::fclose(f2);
    }

    // Fewer than 3 review words -> no virtual review deck yet.
    EnglishProgressStore prog;
    prog.RecordMistake("animals", 3);
    prog.RecordStudied("food", 12);
    assert(prog.Save(tmp_dir.string().c_str()));
    {
        EnglishCardSession sess;
        EnglishCardOutput out{};
        assert(sess.StartShelf(tmp_dir.string().c_str(), &prog, 77, 1000, &out));
        assert(sess.DeckCount() == 2 && !sess.IsReviewDeck());
        sess.ClosePack();
    }

    // Add 2 more review words across packs (total 4, distinct art bytes 0x3F/0x40/0x3D/0x41).
    prog.RecordMistake("food", 12);     // word_idx=12 -> art byte 0x3C + (12 & 7) = 0x40
    prog.RecordStudied("animals", 1);   // word_idx=1  -> art byte 0x3C + 1 = 0x3D
    prog.RecordStudied("food", 5);      // word_idx=5  -> art byte 0x3C + 5 = 0x41
    // animals#3 has mistake_count=1 -> art byte 0x3C + 3 = 0x3F
    assert(prog.Save(tmp_dir.string().c_str()));

    EnglishCardSession sess;
    EnglishCardOutput out{};
    assert(sess.StartShelf(tmp_dir.string().c_str(), &prog, 77, 1000, &out));
    assert(sess.CurrentMode() == EnglishCardSession::Mode::CategorySelect);
    assert(sess.DeckCount() == 3);
    assert(sess.IsReviewDeck());
    assert(std::strcmp(sess.ActiveSlug(), "__review__") == 0);
    assert(sess.ReviewWordCount() == 4);

    // Check CategorySelect snapshot renders "今日复习" and "4W" cleanly.
    const GameView shelf_v = sess.View();
    assert(shelf_v.eng_snap != nullptr);
    assert(std::strcmp(shelf_v.eng_snap->rail_cards[0].zh_fallback, "今日复习") == 0);
    assert(std::strcmp(shelf_v.eng_snap->rail_cards[0].top_ascii, "4W") == 0);
    assert(shelf_v.eng_snap->hero_fallback_art == static_cast<uint16_t>(MenuArt::Today));

    MonoFrame frame;
    auto check_render = [&]() {
        SceneModel sm{};
        sm.kind = SceneKind::Game;
        sm.game = sess.View();
        SceneComposer::Render(sm, frame);
        AssertStatusBoxClean(frame);
    };
    check_render();

    // Press -> skips UnitSelect and jumps straight to Browse over the 4 cross-pack review words.
    out = sess.Input(GameInput::Press, 1200);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Browse);
    assert(sess.UnitWordCount() == 4 && sess.CardIndex() == 0);
    assert(sess.ActivePack() != nullptr);
    assert(std::strcmp(sess.ActivePack()->Slug(), "food") == 0);  // food#12 most recent mistake
    assert(out.play_clip == kEngKepClipEnBase + 12);
    {
        EnglishCardClip clip{};
        assert(LoadEnglishCardClip(out.play_clip, nullptr, sess.ActivePack(), &clip));
        assert(clip.source == EnglishCardClip::Source::KepAdpcm && clip.samples == 720);
    }
    check_render();

    // Dial through the next review word (animals#3) -> switches pack to "animals" transparently!
    out = sess.Input(GameInput::Down, 1400);
    assert(sess.CardIndex() == 1 && sess.ActivePack() != nullptr);
    assert(std::strcmp(sess.ActivePack()->Slug(), "animals") == 0);
    assert(out.play_clip == kEngKepClipEnBase + 3);
    {
        EnglishCardClip clip{};
        assert(LoadEnglishCardClip(out.play_clip, nullptr, sess.ActivePack(), &clip));
        assert(clip.source == EnglishCardClip::Source::KepAdpcm && clip.samples == 720);
    }
    check_render();

    // Dial to Quiz entry card (index 4) and start Review Quiz (3 rounds).
    sess.Input(GameInput::Down, 1500);
    sess.Input(GameInput::Down, 1600);
    out = sess.Input(GameInput::Down, 1700);
    assert(sess.CardIndex() == 4 && out.play_clip == kEngClipQuizInvite);
    check_render();

    out = sess.Input(GameInput::Press, 1800);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Quiz);
    assert(sess.ActivePack() != nullptr);
    assert(out.play_clip >= kEngKepClipQuizBase);
    {
        EnglishCardClip qclip{};
        assert(LoadEnglishCardClip(out.play_clip, nullptr, sess.ActivePack(), &qclip));
        assert(qclip.source == EnglishCardClip::Source::KepAdpcm && qclip.samples == 600);
    }
    check_render();

    // Answer every round RIGHT on first try by matching target's art byte in the 3 option cards.
    uint32_t now = 1900;
    for (int r = 0; r < 3; ++r) {
        const uint16_t target_wi = static_cast<uint16_t>(out.play_clip - kEngKepClipQuizBase);
        const uint8_t want_art = static_cast<uint8_t>(0x3C + (target_wi & 7));
        const char* target_slug = sess.ActivePack()->Slug();
        const GameView qv = sess.View();
        assert(qv.eng_snap != nullptr);
        uint8_t answer_slot = 0;
        bool found = false;
        for (uint8_t s = 0; s < 3; ++s) {
            assert(qv.eng_snap->rail_cards[s].has_art_bits);
            if (qv.eng_snap->rail_cards[s].art_bits[0] == want_art) {
                answer_slot = s;
                found = true;
                break;
            }
        }
        assert(found);
        while (sess.View().highlight < answer_slot) sess.Input(GameInput::Down, now += 50);
        while (sess.View().highlight > answer_slot) sess.Input(GameInput::Up, now += 50);
        const auto rout = sess.Input(GameInput::Press, now += 50);
        assert(rout.right && rout.play_clip == kEngKepClipEnBase + target_wi);
        // First-try right resolves mistake in progress store & persists to disk!
        assert(prog.MistakeCount(target_slug, target_wi) == 0);
        check_render();
        out = sess.Tick(now += EnglishCardSession::kRightMs + 10);
    }
    assert(out.finished && out.quiz_completed && out.play_clip == kEngClipQuizDone);
    assert(sess.Result().end == GameEnd::Completed && sess.Result().correct == 3);

    // Reload from disk and verify resolved mistakes persisted!
    EnglishProgressStore after;
    assert(after.Load(tmp_dir.string().c_str()));
    assert(after.MistakeCount("food", 12) == 0 || after.MistakeCount("animals", 3) == 0);

    sess.ClosePack();
    fs::remove_all(tmp_dir, ec);
}

void TestFollowReadCompareStateMachine() {
    EnglishCardSession sess;
    EnglishCardOutput out{};
    assert(sess.Start(EnglishCategory::Animals, 2026, 1000, &out));
    assert(!sess.FollowReadAllowed() && !sess.CanFollowRead());
    assert(sess.FollowState() == EnglishFollowState::Idle);

    // Disallowed -> BeginFollowRecord is a no-op.
    out = sess.BeginFollowRecord(1100);
    assert(!out.redraw && !out.stop_audio && sess.FollowState() == EnglishFollowState::Idle);

    // Enable follow-read while in Browse -> CanFollowRead becomes true & snap refreshes.
    sess.SetFollowReadAllowed(true);
    assert(sess.FollowReadAllowed() && sess.CanFollowRead());
    assert(sess.View().eng_snap != nullptr && sess.View().eng_snap->follow_allowed);

    MonoFrame frame;
    auto check_render = [&]() {
        SceneModel sm{};
        sm.kind = SceneKind::Game;
        sm.game = sess.View();
        SceneComposer::Render(sm, frame);
        AssertStatusBoxClean(frame);
    };
    check_render();  // Idle + follow_allowed

    // On Quiz entry card -> CanFollowRead is false.
    sess.Input(GameInput::Up, 1200);
    assert(sess.CardIndex() == kEnglishQuizCardIndex && !sess.CanFollowRead());
    sess.Input(GameInput::Down, 1300);
    assert(sess.CardIndex() == 0 && sess.CanFollowRead());

    // BeginFollowRecord -> Recording state.
    out = sess.BeginFollowRecord(1500);
    assert(out.redraw && out.stop_audio && sess.FollowState() == EnglishFollowState::Recording);
    assert(sess.View().eng_snap->follow_state == EnglishFollowState::Recording);
    check_render();  // Recording UI

    // Short recording (< 280 ms) cancels cleanly with try-again tone.
    out = sess.EndFollowRecord(200, 1700);
    assert(out.redraw && !out.start_follow_playback && out.tone_clip == kGameClipTryAgain);
    assert(sess.FollowState() == EnglishFollowState::Idle);

    // Valid recording (>= 280 ms) transitions to PlayingCompare & emits model clip.
    out = sess.BeginFollowRecord(2000);
    assert(sess.FollowState() == EnglishFollowState::Recording);
    out = sess.EndFollowRecord(1200, 3200);
    assert(out.redraw && out.start_follow_playback);
    assert(out.play_clip == kEngClipEnBase + 0);
    assert(sess.FollowState() == EnglishFollowState::PlayingCompare);
    assert(sess.View().eng_snap->follow_state == EnglishFollowState::PlayingCompare);
    check_render();  // PlayingCompare UI

    // FinishFollowPlayback returns cleanly to Idle.
    out = sess.FinishFollowPlayback(4000);
    assert(out.redraw && sess.FollowState() == EnglishFollowState::Idle);

    // Timeout in Tick also finishes PlayingCompare (now + recorded_ms + 4000).
    sess.BeginFollowRecord(5000);
    sess.EndFollowRecord(1000, 6000);
    assert(sess.FollowState() == EnglishFollowState::PlayingCompare);
    out = sess.Tick(6000 + 4999);
    assert(!out.redraw && sess.FollowState() == EnglishFollowState::PlayingCompare);
    out = sess.Tick(6000 + 5000);
    assert(out.redraw && sess.FollowState() == EnglishFollowState::Idle);

    // Any dial Input cancels active follow-read state back to Idle cleanly.
    sess.BeginFollowRecord(12000);
    assert(sess.FollowState() == EnglishFollowState::Recording);
    out = sess.Input(GameInput::Down, 12200);
    assert(sess.FollowState() == EnglishFollowState::Idle && sess.CardIndex() == 1);

    // Interrupt cancels active follow-read cleanly.
    sess.BeginFollowRecord(13000);
    assert(sess.FollowState() == EnglishFollowState::Recording);
    sess.Interrupt();
    assert(sess.FollowState() == EnglishFollowState::Idle && !sess.Active());
}

void TestEnglishIndexCacheHitAndInvalidation() {
    const fs::path tmp_dir = fs::temp_directory_path() / "xiaozhi_test_english_idx_cache";
    std::error_code ec;
    fs::remove_all(tmp_dir, ec);
    fs::create_directories(tmp_dir, ec);

    const fs::path p1 = tmp_dir / "01_animals.kep";
    const fs::path p2 = tmp_dir / "02_food.kep";
    const fs::path idx_path = tmp_dir / "english.idx";

    const auto b1 = BuildKep1(1, "animals", "Animals", 30);
    const auto b2 = BuildKep1(2, "food", "Food", 20);
    {
        FILE* f1 = std::fopen(p1.string().c_str(), "wb");
        assert(f1 && std::fwrite(b1.data(), 1, b1.size(), f1) == b1.size());
        std::fclose(f1);
        FILE* f2 = std::fopen(p2.string().c_str(), "wb");
        assert(f2 && std::fwrite(b2.data(), 1, b2.size(), f2) == b2.size());
        std::fclose(f2);
    }

    // 1. First scan misses cache, reads .kep files, and writes english.idx.
    assert(!fs::exists(idx_path));
    std::vector<EnglishDeckSummary> decks1;
    assert(ScanEnglishDecks(tmp_dir.string().c_str(), &decks1) == 2);
    assert(std::strcmp(decks1[0].pack_id, "01_animals") == 0 && decks1[0].word_count == 30);
    assert(std::strcmp(decks1[1].pack_id, "02_food") == 0 && decks1[1].word_count == 20);
    assert(fs::exists(idx_path));
    {
        FILE* f = std::fopen(idx_path.string().c_str(), "rb");
        assert(f != nullptr);
        uint8_t hdr[24]{};
        assert(std::fread(hdr, 1, sizeof(hdr), f) == sizeof(hdr));
        std::fclose(f);
        assert(std::memcmp(hdr, "EIDX0001", 8) == 0);
        assert(KepReadLe32(hdr + 8) == 1u);
        assert(KepReadLe32(hdr + 16) == 2u);
    }

    // 2. Second scan hits english.idx WITHOUT opening .kep files:
    // replace p1 contents with invalid bytes of identical size & restored mtime;
    // a cache HIT still returns both decks identically, proving .kep was not read.
    {
        const auto orig_mtime = fs::last_write_time(p1);
        std::vector<uint8_t> junk(b1.size(), 0xEE);
        FILE* f1 = std::fopen(p1.string().c_str(), "wb");
        assert(f1 && std::fwrite(junk.data(), 1, junk.size(), f1) == junk.size());
        std::fclose(f1);
        fs::last_write_time(p1, orig_mtime);

        std::vector<EnglishDeckSummary> decks2;
        assert(ScanEnglishDecks(tmp_dir.string().c_str(), &decks2) == 2);
        assert(std::memcmp(static_cast<const void*>(decks1.data()),
                           static_cast<const void*>(decks2.data()),
                           2 * sizeof(EnglishDeckSummary)) == 0);

        // Restore valid p1 before testing invalidation.
        FILE* f1_restore = std::fopen(p1.string().c_str(), "wb");
        assert(f1_restore && std::fwrite(b1.data(), 1, b1.size(), f1_restore) == b1.size());
        std::fclose(f1_restore);
    }

    // 3. Changing a .kep file size automatically invalidates english.idx and rescans.
    {
        const auto b2_bigger = BuildKep1(2, "food", "Food", 25);
        assert(b2_bigger.size() != b2.size());
        FILE* f2 = std::fopen(p2.string().c_str(), "wb");
        assert(f2 && std::fwrite(b2_bigger.data(), 1, b2_bigger.size(), f2) == b2_bigger.size());
        std::fclose(f2);

        std::vector<EnglishDeckSummary> decks3;
        assert(ScanEnglishDecks(tmp_dir.string().c_str(), &decks3) == 2);
        assert(std::strcmp(decks3[0].pack_id, "01_animals") == 0 && decks3[0].word_count == 30);
        assert(std::strcmp(decks3[1].pack_id, "02_food") == 0 && decks3[1].word_count == 25);
    }

    // 4. Corrupting english.idx fails CRC check and transparently falls back to rescan.
    {
        FILE* f = std::fopen(idx_path.string().c_str(), "r+b");
        assert(f != nullptr);
        uint8_t b = 0;
        assert(std::fseek(f, 32, SEEK_SET) == 0 && std::fread(&b, 1, 1, f) == 1);
        b ^= 0xFF;
        assert(std::fseek(f, 32, SEEK_SET) == 0 && std::fwrite(&b, 1, 1, f) == 1);
        std::fclose(f);

        std::vector<EnglishDeckSummary> decks4;
        assert(ScanEnglishDecks(tmp_dir.string().c_str(), &decks4) == 2);
        assert(decks4[1].word_count == 25);
    }

    fs::remove_all(tmp_dir, ec);
}

void TestDeckKindAndStartWithSlugPrefix() {
    // 1. DeckKindFromSlug classification.
    assert(DeckKindFromSlug(nullptr) == EnglishDeckKind::English);
    assert(DeckKindFromSlug("") == EnglishDeckKind::English);
    assert(DeckKindFromSlug("animals") == EnglishDeckKind::English);
    assert(DeckKindFromSlug("english_core") == EnglishDeckKind::English);
    assert(DeckKindFromSlug("hanzi") == EnglishDeckKind::Hanzi);
    assert(DeckKindFromSlug("hanzi_nature") == EnglishDeckKind::Hanzi);
    assert(DeckKindFromSlug("poetry") == EnglishDeckKind::Poetry);
    assert(DeckKindFromSlug("poetry_tang") == EnglishDeckKind::Poetry);
    assert(DeckKindFromSlug("my_hanzi") == EnglishDeckKind::English);
    assert(DeckKindFromSlug("__review__") == EnglishDeckKind::English);

    // 2. Temp KEP1 directory with English + Hanzi (2 units) + Poetry (1 unit).
    const fs::path tmp_dir = fs::temp_directory_path() / "xiaozhi_test_slug_prefix";
    std::error_code ec;
    fs::remove_all(tmp_dir, ec);
    fs::create_directories(tmp_dir, ec);
    {
        auto b1 = BuildKep1(1, "animals", "Animals", 20);
        auto b2 = BuildKep1(10, "hanzi_nature", "Hanzi Nature", 20);
        auto b3 = BuildKep1(20, "poetry_tang", "Tang Poetry", 10);
        FILE* f1 = std::fopen((tmp_dir / "01_animals.kep").string().c_str(), "wb");
        assert(f1 && std::fwrite(b1.data(), 1, b1.size(), f1) == b1.size());
        std::fclose(f1);
        FILE* f2 = std::fopen((tmp_dir / "10_hanzi_nature.kep").string().c_str(), "wb");
        assert(f2 && std::fwrite(b2.data(), 1, b2.size(), f2) == b2.size());
        std::fclose(f2);
        FILE* f3 = std::fopen((tmp_dir / "20_poetry_tang.kep").string().c_str(), "wb");
        assert(f3 && std::fwrite(b3.data(), 1, b3.size(), f3) == b3.size());
        std::fclose(f3);
    }

    // Seed >= 3 review words so __review__ is inserted at deck index 0, verifying we skip it.
    EnglishProgressStore prog;
    prog.RecordStudied("animals", 0);
    prog.RecordStudied("animals", 1);
    prog.RecordStudied("animals", 2);
    assert(prog.Save(tmp_dir.string().c_str()));

    MonoFrame frame;
    auto check_render = [&](const EnglishCardSession& s) {
        SceneModel sm{};
        sm.kind = SceneKind::Game;
        sm.game = s.View();
        SceneComposer::Render(sm, frame);
        AssertStatusBoxClean(frame);
    };

    // 3. Open "hanzi" directly -> skips __review__ and enters UnitSelect (2 units), deck_kind == 1.
    {
        EnglishCardSession sess;
        EnglishCardOutput out{};
        assert(sess.StartWithSlugPrefix(tmp_dir.string().c_str(), &prog, "hanzi", 11, 1000, &out));
        assert(out.redraw);
        assert(sess.CurrentMode() == EnglishCardSession::Mode::UnitSelect);
        assert(std::strcmp(sess.ActiveSlug(), "hanzi_nature") == 0);
        assert(sess.View().eng_snap != nullptr);
        assert(sess.View().eng_snap->deck_kind == static_cast<uint8_t>(EnglishDeckKind::Hanzi));
        check_render(sess);

        // Press -> Browse unit 0, verify deck_kind == 1 and both zh_active states render cleanly.
        out = sess.Input(GameInput::Press, 1200);
        assert(sess.CurrentMode() == EnglishCardSession::Mode::Browse);
        assert(sess.View().eng_snap->deck_kind == static_cast<uint8_t>(EnglishDeckKind::Hanzi));
        check_render(sess);
        out = sess.Input(GameInput::Press, 1300);
        assert(sess.ZhHighlighted());
        check_render(sess);
        sess.ClosePack();
    }

    // 4. Open "poetry" directly -> 10 words (1 unit) skips UnitSelect directly to Browse, deck_kind == 2.
    {
        EnglishCardSession sess;
        EnglishCardOutput out{};
        assert(sess.StartWithSlugPrefix(tmp_dir.string().c_str(), &prog, "poetry", 22, 2000, &out));
        assert(out.redraw && out.play_clip == kEngKepClipEnBase + 0);
        assert(sess.CurrentMode() == EnglishCardSession::Mode::Browse);
        assert(std::strcmp(sess.ActiveSlug(), "poetry_tang") == 0);
        assert(sess.View().eng_snap != nullptr);
        assert(sess.View().eng_snap->deck_kind == static_cast<uint8_t>(EnglishDeckKind::Poetry));
        check_render(sess);

        out = sess.Input(GameInput::Press, 2100);
        assert(sess.ZhHighlighted() && out.play_clip == kEngKepClipZhBase + 0);
        check_render(sess);
        sess.ClosePack();
    }

    // 5. Missing prefix or empty prefix -> graceful fallback to shelf (CategorySelect, deck_kind == 0).
    {
        EnglishCardSession sess;
        EnglishCardOutput out{};
        assert(sess.StartWithSlugPrefix(tmp_dir.string().c_str(), &prog, "music", 33, 3000, &out));
        assert(out.redraw);
        assert(sess.CurrentMode() == EnglishCardSession::Mode::CategorySelect);
        assert(sess.View().eng_snap != nullptr);
        assert(sess.View().eng_snap->deck_kind == static_cast<uint8_t>(EnglishDeckKind::English));
        check_render(sess);
        sess.ClosePack();

        assert(sess.StartWithSlugPrefix(tmp_dir.string().c_str(), &prog, nullptr, 34, 3100, &out));
        assert(sess.CurrentMode() == EnglishCardSession::Mode::CategorySelect);
        assert(sess.View().eng_snap->deck_kind == 0);
        sess.ClosePack();
    }

    fs::remove_all(tmp_dir, ec);
}

void TestUnifiedProgressStarsAndRailLabelClearance() {
    // 1. Unified EnglishProgressStore::Summarize across English, Hanzi, and Poetry slugs.
    EnglishProgressStore store;
    store.MarkUnitCompleted("animals", 0, 3);       // 10 English words, 1 unit
    store.RecordStudied("animals", 2);              // inside completed unit 0 -> no double count
    store.RecordStudied("animals", 11);             // +1 English word in unit 1
    store.MarkUnitCompleted("hanzi_nature", 0, 2);  // 10 Hanzi chars, 1 unit
    store.RecordStudied("hanzi_nature", 12);        // +1 Hanzi char in unit 1
    store.RecordStudied("hanzi_nature", 13);        // +1 Hanzi char in unit 1
    store.RecordStudied("poetry_tang", 0);          // +1 Poetry card
    store.RecordStudied("poetry_tang", 1);          // +1 Poetry card

    const EnglishProgressSummary sum = store.Summarize(kKepWordsPerUnit);
    assert(sum.english_learned == 11);
    assert(sum.hanzi_learned == 12);
    assert(sum.poetry_learned == 2);
    assert(sum.units_done == 2);
    // Monotonic stars: total learned (25) + 2 completed units * 3 bonus = 31.
    assert(sum.stars == 31);

    // Offline BuildEnglishSyncSummary (no .kep dir) also computes unified counts & stars.
    EnglishSyncSummary offline_sync{};
    BuildEnglishSyncSummary(nullptr, store, &offline_sync);
    assert(offline_sync.present);
    assert(offline_sync.units_done == 2);
    assert(offline_sync.hanzi_learned == 10);   // 1*8 + 2 extra
    assert(offline_sync.poetry_learned == 2);   // 2 extra
    assert(offline_sync.stars == offline_sync.learned + offline_sync.units_done * 3);

    // 2. KEP1 directory BuildEnglishSyncSummary across English + Hanzi + Poetry packs.
    const fs::path tmp_dir = fs::temp_directory_path() / "xiaozhi_test_v17_b2_stars";
    std::error_code ec;
    fs::remove_all(tmp_dir, ec);
    fs::create_directories(tmp_dir, ec);
    {
        auto b1 = BuildKep1(1, "animals", "Animals", 20);
        auto b2 = BuildKep1(10, "hanzi_nature", "Hanzi Nature", 30);
        auto b3 = BuildKep1(20, "poetry_tang", "Tang Poetry", 10);
        FILE* f1 = std::fopen((tmp_dir / "01_animals.kep").string().c_str(), "wb");
        assert(f1 && std::fwrite(b1.data(), 1, b1.size(), f1) == b1.size());
        std::fclose(f1);
        FILE* f2 = std::fopen((tmp_dir / "10_hanzi_nature.kep").string().c_str(), "wb");
        assert(f2 && std::fwrite(b2.data(), 1, b2.size(), f2) == b2.size());
        std::fclose(f2);
        FILE* f3 = std::fopen((tmp_dir / "20_poetry_tang.kep").string().c_str(), "wb");
        assert(f3 && std::fwrite(b3.data(), 1, b3.size(), f3) == b3.size());
        std::fclose(f3);
    }

    EnglishSyncSummary kep_sync{};
    BuildEnglishSyncSummary(tmp_dir.string().c_str(), store, &kep_sync);
    assert(kep_sync.present);
    assert(kep_sync.total == 60);
    assert(kep_sync.units_done == 2);
    assert(kep_sync.learned == 25);
    assert(kep_sync.hanzi_learned == 12);
    assert(kep_sync.poetry_learned == 2);
    assert(kep_sync.stars == 31);

    // 3. Follow-along star motivation in Browse + rendered star badge clearance.
    {
        EnglishCardSession sess;
        EnglishCardOutput out{};
        assert(sess.Start(EnglishCategory::Animals, 55, 1000, &out));
        sess.SetFollowReadAllowed(true);
        assert(sess.SessionStars() == 0);
        assert(sess.View().eng_snap != nullptr && sess.View().eng_snap->star_count == 0);

        // Short (< 280 ms) follow-along awards no star.
        sess.BeginFollowRecord(1100);
        out = sess.EndFollowRecord(200, 1300);
        assert(sess.SessionStars() == 0 && sess.View().eng_snap->star_count == 0);

        // Valid (>= 280 ms) follow-along awards +1 star & triggers star burst badge!
        sess.BeginFollowRecord(1400);
        out = sess.EndFollowRecord(900, 2300);
        assert(out.start_follow_playback);
        assert(sess.SessionStars() == 1);
        assert(sess.View().eng_snap->star_count == 1);
        assert(sess.View().eng_snap->follow_star_burst);

        MonoFrame frame;
        SceneModel sm{};
        sm.kind = SceneKind::Game;
        sm.game = sess.View();
        SceneComposer::Render(sm, frame);
        AssertStatusBoxClean(frame);
        // Star badge sits inside top-right of main flashcard (x in [616..676], y in [54..82]).
        int badge_ink = 0;
        for (int y = 54; y < 82; ++y) {
            for (int x = 616; x < 676; ++x) {
                if (frame.IsBlack(x, y)) ++badge_ink;
            }
        }
        assert(badge_ink > 300);

        // Finishing follow playback clears burst while keeping earned star count.
        sess.FinishFollowPlayback(3500);
        assert(!sess.View().eng_snap->follow_star_burst);
        assert(sess.View().eng_snap->star_count == 1);
        sm.game = sess.View();
        SceneComposer::Render(sm, frame);
        AssertStatusBoxClean(frame);
    }

    // 4. Unit Picker bottom rail card: "10W" count label has ZERO collision with 144x112 frame border!
    {
        EnglishVisualSnap snap{};
        snap.view_mode = EnglishViewMode::UnitSelect;
        snap.deck_kind = static_cast<uint8_t>(EnglishDeckKind::Hanzi);
        snap.star_count = 12;
        snap.hero_present = true;
        std::snprintf(snap.title_zh_fallback, sizeof(snap.title_zh_fallback), "象形识字");
        std::snprintf(snap.header_ascii, sizeof(snap.header_ascii), "Unit 1 / 3");
        std::snprintf(snap.hero_title_en, sizeof(snap.hero_title_en), "Unit 1");
        std::snprintf(snap.hero_sub_en, sizeof(snap.hero_sub_en), "Words 1 - 10");
        snap.rail_count = 3;
        snap.rail_highlight = 0;
        for (uint8_t i = 0; i < 3; ++i) {
            auto& c = snap.rail_cards[i];
            c.present = true;
            c.has_art_bits = true;
            std::snprintf(c.top_ascii, sizeof(c.top_ascii), "10W");
            std::snprintf(c.bot_ascii, sizeof(c.bot_ascii), "Unit %u", static_cast<unsigned>(i + 1));
            // Draw exact 144x112 outer border rectangle [2..141, 2..109] matching hanzi_nature.kep!
            auto set_art_px = [&](int px, int py) {
                c.art_bits[py * (kKepCardW / 8) + (px >> 3)] |= static_cast<uint8_t>(0x80u >> (px & 7));
            };
            for (int px = 2; px <= kKepCardW - 3; ++px) {
                set_art_px(px, 2);
                set_art_px(px, kKepCardH - 3);
            }
            for (int py = 2; py <= kKepCardH - 3; ++py) {
                set_art_px(2, py);
                set_art_px(kKepCardW - 3, py);
            }
        }

        GameView g{};
        g.sound = kSoundEnglish;
        g.sd = static_cast<uint8_t>(EnglishViewMode::UnitSelect);
        g.eng_snap = &snap;
        SceneModel sm{};
        sm.kind = SceneKind::Game;
        sm.game = g;
        MonoFrame frame;
        SceneComposer::Render(sm, frame);
        AssertStatusBoxClean(frame);

        // Verify card 0 (leftmost card in 3-card rail, GameCardX(0, 3) = 23) has a strictly white
        // >= 5px vertical corridor separating the 144x112 illustration border from the "10W" label!
        const int card0_x = 23;
        int art_right_ink = 0;
        int label_ink = 0;
        for (int y = 320; y <= 345; ++y) {
            if (frame.IsBlack(card0_x + 170, y)) ++art_right_ink;  // 29 + (144 - 3) = 170
            for (int x = card0_x + 179; x <= card0_x + 224; ++x) {
                if (frame.IsBlack(x, y)) ++label_ink;
            }
        }
        assert(art_right_ink > 10);
        assert(label_ink > 40);
        for (int y = 318; y <= 430; ++y) {
            for (int x = card0_x + 174; x <= card0_x + 178; ++x) {
                assert(!frame.IsBlack(x, y));
            }
        }
    }

    fs::remove_all(tmp_dir, ec);
}

}  // namespace

int main() {
    TestVocabularyAndLedgerFreeze();
    TestBrowseAndShortPressChinese();
    TestCategoryQuizAndMemoryEvent();
    TestKepPackShelfUnitsProgressAndAdpcm();
    TestAudioPackAndOfflineSynth();
    TestAllOfflineFlashcardsRenderCleanly();
    TestProgressV1CompatAndEpg2RoundTrip();
    TestDynamicReviewDeckMultiPackAndMistakeResolve();
    TestFollowReadCompareStateMachine();
    TestEnglishIndexCacheHitAndInvalidation();
    TestDeckKindAndStartWithSlugPrefix();
    TestUnifiedProgressStarsAndRailLabelClearance();
    std::cout << "PASS: 500-word KEP1 English flashcards, EPG2 review loop, follow-read compare & render\n";
    return 0;
}
