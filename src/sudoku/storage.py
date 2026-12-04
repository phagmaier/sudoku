import os
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from sudoku.engine import Difficulty, Puzzle, unique_solution
from sudoku.game import Game


QUEUE_LIMIT = 3


class StorageError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Save:
    givens: str
    state: str | None

    @classmethod
    def capture(cls, game: Game) -> "Save":
        return cls(game.puzzle.givens, None if game.solved else game.snapshot())


def state_path() -> Path:
    root = Path(os.environ.get("XDG_STATE_HOME", ""))
    if not root.is_absolute():
        root = Path.home() / ".local" / "state"
    return root / "sudoku" / "state.sqlite3"


@contextmanager
def _transaction(path: Path) -> Iterator[sqlite3.Connection]:
    try:
        with closing(sqlite3.connect(
            f"{path.absolute().as_uri()}?mode=rw", uri=True, timeout=0,
            autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL,
        )) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
    except (sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        raise StorageError(f"{path}: {exc}") from exc


def _initialize(path: Path) -> None:
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent) as temporary:
            new_path = Path(temporary.name)
            with _transaction(new_path) as db:
                db.execute("""
                    CREATE TABLE puzzles (
                        givens TEXT NOT NULL UNIQUE,
                        difficulty TEXT NOT NULL,
                        solution TEXT NOT NULL,
                        score INTEGER NOT NULL CHECK (score > 0),
                        consumed INTEGER NOT NULL DEFAULT 0 CHECK (consumed IN (0, 1))
                    ) STRICT
                """)
                db.execute("""
                    CREATE TABLE game (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        givens TEXT NOT NULL REFERENCES puzzles (givens),
                        state TEXT NOT NULL
                    ) STRICT
                """)
                db.execute("PRAGMA user_version = 1")
            try:
                os.link(new_path, path)
            except FileExistsError:
                pass
    except OSError as exc:
        raise StorageError(f"{path}: {exc}") from exc


def _puzzle(givens: str, difficulty: str, solution: str, score: int) -> Puzzle:
    if "0" not in givens or unique_solution(givens) != solution:
        raise ValueError("invalid stored puzzle")
    return Puzzle(Difficulty(difficulty), givens, solution, score)


def _load_game(db: sqlite3.Connection) -> Game | None:
    row = db.execute("""
        SELECT game.givens, difficulty, solution, score, consumed, state
        FROM game LEFT JOIN puzzles USING (givens) WHERE game.id = 1
    """).fetchone()
    if row is None:
        return None
    givens, difficulty, solution, score, consumed, state = row
    if consumed != 1:
        raise ValueError("the saved game has no consumed puzzle")
    return Game.restore(_puzzle(givens, difficulty, solution, score), state)


def _save_game(db: sqlite3.Connection, snapshot: Save) -> None:
    if snapshot.state is None:
        db.execute("DELETE FROM game WHERE id = 1")
    else:
        db.execute("""
            INSERT INTO game (id, givens, state) VALUES (1, ?, ?)
            ON CONFLICT (id) DO UPDATE SET givens = excluded.givens, state = excluded.state
        """, (snapshot.givens, snapshot.state))


def _queue_sizes(db: sqlite3.Connection) -> dict[Difficulty, int]:
    return {Difficulty(tier): count for tier, count in db.execute(
        "SELECT difficulty, COUNT(*) FROM puzzles WHERE consumed = 0 GROUP BY difficulty",
    )}


def _import_seeds(db: sqlite3.Connection, puzzles: Iterable[Puzzle]) -> set[str]:
    seeds = set()
    for puzzle in puzzles:
        seeds.add(puzzle.givens)
        metadata = (puzzle.difficulty, puzzle.solution, puzzle.score)
        saved = db.execute(
            "SELECT difficulty, solution, score FROM puzzles WHERE givens = ?", (puzzle.givens,),
        ).fetchone()
        if saved is None:
            db.execute(
                "INSERT INTO puzzles (givens, difficulty, solution, score) VALUES (?, ?, ?, ?)",
                (puzzle.givens, *metadata),
            )
        elif saved != metadata:
            raise ValueError("stored seed does not match the launch pack")
    return seeds


class Session:
    def __init__(self, path: Path, puzzles: Iterable[Puzzle]):
        self._path = path
        self._writer = Lock()
        if not path.exists():
            _initialize(path)
        with _transaction(path) as db:
            if db.execute("PRAGMA user_version").fetchone() != (1,):
                raise ValueError("unrecognized state database")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("damaged state database")
            self._current = _load_game(db)
            seeds = _import_seeds(db, puzzles)
            for row in db.execute("SELECT givens, difficulty, solution, score FROM puzzles WHERE consumed = 0"):
                if row[0] not in seeds:
                    _puzzle(*row)
            self._queued = _queue_sizes(db)

    @property
    def current(self) -> Game | None:
        return self._current

    @property
    def active(self) -> Game | None:
        if (game := self._current) is not None and not game.solved:
            return game
        return None

    def queued(self, tier: Difficulty) -> int:
        return self._queued.get(tier, 0)

    def available(self, tier: Difficulty) -> bool:
        return self.queued(tier) > 0

    def enqueue(self, puzzle: Puzzle) -> bool:
        tier = puzzle.difficulty
        with self._writer:
            with _transaction(self._path) as db:
                sizes = _queue_sizes(db)
                count = sizes.get(tier, 0)
                inserted = count < QUEUE_LIMIT and db.execute("""
                    INSERT INTO puzzles (givens, difficulty, solution, score) VALUES (?, ?, ?, ?)
                    ON CONFLICT (givens) DO NOTHING
                """, (puzzle.givens, tier, puzzle.solution, puzzle.score)).rowcount == 1
                if inserted:
                    sizes[tier] = count + 1
            self._queued = sizes
            return inserted

    def start(self, tier: Difficulty, *, replace: bool = False) -> Game | None:
        with self._writer:
            if not self.available(tier) or (self.active is not None and not replace):
                return None
            with _transaction(self._path) as db:
                row = db.execute("""
                    SELECT givens, difficulty, solution, score FROM puzzles
                    WHERE difficulty = ? AND consumed = 0 ORDER BY rowid LIMIT 1
                """, (tier,)).fetchone()
                game = None
                if row is not None:
                    game = Game(_puzzle(*row))
                    db.execute("UPDATE puzzles SET consumed = 1 WHERE givens = ?", (game.puzzle.givens,))
                    _save_game(db, Save.capture(game))
                sizes = _queue_sizes(db)
            self._queued = sizes
            if game is not None:
                self._current = game
            return game

    def save(self, snapshot: Save) -> None:
        with self._writer, _transaction(self._path) as db:
            _save_game(db, snapshot)
