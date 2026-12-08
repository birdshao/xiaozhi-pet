// V10 child action guidance engine, two-syllable synth fallback, and visual
// hint badge tests (action_guide.{h,cc}, guide_draw.inc, sound_bank.cc).
#include "kid_app/action_guide.h"

#include "kid_app/activity_list.h"
#include "kid_app/book_shelf.h"
#include "kid_app/care_phrases.h"
#include "kid_app/game_rules.h"
#include "kid_app/motion_game.h"
#include "kid_app/pet_refresh_gate.h"
#include "kid_app/refresh_planner.h"
#include "kid_app/scene_model.h"
#include "kid_app/selftest_clock.h"
#include "kid_app/sound_bank.h"
#include "kid_app/sound_view.h"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <set>
#include <vector>

using namespace kid_app;

namespace {

class MemorySoundPackFile final : public StoryPackFile {
public:
    explicit MemorySoundPackFile(std::vector<uint8_t> bytes) : bytes_(std::move(bytes)) {}
    uint64_t Size() const override { return bytes_.size(); }
    bool ReadAt(uint32_t offset, void* out, size_t size) override {
        if (static_cast<uint64_t>(offset) + size > bytes_.size()) return false;
        std::memcpy(out, bytes_.data() + offset, size);
        return true;
    }

private:
    std::vector<uint8_t> bytes_;
};

void Put16(std::vector<uint8_t>& buf, size_t at, uint16_t v) {
    buf[at] = static_cast<uint8_t>(v & 0xFFu);
    buf[at + 1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

void Put32(std::vector<uint8_t>& buf, size_t at, uint32_t v) {
    for (size_t i = 0; i < 4; ++i) buf[at + i] = static_cast<uint8_t>((v >> (8 * i)) & 0xFFu);
}

std::vector<uint8_t> BuildSingleClipKps1(uint16_t clip_id, const std::vector<int16_t>& samples) {
    const uint32_t pcm_bytes = static_cast<uint32_t>(samples.size() * 2u);
    const uint32_t data_offset = 32u + 16u;
    const uint32_t total = data_offset + pcm_bytes;
    std::vector<uint8_t> blob(total, 0);
    std::memcpy(blob.data(), "KPS1", 4);
    Put16(blob, 4, 1);      // version
    Put16(blob, 6, 1);      // clip count
    Put32(blob, 8, 24000);  // sample rate
    Put32(blob, 12, 1);     // revision
    Put32(blob, 16, data_offset);
    Put32(blob, 20, total);

    for (size_t i = 0; i < samples.size(); ++i) {
        Put16(blob, data_offset + i * 2u, static_cast<uint16_t>(samples[i]));
    }
    const uint32_t pcm_crc = SoundPackReader::Crc32(blob.data() + data_offset, pcm_bytes);
    Put16(blob, 32, clip_id);
    Put16(blob, 34, 0);
    Put32(blob, 36, data_offset);
    Put32(blob, 40, pcm_bytes);
    Put32(blob, 44, pcm_crc);

    const uint32_t table_crc = SoundPackReader::Crc32(blob.data() + 32, 16);
    Put32(blob, 24, table_crc);
    const uint32_t head_crc = SoundPackReader::Crc32(blob.data(), 28);
    Put32(blob, 28, head_crc);
    return blob;
}

void AssertStatusAndBottomCornersClear(const MonoFrame& f) {
    for (int y = 0; y < SceneComposer::kStatusBottom; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            assert(!SceneComposer::InStatusBox(x, y) || !f.IsBlack(x, y));
        }
    }
    for (int y = MonoFrame::kHeight - 12; y < MonoFrame::kHeight; ++y) {
        for (int x : {0, 1, 2, 3, MonoFrame::kWidth - 4, MonoFrame::kWidth - 1}) {
            assert(!f.IsBlack(x, y));
        }
    }
}

int InkInRect(const MonoFrame& f, int x0, int y0, int x1, int y1) {
    int count = 0;
    for (int y = y0; y <= y1; ++y) {
        for (int x = x0; x <= x1; ++x) {
            if (f.IsBlack(x, y)) ++count;
        }
    }
    return count;
}

void TestIdsAndPhraseCatalog() {
    assert(ActionHintArtId(ActionHint::None) == 0);
    assert(!ActionHintArtValid(209) && !ActionHintArtValid(250));

    std::set<uint16_t> art_ids;
    for (size_t i = 1; i < kActionHintCount; ++i) {
        const auto hint = static_cast<ActionHint>(i);
        const uint16_t art = ActionHintArtId(hint);
        assert(art >= kActionHintArtFirst && art <= kActionHintArtLast);
        assert(ActionHintArtValid(art));
        assert(ActionHintFromArtId(art) == hint);
        assert(std::strlen(ActionHintName(hint)) > 0);
        assert(art_ids.insert(art).second);
        // Exclusive block 210..249: never overlaps any card/scene picture space.
        assert(!GameArtIsQuestion(art));
        assert(!MicArtValid(art));
        assert(!MenuArtValid(art));
        assert(!PlayArtValid(art));
        assert(!CareArtValid(art));
        assert(!SoundArtValid(art));
    }

    size_t phrase_count = 0;
    const GuidePhrase* phrases = GuidePhrases(&phrase_count);
    assert(phrases != nullptr);
    assert(phrase_count >= 16 && phrase_count <= 20);

    std::set<uint16_t> clip_ids;
    for (size_t i = 0; i < phrase_count; ++i) {
        const GuidePhrase& p = phrases[i];
        assert(p.id >= kGuideClipFirst && p.id <= kGuideClipLast);
        assert(IsGuideClipId(p.id));
        assert(FindGuidePhrase(p.id) == &p);
        assert(p.hint != ActionHint::None);
        assert(p.slug && std::strlen(p.slug) > 0);
        assert(p.text && std::strlen(p.text) > 6);
        assert(clip_ids.insert(p.id).second);
        if (i > 0) assert(phrases[i - 1].id < p.id);
        // Disjoint from spoken game rules (600 + game_id) and care phrases (1000..1999).
        assert(FindCarePhrase(p.id) == nullptr);
        for (uint16_t gid = 1; gid <= 64; ++gid) {
            assert(GameRuleKpsId(gid) != p.id);
        }
    }
    assert(!IsGuideClipId(749) && !IsGuideClipId(765) && !IsGuideClipId(800));
    assert(FindGuidePhrase(749) == nullptr);
}

void TestTwoSyllableFallbackAndSoundBank() {
    size_t phrase_count = 0;
    const GuidePhrase* phrases = GuidePhrases(&phrase_count);

    SoundBank bank_no_pack;
    SoundClip bad_clip{};
    assert(!bank_no_pack.LoadGuideClip(0, &bad_clip));
    assert(!bank_no_pack.LoadGuideClip(749, &bad_clip));
    assert(!bank_no_pack.LoadGuideClip(800, &bad_clip));

    for (size_t i = 0; i < phrase_count; ++i) {
        const uint16_t id = phrases[i].id;
        const size_t total = GuideFallbackSamples(id);
        assert(total > 2400 && total < 24000);  // 0.1 s .. 1.0 s

        std::vector<int16_t> direct(total, 0);
        assert(RenderGuideFallbackPcm(id, 0, direct.data(), total) == total);

        // Two non-silent syllables separated by a silent gap.
        const GuideTonePair pair = GuideFallbackTones(id);
        const size_t n1 = 24000u * pair.ms1 / 1000u;
        const size_t gap = 24000u * pair.gap_ms / 1000u;
        bool energy1 = false, energy2 = false;
        int32_t peak = 0;
        for (size_t k = 0; k < n1; ++k) {
            if (direct[k] != 0) energy1 = true;
            peak = std::max<int32_t>(peak, std::abs(static_cast<int>(direct[k])));
        }
        for (size_t k = n1; k < n1 + gap; ++k) {
            assert(direct[k] == 0);
        }
        for (size_t k = n1 + gap; k < total; ++k) {
            if (direct[k] != 0) energy2 = true;
            peak = std::max<int32_t>(peak, std::abs(static_cast<int>(direct[k])));
        }
        assert(energy1 && energy2);
        assert(peak > 1500 && peak < 9000);  // gentle volume

        // SoundBank without a pack streams deterministic GuideTone chunks.
        SoundClip clip{};
        assert(bank_no_pack.LoadGuideClip(id, &clip));
        assert(clip.source == SoundClip::Source::GuideTone);
        assert(std::strcmp(SoundSourceName(clip.source), "guide_tone") == 0);
        assert(clip.samples == total);

        std::vector<int16_t> chunked;
        int16_t frame[480]{};
        size_t offset = 0;
        while (const size_t got = clip.Copy(offset, frame, 480)) {
            chunked.insert(chunked.end(), frame, frame + got);
            offset += got;
        }
        assert(chunked.size() == total);
        assert(clip.Copy(total, frame, 480) == 0);
    }

    // With a verified KPS1 pack containing clip 755, LoadGuideClip prefers the
    // pack recording while unrecorded clip 756 still falls back to GuideTone.
    std::vector<int16_t> recorded(3600, 1234);
    MemorySoundPackFile mem_file(BuildSingleClipKps1(kGuideClipTiltBoard, recorded));
    SoundPackReader reader;
    assert(reader.Open(mem_file));
    SoundBank bank_with_pack;
    bank_with_pack.UsePack(&reader);

    SoundClip from_pack{};
    assert(bank_with_pack.LoadGuideClip(kGuideClipTiltBoard, &from_pack));
    assert(from_pack.source == SoundClip::Source::Pack);
    assert(from_pack.samples == recorded.size());
    int16_t sample_check[8]{};
    assert(from_pack.Copy(0, sample_check, 8) == 8 && sample_check[0] == 1234);

    SoundClip fallback{};
    assert(bank_with_pack.LoadGuideClip(kGuideClipShakeGentle, &fallback));
    assert(fallback.source == SoundClip::Source::GuideTone);
    assert(fallback.samples == GuideFallbackSamples(kGuideClipShakeGentle));
}

void TestFirstEntryAndQuietHours() {
    ActionGuideTracker tracker;
    const GuideEnv normal{};
    const GuideEnv quiet{true, true, true, ChildAgeBand::Age4};

    // First entry into each ActionHint (1..11) speaks once per boot.
    for (size_t i = 1; i < kActionHintCount; ++i) {
        const auto hint = static_cast<ActionHint>(i);
        assert(!tracker.HasSeen(hint));
        const GuideDecision first =
            tracker.EnterMode(hint, GuideIdleArea::None, static_cast<uint32_t>(i * 1000u), normal);
        assert(first.reason == GuideReason::FirstEntry);
        assert(first.hint == hint);
        assert(first.clip_id == FirstEntryGuideClip(hint));
        assert(tracker.HasSeen(hint));

        // Leaving and re-entering the same mode in this boot does not re-speak.
        tracker.EnterMode(ActionHint::None, GuideIdleArea::None,
                          static_cast<uint32_t>(i * 1000u + 200u), normal);
        const GuideDecision again = tracker.EnterMode(
            hint, GuideIdleArea::None, static_cast<uint32_t>(i * 1000u + 500u), normal);
        assert(again.reason == GuideReason::None && again.clip_id == 0 && again.hint == hint);
    }

    // Quiet hours: first entry still marks the hint and exposes visual hint,
    // but suppresses audio (clip_id == 0).
    tracker.Reset();
    const GuideDecision q =
        tracker.EnterMode(ActionHint::TiltBoard, GuideIdleArea::None, 5000, quiet);
    assert(q.reason == GuideReason::FirstEntry);
    assert(q.hint == ActionHint::TiltBoard);
    assert(q.clip_id == 0);
}

void TestWrongInputCorrectionAndCooldown() {
    SelfTestClock::SetForSelfTest(SelfTestClock::kRealPct);

    struct Case {
        SceneModel scene;
        ActionHint expected_hint;
        uint16_t expected_clip;
    };

    SceneModel ball{};
    ball.kind = SceneKind::Game;
    ball.game.motion = 1;
    ball.game.rounds = 3;

    SceneModel maze{};
    maze.kind = SceneKind::Game;
    maze.game.play = 4;
    maze.game.rounds = 2;

    SceneModel peek_down{};
    peek_down.kind = SceneKind::Game;
    peek_down.game.motion = 2;
    peek_down.game.hidden = false;

    SceneModel day_up{};
    day_up.kind = SceneKind::Game;
    day_up.game.play = 7;
    day_up.game.night = true;

    SceneModel dice{};
    dice.kind = SceneKind::Game;
    dice.game.play = 5;
    dice.game.question_art = static_cast<uint16_t>(PlayArt::ShakeMe);

    SceneModel bath{};
    bath.kind = SceneKind::Care;
    bath.care.kind = CareKind::Bath;

    SceneModel candle{};
    candle.kind = SceneKind::Game;
    candle.game.rounds = 1;
    candle.game.question_art = static_cast<uint16_t>(MicArt::Blow);

    SceneModel clap{};
    clap.kind = SceneKind::Game;
    clap.game.rounds = 2;
    clap.game.question_art = static_cast<uint16_t>(MicArt::Hand);

    const Case cases[] = {
        {ball, ActionHint::TiltBoard, kGuideClipCorrectTilt},
        {maze, ActionHint::TiltBoard, kGuideClipCorrectTilt},
        {peek_down, ActionHint::FlipFaceDown, kGuideClipCorrectFlipDown},
        {day_up, ActionHint::FlipFaceUp, kGuideClipCorrectFlipUp},
        {dice, ActionHint::ShakeGentle, kGuideClipCorrectShake},
        {bath, ActionHint::ShakeGentle, kGuideClipCorrectShake},
        {candle, ActionHint::MicBlow, kGuideClipCorrectBlow},
        {clap, ActionHint::MicClap, kGuideClipCorrectClap},
    };

    for (const Case& tc : cases) {
        ActionGuideTracker tracker;
        const GuideEnv env{};
        const GuideDecision enter = tracker.OnScene(tc.scene, 1000, env);
        assert(enter.hint == tc.expected_hint);

        // DialLong never counts as a wrong operation.
        GuideDecision d = tracker.OnInput(InputKind::DialLong, 1200, env);
        assert(d.reason == GuideReason::None && tracker.WrongStreak() == 0);

        // 1st wrong dial: streak = 1, no coaching yet.
        d = tracker.OnInput(InputKind::DialUp, 1500, env);
        assert(d.reason == GuideReason::None && d.clip_id == 0 && !d.redraw);
        assert(tracker.WrongStreak() == 1);

        // 2nd consecutive wrong dial: triggers gentle coaching + visual emphasis.
        d = tracker.OnInput(InputKind::DialPress, 1800, env);
        assert(d.reason == GuideReason::WrongInput);
        assert(d.hint == tc.expected_hint);
        assert(d.clip_id == tc.expected_clip);
        assert(d.emphasis && d.redraw);
        assert(tracker.WrongStreak() == 0 && tracker.Emphasis());

        // Inside the 10 s cooldown window: repeated dial presses never spam EPD or audio.
        for (uint32_t dt : {2000u, 4000u, 7000u, 9999u}) {
            tracker.OnInput(InputKind::DialDown, 1800 + dt - 100, env);
            const GuideDecision throttled = tracker.OnInput(InputKind::DialPress, 1800 + dt, env);
            assert(throttled.reason == GuideReason::None);
            assert(throttled.clip_id == 0 && !throttled.redraw);
        }

        // HardShake / None / Level never clear emphasis; a valid gesture immediately
        // returns ClearEmphasis (redraw = true, emphasis = false, clip_id = 0).
        const GuideDecision hard = tracker.OnGesture(Gesture::HardShake, 7500);
        assert(hard.reason == GuideReason::None && !hard.redraw && tracker.Emphasis());
        const GuideDecision cleared = tracker.OnGesture(Gesture::GentleShake, 8000);
        assert(cleared.reason == GuideReason::ClearEmphasis);
        assert(cleared.redraw && !cleared.emphasis && cleared.clip_id == 0);
        assert(cleared.hint == tc.expected_hint && !tracker.Emphasis());
        // A second gesture when emphasis is already false causes no extra redraw.
        const GuideDecision already_clear = tracker.OnGesture(Gesture::TiltLeft, 8200);
        assert(already_clear.reason == GuideReason::None && !already_clear.redraw);

        tracker.OnInput(InputKind::DialUp, 11700, env);
        const GuideDecision after_cooldown = tracker.OnInput(InputKind::DialDown, 11800, env);
        assert(after_cooldown.reason == GuideReason::WrongInput);
        assert(after_cooldown.clip_id == tc.expected_clip && after_cooldown.redraw);
    }

    // Accessibility red line: motion off / mic off never nags the child to tilt or blow.
    {
        ActionGuideTracker tracker;
        const GuideEnv no_motion_mic{false, false, false, ChildAgeBand::Age4};
        tracker.OnScene(ball, 1000, no_motion_mic);
        assert(tracker.CurrentHint() == ActionHint::DialPressHoldBack);
        tracker.OnInput(InputKind::DialUp, 1100, no_motion_mic);
        const GuideDecision d = tracker.OnInput(InputKind::DialPress, 1200, no_motion_mic);
        assert(d.reason == GuideReason::None && d.clip_id == 0 && !d.redraw);

        tracker.OnScene(candle, 2000, no_motion_mic);
        assert(tracker.CurrentHint() == ActionHint::DialPressHoldBack);
        tracker.OnInput(InputKind::DialUp, 2100, no_motion_mic);
        const GuideDecision d2 = tracker.OnInput(InputKind::DialPress, 2200, no_motion_mic);
        assert(d2.reason == GuideReason::None && d2.clip_id == 0 && !d2.redraw);

        SceneModel wooden{};
        wooden.kind = SceneKind::Game;
        wooden.game.play = 6;
        wooden.game.question_art = static_cast<uint16_t>(PlayArt::Dance);
        assert(InferSceneActionHint(wooden, no_motion_mic) == ActionHint::DialPressHoldBack);

        SceneModel home_talk{SceneKind::Home};
        home_talk.home_selection = 0;
        assert(InferSceneActionHint(home_talk, GuideEnv{}) == ActionHint::BootTalk);
        assert(InferSceneActionHint(home_talk, no_motion_mic) == ActionHint::DialSelectPress);
    }

    // Quiet hours: WrongInput shows visual emphasis without sound, and handles uint32 wrap.
    {
        ActionGuideTracker tracker;
        const GuideEnv quiet{true, true, true, ChildAgeBand::Age4};
        const uint32_t t0 = 0xFFFFF000u;
        tracker.OnScene(ball, t0, quiet);
        tracker.OnInput(InputKind::DialUp, t0 + 200u, quiet);
        const GuideDecision d = tracker.OnInput(InputKind::DialPress, t0 + 500u, quiet);
        assert(d.reason == GuideReason::WrongInput && d.clip_id == 0 && d.redraw && d.emphasis);
    }
}

void TestIdleReminderAndQuietHours() {
    ActionGuideTracker tracker;
    const GuideEnv normal{};
    const GuideEnv quiet{true, true, true, ChildAgeBand::Age4};

    // 1. Play menu: 10 s idle -> kGuideClipIdleSelect once.
    GameMenu menu;
    menu.Start(1000);
    SceneModel menu_scene{};
    menu_scene.kind = SceneKind::Game;
    menu_scene.game = menu.View();

    tracker.OnScene(menu_scene, 1000, normal);
    assert(tracker.Tick(10999, normal).reason == GuideReason::None);
    GuideDecision remind = tracker.Tick(11000, normal);
    assert(remind.reason == GuideReason::IdleRemind);
    assert(remind.clip_id == kGuideClipIdleSelect);
    assert(remind.redraw && remind.emphasis);
    // Does not repeat while still untouched.
    assert(tracker.Tick(25000, normal).reason == GuideReason::None);

    // Dial move resets idle timer; another 10 s idle reminds again.
    tracker.OnInput(InputKind::DialDown, 26000, normal);
    assert(!tracker.Emphasis());
    assert(tracker.Tick(35999, normal).reason == GuideReason::None);
    remind = tracker.Tick(36000, normal);
    assert(remind.reason == GuideReason::IdleRemind && remind.clip_id == kGuideClipIdleSelect);

    // 2. Bookshelf in quiet hours: 10 s idle -> visual emphasis only (clip_id == 0).
    SceneModel shelf_scene{};
    shelf_scene.kind = SceneKind::Shelf;
    shelf_scene.shelf.count = 3;
    shelf_scene.shelf.cards[0].present = true;
    tracker.OnScene(shelf_scene, 50000, quiet);
    remind = tracker.Tick(60000, quiet);
    assert(remind.reason == GuideReason::IdleRemind);
    assert(remind.clip_id == 0);
    assert(remind.redraw && remind.emphasis);

    // 3. Care feed picker (normal hours): 10 s idle -> kGuideClipIdleSelect.
    SceneModel feed_scene{};
    feed_scene.kind = SceneKind::Care;
    feed_scene.care.kind = CareKind::Feed;
    feed_scene.care.option_count = 3;
    tracker.OnScene(feed_scene, 80000, normal);
    remind = tracker.Tick(90000, normal);
    assert(remind.reason == GuideReason::IdleRemind && remind.clip_id == kGuideClipIdleSelect);

    // 4. Home and Sleep never trigger menu/shelf idle reminders.
    tracker.OnScene(SceneModel{SceneKind::Home}, 100000, normal);
    assert(tracker.Tick(130000, normal).reason == GuideReason::None);
}

void TestAgeBandThresholdsAndRhythmBand() {
    SelfTestClock::SetForSelfTest(SelfTestClock::kRealPct);

    SceneModel tilt_scene{};
    tilt_scene.kind = SceneKind::Game;
    tilt_scene.game.motion = 1;
    tilt_scene.game.rounds = 3;

    SceneModel shelf_scene{};
    shelf_scene.kind = SceneKind::Shelf;
    shelf_scene.shelf.count = 3;
    shelf_scene.shelf.cards[0].present = true;

    // 1. Age 3-4 (ChildAgeBand::Age3): 1st wrong dial coaches gently; 8000 ms idle reminder.
    {
        ActionGuideTracker tracker;
        GuideEnv env3{};
        env3.age_band = kGuideAge3To4;
        assert(ActionGuideTracker::WrongInputThreshold(env3.age_band) == 1);
        assert(ActionGuideTracker::IdleRemindMs(env3.age_band) == 8000);

        tracker.OnScene(tilt_scene, 1000, env3);
        const GuideDecision d1 = tracker.OnInput(InputKind::DialPress, 1300, env3);
        assert(d1.reason == GuideReason::WrongInput);
        assert(d1.clip_id == kGuideClipCorrectTilt && d1.emphasis && d1.redraw);

        const GuideDecision clr = tracker.OnGesture(Gesture::TiltRight, 1600);
        assert(clr.reason == GuideReason::ClearEmphasis && clr.redraw && !clr.emphasis);

        ActionGuideTracker idle3;
        idle3.OnScene(shelf_scene, 2000, env3);
        assert(idle3.Tick(9999, env3).reason == GuideReason::None);
        const GuideDecision rem3 = idle3.Tick(10000, env3);
        assert(rem3.reason == GuideReason::IdleRemind && rem3.clip_id == kGuideClipIdleShelf);
    }

    // 2. Age 5-6 / 6+ (ChildAgeBand::Age5 & Age6Plus): 3 wrong dials; 14000 ms idle reminder.
    for (ChildAgeBand older : {kGuideAge5To6, ChildAgeBand::Age6Plus}) {
        ActionGuideTracker tracker;
        GuideEnv env5{};
        env5.age_band = older;
        assert(ActionGuideTracker::WrongInputThreshold(older) == 3);
        assert(ActionGuideTracker::IdleRemindMs(older) == 14000);

        tracker.OnScene(tilt_scene, 1000, env5);
        assert(tracker.OnInput(InputKind::DialUp, 1200, env5).reason == GuideReason::None);
        assert(tracker.WrongStreak() == 1);
        assert(tracker.OnInput(InputKind::DialDown, 1400, env5).reason == GuideReason::None);
        assert(tracker.WrongStreak() == 2);
        const GuideDecision d3 = tracker.OnInput(InputKind::DialPress, 1600, env5);
        assert(d3.reason == GuideReason::WrongInput && d3.clip_id == kGuideClipCorrectTilt);

        ActionGuideTracker idle5;
        idle5.OnScene(shelf_scene, 5000, env5);
        assert(idle5.Tick(18999, env5).reason == GuideReason::None);
        const GuideDecision rem5 = idle5.Tick(19000, env5);
        assert(rem5.reason == GuideReason::IdleRemind && rem5.clip_id == kGuideClipIdleShelf);
    }

    // 3. RhythmBand (kSoundRhythm): Demo has None; Listen has PressToStart, accepts both
    //    short dial presses and gentle shakes, and never misclassifies dial taps as wrong!
    {
        ActionGuideTracker tracker;
        GuideEnv env3{};
        env3.age_band = ChildAgeBand::Age3;  // even at threshold=1, dial taps are valid!

        SceneModel demo{};
        demo.kind = SceneKind::Game;
        demo.game.sound = kSoundRhythm;
        demo.game.sa = static_cast<uint8_t>(RhythmPhase::Demo);
        const GuideDecision d_demo = tracker.OnScene(demo, 1000, env3);
        assert(d_demo.hint == ActionHint::None && d_demo.clip_id == 0);

        SceneModel listen = demo;
        listen.game.sa = static_cast<uint8_t>(RhythmPhase::Listen);
        const GuideDecision d_listen = tracker.OnScene(listen, 2500, env3);
        assert(d_listen.hint == ActionHint::PressToStart);
        assert(d_listen.reason == GuideReason::FirstEntry);
        assert(d_listen.clip_id == kGuideClipPressToStart);

        for (uint32_t i = 0; i < 6; ++i) {
            const GuideDecision tap =
                tracker.OnInput(InputKind::DialPress, 2700 + i * 350u, env3);
            assert(tap.reason == GuideReason::None && tap.clip_id == 0 && !tap.emphasis);
            assert(tracker.WrongStreak() == 0);
        }
        assert(tracker.OnInput(InputKind::DialUp, 5000, env3).reason == GuideReason::None);
        assert(tracker.OnGesture(Gesture::GentleShake, 5200).reason == GuideReason::None);
    }
}

void TestGuideDrawSafetyAndDistinctGlyphs() {
    // Every ActionHint (1..11) renders a distinct glyph in the safe zone and
    // never touches SceneComposer::InStatusBox or the rail band.
    std::vector<MonoFrame> hint_frames;
    SceneModel blank_game{};
    blank_game.kind = SceneKind::Game;
    MonoFrame base_frame;
    SceneComposer::Render(blank_game, base_frame);
    AssertStatusAndBottomCornersClear(base_frame);

    for (size_t i = 1; i < kActionHintCount; ++i) {
        SceneModel m = blank_game;
        m.hint = static_cast<ActionHint>(i);
        MonoFrame f;
        SceneComposer::Render(m, f);
        AssertStatusAndBottomCornersClear(f);
        assert(f.Data() != base_frame.Data());
        // Badge ink sits inside the top-right safe pocket [716..795] x [44..130],
        // strictly below kStatusBottom (40) and strictly above kGameRailTop (296).
        assert(InkInRect(f, 716, 44, 795, 130) > 35);
        for (int y = SceneComposer::kGameRailTop; y < MonoFrame::kHeight; ++y) {
            for (int x = 0; x < MonoFrame::kWidth; ++x) {
                assert(f.IsBlack(x, y) == base_frame.IsBlack(x, y));
            }
        }
        for (const MonoFrame& prev : hint_frames) {
            assert(f.Data() != prev.Data());
        }
        hint_frames.push_back(f);
    }

    // Emphasis adds a visible pill border and plans as a Partial pet-region refresh.
    SceneModel normal_m = blank_game;
    normal_m.hint = ActionHint::TiltBoard;
    SceneModel emph_m = normal_m;
    emph_m.guide_emphasis = true;
    MonoFrame fn, fe;
    SceneComposer::Render(normal_m, fn);
    SceneComposer::Render(emph_m, fe);
    AssertStatusAndBottomCornersClear(fe);
    assert(InkInRect(fe, 716, 44, 795, 130) > InkInRect(fn, 716, 44, 795, 130) + 80);

    RefreshPlanner planner;
    assert(planner.Plan(normal_m) == RefreshMode::Full);
    planner.Completed(normal_m, RefreshMode::Full, true);
    assert(planner.Plan(emph_m) == RefreshMode::Partial);
    planner.Completed(emph_m, RefreshMode::Partial, true);
    assert(planner.PetPartials() == 1 && planner.RailPartials() == 0 &&
           planner.StatusPartials() == 0);

    PetRefreshGate gate(0);
    SceneModel acquired{};
    assert(gate.Request(normal_m) && gate.Acquire(0, &acquired));
    gate.Complete(true, 0);
    assert(!gate.Request(normal_m));
    assert(gate.Request(emph_m));

    // Across Home, Shelf, Care (including Diary), Routine and Sound scenes:
    // status corners and bottom corners stay completely clear.
    SceneModel home{SceneKind::Home};
    home.hint = ActionHint::BootTalk;
    MonoFrame fh;
    SceneComposer::Render(home, fh);
    AssertStatusAndBottomCornersClear(fh);

    SceneModel diary{};
    diary.kind = SceneKind::Care;
    diary.care.kind = CareKind::Diary;
    diary.guide_emphasis = true;
    MonoFrame fd;
    SceneComposer::Render(diary, fd);
    AssertStatusAndBottomCornersClear(fd);
    assert(InkInRect(fd, 16, 44, 92, 126) > 80);

    RoutineView rv{};
    rv.kind = RoutineKind::Brush;
    rv.phase = RoutinePhase::Ready;
    rv.steps = 10;
    SceneModel routine_scene{};
    routine_scene.kind = SceneKind::Game;
    routine_scene.game = RoutineGameView(rv);
    MonoFrame fr;
    SceneComposer::Render(routine_scene, fr);
    AssertStatusAndBottomCornersClear(fr);
    assert(InkInRect(fr, 716, 44, 795, 130) > 35);
}

void TestMenuPromptsCoachFramesAndHomeWish() {
    SelfTestClock::SetForSelfTest(SelfTestClock::kRealPct);

    // 1. Spoken menu prompt catalog (800..949): unique ascending ids, disjoint from guide/care.
    size_t menu_count = 0;
    const MenuPromptPhrase* prompts = MenuPrompts(&menu_count);
    assert(prompts != nullptr && menu_count >= 100);
    std::set<uint16_t> ids;
    for (size_t i = 0; i < menu_count; ++i) {
        const MenuPromptPhrase& p = prompts[i];
        assert(p.id >= kMenuPromptClipFirst && p.id <= kMenuPromptClipLast);
        assert(IsMenuPromptClipId(p.id));
        assert(FindMenuPrompt(p.id) == &p);
        assert(!IsGuideClipId(p.id));
        assert(FindCarePhrase(p.id) == nullptr);
        assert(ids.insert(p.id).second);
        if (i > 0) assert(prompts[i - 1].id < p.id);
    }
    for (uint16_t id = 0; id < 2000; ++id) {
        assert((FindMenuPrompt(id) != nullptr) == IsMenuPromptClipId(id));
    }
    assert(MenuPromptClipForCategory(ActivityCategory::Today) == kMenuClipCatToday);
    assert(MenuPromptClipForCategory(ActivityCategory::Brain) == kMenuClipCatBrain);
    assert(MenuPromptClipForCategory(ActivityCategory::English) == kMenuClipCatEnglish);
    assert(MenuPromptClipForGameChoice(GameChoice::EngFood) == 875);
    assert(MenuPromptClipForGameChoice(GameChoice::Candle) == 814);
    assert(MenuPromptClipForGameChoice(GameChoice::Bath) == 817);
    assert(MenuPromptClipForBookId("tuantuan_star") == 915);
    assert(MenuPromptClipForBookId("custom_family_book") == kMenuClipBookGeneric);
    assert(MenuPromptClipForResult(0) == kMenuClipResultReplay);
    assert(MenuPromptClipForResult(1) == kMenuClipResultHome);

    CareView feed{};
    feed.kind = CareKind::Feed;
    feed.option_count = 3;
    feed.highlight = 1;
    feed.options[1] = static_cast<uint16_t>(CareArt::Apple);
    assert(MenuPromptClipForCareView(feed) == 883);

    // SoundBank::LoadMenuPrompt reads from verified KPS1 pack and returns false when absent.
    std::vector<int16_t> samples(2400, 900);
    MemorySoundPackFile mem_file(BuildSingleClipKps1(kMenuClipCatToday, samples));
    SoundPackReader reader;
    assert(reader.Open(mem_file));
    SoundBank bank;
    bank.UsePack(&reader);
    SoundClip clip{};
    assert(bank.LoadMenuPrompt(kMenuClipCatToday, &clip));
    assert(clip.source == SoundClip::Source::Pack && clip.samples == samples.size());
    assert(!bank.LoadMenuPrompt(kMenuClipCatBrain, &clip));

    // 2. MenuPromptScheduler 350 ms settle & cancel.
    MenuPromptScheduler sched;
    uint16_t fired = 0;
    sched.OnSelect(kMenuClipCatToday, 1000);
    assert(!sched.Tick(1349, &fired));
    sched.OnSelect(kMenuClipCatBrain, 1200);
    assert(!sched.Tick(1549, &fired));
    assert(sched.Tick(1550, &fired) && fired == kMenuClipCatBrain);
    sched.OnSelect(kMenuClipCatMove, 2000);
    sched.Cancel();
    assert(!sched.Tick(3000, &fired));

    // 3. 2-frame coaching animation toggles within 2400 ms window, then settles;
    //    2nd consecutive wrong-input trigger without valid gesture offers escape clip 940.
    ActionGuideTracker tracker;
    const GuideEnv env{};
    SceneModel tilt{};
    tilt.kind = SceneKind::Game;
    tilt.game.motion = 1;
    tilt.game.rounds = 3;
    tracker.OnScene(tilt, 1000, env);
    tracker.OnInput(InputKind::DialUp, 1200, env);
    GuideDecision wrong1 = tracker.OnInput(InputKind::DialPress, 1400, env);
    assert(wrong1.reason == GuideReason::WrongInput && wrong1.emphasis && wrong1.frame == 1);
    assert(wrong1.clip_id == kGuideClipCorrectTilt);

    GuideDecision f0 = tracker.Tick(1950, env);
    assert(f0.reason == GuideReason::CoachFrame && f0.redraw && f0.frame == 0);
    GuideDecision f1 = tracker.Tick(2500, env);
    assert(f1.reason == GuideReason::CoachFrame && f1.redraw && f1.frame == 1);
    // Past the 2400 ms window, Tick stays quiet (no endless refresh).
    assert(tracker.Tick(5000, env).reason == GuideReason::None);

    // Second stuck trigger after 10 s cooldown without a valid gesture emits EscapeHoldHome (940).
    tracker.OnInput(InputKind::DialUp, 11500, env);
    GuideDecision wrong2 = tracker.OnInput(InputKind::DialPress, 11700, env);
    assert(wrong2.reason == GuideReason::WrongInput && wrong2.clip_id == kMenuClipEscapeHoldHome);

    // Visual check: frame 0 vs frame 1 differ inside capsule while keeping status/bottom clear.
    SceneModel f0s = tilt;
    f0s.guide_emphasis = true;
    f0s.guide_frame = 0;
    SceneModel f1s = tilt;
    f1s.guide_emphasis = true;
    f1s.guide_frame = 1;
    MonoFrame mf0, mf1;
    SceneComposer::Render(f0s, mf0);
    SceneComposer::Render(f1s, mf1);
    AssertStatusAndBottomCornersClear(mf0);
    AssertStatusAndBottomCornersClear(mf1);
    assert(mf0.Data() != mf1.Data());

    // 4. PlanHomeWishInvite + home_wish_ready rendering safety.
    HomeLook hungry{};
    hungry.need = static_cast<uint8_t>(Need::Hungry);
    hungry.need_level = 2;
    const HomeWishPlan p1 = PlanHomeWishInvite(hungry, true, 5000, 0, false, false, true, 0);
    assert(p1.active && p1.home_slot == 3 && p1.speak && p1.clip_id == kMenuClipWishHungry);
    const HomeWishPlan cooled = PlanHomeWishInvite(hungry, true, 40000, 5000, true, false, true, 1);
    assert(cooled.active && !cooled.speak && cooled.clip_id == 0);
    const HomeWishPlan quiet = PlanHomeWishInvite(hungry, true, 200000, 5000, true, true, true, 1);
    assert(quiet.active && !quiet.speak && quiet.clip_id == 0);

    SceneModel wish_home{SceneKind::Home};
    wish_home.home_selection = 3;
    wish_home.home_wish_ready = true;
    MonoFrame mw;
    SceneComposer::Render(wish_home, mw);
    AssertStatusAndBottomCornersClear(mw);
    assert(InkInRect(mw, 3 * 160 + 40, SceneComposer::kRailTop - 16, 3 * 160 + 120,
                     SceneComposer::kRailTop - 1) > 20);

    // 5. All 10 built-in melodies map to dedicated valid menu prompt clips (928..931, 943..948).
    const char* const kSongs[] = {
        "song_xiaoxingxing", "song_liangzhilaohu", "song_xiaoyanggao", "lullaby_bolamusi",
        "song_xiaoyazi",     "song_lundunqiao",    "song_huanlesong",  "song_huaxiaochuan",
        "song_wanglaoxiansheng", "lullaby_shubote",
    };
    for (const char* sid : kSongs) {
        const uint16_t cid = MenuPromptClipForSongId(sid);
        assert(cid != 0 && cid != kMenuClipSongGeneric && IsMenuPromptClipId(cid));
        assert(FindMenuPrompt(cid) != nullptr);
    }
    assert(MenuPromptClipForSongId("song_custom_card") == kMenuClipSongGeneric);
    assert(MenuPromptClipForSongId("") == 0 && MenuPromptClipForSongId(nullptr) == 0);

    // 6. KPB2 v4 interactive storybook pages infer ShakeGentle / FlipFaceDown / DialSelectPress.
    const GuideEnv motion_on{false, true, true, ChildAgeBand::Age4};
    const GuideEnv motion_off{false, false, true, ChildAgeBand::Age4};
    BookView bv{};
    bv.page = 2;
    bv.action_hint = PageAction::Shake;
    assert(InferSceneActionHint(BookScene(bv, false), motion_on) == ActionHint::ShakeGentle);
    assert(InferSceneActionHint(BookScene(bv, false), motion_off) == ActionHint::DialPressHoldBack);
    bv.action_hint = PageAction::FaceDown;
    assert(InferSceneActionHint(BookScene(bv, false), motion_on) == ActionHint::FlipFaceDown);
    bv.action_hint = PageAction::DialTurn;
    assert(InferSceneActionHint(BookScene(bv, false), motion_on) == ActionHint::DialSelectPress);
    bv.revealed = true;
    bv.action_hint = PageAction::Shake;
    assert(InferSceneActionHint(BookScene(bv, false), motion_on) == ActionHint::DialPressHoldBack);
    bv.revealed = false;
    bv.action_hint = PageAction::None;
    bv.question = 1;
    assert(InferSceneActionHint(BookScene(bv, false), motion_on) == ActionHint::DialSelectPress);

    // 7. SoundPackReader lazy verification: fast header+table open, fail-closed per-clip CRC.
    std::vector<int16_t> pcm_ok(2400, 777);
    auto good_blob = BuildSingleClipKps1(kGuideClipShakeGentle, pcm_ok);
    auto bad_blob = good_blob;
    bad_blob.back() ^= 0xFFu;  // corrupt clip payload without touching header/table CRCs
    MemorySoundPackFile good_file(good_blob);
    MemorySoundPackFile bad_file(bad_blob);
    SoundPackReader lazy_ok, lazy_bad;
    lazy_ok.SetLazyVerify(true);
    lazy_bad.SetLazyVerify(true);
    assert(lazy_ok.Open(good_file));
    assert(lazy_bad.Open(bad_file));  // header + table CRCs still valid
    SoundBank b_ok, b_bad;
    b_ok.UsePack(&lazy_ok);
    b_bad.UsePack(&lazy_bad);
    SoundClip c_ok{}, c_bad{};
    assert(b_ok.LoadGuideClip(kGuideClipShakeGentle, &c_ok) && c_ok.source == SoundClip::Source::Pack);
    assert(b_bad.LoadGuideClip(kGuideClipShakeGentle, &c_bad) &&
           c_bad.source == SoundClip::Source::GuideTone);
}

}  // namespace

#define KID_APP_EMBED_PARENT_MENU_V9_TEST 1
#include "test_parent_menu_v9.cc"

int main() {
    TestIdsAndPhraseCatalog();
    TestTwoSyllableFallbackAndSoundBank();
    TestFirstEntryAndQuietHours();
    TestWrongInputCorrectionAndCooldown();
    TestIdleReminderAndQuietHours();
    TestAgeBandThresholdsAndRhythmBand();
    TestGuideDrawSafetyAndDistinctGlyphs();
    TestMenuPromptsCoachFramesAndHomeWish();
    kid_app_test_parent_v9::RunParentMenuV9DrawTests();
    std::puts("PASS: V10 action guide tracker, age-band polish, menu prompts, 2-frame coach, home wish, and parent page 2");
    return 0;
}
