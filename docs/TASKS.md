# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: T014
- Last done: M3-review (`b044187350`)
- Last review: `b044187350`

## Worker shutdown

- [ ] T014 — Bound worker cleanup when Linux delays process exit
  - Spec: [Difficulty and puzzle supply](SPEC.md#difficulty-and-puzzle-supply) · Files: `src/sudoku/engine.py`, `src/sudoku/refill.py`, `tests/test_refill.py`
  - Problem: `poll()` waits indefinitely for a signaled helper to exit, and `Popen` also waits for the launcher on context exit. If Linux delays exit during uninterruptible I/O, a worker timeout can stall other refills and closing the app can block on the refill thread.
  - Done when: cleanup has a bounded wait even if a signaled launcher or helper cannot exit promptly; other tiers can refill and the app can quit without changing the saved game. Preserve process-group signaling before reaping the launcher and verify the delayed-exit case with a deterministic fixture.
  - For packaged worker injection, run `bin/.sudoku-wrapped` from the built package inside `nix develop` with `SUDOKU_HODOKU` set to the fixture and an isolated `XDG_STATE_HOME`. The public `bin/sudoku` wrapper pins HoDoKu and overrides that variable.
