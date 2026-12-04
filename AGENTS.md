# Sudoku

An offline classic Sudoku desktop app for NixOS/Hyprland. Behavior and acceptance criteria are in [docs/SPEC.md](docs/SPEC.md); start implementation from [docs/TASKS.md](docs/TASKS.md).

## Stack and commands

- Use Python, GTK 4 via PyGObject, and a pinned Nix flake. Keep board rules and tests independent of GTK. See the [stack decision](docs/adr/0001-native-gtk-and-puzzle-engine.md) for the external engine and packaging constraints.
- Build with `nix build .`, which re-rates the packaged launch pack without a display. Run with `nix run .`. Use `nix flake check` to validate the desktop entry and reproduce the launch pack.
- For pre-commit checks that need untracked source files, use `nix build path:.` and `nix flake check path:.` only in a checkout without local secrets or unrelated data.
- Run tests with `nix develop -c env -u DISPLAY -u WAYLAND_DISPLAY PYTHONPATH=src python -m unittest discover`; use a specific test module to focus the run.
- Run the GTK refill and hint flows on Wayland: `nix develop -c env GDK_BACKEND=wayland PYTHONPATH=src python -m unittest tests.test_refill_gtk tests.test_hint_gtk`.
- Launch the built desktop entry with `nix develop -c env GDK_BACKEND=wayland gio launch "$PWD/result/share/applications/io.github.phagmaier.Sudoku.desktop"`.
- Quit Sudoku before launching a rebuilt package or changing its test environment. For save/relaunch checks, reuse one temporary `XDG_STATE_HOME` across test launches.
- For scripted Wayland checks, use a spare Hyprland workspace and `nix shell --inputs-from . nixpkgs#grim nixpkgs#wtype nixpkgs#wlrctl` for capture and input.
- For scripted input, wait for the expected UI state before capturing. For read-only save checks, allow a bounded SQLite busy timeout (`sqlite3 -cmd '.timeout 3000' -readonly`).

## Invariants and verification

- Every admitted grid has one independently verified solution. Givens are immutable, and candidates never count as entries.
- Keep manual notes, automatic exclusions, and derived legality distinct. A player's marks are not evidence for a hint.
- Puzzle activation and consumption must agree on disk; canceling or failing to start a game must not consume it. Never run generation on the GTK main loop.
- For UI changes, check the packaged app on Hyprland against [the reference image](sudoku.png). In a narrow tile, use Shift+Tab to leave the board and Tab through the side controls; each focused control should be visible. Use arrows to reveal a clipped cell and ensure it stays visible when focus returns to the board. After viewport changes, solve in a short window and check that both Home and Reset are visible.

## Gotchas

- On Lua-configured Hyprland, switch workspaces with `hyprctl dispatch 'hl.dsp.focus({workspace="name:sudoku-qa"})'`. If the instance is not in the environment, select it with `hyprctl -i` from `hyprctl instances -j`.
- For packaged worker fixtures, run `nix develop -c env GDK_BACKEND=wayland SUDOKU_HODOKU=/path/to/fixture XDG_STATE_HOME=/path/to/temp-state ./result/bin/.sudoku-wrapped`. The public `bin/sudoku` wrapper overrides `SUDOKU_HODOKU`.
