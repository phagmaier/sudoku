from collections import deque
from collections.abc import Callable
from threading import Event, Thread

from sudoku.engine import Difficulty, Engine, EngineError, Puzzle, PuzzleError
from sudoku.storage import QUEUE_LIMIT, Session, StorageError


class Refill:
    def __init__(self, session: Session, engine: Engine,
                 dispatch: Callable[[Callable[[], None]], object], changed: Callable[[], None],
                 schedule_retry: Callable[[Callable[[], None]], Callable[[], object]]):
        self._session = session
        self._engine = engine
        self._dispatch = dispatch
        self._changed = changed
        self._schedule_retry = schedule_retry
        self._stop = Event()
        self._rotation = deque(Difficulty)
        self._failed: dict[Difficulty, str] = {}
        self._retry_timers: dict[Difficulty, Callable[[], object]] = {}
        self._priority: Difficulty | None = None
        self._last_expedited = False
        self._running: Difficulty | None = None
        self._worker: Thread | None = None

    def failure(self, tier: Difficulty) -> str | None:
        return self._failed.get(tier)

    def request(self, tier: Difficulty) -> None:
        if (cancel := self._retry_timers.pop(tier, None)) is not None:
            cancel()
        self._failed.pop(tier, None)
        self._priority = tier if tier != self._running else None
        self.maintain()

    def cancel_request(self) -> None:
        self._priority = None

    def maintain(self) -> None:
        if self._worker is not None or self._stop.is_set():
            return
        eligible = [tier for tier in self._rotation
                    if tier not in self._failed and self._session.queued(tier) < QUEUE_LIMIT]
        if not eligible:
            return
        priority = self._priority
        self._last_expedited = priority in eligible and (not self._last_expedited or len(eligible) == 1)
        if self._last_expedited:
            tier = priority
        else:
            tier = next((option for option in eligible if option != priority), eligible[0])
            self._rotation.rotate(-self._rotation.index(tier) - 1)
        if tier == priority:
            self._priority = None
        self._running = tier
        self._worker = Thread(target=self._generate, args=(tier,), name="sudoku-refill")
        self._worker.start()

    def _generate(self, tier: Difficulty) -> None:
        puzzle = None
        error = None
        try:
            batch = self._engine.generate(tier, count=1, attempts=128, timeout=5, cancel=self._stop)
            if batch:
                (puzzle,) = batch
        except (EngineError, PuzzleError) as exc:
            error = str(exc)
        if not self._stop.is_set():
            self._dispatch(lambda: self._finish(tier, puzzle, error))

    def _finish(self, tier: Difficulty, puzzle: Puzzle | None, error: str | None) -> None:
        if self._stop.is_set():
            return
        self._worker = None
        self._running = None
        if puzzle is not None:
            try:
                if not self._session.enqueue(puzzle) and self._session.queued(tier) < QUEUE_LIMIT:
                    error = "This puzzle has already been supplied."
            except StorageError as exc:
                error = str(exc)
        elif error is None:
            error = "No new puzzle was found."
        if error is not None:
            self._failed[tier] = error
            if self._session.available(tier):
                self._retry_timers[tier] = self._schedule_retry(lambda: self._retry_after_delay(tier))
        self._changed()
        self.maintain()

    def _retry_after_delay(self, tier: Difficulty) -> None:
        del self._retry_timers[tier]
        if self._session.available(tier):
            del self._failed[tier]
            self.maintain()

    def close(self) -> None:
        self._stop.set()
        for cancel in self._retry_timers.values():
            cancel()
        self._retry_timers.clear()
        if self._worker is not None:
            self._worker.join()
            self._worker = None
