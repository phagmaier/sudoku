# Hyprland filing notes: cold GTK surface latch to presentation

Use these measurements to write a [Bugs – Renderer discussion](https://github.com/hyprwm/Hyprland/discussions/categories/bugs-renderer), not a GitHub issue. Hyprland's [report template](https://github.com/hyprwm/Hyprland/blob/main/.github/DISCUSSION_TEMPLATE/bugs-renderer.yml) requires the reporter's own words; these are evidence and reproduction steps, not text to submit verbatim. Regression status: unknown; no older compositor baseline.

## Environment

- NixOS; Hyprland `0.57.2` (`11cbc6c577b84ffb1edf4df3fc5b6128c3ae6947`), Aquamarine `0.16.0`; Intel i915. Rechecked on Linux `7.3.7`, PCI ID `8086:3e98`, with one DRM device.
- Samsung C32F391 on HDMI-A-1, 1920×1080 at 60 Hz, scale 1, VRR off, no tearing or direct scanout. Windowed GTK 4.24.1, GSK Vulkan, 1876×1010 tile; fresh HDD-backed Btrfs state on each launch.
- “Default” means the workstation's normal settings, not a stock Hyprland config. `windowsIn`: enabled, `spring:easy`, speed `4.1`, `popin 87%`; `workspacesIn`: enabled, `almostLinear`, speed `1.21`, `fade`. Both leaves are restored. Current `render:new_render_scheduling` and `render:async_commit` are unset and report `false`.

## Cold reproduction

1. Use the [packaged Sudoku and matching probe at `48083b94d9`](https://github.com/phagmaier/sudoku/tree/48083b94d9) on the display and tile above. Quit any running Sudoku first. The runner switches to a disposable workspace, moves the pointer and injects input; leave focus alone during the run.
2. From that checkout in the active Hyprland session, run the commands below. The runner makes fresh disk-backed state, uses the normal `ready` signal with no added warm-up, checks the board state and waits for feedback after each input. One cycle measures seven actions, starting with a click on r1c1 and Right back to r1c2.

   ```sh
   export HYPRLAND_INSTANCE_SIGNATURE=$(hyprctl instances -j | jq -r '.[] | select(.wl_socket == env.WAYLAND_DISPLAY) | .instance')
   package=$(nix build --no-link --print-out-paths .)
   for run in 1 2 3 4; do
     GSK_RENDERER=vulkan nix shell --inputs-from . nixpkgs#grim nixpkgs#wtype nixpkgs#wlrctl \
       -c python tests/wayland_latency/run.py record "$package" idle 1
   done
   ```

3. Compare input request → hardware-clocked, vsynced `wp_presentation_feedback.presented` against two refresh intervals (~33.33 ms). This measures compositor-reported presentation, not physical input or panel pixels. The command records client-side timings; the joined file adds compositor and kernel probes.

The default idle trace had **15/28** within two intervals; the first Right action missed in all four launches (**37.790–47.805 ms**). Real HoDoKu refill is not needed to observe the idle delay. For the separate active-refill diagnostic, the same `record "$package" refill 1` sequence ran in two fresh launches with only `windowsIn` disabled: **6/14** within two intervals, all active at input. This diagnostic is not the acceptance workload. Disabling `windowsIn` improved the short-run idle render-start tail but did not remove it under active refill; disabling `workspacesIn` removed neither tail. See [the controls](wayland-input-latency.md#isolating-the-startup-animations).

## Attachment and timing evidence

[Download the 42-row joined CSV](https://raw.githubusercontent.com/phagmaier/sudoku/92af8fcf6b/docs/research/wayland-cold-presentation-trace.csv). All times are monotonic microseconds relative to the virtual input request. The join matches surface commit and acquire point to the syncobj wait and surface latch, then matches the atomic submit cookie to Aquamarine's pageflip and the Wayland presentation timestamp. The pageflip callback entry is a separate field, not the presentation timestamp. If attaching `hyprctl systeminfo -c` as requested in the [filing guide](https://github.com/hyprwm/Hyprland/discussions/9853), review it for private paths and configuration first.

Default idle run 1, Right: handler returned at **1.653 ms**, client committed at **17.351 ms**, surface latched by **22.082 ms**, first render began at **30.533 ms**, DRM atomic submit at **31.017 ms**, presentation at **47.805 ms**. The latch (`CWLSurfaceResource::commitState`) is an **upper bound** on buffer-readiness time, not the fence signal. The **8.452 ms** latch → render span is therefore a **lower bound** on the wait after readiness.

| Late frames only | n | Latch → render median (range), ms | Render entry → DRM submit median, ms | DRM submit → presentation median (range), ms |
| --- | ---: | ---: | ---: | ---: |
| Idle, normal settings | 13 | 8.627 (7.350–13.740) | 0.582 | 16.663 (16.476–16.788) |
| Active refill, only `windowsIn` off | 8 | 9.742 (5.996–14.100) | 0.557 | 16.675 (16.634–16.730) |

No other render or submit was observed between latch and the render that displayed it. A submission from *before* the latch could still be in flight. Fast render entry → ioctl does not bound GPU completion. The ~one-refresh ioctl → presentation gap alone does not prove that KMS missed an eligible vblank. Separate [GTK frame-clock probes](wayland-input-latency.md#isolating-the-startup-animations) show that after disabling `windowsIn`, the pre-commit wait on sampled idle misses was mainly before `before-paint`, not painting.

## Upstream triage and next trace

- Closest report: [Hyprland discussion #15614](https://github.com/hyprwm/Hyprland/discussions/15614). That is sustained half-rate EGL on NVIDIA, with a proposed explanation involving rendering immediately on the pageflip before a client can commit. It is not this cold GTK/i915 trace and does not establish a shared cause. [#16567](https://github.com/hyprwm/Hyprland/issues/16567) is stale GTK Vulkan popover damage until something forces a redraw, not a measured single-frame delay.
- Hyprland's [one-vblank scheduling fix #15404](https://github.com/hyprwm/Hyprland/pull/15404) is already in 0.57.2, and Aquamarine [#312](https://github.com/hyprwm/aquamarine/pull/312) is already in 0.16.0. The [frame timing draft #15755](https://github.com/hyprwm/Hyprland/pull/15755) fails `git apply --check` against clean 0.57.2 source, including `Monitor.cpp` and `MonitorFrameScheduler.cpp`. A nested compositor uses a different output path and cannot validate the physical i915 pageflip interval.
- The [follow-up trace](wayland-input-latency.md#a-previous-pageflip-gates-the-first-render) on normal settings resolves the timing questions for the five captured misses. The surface requested a frame promptly after latch, but all five renders started inside the older in-flight flip's completion callback. The new ioctl made the next consecutive vblank; its KMS input fence signaled and the pipe update completed before that vblank. [Download the 14-row flip-gate CSV](https://raw.githubusercontent.com/phagmaier/sudoku/c7318552050b6b3604da0a1ff3a98c8404dfd412/docs/research/wayland-flip-gate-trace.csv).
- Candidate check: [Hyprland 0.57.2](https://github.com/hyprwm/Hyprland/releases/latest) and [Aquamarine 0.16.0](https://github.com/hyprwm/aquamarine/releases/latest) are still the latest releases. In [Hyprland main at `c67d43f`](https://github.com/hyprwm/Hyprland/blob/c67d43fcccce7b6dfdbbcf8b2c9e5826ef3c6a43/src/output/MonitorFrameScheduler.cpp), the scheduler changes the clock and config type, but still calls `renderMonitor` from `onFrame` with `new_render_scheduling` off. `CDRMOutput::scheduleFrame` and `CDRMBackend::handlePageFlip` are identical in [Aquamarine main at `1bd2a60`](https://github.com/hyprwm/aquamarine/blob/1bd2a6081e23/src/backend/drm/DRM.cpp) and [0.16.0](https://github.com/hyprwm/aquamarine/blob/v0.16.0/src/backend/drm/DRM.cpp). [#15755](https://github.com/hyprwm/Hyprland/pull/15755) is still an open draft. No maintained change to the observed gate was identified; no new compositor was run.
- Question for upstream: is there a testable render-deadline revision that delays rendering long enough to include the late-latched damage in the earlier frame without missing its intended vblank? The trace locates the wait but does not establish a safe render deadline. The reporter must write and submit the discussion; it has not been filed.
