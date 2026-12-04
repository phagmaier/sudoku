# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T008
- Last done: T007 (`b21b088a74`)
- Last review: `ca7b92d386`
- For T008, refresh Home's availability from committed refills. `Session` caches available tiers; keep consumption and activation together in `Session.start`.

## M2 — Resume, refill, and get a hint

- [ ] T008 — Refill each difficulty while the app is open
  - Spec: Difficulty and puzzle supply, Home and resume · Depends on: T007
  - Files: `src/sudoku/engine.py`, `src/sudoku/storage.py`, `src/sudoku/`, `tests/`
  - Change: Fill bounded queues off the GTK main loop, validate results before insert, prioritize requested empty tiers without starving others, and expose preparing and retry states without auto-start. Shut down and reap outstanding work on exit.
  - Starting limits and observed worker behavior: [launch pack refill notes](../src/sudoku/puzzles/README.md#refill-starting-bounds-t008).
  - Done when: A runtime-generated puzzle appears in its correct tier without blocking input. An exhausted tier leaves active play and the other tiers usable. Cancel or a late result does not replace the active game or consume a new puzzle. Timeout and retry recover, and closing the app leaves no worker process behind.

- [ ] T009 — Point to a cell without giving away the move
  - Spec: Playing a puzzle → Hints
  - Files: `src/sudoku/engine.py`, `src/sudoku/`, `tests/`
  - Change: Analyze the current board with the pinned engine. Select a useful placement or elimination cell without using unchecked player notes as premises. Discard stale async results when the analyzed board no longer applies.
  - Done when: Placement and elimination hints select the intended cell without mutating play or revealing a digit. Auto Candidate doesn't hint at an already excluded digit. No-step and wrong-entry requests give the specified messages without live correction; stale results don't move the selection.

- [ ] M2-review — Verify the packaged app end to end
  - Range: After M1-review through T009.
  - Verify: Use the review-changes skill. Run the spec's resume, exhausted-tier, timeout, and hint flows against the packaged app and exercise the installer-facing desktop entry on Hyprland. Check coverage against the spec, fix small findings, and add tasks for larger ones.
