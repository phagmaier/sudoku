# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T015
- Last done: T014 (`0ed1a8a6a4`)
- Last review: `b044187350`

## M4 — Responsive play

- [ ] T015 — Locate the delay in packaged Wayland play
  - Spec: Responsiveness; Verification.
  - Files: `src/sudoku/app.py`, `src/sudoku/game.py`, `src/sudoku/storage.py`, `AGENTS.md` (Wayland check commands).
  - Problem: In manual practice, the desktop app felt less responsive and smooth than the player's usual browser Sudoku. No timing or cause has been established.
  - Change: Use a disposable save and a repeatable short input sequence. Measure selection by click and arrow, digit and candidate changes, clear, and Undo with Auto Candidate on, idle and during refill. Briefly check held arrows and a narrow tile. Separate input handling, save/serialization, and rendering/presentation in the measurements; GTK callbacks that complete are not proof that the frame is visible. Synchronous saves and board updates are leads, not conclusions.
  - Done when: the task handoff contains the repeatable scenario, refresh rate, baseline median and p95 by action, and the measured bottleneck or the specific remaining uncertainty. Update T016 with the evidence and a scoped fix; split it only if the measurements show independent causes. If the build already meets the target and the delay is not reproduced, record what was ruled out and the smallest useful follow-up instead of guessing at a fix.

- [ ] T016 — Remove the measured delay from board input
  - Spec: Responsiveness; Home and resume; Verification. Depends on: T015.
  - Files: `src/sudoku/app.py`, `src/sudoku/refill.py`, `src/sudoku/storage.py`, and their focused tests.
  - Evidence: [Packaged Wayland baseline and recipe](research/wayland-input-latency.md). At 60 Hz, every measured action missed 33.33 ms. Main-thread SQLite commits dominate input saves; refill enqueue on the same thread also stalls dispatch. Serialization and board updates are not the first target.
  - Change: Move those durable writes off the GTK thread with ordered persistence and safe handoffs; keep Home/quit/Resume, failed-save retry, and atomic puzzle activation/consumption intact. Keep generation off-thread and GTK calls on-thread. Do not weaken SQLite durability to meet the timing target.
  - Done when: the same packaged disk-backed sequence shows improved feedback and meets the two-refresh target, idle and during refill. Also send a click during an accepted refill enqueue and verify the enqueue no longer blocks its dispatch. Held arrows and rapid edits do not lose or reorder input. Verify last-action Resume after Home and quit, failed-save retry, and puzzle activation/consumption consistency. If a presentation tail remains after removing the measured I/O stalls, measure its stage before changing rendering or layout.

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
