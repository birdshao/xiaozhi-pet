// V9 3D: KPB2 v4 interactive picture books (Shake / FaceDown / DialTurn +
// reveal frame + optional reveal PCM / built-in chime + bedtime & motion-off
// accessibility fallbacks) and enriched daily companion reactions.
// Usage: test_interactive_book <interactive-test/books> <fixtures/kpb2>
#include "kid_app/book_reader.h"
#include "kid_app/care_session.h"
#include "kid_app/content_pack_reader.h"
#include "kid_app/memory_store.h"
#include "kid_app/personality.h"
#include "kid_app/scene_model.h"
#include "kid_app/sound_bank.h"
#include "kid_app/sound_pack_reader.h"
#include "kid_app/story_pack_file_port.h"
#include "kid_app/story_pack_reader.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <set>
#include <string>
#include <vector>

using namespace kid_app;

namespace {

int g_checks = 0;
#define CHECK(cond)                                                           \
    do {                                                                      \
        ++g_checks;                                                           \
        if (!(cond)) {                                                        \
            std::fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__,       \
                         __LINE__, #cond);                                    \
            std::exit(1);                                                     \
        }                                                                     \
    } while (0)

class MemoryFile final : public StoryPackFile {
public:
    explicit MemoryFile(std::vector<uint8_t> b) : bytes(std::move(b)) {}
    uint64_t Size() const override { return bytes.size(); }
    bool ReadAt(uint32_t offset, void* out, size_t size) override {
        if (uint64_t(offset) + size > bytes.size()) return false;
        std::copy(bytes.begin() + offset, bytes.begin() + offset + size,
                  static_cast<uint8_t*>(out));
        return true;
    }
    std::vector<uint8_t> bytes;
};

std::vector<uint8_t> ReadBytes(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    CHECK(in.good());
    return std::vector<uint8_t>(std::istreambuf_iterator<char>(in),
                                std::istreambuf_iterator<char>());
}

uint32_t Crc(const uint8_t* d, size_t n) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < n; ++i) {
        crc ^= d[i];
        for (int k = 0; k < 8; ++k) crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return ~crc;
}

void Put16(std::vector<uint8_t>& b, size_t at, uint16_t v) {
    b[at] = static_cast<uint8_t>(v);
    b[at + 1] = static_cast<uint8_t>(v >> 8);
}
void Put32(std::vector<uint8_t>& b, size_t at, uint32_t v) {
    for (int i = 0; i < 4; ++i) b[at + i] = static_cast<uint8_t>(v >> (8 * i));
}
void Reseal(std::vector<uint8_t>& b) {
    const uint32_t data = b[40] | (uint32_t(b[41]) << 8) | (uint32_t(b[42]) << 16) |
                          (uint32_t(b[43]) << 24);
    Put32(b, 60, Crc(b.data() + 96, data - 96));
    Put32(b, 92, Crc(b.data(), 92));
}

bool Opens(std::vector<uint8_t> bytes) {
    MemoryFile file(std::move(bytes));
    ContentPackReader reader;
    return reader.Open(file);
}

struct Loaded {
    MemoryFile file;
    StoryPackReader story;
    BookOutline outline{};
    explicit Loaded(std::vector<uint8_t> b) : file(std::move(b)) {
        CHECK(story.Open(file));
        CHECK(BuildBookOutline(story.Content(), &outline));
    }
};

void TestFormatAndRejections(const std::vector<uint8_t>& v4_bytes, const std::string& fixtures) {
    Loaded book(v4_bytes);
    ContentPackReader& c = book.story.Content();
    CHECK(c.Version() == 4 && c.Interactive() && !c.Branching());
    CHECK(c.ContentId() == 905 && c.PageCount() == 4 && c.QuestionCount() == 1);
    CHECK(book.outline.interactive && book.outline.InteractivePages() == 3);
    CHECK(std::string(PageActionName(PageAction::None)) == "none");
    CHECK(std::string(PageActionName(PageAction::Shake)) == "shake");
    CHECK(std::string(PageActionName(PageAction::FaceDown)) == "face_down");
    CHECK(std::string(PageActionName(PageAction::DialTurn)) == "dial_turn");

    const PageAction expected_actions[4] = {
        PageAction::Shake, PageAction::FaceDown, PageAction::DialTurn, PageAction::None,
    };
    for (uint16_t p = 1; p <= 4; ++p) {
        ContentPage cp{};
        CHECK(c.Page(p, &cp));
        CHECK(cp.action == expected_actions[p - 1]);
        CHECK(book.outline.page[p - 1].action == expected_actions[p - 1]);
    }
    CHECK(book.outline.page[0].reveal_ms == 300);
    CHECK(book.outline.page[1].reveal_ms == 0);    // page 2 uses built-in chime
    CHECK(book.outline.page[2].reveal_ms == 300);
    CHECK(book.outline.page[3].reveal_ms == 0);

    // Base vs reveal frames differ, and non-interactive page 4 refuses ReadRevealFrame.
    MonoFrame base1, rev1, dummy;
    CHECK(book.story.ReadFrame(1, base1));
    CHECK(book.story.ReadRevealFrame(1, rev1));
    CHECK(base1.Data() != rev1.Data());
    CHECK(!book.story.ReadRevealFrame(4, dummy));
    int16_t pcm[16]{};
    CHECK(book.story.ReadRevealPcm(1, 0, pcm, sizeof(pcm)));
    CHECK(!book.story.ReadRevealPcm(2, 0, pcm, sizeof(pcm)));  // no reveal_pcm on page 2
    CHECK(!book.story.ReadRevealPcm(1, 1, pcm, 2));            // odd byte offset rejected

    // Backward compatibility: KPB1 and KPB2 v2 golden fixtures still open identically.
    StoryPackFilePort p2, p1;
    ContentPackReader r2, r1;
    CHECK(p2.OpenBook(fixtures.c_str(), "golden_book") && r2.Open(p2));
    CHECK(r2.Version() == 2 && !r2.Interactive() && !r2.Branching());
    CHECK(p1.OpenBook(fixtures.c_str(), "golden_kpb1") && r1.Open(p1));
    CHECK(r1.Format() == PackFormat::Kpb1 && !r1.Interactive());

    // Strict binary tamper rejections.
    constexpr size_t kP1Tail = 96 + 64;
    constexpr size_t kP4Tail = 96 + 3 * 96 + 64;
    struct BadCase {
        const char* name;
        void (*patch)(std::vector<uint8_t>&);
    };
    const BadCase bad[] = {
        {"v4 without interactive flag", [](std::vector<uint8_t>& b) { Put16(b, 10, 0); }},
        {"v5 unknown version", [](std::vector<uint8_t>& b) { Put16(b, 4, 5); }},
        {"v3 with action byte", [](std::vector<uint8_t>& b) { Put16(b, 4, 3); Put16(b, 10, 0); }},
        {"unknown header flag", [](std::vector<uint8_t>& b) { Put16(b, 10, 0x0006); }},
        {"invalid action 4", [](std::vector<uint8_t>& b) { b[kP1Tail + 2] = 4; }},
        {"action reserved byte", [](std::vector<uint8_t>& b) { b[kP1Tail + 3] = 1; }},
        {"tail reserved byte", [](std::vector<uint8_t>& b) { b[kP1Tail + 28] = 1; }},
        {"wrong reveal_mono size", [](std::vector<uint8_t>& b) { Put32(b, kP1Tail + 8, 47999); }},
        {"odd reveal_pcm size", [](std::vector<uint8_t>& b) { Put32(b, kP1Tail + 20, 101); }},
        {"plain page with reveal_mono", [](std::vector<uint8_t>& b) { Put32(b, kP4Tail + 8, 48000); }},
        {"action 0 with reveal_mono", [](std::vector<uint8_t>& b) { b[kP1Tail + 2] = 0; }},
    };
    for (const BadCase& tc : bad) {
        std::vector<uint8_t> copy = v4_bytes;
        tc.patch(copy);
        Reseal(copy);
        if (Opens(copy)) {
            std::fprintf(stderr, "accepted invalid v4 package: %s\n", tc.name);
            std::exit(1);
        }
        ++g_checks;
    }
}

void TestSceneCodecRoundTrip() {
    for (uint16_t page = 1; page <= 33; ++page) {
        for (PageAction hint : {PageAction::None, PageAction::Shake, PageAction::FaceDown,
                                PageAction::DialTurn}) {
            BookView v{};
            v.page = page;
            v.action_hint = hint;
            for (bool bed : {false, true}) {
                v.bedtime = bed;
                const SceneModel s = BookScene(v, false);
                const BookView back = BookViewOf(UnpackScene(PackScene(s)));
                CHECK(back == v && back.bedtime == bed);
            }
        }
        for (uint8_t q = 0; q <= 2; ++q) {
            for (uint8_t h = 0; h < (q ? 3 : 1); ++h) {
                for (bool m : {false, true}) {
                    if (!q && m) continue;
                    BookView rev{};
                    rev.page = page;
                    rev.revealed = true;
                    rev.question = q;
                    rev.highlight = h;
                    rev.marked = m;
                    const SceneModel s = BookScene(rev, false);
                    const BookView back = BookViewOf(UnpackScene(PackScene(s)));
                    CHECK(back == rev);
                }
            }
        }
    }
}

void TestInteractiveWalkAndNoExtraReward(const BookOutline& o) {
    BookReader r;
    uint32_t t = 1000;
    r.Open(&o, t);
    CHECK(r.Active() && r.WaitingForAction() && r.WantsMotion());
    CHECK(r.View().page == 1 && !r.View().revealed && r.View().action_hint == PageAction::Shake);

    BookStep s = r.OnShown(r.View(), t);
    CHECK(s.clip.kind == BookClipKind::Page && s.clip.page == 1);
    // Hard shake is ignored; dial down does not skip unrevealed Shake while motion is enabled.
    CHECK(!r.OnGesture(Gesture::HardShake, t + 100).publish);
    CHECK(!r.OnInput(InputKind::DialDown, t + 200).publish && r.View().page == 1);
    // DialPress before reveal replays page narration ("read again").
    s = r.OnInput(InputKind::DialPress, t + 300);
    CHECK(s.clip.kind == BookClipKind::Page && !s.publish);

    // GentleShake reveals page 1: second picture + Reveal audio, NO memory/reward!
    s = r.OnGesture(Gesture::GentleShake, t + 500);
    CHECK(s.publish && s.revealed && r.View().revealed &&
          r.View().action_hint == PageAction::None && !r.WaitingForAction() && !r.WantsMotion());
    CHECK(s.clip.kind == BookClipKind::Reveal && s.clip.page == 1);
    CHECK(s.memory.kind == BookMemoryKind::None && s.branch_ending == kNoBranchEnding);
    r.OnShown(r.View(), t + 600);

    // Short press (DialPress) after reveal advances to Page 2 (FaceDown)!
    s = r.OnInput(InputKind::DialPress, t + 1000);
    CHECK(s.publish && r.View().page == 2 && !r.View().revealed &&
          r.View().action_hint == PageAction::FaceDown && r.WantsMotion());
    r.OnShown(r.View(), t + 1100);
    // FaceUp before FaceDown does nothing; FaceDown then FaceUp triggers reveal!
    CHECK(!r.OnGesture(Gesture::FaceUp, t + 1200).publish);
    CHECK(!r.OnGesture(Gesture::FaceDown, t + 1500).publish);
    s = r.OnGesture(Gesture::FaceUp, t + 2500);
    CHECK(s.publish && s.revealed && r.View().revealed &&
          s.clip.kind == BookClipKind::Reveal && s.clip.page == 2 &&
          s.memory.kind == BookMemoryKind::None);

    // Advance to Page 3 (DialTurn + like question).
    s = r.OnInput(InputKind::DialPress, t + 3000);
    CHECK(s.publish && r.View().page == 3 && !r.View().revealed &&
          r.View().action_hint == PageAction::DialTurn && !r.WantsMotion());
    r.OnShown(r.View(), t + 3100);
    // Question does NOT fire before DialTurn reveals the cat!
    CHECK(!r.Tick(t + 10000).publish && !r.Asking());
    // Turning the dial reveals the cat and arms the question!
    t = 12000;
    s = r.OnInput(InputKind::DialDown, t);
    CHECK(s.publish && s.revealed && r.View().revealed &&
          s.clip.kind == BookClipKind::Reveal && s.clip.page == 3 &&
          s.memory.kind == BookMemoryKind::None);
    r.OnShown(r.View(), t + 50);

    // Question appears after 300 ms reveal + kQuestionDelayMs.
    CHECK(!r.Tick(t + 300 + BookReader::kQuestionDelayMs - 1).publish);
    s = r.Tick(t + 300 + BookReader::kQuestionDelayMs);
    CHECK(s.publish && r.Asking() && r.View().revealed && r.View().question == 1);
    // Dial press picks "cat" (like_slot 1, option 0 -> id 1).
    t += 3000;
    s = r.OnInput(InputKind::DialPress, t);
    CHECK(s.memory.kind == BookMemoryKind::Like && s.memory.option == 0);
    // Reaction finishes -> back onto the STILL-REVEALED page 3!
    s = r.Tick(t + BookReader::kReactionMs);
    CHECK(s.publish && !r.Asking() && r.View().page == 3 && r.View().revealed);

    // Short press advances to Page 4 (plain ending page), then DialDown finishes book.
    s = r.OnInput(InputKind::DialPress, t + 4000);
    CHECK(s.publish && r.View().page == 4 && !r.WaitingForAction());
    s = r.OnInput(InputKind::DialDown, t + 5000);
    CHECK(r.AtEnd() && s.memory.kind == BookMemoryKind::Finished);
}

void TestAccessibilityMotionOffAndBedtime(const BookOutline& o) {
    // 1. Parent switched motion off (!motion_enabled): Shake & FaceDown pages
    // never trap the child — DialPress and DialDown smoothly trigger reveal!
    {
        BookReader r;
        r.Open(&o, 0, BookMissing::None, false, false);
        CHECK(!r.MotionEnabled() && !r.WantsMotion());
        // Motion gestures are ignored when !motion_enabled.
        CHECK(!r.OnGesture(Gesture::GentleShake, 100).publish);
        // DialPress reveals Page 1 (Shake), then DialPress advances to Page 2 (FaceDown).
        BookStep s = r.OnInput(InputKind::DialPress, 200);
        CHECK(s.publish && s.revealed && r.View().page == 1 && r.View().revealed);
        s = r.OnInput(InputKind::DialPress, 300);
        CHECK(s.publish && r.View().page == 2 && !r.View().revealed && !r.WantsMotion());
        // DialDown also reveals Page 2 (FaceDown) when !motion_enabled, then advances!
        s = r.OnInput(InputKind::DialDown, 400);
        CHECK(s.publish && s.revealed && r.View().page == 2 && r.View().revealed);
        s = r.OnInput(InputKind::DialDown, 500);
        CHECK(s.publish && r.View().page == 3);
    }

    // 2. Bedtime auto-reading mode: untouched auto-reveals every interactive page,
    // skips questions, writes no BookFinished, and triggers sleep at the end!
    {
        BookReader r;
        uint32_t t = 0;
        r.Open(&o, t, BookMissing::None, true, true);
        CHECK(r.Bedtime() && !r.WantsMotion());
        for (uint16_t expected_page = 1; expected_page <= 3; ++expected_page) {
            CHECK(r.View().page == expected_page && !r.View().revealed);
            r.OnShown(r.View(), t);
            t += 500 + BookReader::kBedtimePauseMs;
            BookStep rev = r.Tick(t);
            CHECK(rev.publish && rev.revealed && r.View().page == expected_page &&
                  r.View().revealed && rev.memory.kind == BookMemoryKind::None);
            r.OnShown(r.View(), t);
            const uint32_t rev_ms =
                o.page[expected_page - 1].reveal_ms ? o.page[expected_page - 1].reveal_ms : 420;
            t += rev_ms + BookReader::kBedtimePauseMs;
            BookStep nxt = r.Tick(t);
            CHECK(nxt.publish && !r.Asking() && nxt.memory.kind == BookMemoryKind::None);
        }
        CHECK(r.View().page == 4);
        r.OnShown(r.View(), t);
        t += 500 + BookReader::kBedtimePauseMs;
        BookStep end = r.Tick(t);
        CHECK(r.AtEnd() && end.memory.kind == BookMemoryKind::None);
        t += BookReader::kBedtimeYawnMs;
        CHECK(r.Tick(t).sleep);
    }

    // 3. Bedtime dial interaction: DialPress reveals in bedtime; DialDown exits
    // bedtime and reveals smoothly without getting stuck.
    {
        BookReader r;
        r.Open(&o, 0, BookMissing::None, true, true);
        r.OnShown(r.View(), 0);
        BookStep s = r.OnInput(InputKind::DialPress, 100);
        CHECK(s.publish && s.revealed && r.Bedtime() && r.View().revealed);
        r.OnInput(InputKind::DialPress, 200);  // onto page 2 in bedtime
        CHECK(r.View().page == 2 && !r.View().revealed && r.Bedtime());
        s = r.OnInput(InputKind::DialDown, 300);
        CHECK(s.publish && s.revealed && s.bedtime_off && !r.Bedtime() && r.View().revealed);
    }
}

void TestHintOverlayAndRevealChime() {
    const PageRect box = BookActionHintRect();
    CHECK(box.x % 8 == 0 && box.w % 8 == 0);
    CHECK(box.x + box.w <= MonoFrame::kWidth && box.y + box.h <= MonoFrame::kHeight);
    MonoFrame blank;
    CHECK(!ComposeBookActionHint(PageAction::None, blank));

    MonoFrame frames[3];
    for (int i = 0; i < 3; ++i) {
        const auto act = static_cast<PageAction>(i + 1);
        CHECK(ComposeBookActionHint(act, frames[i]));
        bool any_black_in_box = false;
        for (int y = 0; y < MonoFrame::kHeight; ++y) {
            for (int x = 0; x < MonoFrame::kWidth; ++x) {
                if (!frames[i].IsBlack(x, y)) continue;
                CHECK(!SceneComposer::InStatusBox(x, y));
                CHECK(x >= box.x && x < box.x + box.w && y >= box.y && y < box.y + box.h);
                any_black_in_box = true;
            }
        }
        CHECK(any_black_in_box);
    }
    CHECK(frames[0].Data() != frames[1].Data());
    CHECK(frames[1].Data() != frames[2].Data());
    CHECK(frames[0].Data() != frames[2].Data());

    MonoFrame prev = frames[0], next;
    ForceBookActionHint(next, prev);
    for (int y = box.y; y < box.y + box.h; ++y)
        for (int x = box.x; x < box.x + box.w; ++x)
            CHECK(prev.IsBlack(x, y) != next.IsBlack(x, y));

    // Built-in reveal chime: deterministic, audible, click-free, chunk-invariant.
    std::vector<int16_t> full(kBookRevealChimeSamples, 0);
    CHECK(RenderBookRevealChime(0, full.data(), full.size()) == kBookRevealChimeSamples);
    int peak = 0;
    for (int16_t v : full) peak = std::max(peak, std::abs(int(v)));
    CHECK(peak > 3000 && peak < 12000);
    CHECK(std::abs(int(full.front())) < 200 && std::abs(int(full.back())) < 200);
    std::vector<int16_t> chunked(kBookRevealChimeSamples, 0);
    for (size_t off = 0; off < kBookRevealChimeSamples; off += 480) {
        const size_t got = RenderBookRevealChime(off, chunked.data() + off,
                                                 std::min<size_t>(480, kBookRevealChimeSamples - off));
        CHECK(got == std::min<size_t>(480, kBookRevealChimeSamples - off));
    }
    CHECK(full == chunked);
    CHECK(RenderBookRevealChime(kBookRevealChimeSamples, full.data(), 16) == 0);
}

void TestCompanionWarmthAndSoundBank() {
    CHECK(Personality::CompanionLineCount() >= 72);
    std::set<uint16_t> seen_ids;
    for (size_t i = 0; i < Personality::CompanionLineCount(); ++i) {
        const CompanionLine& line = Personality::CompanionLineAt(i);
        CHECK(CompanionPhraseDraft(line.id));
        CHECK(seen_ids.insert(line.id).second);
        CHECK(Personality::FindCompanionLine(line.id) == &line);
        CHECK(line.text && std::strlen(line.text) > 0);
    }
    CHECK(!Personality::FindCompanionLine(0) && !Personality::FindCompanionLine(999));

    const Temperament temps[] = {Temperament::Curious, Temperament::Gentle, Temperament::Lively};
    const DayPhase phases[] = {DayPhase::Morning, DayPhase::Day, DayPhase::Evening,
                               DayPhase::Night, DayPhase::Nap};
    const CompanionMoment moments[] = {
        CompanionMoment::Pickup,    CompanionMoment::GentleShake, CompanionMoment::AfterFeed,
        CompanionMoment::AfterBook, CompanionMoment::AfterGame,   CompanionMoment::PhaseIdle,
        CompanionMoment::Milestone,
    };

    for (Temperament t : temps) {
        for (DayPhase ph : phases) {
            for (uint8_t stage = 0; stage < 4; ++stage) {
                CompanionState st{t, ph, stage,
                                  DeriveCompanionMilestone(stage * 10 + 1, stage * 3, stage * 3,
                                                           stage * 5 + 1, stage, stage)};
                for (CompanionMoment m : moments) {
                    const CompanionReaction a = Personality::ReactCompanion(m, st, 42);
                    const CompanionReaction b = Personality::ReactCompanion(m, st, 42);
                    CHECK(a.id != 0 && a.id == b.id && a.text && std::strlen(a.text) > 0);
                }
            }
        }
    }

    // Night/Nap PhaseIdle stays sleepy and calm.
    const CompanionReaction night_idle = Personality::ReactCompanion(
        CompanionMoment::PhaseIdle, {Temperament::Lively, DayPhase::Night, 2, CompanionMilestone::None}, 7);
    CHECK(night_idle.emotion == Emotion::Sleepy && night_idle.pose == ScenePose::Still);

    // SoundBank resolves companion ids to Chime without a pack (and rejects 0 / 999).
    SoundBank bank;
    SoundClip clip{};
    const uint16_t first_comp = Personality::CompanionLineAt(0).id;
    CHECK(bank.LoadPhrase(first_comp, &clip) && clip.source == SoundClip::Source::Chime &&
          clip.samples > 0);
    CHECK(!bank.LoadPhrase(0, &clip) && !bank.LoadPhrase(999, &clip));

    // CareWarmth helpers & CareSession::LastWarmth determinism.
    for (Temperament t : temps) {
        const CareWarmth hw = HomeCompanionWarmth(t, DayPhase::Day, 2, 3, 1, 1, 99);
        CHECK(hw == HomeCompanionWarmth(t, DayPhase::Day, 2, 3, 1, 1, 99));
        CHECK(hw.hearts == 3 && hw.milestone_glow);
        const CareWarmth bw = PostActivityWarmth(true, false, false, t, DayPhase::Evening, 1, 5);
        CHECK(bw.hearts >= 2);
        const CareWarmth gw = PostActivityWarmth(false, true, false, t, DayPhase::Day, 2, 5);
        CHECK(gw.hearts >= 2 && gw.milestone_glow);
    }
    CareSession cs;
    CareOutput co{};
    CareContext ctx{};
    ctx.temperament = Temperament::Gentle;
    ctx.wish = Food::Milk;
    CHECK(cs.Start(CareKind::Feed, ctx, 0, &co));
    cs.Input(GameInput::Down, 10);  // select Milk (food 2)
    co = cs.Input(GameInput::Press, 20);
    CHECK(co.record && cs.LastWarmth().hearts == 3 && cs.LastWarmth().milestone_glow);
}

}  // namespace

int main(int argc, char** argv) {
    CHECK(argc == 3);
    const std::string v4_dir = argv[1];
    const std::string fixtures = argv[2];
    const std::vector<uint8_t> v4 = ReadBytes(v4_dir + "/interactive_test.kpb");
    TestFormatAndRejections(v4, fixtures);
    TestSceneCodecRoundTrip();
    Loaded book(v4);
    TestInteractiveWalkAndNoExtraReward(book.outline);
    TestAccessibilityMotionOffAndBedtime(book.outline);
    TestHintOverlayAndRevealChime();
    TestCompanionWarmthAndSoundBank();
    std::printf("PASS: V9 3D interactive KPB2 v4 & daily companion (%d checks)\n", g_checks);
    return 0;
}
