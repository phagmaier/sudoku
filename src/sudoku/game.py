import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum, auto

from sudoku.board import ALL_DIGITS, DIGIT_BITS, PEERS
from sudoku.engine import Puzzle


class CheckResult(Enum):
    NO_ENTRIES = auto()
    ALL_CORRECT = auto()
    INCORRECT_ENTRIES = auto()


@dataclass(slots=True)
class _EntryEdit:
    cell: int
    digit: int
    previous: int
    removed_notes: dict[int, int]


@dataclass(slots=True)
class _CandidateEdit:
    cell: int
    digit: int
    previous: int
    automatic: bool


def _in_range(value: object, lower: int, upper: int) -> bool:
    return type(value) is int and lower <= value <= upper


class Game:
    def __init__(self, puzzle: Puzzle):
        self.puzzle = puzzle
        self.auto_candidates = True
        self._history: list[_EntryEdit | _CandidateEdit] = []
        self._check_marks: dict[int, bool] = {}
        self.check_result: CheckResult | None
        self.reset()

    def reset(self) -> None:
        givens = self.puzzle.givens
        self.selected = givens.index("0")
        self.candidate_mode = False
        self._digits = list(map(int, givens))
        self._manual_notes = [0] * 81
        self._exclusions = [0] * 81
        self._history.clear()
        self.clear_check()
        self._solved = False

    @property
    def solved(self) -> bool:
        return self._solved

    def entry_correctness(self, cell: int) -> bool | None:
        return self._check_marks.get(cell)

    def clear_check(self) -> None:
        self._check_marks.clear()
        self.check_result = None

    def check(self) -> Iterable[int]:
        marks = self._check_marks
        marks.clear()
        for cell, digit in enumerate(self._digits):
            if digit and not self.is_given(cell):
                marks[cell] = digit == int(self.puzzle.solution[cell])
        if not marks:
            self.check_result = CheckResult.NO_ENTRIES
        elif all(marks.values()):
            self.check_result = CheckResult.ALL_CORRECT
        else:
            self.check_result = CheckResult.INCORRECT_ENTRIES
        return marks.keys()

    def _entry_changed(self, cell: int) -> None:
        self._check_marks.pop(cell, None)
        self.check_result = None

    def is_given(self, cell: int) -> bool:
        return self.puzzle.givens[cell] != "0"

    def digit(self, cell: int) -> int:
        return self._digits[cell]

    def _legal_candidates(self, cell: int) -> int:
        used = 0
        for peer in PEERS[cell]:
            used |= DIGIT_BITS[self._digits[peer]]
        return ALL_DIGITS & ~used

    def candidate_mask(self, cell: int) -> int:
        if self._digits[cell]:
            return 0
        if self.auto_candidates:
            return self._legal_candidates(cell) & ~self._exclusions[cell]
        return self._manual_notes[cell]

    def hint_snapshot(self) -> tuple[str, tuple[int, ...]]:
        board = "".join(map(str, self._digits))
        exclusions = tuple(self._exclusions) if self.auto_candidates and any(self._exclusions) else ()
        return board, exclusions

    def select(self, cell: int) -> None:
        self.selected = cell

    def move(self, rows: int, columns: int) -> None:
        row, column = divmod(self.selected, 9)
        row = min(max(row + rows, 0), 8)
        column = min(max(column + columns, 0), 8)
        self.select(row * 9 + column)

    def enter(self, digit: int) -> tuple[int, ...]:
        if self._solved:
            return ()
        if not self.candidate_mode:
            return self._set_entry(digit)
        cell = self.selected
        bit = DIGIT_BITS[digit]
        if self._digits[cell] or not (self._legal_candidates(cell) & bit):
            return ()
        return self._set_candidates(digit, self._candidate_layer(self.auto_candidates)[cell] ^ bit)

    def clear(self) -> tuple[int, ...]:
        if self._solved:
            return ()
        if not self.candidate_mode:
            return self._set_entry(0)
        if self._digits[self.selected]:
            return ()
        return self._set_candidates(0, 0)

    def _candidate_layer(self, automatic: bool) -> list[int]:
        return self._exclusions if automatic else self._manual_notes

    def _set_candidates(self, digit: int, mask: int) -> tuple[int, ...]:
        cell = self.selected
        layer = self._candidate_layer(self.auto_candidates)
        previous = layer[cell]
        if previous == mask:
            return ()
        self._history.append(_CandidateEdit(cell, digit, previous, self.auto_candidates))
        layer[cell] = mask
        return (cell,)

    def _set_entry(self, digit: int) -> tuple[int, ...]:
        cell = self.selected
        previous = self._digits[cell]
        if self.is_given(cell) or previous == digit:
            return ()
        affected = (cell, *PEERS[cell])
        removed_notes = {}
        if digit:
            bit = DIGIT_BITS[digit]
            for changed in affected:
                notes = self._manual_notes[changed]
                remaining = 0 if changed == cell else notes & ~bit
                if remaining != notes:
                    removed_notes[changed] = notes
                    self._manual_notes[changed] = remaining
        self._history.append(_EntryEdit(cell, digit, previous, removed_notes))
        self._digits[cell] = digit
        self._entry_changed(cell)
        if digit and 0 not in self._digits:
            self._solved = all(
                entry == int(solution) for entry, solution in zip(self._digits, self.puzzle.solution)
            )
        return affected

    @property
    def can_undo(self) -> bool:
        return not self._solved and bool(self._history)

    def undo(self) -> tuple[int, ...]:
        if not self.can_undo:
            return ()
        edit = self._history.pop()
        cell = edit.cell
        if isinstance(edit, _CandidateEdit):
            self._candidate_layer(edit.automatic)[cell] = edit.previous
            return (cell,)
        self._digits[cell] = edit.previous
        self._entry_changed(cell)
        for changed, notes in edit.removed_notes.items():
            self._manual_notes[changed] = notes
        return (cell, *PEERS[cell])

    def snapshot(self) -> str:
        return json.dumps({
            "selected": self.selected,
            "candidate_mode": self.candidate_mode,
            "auto_candidates": self.auto_candidates,
            "history": [
                (edit.cell, edit.digit, edit.automatic if isinstance(edit, _CandidateEdit) else None)
                for edit in self._history
            ],
        }, separators=(",", ":"))

    @classmethod
    def restore(cls, puzzle: Puzzle, snapshot: str) -> "Game":
        try:
            state = json.loads(snapshot)
        except RecursionError as exc:
            raise ValueError("invalid saved game") from exc
        selected = state["selected"]
        candidate_mode = state["candidate_mode"]
        auto_candidates = state["auto_candidates"]
        if (not _in_range(selected, 0, 80) or type(candidate_mode) is not bool
                or type(auto_candidates) is not bool or not isinstance(state["history"], list)):
            raise ValueError("invalid saved selection, mode, or undo history")
        game = cls(puzzle)
        for cell, digit, automatic in state["history"]:
            if (not _in_range(cell, 0, 80) or not _in_range(digit, 0, 9)
                    or (automatic is not None and type(automatic) is not bool)):
                raise ValueError("invalid saved edit")
            game.select(cell)
            game.candidate_mode = automatic is not None
            if automatic is not None:
                game.auto_candidates = automatic
            if not (game.enter(digit) if digit else game.clear()) or game.solved:
                raise ValueError("saved edit is not valid for the board")
        game.selected = selected
        game.candidate_mode = candidate_mode
        game.auto_candidates = auto_candidates
        return game
