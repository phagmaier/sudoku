import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sudoku.board import ALL_DIGITS, DIGIT_BITS
from sudoku.engine import Difficulty, Engine, EngineError, HintUnavailable, Puzzle, PuzzleError, unique_solution
from sudoku.pack import load_pack


GIVENS = "530070000600195000098000060800060003400803001700020006060000280000419005000080079"
SOLUTION = "534678912672195348198342567859761423426853791713924856961537284287419635345286179"
FORCING_NET_BOARD = "080000090032500080960082000050810600621005800398624050543008060216050008879060000"
ELIMINATION_PUZZLE = Puzzle(
    Difficulty.IMPOSSIBLE,
    "100007090030020008009600500005300900010080002600004000300000010040000007007000300",
    "162857493534129678789643521475312986913586742628794135356478219241935867897261354",
    score=0,
)
ELIMINATION_BOARD = ELIMINATION_PUZZLE.givens[:65] + "1" + ELIMINATION_PUZZLE.givens[66:]
PUZZLE = Puzzle(Difficulty.HARD, GIVENS, SOLUTION, score=902)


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

    def test_hint_refuses_wrong_entries_even_without_a_worker(self):
        engine = Engine(str(self.worker))
        self.assertIs(engine.hint(PUZZLE, "531" + GIVENS[3:]), HintUnavailable.WRONG_ENTRIES)

    def test_hint_reports_no_supported_step(self):
        engine = self.engine("print('T\\tNAKED_SINGLE\\nDONE')")
        self.assertIs(engine.hint(PUZZLE, GIVENS), HintUnavailable.NO_STEP)

    def test_hint_does_not_point_to_the_solution_digit_as_an_elimination(self):
        engine = self.engine("print('T\\tNAKED_PAIR\\nS\\tNAKED_PAIR\\t\\t2:4\\nDONE')")
        with self.assertRaisesRegex(EngineError, "elimination"):
            engine.hint(PUZZLE, GIVENS)


@unittest.skipUnless(os.environ.get("SUDOKU_HODOKU"), "requires the pinned HoDoKu worker")
class HintEngineTests(unittest.TestCase):
    def test_hint_uses_current_entries_and_prefers_direct_placement(self):
        puzzle = load_pack()[0]
        board = puzzle.givens[:10] + "3" + puzzle.givens[11:]
        self.assertEqual(Engine().hint(puzzle, board), 46)

    def test_hint_prefers_forcing_placement_over_visible_elimination(self):
        puzzle = load_pack()[0]
        board = list(FORCING_NET_BOARD)
        for cell, digit in ((3, "1"), (9, "1"), (25, "1"), (68, "3"), (77, "1")):
            board[cell] = digit
        board = "".join(board)
        engine = Engine()
        self.assertEqual(engine.hint(puzzle, board), 32)
        masks = [0] * 81
        masks[32] = ALL_DIGITS
        self.assertEqual(engine.hint(puzzle, board, exclusions=tuple(masks)), 32)

    def test_hint_prefers_forcing_net_when_no_chain_places(self):
        masks = [0] * 81
        masks[77] = ALL_DIGITS
        self.assertEqual(Engine().hint(load_pack()[0], FORCING_NET_BOARD, exclusions=tuple(masks)), 77)

    def test_hint_skips_excluded_moves_without_using_them_to_derive_steps(self):
        puzzle = ELIMINATION_PUZZLE
        engine = Engine()
        self.assertEqual(engine.hint(puzzle, ELIMINATION_BOARD), 57)
        masks = [0] * 81
        masks[57] = DIGIT_BITS[9]
        self.assertEqual(engine.hint(puzzle, ELIMINATION_BOARD, exclusions=tuple(masks)), 59)
        for cell in (59, 75, 77):
            masks[cell] = DIGIT_BITS[9]
        self.assertIs(engine.hint(puzzle, ELIMINATION_BOARD, exclusions=tuple(masks)), HintUnavailable.NO_STEP)

    def test_hint_finds_an_alternate_when_all_first_matches_are_excluded(self):
        givens = "000000000000010000012304560000000000027000380036050420000000000068207150074000830"
        solution = "649578213385612947712394568491823675527146389836759421253481796968237154174965832"
        puzzle = Puzzle(Difficulty.IMPOSSIBLE, givens, solution, score=0)
        masks = [0] * 81
        for digit, cells in (
            (9, (0, 3, 4, 5, 8, 9, 12, 14, 17, 27, 30, 31, 32, 35, 54, 57, 58, 59, 62)),
            (7, (3, 12, 31)),
            (6, (31, 32)),
            (8, (31, 32)),
            (4, (31,)),
            (1, (32,)),
        ):
            for cell in cells:
                masks[cell] |= DIGIT_BITS[digit]
        engine = Engine()
        self.assertEqual(engine.hint(puzzle, givens), 31)
        self.assertEqual(engine.hint(puzzle, givens, exclusions=tuple(masks)), 40)

    def test_hint_prefers_first_forcing_net_elimination_over_alternate_chain(self):
        givens = "000020940000000000036180000060000810540010000000506000007000006050800470800000002"
        board = "000620940000000000036180007060000815540018000000506004007000086650800470800060002"
        puzzle = Puzzle(Difficulty.IMPOSSIBLE, givens, unique_solution(givens), score=0)
        masks = [0] * 81
        for digit, cells in (
            (1, (2, 9, 54)),
            (2, (15, 16, 18, 46, 47)),
            (3, (47,)),
            (4, (77,)),
            (5, (15, 16, 23)),
            (7, (9,)),
            (9, (46, 47)),
        ):
            for cell in cells:
                masks[cell] |= DIGIT_BITS[digit]
        self.assertEqual(Engine().hint(puzzle, board, exclusions=tuple(masks)), 1)

    def test_hint_reports_no_step_when_no_cells_remain(self):
        self.assertIs(Engine().hint(PUZZLE, SOLUTION), HintUnavailable.NO_STEP)
