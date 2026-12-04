# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T013
- Last done: T012 (`56e44518d6`)
- Last review: `acd8d67b19`

## M3 — Hint and generation hardening

- [ ] T013 — Find alternate eliminations when the first match is excluded
  - Spec: [Hints](SPEC.md#hints) · Files: `java/HodokuWorker.java`, `tests/test_engine.py`
  - Problem: most HoDoKu technique searches return only their first match. Its targets may all be excluded even though another match of the same technique has a visible elimination.
  - Done when: on an elimination-only board where Auto Candidate hides the first match and no other technique finds a useful step, Hint selects an unexcluded target from an alternate match on the unchanged grid. Keep the placement preference and five-second timeout.

- [ ] M3-review — Verify hint preference and generation recovery
  - Verify: use the review-changes skill over the range since Last review. Run the new hint and refill fixtures against the packaged app on Wayland, including a partially stocked timeout and app exit during generation.
  - For packaged elimination QA, seed an isolated session with `ELIMINATION_PUZZLE` from `tests/test_engine.py` and a positive test-only score. The fixture is unrated and must not be added to the launch pack.
