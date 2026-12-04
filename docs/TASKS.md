# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T010
- Last done: M2-review (`acd8d67b19`)
- Last review: `acd8d67b19`

## M3 — Hint and generation hardening

- [ ] T010 — Prefer supported direct placements over eliminations
  - Spec: [Hints](SPEC.md#hints) · Files: `java/HodokuWorker.java`, `src/sudoku/engine.py`, `tests/test_engine.py`
  - Problem: the worker looks for singles but returns a visible elimination before considering placement-producing techniques later in the pinned profile.
  - Done when: a supported placement on the current grid wins over a coexisting elimination without first applying any invisible deductions; when no placement is available, useful eliminations still respect Auto Candidate exclusions. Keep the hint off the GTK thread and within the worker timeout.
  - Fixture: add r1c4=1, r2c1=1, r3c8=1, r8c6=3, and r9c6=1 to `ELIMINATION_BOARD`. The current worker returns r4c8. A forcing contradiction places 9 at r4c6: without 9, that cell must be 7, forcing both r4c1 and r4c3 to be 4. Use the pinned worker and retain a genuine elimination-only fixture.

- [ ] T011 — Recover background refills for tiers that still have puzzles
  - Spec: [Difficulty and puzzle supply](SPEC.md#difficulty-and-puzzle-supply) · Files: `src/sudoku/refill.py`, `src/sudoku/app.py`, `tests/test_refill.py`
  - Problem: when a restock attempt fails while a tier still has ready puzzles, the failure disables further restocking but Home shows no Retry for that tier.
  - Done when: a partially stocked tier remains playable and automatically retries after a delay. Other tiers can refill during the delay, an empty failing tier still offers Retry, and shutdown cancels pending work. Verify failure then successful restock without consuming the remaining puzzles.

- [ ] T012 — Reap worker descendants when the launcher exits first
  - Spec: [Difficulty and puzzle supply](SPEC.md#difficulty-and-puzzle-supply) · Files: `src/sudoku/engine.py`, `tests/test_refill.py`
  - Problem: an alternate worker launcher can exit while its child keeps running with redirected stdio. The engine only kills the process group while the launcher itself is still running.
  - Done when: no descendant survives a worker call or app shutdown in this case, including on a failed launch, and cleanup cannot signal an unrelated process after ID reuse. Keep the existing live-worker timeout and cancellation behavior.

- [ ] M3-review — Verify hint preference and generation recovery
  - Verify: use the review-changes skill over the range since Last review. Run the new hint and refill fixtures against the packaged app on Wayland, including a partially stocked timeout and app exit during generation.
