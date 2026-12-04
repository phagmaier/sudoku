# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: M3-review
- Last done: T013 (`5ec996b19c`)
- Last review: `acd8d67b19`

## M3 — Hint and generation hardening

- [ ] M3-review — Verify hint preference and generation recovery
  - Verify: use the review-changes skill over the range since Last review. Run the new hint and refill fixtures against the packaged app on Wayland, including a partially stocked timeout and app exit during generation.
  - For packaged elimination QA, seed an isolated session with `ELIMINATION_PUZZLE` from `tests/test_engine.py` and a positive test-only score. The fixture is unrated and must not be added to the launch pack.
  - For the packaged alternate-elimination case, use the board and exclusions from `test_hint_finds_an_alternate_when_all_first_matches_are_excluded` in `tests/test_engine.py`, also in an isolated session with a test-only score.
