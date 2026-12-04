# Sudoku specification

## Goal and scope

A desktop app for difficult classic 9×9 Sudoku, for one player on two NixOS machines running Hyprland. Play and generation work offline. No stats, timers, accounts, cross-machine sync, or portability work beyond the target setup.

## Home and resume

- The app opens at Home. It offers new puzzles in **Hard**, **Extreme**, and **Impossible**, plus **Resume** when a game is unfinished. Difficulty cannot change mid-puzzle.
- Autosave one unfinished game on this machine. Resume restores the grid, both candidate layers, undo history, selected cell, and input and auto-candidate modes. Check colors and temporary messages are not saved. Returning Home or closing the app does not discard the game.
- State is stored at `sudoku/state.sqlite3` under `$XDG_STATE_HOME` (or `~/.local/state` by default).
- Starting a ready puzzle asks before replacing an unfinished game. Cancel leaves the save and puzzle queue unchanged. If no puzzle is ready, the player can wait or return to the current game without losing progress. Replace the save only when a new board has actually started.
- If state cannot be loaded, including when a queued puzzle is invalid, keep Home accessible without starting a new game or overwriting unreadable state. After a failed autosave, keep current play in memory and offer a retry; the last successful save remains on disk. Closing waits for a pending save. If that save fails, the window stays open so the player can retry.

## Difficulty and puzzle supply

- Every used grid has exactly one solution and a complete technique-rated solution path. Reject unsolvable, ambiguous, unrated, or brute-force-only puzzles. Clue count alone does not establish difficulty.
- Use the [pinned HoDoKu technique order and score profile](../src/sudoku/puzzles/README.md). Map HoDoKu's **Hard → Hard**, **Unfair → Extreme**, and **Extreme → Impossible**. Easy and Medium are not offered. Impossible is the hardest offered tier, not an unsolvable puzzle.
- Ship at least three puzzles per tier produced and validated by the same pipeline used for background generation. Selecting a tier with a ready puzzle starts without waiting for generation. Keep up to three ready puzzles per tier, including any remaining launch puzzles, and top up the queues while the app is open. No manual Generate button; a tier in use must not prevent other tiers from refilling.
- Do not serve the same givens as a new puzzle twice on the same installation. A puzzle is consumed when play starts, not when it is generated or offered. Resume and Reset intentionally use the same puzzle.
- If a queue is empty, show that its tier is preparing. Selecting that tier prioritizes its refill without blocking Home, Resume, or the other tiers. Do not start a board automatically or substitute a different tier. On a refill failure, offer **Retry** for an empty tier. A tier that still has puzzles remains playable and retries automatically after a short delay without delaying other tiers. **Cancel wait** leaves any eventual puzzle available for later. Generation must not block play. Cancel pending retries on exit.
- Finishing a worker call, including after a failure or cancellation, signals the entire worker process group to stop, even if the launcher has already exited. If Linux delays a signaled process's exit, cleanup stops waiting after a short grace period so other tiers can refill and the app can quit without changing the saved game.

## Playing a puzzle

### Board and input

- A **given** is a fixed starting digit. An **entry** is a player-entered digit. A **candidate** is a small mark in an empty cell; it is never an entry. A cell with a digit shows no candidates.
- Select by clicking a cell or pressing an arrow; stop at the board edge. A new game selects the first empty cell and starts in **Normal** mode with **Auto Candidate** on.
- Give the selected cell the strongest highlight. Lightly shade the rest of its row, column, and 3×3 box whether the selected cell is filled or empty.
- Normal mode places or replaces the selected editable cell's digit. Wrong entries are allowed without live assessment. Candidate mode toggles the selected digit as a candidate in an empty cell; it never changes a filled cell or a given.
- On the board, Tab toggles the visible **Normal** and **Candidate** modes. The number row and numeric keypad enter 1–9. Backspace/Delete match the on-screen clear button. Outside the board use ordinary Tab traversal; from the board, Shift+Tab moves focus out so every side control remains keyboard reachable.
- Clear in Normal mode removes the selected entry. In Candidate mode it empties manual notes or restores all legal automatic candidates in the selected empty cell. Mouse and keyboard actions have the same effects. Givens cannot be changed or cleared.
- Undo (also Ctrl+Z) reverses the last entry or candidate edit, including its candidate side effects. It does not undo navigation, mode changes, Check, or Hint. Undo with no edits does nothing.

### Manual notes and Auto Candidate

- Manual notes are explicitly added or removed. The app accepts legal digits as notes. Placing an entry clears that cell's manual notes and removes the placed digit from manual notes in its peers (other cells in its row, column, or box). Clearing an entry does not automatically recreate manual notes; Undo restores the notes removed by the undone move.
- Auto Candidate starts from the digits allowed by the current row, column, and box. It subtracts the player's manual **exclusions** in that cell. Toggling an allowed candidate removes it or restores it. Placing, replacing, clearing, or undoing entries refreshes legal candidates immediately; an excluded digit stays excluded even across temporary illegality or while its cell is filled. Clearing it in Candidate mode, explicitly restoring it, Reset, or undoing the exclusion can bring it back.
- Turning Auto Candidate on or off switches between the automatic display and the separate manual notes; it never converts or overwrites either layer.

### Check, reset, and completion

- **Check** compares current player entries with the unique solution only when requested. Show correct entries in bold blue and draw a single red diagonal slash through each incorrect entry; leave givens, empty cells, and candidates unmarked. Report whether there are no entries, all entries are correct so far, or some entries are incorrect, without moving or resizing the board or controls. Never show the correct replacement. Changing an entry, including with Undo, removes that entry's mark and dismisses the text result. Other entries keep their marks until the next Check, which replaces all marks, or until the player returns Home.
- **Reset** asks for confirmation and restarts the same puzzle from its givens. It clears entries, manual notes, exclusions, Check marks, and undo history; it resets selection and input mode while retaining the current Auto Candidate setting. Cancel makes no change.
- Recognize completion only when the entire board matches the unique solution. Show a solved state with Home and Reset; stop editing the solved board and do not show it as an unfinished game on Home. A full incorrect board remains editable without an automatic Check. Resetting a solved board makes it the unfinished game again.

### Hints

- **Hint** points by selecting a useful empty cell for a logical next step. It first looks for a supported placement on the current grid, without applying other deductions first. If no placement is available, it looks for a justified candidate elimination. It does not reveal the digit, explain the step, or change entries, candidates, or undo history.
- Analyze the current board, not the original givens alone. The player's notes or exclusions are not proof that a digit is impossible. With Auto Candidate on, skip eliminations the player has already made. If no technique's first match offers a visible elimination, look for alternate matches on the same board. If there is no supported useful step, show “No hint is available.” If incorrect entries prevent a sound hint, show “Try Check before asking for a hint.” without identifying or marking the entries. Discard a pending hint when the player edits the board, switches Auto Candidate, resets, or leaves the puzzle.

## Visual direction

Use [the original reference image](../sudoku.png) for the layout, not as a pixel target for the styling. Keep the square board on the left and controls on the right. Center them together horizontally, letting the board grow with the available height on wide displays. Give the board a clear hierarchy: strong 3×3 boundaries, lighter cell lines, distinct given and entry typography, and legible fixed 3×3 candidate slots. Keep the selection, unit shading, Check marks, and keyboard focus distinguishable where they overlap.

**Dark mode** is available on Home and during play, including fullscreen. It switches the whole app between light and dark without changing the puzzle or its selection. The app starts in light mode until changed and remembers the choice across launches.

Keep the board as the focal point. Use consistent type, spacing, alignment, and control treatments across Play and Home; keep the keypad and mode switch easy to scan and avoid decorative chrome. The side panel retains the Normal/Candidate switch, 3×3 keypad, Clear, Undo, Auto Candidate, Check, Reset, Hint, and Home. Keep the board square and every control reachable when the Hyprland tile is resized.

## Responsiveness

Selection, entry, candidate changes, clear, and Undo should show feedback without waiting for an animation or background refill. Rapid mouse and keyboard input must not skip or reorder actions. Keep autosave, Resume, and storage error behavior intact.

## Delivery decision

Use [Python, GTK 4, and a pinned Nix flake with HoDoKu as a subprocess](adr/0001-native-gtk-and-puzzle-engine.md). The flake exposes a runnable package and checks; the installed package supplies a desktop launcher. It must work natively under Wayland, without relying on XWayland, a browser, or a GNOME session.

## Verification

- Independently validate uniqueness and replay the rated path for seed and generated samples in all three tiers. Verify the sample profile's tier mapping and reject invalid/duplicate input.
- Exercise a full game flow: launch a tier, navigate by mouse and keyboard, edit and undo entries and candidates, Check, Reset with cancel and confirm, solve, and return Home. Cover manual/auto round-trips and exclusion persistence across legal-to-illegal transitions.
- Reopen and resume. Exercise replacement cancellation, a save/load failure, an exhausted tier, worker timeout and retry, runtime refill, and app exit while generation is active. Verify that unrelated tiers and the current game remain available.
- Exercise Hint for a placement, an elimination, and an unavailable state without changing the board. Launch the packaged app from the installed desktop entry on Hyprland with the Wayland backend.
- In the packaged Wayland build, measure input-to-visible feedback for repeated board selections and edits with Auto Candidate on, both idle and during refill. Target 95% of actions appearing within two refresh intervals on the practice machine; record the refresh rate and compare before and after under the same conditions. Also exercise held arrows and rapid input; inspect scrolling and resizing in a narrow tile.
- Inspect Home and Play in normal and narrow tiles and in fullscreen. Verify keyboard focus and control reachability, and check the board with an empty selection, a selected given, and a selected entry. Verify that row, column, and box shading and Check remain distinct, that matching digits outside the selected units receive no highlight, and that changes, Undo, Reset, and Resume leave no stale highlights.
