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

}  // namespace

int main() {
    TestVocabularyAndLedgerFreeze();
    TestBrowseAndShortPressChinese();
    TestCategoryQuizAndMemoryEvent();
    TestKepPackShelfUnitsProgressAndAdpcm();
    TestAudioPackAndOfflineSynth();
    TestAllOfflineFlashcardsRenderCleanly();
    std::cout << "PASS: 500-word KEP1 English flashcards, IMA ADPCM, 4-mode units, progress & render\n";
    return 0;
}
