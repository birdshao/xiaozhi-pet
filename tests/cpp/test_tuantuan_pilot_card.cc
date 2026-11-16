// Run against a disposable copy of the synthetic pilot TF tree.
#ifdef NDEBUG
#undef NDEBUG
#endif
#include "kid_app/book_reader.h"
#include "kid_app/content_pack_reader.h"
#include "kid_app/game_course_loader.h"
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

void CheckAnimalGame(GamePackReader& pack) {
    assert(pack.ContentId() == 20022 && pack.RoundCount() == 12 && pack.ClipCount() == 7);
    for (size_t i = 0; i < pack.RoundCount(); ++i) {
        const GameRound& round = pack.Rounds()[i];
        assert(round.kind == GameKind::AnimalSound && GameRoundValid(round));
        GameClip clip;
        assert(LoadGameClip(&pack, round.prompt_clip, &clip));
        assert(clip.source == GameClip::Source::Pack);
        int16_t buf[128]{};
        size_t read = 0;
        while (read < clip.samples) {
            const size_t part = clip.Copy(read, buf, 128);
            assert(part > 0);
            read += part;
        }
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
            session.Input(GameInput::Down, now + 200 + step);
        }
        assert(session.Input(GameInput::Press, now + 350).right);
        session.Tick(now + 350 + GameSession::kRightMs);
    }
    assert(session.Result().end == GameEnd::Completed && session.Result().correct == 3);
}

void CheckBookBranch(const BookOutline& outline, bool choose_dog) {
    BookReader reader;
    constexpr uint32_t start = 100;
    reader.Open(&outline, start, BookMissing::None);
    assert(reader.View().page == 1);
    reader.OnShown(reader.View(), start);
    assert(reader.OnInput(InputKind::DialDown, start).publish && reader.View().page == 2);
    reader.OnShown(reader.View(), start);
    assert(reader.OnInput(InputKind::DialDown, start).publish && reader.Asking());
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
}
}  // namespace

int main(int argc, char** argv) {
    assert(argc == 2);
    const fs::path card = fs::absolute(argv[1]).lexically_normal();
    const fs::path games = card / "games";
    const std::string root = DevicePath(games);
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
    std::cout << "PASS: two course boots, no hot swap, CRC fallback, 12 audio reads, "
                 "three dial rounds and two book branches\n";
}
