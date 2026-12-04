# Packaged Wayland input latency

The baseline misses the two-refresh target even without refill: **0/140** measured actions finished within 33.33 ms. During real HoDoKu refill it was **0/119**. The bottleneck is synchronous, durable SQLite I/O on the GTK thread, not JSON encoding or candidate updates. Refill also commits to SQLite on that thread; its commits can delay delivery of the next input event.

## Baseline

Package at `9ed8c48665`, GTK 4.24.1 (Vulkan), Hyprland 0.57.2 on native Wayland. Samsung HDMI output: 1920×1080 at **60 Hz**, scale 1, VRR off. Client tile 1876×1010, with the first Hard launch puzzle and Auto Candidate on. Fresh databases under `$HOME` were on the same Btrfs filesystem and SATA HDD as the usual state path. Trace logs went to tmpfs.

Input-to-presentation, in ms. p95 is the nearest rank; active-refill counts are small, so the maximum is the p95 in these samples. Idle used 20 cycles with all queues full before input. Refill used seven disposable sessions starting with empty queues; the measured refill actions had a worker alive at handler entry. Cross-checking the callback intervals found no measured action that overlapped a refill commit but was omitted from this cohort.

| Action | Idle n | Idle median / p95 | Refill n | Refill median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Click selection (release) | 20 | 175.9 / 198.0 | 19 | 178.0 / 389.6 |
| Arrow selection | 20 | 179.0 / 206.2 | 18 | 171.8 / 303.0 |
| Enter digit | 20 | 169.2 / 192.5 | 18 | 181.3 / 214.4 |
| Toggle candidate exclusion | 20 | 167.8 / 190.9 | 14 | 172.4 / 185.3 |
| Clear entry | 20 | 164.8 / 191.7 | 18 | 175.2 / 324.7 |
| Undo clear | 20 | 168.6 / 190.4 | 18 | 166.1 / 208.1 |
| Undo candidate exclusion | 20 | 162.4 / 189.5 | 14 | 172.3 / 343.8 |

Stage medians across actions (ranges of per-action medians, ms):

| Stage | Idle | Refill active |
| --- | ---: | ---: |
| Virtual request → input handler | 0.45–4.13 | 0.35–1.36 |
| Input handler excluding save (model, GTK mutations, scroll) | 0.66–1.35 | 0.31–0.64 |
| `Session.save`, including snapshot and SQLite commit | 138.36–153.26 | 141.95–155.47 |
| `Game.snapshot`, included in save | 0.04–0.09 | 0.02–0.04 |
| Handler return → GTK `after-paint` | 8.01–13.99 | 2.06–4.25 |
| `after-paint` → compositor presentation | 10.68–18.10 | 10.42–17.89 |

- One separate disk cycle with `strace` showed four `fdatasync` calls per action (rollback journal twice, directory once, database once), with a 37 ms median per sync across the traced session. A 12-cycle tmpfs control kept SQLite and the same inputs; median save fell below 1 ms for all seven measured actions. **74/84** actions met the target; arrow, click, clear and entry p95 still ranged from 37 to 41 ms. Removing disk I/O from the main loop is necessary on this machine; whether that alone meets the presentation target must be measured, not assumed.
- Successful refill completion callbacks (`Refill._finish`, including `Session.enqueue`) occupied the main loop for **151.7 ms median / 166.8 ms p95** over 62 callbacks. In overlapping traces the click, Clear, and Undo handlers sometimes started 143–167 ms after input was sent. Generation is already on a worker; moving generation does not address this commit stall.
- The first unpaced disk pilot queued clicks, arrows and edits faster than GTK could commit. Callbacks retained their order, but intermediate frames could not be timed per action. The table uses individually acknowledged frames and does not represent worst-case input through a busy main loop. In a separate run, a click deliberately sent during an accepted refill enqueue took **396.6 ms** to present: **167.9 ms** to handler entry (the enqueue was still running for **162.9 ms** after input), then **194.1 ms** in its own save.
- In a 461×245 Dwindle tile, held Down and Up traversed every row in order and scrolled the selected row into view at both ends. A single `wtype -k 8 -k Delete -M ctrl -k z -m ctrl` delivered entry, clear, and undo in order; the final frame showed `8` at r1c2.

## After T016: SQLite writes off GTK

Same 60 Hz output, 1876×1010 tile, Vulkan renderer, HDD state path, Hard seed and Auto Candidate. One 20-cycle idle run, two seven-cycle refill runs, and one accepted-enqueue click. The two-refresh target remains unmet: **127/140 (90.7%)** idle and **87/98 (88.8%)** during refill.

| Action | Idle median / p95 (ms) | Refill median / p95 (ms) |
| --- | ---: | ---: |
| Click selection | 19.05 / 25.77 | 17.50 / 32.68 |
| Arrow selection | 29.01 / 40.02 | 29.35 / 48.30 |
| Enter digit | 21.45 / 35.27 | 25.30 / 44.33 |
| Toggle candidate exclusion | 14.90 / 21.84 | 15.94 / 24.14 |
| Clear entry | 20.10 / 37.25 | 18.27 / 34.60 |
| Undo clear | 18.90 / 35.51 | 16.44 / 34.31 |
| Undo candidate exclusion | 18.04 / 22.73 | 15.45 / 34.88 |

- Input dispatch p95 was **1.25 ms** idle and **2.59 ms** during refill. GTK autosave handoff, including snapshot, had per-action medians of 0.04–0.07 ms. Background save spans (including writer-lock waits) were 157.49 ms median / 308.11 ms p95 across 115 writes; coalesced writes do not map one-to-one to input. The GTK refill completion callback fell to 0.29 ms median / 1.16 ms p95.
- The enqueue click dispatched in **1.22 ms**, with **154.12 ms** left in the accepted SQLite transaction. It still took 34.82 ms to present. A separate `--strace` run followed the writer threads and found the same four syncs in both the enqueue and the save as in the baseline. Thread IDs are the final field of the `enqueue` and `save` probe records.
- Match `wp_presentation.feedback` to the next `wl_surface.commit` on that surface and its `presented` timestamp to the probe frame. On late frames, the median handler-return → commit and commit → presentation splits were **15.28 / 21.45 ms** idle and **11.81 / 29.41 ms** during refill. Wayland commit preceded `after-paint` by 0.04 ms idle and 0.06 ms during refill (late-frame medians). The slowest refill arrow spent 13.89 ms before commit (after handler return) and 30.35 ms after commit. These spans locate the tail, but do not distinguish client GPU readiness, compositor scheduling, or output timing within commit → presentation.
- Separate short refill diagnostics with `GSK_RENDERER=ngl`, `GSK_RENDERER=cairo`, and `GDK_DEBUG=no-vsync` also missed the target (29/35, 25/28, and 25/28 respectively). These are controls, not comparisons to the Vulkan baseline. No renderer or layout change was made.
- Held Down and Up each traversed all rows in order in a 461×245 Wayland window and kept the selected row visible at the endpoints. A single burst of `8`, Delete, Ctrl+Z, Ctrl+Q persisted `8` at r1c2 with its undo history. Relaunch via the installed desktop entry and Resume restored it. The Wayland regression tests also exercise Home/Resume with a blocked writer, a failed close save followed by Retry, and replacement while an autosave is pending.

## Repeat the measurement

Quit any running Sudoku first. Use the same monitor, renderer and tiling layout when comparing builds. The runner changes focus and moves the pointer in a fresh QA workspace; do not use another window while it is driving input. The launch uses a disposable systemd user scope and D-Bus session. Keep the printed disposable `XDG_STATE_HOME` and tmpfs trace paths until the comparison is complete; then remove those directories.

Use matching probe and app revisions. For T015, run the probe from `aa4c682dfd` in a separate checkout and the package from `9ed8c48665`; the current probe expects the T016 storage API. Use each revision's reporter for the traces it collected.

```sh
export HYPRLAND_INSTANCE_SIGNATURE=$(hyprctl instances -j | jq -r '.[] | select(.wl_socket == env.WAYLAND_DISPLAY) | .instance')
export package=$(nix build --no-link --print-out-paths .)
nix shell --inputs-from . nixpkgs#grim nixpkgs#wtype nixpkgs#wlrctl nixpkgs#strace
python tests/wayland_latency/run.py record "$package" idle 20
python tests/wayland_latency/run.py record "$package" refill 2
python tests/wayland_latency/run.py record "$package" enqueue 1
```

Repeat `refill` with fresh runs (2–7 cycles each) to get at least 14 active samples per action. Use `python tests/wayland_latency/run.py report /dev/shm/sudoku-refill-… …` to combine those traces. The report labels samples by refill activity (generation through completion), and lists `drained` separately from the intentional `idle` control. The `enqueue` run requires both input and handler entry to occur during a transaction that goes on to accept a puzzle. Use `--strace` for a separate disk sample and `--state-root /dev/shm` for a separate tmpfs control. Compare disk to disk, not to those controls. Run `hyprctl monitors -j` to record the output mode and refresh rate.

Each cycle starts at r1c2 in Normal mode. Click r1c1, Right back to r1c2, enter `8`, Delete, Ctrl+Z to undo clear, Ctrl+Z to undo entry, Tab, `8` to remove candidate 8, Ctrl+Z to restore it, Tab back to Normal. The runner validates the resulting state after each action and waits until presentation before the next one. For a rapid sequence, send the keys without the per-frame wait and check mutation order, not one frame per key.

The probe starts at the virtual key press or click release **request**, excluding hardware and physical click-hold time. It measures callback entry/return, the save handoff and snapshot, the first GTK `after-paint`, and then [GDK frame presentation timing](https://docs.gtk.org/gdk4/method.FrameTimings.get_presentation_time.html). The report requires a same-timestamp, hardware-clocked `wp_presentation_feedback.presented` event with vsync on the monotonic clock (see [GTK's Wayland feedback implementation](https://github.com/GNOME/gtk/blob/4.24.1/gdk/wayland/gdkwaylandpresentationtime.c)). It rejects missing, reordered, or coalesced frames. These are compositor-reported presentation timestamps, not a camera measurement of panel pixels. If callback or storage names change, move the diagnostic spans to the new boundaries without moving the input or presentation endpoints.
