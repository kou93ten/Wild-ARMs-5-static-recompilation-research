# Next implementation phases

The current build can replay tested field, menu, and battle scenes with a native exact-resolution scene renderer and a GS comparison path. It has a 36-sequence visual regression suite, scripted movement, targeted HUD checks, and opt-in CPU/GPU frame diagnosis. These are checkpoint results, not full-game validation.

## Phase 1 — finish the renderer and stabilize 60 FPS

**Goal:** make the current Windows build visually consistent and frame paced across a much broader set of gameplay, including areas not covered by the existing F9 states.

1. **Expand reproducible coverage.** Create local test saves for new fields, world-map views, menus, cutscenes, and battles. Record scripted movement, camera turns, transitions, and attack sequences. Keep game data and states under ignored `work/` paths. Capture at least five seconds and consecutive presented frames for each dynamic scenario.
2. **Resolve draw differences at their source.** Pair native exact and GS output at 720p, 1080p, and 4K. Trace texture, CLUT, blend, depth, offscreen copy, and HUD state for each missing or unstable effect. Keep GS preservation tied to the specific effect and its bounds; document every intentional full-frame fallback. Check output at 4:3, 16:10, 16:9, and 21:9 where the camera or HUD changes.
3. **Diagnose and remove frame-time spikes.** Use the opt-in performance workflow on the same scripted scenarios after warmup, measuring real CPU/GPU use, command-buffer time, render-thread stages, and the frame-time timeline for at least five seconds. Prioritize the stage responsible for each dip; compare before and after on the same hardware, resolution, and input. Normal launcher runs keep this telemetry disabled.
4. **Grow the regression gates.** Add newly fixed scenes to the batch checker, including temporal checks for flicker and camera synchronization. Run the existing 36 sequences and the text/HUD checks after renderer changes.

**Exit gate:** the expanded field, battle, menu, and transition matrix has no unexplained native/GS alternation, missing effects, or unbounded screen-wide fallback. On the measured reference hardware, representative battles and fields hold the current 60 FPS target without repeated frame-time excursions beyond the 16.67 ms budget; any loading or compilation spikes are identified separately. Results include CPU/GPU timelines and paired frame evidence.

## Phase 2 — complete playability and prepare a reproducible release

**Goal:** move from checkpoint research to a build another owner of the game can set up, play, save, and test through the full campaign.

1. **Complete a native playthrough.** Track field-to-battle-to-field transitions, world map, dialogue, movies, rewards, menus, audio, and ordinary saves. Fix the earliest reproducible game-state divergence. Exercise long sessions, restart/reload, multiple characters, and late-game content. Preserve regression states for each fixed failure.
2. **Make setup portable.** Remove local drive paths from launch/build scripts, accept a user-selected disc image, verify the supported disc revision, build from the pinned upstream source plus project patch, and package only code and generated binaries that may be distributed. Keep the ISO, BIOS, extracted assets, memory cards, and test states out of the repository and release.
3. **Finish player controls and display settings.** Move developer-only visual choices into persistent settings with clear defaults: exact or GS comparison renderer, aspect, display mode, output size, and backing scale. Validate keyboard/controller mapping, dead zones, audio, save location, and restore behavior. The single batch launcher remains the development entry point until the in-game settings and installer replace it.
4. **Validate platforms and frame targets.** Run the aspect/display matrix and performance suite on Windows, then build and test a real Linux GPU/controller setup. Separate simulation timing from presentation before enabling an optional 120 FPS mode. Verify animation, input, audio, pacing, and CPU/GPU headroom at 120 FPS; a 60 FPS trace alone is not sufficient.

**Exit gate:** a complete native playthrough and save/reload cycle pass on the supported disc revision, the new setup works without developer-specific paths or included game data, the expanded visual/performance suites pass, and Windows plus the intended Linux target are tested. A 120 FPS option ships only if its separate correctness and frame-time gates pass; otherwise 60 FPS remains the supported target.

Optional ray-traced lighting follows a stable scene/material representation and the playability gates above. It is a separate graphics milestone, not a prerequisite for a correct native release.
