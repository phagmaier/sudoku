# Sudoku

An offline classic Sudoku desktop app for NixOS/Hyprland. Behavior and acceptance criteria are in [docs/SPEC.md](docs/SPEC.md); start implementation from [docs/TASKS.md](docs/TASKS.md).

## Stack and commands

- Use Python, GTK 4 via PyGObject, and a pinned Nix flake. Keep board rules and tests independent of GTK. See the [stack decision](docs/adr/0001-native-gtk-and-puzzle-engine.md) for the external engine and packaging constraints.
- Build with `nix build .`, run with `nix run .`, and use `nix flake check` to validate the desktop entry and reproduce and re-rate the launch pack without a display.
- For pre-commit checks that need untracked source files, use `nix build path:.` and `nix flake check path:.` only in a checkout without local secrets or unrelated data.
- Run tests with `nix develop -c env -u DISPLAY -u WAYLAND_DISPLAY PYTHONPATH=src python -m unittest discover`; use a specific test module to focus the run.
- Launch the built desktop entry with `nix develop -c env GDK_BACKEND=wayland gio launch "$PWD/result/share/applications/io.github.phagmaier.Sudoku.desktop"`.

## Invariants and verification

- Every admitted grid has one independently verified solution. Givens are immutable, and candidates never count as entries.
- Keep manual notes, automatic exclusions, and derived legality distinct. A player's marks are not evidence for a hint.
- Puzzle activation and consumption must agree on disk; canceling or failing to start a game must not consume it. Never run generation on the GTK main loop.
- For UI changes, launch the packaged app in a real Hyprland session with `GDK_BACKEND=wayland`. Check mouse and keyboard paths against [the reference image](sudoku.png). In a narrow tile, use Shift+Tab to leave the board and Tab through the side controls. Click a visible cell, then use the arrows to bring a clipped cell into view.
