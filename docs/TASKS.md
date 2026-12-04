# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T016b
- Last done: T016 (`50a44de283`)
- Last review: `b044187350`

## M4 — Responsive play

- [ ] T016b — Eliminate the remaining presentation tail
  - Spec: Responsiveness; Verification. Depends on: T016.
  - Status: Still open. The original 60 Hz packaged sequence met the target on 133/140 idle actions and 85/98 active-refill actions. Waiting one second reduced the tail but did not pass during refill. [T016b traces](research/wayland-input-latency.md#t016b-readiness-versus-presentation) bound buffer readiness and locate most of the cold post-commit time after it, without identifying a justified app fix.
  - Next action: A/B Hyprland's window-open and workspace-in animations separately on the unchanged package at the normal ready signal. Compare surface-ready → render and render → presentation. Keep SQLite durability, the renderer, and the acceptance endpoints unchanged.
  - Done when: the same packaged disk-backed sequence shows at least 95% of measured actions within two refreshes both idle and during refill. Confirm resulting changes preserve the accepted-enqueue click, held arrows, rapid edits, and Resume behavior.

- [ ] M4-review — Review responsiveness and regression risk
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
