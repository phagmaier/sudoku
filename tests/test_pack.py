import json
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from sudoku.engine import Difficulty, Engine, PuzzleError
from sudoku.pack import load_pack
from tests.test_engine import SOLUTION


class PackTests(unittest.TestCase):
    def test_rejects_unrated_grids(self):
        with self.assertRaisesRegex(PuzzleError, "no complete rated path"):
            Engine().rate(SOLUTION, Difficulty.HARD)


    def test_rejects_invalid_givens_before_returning_puzzles(self):
        records = [asdict(puzzle) for puzzle in load_pack()]
        records[0]["givens"] = "0"
        with TemporaryDirectory() as work:
            path = Path(work) / "launch.json"
            path.write_text(json.dumps(records), encoding="utf-8")
            with self.assertRaisesRegex(PuzzleError, "invalid grid"):
                load_pack(path)

    def test_attempt_cap_can_finish_without_a_candidate(self):
        self.assertEqual(Engine().generate(Difficulty.IMPOSSIBLE, count=1, attempts=1, timeout=5, seed=0), ())
