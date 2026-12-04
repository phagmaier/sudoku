import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sudoku.engine import Difficulty
from sudoku.game import CheckResult
from sudoku.pack import load_pack
from sudoku.storage import Session


class GameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzles = load_pack()

    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "state.sqlite3"
        self.session = Session(self.path, self.puzzles)

    def test_each_tier_opens_its_own_grid_at_the_first_blank(self):
        for tier, selection, first_digit in (
            (Difficulty.HARD, 0, 0),
            (Difficulty.EXTREME, 1, 8),
            (Difficulty.IMPOSSIBLE, 1, 1),
        ):
            with self.subTest(tier=tier):
                game = self.session.start(tier, replace=True)
                self.assertEqual(game.puzzle.difficulty, tier)
                self.assertEqual(game.selected, selection)
                self.assertEqual(game.digit(0), first_digit)

    def test_undo_clear_and_replacement_without_undoing_navigation(self):
        game = self.session.start(Difficulty.HARD)
        game.enter(9)
        game.enter(4)
        game.enter(4)
        game.clear()
        game.clear()
        game.move(1, 0)

        for expected in (4, 9, 0):
            game.undo()
            self.assertEqual(game.digit(0), expected)
            self.assertEqual(game.selected, 9)
        self.assertFalse(game.can_undo)

    def test_givens_reject_edits_without_adding_undo_history(self):
        game = self.session.start(Difficulty.HARD)
        game.enter(3)
        game.select(7)
        game.enter(4)
        game.clear()

        self.assertEqual(game.digit(7), 9)
        game.undo()
        self.assertEqual(game.digit(0), 0)
        self.assertFalse(game.can_undo)

    def test_manual_notes_follow_entry_edits_and_undo_restores_them(self):
        game = self.session.start(Difficulty.HARD)
        game.auto_candidates = False
        game.candidate_mode = True
        for cell in (0, 2, 9, 20, 40):
            game.select(cell)
            game.enter(7)
        game.select(2)
        game.enter(4)
        game.select(0)
        game.enter(4)
        game.candidate_mode = False
        game.auto_candidates = True
        game.enter(7)
        game.auto_candidates = False

        for cell in (0, 9, 20):
            self.assertEqual(game.candidate_mask(cell), 0)
        self.assertEqual(game.candidate_mask(2), 0b1000)
        self.assertEqual(game.candidate_mask(40), 0b1000000)
        game.clear()
        for cell in (0, 9, 20):
            self.assertEqual(game.candidate_mask(cell), 0)
        self.assertEqual(game.candidate_mask(2), 0b1000)

        game.undo()
        game.undo()
        self.assertEqual(game.candidate_mask(0), 0b1001000)
        self.assertEqual(game.candidate_mask(2), 0b1001000)
        for cell in (9, 20):
            self.assertEqual(game.candidate_mask(cell), 0b1000000)

    def test_automatic_exclusions_survive_hidden_and_illegal_states(self):
        game = self.session.start(Difficulty.HARD)
        self.assertFalse(game.candidate_mode)
        self.assertEqual(game.candidate_mask(0), 0b11001001)
        game.candidate_mode = True
        game.enter(8)
        self.assertEqual(game.candidate_mask(0), 0b01001001)

        game.candidate_mode = False
        game.enter(7)
        self.assertEqual(game.candidate_mask(0), 0)
        game.clear()
        game.select(1)
        game.enter(8)
        self.assertEqual(game.candidate_mask(0), 0b01001001)
        game.enter(4)
        self.assertEqual(game.candidate_mask(0), 0b01000001)
        game.enter(7)
        self.assertEqual(game.candidate_mask(0), 0b00001001)
        game.clear()
        self.assertEqual(game.candidate_mask(0), 0b01001001)
        game.undo()
        self.assertEqual(game.candidate_mask(0), 0b00001001)
        game.undo()
        self.assertEqual(game.candidate_mask(0), 0b01000001)

    def test_layer_switches_and_clear_undo_keep_notes_and_exclusions_separate(self):
        game = self.session.start(Difficulty.HARD)
        game.candidate_mode = True
        game.enter(1)
        game.auto_candidates = False
        self.assertEqual(game.candidate_mask(0), 0)
        game.enter(4)
        game.clear()
        self.assertEqual(game.candidate_mask(0), 0)

        game.auto_candidates = True
        self.assertEqual(game.candidate_mask(0), 0b11001000)
        game.undo()
        self.assertEqual(game.candidate_mask(0), 0b11001000)
        game.clear()
        self.assertEqual(game.candidate_mask(0), 0b11001001)
        game.auto_candidates = False
        game.undo()
        self.assertEqual(game.candidate_mask(0), 0b1000)
        game.auto_candidates = True
        self.assertEqual(game.candidate_mask(0), 0b11001000)
        game.enter(1)
        self.assertEqual(game.candidate_mask(0), 0b11001001)

    def test_candidate_edits_ignore_illegal_digits_and_filled_cells(self):
        game = self.session.start(Difficulty.HARD)
        game.enter(7)
        game.candidate_mode = True
        for auto in (True, False):
            game.auto_candidates = auto
            for cell in (0, 7):
                game.select(cell)
                game.enter(4)
                game.clear()
            game.select(1)
            game.enter(7)
        self.assertEqual(game.digit(0), 7)
        self.assertEqual(game.digit(7), 9)
        game.undo()
        self.assertEqual(game.digit(0), 0)
        self.assertFalse(game.can_undo)

    def test_arrow_movement_stops_at_edges_without_wrapping(self):
        game = self.session.start(Difficulty.HARD)
        for cell, step in ((0, (-1, 0)), (0, (0, -1)), (80, (1, 0)), (80, (0, 1))):
            with self.subTest(cell=cell, step=step):
                game.select(cell)
                game.move(*step)
                self.assertEqual(game.selected, cell)
        game.move(-1, 0)
        game.move(0, -1)
        self.assertEqual(game.selected, 70)

    def test_check_marks_only_player_entries_and_replaces_the_previous_result(self):
        game = self.session.start(Difficulty.HARD)
        game.check()
        self.assertIs(game.check_result, CheckResult.NO_ENTRIES)
        for cell in (0, 7):
            self.assertIsNone(game.entry_correctness(cell))

        game.enter(7)
        game.check()
        self.assertIs(game.check_result, CheckResult.ALL_CORRECT)
        self.assertIs(game.entry_correctness(0), True)

        game.select(1)
        game.enter(4)
        self.assertIsNone(game.entry_correctness(1))
        self.assertIsNone(game.check_result)
        game.check()
        self.assertIs(game.check_result, CheckResult.INCORRECT_ENTRIES)
        self.assertIs(game.entry_correctness(0), True)
        self.assertIs(game.entry_correctness(1), False)

        game.enter(4)
        self.assertIs(game.entry_correctness(1), False)
        game.enter(8)
        self.assertIsNone(game.entry_correctness(1))
        self.assertIs(game.entry_correctness(0), True)
        game.check()
        self.assertIs(game.check_result, CheckResult.ALL_CORRECT)
        self.assertIs(game.entry_correctness(1), True)
        game.clear()
        self.assertIsNone(game.entry_correctness(1))
        game.undo()
        self.assertIsNone(game.entry_correctness(1))

    def test_undo_invalidates_a_checked_entry_but_not_a_candidate_edit(self):
        game = self.session.start(Difficulty.HARD)
        game.enter(4)
        game.enter(7)
        game.select(1)
        game.candidate_mode = True
        game.enter(8)
        game.check()

        self.assertIsNone(game.entry_correctness(1))
        game.undo()
        self.assertIs(game.entry_correctness(0), True)
        self.assertIs(game.check_result, CheckResult.ALL_CORRECT)
        game.undo()
        self.assertEqual(game.digit(0), 4)
        self.assertIsNone(game.entry_correctness(0))
        self.assertIsNone(game.check_result)

    def test_reset_active_puzzle_clears_play_state_but_keeps_auto_candidate_setting(self):
        game = self.session.start(Difficulty.HARD)
        game.candidate_mode = True
        game.enter(8)
        game.auto_candidates = False
        game.enter(4)
        game.select(1)
        game.candidate_mode = False
        game.enter(8)
        game.check()
        game.candidate_mode = True

        game.reset()

        self.assertIs(self.session.active, game)
        self.assertEqual("".join(str(game.digit(cell)) for cell in range(81)), self.puzzles[0].givens)
        self.assertEqual(game.selected, 0)
        self.assertFalse(game.candidate_mode)
        self.assertFalse(game.auto_candidates)
        self.assertEqual(game.candidate_mask(0), 0)
        self.assertIsNone(game.entry_correctness(1))
        self.assertIsNone(game.check_result)
        self.assertFalse(game.can_undo)
        game.auto_candidates = True
        self.assertEqual(game.candidate_mask(0), 0b11001001)

    def test_reset_solved_puzzle_makes_it_resumable_without_consuming_another_grid(self):
        game = self.session.start(Difficulty.HARD)
        for cell, digit in enumerate(game.puzzle.solution):
            if not game.is_given(cell):
                game.select(cell)
                game.enter(int(digit))
        self.assertIsNone(self.session.active)

        game.reset()

        self.assertIs(self.session.active, game)
        self.assertEqual("".join(str(game.digit(cell)) for cell in range(81)), self.puzzles[0].givens)
        self.assertFalse(game.can_undo)
        game.enter(7)
        self.assertEqual(game.digit(0), 7)
        self.assertEqual(self.session.start(Difficulty.HARD, replace=True).puzzle, self.puzzles[1])

    def test_only_a_full_correct_board_stops_editing_and_leaves_resume(self):
        game = self.session.start(Difficulty.HARD)
        for cell, digit in enumerate(game.puzzle.solution):
            if not game.is_given(cell) and cell != 0:
                game.select(cell)
                game.enter(int(digit))
        game.select(0)
        self.assertFalse(game.solved)

        game.enter(4)
        self.assertFalse(game.solved)
        self.assertIs(self.session.active, game)
        self.assertIsNone(game.check_result)
        self.assertTrue(all(game.entry_correctness(cell) is None for cell in range(81)))

        game.enter(7)
        self.assertTrue(game.solved)
        self.assertIsNone(self.session.active)
        game.enter(4)
        game.clear()
        game.undo()
        self.assertEqual(game.digit(0), 7)
        self.assertEqual(self.session.start(Difficulty.HARD).puzzle, self.puzzles[1])

    def test_declined_replacement_preserves_game_and_next_seed(self):
        game = self.session.start(Difficulty.HARD)
        game.select(9)
        game.enter(5)

        self.assertIsNone(self.session.start(Difficulty.EXTREME))
        self.assertIs(self.session.active, game)
        self.assertEqual((game.selected, game.digit(9)), (9, 5))
        game.undo()
        self.assertEqual(game.digit(9), 0)

        next_game = self.session.start(Difficulty.EXTREME, replace=True)
        self.assertEqual(next_game.puzzle.givens, self.puzzles[3].givens)
        self.assertIs(self.session.active, next_game)

    def test_exhausted_tier_cannot_reissue_seeds_or_replace_active_game(self):
        started = [self.session.start(Difficulty.HARD, replace=True).puzzle.givens for _ in range(3)]
        self.assertEqual(started, [puzzle.givens for puzzle in self.puzzles[:3]])
        self.session = Session(self.path, self.puzzles)
        active = self.session.active
        self.assertFalse(self.session.available(Difficulty.HARD))
        self.assertIsNone(self.session.start(Difficulty.HARD, replace=True))
        self.assertIs(self.session.active, active)
        self.assertTrue(self.session.available(Difficulty.IMPOSSIBLE))
