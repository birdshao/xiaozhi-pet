// V9-3BC host unit & E2E tests:
//  - 3B Rhythm Band (S2, GameChoice::RhythmBand = 55, memory id 44)
//  - 3C Sound Guess (G3, GameChoice 51..54, memory ids 40..43)
//  - Built-in public-domain song catalogue doubling (10 melodies, >= 2 lullabies)
#include "kid_app/activity_list.h"
#include "kid_app/activity_recommend.h"
#include "kid_app/game_rules.h"
#include "kid_app/melody_synth.h"
#include "kid_app/memory_store.h"
#include "kid_app/mini_game.h"
#include "kid_app/play_content.h"
#include "kid_app/refresh_planner.h"
#include "kid_app/rhythm_game.h"
#include "kid_app/scene_model.h"
#include "kid_app/song_player.h"
#include "kid_app/sound_guess.h"
#include "kid_app/prompt_scheduler.h"
#include "kid_app/sound_pack_reader.h"
#include "kid_app/sound_view.h"

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <set>
#include <string>
#include <vector>

using namespace kid_app;

namespace {

class MemoryPackFile final : public StoryPackFile {
public:
    explicit MemoryPackFile(std::vector<uint8_t> b) : bytes_(std::move(b)) {}
    uint64_t Size() const override { return bytes_.size(); }
    bool ReadAt(uint32_t offset, void* out, size_t size) override {
        if (!out || uint64_t(offset) + size > bytes_.size()) return false;
        std::memcpy(out, bytes_.data() + offset, size);
        return true;
    }

private:
    std::vector<uint8_t> bytes_;
};

void Put16(std::vector<uint8_t>& b, size_t at, uint32_t v) {
    b[at] = static_cast<uint8_t>(v);
    b[at + 1] = static_cast<uint8_t>(v >> 8);
}

void Put32(std::vector<uint8_t>& b, size_t at, uint32_t v) {
    for (int i = 0; i < 4; ++i) b[at + static_cast<size_t>(i)] = static_cast<uint8_t>(v >> (8 * i));
}

std::vector<uint8_t> EncodeKps(const std::map<uint16_t, std::vector<int16_t>>& clips) {
    const uint32_t count = static_cast<uint32_t>(clips.size());
    const uint32_t data = 32 + 16 * count;
    std::vector<uint8_t> b(data, 0);
    uint32_t i = 0;
    for (const auto& kv : clips) {
        while (b.size() % 4) b.push_back(0);
        const uint32_t offset = static_cast<uint32_t>(b.size());
        const uint32_t bytes = static_cast<uint32_t>(kv.second.size() * 2);
        for (int16_t s : kv.second) {
            b.push_back(static_cast<uint8_t>(s));
            b.push_back(static_cast<uint8_t>(static_cast<uint16_t>(s) >> 8));
        }
        const size_t r = 32 + 16 * i++;
        Put16(b, r, kv.first);
        Put32(b, r + 4, offset);
        Put32(b, r + 8, bytes);
        Put32(b, r + 12, SoundPackReader::Crc32(b.data() + offset, bytes));
    }
    std::memcpy(b.data(), "KPS1", 4);
    Put16(b, 4, 1);
    Put16(b, 6, count);
    Put32(b, 8, 24000);
    Put32(b, 12, 1);
    Put32(b, 16, data);
    Put32(b, 20, static_cast<uint32_t>(b.size()));
    Put32(b, 24, SoundPackReader::Crc32(b.data() + 32, 16 * count));
    Put32(b, 28, SoundPackReader::Crc32(b.data(), 28));
    return b;
}

double Rms(const std::vector<int16_t>& pcm) {
    if (pcm.empty()) return 0.0;
    double sum = 0.0;
    for (int16_t s : pcm) sum += double(s) * double(s);
    return std::sqrt(sum / double(pcm.size()));
}

int PeakAbs(const std::vector<int16_t>& pcm) {
    int peak = 0;
    for (int16_t s : pcm) peak = std::max(peak, std::abs(int(s)));
    return peak;
}

SceneModel GameModel(const GameView& g) {
    SceneModel m{};
    m.kind = SceneKind::Game;
    m.game = g;
    return m;
}

int Ink(const GameView& g) {
    MonoFrame f;
    SceneComposer::Render(GameModel(g), f);
    int n = 0;
    for (int y = 0; y < MonoFrame::kHeight; ++y)
        for (int x = 0; x < MonoFrame::kWidth; ++x) n += f.IsBlack(x, y) ? 1 : 0;
    return n;
}

int Diff(const GameView& a, const GameView& b) {
    MonoFrame fa, fb;
    SceneComposer::Render(GameModel(a), fa);
    SceneComposer::Render(GameModel(b), fb);
    int n = 0;
    for (int y = 0; y < MonoFrame::kHeight; ++y)
        for (int x = 0; x < MonoFrame::kWidth; ++x) n += fa.IsBlack(x, y) != fb.IsBlack(x, y) ? 1 : 0;
    return n;
}

void AssertCleanStatusAndCorners(const GameView& g) {
    MonoFrame f;
    SceneComposer::Render(GameModel(g), f);
    for (int y = 0; y < MonoFrame::kHeight; ++y)
        for (int x = 0; x < MonoFrame::kWidth; ++x)
            if (SceneComposer::InStatusBox(x, y)) assert(!f.IsBlack(x, y));
    for (int y = MonoFrame::kHeight - 12; y < MonoFrame::kHeight; ++y)
        for (int x : {0, 1, 2, 3, MonoFrame::kWidth - 4, MonoFrame::kWidth - 1})
            assert(!f.IsBlack(x, y));
}

void TestPercussionSynth() {
    assert(RhythmPatternCount() >= 8);
    for (size_t i = 0; i < RhythmPatternCount(); ++i) {
        const RhythmPattern& p = RhythmPatternAt(i);
        assert(p.id == i);
        assert(p.beat_count >= 2 && p.beat_count <= kMaxRhythmBeats);
        assert(p.beats[0].offset_ms == 0);
        for (uint8_t b = 1; b < p.beat_count; ++b)
            assert(p.beats[b].offset_ms > p.beats[b - 1].offset_ms);
    }

    const DrumVoice voices[] = {DrumVoice::Kick, DrumVoice::Shaker, DrumVoice::Woodblock,
                                DrumVoice::Cue, DrumVoice::Cheer};
    for (DrumVoice v : voices) {
        PercussionSynth ref_synth;
        assert(ref_synth.StartHit(v, 100));
        const uint32_t expected_len = PercussionSynth::VoiceSamples(v);
        assert(expected_len > 2000 && ref_synth.TotalSamples() == expected_len);
        std::vector<int16_t> full(expected_len);
        assert(ref_synth.Render(full.data(), full.size()) == expected_len);
        assert(ref_synth.Done());
        assert(full[0] == 0);
        assert(Rms(full) > 250.0);
        assert(PeakAbs(full) > 1500 && PeakAbs(full) <= 16000);

        // Chunk-size independence & determinism.
        for (size_t step : {size_t{1}, size_t{7}, size_t{480}, size_t{4096}}) {
            PercussionSynth s;
            assert(s.StartHit(v, 100));
            std::vector<int16_t> got;
            std::vector<int16_t> buf(step);
            while (!s.Done()) {
                const size_t n = s.Render(buf.data(), buf.size());
                assert(n > 0);
                got.insert(got.end(), buf.begin(), buf.begin() + static_cast<ptrdiff_t>(n));
            }
            assert(got == full);
        }

        // Volume 0 produces complete silence.
        PercussionSynth muted;
        assert(muted.StartHit(v, 0));
        std::vector<int16_t> silent(expected_len, 99);
        assert(muted.Render(silent.data(), silent.size()) == expected_len);
        assert(PeakAbs(silent) == 0);
    }

    // Full demo pattern renders every beat plus trailing cue deterministically.
    PercussionSynth demo_a, demo_b;
    const RhythmPattern& pat = RhythmPatternAt(6);
    assert(demo_a.StartDemo(pat, 80, true));
    assert(demo_b.StartDemo(pat, 80, true));
    std::vector<int16_t> da(demo_a.TotalSamples());
    assert(demo_a.Render(da.data(), da.size()) == da.size());
    std::vector<int16_t> db;
    int16_t chunk[113];
    while (!demo_b.Done()) {
        const size_t n = demo_b.Render(chunk, 113);
        db.insert(db.end(), chunk, chunk + n);
    }
    assert(da == db && Rms(da) > 200.0 && PeakAbs(da) <= 16000);
}

void AdvanceRhythmDemoToListen(RhythmSession& s, uint32_t* now_ms) {
    bool saw_demo_audio = false;
    bool entered_listen = false;
    for (int step = 0; step < 400 && s.Phase() == RhythmPhase::Demo; ++step) {
        *now_ms += 25;
        const RhythmOutput out = s.Tick(*now_ms);
        if (out.play_demo) saw_demo_audio = true;
        if (s.Phase() == RhythmPhase::Listen) {
            assert(out.redraw);
            entered_listen = true;
        }
    }
    assert(saw_demo_audio && entered_listen);
}

void TestRhythmSessionAndScene() {
    RhythmSession s;
    RhythmOutput out{};
    uint32_t t = 1000;
    assert(s.Start(12345, t, &out, /*stars=*/0));
    assert(out.redraw && out.clip == GameRuleClip(kRhythmBandGameId));
    assert(s.Phase() == RhythmPhase::Demo);
    assert(s.View().round == 1 && s.View().rounds == 3);

    // Round 1: tap with +-195 ms offsets -> passes within +-200 ms tolerance!
    AdvanceRhythmDemoToListen(s, &t);
    {
        const RhythmPattern pat = s.CurrentPattern();
        t += 300;
        const uint32_t anchor = t;
        out = s.Input(GameInput::Press, anchor);
        assert(!out.redraw && !out.right && out.play_hit == pat.beats[0].voice);

        // Hard shakes and unrequested gestures must NEVER count as taps.
        for (Gesture ignored : {Gesture::HardShake, Gesture::Pickup, Gesture::TiltLeft}) {
            const RhythmOutput g_out = s.OnGesture(ignored, anchor + 50);
            assert(!g_out.redraw && g_out.play_hit == DrumVoice::None && s.TapIndex() == 1);
        }

        for (uint8_t b = 1; b < pat.beat_count; ++b) {
            const int32_t jitter = (b % 2 == 1) ? 195 : -195;
            t = static_cast<uint32_t>(static_cast<int32_t>(anchor + pat.beats[b].offset_ms) + jitter);
            // Mix GentleShake and DialPress to prove both asked-for inputs work.
            out = (b == 1) ? s.OnGesture(Gesture::GentleShake, t)
                           : s.Input(GameInput::Press, t);
            if (b + 1 < pat.beat_count) {
                assert(!out.redraw && !out.right && out.play_hit == pat.beats[b].voice);
            } else {
                assert(out.redraw && out.right && out.play_hit == DrumVoice::Cheer);
                assert(s.Phase() == RhythmPhase::Cheer);
            }
        }
    }

    // Finish Cheer -> Round 2 Demo (already emits play_demo immediately).
    t += RhythmSession::kCheerMs + 10;
    out = s.Tick(t);
    assert(out.redraw && out.play_demo && s.Phase() == RhythmPhase::Demo && s.View().round == 2);
    t += RhythmSession::DemoDurationMs(s.CurrentPattern()) + 10;
    out = s.Tick(t);
    assert(out.redraw && s.Phase() == RhythmPhase::Listen);

    // Round 2: intentionally miss beat 2 (+260 ms > 200 ms) -> gentle re-demo once,
    // then miss again -> moves to Round 3 with zero penalty!
    {
        const RhythmPattern pat = s.CurrentPattern();
        t += 200;
        out = s.Input(GameInput::Press, t);
        assert(!out.redraw && out.play_hit == pat.beats[0].voice);
        t += pat.beats[1].offset_ms + 260;
        out = s.Input(GameInput::Press, t);
        assert(out.redraw && !out.right && out.play_hit == DrumVoice::Woodblock);
        assert(s.Phase() == RhythmPhase::Demo && s.View().retried);
        assert(s.Result().correct == 1);  // never decremented

        AdvanceRhythmDemoToListen(s, &t);
        t += 200;
        (void)s.Input(GameInput::Press, t);
        t += pat.beats[1].offset_ms + 280;
        out = s.Input(GameInput::Press, t);
        assert(out.redraw && !out.right && s.Phase() == RhythmPhase::Demo);
        assert(s.View().round == 3 && !s.View().retried);
    }

    // Round 3: tap accurately -> Cheer -> Completed -> GAME_COMPLETED(44, Device).
    AdvanceRhythmDemoToListen(s, &t);
    {
        const RhythmPattern pat = s.CurrentPattern();
        t += 250;
        const uint32_t anchor = t;
        for (uint8_t b = 0; b < pat.beat_count; ++b) {
            t = anchor + pat.beats[b].offset_ms;
            out = s.Input(GameInput::Press, t);
        }
        assert(out.right && s.Phase() == RhythmPhase::Cheer);
        t += RhythmSession::kCheerMs + 10;
        out = s.Tick(t);
        assert(out.finished && out.clip == kGameClipBye);
        assert(s.Result().end == GameEnd::Completed && s.Result().correct == 2);
    }

    MemoryEvent mem{};
    assert(GameCompletedMemoryEvent(s.Result(), 11, 100, &mem));
    assert(mem.kind == MemoryEventKind::GameCompleted);
    assert(mem.source == MemorySource::Device);
    assert(mem.option == kRhythmBandGameId);
    assert(GameChoiceOfMemoryId(mem.option) == GameChoice::RhythmBand);

    // Star progression: higher stars select higher-tier patterns deterministically.
    uint8_t max_beats_s0 = 0, min_beats_s3 = 99;
    for (uint32_t seed = 1; seed <= 8; ++seed) {
        RhythmSession s0, s3;
        RhythmOutput o0{}, o3{};
        assert(s0.Start(seed, 0, &o0, 0) && s3.Start(seed, 0, &o3, 3));
        max_beats_s0 = std::max(max_beats_s0, s0.CurrentPattern().beat_count);
        min_beats_s3 = std::min(min_beats_s3, s3.CurrentPattern().beat_count);
    }
    assert(max_beats_s0 == 2 && min_beats_s3 >= 3);

    // Scene rendering & RefreshPlanner partial refresh across Demo -> Listen -> Cheer.
    const GameView demo_v = RhythmGameView({RhythmPhase::Demo, 1, 3, 4, 0b1010, false, GameFeedback::None});
    const GameView listen_v = RhythmGameView({RhythmPhase::Listen, 1, 3, 4, 0b1010, false, GameFeedback::None});
    const GameView cheer_v = RhythmGameView({RhythmPhase::Cheer, 1, 3, 4, 0b1010, false, GameFeedback::Right});
    for (const GameView& gv : {demo_v, listen_v, cheer_v}) {
        assert(gv.sound == kSoundRhythm && Ink(gv) > 2000);
        AssertCleanStatusAndCorners(gv);
    }
    assert(Diff(demo_v, listen_v) > 200 && Diff(listen_v, cheer_v) > 200);
    RefreshPlanner planner;
    planner.Completed(GameModel(demo_v), RefreshMode::Full, true);
    assert(planner.Plan(GameModel(listen_v)) == RefreshMode::Partial);
    planner.Completed(GameModel(listen_v), RefreshMode::Partial, true);
    assert(planner.Plan(GameModel(cheer_v)) == RefreshMode::Partial);
}

void TestSoundGuessCatalogueAndSynth() {
    assert(TotalSoundGuessQuestionCount() >= 32);
    std::set<std::string> names;
    for (uint8_t c = 0; c < kSoundGuessCategoryCount; ++c) {
        const auto cat = static_cast<SoundGuessCategory>(c);
        size_t n = 0;
        const SoundGuessItem* items = SoundGuessItems(cat, &n);
        assert(items && n >= 8);
        for (size_t i = 0; i < n; ++i) {
            assert(items[i].clip_id == i + 1);
            assert(items[i].name && items[i].name[0] != '\0');
            names.insert(std::string(SoundGuessCategoryName(cat)) + ":" + items[i].name);
            const uint16_t art = items[i].art;
            // Strictly within GameArt or existing/V9-3C PlayArt <= 549 (never 550+).
            assert(GameArtIsOption(art) || (PlayArtValid(art) && art <= 549));
        }
    }
    assert(names.size() == TotalSoundGuessQuestionCount());

    // Every new PlayArt 514..544 draws visible ink inside option cards without status/corner bleed.
    GameView blank_cards{};
    blank_cards.question_art = static_cast<uint16_t>(GameArt::Listen);
    blank_cards.option_count = 3;
    for (uint16_t art = 514; art <= 544; ++art) {
        assert(PlayArtValid(art) && !SoundArtValid(art) && !CareArtValid(art));
        GameView g = blank_cards;
        g.options = {art, art, art};
        assert(Diff(g, blank_cards) > 120);
        AssertCleanStatusAndCorners(g);
    }

    // All 10 procedural musical instruments are audible, unclipped, distinct & chunk-independent.
    std::vector<std::vector<int16_t>> inst_waves(10);
    for (uint16_t id = 1; id <= 10; ++id) {
        const size_t total = InstrumentSynth::TotalSamples(id);
        assert(total >= 22000);
        auto& w = inst_waves[id - 1];
        w.resize(total);
        assert(InstrumentSynth::Render(id, 0, w.data(), total, 100) == total);
        assert(Rms(w) > 150.0 && PeakAbs(w) > 1500 && PeakAbs(w) <= 16000);

        std::vector<int16_t> chunked;
        int16_t buf[137];
        size_t off = 0;
        while (off < total) {
            const size_t n = InstrumentSynth::Render(id, off, buf, 137, 100);
            assert(n > 0);
            chunked.insert(chunked.end(), buf, buf + n);
            off += n;
        }
        assert(chunked == w);

        std::vector<int16_t> muted(240, 42);
        assert(InstrumentSynth::Render(id, 0, muted.data(), muted.size(), 0) == muted.size());
        assert(PeakAbs(muted) == 0);
    }
    for (size_t i = 0; i < inst_waves.size(); ++i) {
        for (size_t j = i + 1; j < inst_waves.size(); ++j) {
            const size_t cmp_n = std::min(inst_waves[i].size(), inst_waves[j].size());
            int64_t diff_sum = 0;
            for (size_t k = 0; k < cmp_n; ++k)
                diff_sum += std::abs(int(inst_waves[i][k]) - int(inst_waves[j][k]));
            assert(diff_sum / static_cast<int64_t>(cmp_n) > 150);
        }
    }
}

void PlayOneSoundGuessSession(SoundGuessCategory cat, const SoundPackReader* pack, uint8_t stars,
                              bool test_wrong_and_repeat) {
    SoundGuessSession s;
    SoundGuessOutput out{};
    uint32_t t = 5000;
    assert(s.Start(cat, pack, 777 + stars, t, &out, stars));
    assert(out.redraw && out.refusal == SoundGuessRefusal::None);
    assert(out.clip == GameRuleClip(SoundGuessGameId(cat)));
    assert(out.play_sound == s.CurrentSoundClipId() && out.sound_after_clip);

    const uint8_t rounds = s.View().rounds;
    assert(rounds == CardGameRoundsForStars(stars));

    for (uint8_t r = 0; r < rounds; ++r) {
        AssertCleanStatusAndCorners(s.View());
        if (test_wrong_and_repeat && r == 0) {
            // 12 s idle repeats the mystery sound once.
            t += SoundGuessSession::kRepeatPromptMs + 10;
            out = s.Tick(t);
            assert(out.play_sound == s.CurrentSoundClipId() && !out.finished);

            // Pick a wrong option twice: TryAgain replays sound, then Reveal shows answer calmly.
            const uint8_t wrong = (s.CorrectOption() + 1) % 3;
            while (s.View().highlight != wrong) {
                t += 50;
                (void)s.Input(s.View().highlight < wrong ? GameInput::Down : GameInput::Up, t);
            }
            t += 50;
            out = s.Input(GameInput::Press, t);
            assert(!out.right && out.stop_sound && out.clip == kGameClipTryAgain);
            assert(out.play_sound == s.CurrentSoundClipId() && out.sound_after_clip);
            assert(s.View().feedback == GameFeedback::TryAgain);

            t += 50;
            out = s.Input(GameInput::Press, t);
            assert(!out.right && out.stop_sound && out.clip == kGameClipReveal);
            assert(s.View().feedback == GameFeedback::Reveal);
            assert(s.View().highlight == s.CorrectOption());

            t += SoundGuessSession::kRevealMs + 10;
            out = s.Tick(t);
            assert(out.redraw && out.play_sound == s.CurrentSoundClipId());
            continue;
        }

        const uint8_t ans = s.CorrectOption();
        while (s.View().highlight != ans) {
            t += 50;
            out = s.Input(s.View().highlight < ans ? GameInput::Down : GameInput::Up, t);
            assert(out.redraw && GameToneSamples(out.clip) > 0);
        }
        t += 50;
        out = s.Input(GameInput::Press, t);
        assert(out.right && out.stop_sound && out.clip == kGameClipRight);
        t += SoundGuessSession::kRightMs + 10;
        out = s.Tick(t);
        if (r + 1 < rounds) {
            assert(!out.finished && out.redraw && out.play_sound == s.CurrentSoundClipId());
        } else {
            assert(out.finished && out.clip == kGameClipBye);
        }
    }

    MemoryEvent mem{};
    assert(GameCompletedMemoryEvent(s.Result(), 12, 101, &mem));
    assert(mem.source == MemorySource::Device);
    assert(mem.option == SoundGuessGameId(cat));
}

void TestSoundGuessOfflineAndRefusal(const char* draft_dir) {
    // 1. Without a TF card (pack == nullptr): Music works offline via Synth;
    //    Animals, Vehicles and Home strictly refuse with NoContent (never fake beeps).
    assert(SoundGuessPlayable(SoundGuessCategory::Music, nullptr));
    SoundGuessClip music_clip{};
    assert(LoadSoundGuessClip(SoundGuessCategory::Music, 1, nullptr, &music_clip));
    assert(music_clip.source == SoundGuessClip::Source::Synth && music_clip.samples >= 22000);
    PlayOneSoundGuessSession(SoundGuessCategory::Music, nullptr, /*stars=*/0, true);
    PlayOneSoundGuessSession(SoundGuessCategory::Music, nullptr, /*stars=*/3, false);

    for (SoundGuessCategory real_cat :
         {SoundGuessCategory::Animals, SoundGuessCategory::Vehicles, SoundGuessCategory::Home}) {
        assert(!SoundGuessPlayable(real_cat, nullptr));
        SoundGuessClip refused_clip{};
        assert(!LoadSoundGuessClip(real_cat, 1, nullptr, &refused_clip));
        assert(refused_clip.source == SoundGuessClip::Source::None);
        SoundGuessSession s;
        SoundGuessOutput out{};
        assert(!s.Start(real_cat, nullptr, 42, 0, &out));
        assert(out.refusal == SoundGuessRefusal::NoContent && !s.Active());

        // Fewer than 3 clips in pack also refuses cleanly.
        MemoryPackFile two_file(EncodeKps({{1, {100, -100, 200}}, {2, {300, -300, 400}}}));
        SoundPackReader two_pack;
        assert(two_pack.Open(two_file));
        assert(!SoundGuessPlayable(real_cat, &two_pack));
        assert(!s.Start(real_cat, &two_pack, 42, 0, &out));
        assert(out.refusal == SoundGuessRefusal::NoContent);
    }

    // 2. Recommendation & age band filtering when no TF sound packs are present.
    RecommendInput rec{};
    rec.sound_guess_mask = static_cast<uint8_t>(1u << static_cast<uint8_t>(SoundGuessCategory::Music));
    for (uint32_t d = 0; d < 40; ++d) {
        rec.day = 21000 + d;
        for (GameChoice c : RecommendToday(rec)) {
            assert(c != GameChoice::SoundAnimals && c != GameChoice::SoundVehicles &&
                   c != GameChoice::SoundHome);
        }
    }
    assert(!ActivitySuitsAge(GameChoice::SoundHome, AgeBand::Three));
    assert(ActivitySuitsAge(GameChoice::SoundHome, AgeBand::Four));
    assert(ActivitySuitsAge(GameChoice::SoundMusic, AgeBand::Three));
    assert(ActivitySuitsAge(GameChoice::RhythmBand, AgeBand::Three));

    // 3. Real KPS1 draft packs generated by tools/make_sound_guess_draft.py.
    assert(draft_dir && draft_dir[0] != '\0');
    for (uint8_t c = 0; c < kSoundGuessCategoryCount; ++c) {
        const auto cat = static_cast<SoundGuessCategory>(c);
        SoundPackFilePort port;
        SoundPackReader pack;
        assert(port.Open(draft_dir, SoundGuessPackName(cat)));
        assert(pack.Open(port));
        assert(SoundGuessPlayable(cat, &pack));
        SoundGuessClip clip{};
        assert(LoadSoundGuessClip(cat, 1, &pack, &clip));
        assert(clip.source == SoundGuessClip::Source::Pack && clip.samples > 4000);
        std::vector<int16_t> pcm(512);
        assert(clip.Copy(0, pcm.data(), pcm.size()) == pcm.size());
        PlayOneSoundGuessSession(cat, &pack, /*stars=*/1, /*test_wrong_and_repeat=*/(c == 0));
    }
}

void TestDoubledBuiltinSongs() {
    assert(BuiltinMelodyCount() == 10);
    SongCatalog catalog;
    size_t lullabies = 0;
    for (size_t i = 0; i < BuiltinMelodyCount(); ++i) {
        const BuiltinMelody& m = BuiltinMelodyAt(i);
        if (m.lullaby) ++lullabies;
        assert(catalog.OfferBuiltin(static_cast<uint8_t>(i), m.id));
    }
    assert(lullabies >= 2);
    assert(catalog.Count() == 10);

    SongPlayer player;
    SongContext ctx{};
    ctx.card_mounted = false;
    SongOutput out{};
    assert(player.Open(0, ctx, catalog, &out));
    assert(player.View(0).phase == SongPhase::List && player.View(0).count == 10);

    SongPlayer quiet_player;
    ctx.quiet_hours = true;
    assert(quiet_player.Open(10, ctx, catalog, &out));
    assert(quiet_player.View(10).phase == SongPhase::List &&
           quiet_player.View(10).count == lullabies);
}

void TestPromptSeqHandoff() {
    assert(PromptSeqReached(0, 0));
    assert(PromptSeqReached(5, 0));
    assert(!PromptSeqReached(0, 1));
    assert(!PromptSeqReached(4, 5));
    assert(PromptSeqReached(5, 5));
    assert(PromptSeqReached(6, 5));
    // Wrap-around across uint32_t max.
    assert(!PromptSeqReached(0xFFFFFFFEu, 0xFFFFFFFFu));
    assert(PromptSeqReached(0xFFFFFFFFu, 0xFFFFFFFFu));
    assert(PromptSeqReached(1u, 0xFFFFFFFFu));
    assert(!PromptSeqReached(0xFFFFFFFFu, 1u));
}

}  // namespace

int main(int argc, char** argv) {
    assert(argc >= 2);
    TestPercussionSynth();
    TestRhythmSessionAndScene();
    TestSoundGuessCatalogueAndSynth();
    TestSoundGuessOfflineAndRefusal(argv[1]);
    TestDoubledBuiltinSongs();
    TestPromptSeqHandoff();
    std::cout << "rhythm and sound guess tests passed\n";
    return 0;
}
