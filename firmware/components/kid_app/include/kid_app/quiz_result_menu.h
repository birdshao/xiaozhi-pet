#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/mini_game.h"
#include "kid_app/selftest_clock.h"

namespace kid_app {

enum class QuizResultAction : uint8_t {
    None, Redraw, Replay, Home, Timeout, NextLevel, BackToCourses
};

// This menu starts after a completed course or thinking lesson. The owner records the result
// when opening it and handles the next action after the menu closes.
class QuizResultMenu {
public:
    void Open(uint32_t now_ms) {
        thinking_mode_ = false;
        has_next_level_ = false;
        earned_stars_ = 0;
        choice_.Reset(2);
        last_input_ms_ = now_ms;
    }

    void OpenThinking(uint32_t now_ms, bool has_next_level, uint8_t earned_stars = 3) {
        thinking_mode_ = true;
        has_next_level_ = has_next_level;
        earned_stars_ = earned_stars > 3 ? 3 : earned_stars;
        choice_.Reset(has_next_level ? 3 : 2);
        last_input_ms_ = now_ms;
    }

    void Close() {
        choice_.Reset(0);
        thinking_mode_ = false;
        has_next_level_ = false;
    }

    bool ThinkingMode() const { return thinking_mode_; }
    bool HasNextLevel() const { return has_next_level_; }

    QuizResultAction Input(GameInput input, uint32_t now_ms) {
        if (!choice_.Count()) return QuizResultAction::None;
        last_input_ms_ = now_ms;
        switch (input) {
            case GameInput::Up:
            case GameInput::Down:
                return choice_.Move(input == GameInput::Up ? -1 : 1)
                    ? QuizResultAction::Redraw : QuizResultAction::None;
            case GameInput::Press: {
                QuizResultAction action = QuizResultAction::Home;
                if (thinking_mode_) {
                    if (has_next_level_) {
                        action = choice_.Index() == 0   ? QuizResultAction::NextLevel
                                 : choice_.Index() == 1 ? QuizResultAction::Replay
                                                        : QuizResultAction::BackToCourses;
                    } else {
                        action = choice_.Index() == 0 ? QuizResultAction::Replay
                                                      : QuizResultAction::BackToCourses;
                    }
                } else {
                    action = choice_.Index() == 0 ? QuizResultAction::Replay
                                                  : QuizResultAction::Home;
                }
                Close();
                return action;
            }
            case GameInput::Long: {
                const auto action = thinking_mode_ ? QuizResultAction::BackToCourses
                                                   : QuizResultAction::Home;
                Close();
                return action;
            }
        }
        return QuizResultAction::None;
    }

    QuizResultAction Tick(uint32_t now_ms) {
        if (!choice_.Count() ||
            now_ms - last_input_ms_ < SelfTestClock::Scaled(GameSession::kIdleExitMs))
            return QuizResultAction::None;
        Close();
        return QuizResultAction::Timeout;
    }

    GameView View() const {
        GameView view{};
        if (choice_.Count()) {
            view.option_count = choice_.Count();
            view.highlight = choice_.Index();
            view.question_art = static_cast<uint16_t>(MenuArt::Courses);
            if (thinking_mode_) {
                if (has_next_level_) {
                    view.options = {static_cast<uint16_t>(MenuArt::NextLevel),
                                    static_cast<uint16_t>(MenuArt::Replay),
                                    static_cast<uint16_t>(MenuArt::CoursesBack)};
                    view.option_stars = {earned_stars_, 0, 0};
                } else {
                    view.options = {static_cast<uint16_t>(MenuArt::Replay),
                                    static_cast<uint16_t>(MenuArt::CoursesBack), 0};
                    view.option_stars = {earned_stars_, 0, 0};
                }
            } else {
                view.options = {static_cast<uint16_t>(MenuArt::Replay),
                                static_cast<uint16_t>(MenuArt::Home), 0};
            }
        }
        return view;
    }

private:
    IconChoice choice_;
    uint32_t last_input_ms_ = 0;
    bool thinking_mode_ = false;
    bool has_next_level_ = false;
    uint8_t earned_stars_ = 0;
};

}  // namespace kid_app
