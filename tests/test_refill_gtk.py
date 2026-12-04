import os
import sqlite3
import sys
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from sudoku.engine import Difficulty
from sudoku.pack import load_pack
from sudoku.storage import Save, Session
from tests.test_engine import GIVENS, _transcript


def _widgets(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from _widgets(child)
        child = child.get_next_sibling()


@unittest.skipUnless(os.environ.get("WAYLAND_DISPLAY"), "requires a Wayland display")
class RefillGtkTests(unittest.TestCase):
    def setUp(self):
        from sudoku.app import Gio, GLib, Gtk

        root = Path(self.enterContext(TemporaryDirectory()))
        self.path = root / "state.sqlite3"
        self.worker = root / "worker"
        self.GLib, self.Gtk = GLib, Gtk
        self.app = Gtk.Application(
            application_id=f"io.github.phagmaier.Sudoku.Test.{self._testMethodName}",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.app.register(None)

    def use_worker(self, body):
        self.worker.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
        self.worker.chmod(0o700)

    def open_window(self, session):
        from sudoku.app import _SudokuWindow

        with patch.dict(os.environ, SUDOKU_HODOKU=str(self.worker)):
            self.window = _SudokuWindow(self.app, lambda: session)
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.window.stop_workers)

    def button(self, label):
        return next((widget for widget in _widgets(self.window)
                     if isinstance(widget, self.Gtk.Button) and widget.get_visible()
                     and widget.get_label() == label), None)

    def wait_for(self, condition, message):
        deadline = monotonic() + 3
        context = self.GLib.MainContext.default()
        while not condition():
            self.assertLess(monotonic(), deadline, message)
            if not context.iteration(False):
                sleep(0.01)

    def wait_for_button(self, label):
        self.wait_for(lambda: self.button(label), f"missing Home button: {label}")

    @contextmanager
    def hold_save(self, session):
        entered, release = Event(), Event()
        save = session.save

        def delayed_save(snapshot):
            entered.set()
            self.assertTrue(release.wait(3), "save gate was not released")
            save(snapshot)

        with patch.object(session, "save", delayed_save):
            try:
                yield entered
            finally:
                release.set()

    def test_home_refreshes_from_retry_to_ready_without_replacing_game(self):
        self.use_worker("raise SystemExit(7)")
        session = Session(self.path, load_pack())
        hard = Difficulty.HARD
        for _ in range(3):
            game = session.start(hard, replace=True)
        game.select(1)
        game.enter(7)
        session.save(Save.capture(game))

        self.open_window(session)

        self.button("Hard (preparing…)").emit("clicked")
        self.wait_for_button("Retry Hard")
        self.assertIsNone(self.button("Cancel wait"))
        release = self.worker.with_suffix(".release")
        self.use_worker(
            f"from pathlib import Path\nfrom time import sleep\n"
            f"while not Path({str(release)!r}).exists():\n    sleep(0.01)\n"
            f"print({_transcript(GIVENS)!r})"
        )
        completions = Queue()
        with patch.object(self.window._refill, "_dispatch", completions.put):
            self.button("Retry Hard").emit("clicked")
            self.assertIsNotNone(self.button("Cancel wait"))
            release.touch()
            complete = completions.get(timeout=3)
            self.button("Hard (preparing…)").emit("clicked")
        complete()
        self.assertIsNotNone(self.button("Hard"))
        self.assertIsNone(self.button("Cancel wait"))
        self.assertTrue(any(isinstance(widget, self.Gtk.Label) and widget.get_visible()
                            and widget.get_label() == "Hard is ready. Select it to start."
                            for widget in _widgets(self.window)))

        self.assertIsNotNone(self.button("Extreme"))
        self.assertIsNotNone(self.button("Resume"))
        self.assertIs(session.active, game)
        self.window.stop_workers()
        reopened = Session(self.path, ())
        self.assertEqual(reopened.active.puzzle, game.puzzle)
        self.assertEqual(reopened.active.digit(1), 7)
        self.assertEqual(reopened.start(hard, replace=True).puzzle.givens, GIVENS)

    def test_partially_stocked_home_recovers_without_playing_a_puzzle(self):
        hard = Difficulty.HARD
        session = Session(self.path, load_pack())
        game = session.start(hard)
        self.use_worker("raise SystemExit(7)")
        self.open_window(session)

        self.wait_for(lambda: self.window._refill.failure(hard), "Hard did not fail")
        self.assertTrue(self.button("Hard").get_sensitive())
        self.assertIsNone(self.button("Retry Hard"))
        self.assertEqual(session.queued(hard), 2)
        self.use_worker(f"print({_transcript(GIVENS)!r})")

        self.wait_for(lambda: session.queued(hard) == 3, "Hard did not restock on its own")
        self.assertIsNotNone(self.button("Hard"))
        self.window.stop_workers()
        reopened = Session(self.path, ())
        self.assertEqual(reopened.active.puzzle, game.puzzle)
        self.assertEqual(reopened.queued(hard), 3)

    def test_home_resume_and_close_preserve_latest_rapid_edits(self):
        session = Session(self.path, load_pack())
        game = session.start(Difficulty.HARD)
        game.select(1)
        self.use_worker("raise SystemExit(7)")
        self.open_window(session)
        self.window.present()
        self.button("Resume").emit("clicked")
        play = self.window._viewport.get_child()
        with self.hold_save(session) as entered:
            play._enter(8)
            self.assertTrue(entered.wait(3))
            self.button("Home").emit("clicked")
            self.button("Resume").emit("clicked")
            play = self.window._viewport.get_child()
            self.assertEqual(game.digit(1), 8)
            play._clear()
            self.assertEqual(game.digit(1), 0)
            play._undo()
            self.assertEqual(game.digit(1), 8)
            play._pick_cell(None, 2)
            self.window.close()
            self.assertTrue(self.window.get_visible())
            self.assertEqual(Session(self.path, ()).active.digit(1), 0)
        self.wait_for(lambda: not self.window.get_visible(), "window did not close after saving")

        resumed = Session(self.path, ()).active
        self.assertEqual((resumed.selected, resumed.digit(1)), (2, 8))
        resumed.undo()
        self.assertEqual(resumed.digit(1), 0)

    def test_replacement_commits_after_pending_autosave(self):
        session = Session(self.path, load_pack())
        game = session.start(Difficulty.HARD)
        game.select(1)
        self.use_worker("raise SystemExit(7)")
        self.open_window(session)
        self.button("Resume").emit("clicked")
        play = self.window._viewport.get_child()

        with self.hold_save(session) as entered:
            play._enter(8)
            self.assertTrue(entered.wait(3))
            play._clear()
            self.button("Home").emit("clicked")
            with patch("sudoku.app._confirm", side_effect=lambda *args: args[-1]()):
                self.button("Extreme").emit("clicked")
            still_saved = Session(self.path, ())
            self.assertEqual(still_saved.active.puzzle, game.puzzle)
            self.assertEqual(still_saved.queued(Difficulty.EXTREME), 3)

        self.wait_for_button("Home")
        self.window.stop_workers()
        reopened = Session(self.path, ())
        self.assertEqual(reopened.active.puzzle, session.active.puzzle)
        self.assertEqual(reopened.active.puzzle.difficulty, Difficulty.EXTREME)
        self.assertEqual(reopened.queued(Difficulty.EXTREME), 2)

    def test_failed_close_save_keeps_board_and_retries_latest_state(self):
        session = Session(self.path, load_pack())
        game = session.start(Difficulty.HARD)
        game.select(1)
        self.use_worker("raise SystemExit(7)")
        self.open_window(session)
        self.window.present()
        self.button("Resume").emit("clicked")
        play = self.window._viewport.get_child()

        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            play._enter(8)
            self.window.close()
            self.wait_for_button("Retry save")
            self.assertTrue(self.window.get_visible())
            self.assertEqual(game.digit(1), 8)
            self.assertTrue(play.is_sensitive())
            retry = self.button("Retry save")
            self.assertTrue(retry.get_mapped())
            self.assertTrue(retry.is_sensitive())
            saved = db.execute("SELECT state FROM game").fetchone()[0]
            self.assertEqual(type(game).restore(game.puzzle, saved).digit(1), 0)

        retry.emit("clicked")
        self.wait_for(lambda: not self.window._storage_notice.get_visible(), "save retry did not finish")
        self.window.close()
        self.assertEqual(Session(self.path, ()).active.digit(1), 8)
