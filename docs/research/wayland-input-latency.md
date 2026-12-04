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

## T016b: readiness versus presentation

The unchanged package at `de3a7bd70d` did **not** meet the target in both conditions. Repeating the original no-delay schedule (20 idle cycles and two fresh seven-cycle refill runs) gave **133/140 (95.0%)** idle and **85/98 (86.7%)** during real refill. Those runs contained no drained samples. No app, renderer, or storage changes were made.

### One-second startup control

Same package, GTK 4.24.1 Vulkan, Hyprland 0.57.2 / Aquamarine 0.16.0 on i915, Samsung HDMI 1920×1080 at 60 Hz (VRR off), 1876×1010 tile, fresh HDD-backed state, and the same input cycle in both arms. Interleave cold/warm and warm/cold pairs; cold starts at the normal probe `ready` signal, and warm sleeps one second immediately after observing `ready`, before sending any input. Per arm: four fresh five-cycle idle runs and six fresh three-cycle refill runs. Require `refill=true` at the virtual request timestamp, using the probe's latest `refill` transition. Every measured refill action qualified; there were no drained actions to pool or discard.

Stage durations are median / nearest-rank p95 in ms. These short fresh runs give startup behavior more weight than the original schedule above.

| Condition | Within 33.33 ms | Input → presentation | Dispatch | Handler return → commit | Commit → presentation |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cold idle | 122/140 (87.1%) | 19.06 / 39.86 | 0.45 / 1.38 | 2.06 / 15.93 | 13.71 / 29.32 |
| Warm idle | 134/140 (95.7%) | 19.00 / 31.36 | 0.38 / 1.39 | 2.11 / 16.82 | 13.00 / 21.38 |
| Cold refill active | 102/126 (81.0%) | 24.60 / 44.34 | 0.56 / 2.19 | 2.11 / 16.30 | 17.13 / 32.62 |
| Warm refill active | 118/126 (93.7%) | 19.57 / 33.55 | 0.48 / 2.39 | 2.28 / 16.74 | 13.65 / 21.12 |

Waiting reduced the post-commit tail but did not remove the end-to-end tail. The median return → commit and commit → presentation spans for misses were **10.14 / 28.65 ms** cold idle and **10.24 / 30.41 ms** cold refill, versus **15.77 / 18.93 ms** warm idle and **16.04 / 17.76 ms** warm refill. All ten warm first clicks met the target, but only five of the 42 cold misses were first clicks.

### Where the post-commit time goes

A separate short bpftrace sample matched all 126 measured actions across six fresh three-cycle runs (one idle and two refill runs per arm). Join the Wayland feedback and acquire point to the surface commit, the compositor's zero-time DRM timeline wait to that point, and `CWLSurfaceResource::commitState` to the same surface after the wait. The client buffer is usable **by** `commitState`; where the exact fence signal was unavailable, commit → `commitState` is an upper bound on buffer readiness delay, not a GPU execution time. Join `IHyprRenderer::renderMonitor` to the subsequent `drm_mode_atomic_ioctl` pageflip submission, and match its `user_data` through Aquamarine's `CDRMBackend::handlePageFlip` to the Wayland presentation timestamp. See [explicit acquire semantics](https://wayland.app/protocols/linux-drm-syncobj-v1#wp_linux_drm_syncobj_surface_v1:request:set_acquire_point) and [Hyprland's fence wait](https://github.com/hyprwm/Hyprland/blob/v0.57.2/src/helpers/sync/SyncTimeline.cpp).

| Late frames in the traced sample | n | Commit → usable by (median / max ms) | Usable by → render (median ms) | Render → DRM submit (median ms) | DRM submit → presentation (median ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cold idle | 4 | 3.01 / 5.82 | 7.87 | 0.57 | 16.66 |
| Cold refill active | 8 | 4.10 / 6.44 | 8.62 | 0.54 | 16.71 |

The cold misses spent at least **25.10 ms** idle and **25.86 ms** during refill after buffer readiness (medians), split between the wait for Hyprland to render and roughly one refresh from DRM submission to presentation. No intervening render or DRM submission was observed after the surface was usable and before the render that displayed it. On the three traced warm misses, commit → usable was at most 0.97 ms, and render began within 0.08 ms of the surface becoming usable. Handler return → commit took 13.03–18.96 ms. The traces distinguish post-latch scheduling from buffer readiness; they do not establish what caused Hyprland to choose that render time or how much of the warm pre-commit span was GTK frame-clock waiting.

These bounds motivated the separate startup animation controls below. The one-second wait was diagnostic only.

The accepted-enqueue click dispatched in **1.25 ms** with **143.82 ms** left in the transaction and presented in **25.52 ms**. Held Down and Up traversed every row in order and kept the selected endpoint visible in a 461×245 window. A no-wait `8`, Delete, Ctrl+Z, Ctrl+Q burst persisted `8` and its undo history; relaunch through the installed desktop entry and Resume showed `8` selected at r1c2.

### Isolating the startup animations

Used the same package, GTK 4.24.1 Vulkan, Hyprland 0.57.2 / Aquamarine 0.16.0, i915, 1920×1080 at 60 Hz (VRR off), 1876×1010 tile, fresh HDD-backed Btrfs state, unchanged board cycle, and normal `ready` signal. For each animation, paired fresh launches with both settings enabled (default) and with only the named leaf disabled. Balanced which arm ran first. Each arm used four five-cycle idle launches and six three-cycle refill launches. Two workspace refill pairs were replaced after the tracer stopped early. Runtime overrides were restored after each run, including on interruption. No configuration file was changed.

All 1,064 measured actions joined across the client feedback/commit/acquire point, Hyprland's zero-time acquire wait and surface latch (`CWLSurfaceResource::commitState`), the render, and a successful DRM atomic pageflip submission. The submit cookie matches Aquamarine's pageflip; its hardware timestamp matches the Wayland presentation. Exact acquire-fence signal times were unavailable: latch time is an **upper bound** on buffer-readiness time, so latch → render is a **lower bound** on buffer-ready → render. Every measured refill input had `refill=true` at the virtual request timestamp, with no drained actions. There were no intervening renders or submissions from latch to the frame that displayed it.

Short runs, default / override. Stage times are nearest-rank p95 in ms across all actions, not just misses.

| Only leaf disabled | Condition | Within two refreshes | Latch → render | DRM submit → presentation |
| --- | --- | ---: | ---: | ---: |
| `windowsIn` | Idle | 126/140 → 138/140 | 8.38 → 0.10 | 19.22 → 19.07 |
| `windowsIn` | Active refill | 97/126 → 108/126 | 10.47 → 10.45 | 17.19 → 18.59 |
| `workspacesIn` | Idle | 122/140 → 126/140 | 8.45 → 8.40 | 20.09 → 18.87 |
| `workspacesIn` | Active refill | 95/126 → 97/126 | 10.50 → 13.30 | 17.52 → 18.10 |

Turning off `windowsIn` removed the short-run idle latch-to-render tail: 11 of the 12 extra hits came in cycle one. It did not remove the active-refill tail: on misses, median latch → render was **8.95 ms** with defaults and **9.69 ms** with it off; median DRM submit → presentation was **16.69 / 16.68 ms**. Turning off `workspacesIn` did not remove either tail. These runs do not establish why the compositor waited to render.

The full original acceptance schedule (one 20-cycle idle launch and two fresh seven-cycle refill launches per arm) used no added delay or compositor tracing. Both arms missed 95% in both conditions. All 196 refill actions across the two arms were active at input; drained: **0** in either arm.

| Full acceptance at 60 Hz | Idle | Active refill |
| --- | ---: | ---: |
| Default compositor settings | 130/140 (92.9%) | 87/98 (88.8%) |
| Only `windowsIn` disabled | 132/140 (94.3%) | 87/98 (88.8%) |

Separate GTK frame-clock diagnostics with `windowsIn` off attached emission hooks and after-handlers to `before-paint`, `update`, `layout`, `paint`, and `after-paint`, joining by GDK frame counter. On five idle misses, median handler return → `before-paint` was **14.28 ms**, `before-paint` → `paint` **1.84 ms**, and `paint` → commit **1.04 ms**. The pre-commit time was mainly waiting for frame start, not painting. On four active-refill misses, median commit → presentation was still **29.12 ms**. No renderer, layout, or storage change was made.

### Cold reproducer for Hyprland

Use the [measurement environment below](#repeat-the-measurement), the package and probe at `48083b94d9` (same package as `de3a7bd70d`), and default compositor settings. The tested `windowsIn` leaf used spring `easy`, speed `4.1`, `popin 87%`; `workspacesIn` used `almostLinear`, speed `1.21`, `fade`. With the same tile and disk-backed state, repeat `GSK_RENDERER=vulkan python tests/wayland_latency/run.py record "$package" idle 1` in four fresh launches. No refill or warm-up is needed at input. Expected: visual response within 33.33 ms. Observed: **15/28** within the limit; the first Right-arrow action missed in all four launches. To reproduce the remaining refill tail with the window-open animation disabled, repeat `refill 1` in two fresh launches with only `windowsIn` temporarily off, then restore it: **6/14** within the limit, all active.

The [joined trace](wayland-cold-presentation-trace.csv) records those six launches. All `_us` fields are monotonic microseconds relative to the virtual input request; `buffer_ready_by_latch_us` is an upper bound, not a fence signal. `drm_pageflip_callback_us` is the callback entry, not the presentation timestamp. For example, in default idle launch 1 the arrow took **47.805 ms**: commit at **17.35 ms**, latched by **22.08 ms**, render at **30.53 ms**, DRM submit at **31.02 ms**, then presentation. No other render or submission followed the latch before the frame that displayed it.

The [Hyprland filing notes](hyprland-cold-presentation-report.md) collect the reproducible command, joined timing evidence, and upstream links. The most relevant scheduler draft does not apply to 0.57.2.

### A previous pageflip gates the first render

One fresh idle cycle and one fresh real HoDoKu refill cycle with normal settings, both animation leaves enabled, and no warm-up. Same packaged source, GTK Vulkan, 1876×1010 tile, HDD-backed Btrfs state, and 60 Hz i915 output. Userspace and kernel probes observed the existing compositor without changing its settings. All seven refill inputs had `refill=true` at the request timestamp; drained: **0**. These are diagnostic samples, not acceptance.

For the [14 joined actions](wayland-flip-gate-trace.csv), the probes followed surface latch (`CWLSurfaceResource::commitState`) into `CDRMOutput::scheduleFrame` and `CFrameScheduler::canSchedule`, then tracked whether `CMonitorFrameScheduler::onFrame` ran inside a previous pageflip callback. Both DRM ioctls were matched to `CDRMBackend::handlePageFlip` by cookie. The callback payload matched the Wayland presentation timestamp and CRTC 60 (pipe A) vblank sequence. `sync_file_get_fence` inside the ioctl linked the KMS input fence to `dma_fence_signaled` by context and sequence; `intel_pipe_update_end` marked programming completion. This KMS fence is for the compositor's output buffer, not the client's acquire fence. Latch time still only bounds client buffer readiness. CSV times are monotonic microseconds relative to input; negative values precede the request. IRQ timestamps are probe times, not the DRM presentation timestamp. The previous observed sequence can skip an unobserved vblank on the idle path.

| Cold cycle | Within two refreshes | Render released by older flip | Late frames released by older flip |
| --- | ---: | ---: | ---: |
| Idle | 4/7 | 5/7 | 3/3 |
| Active refill | 5/7 | 7/7 | 2/2 |

On all five misses, damage reached Aquamarine within **40 µs** of latch. `canSchedule` declined the idle frame while an older flip was outstanding. The first render started **16–27 µs** after that flip's callback entry, inside the callback itself, not from a delayed idle worker. The two idle-path frames rendered within **0.08 ms** of latch.

On those five misses, the new ioctl followed the older flip's IRQ, and the new pageflip completed at the **next consecutive vblank**, with the KMS input fence observed signaling and the pipe updated before that IRQ. The **16.44–16.79 ms** from submit to presentation was not an extra missed refresh after submit. As a contrast, the idle candidate undo took the idle path and crossed an intervening vblank IRQ before its KMS fence signaled; it still presented within **21.92 ms** of input.

**Next:** Ask upstream for a current, testable version of [the render-deadline scheduler](https://github.com/hyprwm/Hyprland/pull/15755) or a smaller change that can include late-latched damage in the older frame without missing its vblank. The trace shows where the wait occurs, not that rendering later would make every deadline. No app fix, compositor override, or acceptance rerun. Keep T016b open until both full default-settings cohorts pass.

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

To repeat the warm diagnostic without moving the measurement endpoints, wrap `await_record` in `tests/wayland_latency/run.py`: call the original, sleep one second only after it returns a `ready` record, and return that record unchanged. Leave `record` and the report unchanged. Convert Wayland debug timestamps from wall time to monotonic time before calculating commit spans; use the protocol's hardware presentation timestamp, not the line's receipt time.

Each cycle starts at r1c2 in Normal mode. Click r1c1, Right back to r1c2, enter `8`, Delete, Ctrl+Z to undo clear, Ctrl+Z to undo entry, Tab, `8` to remove candidate 8, Ctrl+Z to restore it, Tab back to Normal. The runner validates the resulting state after each action and waits until presentation before the next one. For a rapid sequence, send the keys without the per-frame wait and check mutation order, not one frame per key.

The probe starts at the virtual key press or click release **request**, excluding hardware and physical click-hold time. It measures callback entry/return, the save handoff and snapshot, the first GTK `after-paint`, and then [GDK frame presentation timing](https://docs.gtk.org/gdk4/method.FrameTimings.get_presentation_time.html). The report requires a same-timestamp, hardware-clocked `wp_presentation_feedback.presented` event with vsync on the monotonic clock (see [GTK's Wayland feedback implementation](https://github.com/GNOME/gtk/blob/4.24.1/gdk/wayland/gdkwaylandpresentationtime.c)). It rejects missing, reordered, or coalesced frames. These are compositor-reported presentation timestamps, not a camera measurement of panel pixels. If callback or storage names change, move the diagnostic spans to the new boundaries without moving the input or presentation endpoints.
