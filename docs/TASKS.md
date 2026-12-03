# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T001
- Last done: none
- Last review: none
- Notes for the next session: No app code exists yet. Both milestones are fully detailed because the scope is small; verify the external engine early rather than speculating about a solver rewrite.

## Checked, don't redo

- The board reference is approved; no visual alternatives are needed.
- GTK has a native Wayland backend, and HoDoKu documents difficulty-based generation and logic paths. Those are documentation checks, not proof that the packaged app or headless worker runs.

## M1 — Play a complete game from the launch pack

- [ ] T001 — Launch the native app from Nix
  - Spec: Delivery decision, Visual direction
  - Files: `flake.nix`, `flake.lock`, `pyproject.toml`, `src/sudoku/`, `AGENTS.md`
  - Change: Package the GTK Home window, dev shell, command checks, and desktop entry. Set up a focused Python test command. Establish a git baseline if there is still no repository.
  - Done when: `nix build .` and `nix flake check` pass; `GDK_BACKEND=wayland nix run .` opens Home on Hyprland; the installed desktop entry starts the same app; working commands are recorded in `AGENTS.md`.

- [ ] T002 — Produce the rated first-play pack
  - Spec: Difficulty and puzzle supply, Delivery decision · Depends on: T001
  - Files: `flake.nix`, `src/sudoku/engine.py`, `src/sudoku/puzzles/`, `tests/`
  - Change: Pin and package HoDoKu with a Nix JRE; characterize headless generation and rating for each tier, including process exit and parsing. Add a reproducible pack-building command over an engine adapter, independent uniqueness validation, and the fixed profile. Capture parameters and starting batch bounds from small per-tier samples.
  - Done when: The packaged engine validates or rejects sample grids without a display. The pack has at least three distinct, uniquely solvable grids per tier with complete non-brute-force paths and reproducible ratings. Invalid, ambiguous, and mismatched ratings are rejected; record the observed refill constraints for T008.

- [ ] T003 — Start a puzzle and play digits
  - Spec: Home and resume, Playing a puzzle → Board and input, Visual direction · Depends on: T002
  - Files: `src/sudoku/`, `tests/`
  - Change: Open an actual puzzle from each difficulty on Home. Build a square board and side keypad; add selection, Normal entry, Clear, entry Undo, Home, and in-session Resume. Gate replacing an unfinished game and don't replay consumed seeds within the session.
  - Done when: Each tier opens a correctly labeled grid; mouse, number row, keypad, and arrows work; replacement and clearing undo correctly; givens are immutable. Returning Home or canceling replacement preserves the board. No unimplemented controls are shown.

- [ ] T004 — Edit candidates without losing eliminations
  - Spec: Playing a puzzle → Board and input, Manual notes and Auto Candidate, Visual direction · Depends on: T003
  - Files: `src/sudoku/`, `tests/`
  - Change: Add the mode switch and Tab shortcut, fixed candidate slots, candidate-aware Clear, two note layers, peer updates, and Undo of candidate edits and entry side effects.
  - Done when: Mode and Auto switches preserve the intended state; filling hides candidates; automatic exclusions survive temporary illegality; clearing a digit restores legal automatic candidates without recreating manual notes. Ctrl+Z restores notes lost by an undone move. Side controls are reachable by keyboard.

- [ ] T005 — Verify entries and recognize a solved board
  - Spec: Playing a puzzle → Check, reset, and completion, Visual direction · Depends on: T003
  - Files: `src/sudoku/`, `tests/`
  - Change: Add on-request Check and a separate completion transition.
  - Done when: Check distinguishes no entries, all correct so far, and mixed entries; checked player entries have the appropriate blue or red mark, but an edited entry loses its mark. A full wrong board gives no live correctness feedback; a correct board shows completion and no longer appears in Resume.

- [ ] T006 — Restart the current puzzle
  - Spec: Playing a puzzle → Check, reset, and completion · Depends on: T004, T005
  - Files: `src/sudoku/`, `tests/`
  - Change: Add the Reset action and confirmation on active and solved boards.
  - Done when: Cancel preserves the board; confirming retains the puzzle and Auto Candidate preference but clears play state and undo history. Reset on a solved puzzle makes it resumable again and does not consume a new puzzle.

- [ ] M1-review — Review the playable loop
  - Range: Initial planning baseline through T006.
  - Verify: Use the review-changes skill. Exercise a complete seeded game on Hyprland and check the board against the reference, including selection, colors, keyboard reachability, and a narrow tile. Check the engine validation and per-task test coverage; fix small findings and add tasks for larger ones.

## M2 — Resume, refill, and get a hint

- [ ] T007 — Resume an autosaved game after reopening
  - Spec: Home and resume, Difficulty and puzzle supply · Depends on: T006
  - Files: `src/sudoku/storage.py`, `src/sudoku/`, `tests/`
  - Change: Store local state in an XDG state directory. Use one transactional store for the unfinished board, available puzzles, and consumed givens; import seed grids without reissuing consumed ones. Connect subsequent moves, reset, and completion to autosave.
  - Done when: Relaunch restores the state specified for Resume, including Undo. Canceling or failing to commit a replacement preserves the saved game and the unconsumed puzzle. Corrupt or unwritable state is reported without overwriting it silently. A solved game does not reappear after relaunch.

- [ ] T008 — Refill each difficulty while the app is open
  - Spec: Difficulty and puzzle supply, Home and resume · Depends on: T002, T007
  - Files: `src/sudoku/engine.py`, `src/sudoku/storage.py`, `src/sudoku/`, `tests/`
  - Change: Fill bounded queues off the GTK main loop, validate results before insert, prioritize requested empty tiers without starving others, and expose preparing and retry states without auto-start. Shut down and reap outstanding work on exit.
  - Done when: A runtime-generated puzzle appears in its correct tier without blocking input. An exhausted tier leaves active play and the other tiers usable. Cancel or a late result does not replace the active game or consume a new puzzle. Timeout and retry recover, and closing the app leaves no worker process behind.

- [ ] T009 — Point to a cell without giving away the move
  - Spec: Playing a puzzle → Hints · Depends on: T002, T004, T005
  - Files: `src/sudoku/engine.py`, `src/sudoku/`, `tests/`
  - Change: Analyze the current board with the pinned engine. Select a useful placement or elimination cell without using unchecked player notes as premises. Discard stale async results when the analyzed board no longer applies.
  - Done when: Placement and elimination hints select the intended cell without mutating play or revealing a digit. Auto Candidate doesn't hint at an already excluded digit. No-step and wrong-entry requests give the specified messages without live correction; stale results don't move the selection.

- [ ] M2-review — Verify the packaged app end to end
  - Range: After M1-review through T009.
  - Verify: Use the review-changes skill. Run the spec's resume, exhausted-tier, timeout, and hint flows against the packaged app and exercise the installer-facing desktop entry on Hyprland. Check coverage against the spec, fix small findings, and add tasks for larger ones.
