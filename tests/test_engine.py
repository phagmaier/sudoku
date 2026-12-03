import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sudoku.engine import Difficulty, Engine, EngineError, PuzzleError, unique_solution


GIVENS = "530070000600195000098000060800060003400803001700020006060000280000419005000080079"
SOLUTION = "534678912672195348198342567859761423426853791713924856961537284287419635345286179"


class UniquenessTests(unittest.TestCase):
    def test_recovers_the_solution_without_the_engine(self):
        self.assertEqual(unique_solution(GIVENS), SOLUTION)

    def test_rejects_malformed_conflicting_and_unsolvable_grids(self):
        for givens in (GIVENS[:-1], GIVENS.replace("0", "x"), "55" + GIVENS[2:],
                       GIVENS[:2] + "1" + GIVENS[3:]):
            with self.subTest(givens=givens), self.assertRaisesRegex(PuzzleError, "invalid|no solution"):
                unique_solution(givens)

    def test_rejects_two_solutions(self):
        givens = SOLUTION.translate(str.maketrans("12", "00"))
        with self.assertRaisesRegex(PuzzleError, "multiple solutions"):
            unique_solution(givens)


def _transcript(givens, *, first_technique="NAKED_SINGLE"):
    lines = ["T\tNAKED_SINGLE", f"R\t{givens}\tHARD\t902\t{SOLUTION}"]
    for cell, digit in enumerate(givens):
        if digit == "0":
            technique = first_technique if len(lines) == 2 else "NAKED_SINGLE"
            lines.append(f"S\t{technique}\t{cell}:{SOLUTION[cell]}\t")
    return "\n".join([*lines, "DONE"])


class WorkerProtocolTests(unittest.TestCase):
    def setUp(self):
        work = self.enterContext(TemporaryDirectory())
        self.worker = Path(work) / "worker"

    def engine(self, body):
        self.worker.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
        self.worker.chmod(0o700)
        return Engine(os.path.relpath(self.worker))

    def test_rejects_exit_failure_truncation_and_nonlogical_paths(self):
        rating = f"T\tNAKED_SINGLE\tBRUTE_FORCE\nR\t{GIVENS}\tHARD\t902\t{SOLUTION}\n"
        brute_force = rating + "S\tBRUTE_FORCE\t2:4\t\nDONE"
        unknown = _transcript(GIVENS, first_technique="UNKNOWN_TECHNIQUE")
        transcript = _transcript(GIVENS)
        report, first_step = transcript.split("\n", 2)[1:]
        illegal_elimination = f"T\tNAKED_SINGLE\n{report}\nS\tNAKED_SINGLE\t\t2:4\n{first_step}"
        wrong_placement = transcript.replace("S\tNAKED_SINGLE\t2:4\t", "S\tNAKED_SINGLE\t2:1\t", 1)
        cases = (
            ("raise SystemExit(7)", EngineError, "exited with status 7"),
            (f"print({rating!r}, end='')", EngineError, "missing HoDoKu completion"),
            (f"print({(rating + 'DONE')!r})", PuzzleError, "incomplete HoDoKu path"),
            (f"print({brute_force!r})", PuzzleError, "unrated HoDoKu step"),
            (f"print({unknown!r})", EngineError, "unknown HoDoKu technique"),
            (f"print({illegal_elimination!r})", PuzzleError, "invalid HoDoKu elimination"),
            (f"print({wrong_placement!r})", PuzzleError, "invalid HoDoKu placement"),
        )
        for body, error, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(error, message):
                self.engine(body).rate(GIVENS, Difficulty.HARD)

    def test_rejects_ambiguous_generated_grid_even_with_a_completion(self):
        givens = SOLUTION.translate(str.maketrans("12", "00"))
        engine = self.engine(f"print({_transcript(givens)!r})")
        with self.assertRaisesRegex(PuzzleError, "multiple solutions"):
            engine.generate(Difficulty.HARD, count=1, attempts=1, timeout=5)

    def test_reports_worker_timeout(self):
        engine = self.engine("import time\ntime.sleep(2)")
        with self.assertRaisesRegex(EngineError, "timed out"):
            engine.rate(GIVENS, Difficulty.HARD, timeout=0.1)
