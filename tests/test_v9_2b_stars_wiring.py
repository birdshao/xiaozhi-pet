"""V9 2B (G2): board wiring of game stars, menu card stars, and auto-progression.

Checks that scripts/p1_integrate.py feeds CareStore::GameStars into GameMenu
when opening / reopening the play menu and into StartPlayGame / StartQuiz when
starting a game, without adding ledger writes or breaking existing UI-only
isolation contracts.
"""
import unittest
from pathlib import Path

from scripts.p1_integrate import patch_board

ROOT = Path(__file__).resolve().parents[1]


class V9StarsWiringTest(unittest.TestCase):
    def _board(self) -> str:
        return patch_board(
            '#include <stdio.h>\n'
            'class Board {\n'
            '    void InitializeButtons() {\n'
            '        boot_button_.OnClick([this]() {\n'
            '            app.ToggleChatState();\n'
            '        });\n'
            '        pwr_button_.OnClick([this]() {\n'
            '        });\n'
            '    }\n'
            '};\n'
        )

    @staticmethod
    def _body(text: str, start: str) -> str:
        body = text[text.index(start):]
        return body[:body.index('\n    }\n')]

    def test_menu_open_and_reopen_inject_game_stars(self) -> None:
        patched = self._board()
        stars_helper = self._body(patched, 'void RefreshGameStars()')
        self.assertIn('pet_service_.CareNow()', stars_helper)
        self.assertIn('game_menu_.SetGameStars(', stars_helper)
        self.assertIn('care.GameStars(id)', stars_helper)
        for forbidden in ('PostLocal', 'PostCare', 'PostMemory', 'nvs_'):
            self.assertNotIn(forbidden, stars_helper)

        for opener in ('void OpenGameMenu(uint8_t start)',
                       'void OpenGameMenuOn(kid_app::GameChoice game)'):
            body = self._body(patched, opener)
            self.assertLess(body.index('RefreshGameStars();'),
                            body.index('ShowGameMenu(out)'))

    def test_start_play_game_and_start_quiz_pass_stars_read_only(self) -> None:
        patched = self._board()
        self.assertIn('std::array<kid_app::GameRound, 4> live_pool_{};', patched)
        now_helper = self._body(patched, 'uint8_t GameStarsNow(uint16_t game_id) const')
        self.assertIn('pet_service_.CareNow().GameStars(game_id)', now_helper)

        play = self._body(patched, 'void StartPlayGame(kid_app::PlayGame game)')
        self.assertIn('const uint8_t stars = GameStarsNow(info->id);', play)
        self.assertIn('kid_app::PlayPoolForStars(game, stars)', play)
        self.assertIn('play_.Start(game, seed, NowMs(), &out, stars)', play)
        self.assertIn('selected.rounds', play)
        self.assertNotIn('pet_service_', play)

        quiz = self._body(patched, 'void StartQuiz(kid_app::PilotCourse course)')
        self.assertIn('kid_app::SelectPoolForStars(base_pool, base_count, GameStarsNow(id))', quiz)
        self.assertIn('selected.rounds', quiz)
        self.assertNotIn('pet_service_', quiz)


if __name__ == '__main__':
    unittest.main()
