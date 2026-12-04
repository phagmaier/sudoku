# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T011
- Last done: T010 (`8f90851380`)
- Last review: `acd8d67b19`

## M3 — Hint and generation hardening

- [ ] T011 — Recover background refills for tiers that still have puzzles
  - Spec: [Difficulty and puzzle supply](SPEC.md#difficulty-and-puzzle-supply) · Files: `src/sudoku/refill.py`, `src/sudoku/app.py`, `tests/test_refill.py`
  - Problem: when a restock attempt fails while a tier still has ready puzzles, the failure disables further restocking but Home shows no Retry for that tier.
  - Done when: a partially stocked tier remains playable and automatically retries after a delay. Other tiers can refill during the delay, an empty failing tier still offers Retry, and shutdown cancels pending work. Verify failure then successful restock without consuming the remaining puzzles.

- [ ] T012 — Reap worker descendants when the launcher exits first
  - Spec: [Difficulty and puzzle supply](SPEC.md#difficulty-and-puzzle-supply) · Files: `src/sudoku/engine.py`, `tests/test_refill.py`
  - Problem: an alternate worker launcher can exit while its child keeps running with redirected stdio. The engine only kills the process group while the launcher itself is still running.
  - Done when: no descendant survives a worker call or app shutdown in this case, including on a failed launch, and cleanup cannot signal an unrelated process after ID reuse. Keep the existing live-worker timeout and cancellation behavior.

- [ ] T013 — Find alternate eliminations when the first match is excluded
  - Spec: [Hints](SPEC.md#hints) · Files: `java/HodokuWorker.java`, `tests/test_engine.py`
  - Problem: most HoDoKu technique searches return only their first match. Its targets may all be excluded even though another match of the same technique has a visible elimination.
  - Done when: on an elimination-only board where Auto Candidate hides the first match and no other technique finds a useful step, Hint selects an unexcluded target from an alternate match on the unchanged grid. Keep the placement preference and five-second timeout.

- [ ] M3-review — Verify hint preference and generation recovery
  - Verify: use the review-changes skill over the range since Last review. Run the new hint and refill fixtures against the packaged app on Wayland, including a partially stocked timeout and app exit during generation.
  - For packaged elimination QA, seed an isolated session with `ELIMINATION_PUZZLE` from `tests/test_engine.py` and a positive test-only score. The fixture is unrated and must not be added to the launch pack.
