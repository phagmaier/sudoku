import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk


APP_ID = "io.github.phagmaier.Sudoku"


def _home() -> Gtk.Box:
    home = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL,
        spacing=16,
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
    return home


class SudokuApplication(Gtk.Application):
    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])

    def do_activate(self) -> None:
        window = self.get_active_window()
        if window is None:
            window = Gtk.ApplicationWindow(application=self, title="Sudoku")
            window.set_default_size(540, 420)
            window.set_titlebar(Gtk.HeaderBar(title_widget=Gtk.Box()))
            window.add_css_class("sudoku")
            style = Gtk.CssProvider()
            style.load_from_string("""
                window.sudoku { background-color: #fdfdfd; color: #151515; }
                .home-title { font-size: 32px; font-weight: 700; }
            """)
            Gtk.StyleContext.add_provider_for_display(
                window.get_display(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            window.set_child(_home())
        window.present()


def main() -> int:
    return SudokuApplication(application_id=APP_ID).run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
