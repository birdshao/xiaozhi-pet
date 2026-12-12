// V10 brain & life enlightenment expansion:
//  1. 8 new 3-5 yo cognitive/math/logic/SEL/safety card games (GameChoice 56..63,
//     PlayGame 19..26, memory ids 60..67, spoken rules 0x4C3C..0x4C43 / KPS1 660..667,
//     PlayArt 550..599 & composites 0x3900..0x3DFF, zero touch of 514..549).
//  2. Ledger v5 1924 B binary layout freeze & ADR-012 reward guard.
//  3. Expansion of all 9 existing card banks (Shapes, Counting, SpotDiff, MamaBaby,
//     SizeOrder, Pattern, Classify, Shadow, LeftRight) to 36+ distinct rounds.
//  4. Full mathematical/logical answer verification, 0..3 star progression,
//     and ePaper status-corner & partial-refresh region invariants.
#include "kid_app/activity_list.h"
#include "kid_app/activity_recommend.h"
#include "kid_app/care_phrases.h"
#include "kid_app/care_session.h"
#include "kid_app/care_store.h"
#include "kid_app/game_rules.h"
#include "kid_app/memory_store.h"
#include "kid_app/mini_game.h"
#include "kid_app/motion_game.h"
#include "kid_app/pet_atomic_ledger.h"
#include "kid_app/play_content.h"
#include "kid_app/refresh_planner.h"
#include "kid_app/scene_model.h"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <map>
#include <set>
#include <string>
#include <vector>

using namespace kid_app;

namespace {

class FakeNvs : public PetAtomicLedger::Store {
public:
    BlobReadStatus Read(unsigned slot, Blob* out, size_t* length) override {
        if (slot > 1 || !out || !length) return BlobReadStatus::Error;
        if (!present[slot]) return BlobReadStatus::NotFound;
        *out = slots[slot];
        *length = lengths[slot];
        return BlobReadStatus::Ok;
    }
    bool Write(unsigned slot, const Blob& data) override {
        if (slot > 1) return false;
        slots[slot] = data;
        lengths[slot] = data.size();
        present[slot] = true;
        return true;
    }
    bool present[2]{};
    size_t lengths[2]{};
    Blob slots[2]{};
};

SceneModel MakeGameScene(const GameView& v) {
    SceneModel m{};
    m.kind = SceneKind::Game;
    m.game = v;
    return m;
}

void AssertStatusCornersClear(const MonoFrame& f) {
    for (int y = 0; y < SceneComposer::kStatusBottom; ++y)
        for (int x = 0; x < MonoFrame::kWidth; ++x)
            if (SceneComposer::InStatusBox(x, y)) assert(!f.IsBlack(x, y));
}

int InkInRect(const MonoFrame& f, int x0, int y0, int x1, int y1) {
    int n = 0;
    for (int y = y0; y < y1; ++y)
        for (int x = x0; x < x1; ++x)
            if (f.IsBlack(x, y)) ++n;
    return n;
}

bool SameAbove(const MonoFrame& a, const MonoFrame& b, int y_end) {
    for (int y = 0; y < y_end; ++y)
        for (int x = 0; x < MonoFrame::kWidth; ++x)
            if (a.IsBlack(x, y) != b.IsBlack(x, y)) return false;
    return true;
}

bool AllowedBrainArtId(uint16_t id) {
    // V21: OddOneOut & Classify reuse V19 SoundGuess instrument/home icons (528..541);
    // never define new Brain-only simple enum ids inside 514..549.
    return id == 0 || GameArtIsQuestion(id) || PlayArtValid(id);
}

// ---- 1. Exclusive IDs, mappings, and Ledger v5 1924 B freeze ----

void TestIdsAndLedgerFreeze() {
    static_assert(PetAtomicLedger::kBytes == 1924, "Ledger v5 1924 B binary layout frozen");
    static_assert(CareStore::kBytes == 96 && CareStore::kV5ExtBytes == 32, "CareStore layout frozen");

    struct Spec {
        PlayGame pg;
        uint8_t pg_val;
        GameChoice gc;
        uint8_t gc_val;
        uint16_t mem_id;
        GameKind kind;
        const char* name;
    };
    const Spec specs[8] = {
        {PlayGame::AddSub, 19, GameChoice::AddSub, 56, 60, GameKind::AddSub, "add_sub"},
        {PlayGame::CountCompare, 20, GameChoice::CountCompare, 57, 61, GameKind::CountCompare, "count_compare"},
        {PlayGame::OddOneOut, 21, GameChoice::OddOneOut, 58, 62, GameKind::OddOneOut, "odd_one_out"},
        {PlayGame::HalfMatch, 22, GameChoice::HalfMatch, 59, 63, GameKind::HalfMatch, "half_match"},
        {PlayGame::SequenceNext, 23, GameChoice::SequenceNext, 60, 64, GameKind::SequenceNext, "sequence_next"},
        {PlayGame::WhereIsIt, 24, GameChoice::WhereIsIt, 61, 65, GameKind::WhereIsIt, "where_is_it"},
        {PlayGame::EmotionMatch, 25, GameChoice::EmotionMatch, 62, 66, GameKind::EmotionMatch, "emotion_match"},
        {PlayGame::DailySafety, 26, GameChoice::DailySafety, 63, 67, GameKind::DailySafety, "daily_safety"},
    };

    for (const Spec& s : specs) {
        assert(static_cast<uint8_t>(s.pg) == s.pg_val);
        assert(static_cast<uint8_t>(s.gc) == s.gc_val);
        assert(GameChoiceOf(s.pg) == s.gc);
        assert(GameChoiceIsPlay(s.gc));
        assert(PlayGameOf(s.gc) == s.pg);
        assert(IsCardGame(s.pg));

        const PlayGameInfo* info = FindPlayGame(s.pg);
        assert(info && info->id == s.mem_id && info->kind == s.kind && !info->needs_motion);
        assert(std::string(info->name) == s.name);
        assert(std::string(GameKindName(s.kind)) == s.name);

        const Activity* row = FindActivity(s.gc);
        assert(row && row->group == ActivityGroup::Play && row->category == ActivityCategory::Brain);
        assert(row->needs == ActivityNeeds::None);
        assert(std::string(row->name) == s.name);
        assert(AllowedBrainArtId(row->art));

        assert(GameMemoryIdOfChoice(s.gc) == s.mem_id);
        assert(GameChoiceOfMemoryId(s.mem_id) == s.gc);

        // Spoken rules: 0x4C3C..0x4C43 and KPS1 660..667.
        assert(GameHasRule(s.mem_id));
        assert(GameRuleClip(s.mem_id) == static_cast<uint16_t>(0x4C00 + s.mem_id));
        assert(GameRuleKpsId(s.mem_id) == static_cast<uint16_t>(600 + s.mem_id));
        assert(IsGameRuleClip(GameRuleClip(s.mem_id)));
        assert(GameRuleGameId(GameRuleClip(s.mem_id)) == s.mem_id);
        assert(GameToneSamples(GameRuleClip(s.mem_id)) == 0);
        assert(PlayGamePromptText(s.pg)[0] != '\0');

        // Bedtime tidy-up prop & named diary phrase.
        assert(GameToyArt(s.mem_id) == row->art);
        assert(CarePhraseId(CareLine::DiaryGameNamed, static_cast<uint8_t>(s.mem_id),
                            Temperament::Gentle) == static_cast<uint16_t>(1400 + s.mem_id));

        // CareStore binary layout unchanged: StarSlotOfGameId returns -1 safely.
        assert(StarSlotOfGameId(s.mem_id) == -1);
    }

    // In-RAM GameMenu supports session/memory star display for ids 60..67.
    GameMenu menu;
    menu.SetGameStar(60, 2);
    menu.SetGameStar(67, 3);
    assert(menu.StarsOf(GameChoice::AddSub) == 2);
    assert(menu.StarsOf(GameChoice::DailySafety) == 3);
}

// ---- 2. Expansion of all 9 existing card banks (each >= 36 distinct rounds) ----

void TestExpandedExistingBanks() {
    const PlayGame existing[9] = {PlayGame::Shapes,    PlayGame::Counting, PlayGame::SpotDiff,
                                  PlayGame::MamaBaby,  PlayGame::SizeOrder, PlayGame::Pattern,
                                  PlayGame::Classify,  PlayGame::Shadow,    PlayGame::LeftRight};
    for (PlayGame g : existing) {
        size_t n = 0;
        const GameRound* bank = PlayBank(g, &n);
        assert(bank && n >= 36 && n <= GameSession::kMaxPool);
        std::set<std::array<uint16_t, 5>> distinct;
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            assert(GameRoundValid(r));
            assert(AllowedBrainArtId(r.question_art));
            for (uint8_t k = 0; k < r.option_count; ++k) assert(AllowedBrainArtId(r.option_art[k]));
            distinct.insert({r.question_art, r.option_art[0], r.option_art[1], r.option_art[2],
                             r.correct});
        }
        assert(distinct.size() >= 36);
    }

    // Classic V4 8 built-in rounds remain untouched at the front of Shapes / Counting.
    size_t sn = 0, cn = 0;
    const GameRound* shapes = PlayBank(PlayGame::Shapes, &sn);
    const GameRound* counts = PlayBank(PlayGame::Counting, &cn);
    assert(BuiltinGameRoundCount() == 8);
    for (size_t i = 0; i < 4; ++i) {
        assert(shapes[i].question_art == BuiltinGameRound(i).question_art);
        assert(counts[i].question_art == BuiltinGameRound(4 + i).question_art);
    }
}

// ---- 3. Full semantic verification of all 8 new game banks (>= 24 rounds each) ----

void TestNewGameBankSemantics() {
    const PlayGame v10_games[8] = {
        PlayGame::AddSub,       PlayGame::CountCompare, PlayGame::OddOneOut,
        PlayGame::HalfMatch,    PlayGame::SequenceNext, PlayGame::WhereIsIt,
        PlayGame::EmotionMatch, PlayGame::DailySafety};

    for (PlayGame g : v10_games) {
        size_t n = 0;
        const GameRound* bank = PlayBank(g, &n);
        assert(bank && n >= 24 && n <= GameSession::kMaxPool);
        const PlayGameInfo* info = FindPlayGame(g);
        assert(info != nullptr);
        std::set<std::array<uint16_t, 5>> distinct;
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            assert(GameRoundValid(r) && r.kind == info->kind);
            assert(AllowedBrainArtId(r.question_art));
            for (uint8_t k = 0; k < r.option_count; ++k) {
                assert(AllowedBrainArtId(r.option_art[k]));
                assert(GameToneSamples(r.option_clip[k]) > 0);
            }
            distinct.insert({r.question_art, r.option_art[0], r.option_art[1], r.option_art[2],
                             r.correct});
        }
        assert(distinct.size() == n);  // 100% unique rounds, zero duplicates
    }

    // 3.1 AddSub: exact arithmetic check on every round (1..10 in V21).
    {
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::AddSub, &n);
        assert(n == 48);
        for (size_t i = 0; i < n; ++i) {
            const uint16_t q = bank[i].question_art;
            assert(PlayAddSubArtValid(q));
            uint8_t base = 0, delta = 0, item = 0;
            bool sub = false;
            PlayAddSubDecode(q, &base, &sub, &delta, &item);
            const int ans = sub ? (static_cast<int>(base) - delta) : (static_cast<int>(base) + delta);
            assert(ans >= 1 && ans <= 10);
            uint16_t expect_art = 0;
            if (ans <= 5) expect_art = static_cast<uint16_t>(static_cast<int>(GameArt::Dots1) + ans - 1);
            else if (ans == 6) expect_art = static_cast<uint16_t>(PlayArt::Dots6);
            else if (ans == 7) expect_art = static_cast<uint16_t>(PlayArt::Dots7);
            else if (ans == 8) expect_art = static_cast<uint16_t>(PlayArt::Dots8);
            else if (ans == 9) expect_art = static_cast<uint16_t>(PlayArt::Dots9);
            else expect_art = static_cast<uint16_t>(PlayArt::Dots10);
            assert(bank[i].option_art[bank[i].correct] == expect_art);
        }
    }

    // 3.2 CountCompare: strictly largest (CompareMore) or strictly smallest (CompareLess), 1..10.
    {
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::CountCompare, &n);
        assert(n == 48);
        bool saw_more = false, saw_less = false, saw_over_6 = false;
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            const bool more = r.question_art == static_cast<uint16_t>(PlayArt::CompareMore);
            const bool less = r.question_art == static_cast<uint16_t>(PlayArt::CompareLess);
            assert(more || less);
            saw_more |= more;
            saw_less |= less;
            uint8_t right_cnt = 0;
            PlayBasketDecode(r.option_art[r.correct], &right_cnt, nullptr);
            if (right_cnt > 6) saw_over_6 = true;
            for (uint8_t k = 0; k < r.option_count; ++k) {
                assert(PlayBasketArtValid(r.option_art[k]));
                if (k == r.correct) continue;
                uint8_t cnt = 0;
                PlayBasketDecode(r.option_art[k], &cnt, nullptr);
                if (cnt > 6) saw_over_6 = true;
                if (more) assert(right_cnt > cnt);
                else assert(right_cnt < cnt);
            }
        }
        assert(saw_more && saw_less && saw_over_6);
    }

    // 3.3 OddOneOut: two items share a category, the correct one belongs to another category.
    {
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::OddOneOut, &n);
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            assert(PlayOddRowArtValid(r.question_art));
            uint16_t items[3] = {};
            uint8_t odd_pos = 0;
            PlayOddRowDecode(r.question_art, items, &odd_pos);
            assert(r.option_art[r.correct] == items[odd_pos]);
            const int odd_cat = PlayOddItemCategory(r.option_art[r.correct]);
            assert(odd_cat >= 0);
            int other_cats[2] = {}, oi = 0;
            for (uint8_t k = 0; k < 3; ++k) {
                if (k == r.correct) continue;
                other_cats[oi++] = PlayOddItemCategory(r.option_art[k]);
            }
            assert(other_cats[0] >= 0 && other_cats[0] == other_cats[1] && other_cats[0] != odd_cat);
        }
    }

    // 3.4 HalfMatch: left half on question card, matching right half on correct card.
    {
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::HalfMatch, &n);
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            assert(PlayHalfArtValid(r.question_art) && (r.question_art & 0x20) == 0);
            const uint8_t motif = static_cast<uint8_t>(r.question_art & 0x1F);
            assert(r.option_art[r.correct] == PlayHalfArt(motif, true));
            for (uint8_t k = 0; k < r.option_count; ++k) {
                assert(PlayHalfArtValid(r.option_art[k]) && (r.option_art[k] & 0x20) != 0);
                if (k != r.correct) assert((r.option_art[k] & 0x1F) != motif);
            }
        }
    }

    // 3.5 SequenceNext: hidden step (0, 1, or 2) matches PlaySeqStepArt(story, hidden).
    {
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::SequenceNext, &n);
        std::set<uint8_t> hidden_seen;
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            assert(PlaySeqStripArtValid(r.question_art));
            const uint8_t story = static_cast<uint8_t>((r.question_art >> 2) & 0x1F);
            const uint8_t hidden = static_cast<uint8_t>(r.question_art & 3);
            hidden_seen.insert(hidden);
            assert(r.option_art[r.correct] == PlaySeqStepArt(story, hidden));
        }
        assert(hidden_seen.size() == 3);  // beginning (0), middle (1), and next (2) all covered
    }

    // 3.6 WhereIsIt: all 5 spatial positions (above, below, inside, left, right) verified.
    {
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::WhereIsIt, &n);
        std::set<uint8_t> pos_seen;
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            assert(PlayWhereArtValid(r.question_art) && r.question_art < 0x3D40);
            const uint8_t pos = static_cast<uint8_t>(r.question_art & 7);
            pos_seen.insert(pos);
            for (uint8_t k = 0; k < r.option_count; ++k) {
                assert(PlayWhereArtValid(r.option_art[k]) && r.option_art[k] >= 0x3D40);
                if (k == r.correct) assert((r.option_art[k] & 7) == pos);
                else assert((r.option_art[k] & 7) != pos);
            }
        }
        assert(pos_seen.size() == 5);
    }

    // 3.7 EmotionMatch: bidirectional situation <-> emotion face consistency.
    {
        auto emo_of = [](uint16_t art) -> int {
            switch (static_cast<PlayArt>(art)) {
                case PlayArt::FaceHappy:
                case PlayArt::SitGift:
                case PlayArt::SitIceCream:
                case PlayArt::Cake:
                    return 0;
                case PlayArt::FaceSad:
                case PlayArt::SitTowerFall:
                case PlayArt::SitSpilledCup:
                    return 1;
                case PlayArt::FaceScared:
                case PlayArt::SitThunder:
                case PlayArt::SitLoudBoom:
                    return 2;
                case PlayArt::FaceSleepy:
                case PlayArt::SitBedMoon:
                case PlayArt::Moon:
                case PlayArt::Sleep:
                    return 3;
                default:
                    return -1;
            }
        };
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::EmotionMatch, &n);
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            const int q_emo = emo_of(r.question_art);
            assert(q_emo >= 0);
            for (uint8_t k = 0; k < r.option_count; ++k) {
                const int o_emo = emo_of(r.option_art[k]);
                assert(o_emo >= 0);
                if (k == r.correct) assert(o_emo == q_emo);
                else assert(o_emo != q_emo);
            }
        }
    }

    // 3.8 DailySafety: cue -> safe habit / action mapping.
    {
        std::map<uint16_t, uint16_t> expected = {
            {static_cast<uint16_t>(PlayArt::TrafficStop), static_cast<uint16_t>(PlayArt::StopStand)},
            {static_cast<uint16_t>(PlayArt::TrafficGo), static_cast<uint16_t>(PlayArt::WalkCross)},
            {static_cast<uint16_t>(PlayArt::HotKettle), static_cast<uint16_t>(PlayArt::NoTouchHand)},
            {static_cast<uint16_t>(PlayArt::DirtyHands), static_cast<uint16_t>(PlayArt::SoapHands)},
            {static_cast<uint16_t>(PlayArt::SitTowerFall), static_cast<uint16_t>(PlayArt::ToyBoxTidy)},
            {static_cast<uint16_t>(PlayArt::Rain), static_cast<uint16_t>(PlayArt::Umbrella)},
            {static_cast<uint16_t>(PlayArt::ThermoHot), static_cast<uint16_t>(PlayArt::CupFull)},
            {static_cast<uint16_t>(PlayArt::Sun), static_cast<uint16_t>(PlayArt::Hat)},
            {static_cast<uint16_t>(PlayArt::SitBedMoon), static_cast<uint16_t>(PlayArt::Sleep)},
            {static_cast<uint16_t>(PlayArt::Snow), static_cast<uint16_t>(PlayArt::Gloves)},
        };
        size_t n = 0;
        const GameRound* bank = PlayBank(PlayGame::DailySafety, &n);
        for (size_t i = 0; i < n; ++i) {
            const GameRound& r = bank[i];
            auto it = expected.find(r.question_art);
            assert(it != expected.end());
            assert(r.option_art[r.correct] == it->second);
        }
    }
}

// ---- 4. 0..3 star progression, deterministic sessions, and ADR-012 ledger guard ----

void TestSessionsAndLedgerGuard() {
    FakeNvs nvs;
    PetAtomicLedger ledger(nvs);
    assert(ledger.Load() == PetAtomicLedger::LoadResult::Empty);
    assert(ledger.InitializeFresh());
    ledger.SetProjection(false);

    uint64_t next_ev_id = 1;
    const PlayGame v10_games[8] = {
        PlayGame::AddSub,       PlayGame::CountCompare, PlayGame::OddOneOut,
        PlayGame::HalfMatch,    PlayGame::SequenceNext, PlayGame::WhereIsIt,
        PlayGame::EmotionMatch, PlayGame::DailySafety};

    for (PlayGame g : v10_games) {
        const PlayGameInfo* info = FindPlayGame(g);
        assert(info != nullptr);
        for (uint8_t stars : {uint8_t{0}, uint8_t{1}, uint8_t{2}, uint8_t{3}}) {
            const StarCardPool sel = PlayPoolForStars(g, stars);
            assert(sel.pool && sel.count >= 15);
            assert(sel.rounds == (stars >= 3 ? 4 : 3));

            GameSession a, b;
            GameOutput oa{}, ob{};
            assert(a.Start(sel.pool, sel.count, info->id, 20261129u, sel.rounds, 1000, &oa));
            assert(b.Start(sel.pool, sel.count, info->id, 20261129u, sel.rounds, 1000, &ob));
            assert(oa.clip == GameRuleClip(info->id));
            assert(a.View() == b.View());

            uint32_t now = 1000;
            for (uint8_t r = 0; r < sel.rounds; ++r) {
                while (a.View().highlight < a.Current().correct) a.Input(GameInput::Down, now += 25);
                while (a.View().highlight > a.Current().correct) a.Input(GameInput::Up, now += 25);
                assert(a.Input(GameInput::Press, now += 25).right);
                now += GameSession::kRightMs;
                a.Tick(now);
            }
            assert(a.Result().end == GameEnd::Completed && a.Result().correct == sel.rounds);

            MemoryEvent ev{};
            assert(GameCompletedMemoryEvent(a.Result(), next_ev_id++, 300, &ev));
            assert(ev.source == MemorySource::Device && ev.option == info->id);
            assert(ledger.RecordMemory(ev, 300 * 1440u + 600) == CommitResult::Committed);
            assert(ledger.Memory().Today().last_game == info->id);
        }

        // ADR-012: Voice and Network can never record GAME_COMPLETED for V10 games.
        for (MemorySource bad : {MemorySource::Voice, MemorySource::Network}) {
            MemoryEvent spoof{};
            spoof.id = next_ev_id++;
            spoof.kind = MemoryEventKind::GameCompleted;
            spoof.source = bad;
            spoof.day = 300;
            spoof.option = info->id;
            assert(ledger.RecordMemory(spoof, 300 * 1440u + 610) == CommitResult::Rejected);
        }
    }
}

// ---- 5. Vector art rendering, distinctness, and ePaper region invariants ----

void TestBrainArtRenderingAndRegions() {
    // 5.1 514..544 are owned by V9-3C SoundGuess; 545..549 remain unused.
    for (uint16_t id = 514; id <= 544; ++id) assert(PlayArtSimple(id));
    for (uint16_t id = 545; id <= 549; ++id) assert(!PlayArtSimple(id));

    // 5.2 Every simple PlayArt 550..599 draws substantial ink, clears status corners,
    //     and produces a unique bitmap on the question card.
    std::set<std::vector<uint8_t>> bitmaps;
    for (uint16_t id = 550; id <= 599; ++id) {
        assert(PlayArtSimple(id) && PlayArtValid(id));
        GameView v{};
        v.round = 1;
        v.rounds = 3;
        v.option_count = 3;
        v.highlight = 0;
        v.question_art = id;
        v.options = {id, static_cast<uint16_t>(GameArt::Star), static_cast<uint16_t>(GameArt::Circle)};
        v.option_stars = {3, 1, 0};  // also verify inside 3-star double-bordered answer card!
        MonoFrame f;
        SceneComposer::Render(MakeGameScene(v), f);
        AssertStatusCornersClear(f);
        assert(InkInRect(f, 340, 30, 624, 274) > 200);
        assert(InkInRect(f, 48, 330, 232, 456) > 150);

        // Extract question card interior [380..584] x [50..254] to verify uniqueness.
        std::vector<uint8_t> crop;
        crop.reserve(205 * 205);
        for (int y = 50; y <= 254; ++y)
            for (int x = 380; x <= 584; ++x)
                crop.push_back(f.IsBlack(x, y) ? 1 : 0);
        assert(bitmaps.insert(std::move(crop)).second);
    }
    assert(bitmaps.size() == 50);

    // 5.3 Every round of all 8 V10 banks renders cleanly on question + answer cards,
    //     clears InStatusBox, and keeps dial highlight changes strictly below kGameRailTop.
    const PlayGame v10_games[8] = {
        PlayGame::AddSub,       PlayGame::CountCompare, PlayGame::OddOneOut,
        PlayGame::HalfMatch,    PlayGame::SequenceNext, PlayGame::WhereIsIt,
        PlayGame::EmotionMatch, PlayGame::DailySafety};
    for (PlayGame g : v10_games) {
        size_t n = 0;
        const GameRound* bank = PlayBank(g, &n);
        const PlayGameInfo* info = FindPlayGame(g);
        for (size_t i = 0; i < n; ++i) {
            GameSession s;
            GameOutput out{};
            const GameRound one[1] = {bank[i]};
            assert(s.Start(one, 1, info->id, 7, 1, 1000, &out));
            MonoFrame f0;
            SceneComposer::Render(MakeGameScene(s.View()), f0);
            AssertStatusCornersClear(f0);
            assert(InkInRect(f0, 340, 30, 624, 274) > 160);
            const GameView v0 = s.View();
            for (uint8_t card = 0; card < v0.option_count; ++card) {
                const int x =
                    (v0.option_count >= 3 ? 400 + (static_cast<int>(card) - 1) * 260
                                          : 400 + (2 * static_cast<int>(card) - 1) * 150) -
                    100;
                assert(InkInRect(f0, x + 8, 330, x + 192, 456) > 80);
            }
            if (i == 0) {
                s.Input(GameInput::Down, 1100);
                MonoFrame f1;
                SceneComposer::Render(MakeGameScene(s.View()), f1);
                AssertStatusCornersClear(f1);
                assert(SameAbove(f0, f1, SceneComposer::kGameRailTop - 16));
                RefreshPlanner planner;
                const SceneModel m0 = MakeGameScene(v0), m1 = MakeGameScene(s.View());
                assert(planner.Plan(m0) == RefreshMode::Full);
                planner.Completed(m0, RefreshMode::Full, true);
                assert(planner.Plan(m1) == RefreshMode::Partial);
            }
        }
    }
}

}  // namespace

int main() {
    TestIdsAndLedgerFreeze();
    TestExpandedExistingBanks();
    TestNewGameBankSemantics();
    TestSessionsAndLedgerGuard();
    TestBrainArtRenderingAndRegions();
    std::puts("test_v10_brain_games: ok");
    return 0;
}
