import sys
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk

from sudoku.engine import Difficulty
from sudoku.game import Game, Session
from sudoku.pack import load_pack


APP_ID = "io.github.phagmaier.Sudoku"
_STYLE = """
    window.sudoku { background-color: #fdfdfd; color: #151515; }
    .home-title { font-size: 32px; font-weight: 700; }
    .tier-title { font-size: 22px; font-weight: 700; }
    .board { background: #979797; border: 4px solid #151515; }
    .board .cell {
        min-width: 0;
        min-height: 0;
        padding: 0;
        border: none;
        border-radius: 0;
        box-shadow: none;
        background: #fdfdfd;
        color: #151515;
        font-size: 26px;
        font-weight: 400;
    }
    .board .given { background: #dedede; font-weight: 700; }
    .board .peer { background: #f8eac5; }
    .board .given.peer { background: #d3c8af; }
    .board .selected, .board .given.selected { background: #f59d08; }
    .board:focus-visible .selected { outline: 2px solid #151515; outline-offset: -3px; }
    .sudoku button.sudoku-key {
        color: #151515;
        background: #dedede;
        border: 1px solid #979797;
        border-radius: 4px;
        font-weight: 700;
    }
    .sudoku button.sudoku-key:hover { background: #ededed; }
    .sudoku button.sudoku-key:active { background: #c8c8c8; }
    .sudoku button.sudoku-key:disabled { color: #666; background: #f1f1f1; }
    .sudoku button.digit-key { min-width: 42px; min-height: 42px; padding: 4px; font-size: 24px; }
"""
_ARROWS = {
    Gdk.KEY_Up: (-1, 0),
    Gdk.KEY_Down: (1, 0),
    Gdk.KEY_Left: (0, -1),
    Gdk.KEY_Right: (0, 1),
    Gdk.KEY_KP_Up: (-1, 0),
    Gdk.KEY_KP_Down: (1, 0),
    Gdk.KEY_KP_Left: (0, -1),
    Gdk.KEY_KP_Right: (0, 1),
}


def _grid(spacing: int, **properties) -> Gtk.Grid:
    return Gtk.Grid(
        row_homogeneous=True, column_homogeneous=True,
        row_spacing=spacing, column_spacing=spacing, **properties,
    )


def _button(label: str, **properties) -> Gtk.Button:
    button = Gtk.Button(label=label, **properties)
    button.add_css_class("sudoku-key")
    return button


class _PlayView(Gtk.Box):
    def __init__(self, game: Game, show_home):
        super().__init__(
            spacing=22, margin_top=18, margin_bottom=18, margin_start=18, margin_end=18,
        )
        self._game = game
        self._board = _grid(4, focusable=True)
        self._board.add_css_class("board")
        self._board.update_property([Gtk.AccessibleProperty.LABEL], ["Sudoku board"])
        boxes = tuple(_grid(1) for _ in range(9))
        for index, box in enumerate(boxes):
            row, column = divmod(index, 3)
            self._board.attach(box, column, row, 1, 1)
        self._cells = []
        for cell in range(81):
            row, column = divmod(cell, 9)
            button = Gtk.Button(focusable=False)
            button.add_css_class("cell")
            if game.is_given(cell):
                button.add_css_class("given")
            button.connect("clicked", self._pick_cell, cell)
            self._cells.append(button)
            self._show_digit(cell)
            boxes[row // 3 * 3 + column // 3].attach(button, column % 3, row % 3, 1, 1)
        self._highlight(game.selected, True)
        frame = Gtk.AspectFrame(obey_child=False, xalign=1, yalign=0, hexpand=True)
        frame.set_child(self._board)
        self.append(frame)

        controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.START)
        title = Gtk.Label(label=game.puzzle.difficulty, xalign=0)
        title.add_css_class("tier-title")
        controls.append(title)
        keypad = _grid(8)
        for digit in range(1, 10):
            key = _button(str(digit), focus_on_click=False)
            key.add_css_class("digit-key")
            key.connect("clicked", lambda _, number=digit: self._enter(number))
            row, column = divmod(digit - 1, 3)
            keypad.attach(key, column, row, 1, 1)
        controls.append(keypad)
        edits = _grid(8)
        clear = _button("Clear", focus_on_click=False)
        clear.connect("clicked", lambda _: self._enter(0))
        self._undo_button = _button("Undo", focus_on_click=False)
        self._undo_button.set_sensitive(game.can_undo)
        self._undo_button.connect("clicked", lambda _: self._undo())
        edits.attach(clear, 0, 0, 1, 1)
        edits.attach(self._undo_button, 1, 0, 1, 1)
        controls.append(edits)
        home = _button("Home", focus_on_click=False)
        home.connect("clicked", lambda _: show_home())
        controls.append(home)
        self.append(controls)

        keyboard = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keyboard.connect("key-pressed", self._on_key)
        self.add_controller(keyboard)

    def focus_board(self) -> None:
        self._board.grab_focus()

    def _show_digit(self, cell: int) -> None:
        digit = self._game.digit(cell)
        button = self._cells[cell]
        button.set_label(str(digit) if digit else "")
        row, column = divmod(cell, 9)
        value = f"given {digit}" if self._game.is_given(cell) else str(digit) if digit else "empty"
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"Row {row + 1}, column {column + 1}, {value}"])

    def _highlight(self, selected: int, enabled: bool) -> None:
        row, column = divmod(selected, 9)
        for cell, button in enumerate(self._cells):
            r, c = divmod(cell, 9)
            if cell == selected:
                style = "selected"
            elif r == row or c == column or (r // 3 == row // 3 and c // 3 == column // 3):
                style = "peer"
            else:
                continue
            if enabled:
                button.add_css_class(style)
            else:
                button.remove_css_class(style)

    def _selection_changed(self, previous: int) -> None:
        selected = self._game.selected
        if selected != previous:
            self._highlight(previous, False)
            self._highlight(selected, True)

    def _pick_cell(self, _button: Gtk.Button, cell: int) -> None:
        previous = self._game.selected
        self._game.select(cell)
        self._selection_changed(previous)
        self.focus_board()

    def _entry_changed(self, cell: int | None) -> None:
        if cell is not None:
            self._show_digit(cell)
            self._undo_button.set_sensitive(self._game.can_undo)

    def _enter(self, digit: int) -> None:
        self._entry_changed(self._game.set_entry(digit))

    def _undo(self) -> None:
        self._entry_changed(self._game.undo())

    def _on_key(self, _controller, keyval, _keycode, state) -> bool:
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        if modifiers == Gdk.ModifierType.CONTROL_MASK and Gdk.keyval_to_lower(keyval) == Gdk.KEY_z:
            self._undo()
            return True
        if modifiers not in (0, Gdk.ModifierType.SHIFT_MASK) or not self._board.has_focus():
            return False
        digit = Gdk.keyval_to_unicode(keyval) - ord("0")
        if 1 <= digit <= 9:
            self._enter(digit)
        elif modifiers:
            return False
        elif keyval in _ARROWS:
            previous = self._game.selected
            self._game.move(*_ARROWS[keyval])
            self._selection_changed(previous)
        elif keyval in (Gdk.KEY_BackSpace, Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            self._enter(0)
        else:
            return False
        return True


class _SudokuWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application, session: Session):
        super().__init__(application=application, title="Sudoku")
        self._session = session
        self.set_default_size(790, 590)
        self.set_titlebar(Gtk.HeaderBar(title_widget=Gtk.Box()))
        self.add_css_class("sudoku")
        self._scroller = Gtk.ScrolledWindow(overlay_scrolling=False)
        self.set_child(self._scroller)
        self._show_home()

    def _show_home(self) -> None:
        home = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
            margin_top=24,
            margin_bottom=24,
            margin_start=24,
            margin_end=24,
        )
        mark = Gtk.Picture(
            file=Gio.File.new_for_path(str(Path(__file__).with_name("sudoku.svg"))),
            can_shrink=False,
            halign=Gtk.Align.CENTER,
            accessible_role=Gtk.AccessibleRole.PRESENTATION,
        )
        title = Gtk.Label(label="Sudoku")
        title.add_css_class("home-title")
        home.append(mark)
        home.append(title)
        if (game := self._session.active) is not None:
            resume = _button("Resume")
            resume.connect("clicked", lambda _: self._show_game(game))
            home.append(resume)
        for tier in Difficulty:
            available = self._session.available(tier)
            button = _button(tier if available else f"{tier} (none left)", sensitive=available)
            button.connect("clicked", lambda _, difficulty=tier: self._pick_tier(difficulty))
            home.append(button)
        self._scroller.set_child(home)

    def _pick_tier(self, tier: Difficulty) -> None:
        if self._session.active is None:
            self._start(tier)
            return
        dialog = Gtk.AlertDialog(
            message=f"Start a new {tier} puzzle?",
            detail="This will replace your unfinished puzzle.",
            buttons=["Cancel", "Start new puzzle"],
            cancel_button=0, default_button=0, modal=True,
        )
        dialog.choose(self, None, self._confirm_replacement, tier)

    def _confirm_replacement(self, dialog: Gtk.AlertDialog, result: Gio.AsyncResult, tier: Difficulty) -> None:
        if dialog.choose_finish(result) == 1:
            self._start(tier, replace=True)

    def _start(self, tier: Difficulty, *, replace: bool = False) -> None:
        if (game := self._session.start(tier, replace=replace)) is not None:
            self._show_game(game)

    def _show_game(self, game: Game) -> None:
        view = _PlayView(game, self._show_home)
        self._scroller.set_child(view)
        view.focus_board()


class SudokuApplication(Gtk.Application):
    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self._session = Session(load_pack())
        style = Gtk.CssProvider()
        style.load_from_string(_STYLE)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def do_activate(self) -> None:
        window = self.get_active_window()
        if window is None:
            window = _SudokuWindow(self, self._session)
        window.present()


def main() -> int:
    return SudokuApplication(application_id=APP_ID).run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
