import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sudoku.engine import Difficulty
from sudoku.pack import load_pack
from sudoku.storage import Session
from tests.test_refill_gtk import _widgets


@unittest.skipUnless(os.environ.get("WAYLAND_DISPLAY"), "requires a Wayland display")
class AppearanceGtkTests(unittest.TestCase):
    def test_dark_mode_follows_home_and_play_and_survives_restart(self):
        from sudoku.app import Gio, Gtk, SudokuApplication

        state = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(state)))
        Session(state / "sudoku" / "state.sqlite3", load_pack()).start(Difficulty.HARD)

        def launch(expected_dark, switch_to=None):
            app = SudokuApplication(flags=Gio.ApplicationFlags.NON_UNIQUE)
            failures = []

            def inspect(application):
                window = application.get_active_window()

                def widgets(klass):
                    return (widget for widget in _widgets(window) if isinstance(widget, klass))

                try:
                    home_switch = next(widgets(Gtk.Switch), None)
                    self.assertIsNotNone(home_switch, "Home has no dark mode switch")
                    self.assertEqual(home_switch.get_active(), expected_dark)
                    next(button for button in widgets(Gtk.Button) if button.get_label() == "Resume").emit("clicked")
                    play_switch = next(widgets(Gtk.Switch), None)
                    self.assertIsNotNone(play_switch, "Play has no dark mode switch")
                    self.assertEqual(play_switch.get_active(), expected_dark)
                    if switch_to is not None:
                        play_switch.set_active(switch_to)
                        next(button for button in widgets(Gtk.Button) if button.get_label() == "Home").emit("clicked")
                        self.assertEqual(next(widgets(Gtk.Switch)).get_active(), switch_to)
                except Exception as exc:
                    failures.append(exc)
                finally:
                    window.close()

            app.connect_after("activate", inspect)
            self.assertEqual(app.run([]), 0)
            if failures:
                raise failures[0]

        launch(expected_dark=False, switch_to=True)
        launch(expected_dark=True, switch_to=False)
        launch(expected_dark=False)
