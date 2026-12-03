from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

from sudoku.board import ALL_DIGITS, DIGIT_BITS, PEERS
from sudoku.engine import Difficulty, Puzzle


@dataclass(slots=True)
class _EntryEdit:
    cell: int
    previous: int
    removed_notes: dict[int, int]


@dataclass(slots=True)
class _CandidateEdit:
    cell: int
    previous: int
    automatic: bool


class Game:
    def __init__(self, puzzle: Puzzle):
        self.puzzle = puzzle
        self.selected = puzzle.givens.index("0")
        self.candidate_mode = False
        self.auto_candidates = True
        self._digits = list(map(int, puzzle.givens))
        self._manual_notes = [0] * 81
        self._exclusions = [0] * 81
        self._history: list[_EntryEdit | _CandidateEdit] = []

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

    def select(self, cell: int) -> None:
        self.selected = cell

    def move(self, rows: int, columns: int) -> None:
        row, column = divmod(self.selected, 9)
        row = min(max(row + rows, 0), 8)
        column = min(max(column + columns, 0), 8)
        self.select(row * 9 + column)

    def enter(self, digit: int) -> tuple[int, ...]:
        if not self.candidate_mode:
            return self._set_entry(digit)
        cell = self.selected
        bit = DIGIT_BITS[digit]
        if self._digits[cell] or not (self._legal_candidates(cell) & bit):
            return ()
        return self._set_candidates(self._candidate_layer(self.auto_candidates)[cell] ^ bit)

    def clear(self) -> tuple[int, ...]:
        if not self.candidate_mode:
            return self._set_entry(0)
        if self._digits[self.selected]:
            return ()
        return self._set_candidates(0)

    def _candidate_layer(self, automatic: bool) -> list[int]:
        return self._exclusions if automatic else self._manual_notes

    def _set_candidates(self, mask: int) -> tuple[int, ...]:
        cell = self.selected
        layer = self._candidate_layer(self.auto_candidates)
        previous = layer[cell]
        if previous == mask:
            return ()
        self._history.append(_CandidateEdit(cell, previous, self.auto_candidates))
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
        self._history.append(_EntryEdit(cell, previous, removed_notes))
        self._digits[cell] = digit
        return affected

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    def undo(self) -> tuple[int, ...]:
        if not self._history:
            return ()
        edit = self._history.pop()
        cell = edit.cell
        if isinstance(edit, _CandidateEdit):
            self._candidate_layer(edit.automatic)[cell] = edit.previous
            return (cell,)
        self._digits[cell] = edit.previous
        for changed, notes in edit.removed_notes.items():
            self._manual_notes[changed] = notes
        return (cell, *PEERS[cell])


class Session:
    def __init__(self, puzzles: Iterable[Puzzle]):
        self._queues: dict[Difficulty, deque[Puzzle]] = {tier: deque() for tier in Difficulty}
        for puzzle in puzzles:
            self._queues[puzzle.difficulty].append(puzzle)
        self.active: Game | None = None

    def available(self, tier: Difficulty) -> bool:
        return bool(self._queues[tier])

    def start(self, tier: Difficulty, *, replace: bool = False) -> Game | None:
        queue = self._queues[tier]
        if not queue or (self.active is not None and not replace):
            return None
        game = Game(queue[0])
        queue.popleft()
        self.active = game
        return game
