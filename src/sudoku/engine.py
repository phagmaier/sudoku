import os
import re
import secrets
import signal
import subprocess
from contextlib import suppress
from dataclasses import dataclass
from enum import Enum, StrEnum, auto
from selectors import EVENT_READ, PollSelector
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Event, Thread
from time import monotonic

from sudoku.board import ALL_DIGITS, DIGIT_BITS, PEERS, UNITS_BY_CELL


class Difficulty(StrEnum):
    HARD = "Hard"
    EXTREME = "Extreme"
    IMPOSSIBLE = "Impossible"


_ENGINE_TIERS = {
    Difficulty.HARD: "HARD",
    Difficulty.EXTREME: "UNFAIR",
    Difficulty.IMPOSSIBLE: "EXTREME",
}
_APP_TIERS = {tier: difficulty for difficulty, tier in _ENGINE_TIERS.items()}
_GRID = re.compile(r"[0-9]{81}")
_MOVE = re.compile(r"([0-9]|[1-7][0-9]|80):([1-9])")
_TECHNIQUE = re.compile(r"[A-Z][A-Z0-9_]*")
_UNRATED_STEPS = {"BRUTE_FORCE", "GIVE_UP", "INCOMPLETE", "TEMPLATE_SET", "TEMPLATE_DEL"}
_WORKER_CLEANUP_TIMEOUT = 0.25


class PuzzleError(ValueError):
    pass


class EngineError(RuntimeError):
    pass


class HintUnavailable(Enum):
    NO_STEP = auto()
    WRONG_ENTRIES = auto()


@dataclass(frozen=True, slots=True)
class Puzzle:
    difficulty: Difficulty
    givens: str
    solution: str
    score: int


def unique_solution(givens: str) -> str:
    if not _GRID.fullmatch(givens):
        raise PuzzleError("invalid grid: expected 81 digits, with 0 for blanks")
    board = [int(digit) for digit in givens]
    used = [0] * 27
    blanks = []
    for cell, digit in enumerate(board):
        if digit == 0:
            blanks.append(cell)
            continue
        bit = 1 << (digit - 1)
        for unit in UNITS_BY_CELL[cell]:
            if used[unit] & bit:
                raise PuzzleError("invalid grid: conflicting givens")
            used[unit] |= bit

    solution = None

    def search(start):
        nonlocal solution
        if start == len(blanks):
            if solution is not None:
                raise PuzzleError("grid has multiple solutions")
            solution = "".join(map(str, board))
            return
        best = 10
        for index in range(start, len(blanks)):
            row, column, box = UNITS_BY_CELL[blanks[index]]
            available = ALL_DIGITS & ~(used[row] | used[column] | used[box])
            count = available.bit_count()
            if count == 0:
                return
            if count < best:
                best_index, choices, best = index, available, count
                if count == 1:
                    break
        blanks[start], blanks[best_index] = blanks[best_index], blanks[start]
        cell = blanks[start]
        row, column, box = UNITS_BY_CELL[cell]
        while choices:
            bit = choices & -choices
            choices ^= bit
            board[cell] = bit.bit_length()
            used[row] |= bit
            used[column] |= bit
            used[box] |= bit
            search(start + 1)
            used[row] ^= bit
            used[column] ^= bit
            used[box] ^= bit
        blanks[start], blanks[best_index] = blanks[best_index], blanks[start]

    search(0)
    if solution is None:
        raise PuzzleError("grid has no solution")
    return solution


def _moves(field):
    if field:
        for token in field.split(","):
            match = _MOVE.fullmatch(token)
            if not match:
                raise EngineError("malformed move in HoDoKu path")
            yield int(match[1]), match[2]


def _replay(givens, solution, steps):
    board = list(givens)
    candidates = [set("123456789") - {board[peer] for peer in PEERS[cell]} if value == "0" else set()
                  for cell, value in enumerate(board)]
    for technique, placements, eliminations in steps:
        if technique in _UNRATED_STEPS or not (placements or eliminations):
            raise PuzzleError(f"unrated HoDoKu step: {technique}")
        for cell, digit in _moves(eliminations):
            if digit == solution[cell] or digit not in candidates[cell]:
                raise PuzzleError(f"invalid HoDoKu elimination: {technique}")
            candidates[cell].remove(digit)
        for cell, digit in _moves(placements):
            if digit != solution[cell] or digit not in candidates[cell]:
                raise PuzzleError(f"invalid HoDoKu placement: {technique}")
            board[cell] = digit
            candidates[cell].clear()
            for peer in PEERS[cell]:
                candidates[peer].discard(digit)
    if not steps or "".join(board) != solution:
        raise PuzzleError("incomplete HoDoKu path")


def _records(output):
    lines = output.splitlines()
    if not lines or lines.pop() != "DONE":
        raise EngineError("missing HoDoKu completion record")
    records = iter(lines)
    header = next(records, "").split("\t")
    if len(header) < 2 or header[0] != "T" or not all(map(_TECHNIQUE.fullmatch, header[1:])):
        raise EngineError("missing or malformed HoDoKu technique profile")
    return set(header[1:]), records


def _step(fields, techniques):
    if fields[1] not in techniques:
        raise EngineError(f"unknown HoDoKu technique: {fields[1]}")
    return tuple(fields[1:])


def _reports(output):
    techniques, records = _records(output)
    report = None
    for line in records:
        fields = line.split("\t")
        if len(fields) == 5 and fields[0] == "R":
            if report is not None:
                yield report, steps
            _, givens, tier, score, solution = fields
            if not _GRID.fullmatch(givens) or not _GRID.fullmatch(solution) or not re.fullmatch(r"[1-9][0-9]{0,9}", score):
                raise EngineError("malformed HoDoKu rating")
            report = (givens, tier, int(score), solution)
            steps = []
        elif len(fields) == 4 and fields[0] == "S" and report is not None:
            steps.append(_step(fields, techniques))
        else:
            raise EngineError("unexpected HoDoKu output")
    if report is not None:
        yield report, steps


def _hint_cell(output, board, solution, exclusions):
    techniques, records = _records(output)
    for line in records:
        fields = line.split("\t")
        if len(fields) != 4 or fields[0] != "S":
            raise EngineError("unexpected HoDoKu hint output")
        technique, placements, eliminations = _step(fields, techniques)
        if technique in _UNRATED_STEPS or not (placements or eliminations):
            raise EngineError(f"unsupported HoDoKu hint: {technique}")
        target = None
        for placing, moves in ((True, placements), (False, eliminations)):
            for cell, digit in _moves(moves):
                if (board[cell] != "0" or (digit == solution[cell]) != placing
                        or any(board[peer] == digit for peer in PEERS[cell])):
                    action = "placement" if placing else "elimination"
                    raise EngineError(f"invalid HoDoKu hint {action}: {technique}")
                if target is None and (placing or not exclusions or not exclusions[cell] & DIGIT_BITS[int(digit)]):
                    target = cell
        if target is not None:
            return target
    return HintUnavailable.NO_STEP


def _admit(report, steps, difficulty, *, givens=None, solution=None):
    reported_givens, tier, score, reported_solution = report
    if givens is not None and givens != reported_givens:
        raise EngineError("HoDoKu rated a different grid")
    if _APP_TIERS.get(tier) != difficulty:
        raise PuzzleError(f"expected {difficulty}, got HoDoKu {tier}")
    if solution is None:
        solution = unique_solution(reported_givens)
    if reported_solution != solution:
        raise PuzzleError("HoDoKu solution disagrees with the unique solution")
    _replay(reported_givens, solution, steps)
    return Puzzle(difficulty, reported_givens, solution, score)


def _wait_for_unreaped_exit(process: subprocess.Popen, timeout: float, cancel: Event | None):
    deadline = monotonic() + timeout
    pidfd = os.pidfd_open(process.pid)
    try:
        with PollSelector() as watcher:
            watcher.register(pidfd, EVENT_READ)
            while cancel is None or not cancel.is_set():
                remaining = deadline - monotonic()
                interval = remaining if cancel is None else min(remaining, 0.1)
                if watcher.select(max(0, interval)):
                    return
                if remaining <= interval:
                    raise subprocess.TimeoutExpired(process.args, timeout)
        raise EngineError("HoDoKu operation canceled")
    finally:
        os.close(pidfd)


def _stop_group_member(pid: int, pgid: int, deadline: float) -> None:
    with suppress(ProcessLookupError):
        if os.getpgid(pid) != pgid:
            return
        pidfd = os.pidfd_open(pid)
        try:
            if os.getpgid(pid) == pgid:
                signal.pidfd_send_signal(pidfd, signal.SIGKILL)
                remaining = deadline - monotonic()
                if remaining > 0:
                    with PollSelector() as exited:
                        exited.register(pidfd, EVENT_READ)
                        exited.select(remaining)
        finally:
            os.close(pidfd)


def _stop_unreaped_worker_group(pgid: int, deadline: float) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return
    with os.scandir("/proc") as processes:
        for entry in processes:
            if entry.name.isdecimal() and (pid := int(entry.name)) != pgid:
                _stop_group_member(pid, pgid, deadline)


def _cleanup_worker(process: subprocess.Popen) -> None:
    deadline = monotonic() + _WORKER_CLEANUP_TIMEOUT
    try:
        _stop_unreaped_worker_group(process.pid, deadline)
    finally:
        try:
            process.wait(timeout=max(0, deadline - monotonic()))
        except subprocess.TimeoutExpired:
            Thread(target=process.wait, name="sudoku-worker-reaper", daemon=True).start()


class Engine:
    def __init__(self, executable: str | None = None):
        if signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN:
            signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        command = executable or os.environ.get("SUDOKU_HODOKU", "sudoku-hodoku")
        self.executable = os.path.abspath(command) if os.path.dirname(command) else command

    def _run(self, args, timeout, cancel=None):
        if cancel is not None and cancel.is_set():
            raise EngineError("HoDoKu operation canceled")
        try:
            with (
                TemporaryDirectory(prefix="sudoku-hodoku-") as work,
                TemporaryFile(mode="w+", encoding="utf-8", dir=work) as output,
                TemporaryFile(mode="w+", encoding="utf-8", dir=work) as errors,
            ):
                process = subprocess.Popen(
                    [self.executable, *map(str, args)], cwd=work, stdin=subprocess.DEVNULL,
                    stdout=output, stderr=errors, start_new_session=True,
                )
                try:
                    _wait_for_unreaped_exit(process, timeout, cancel)
                finally:
                    _cleanup_worker(process)
                output.seek(0)
                errors.seek(0)
                stdout, stderr = output.read(), errors.read()
        except subprocess.TimeoutExpired as exc:
            raise EngineError(f"HoDoKu timed out after {timeout:g}s") from exc
        except (OSError, UnicodeError) as exc:
            raise EngineError(f"could not run HoDoKu: {exc}") from exc
        if process.returncode != 0:
            raise EngineError(f"HoDoKu exited with status {process.returncode}: {stderr.strip()}")
        return stdout

    def hint(self, puzzle: Puzzle, board: str, *, exclusions: tuple[int, ...] = (),
             timeout: float = 5, cancel: Event | None = None) -> int | HintUnavailable:
        if any(digit != "0" and digit != answer for digit, answer in zip(board, puzzle.solution, strict=True)):
            return HintUnavailable.WRONG_ENTRIES
        args = ("hint", puzzle.givens, board)
        if exclusions:
            args += ("".join(f"{mask:03x}" for mask in exclusions),)
        return _hint_cell(self._run(args, timeout, cancel), board, puzzle.solution, exclusions)

    def rate(self, givens: str, difficulty: Difficulty, *, timeout: float = 5) -> Puzzle:
        solution = unique_solution(givens)
        reports = tuple(_reports(self._run(("rate", givens), timeout)))
        if not reports:
            raise PuzzleError("HoDoKu found no complete rated path")
        if len(reports) != 1:
            raise EngineError("expected exactly one HoDoKu rating")
        report, steps = reports[0]
        return _admit(report, steps, difficulty, givens=givens, solution=solution)

    def generate(self, difficulty: Difficulty, *, count: int, attempts: int, timeout: float,
                 seed: int | None = None, cancel: Event | None = None) -> tuple[Puzzle, ...]:
        if not 1 <= count <= attempts:
            raise ValueError("generation requires 1 <= count <= attempts")
        if seed is None:
            seed = secrets.randbits(48)
        output = self._run(("generate", _ENGINE_TIERS[difficulty], count, attempts, seed), timeout, cancel)
        reports = tuple(_reports(output))
        if len(reports) > count:
            raise EngineError("too many HoDoKu generation results")
        puzzles = tuple(_admit(report, steps, difficulty) for report, steps in reports)
        if len({puzzle.givens for puzzle in puzzles}) != len(puzzles):
            raise PuzzleError("duplicate generated givens")
        return puzzles
