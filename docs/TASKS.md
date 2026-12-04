# Tasks: Sudoku

Spec: [SPEC.md](SPEC.md) · Agent guide: [AGENTS.md](../AGENTS.md)

## Status

- Next: M2-review
- Last done: T009 (`47d60b2772`)
- Last review: `ca7b92d386`

## M2 — Resume, refill, and get a hint

- [ ] M2-review — Verify the packaged app end to end
  - Verify: Use the review-changes skill. Run the spec's resume, exhausted-tier, timeout, and hint flows against the packaged app and exercise the installer-facing desktop entry on Hyprland. Check coverage against the spec, fix small findings, and add tasks for larger ones.
  - Fixtures: Use `ELIMINATION_BOARD` and the expected targets in [the hint tests](../tests/test_engine.py), and the exhausted-tier setup from [the refill flow](../tests/test_refill_gtk.py). Still exercise these flows in the packaged app.
