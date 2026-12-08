#include "kid_app/english_cards.h"

#include "kid_app/care_store.h"
#include "kid_app/memory_store.h"
#include "kid_app/pet_atomic_ledger.h"
#include "kid_app/scene_model.h"
#include "kid_app/sound_pack_reader.h"
#include "kid_app/sound_view.h"

#include <cassert>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <set>
#include <string>
#include <vector>

using namespace kid_app;

namespace {

class MemPackFile final : public StoryPackFile {
public:
    explicit MemPackFile(std::vector<uint8_t> data) : data_(std::move(data)) {}
    uint64_t Size() const override { return data_.size(); }
    bool ReadAt(uint32_t offset, void* out, size_t size) override {
        if (!out || static_cast<uint64_t>(offset) + size > data_.size()) return false;
        std::memcpy(out, data_.data() + offset, size);
        return true;
    }

private:
    std::vector<uint8_t> data_;
};

void Put16(std::vector<uint8_t>& b, size_t at, uint32_t v) {
    b[at] = static_cast<uint8_t>(v & 0xFFu);
    b[at + 1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

void Put32(std::vector<uint8_t>& b, size_t at, uint32_t v) {
    for (size_t i = 0; i < 4; ++i) b[at + i] = static_cast<uint8_t>((v >> (8u * i)) & 0xFFu);
}

std::vector<uint8_t> BuildTestKps1(uint16_t clip_id, const std::vector<int16_t>& pcm) {
    const uint32_t data_off = 32u + 16u;
    std::vector<uint8_t> b(data_off, 0);
    const uint32_t bytes = static_cast<uint32_t>(pcm.size() * 2u);
    for (int16_t s : pcm) {
        b.push_back(static_cast<uint8_t>(static_cast<uint16_t>(s) & 0xFFu));
        b.push_back(static_cast<uint8_t>((static_cast<uint16_t>(s) >> 8) & 0xFFu));
    }
    while (b.size() % 4u != 0) b.push_back(0);
    Put16(b, 32, clip_id);
    Put32(b, 36, data_off);
    Put32(b, 40, bytes);
    Put32(b, 44, SoundPackReader::Crc32(b.data() + data_off, bytes));
    std::memcpy(b.data(), "KPS1", 4);
    Put16(b, 4, 1);
    Put16(b, 6, 1);
    Put32(b, 8, 24000);
    Put32(b, 12, 1);
    Put32(b, 16, data_off);
    Put32(b, 20, static_cast<uint32_t>(b.size()));
    Put32(b, 24, SoundPackReader::Crc32(b.data() + 32, 16));
    Put32(b, 28, SoundPackReader::Crc32(b.data(), 28));
    return b;
}

void TestVocabularyAndLedgerFreeze() {
    // Frozen NVS Ledger v5 invariant: 1924 B untouched, English game IDs 70..75
    // have no NVS star slot (StarSlotOfGameId == -1).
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
        assert(w != nullptr);
        assert(w->global_index == i);
        assert(w->art != 0);
        assert(w->word_en[0] != '\0' && w->phrase_en[0] != '\0');
        assert(w->word_zh[0] != '\0' && w->quiz_en[0] != '\0');
        assert(std::string(w->word_en).find("\xC2\xB7") == std::string::npos);
        assert(std::string(w->word_zh).find("\xC2\xB7") == std::string::npos);
        assert(words.insert(w->word_en).second);
        assert(w->en_clip_id == kEngClipEnBase + i);
        assert(w->zh_clip_id == kEngClipZhBase + i);
        assert(w->quiz_clip_id == kEngClipQuizBase + i);
        assert(clips.insert(w->en_clip_id).second);
        assert(clips.insert(w->zh_clip_id).second);
        assert(clips.insert(w->quiz_clip_id).second);
    }
    assert(words.size() == 48 && clips.size() == 144);
}

void TestBrowseAndShortPressChinese() {
    EnglishCardSession sess;
    EnglishCardOutput out{};
    assert(sess.Start(EnglishCategory::Food, 12345, 1000, &out));
    assert(sess.Active() && sess.CurrentMode() == EnglishCardSession::Mode::Browse);
    assert(sess.CardIndex() == 0 && !sess.ZhHighlighted());
    assert(out.redraw && out.stop_audio && out.play_clip == kEngClipEnBase + 8);  // Apple pure EN

    // Dial Short Press -> highlights Chinese & plays Chinese meaning (200 + 8)
    out = sess.Input(GameInput::Press, 1200);
    assert(out.redraw && out.stop_audio && sess.ZhHighlighted());
    assert(out.play_clip == kEngClipZhBase + 8);

    // Second Short Press -> toggles back to Pure English (100 + 8)
    out = sess.Input(GameInput::Press, 1400);
    assert(out.redraw && out.stop_audio && !sess.ZhHighlighted());
    assert(out.play_clip == kEngClipEnBase + 8);

    // Dial Down flips to Banana (auto-plays Pure English 100 + 9, resets Chinese)
    sess.Input(GameInput::Press, 1500);
    assert(sess.ZhHighlighted());
    out = sess.Input(GameInput::Down, 1600);
    assert(out.redraw && !sess.ZhHighlighted() && sess.CardIndex() == 1);
    assert(out.play_clip == kEngClipEnBase + 9);

    // Dial Up wraps back to 0 -> Up again wraps to card 8 (Quiz Challenge entry!)
    out = sess.Input(GameInput::Up, 1700);
    assert(sess.CardIndex() == 0 && out.play_clip == kEngClipEnBase + 8);
    out = sess.Input(GameInput::Up, 1800);
    assert(sess.CardIndex() == kEnglishQuizCardIndex && out.play_clip == kEngClipQuizInvite);

    // Long Press in Browse ends with GameEnd::Home
    out = sess.Input(GameInput::Long, 1900);
    assert(out.finished && !sess.Active() && sess.Result().end == GameEnd::Home);
}

void TestCategoryQuizAndMemoryEvent() {
    EnglishCardSession sess;
    EnglishCardOutput out{};
    assert(sess.Start(EnglishCategory::Animals, 999, 1000, &out));
    // Wrap Up once -> card 8 (Quiz entry) -> Press to start 3-round Listen & Pick quiz!
    sess.Input(GameInput::Up, 1100);
    assert(sess.CardIndex() == kEnglishQuizCardIndex);
    out = sess.Input(GameInput::Press, 1200);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Quiz);
    assert(out.redraw && out.play_clip >= kEngClipQuizBase &&
           out.play_clip < kEngClipQuizBase + kEnglishWordsPerCategory);

    // Long Press inside Quiz returns smoothly to Browse card 0
    out = sess.Input(GameInput::Long, 1300);
    assert(sess.CurrentMode() == EnglishCardSession::Mode::Browse && sess.CardIndex() == 0);
    assert(out.play_clip == kEngClipEnBase);

    // Re-enter Quiz and play all 3 rounds to completion
    sess.Input(GameInput::Up, 1400);
    out = sess.Input(GameInput::Press, 1500);
    uint32_t now = 1600;
    for (int r = 0; r < EnglishCardSession::kQuizRounds; ++r) {
        const GameView v = sess.View();
        assert(v.sound == 0 && v.round == r + 1 && v.rounds == 3 && v.option_count == 3);
        // Find which option matches the target word encoded in out.play_clip
        const uint8_t target_idx = static_cast<uint8_t>(out.play_clip - kEngClipQuizBase);
        const EnglishWordEntry* target = EnglishWordByGlobalIndex(target_idx);
        assert(target != nullptr);
        uint8_t answer_slot = 0;
        for (uint8_t s = 0; s < 3; ++s) {
            if (v.options[s] == target->art) answer_slot = s;
        }
        if (r == 1) {
            // Deliberately try wrong once first, then right!
            const uint8_t wrong_slot = static_cast<uint8_t>((answer_slot + 1) % 3);
            while (sess.View().highlight < wrong_slot) sess.Input(GameInput::Down, now += 50);
            auto wout = sess.Input(GameInput::Press, now += 50);
            assert(!wout.right && sess.View().feedback == GameFeedback::TryAgain);
            assert(wout.play_clip == target->quiz_clip_id);
        }
        while (sess.View().highlight < answer_slot) sess.Input(GameInput::Down, now += 50);
        while (sess.View().highlight > answer_slot) sess.Input(GameInput::Up, now += 50);
        auto rout = sess.Input(GameInput::Press, now += 50);
        assert(rout.right && sess.View().feedback == GameFeedback::Right);
        assert(rout.play_clip == target->en_clip_id);
        out = sess.Tick(now += EnglishCardSession::kRightMs + 10);
    }
    assert(out.finished && out.quiz_completed && !sess.Active());
    assert(sess.Result().end == GameEnd::Completed && sess.Result().correct == 3);
    assert(sess.Result().game_id == EnglishGameId(EnglishCategory::Animals));

    MemoryEvent ev{};
    assert(GameCompletedMemoryEvent(sess.Result(), 42, 100, &ev));
    assert(ev.option == 70);
}

void TestAudioPackAndSynthFallback() {
    // Offline synth fallback produces non-zero PCM energy with no pack.
    EnglishCardClip synth{};
    assert(LoadEnglishCardClip(kEngClipEnBase + 8, nullptr, &synth));
    assert(synth.source == EnglishCardClip::Source::Synth && synth.samples > 1000);
    std::vector<int16_t> buf(480, 0);
    assert(synth.Copy(0, buf.data(), buf.size()) == buf.size());
    int64_t energy = 0;
    for (int16_t s : buf) energy += (s < 0 ? -s : s);
    assert(energy > 10000);

    // KPS1 pack takes priority when clip is present.
    std::vector<int16_t> raw(2400, 1234);
    MemPackFile mf(BuildTestKps1(kEngClipZhBase + 8, raw));
    SoundPackReader reader;
    assert(reader.Open(mf));
    EnglishCardClip pack_clip{};
    assert(LoadEnglishCardClip(kEngClipZhBase + 8, &reader, &pack_clip));
    assert(pack_clip.source == EnglishCardClip::Source::Pack && pack_clip.samples == 2400);
    assert(pack_clip.Copy(0, buf.data(), buf.size()) == buf.size());
    assert(buf[0] == 1234 && buf[479] == 1234);
}

void TestAllFlashcardsRenderCleanly() {
    // Render every single one of the 48 flashcards (both EN & ZH states) + Quiz card:
    // verify InStatusBox (y < 40, x < 248 or x >= 632) stays 100% blank, and card has rich ink.
    for (uint8_t c = 0; c < kEnglishCategoryCount; ++c) {
        for (uint8_t idx = 0; idx <= kEnglishQuizCardIndex; ++idx) {
            GameView g{};
            g.sound = kSoundEnglish;
            g.sa = c;
            g.sb = idx;
            g.sc = 0;
            SceneModel sm{SceneKind::Game};
            sm.game = g;
            MonoFrame f;
            SceneComposer::Render(sm, f);

            int card_ink = 0;
            for (int y = 0; y < MonoFrame::kHeight; ++y) {
                for (int x = 0; x < MonoFrame::kWidth; ++x) {
                    if (SceneComposer::InStatusBox(x, y)) {
                        assert(!f.IsBlack(x, y));
                    }
                    if (x >= 290 && x <= 680 && y >= 50 && y <= 450 && f.IsBlack(x, y)) {
                        ++card_ink;
                    }
                }
            }
            assert(card_ink > 3500);

            if (idx < kEnglishWordsPerCategory && idx == 0) {
                // Short Press toggling Chinese pill changes the pill & badge region.
                sm.game.sc = 1;
                MonoFrame f_zh;
                SceneComposer::Render(sm, f_zh);
                int diff = 0;
                for (int y = 0; y < MonoFrame::kHeight; ++y) {
                    for (int x = 0; x < MonoFrame::kWidth; ++x) {
                        if (SceneComposer::InStatusBox(x, y)) assert(!f_zh.IsBlack(x, y));
                        if (f.IsBlack(x, y) != f_zh.IsBlack(x, y)) ++diff;
                    }
                }
                assert(diff > 1500);
            }
        }
    }
}

}  // namespace

int main() {
    TestVocabularyAndLedgerFreeze();
    TestBrowseAndShortPressChinese();
    TestCategoryQuizAndMemoryEvent();
    TestAudioPackAndSynthFallback();
    TestAllFlashcardsRenderCleanly();
    std::cout << "PASS: categorized English flashcards, press-for-Chinese, quiz & 48-card render\n";
    return 0;
}
