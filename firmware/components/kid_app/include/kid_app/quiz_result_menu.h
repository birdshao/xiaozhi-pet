#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/mini_game.h"
#include "kid_app/selftest_clock.h"

namespace kid_app {

enum class QuizResultAction : uint8_t { None, Redraw, Replay, Home, Timeout };

// This menu starts after a completed course. The owner records the result
// when opening it and handles the next action after the menu closes.
class QuizResultMenu {
public:
    void Open(uint32_t now_ms) {
        choice_.Reset(2);
        last_input_ms_ = now_ms;
    }

    void Close() { choice_.Reset(0); }

    QuizResultAction Input(GameInput input, uint32_t now_ms) {
        if (!choice_.Count()) return QuizResultAction::None;
        last_input_ms_ = now_ms;
        switch (input) {
            case GameInput::Up:
            case GameInput::Down:
                return choice_.Move(input == GameInput::Up ? -1 : 1)
                    ? QuizResultAction::Redraw : QuizResultAction::None;
            case GameInput::Press: {
                const auto action = choice_.Index() == 0
                    ? QuizResultAction::Replay : QuizResultAction::Home;
                Close();
                return action;
            }
            case GameInput::Long:
                Close();
                return QuizResultAction::Home;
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
            view.options = {static_cast<uint16_t>(MenuArt::Replay),
                            static_cast<uint16_t>(MenuArt::Home), 0};
        }
        return view;
    }

private:
    IconChoice choice_;
    uint32_t last_input_ms_ = 0;
};

}  // namespace kid_app
