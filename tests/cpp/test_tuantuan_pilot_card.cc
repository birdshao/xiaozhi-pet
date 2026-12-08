// Run against a disposable copy of the synthetic pilot TF tree.
#ifdef NDEBUG
#undef NDEBUG
#endif
#include "kid_app/book_reader.h"
#include "kid_app/content_pack_reader.h"
#include "kid_app/game_course_loader.h"
#include "kid_app/prompt_scheduler.h"
#include "kid_app/story_pack_file_port.h"

#include <array>
#include <cassert>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>

namespace fs = std::filesystem;
using namespace kid_app;

namespace {
std::string DevicePath(const fs::path& path) {
    return path.generic_string().substr(path.root_name().generic_string().size());
}

void SetActive(const fs::path& games, const char* name) {
    std::ofstream file(games / "active.txt", std::ios::binary);
    file << name << '\n';
    assert(file.good());
}

void CheckGamePcm(GamePackReader& pack, uint16_t id, GameClip::Source expected) {
    GameClip clip;
    assert(LoadGameClip(&pack, id, &clip));
    assert(clip.source == expected && clip.samples > 0);
    std::array<int16_t, 128> samples{};
    size_t offset = 0;
    while (offset < clip.samples) {
        const size_t copied = clip.Copy(offset, samples.data(), samples.size());
        assert(copied > 0 && copied <= clip.samples - offset);
        offset += copied;
    }
}

void CheckPilotBank(const fs::path& games, const std::string& root) {
    const auto canonical = games / "post_office.kpg";
    assert(fs::copy_file(games / "animal_listen.kpg", canonical));
    constexpr uint16_t all_pilot3 = PilotCourseBit(PilotCourse::PostOffice) |
                                    PilotCourseBit(PilotCourse::AnimalSounds) |
                                    PilotCourseBit(PilotCourse::PictureCount);
    static_assert(kPilotCourseCount == 9 && kAllPilotCoursesMask == 0x01FFu, "9 courses");
    SetActive(games, "animal_listen");
    {
        GameCourseLoader boot;
        PilotCourseBank bank;
        assert(boot.LoadAtBoot(root.c_str()));
        const uint16_t mask = bank.LoadAtBoot(root.c_str(), boot);
        assert((mask & all_pilot3) == all_pilot3);
        assert(bank.Pack(PilotCourse::AnimalSounds) == boot.Pack());
        assert(bank.Pack(PilotCourse::PostOffice)->ContentId() == 20021);
        assert(bank.Pack(PilotCourse::PictureCount)->ContentId() == 20023);
        assert(!bank.Pack(PilotCourse::Boot));
        assert(!bank.Pack(PilotCourse::Builtin));

        // Both packages reuse a round clip id. An already queued request
        // still points to the animal clip after the next course is chosen,
        // and ReleaseFile() closes the cached handle without breaking reads.
        const auto id = bank.Pack(PilotCourse::AnimalSounds)->Rounds()[0].prompt_clip;
        PromptRequest queued{};
        queued.game = id;
        queued.game_course = PilotCourse::AnimalSounds;
        GameClip animal{}, count{};
        assert(LoadGameClip(bank.Pack(PilotCourse::PictureCount), id, &count));
        SetActive(games, "picture_count");
        assert(bank.LoadAtBoot(root.c_str(), boot) == mask);
        assert(LoadGameClip(bank.Pack(queued.game_course), queued.game, &animal));
        assert(animal.source == GameClip::Source::Pack && count.source == GameClip::Source::Pack);
        bank.ReleaseFile();
        std::array<int16_t, 512> a{}, b{};
        assert(animal.Copy(0, a.data(), a.size()) > 0);
        assert(count.Copy(0, b.data(), b.size()) > 0);
        assert(a != b);
    }
    assert(fs::remove(canonical));
    assert(fs::copy_file(games / "default.kpg", canonical));
    SetActive(games, "post_office");
    {
        GameCourseLoader boot;
        PilotCourseBank bank;
        assert(boot.LoadAtBoot(root.c_str()));
        assert((bank.LoadAtBoot(root.c_str(), boot) & all_pilot3) == all_pilot3);
        assert(bank.Pack(PilotCourse::PostOffice) == boot.Pack());
    }
    assert(fs::remove(canonical));
}

void CheckAnimalGame(GamePackReader& pack) {
    assert(pack.ContentId() == 20022 && pack.RoundCount() == 12 && pack.ClipCount() == 7);
    for (size_t i = 0; i < pack.RoundCount(); ++i) {
        const GameRound& round = pack.Rounds()[i];
        assert(round.kind == GameKind::AnimalSound && GameRoundValid(round));
        CheckGamePcm(pack, round.prompt_clip, GameClip::Source::Pack);
    }
    GameSession session;
    GameOutput output;
    assert(session.Start(pack.Rounds(), pack.RoundCount(), pack.ContentId(), 42, 3, 1000, &output));
    for (uint32_t turn = 0; turn < 3; ++turn) {
        const uint32_t now = 1100 + turn * 5000;
        const uint8_t answer = session.Current().correct;
        if (turn == 0) {
            if (session.View().highlight == answer) {
                session.Input(GameInput::Down, now);
            }
            assert(!session.Input(GameInput::Press, now + 100).right);
            assert(session.View().feedback == GameFeedback::TryAgain);
        }
        for (uint8_t step = 0; session.View().highlight != answer; ++step) {
            assert(step < session.Current().option_count);
            const auto direction = session.View().highlight < answer ? GameInput::Down : GameInput::Up;
            session.Input(direction, now + 200 + step);
        }
        assert(session.Input(GameInput::Press, now + 350).right);
        session.Tick(now + 350 + GameSession::kRightMs);
    }
    assert(session.Result().end == GameEnd::Completed && session.Result().correct == 3);
}

void CheckPostOfficeTopic(GamePackReader& pack, GameKind kind, uint8_t expected_rounds) {
    // Exercise every question despite the normal session's round limit.
    std::array<GameRound, GameSession::kMaxRounds> topic{};
    uint8_t count = 0;
    for (size_t i = 0; i < pack.RoundCount(); ++i) {
        const GameRound& round = pack.Rounds()[i];
        if (round.kind != kind) continue;
        assert(count < topic.size());
        topic[count++] = round;
        CheckGamePcm(pack, round.prompt_clip, GameClip::Source::Pack);
        for (uint8_t option = 0; option < round.option_count; ++option) {
            CheckGamePcm(pack, round.option_clip[option], GameClip::Source::Pack);
        }
    }
    assert(count == expected_rounds);

    GameSession session;
    GameOutput output;
    constexpr uint32_t start = 1000;
    assert(session.Start(topic.data(), count, pack.ContentId(), 42, count, start, &output));
    for (uint8_t turn = 0; turn < count; ++turn) {
        const uint32_t now = start + 100 + turn * 5000;
        const GameRound& round = session.Current();
        assert(round.kind == kind && output.redraw && output.clip == round.prompt_clip);
        if (turn == 0) {
            const auto beyond_first = session.Input(GameInput::Up, now);
            assert(!beyond_first.redraw && beyond_first.clip == 0);
            if (session.View().highlight == round.correct) {
                const auto moved = session.Input(GameInput::Down, now);
                assert(moved.redraw && moved.clip == round.option_clip[session.View().highlight]);
            }
            const auto wrong = session.Input(GameInput::Press, now + 100);
            assert(wrong.redraw && !wrong.right && wrong.clip == kGameClipTryAgain);
            assert(session.View().feedback == GameFeedback::TryAgain);
        }
        for (uint8_t step = 0; session.View().highlight != round.correct; ++step) {
            assert(step < round.option_count);
            const auto direction = session.View().highlight < round.correct ? GameInput::Down : GameInput::Up;
            const auto moved = session.Input(direction, now + 200 + step);
            assert(moved.redraw && moved.clip == round.option_clip[session.View().highlight]);
        }
        const auto right = session.Input(GameInput::Press, now + 350);
        assert(right.redraw && right.right && right.clip == kGameClipRight);
        assert(session.View().feedback == GameFeedback::Right);
        output = session.Tick(now + 350 + GameSession::kRightMs);
    }
    assert(output.finished && output.clip == kGameClipBye && !session.Active());
    assert(session.Result().end == GameEnd::Completed && session.Result().played == count &&
           session.Result().correct == count);
}

void CheckPostOfficeGame(GamePackReader& pack) {
    assert(pack.ContentId() == 20021 && pack.RoundCount() == 12);
    CheckPostOfficeTopic(pack, GameKind::MatchShape, 3);
    CheckPostOfficeTopic(pack, GameKind::Count, 5);
    CheckPostOfficeTopic(pack, GameKind::BigSmall, 4);
    // The synthetic fixture has no recorded session lines. Exercise the
    // firmware's local fallback for both feedback and the closing cue.
    for (const uint16_t id : {kGameClipRight, kGameClipTryAgain, kGameClipBye}) {
        CheckGamePcm(pack, id, GameClip::Source::Tone);
    }

    GameSession session;
    GameOutput output;
    assert(session.Start(pack.Rounds(), pack.RoundCount(), pack.ContentId(),
                         42, GameSession::kDefaultRounds, 1000, &output));
    output = session.Input(GameInput::Long, 1100);
    assert(output.finished && output.clip == kGameClipBye && !session.Active());
    assert(session.Result().end == GameEnd::Home && session.Result().played == 0);
}

uint16_t CountOf(uint16_t art, GameArt first) {
    const auto base = static_cast<uint16_t>(first);
    return art >= base && art < base + 5 ? art - base + 1 : 0;
}

void SaveCountingFrame(const fs::path& dir, size_t round_index, GameView view,
                       const GameRound& round) {
    if (dir.empty()) return;
    // Show the authored option order. A real session shuffles that order.
    view.options = round.option_art;
    SceneModel scene{};
    scene.kind = SceneKind::Game;
    scene.game = view;
    MonoFrame frame;
    SceneComposer::Render(scene, frame);
    std::ofstream out(dir / ("round-" + std::to_string(round_index + 1) + ".pbm"),
                      std::ios::binary);
    out << "P4\n" << MonoFrame::kWidth << " " << MonoFrame::kHeight << "\n";
    for (const auto byte : frame.Data()) {
        const auto inverted = static_cast<char>(~byte);
        out.write(&inverted, 1);
    }
    assert(out.good());
}

void CheckPictureCountGame(GamePackReader& pack, const fs::path& frames) {
    assert(pack.ContentId() == 20023 && pack.RoundCount() == 12 && pack.ClipCount() == 15);
    constexpr std::array<uint16_t, 12> expected{1, 2, 3, 4, 5, 2, 3, 4, 5, 1, 3, 5};
    if (!frames.empty()) fs::create_directories(frames);
    for (size_t i = 0; i < expected.size(); ++i) {
        const auto& round = pack.Rounds()[i];
        assert(round.kind == GameKind::Count && GameRoundValid(round));
        const uint16_t answer = round.option_art[round.correct];
        if (i < 5) {
            assert(CountOf(round.question_art, GameArt::Blocks1) == expected[i]);
            assert(CountOf(answer, GameArt::Dots1) == expected[i]);
        } else if (i < 9) {
            assert(CountOf(round.question_art, GameArt::Dots1) == expected[i]);
            assert(CountOf(answer, GameArt::Blocks1) == expected[i]);
        } else {
            assert(round.question_art == static_cast<uint16_t>(GameArt::Listen));
            assert(CountOf(answer, i == 10 ? GameArt::Blocks1 : GameArt::Dots1) == expected[i]);
        }
        CheckGamePcm(pack, round.prompt_clip, GameClip::Source::Pack);
        for (uint8_t option = 0; option < round.option_count; ++option) {
            CheckGamePcm(pack, round.option_clip[option], GameClip::Source::Pack);
        }
        GameSession session;
        GameOutput opened;
        assert(session.Start(&round, 1, pack.ContentId(), static_cast<uint32_t>(42 + i),
                             1, 1000, &opened));
        assert(opened.clip == round.prompt_clip);
        SaveCountingFrame(frames, i, session.View(), round);
        if (session.View().highlight == session.Current().correct) {
            assert(session.Input(GameInput::Down, 1100).redraw);
        }
        assert(session.Input(GameInput::Press, 1200).clip == kGameClipTryAgain);
        while (session.View().highlight != session.Current().correct) {
            const auto direction = session.View().highlight < session.Current().correct
                ? GameInput::Down : GameInput::Up;
            const auto moved = session.Input(direction, 1300);
            assert(moved.redraw && moved.clip == session.Current().option_clip[session.View().highlight]);
        }
        assert(session.Input(GameInput::Press, 1400).right);
        const auto finished = session.Tick(1400 + GameSession::kRightMs);
        assert(finished.finished && session.Result().correct == 1);
    }
}

void CheckBookBranch(const BookOutline& outline, bool choose_dog) {
    BookReader reader;
    constexpr uint32_t start = 100;
    reader.Open(&outline, start, BookMissing::None);
    assert(reader.View().page == 1);
    assert(reader.OnShown(reader.View(), start).clip.kind == BookClipKind::Page);
    assert(reader.OnInput(InputKind::DialDown, start).publish && reader.View().page == 2);
    reader.OnShown(reader.View(), start);
    assert(reader.OnInput(InputKind::DialDown, start).publish && reader.Asking());
    assert(reader.OnShown(reader.View(), start).clip.kind == BookClipKind::Prompt);
    if (choose_dog) {
        assert(reader.OnInput(InputKind::DialDown, start).publish);
    }
    const BookStep choice = reader.OnInput(InputKind::DialPress, start);
    assert(choice.answer == BookAnswer::Choice && choice.chosen == (choose_dog ? 1 : 0));
    constexpr uint32_t after_reaction = start + 3100;
    assert(reader.Tick(after_reaction).publish && reader.View().page == (choose_dog ? 5 : 3));
    assert(reader.OnInput(InputKind::DialDown, after_reaction).publish);
    assert(reader.View().page == (choose_dog ? 6 : 4));
    assert(reader.OnInput(InputKind::DialDown, after_reaction).publish && reader.View().page == 7);
    for (const uint16_t page : {8, 9}) {
        assert(reader.OnInput(InputKind::DialDown, after_reaction).publish && reader.View().page == page);
        assert(reader.OnShown(reader.View(), after_reaction).clip.kind == BookClipKind::Page);
    }
    const auto finished = reader.OnInput(InputKind::DialDown, after_reaction);
    assert(finished.publish && finished.memory.kind == BookMemoryKind::Finished);
    assert(reader.OnInput(InputKind::DialLong, after_reaction).home);
}
}  // namespace

int main(int argc, char** argv) {
    assert(argc == 2 || argc == 3);
    const fs::path card = fs::absolute(argv[1]).lexically_normal();
    const fs::path games = card / "games";
    const std::string root = DevicePath(games);
    CheckPilotBank(games, root);
    SetActive(games, "animal_listen");
    {
        GameCourseLoader loader;
        assert(loader.LoadAtBoot(root.c_str()));
        assert(loader.State() == GameCourseLoader::Result::Selected);
        CheckAnimalGame(*loader.Pack());
        SetActive(games, "default");
        assert(loader.LoadAtBoot(root.c_str()) && loader.ContentId() == 20022);
    }
    {
        GameCourseLoader next_boot;
        assert(next_boot.LoadAtBoot(root.c_str()) && next_boot.ContentId() == 20021);
        CheckPostOfficeGame(*next_boot.Pack());
    }
    {
        SetActive(games, "picture_count");
        GameCourseLoader counting;
        assert(counting.LoadAtBoot(root.c_str()) &&
               counting.State() == GameCourseLoader::Result::Selected);
        CheckPictureCountGame(*counting.Pack(), argc == 3 ? fs::path(argv[2]) : fs::path{});
    }
    SetActive(games, "animal_listen");
    {
        std::fstream damaged(games / "animal_listen.kpg", std::ios::binary | std::ios::in | std::ios::out);
        damaged.seekg(-1, std::ios::end);
        const int byte = damaged.get();
        assert(byte != std::char_traits<char>::eof());
        damaged.seekp(-1, std::ios::end);
        damaged.put(static_cast<char>(byte ^ 0x5a));
        assert(damaged.good());
    }
    GameCourseLoader fallback;
    assert(fallback.LoadAtBoot(root.c_str()));
    assert(fallback.State() == GameCourseLoader::Result::FallbackDefault);
    assert(fallback.ContentId() == 20021);
    PilotCourseBank available;
    const uint16_t expected_avail =
        PilotCourseBit(PilotCourse::PostOffice) | PilotCourseBit(PilotCourse::PictureCount);
    assert((available.LoadAtBoot(root.c_str(), fallback) &
            (expected_avail | PilotCourseBit(PilotCourse::AnimalSounds))) == expected_avail);
    assert(!available.Pack(PilotCourse::AnimalSounds));

    const std::string book_root = DevicePath(card / "books");
    std::array<uint8_t, 32 * 1024> read_ahead{};
    StoryPackFilePort file(read_ahead.data(), read_ahead.size());
    assert(file.OpenBook(book_root.c_str(), "rainy_post_office"));
    StoryPackFilePort direct;
    assert(direct.OpenBook(book_root.c_str(), "rainy_post_office"));
    const uint32_t offsets[] = {0, 16, 32751, 32775, static_cast<uint32_t>(file.Size() - 64)};
    for (uint32_t offset : offsets) {
        std::array<uint8_t, 64> cached{}, baseline{};
        assert(file.ReadAt(offset, cached.data(), cached.size()));
        assert(direct.ReadAt(offset, baseline.data(), baseline.size()));
        assert(cached == baseline);
    }
    direct.Close();
    ContentPackReader book;
    assert(book.Open(file) && book.Branching() && book.PageCount() == 9);
    BookOutline outline;
    assert(BuildBookOutline(book, &outline));
    CheckBookBranch(outline, false);
    CheckBookBranch(outline, true);
    std::cout << "PASS: live course bank and PCM isolation, course reboot and CRC fallback, "
                 "all 12 postal questions with TF audio, "
                 "game retry/home, 12 animal prompts, all 12 look/listen counting rounds, "
                 "and both book routes to the ending\n";
}
