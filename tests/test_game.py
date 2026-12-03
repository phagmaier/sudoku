import unittest

from sudoku.engine import Difficulty
from sudoku.game import Session
from sudoku.pack import load_pack


class GameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzles = load_pack()

    def setUp(self):
        self.session = Session(self.puzzles)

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
        game.set_entry(9)
        game.set_entry(4)
        game.set_entry(4)
        game.set_entry(0)
        game.set_entry(0)
        game.move(1, 0)

        for expected in (4, 9, 0):
            self.assertEqual(game.undo(), 0)
            self.assertEqual(game.digit(0), expected)
            self.assertEqual(game.selected, 9)
        self.assertFalse(game.can_undo)

    def test_givens_reject_edits_without_adding_undo_history(self):
        game = self.session.start(Difficulty.HARD)
        game.set_entry(3)
        game.select(7)
        game.set_entry(4)
        game.set_entry(0)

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

    def test_declined_replacement_preserves_game_and_next_seed(self):
        game = self.session.start(Difficulty.HARD)
        game.select(9)
        game.set_entry(5)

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
        active = self.session.active
        self.assertFalse(self.session.available(Difficulty.HARD))
        self.assertIsNone(self.session.start(Difficulty.HARD, replace=True))
        self.assertIs(self.session.active, active)
        self.assertTrue(self.session.available(Difficulty.IMPOSSIBLE))
