import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from sudoku.engine import Difficulty, Engine, EngineError, Puzzle, PuzzleError, unique_solution


PACK_PATH = Path(__file__).with_name("puzzles") / "launch.json"
PACK_SEED = 20261203
PACK_COUNT = 3
PACK_ATTEMPTS = 256
PACK_TIMEOUT = 12


def _read_pack(path: Path) -> tuple[Puzzle, ...]:
    puzzles = tuple(Puzzle(difficulty=Difficulty(row["difficulty"]), givens=row["givens"],
                           solution=row["solution"], score=row["score"])
                    for row in json.loads(path.read_text(encoding="utf-8")))
    if any(type(puzzle.score) is not int or puzzle.score <= 0 for puzzle in puzzles):
        raise PuzzleError("the launch pack contains an invalid score")
    if len({puzzle.givens for puzzle in puzzles}) != len(puzzles):
        raise PuzzleError("duplicate givens in the launch pack")
    counts = Counter(puzzle.difficulty for puzzle in puzzles)
    if any(counts[difficulty] < PACK_COUNT for difficulty in Difficulty):
        raise PuzzleError(f"the launch pack needs at least {PACK_COUNT} puzzles per difficulty")
    return puzzles


def load_pack(path: Path = PACK_PATH) -> tuple[Puzzle, ...]:
    puzzles = _read_pack(path)
    for puzzle in puzzles:
        if unique_solution(puzzle.givens) != puzzle.solution:
            raise PuzzleError(f"incorrect solution in the launch pack for {puzzle.givens}")
    return puzzles


def build_pack(engine: Engine) -> tuple[Puzzle, ...]:
    puzzles = []
    for difficulty in Difficulty:
        batch = engine.generate(difficulty, count=PACK_COUNT, attempts=PACK_ATTEMPTS,
                                timeout=PACK_TIMEOUT, seed=PACK_SEED)
        if len(batch) != PACK_COUNT:
            raise PuzzleError(f"generated only {len(batch)} of {PACK_COUNT} {difficulty} puzzles")
        puzzles.extend(batch)
    return tuple(puzzles)


def verify_pack(engine: Engine, path: Path = PACK_PATH) -> int:
    puzzles = _read_pack(path)
    for puzzle in puzzles:
        actual = engine.rate(puzzle.givens, puzzle.difficulty)
        if actual.score != puzzle.score:
            raise PuzzleError(f"{puzzle.difficulty} score changed for {puzzle.givens}: {puzzle.score} != {actual.score}")
        if actual.solution != puzzle.solution:
            raise PuzzleError(f"solution changed for {puzzle.givens}")
    return len(puzzles)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build or independently verify Sudoku's rated launch pack.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="write the reproducible launch pack to stdout")
    verify = commands.add_parser("verify", help="verify the bundled pack or a JSON file")
    verify.add_argument("path", type=Path, nargs="?", default=PACK_PATH)
    args = parser.parse_args()
    engine = Engine()
    try:
        if args.command == "build":
            print(json.dumps([asdict(puzzle) for puzzle in build_pack(engine)], indent=2))
        else:
            print(f"Verified {verify_pack(engine, args.path)} rated puzzles")
    except (EngineError, ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(1, f"sudoku-pack: {exc}\n")


if __name__ == "__main__":
    main()
