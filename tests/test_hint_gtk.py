import json
import os
import sys
import unittest
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from sudoku.engine import Engine
from sudoku.game import Game
from sudoku.pack import load_pack
from tests.test_engine import ELIMINATION_BOARD, ELIMINATION_PUZZLE
from tests.test_refill_gtk import _widgets


@unittest.skipUnless(os.environ.get("WAYLAND_DISPLAY"), "requires a Wayland display")
class HintGtkTests(unittest.TestCase):
    def setUp(self):
        from sudoku.app import _PlayView
        from gi.repository import GLib, Gtk

        self.context = GLib.MainContext.default()
        self.window = Gtk.Window()
        self.addCleanup(self.window.destroy)
        self.viewport = Gtk.Viewport()
        self.window.set_child(self.viewport)
        self.game = Game(load_pack()[0])
        self.Gtk = Gtk
        self.play_view = _PlayView

    def show_game(self, engine):
        self.view = self.play_view(
            self.game, engine, lambda: self.viewport.set_child(None), lambda: None, lambda: None,
        )
        self.viewport.set_child(self.view)
        self.window.present()

    def button(self, label):
        return next(widget for widget in _widgets(self.view)
                    if isinstance(widget, self.Gtk.Button) and widget.get_label() == label)

    def click(self, label):
        self.button(label).emit("clicked")

    def wait_for(self, predicate):
        deadline = monotonic() + 4
        while not predicate():
            self.assertLess(monotonic(), deadline)
            if not self.context.iteration(False):
                sleep(0.01)

    def visible_status(self, text):
        return any(isinstance(widget, self.Gtk.Label) and widget.get_mapped()
                   and widget.get_label() == text for widget in _widgets(self.view))

    def highlighted(self, css_class):
        return {index for index, cell in enumerate(self.view._cells) if cell.has_css_class(css_class)}

    def assert_empty_highlight(self, cell):
        button = self.view._cells[cell]
        self.assertEqual(self.highlighted("selected"), {cell})
        self.assertIsInstance(button.get_child().get_visible_child(), self.Gtk.Grid)

    def worker(self, body):
        worker = Path(self.enterContext(TemporaryDirectory())) / "worker"
        worker.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
        worker.chmod(0o700)
        return Engine(str(worker))

    @unittest.skipUnless(os.environ.get("SUDOKU_HODOKU"), "requires the pinned HoDoKu worker")
    def test_hint_selects_an_elimination_without_editing_play(self):
        self.game = Game(ELIMINATION_PUZZLE)
        for cell, digit in enumerate(ELIMINATION_BOARD):
            if digit != "0" and not self.game.is_given(cell):
                self.game.select(cell)
                self.game.enter(int(digit))
        self.game.select(57)
        self.game.candidate_mode = True
        self.game.enter(9)
        self.game.select(0)
        self.show_game(Engine())
        expected = json.loads(self.game.snapshot()) | {"selected": 59}
        masks = tuple(self.game.candidate_mask(cell) for cell in range(81))
        self.click("Hint")
        self.wait_for(lambda: self.game.selected == 59)
        self.assertEqual(json.loads(self.game.snapshot()), expected)
        self.assertEqual(tuple(self.game.candidate_mask(cell) for cell in range(81)), masks)
        self.assert_empty_highlight(59)
        auto = next(widget for widget in _widgets(self.view) if isinstance(widget, self.Gtk.CheckButton))
        auto.set_active(False)
        self.click("Hint")
        self.wait_for(lambda: self.game.selected == 57)
        self.assert_empty_highlight(57)

    def test_selection_shades_units_for_empty_cells_entries_and_givens(self):
        self.show_game(Engine("/missing-worker"))
        cells = self.view._cells
        self.assertEqual(self.highlighted("selected"), {0})
        self.assertEqual(self.highlighted("unit-peer"), {*range(1, 9), *range(9, 81, 9), 10, 11, 19, 20})

        cells[1].emit("clicked")
        self.click("7")
        self.assertEqual(self.highlighted("selected"), {1})
        self.assertEqual(self.highlighted("unit-peer"), {0, *range(2, 9), *range(10, 81, 9), 9, 11, 18, 20})

        cells[16].emit("clicked")
        self.assertEqual(self.highlighted("selected"), {16})
        self.assertEqual(self.highlighted("unit-peer"), {*range(9, 16), 17, 7, *range(25, 81, 9), 6, 8, 24, 26})

    def test_hint_suggests_check_without_marking_wrong_entries(self):
        self.game.enter(2)
        self.show_game(Engine("/missing-worker"))
        snapshot = self.game.snapshot()
        self.click("Hint")
        self.wait_for(lambda: self.visible_status("Try Check before asking for a hint."))
        self.assertEqual(self.game.snapshot(), snapshot)
        self.assertIsNone(self.game.entry_correctness(0))
        self.assertIsNone(self.game.check_result)

    def test_wide_play_area_centers_board_and_controls_together(self):
        self.show_game(Engine("/missing-worker"))

        for width, height in ((900, 680), (2400, 1040)):
            with self.subTest(width=width, height=height):
                self.view.measure(self.Gtk.Orientation.HORIZONTAL, -1)
                self.view.measure(self.Gtk.Orientation.VERTICAL, width)
                self.view.allocate(width, height, -1, None)
                valid, board = self.view._board.compute_bounds(self.view)
                self.assertTrue(valid)
                valid, controls = self.view._controls.compute_bounds(self.view)
                self.assertTrue(valid)
                self.assertEqual(board.get_width(), board.get_height())
                self.assertEqual(board.get_y(), controls.get_y())
                self.assertLess(board.get_x() + board.get_width(), controls.get_x())
                right_gutter = self.view.get_width() - controls.get_x() - controls.get_width()
                self.assertAlmostEqual(board.get_x(), right_gutter, delta=1)
                if width == 2400:
                    self.assertGreater(board.get_height(), height * 0.9)

    def test_check_feedback_leaves_play_geometry_unchanged(self):
        self.window.set_default_size(790, 590)
        self.show_game(Engine("/missing-worker"))
        self.wait_for(lambda: self.view._board.get_width() > 0)

        def geometry_after(action):
            painted = []
            clock = self.window.get_frame_clock()
            handler = clock.connect("after-paint", lambda _: painted.append(True))
            try:
                action()
                self.view.queue_draw()
                self.wait_for(lambda: painted)
            finally:
                clock.disconnect(handler)
            bounds = []
            for widget in (self.view._board, self.button("Check"), self.button("Home"), self.button("Reset")):
                valid, rect = widget.compute_bounds(self.window)
                self.assertTrue(valid)
                bounds.append((rect.get_x(), rect.get_y(), rect.get_width(), rect.get_height()))
            return bounds

        initial = geometry_after(lambda: None)
        for digit, message in (
            (None, "No entries to check."),
            ("7", "All entries are correct so far."),
            ("2", "Some entries are incorrect."),
        ):
            with self.subTest(message=message):
                if digit is not None:
                    self.assertEqual(geometry_after(lambda: self.click(digit)), initial)
                    self.assertFalse(self.visible_status(previous_message))
                self.assertEqual(geometry_after(lambda: self.click("Check")), initial)
                self.assertTrue(self.visible_status(message))
            previous_message = message

        self.click("Hint")
        hint_message = "Try Check before asking for a hint."
        self.wait_for(lambda: self.visible_status(hint_message))
        self.assertEqual(geometry_after(lambda: None), initial)
        self.assertEqual(geometry_after(lambda: self.click("Check")), initial)
        self.assertFalse(self.visible_status(hint_message))
        self.assertTrue(self.visible_status(previous_message))

    def test_no_hint_leaves_selection_unchanged(self):
        self.show_game(self.worker("print('T\\tNAKED_SINGLE\\nDONE')"))
        self.click("Hint")
        self.wait_for(lambda: self.visible_status("No hint is available."))
        self.assertEqual(self.game.selected, 0)

    def test_queued_hint_cannot_change_an_edited_or_detached_board(self):
        engine = self.worker("print('T\\tNAKED_SINGLE\\nS\\tNAKED_SINGLE\\t10:3\\t\\nDONE')")
        self.show_game(engine)
        callbacks = Queue()
        with patch("sudoku.app.GLib.idle_add", side_effect=lambda callback, *args: callbacks.put((callback, args))):
            self.click("Hint")
            callback, args = callbacks.get(timeout=4)
            self.click("7")
            self.click("Undo")
            callback(*args)
            self.assertEqual(self.game.selected, 0)
            self.click("Hint")
            callback, args = callbacks.get(timeout=4)
            self.click("Home")
            callback(*args)
            self.assertEqual(self.game.selected, 0)

    def test_completed_placement_preserves_focus_that_moved_after_request(self):
        engine = self.worker("print('T\\tNAKED_SINGLE\\nS\\tNAKED_SINGLE\\t10:3\\t\\nDONE')")
        self.show_game(engine)
        callbacks = Queue()
        hint = self.button("Hint")
        reset = self.button("Reset")
        hint.grab_focus()
        with patch("sudoku.app.GLib.idle_add", side_effect=lambda callback, *args: callbacks.put((callback, args))):
            self.click("Hint")
            callback, args = callbacks.get(timeout=4)
            reset.grab_focus()
            callback(*args)
        self.assertEqual(self.game.selected, 10)
        self.assert_empty_highlight(10)
        self.assertIs(self.window.get_focus(), reset)
