import logging
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock, Thread

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gsk, Gtk

from sudoku.board import PEERS
from sudoku.engine import Difficulty, Engine, EngineError, HintUnavailable, Puzzle
from sudoku.game import CheckResult, Game
from sudoku.pack import load_pack
from sudoku.refill import Refill
from sudoku.storage import Save, Session, StorageError, state_path


APP_ID = "io.github.phagmaier.Sudoku"
_LOG = logging.getLogger(__name__)
_STYLE = """
    :root {
        --page: #fdfdfd;
        --play: #eff0f2;
        --cell: #fdfdfd;
        --raised: #dedede;
        --ink: #151515;
        --candidate: #595959;
        --line: #979797;
        --frame: #151515;
        --peer: #f8eac5;
        --given-peer: #d3c8af;
        --selected: #f59d08;
        --selected-ink: #151515;
        --correct: #2259bd;
        --selected-correct: #173971;
        --key-hover: #ededed;
        --key-active: #c8c8c8;
        --key-disabled: #f1f1f1;
        --key-disabled-ink: #666;
        --mode: #151515;
        --mode-ink: #fdfdfd;
        --mode-focus: #bc7400;
    }
    @media (prefers-color-scheme: dark) {
        :root {
            --page: #1e2023;
            --play: #191b1e;
            --cell: #24272b;
            --raised: #30343a;
            --ink: #eeece6;
            --candidate: #b8bbc0;
            --line: #656a72;
            --frame: #a5a8ab;
            --peer: #362d23;
            --given-peer: #493a2b;
            --selected: #e8af55;
            --correct: #9ecbff;
            --key-hover: #3c4148;
            --key-active: #4a5058;
            --key-disabled: #26292d;
            --key-disabled-ink: #a2a5aa;
            --mode: #59432b;
            --mode-ink: #fff0d6;
            --mode-focus: #e8af55;
        }
    }
    window.sudoku { background-color: var(--page); color: var(--ink); }
    .play-surface { background: var(--play); border: none; }
    .home-title { font-size: 32px; font-weight: 700; }
    .tier-title { font-size: 22px; font-weight: 700; }
    .board { background: var(--line); border: 4px solid var(--frame); }
    .board .cell {
        min-width: 0;
        min-height: 0;
        padding: 0;
        border: none;
        border-radius: 0;
        box-shadow: none;
        background: var(--cell);
        color: var(--ink);
        font-size: 26px;
        font-weight: 400;
    }
    .board .given { background: var(--raised); font-weight: 700; }
    .board .unit-peer { background: var(--peer); }
    .board .given.unit-peer { background: var(--given-peer); }
    .board .selected, .board .given.selected { background: var(--selected); color: var(--selected-ink); }
    .board .candidate { color: var(--candidate); font-size: 11px; font-weight: 400; }
    .board .selected .candidate { color: var(--selected-ink); }
    .board .entry-correct { color: var(--correct); font-weight: 700; }
    .board .selected .entry-correct { color: var(--selected-correct); }
    .board:focus .selected { outline: 2px solid var(--selected-ink); outline-offset: -3px; }
    .sudoku button.sudoku-key {
        color: var(--ink);
        background: var(--raised);
        border: 1px solid var(--line);
        border-radius: 4px;
        font-weight: 700;
    }
    .sudoku button.sudoku-key:hover { background: var(--key-hover); }
    .sudoku button.sudoku-key:active { background: var(--key-active); }
    .sudoku button.sudoku-key:disabled { color: var(--key-disabled-ink); background: var(--key-disabled); }
    .sudoku button.mode-key:checked { color: var(--mode-ink); background: var(--mode); }
    .sudoku button.mode-key:focus-visible { outline-color: var(--mode-focus); }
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


def _dark_mode_control() -> Gtk.Box:
    label = "Dark mode"
    control = Gtk.Box(spacing=10, margin_top=4)
    control.append(Gtk.Label(label=label, xalign=0, hexpand=True, accessible_role=Gtk.AccessibleRole.PRESENTATION))
    switch = Gtk.Switch(action_name="app.dark-mode", valign=Gtk.Align.CENTER)
    switch.update_property([Gtk.AccessibleProperty.LABEL], [label])
    control.append(switch)
    return control


def _confirm(parent: Gtk.Window, message: str, detail: str, action: str, confirmed: Callable[[], None]) -> None:
    def finish(dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
        if dialog.choose_finish(result) == 1:
            confirmed()

    dialog = Gtk.AlertDialog(
        message=message, detail=detail, buttons=["Cancel", action],
        cancel_button=0, default_button=0, modal=True,
    )
    dialog.choose(parent, None, finish)


_DIGIT_LABELS = ("", *(str(digit) for digit in range(1, 10)))
_INCORRECT_SLASH_COLOR = Gdk.RGBA()
_INCORRECT_SLASH_COLOR.parse("#e3243d")
_INCORRECT_SLASH_STROKE = Gsk.Stroke.new(1.5)
_CHECK_MESSAGES = {
    CheckResult.NO_ENTRIES: "No entries to check.",
    CheckResult.ALL_CORRECT: "All entries are correct so far.",
    CheckResult.INCORRECT_ENTRIES: "Some entries are incorrect.",
}
_HINT_MESSAGES = {
    HintUnavailable.NO_STEP: "No hint is available.",
    HintUnavailable.WRONG_ENTRIES: "Try Check before asking for a hint.",
    None: "Could not find a hint. Try again.",
}
_HINT_PENDING = "Finding a hint…"


def _status_stack(*messages: str) -> Gtk.Stack:
    stack = Gtk.Stack(hhomogeneous=True, vhomogeneous=True)
    stack.add_named(Gtk.Box(), "")
    for message in messages:
        stack.add_named(Gtk.Label(
            label=message, xalign=0, valign=Gtk.Align.START,
            wrap=True, max_width_chars=22, accessible_role=Gtk.AccessibleRole.STATUS,
        ), message)
    return stack


class _Cell(Gtk.Button):
    def __init__(self, cell: int, given: bool):
        super().__init__(focusable=False)
        self.add_css_class("cell")
        row, column = divmod(cell, 9)
        self._position = f"Row {row + 1}, column {column + 1}"
        self._given = given
        self._shown_digit = -1
        self._shown_candidates = 0
        self._shown_correctness = None
        self._digit = Gtk.Label()
        if given:
            self.add_css_class("given")
            self.set_child(self._digit)
        else:
            self._faces = Gtk.Stack()
            self._notes = _grid(0)
            self._slots = tuple(Gtk.Label(css_classes=["candidate"]) for _ in range(9))
            for index, slot in enumerate(self._slots):
                r, c = divmod(index, 3)
                self._notes.attach(slot, c, r, 1, 1)
            self._faces.add_child(self._notes)
            self._faces.add_child(self._digit)
            self.set_child(self._faces)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        Gtk.Button.do_snapshot(self, snapshot)
        if self._shown_correctness is False:
            slash = Gsk.PathBuilder.new()
            slash.move_to(1, self.get_height() - 1)
            slash.line_to(self.get_width() - 1, 1)
            snapshot.append_stroke(slash.to_path(), _INCORRECT_SLASH_STROKE, _INCORRECT_SLASH_COLOR)

    def display(self, digit: int, candidates: int, correct: bool | None) -> None:
        if (
            digit == self._shown_digit and candidates == self._shown_candidates
            and correct is self._shown_correctness
        ):
            return
        if digit != self._shown_digit:
            self._digit.set_label(_DIGIT_LABELS[digit])
            if not self._given:
                self._faces.set_visible_child(self._digit if digit else self._notes)
            self._shown_digit = digit
        changed = candidates ^ self._shown_candidates
        while changed:
            bit = changed & -changed
            number = bit.bit_length()
            self._slots[number - 1].set_label(_DIGIT_LABELS[number] if candidates & bit else "")
            changed ^= bit
        self._shown_candidates = candidates
        if correct is not self._shown_correctness:
            if self._shown_correctness is True:
                self._digit.remove_css_class("entry-correct")
            if correct is True:
                self._digit.add_css_class("entry-correct")
            if correct is False or self._shown_correctness is False:
                self.queue_draw()
            self._shown_correctness = correct
        if digit:
            value = f"given {digit}" if self._given else str(digit)
            if correct is not None:
                value += ", correct" if correct else ", incorrect"
        elif candidates:
            numbers = ", ".join(_DIGIT_LABELS[i + 1] for i in range(9) if candidates & (1 << i))
            value = f"candidates {numbers}"
        else:
            value = "empty"
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"{self._position}, {value}"])


class _PlayView(Gtk.Frame):
    def __init__(self, game: Game, engine: Engine, show_home: Callable[[], None],
                 save_game: Callable[[], None], queue_focus_scroll: Callable[[], None]):
        super().__init__(css_classes=["play-surface"])
        layout = Gtk.Box(
            spacing=22, margin_top=18, margin_bottom=18, margin_start=18, margin_end=18,
        )
        self.set_child(layout)
        self._game = game
        self._engine = engine
        self._hint_request: Event | None = None
        self._save_game = save_game
        self._queue_focus_scroll = queue_focus_scroll
        self._board = _grid(4, focusable=True, accessible_role=Gtk.AccessibleRole.GROUP)
        self._board.add_css_class("board")
        self._board.update_property([Gtk.AccessibleProperty.LABEL], ["Sudoku board"])
        boxes = tuple(_grid(1) for _ in range(9))
        for index, box in enumerate(boxes):
            row, column = divmod(index, 3)
            self._board.attach(box, column, row, 1, 1)
        self._cells = []
        for cell in range(81):
            row, column = divmod(cell, 9)
            button = _Cell(cell, game.is_given(cell))
            button.connect("clicked", self._pick_cell, cell)
            self._cells.append(button)
            self._show_cell(cell)
            boxes[row // 3 * 3 + column // 3].attach(button, column % 3, row % 3, 1, 1)
        self._highlight_position(game.selected, True)
        frame = Gtk.AspectFrame(obey_child=False, yalign=0, hexpand=True)
        frame.set_child(self._board)
        layout.append(frame)

        self._controls = controls = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.START,
        )
        title = Gtk.Label(label=game.puzzle.difficulty, xalign=0)
        title.add_css_class("tier-title")
        controls.append(title)
        self._panel = Gtk.Stack(vhomogeneous=False)
        self._edit_controls = edit_controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._panel.add_child(edit_controls)
        controls.append(self._panel)
        modes = Gtk.Box(homogeneous=True, css_classes=["linked"])
        self._modes = tuple(
            Gtk.ToggleButton(label=label, focus_on_click=False, css_classes=["sudoku-key", "mode-key"])
            for label in ("Normal", "Candidate")
        )
        self._modes[1].set_group(self._modes[0])
        self._modes[game.candidate_mode].set_active(True)
        for candidate, mode in enumerate(self._modes):
            mode.connect("toggled", self._set_mode, bool(candidate))
            modes.append(mode)
        edit_controls.append(modes)
        keypad = _grid(8)
        for digit in range(1, 10):
            key = _button(str(digit), focus_on_click=False)
            key.add_css_class("digit-key")
            key.connect("clicked", lambda _, number=digit: self._enter(number))
            row, column = divmod(digit - 1, 3)
            keypad.attach(key, column, row, 1, 1)
        edit_controls.append(keypad)
        edits = _grid(8)
        clear = _button("Clear", focus_on_click=False)
        clear.connect("clicked", lambda _: self._clear())
        self._undo_button = _button("Undo", focus_on_click=False)
        self._undo_button.set_sensitive(game.can_undo)
        self._undo_button.connect("clicked", lambda _: self._undo())
        edits.attach(clear, 0, 0, 1, 1)
        edits.attach(self._undo_button, 1, 0, 1, 1)
        edit_controls.append(edits)
        auto = Gtk.CheckButton(label="Auto Candidate", active=game.auto_candidates, focus_on_click=False)
        auto.connect("toggled", self._set_auto)
        edit_controls.append(auto)
        self._hint_help = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        help_actions = _grid(8)
        check = _button("Check", focus_on_click=False)
        check.connect("clicked", self._check)
        help_actions.attach(check, 0, 0, 1, 1)
        self._hint_button = _button("Hint")
        self._hint_button.connect("clicked", self._request_hint)
        help_actions.attach(self._hint_button, 1, 0, 1, 1)
        self._hint_help.append(help_actions)
        self._check_status = _status_stack(*_CHECK_MESSAGES.values())
        self._hint_status = _status_stack(_HINT_PENDING, *_HINT_MESSAGES.values())
        feedback = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        feedback.append(self._check_status)
        feedback.append(self._hint_status)
        self._hint_help.append(feedback)
        edit_controls.append(self._hint_help)
        self._solved_panel = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.START,
        )
        self._solved_panel.append(Gtk.Label(
            label="Puzzle solved", xalign=0, accessible_role=Gtk.AccessibleRole.STATUS,
        ))
        actions = _grid(8)
        self._home_button = _button("Home", focus_on_click=False)
        self._home_button.connect("clicked", lambda _: show_home())
        actions.attach(self._home_button, 0, 0, 1, 1)
        reset = _button("Reset", focus_on_click=False)
        reset.connect("clicked", self._request_reset)
        actions.attach(reset, 1, 0, 1, 1)
        controls.append(actions)
        controls.append(_dark_mode_control())
        self._panel.add_child(self._solved_panel)
        if game.solved:
            self._panel.set_visible_child(self._solved_panel)
        self._update_check_status()
        layout.append(controls)

        keyboard = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keyboard.connect("key-pressed", self._on_key)
        self.add_controller(keyboard)

    def do_size_allocate(self, width: int, height: int, baseline: int) -> None:
        row = self.get_child()
        _, controls_width, _, _ = self._controls.measure(Gtk.Orientation.HORIZONTAL, -1)
        allocation = Gdk.Rectangle()
        allocation.width = min(width, height + controls_width + row.get_spacing())
        allocation.height = height
        allocation.x = (width - allocation.width) // 2
        row.size_allocate(allocation, baseline)

    def do_unroot(self) -> None:
        self.cancel_hint()
        Gtk.Frame.do_unroot(self)

    def focus_board(self) -> None:
        self._board.grab_focus()

    def scroll_target(self, focus: Gtk.Widget) -> Gtk.Widget:
        if focus is self._board:
            return self._cells[self._game.selected]
        if focus is self._hint_button and self._hint_status.get_visible_child_name():
            return self._hint_help
        if focus is self._home_button and self._game.solved:
            return self._controls
        return focus

    def _show_cell(self, cell: int) -> None:
        game = self._game
        self._cells[cell].display(game.digit(cell), game.candidate_mask(cell), game.entry_correctness(cell))

    def _highlight_position(self, selected: int, enabled: bool) -> None:
        style = Gtk.Widget.add_css_class if enabled else Gtk.Widget.remove_css_class
        style(self._cells[selected], "selected")
        for cell in PEERS[selected]:
            style(self._cells[cell], "unit-peer")

    def _show_selection(self, previous: int, *, save: bool = True, scroll: bool = True) -> None:
        selected = self._game.selected
        if selected != previous:
            self._highlight_position(previous, False)
            self._highlight_position(selected, True)
            if save and not self._game.solved:
                self._save_game()
        if scroll:
            self.get_ancestor(Gtk.Viewport).scroll_to(self._cells[selected], None)

    def _pick_cell(self, _button: Gtk.Button, cell: int) -> None:
        previous = self._game.selected
        self._game.select(cell)
        self._show_selection(previous)
        self.focus_board()

    def _set_mode(self, button: Gtk.ToggleButton, candidate: bool) -> None:
        if button.get_active() and self._game.candidate_mode != candidate:
            self._game.candidate_mode = candidate
            self._save_game()

    def _set_auto(self, button: Gtk.CheckButton) -> None:
        self.cancel_hint()
        self._game.auto_candidates = button.get_active()
        for cell in range(len(self._cells)):
            self._show_cell(cell)
        self._save_game()

    def _check(self, _button: Gtk.Button) -> None:
        self.cancel_hint()
        for cell in self._game.check():
            self._show_cell(cell)
        self._update_check_status()

    def _update_check_status(self) -> None:
        self._check_status.set_visible_child_name(_CHECK_MESSAGES.get(self._game.check_result, ""))

    def _set_hint_status(self, message: str) -> None:
        self._hint_status.set_visible_child_name(message)
        if message and self._hint_button.has_focus():
            self._queue_focus_scroll()

    def cancel_hint(self) -> None:
        if self._hint_request is not None:
            self._hint_request.set()
            self._hint_request = None
        if self._hint_status.get_visible_child_name():
            self._set_hint_status("")

    def _request_hint(self, _button: Gtk.Button) -> None:
        if self._hint_request is not None or self._game.solved:
            return
        board, exclusions = self._game.hint_snapshot()
        cancel = self._hint_request = Event()
        self._set_hint_status(_HINT_PENDING)
        Thread(
            target=self._find_hint, args=(self._game.puzzle, board, exclusions, cancel),
            name="sudoku-hint",
        ).start()

    def _find_hint(self, puzzle: Puzzle, board: str, exclusions: tuple[int, ...], cancel: Event) -> None:
        try:
            result = self._engine.hint(puzzle, board, exclusions=exclusions, cancel=cancel)
        except EngineError:
            result = None
        if not cancel.is_set():
            GLib.idle_add(self._finish_hint, cancel, result)

    def _finish_hint(self, cancel: Event, result: int | HintUnavailable | None) -> None:
        if cancel is not self._hint_request:
            return
        self._hint_request = None
        if not isinstance(result, int):
            self._set_hint_status(_HINT_MESSAGES[result])
            return
        self._set_hint_status("")
        previous = self._game.selected
        self._game.select(result)
        self._show_selection(previous, scroll=self._board.has_focus())
        if self._hint_button.has_focus():
            self.focus_board()

    def _board_changed(self, cells: Sequence[int]) -> None:
        if cells:
            self.cancel_hint()
            self._save_game()
            for cell in cells:
                self._show_cell(cell)
            self._undo_button.set_sensitive(self._game.can_undo)
            if self._game.solved:
                self._panel.set_visible_child(self._solved_panel)
                self._home_button.grab_focus()
            else:
                self._update_check_status()

    def _request_reset(self, _button: Gtk.Button) -> None:
        _confirm(
            self.get_root(), "Reset this puzzle?",
            "Your entries and candidate changes will be lost.", "Reset", self._reset,
        )

    def _reset(self) -> None:
        previous = self._game.selected
        self._game.reset()
        self._panel.set_visible_child(self._edit_controls)
        self._modes[0].set_active(True)
        self._board_changed(range(len(self._cells)))
        self.focus_board()
        self._show_selection(previous, save=False)

    def _enter(self, digit: int) -> None:
        self._board_changed(self._game.enter(digit))

    def _clear(self) -> None:
        self._board_changed(self._game.clear())

    def _undo(self) -> None:
        self._board_changed(self._game.undo())

    def _on_key(self, _controller, keyval, _keycode, state) -> bool:
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        if modifiers == Gdk.ModifierType.CONTROL_MASK and Gdk.keyval_to_lower(keyval) == Gdk.KEY_z:
            self._undo()
            return True
        if modifiers not in (0, Gdk.ModifierType.SHIFT_MASK) or not self._board.has_focus():
            return False
        if self._game.solved and keyval in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab, Gdk.KEY_ISO_Left_Tab):
            return False
        if modifiers and keyval in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab, Gdk.KEY_ISO_Left_Tab):
            return self._modes[0].grab_focus()
        digit = Gdk.keyval_to_unicode(keyval) - ord("0")
        if 1 <= digit <= 9:
            self._enter(digit)
        elif modifiers:
            return False
        elif keyval in _ARROWS:
            previous = self._game.selected
            self._game.move(*_ARROWS[keyval])
            self._show_selection(previous)
        elif keyval in (Gdk.KEY_BackSpace, Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            self._clear()
        elif keyval in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab):
            self._modes[not self._game.candidate_mode].set_active(True)
        else:
            return False
        return True


class _HomeView(Gtk.Box):
    def __init__(self, session: Session | None, refill: Refill | None,
                 show_game: Callable[[Game], None], pick_tier: Callable[[Difficulty], None]):
        super().__init__(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
            margin_top=24,
            margin_bottom=24,
            margin_start=24,
            margin_end=24,
        )
        self._session = session
        self._refill = refill
        self._pick_tier = pick_tier
        self._waiting: Difficulty | None = None
        self._ready: set[Difficulty] = set()
        self.append(Gtk.Picture(
            file=Gio.File.new_for_path(str(Path(__file__).with_name("sudoku.svg"))),
            can_shrink=False,
            halign=Gtk.Align.CENTER,
            accessible_role=Gtk.AccessibleRole.PRESENTATION,
        ))
        self.append(Gtk.Label(label="Sudoku", css_classes=["home-title"]))
        if session is not None and (game := session.active) is not None:
            game.clear_check()
            resume = _button("Resume")
            resume.connect("clicked", lambda _: show_game(game))
            self.append(resume)
        self._tier_buttons = {}
        for tier in Difficulty:
            button = _button(tier, sensitive=session is not None)
            button.connect("clicked", self._select_tier, tier)
            self.append(button)
            self._tier_buttons[tier] = button
        self._wait_status = Gtk.Label(
            wrap=True, max_width_chars=30, justify=Gtk.Justification.CENTER,
            accessible_role=Gtk.AccessibleRole.STATUS, visible=False,
        )
        self._cancel_button = _button("Cancel wait", visible=False)
        self._cancel_button.connect("clicked", self._cancel_wait)
        self.append(self._wait_status)
        self.append(self._cancel_button)
        self.append(_dark_mode_control())
        self.refresh()

    def refresh(self) -> None:
        if self._session is None:
            return
        for tier, button in self._tier_buttons.items():
            error = None
            if self._session.available(tier):
                self._ready.add(tier)
                label = tier
            else:
                self._ready.discard(tier)
                error = self._refill.failure(tier)
                label = f"Retry {tier}" if error is not None else f"{tier} (preparing…)"
            if button.get_label() != label:
                button.set_label(label)
                button.set_tooltip_text(error)
        if (tier := self._waiting) is not None:
            if tier in self._ready:
                self._end_wait(f"{tier} is ready. Select it to start.")
            elif self._refill.failure(tier) is not None:
                self._end_wait(f"{tier} isn’t ready. You can retry.")

    def _select_tier(self, _button: Gtk.Button, tier: Difficulty) -> None:
        if tier in self._ready:
            self._pick_tier(tier)
        else:
            self._waiting = tier
            self._wait_status.set_label(f"Preparing a {tier} puzzle.")
            self._wait_status.set_visible(True)
            self._cancel_button.set_visible(True)
            self._refill.request(tier)
            self.refresh()

    def _cancel_wait(self, _button: Gtk.Button) -> None:
        self._refill.cancel_request()
        self._end_wait("")

    def _end_wait(self, message: str) -> None:
        if self._cancel_button.has_focus():
            self._tier_buttons[self._waiting].grab_focus()
        self._waiting = None
        self._cancel_button.set_visible(False)
        self._wait_status.set_label(message)
        self._wait_status.set_visible(bool(message))


def _schedule_refill_retry(callback: Callable[[], None]) -> Callable[[], object]:
    source = GLib.timeout_add(1_000, callback)
    return lambda: GLib.source_remove(source)


class _SudokuWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application, open_session: Callable[[], Session]):
        super().__init__(application=application, title="Sudoku")
        self._open_session = open_session
        self._engine = Engine()
        self._session: Session | None = None
        self._refill: Refill | None = None
        self._writes = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sudoku-save")
        self._save_lock = Lock()
        self._pending_save: Save | None = None
        self._saving: Future | None = None
        self._starting = False
        self._closing = False
        self._stopped = False
        self.connect("close-request", self._close_requested)
        self.set_default_size(790, 590)
        self.set_titlebar(Gtk.HeaderBar(title_widget=Gtk.Box()))
        self.add_css_class("sudoku")
        self._scroller = Gtk.ScrolledWindow(overlay_scrolling=False, vexpand=True)
        self._viewport = Gtk.Viewport(scroll_to_focus=False)
        self._scroller.set_child(self._viewport)
        self._focus_layout_handler = 0
        self.connect("notify::focus-widget", self._queue_focus_scroll)
        self._storage_status = Gtk.Label(
            wrap=True, xalign=0, hexpand=True, accessible_role=Gtk.AccessibleRole.STATUS,
        )
        self._storage_retry = _button("Retry", valign=Gtk.Align.CENTER)
        self._storage_retry.connect("clicked", self._retry_storage)
        self._storage_notice = Gtk.Box(
            spacing=10, margin_top=8, margin_bottom=8, margin_start=12, margin_end=12,
        )
        self._storage_notice.append(self._storage_status)
        self._storage_notice.append(self._storage_retry)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self._scroller)
        content.append(self._storage_notice)
        self.set_child(content)
        self._load_session()

    def _load_session(self) -> None:
        try:
            self._session = self._open_session()
        except StorageError as exc:
            self._show_storage_notice("Could not load Sudoku state. Check the state file and try again.",
                                      str(exc), "Retry loading")
        else:
            self._storage_notice.set_visible(False)
            self._refill = Refill(self._session, self._engine, GLib.idle_add, self._refresh_home,
                                  _schedule_refill_retry)
            self._refill.maintain()
        self._show_home()

    def _close_requested(self, _window: Gtk.Window) -> bool:
        if self._saving is not None or self._starting:
            self._closing = True
            view = self._viewport.get_child()
            if isinstance(view, _PlayView):
                view.cancel_hint()
            self.get_child().set_sensitive(False)
            return True
        self.stop_workers()
        return False

    def stop_workers(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        view = self._viewport.get_child()
        if isinstance(view, _PlayView):
            view.cancel_hint()
        if self._refill is not None:
            self._refill.close()
        self._writes.shutdown()

    def _retry_storage(self, _button: Gtk.Button) -> None:
        if self._session is None:
            self._load_session()
        elif (game := self._session.current) is not None:
            self._save_game(game)

    def _show_storage_notice(self, message: str, detail: str, action: str) -> None:
        self._storage_status.set_label(message)
        self._storage_status.set_tooltip_text(detail)
        self._storage_retry.set_label(action)
        self._storage_notice.set_visible(True)

    def _save_game(self, game: Game) -> None:
        if self._starting or self._stopped or game is not self._session.current:
            return
        snapshot = Save.capture(game)
        with self._save_lock:
            scheduled = self._pending_save is not None
            self._pending_save = snapshot
        if not scheduled:
            self._saving = self._writes.submit(self._write_pending_save)
            self._saving.add_done_callback(lambda future: GLib.idle_add(self._finish_save, future))

    def _write_pending_save(self) -> None:
        with self._save_lock:
            snapshot, self._pending_save = self._pending_save, None
        self._session.save(snapshot)

    def _finish_save(self, future: Future) -> None:
        if self._stopped or future is not self._saving:
            return
        self._saving = None
        try:
            future.result()
        except StorageError as exc:
            self._show_storage_notice("Could not save your latest changes. Retry before closing Sudoku.",
                                      str(exc), "Retry save")
            if not self._starting:
                self._finish_close(False)
        else:
            self._storage_notice.set_visible(False)
            if not self._starting:
                self._finish_close(True)

    def _finish_close(self, success: bool) -> None:
        if self._closing:
            self._closing = False
            if success:
                self.close()
            else:
                self.get_child().set_sensitive(True)

    def _queue_focus_scroll(self, *_signal_args) -> None:
        clock = self.get_frame_clock()
        if clock is not None and not self._focus_layout_handler:
            self._focus_layout_handler = clock.connect_after("layout", self._scroll_to_focus)
            clock.request_phase(Gdk.FrameClockPhase.LAYOUT)

    def _scroll_to_focus(self, clock: Gdk.FrameClock) -> None:
        clock.disconnect(self._focus_layout_handler)
        self._focus_layout_handler = 0
        focus = self.get_focus()
        if focus is not None and focus.is_ancestor(self._viewport):
            view = self._viewport.get_child()
            target = view.scroll_target(focus) if isinstance(view, _PlayView) else focus
            self._viewport.scroll_to(target, None)

    def _show_home(self) -> None:
        self._viewport.set_child(_HomeView(self._session, self._refill, self._show_game, self._pick_tier))

    def _refresh_home(self) -> None:
        view = self._viewport.get_child()
        if isinstance(view, _HomeView):
            view.refresh()

    def _pick_tier(self, tier: Difficulty) -> None:
        if self._session.active is None:
            self._start(tier)
            return
        _confirm(
            self, f"Start a new {tier} puzzle?", "This will replace your unfinished puzzle.",
            "Start new puzzle", lambda: self._start(tier, replace=True),
        )

    def _start(self, tier: Difficulty, *, replace: bool = False) -> None:
        if self._starting or self._closing:
            return
        self._starting = True
        self.get_child().set_sensitive(False)
        future = self._writes.submit(self._session.start, tier, replace=replace)
        future.add_done_callback(lambda done: GLib.idle_add(self._finish_start, done))

    def _finish_start(self, future: Future) -> None:
        if self._stopped:
            return
        self._starting = False
        self.get_child().set_sensitive(True)
        try:
            game = future.result()
        except StorageError as exc:
            Gtk.AlertDialog(
                message="Could not start the puzzle.",
                detail=f"Your saved game and puzzle supply were not changed. Try again.\n\n{exc}",
                modal=True,
            ).show(self)
            self._finish_close(False)
            return
        if game is not None:
            self._saving = None
            self._storage_notice.set_visible(False)
            self._show_game(game)
            self._refill.maintain()
        else:
            self._refresh_home()
        self._finish_close(True)

    def _show_game(self, game: Game) -> None:
        if self._starting or game is not self._session.current:
            return
        self._refill.cancel_request()
        view = _PlayView(game, self._engine, self._show_home, lambda: self._save_game(game),
                         self._queue_focus_scroll)
        self._viewport.set_child(view)
        view.focus_board()


class SudokuApplication(Gtk.Application):
    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        self._window: _SudokuWindow | None = None
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", self._request_quit)
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self._puzzles = load_pack()
        self._style = Gtk.CssProvider()
        self._appearance_path = state_path().with_name("appearance")
        try:
            dark = self._appearance_path.read_bytes().strip() == b"dark"
        except FileNotFoundError:
            dark = False
        except OSError as exc:
            _LOG.warning("Could not read appearance preference: %s", exc)
            dark = False
        self._apply_color_scheme(dark)
        self._style.load_from_string(_STYLE)
        appearance = Gio.SimpleAction.new_stateful("dark-mode", None, GLib.Variant.new_boolean(dark))
        appearance.connect("change-state", self._change_dark_mode)
        self.add_action(appearance)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self._style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _apply_color_scheme(self, dark: bool) -> None:
        scheme = Gtk.InterfaceColorScheme.DARK if dark else Gtk.InterfaceColorScheme.LIGHT
        Gtk.Settings.get_default().set_property("gtk-interface-color-scheme", scheme)
        self._style.set_property("prefers-color-scheme", scheme)

    def _change_dark_mode(self, action: Gio.SimpleAction, state: GLib.Variant) -> None:
        dark = state.get_boolean()
        self._apply_color_scheme(dark)
        action.set_state(state)
        try:
            self._appearance_path.parent.mkdir(parents=True, exist_ok=True)
            GLib.file_set_contents(str(self._appearance_path), b"dark\n" if dark else b"light\n")
        except (OSError, GLib.Error) as exc:
            _LOG.warning("Could not save appearance preference: %s", exc)

    def _request_quit(self, *_args) -> None:
        if self._window is not None:
            self._window.close()

    def do_activate(self) -> None:
        window = self.get_active_window()
        if window is None:
            window = self._window = _SudokuWindow(self, lambda: Session(state_path(), self._puzzles))
        window.present()

    def do_shutdown(self) -> None:
        if self._window is not None:
            self._window.stop_workers()
        Gtk.StyleContext.remove_provider_for_display(Gdk.Display.get_default(), self._style)
        Gtk.Application.do_shutdown(self)


def main() -> int:
    return SudokuApplication(application_id=APP_ID).run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
