import json
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from sudoku.engine import Difficulty
from sudoku.pack import load_pack
from sudoku.storage import Save, Session, StorageError


class StorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzles = load_pack()

    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "sudoku" / "state.sqlite3"

    def open_session(self):
        return Session(self.path, self.puzzles)

    def test_resume_restores_both_layers_and_undo_but_not_check(self):
        session = self.open_session()
        game = session.start(Difficulty.HARD)
        game.candidate_mode = True
        game.enter(8)
        game.auto_candidates = False
        game.enter(7)
        game.select(2)
        game.enter(7)
        game.select(40)
        game.enter(7)
        game.select(0)
        game.candidate_mode = False
        game.enter(7)
        game.select(2)
        game.candidate_mode = True
        game.check()
        session.save(Save.capture(game))

        resumed = self.open_session().active
        self.assertEqual(resumed.puzzle, self.puzzles[0])
        self.assertEqual((resumed.selected, resumed.candidate_mode, resumed.auto_candidates), (2, True, False))
        self.assertEqual(resumed.digit(0), 7)
        self.assertEqual(resumed.candidate_mask(2), 0)
        self.assertEqual(resumed.candidate_mask(40), 1 << 6)
        self.assertIsNone(resumed.entry_correctness(0))
        self.assertIsNone(resumed.check_result)
        resumed.undo()
        self.assertEqual(resumed.digit(0), 0)
        for cell in (0, 2):
            self.assertEqual(resumed.candidate_mask(cell), 1 << 6)
        resumed.undo()
        self.assertEqual(resumed.candidate_mask(40), 0)
        resumed.undo()
        self.assertEqual(resumed.candidate_mask(2), 0)
        resumed.undo()
        self.assertEqual(resumed.candidate_mask(0), 0)
        resumed.auto_candidates = True
        self.assertEqual(resumed.candidate_mask(0), 0b01001001)
        resumed.undo()
        self.assertEqual(resumed.candidate_mask(0), 0b11001001)
        self.assertEqual(resumed.selected, 2)
        self.assertFalse(resumed.can_undo)

    def test_cancel_and_failed_replacement_keep_save_and_next_puzzle(self):
        session = self.open_session()
        game = session.start(Difficulty.HARD)
        game.enter(7)
        session.save(Save.capture(game))
        self.assertIsNone(session.start(Difficulty.EXTREME))
        with closing(sqlite3.connect(self.path)) as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT name FROM sqlite_schema").fetchall()
            with self.assertRaises(StorageError):
                session.start(Difficulty.EXTREME, replace=True)
        self.assertIs(session.active, game)
        reopened = self.open_session()
        self.assertEqual(reopened.active.puzzle, self.puzzles[0])
        self.assertEqual(reopened.active.digit(0), 7)
        self.assertEqual(reopened.start(Difficulty.EXTREME, replace=True).puzzle, self.puzzles[3])
        self.assertEqual(self.open_session().start(Difficulty.HARD, replace=True).puzzle, self.puzzles[1])

    def test_refill_counts_seeds_toward_limit_and_rejects_seen_givens(self):
        hard = Difficulty.HARD
        session = self.open_session()
        first, second, third = self.puzzles[:3]
        swap = str.maketrans("12", "21")
        generated = replace(first, givens=first.givens.translate(swap), solution=first.solution.translate(swap))
        self.assertFalse(session.enqueue(generated))
        self.assertEqual(session.start(hard).puzzle, first)
        self.assertFalse(session.enqueue(first))
        self.assertFalse(session.enqueue(second))
        self.assertTrue(session.enqueue(generated))
        self.assertFalse(session.enqueue(generated))

        reopened = self.open_session()
        for expected in (second, third, generated):
            self.assertEqual(reopened.start(hard, replace=True).puzzle, expected)
        self.assertFalse(reopened.available(hard))
        self.assertFalse(reopened.enqueue(generated))

    def test_failed_autosave_preserves_previous_save_and_can_retry(self):
        session = self.open_session()
        game = session.start(Difficulty.HARD)
        game.enter(7)
        with closing(sqlite3.connect(self.path)) as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT name FROM sqlite_schema").fetchall()
            with self.assertRaises(StorageError):
                session.save(Save.capture(game))
        self.assertEqual(game.digit(0), 7)
        self.assertEqual(self.open_session().active.digit(0), 0)
        session.save(Save.capture(game))
        self.assertEqual(self.open_session().active.digit(0), 7)

    def test_completion_removes_save_and_reset_of_solved_board_restores_same_grid(self):
        session = self.open_session()
        game = session.start(Difficulty.HARD)
        game.auto_candidates = False
        for cell, digit in enumerate(game.puzzle.solution):
            if not game.is_given(cell):
                game.select(cell)
                game.enter(int(digit))
        session.save(Save.capture(game))
        self.assertIsNone(self.open_session().active)

        game.reset()
        session.save(Save.capture(game))
        reopened = self.open_session()
        reset = reopened.active
        self.assertEqual(reset.puzzle, self.puzzles[0])
        self.assertEqual(reset.digit(0), 0)
        self.assertFalse(reset.can_undo)
        self.assertFalse(reset.auto_candidates)
        self.assertEqual(reopened.start(Difficulty.HARD, replace=True).puzzle, self.puzzles[1])

    def test_corrupt_state_is_not_overwritten(self):
        self.path.parent.mkdir()
        for contents in (b"not a database", b""):
            with self.subTest(contents=contents):
                self.path.write_bytes(contents)
                with self.assertRaises(StorageError):
                    self.open_session()
                self.assertEqual(self.path.read_bytes(), contents)

    def test_corrupt_game_payload_is_not_discarded_or_replaced_by_seed_import(self):
        self.open_session().start(Difficulty.HARD)
        with closing(sqlite3.connect(self.path)) as db, db:
            state = json.loads(db.execute("SELECT state FROM game").fetchone()[0])
            state["history"] = [[7, 4, None]]
            db.execute("UPDATE game SET state = ?", (json.dumps(state),))
        original = self.path.read_bytes()
        with self.assertRaises(StorageError):
            self.open_session()
        self.assertEqual(self.path.read_bytes(), original)

    def test_corrupt_seed_tier_cannot_reclassify_consumed_or_queued_givens(self):
        self.open_session().start(Difficulty.HARD)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE puzzles SET difficulty = ? WHERE givens = ?",
                       (Difficulty.EXTREME, self.puzzles[1].givens))
        original = self.path.read_bytes()
        with self.assertRaises(StorageError):
            self.open_session()
        self.assertEqual(self.path.read_bytes(), original)

    def test_corrupt_generated_queue_is_not_loaded_or_rewritten(self):
        session = self.open_session()
        seed = session.start(Difficulty.HARD).puzzle
        swap = str.maketrans("12", "21")
        generated = replace(seed, givens=seed.givens.translate(swap), solution=seed.solution.translate(swap))
        self.assertTrue(session.enqueue(generated))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE puzzles SET solution = ? WHERE givens = ?", (seed.solution, generated.givens))
        original = self.path.read_bytes()

        with self.assertRaisesRegex(StorageError, "invalid stored puzzle"):
            self.open_session()
        self.assertEqual(self.path.read_bytes(), original)

    def test_state_path_that_cannot_be_created_is_reported(self):
        self.path.parent.write_text("keep me", encoding="utf-8")
        with self.assertRaises(StorageError):
            self.open_session()
        self.assertEqual(self.path.parent.read_text(encoding="utf-8"), "keep me")
