from collections import deque
from collections.abc import Iterable

from sudoku.engine import Difficulty, Puzzle


class Game:
    def __init__(self, puzzle: Puzzle):
        self.puzzle = puzzle
        self.selected = puzzle.givens.index("0")
        self._entries = [0] * 81
        self._history: list[tuple[int, int]] = []

    def is_given(self, cell: int) -> bool:
        return self.puzzle.givens[cell] != "0"

    def digit(self, cell: int) -> int:
        return self._entries[cell] or int(self.puzzle.givens[cell])

    def select(self, cell: int) -> None:
        self.selected = cell

    def move(self, rows: int, columns: int) -> None:
        row, column = divmod(self.selected, 9)
        row = min(max(row + rows, 0), 8)
        column = min(max(column + columns, 0), 8)
        self.select(row * 9 + column)

    def set_entry(self, digit: int) -> int | None:
        cell = self.selected
        previous = self._entries[cell]
        if self.is_given(cell) or previous == digit:
            return None
        self._history.append((cell, previous))
        self._entries[cell] = digit
        return cell

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    def undo(self) -> int | None:
        if not self._history:
            return None
        cell, previous = self._history.pop()
        self._entries[cell] = previous
        return cell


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
