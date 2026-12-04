# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T009
- Last done: T008 (`0ba3c6e74c`)
- Last review: `ca7b92d386`
- For T009, reuse `Engine` subprocess cancellation and the `GLib.idle_add` pattern from refill.

## M2 — Resume, refill, and get a hint

- [ ] T009 — Point to a cell without giving away the move
  - Spec: Playing a puzzle → Hints
  - Files: `src/sudoku/engine.py`, `src/sudoku/`, `tests/`
  - Change: Analyze the current board with the pinned engine. Select a useful placement or elimination cell without using unchecked player notes as premises. Discard stale async results when the analyzed board no longer applies.
  - Done when: Placement and elimination hints select the intended cell without mutating play or revealing a digit. Auto Candidate doesn't hint at an already excluded digit. No-step and wrong-entry requests give the specified messages without live correction; stale results don't move the selection.

- [ ] M2-review — Verify the packaged app end to end
  - Range: After M1-review through T009.
  - Verify: Use the review-changes skill. Run the spec's resume, exhausted-tier, timeout, and hint flows against the packaged app and exercise the installer-facing desktop entry on Hyprland. Check coverage against the spec, fix small findings, and add tasks for larger ones.
