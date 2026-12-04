# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T017
- Last done: T016 (`50a44de283`)
- Last review: `b044187350`
- Practice: The player found normal play responsive. The Check feedback no longer resizes the board or moves the controls (`0f4afbcaee`).

## M4 — Responsive play

- [ ] T016b — Eliminate the remaining presentation tail
  - Spec: Responsiveness; Verification. Depends on: T016.
  - Deferred: The formal timing target remains unmet, but it does not block board polish. To pursue it, the reporter must open a [Bugs – Renderer discussion](https://github.com/hyprwm/Hyprland/discussions/categories/bugs-renderer) in their own words or supply a maintained scheduler revision to test. The [filing notes](research/hyprland-cold-presentation-report.md) have the reproducer, trace attachments, and candidate check.
  - Next action: Record the upstream discussion link once filed. When there is a candidate, test it on physical DRM with one cold cycle before running the acceptance cohorts. Do not change the app or relax the timing criteria to work around the compositor wait.
  - Done when: the same packaged Wayland/Vulkan build, 60 Hz output, tile, disk-backed state, input sequence, and normal ready signal meet the 95% target at default compositor settings in one 20-cycle idle run and two fresh seven-cycle refill runs, with no warm-up. Require refill active at each measured input in the refill cohort; report drained samples separately. Verify the accepted-enqueue click, held arrows, rapid edits, and Resume against the fix.

- [ ] M4-review — Review responsiveness and regression risk
  - Status: Deferred with T016b.
  - Range: Last review through HEAD. Check that the timing compares equivalent builds and that the fix preserves gameplay, save behavior, and worker isolation. Retain the measurement recipe and result for M5.

## M5 — Board clarity and visual polish

- [ ] T017 — Make rows, columns, and matching digits easy to scan
  - Spec: Playing a puzzle → Board and input; Visual direction; Verification.
  - Files: `src/sudoku/app.py`, `tests/`.
  - Change: Separate selection, row/column, and matching-digit cues. A filled selection matches givens and entries anywhere, regardless of correctness; an empty selection shades only its row and column beyond the selected cell.
  - Done when: packaged Wayland play shows the requested cues for mouse and keyboard navigation, with no candidate matches or box-only shading. Verify entry, replacement, clear, Undo, Hint selection, Reset, and Resume; Check colors and focus remain visible when cues overlap.

- [ ] T018 — Polish the Play and Home screens
  - Spec: Visual direction; Verification. Depends on: T017 for the final board cues.
  - Files: `src/sudoku/app.py`, `sudoku.png` (original layout reference).
  - Change: Use a coherent type scale, spacing, alignment, and control hierarchy. Refine grid line weights, digits, and candidate legibility. Carry the same visual language from Play to Home without adding features or animation.
  - Done when: before/after captures of the packaged app show Home and Play in normal and narrow Hyprland tiles. The board stays square, the keypad and actions are visually grouped, and Check, highlights, focus, and disabled states read clearly. Tab through the side controls and solve in a short window to verify Home and Reset remain reachable.

- [ ] M5-review — Review the packaged build before sign-off
  - Range: Last review through HEAD. Repeat M4's timing sequence with the new styling and highlights, check the visual and keyboard flows together, then provide the packaged launcher command and an isolated-state practice checklist for the player. Record any issues from practice as tasks; sign-off is the player's decision.
