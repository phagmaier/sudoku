import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from sudoku.engine import Difficulty
from sudoku.pack import load_pack
from sudoku.storage import Session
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

    def test_home_refreshes_from_retry_to_ready_without_replacing_game(self):
        self.use_worker("raise SystemExit(7)")
        session = Session(self.path, load_pack())
        hard = Difficulty.HARD
        for _ in range(3):
            game = session.start(hard, replace=True)
        game.select(1)
        game.enter(7)
        session.save()

        self.open_window(session)

        self.button("Hard (preparing…)").emit("clicked")
        self.wait_for_button("Retry Hard")
        self.assertIsNone(self.button("Cancel wait"))
        self.use_worker(f"print({_transcript(GIVENS)!r})")
        self.button("Retry Hard").emit("clicked")
        self.assertIsNotNone(self.button("Cancel wait"))
        self.wait_for_button("Hard")
        self.assertIsNone(self.button("Cancel wait"))
        self.assertTrue(any(isinstance(widget, self.Gtk.Label) and widget.get_visible()
                            and widget.get_label() == "Hard is ready. Select it to start."
                            for widget in _widgets(self.window)))

        self.assertIsNotNone(self.button("Extreme"))
        self.assertIsNotNone(self.button("Resume"))
        self.assertIs(session.active, game)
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
        reopened = Session(self.path, ())
        self.assertEqual(reopened.active.puzzle, game.puzzle)
        self.assertEqual(reopened.queued(hard), 3)
