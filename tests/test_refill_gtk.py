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
    def test_home_refreshes_from_retry_to_ready_without_replacing_game(self):
        from sudoku.app import _SudokuWindow
        from gi.repository import Gio, GLib, Gtk

        root = Path(self.enterContext(TemporaryDirectory()))
        path = root / "state.sqlite3"
        worker = root / "worker"

        def use_worker(body):
            worker.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
            worker.chmod(0o700)

        use_worker("raise SystemExit(7)")
        session = Session(path, load_pack())
        hard = Difficulty.HARD
        for _ in range(3):
            game = session.start(hard, replace=True)
        game.select(1)
        game.enter(7)
        session.save()

        app = Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)
        app.register(None)
        with patch.dict(os.environ, SUDOKU_HODOKU=str(worker)):
            window = _SudokuWindow(app, lambda: session)
        self.addCleanup(window.destroy)
        self.addCleanup(window.stop_workers)

        def button(label):
            return next((widget for widget in _widgets(window)
                         if isinstance(widget, Gtk.Button) and widget.get_visible()
                         and widget.get_label() == label), None)

        def wait_for(label):
            deadline = monotonic() + 3
            context = GLib.MainContext.default()
            while button(label) is None:
                self.assertLess(monotonic(), deadline, f"missing Home button: {label}")
                if not context.iteration(False):
                    sleep(0.01)
            return button(label)

        button("Hard (preparing…)").emit("clicked")
        wait_for("Retry Hard")
        self.assertIsNone(button("Cancel wait"))
        use_worker(f"print({_transcript(GIVENS)!r})")
        button("Retry Hard").emit("clicked")
        self.assertIsNotNone(button("Cancel wait"))
        wait_for("Hard")
        self.assertIsNone(button("Cancel wait"))
        self.assertTrue(any(isinstance(widget, Gtk.Label) and widget.get_visible()
                            and widget.get_label() == "Hard is ready. Select it to start."
                            for widget in _widgets(window)))

        self.assertIsNotNone(button("Extreme"))
        self.assertIsNotNone(button("Resume"))
        self.assertIs(session.active, game)
        reopened = Session(path, ())
        self.assertEqual(reopened.active.puzzle, game.puzzle)
        self.assertEqual(reopened.active.digit(1), 7)
        self.assertEqual(reopened.start(hard, replace=True).puzzle.givens, GIVENS)
