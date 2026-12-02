# Wild ARMs 5 native PC research

An experimental Windows native build of **Wild ARMs 5** (North American PS2 release), built on [ps2-native-recomp](https://github.com/exoteric33/ps2-native-recomp). The project investigates game compatibility, exact-resolution 3D rendering, widescreen presentation, text and HUD quality, frame pacing, and reproducible visual diagnosis.

**Status: active research, not a packaged release.** The current developer build reaches and can be replayed through tested field, menu, and battle scenes. That is not a claim of a complete playthrough or compatibility in every area. Most testing is on Windows with specific saved states; Linux and a full-game validation remain open.

## Current progress

| Area | Current state |
| --- | --- |
| Native execution | The pinned recompiler/runtime plus the project patch runs the tested scenes. Scripted input, save-state capture, and ordinary memory-card saves support repeatable debugging. |
| Rendering | An exact-resolution native scene path is compared frame by frame with the GS renderer. Selected effects still need bounded GS preservation where native composition cannot yet reproduce them. Field camera motion, battle lighting, and the Sol Niger model's additive material pass have regression coverage. |
| Display and input | Window, borderless, and fullscreen modes; aspect choices including widescreen; keyboard/controller mappings; and output-dependent render scale are implemented in the development build. |
| Text and HUD | Original game glyphs, outlines, compass art, Force Level display, and controller pictograms are sampled at the presentation scale. Portraits found in local saves can be restored from their original textures and drawn at their existing size. |
| Performance diagnosis | An opt-in workflow records at least five seconds of gameplay, frame times, CPU/GPU use, and per-frame rendering costs. Battles target 60 FPS today; higher targets, including 120 FPS, are future work. |
| Automated visual checks | Scripted field and battle replays, paired GS/native screenshots, text/HUD frame checks, and a 36-sequence renderer regression suite across 720p, 1080p, and 4K. These checks cover recorded scenarios, not the entire game. |

The [next two implementation phases](IMPLEMENTATION_PLAN.md) cover broader visual and performance validation at 60 FPS, then a full playthrough, portable setup, platform checks, and a separately validated optional 120 FPS mode.

## What is in this repository

- `tools/`: replay, capture, comparison, performance, save, and build-support scripts.
- `patches/ps2-native-recomp/current-runtime.patch`: the complete current runtime delta against upstream commit `b1af7232b3200b12fbb8135ba583364c992f0aa5`.
- `patches/ps2-native-recomp/additions/`: two new runtime files not present in upstream. The RenderDoc API header retains its MIT notice.
- `patches/ps2-native-recomp/0001-*.patch` through `0011-*.patch`: earlier focused investigation patches. **Do not apply these on top of `current-runtime.patch`**; their changes are already represented in the current snapshot.
- `Play Wild ARMs 5.bat`: the single developer launcher for renderer, aspect, display, scale, start state, and save-card choices.

The upstream runtime source is cloned into the ignored `external/` directory. The patch is the versioned record of this project's runtime changes; generated builds and extracted game files stay local.

## Preparing the source

On Windows, with Git and PowerShell installed, run from the repository root:

```powershell
.\tools\bootstrap_upstream.ps1
```

This checks out the pinned public upstream commit under `external/ps2-native-recomp`, applies `current-runtime.patch`, and copies the two additional source files. It refuses to overwrite an existing checkout. To verify against a different checkout location, pass `-Target`.

The native game build still requires the user's own PS2 disc image and the upstream toolchain and translation steps described in [ps2-native-recomp's documentation](https://github.com/exoteric33/ps2-native-recomp#readme). Local captures and saved states used by the diagnostic scripts are not distributed here, so the visual suites need user-supplied test states before they can run elsewhere.

## Launching the developer build

Edit the settings at the top of [Play Wild ARMs 5.bat](Play%20Wild%20ARMs%205.bat), then double-click it. The defaults resume the newest F5/F9 state using the experimental exact-resolution scene, 16:9 borderless output, automatic GS backing scale, and the portable save archive. Set `RENDERER=GS` for the integer-scaled comparison renderer. Borderless uses the current desktop resolution; `WINDOW_WIDTH` and `WINDOW_HEIGHT` apply to Windowed and Fullscreen. `START_MODE` chooses Title, Latest, or a specific Report; `CARD_MODE` chooses Archive, the state's Matching card, a Persistent raw card, or a specified Source card.

Run `"Play Wild ARMs 5.bat" --dry-run` from Command Prompt to preview the selected state and native command without starting the game. Performance telemetry remains opt-in through the diagnostic tools; the ordinary launcher does not enable it. The launcher still relies on a local build and a configured disc path, so it is not yet a portable installer.

## Automated visual validation

The opt-in [visual scenario catalog](visual_validation_catalog.json) identifies local state/card fixtures by hash. With the local build and disc configured, run `python tools/visual_validation.py preflight` to check all fixtures, `python tools/visual_validation.py run area07-save-orb` for one five-second paired Exact/GS sequence, `python tools/visual_validation.py run-missing` to capture only scenarios lacking current-build evidence, or `python tools/visual_validation.py run-all` to recapture everything. Use `python tools/visual_validation.py analyze area07-save-orb PATH_TO_CAPTURE_JSON` to recheck saved frames without launching the game. Each full run also replays three short independent GS anchors to confirm the paired reference, then losslessly compresses the PNG evidence. Run `python tools/visual_validation.py status` for the current coverage matrix; missing fixtures, absent evidence, and failures have separate verdicts. The runner scripts input and writes captures, a frame-by-frame checker log, a temporal-difference CSV, and a local side-by-side review page under ignored `work/visual-validation/`. Large captures go beside the configured disc under `visual-validation-evidence/` by default; set `WA5_VISUAL_CAPTURE_ROOT` to choose another location. This diagnostic workflow does not use desktop automation or change the ordinary launcher.

Run `pwsh -NoProfile -File tools/inventory_visual_states.ps1` to index local F9 checkpoints and build a contact sheet for selecting varied areas and menus. The catalog includes a forest field, dialogue, status menu, equipment menu, moving camera, save effect, battle effect, and a [five-second rotating Sol Niger model check](docs/SOL_NIGER_MODEL_VALIDATION.md). It also covers a scripted walk and camera sweep in late-game Black Box Areas 01 and 02, a Duel Sign battle reached from Area 02, and separate party and items menus. A second public save supplies a level-1 Area 01 walk. `tools/create_wa5_save_variant.py` can transplant a verified field spawn from one memory-card save into another, preserving the source party, items, and story while rebuilding the game checksum and card ECC. The edited fixtures now cover several forest rooms (Areas 01, 04, 07, and 08), two Black Box rooms, and separate world-map regions with level-1, three-character, and six-character saves. The F9 inventory also records live place, room, and position values, allowing a state in a room without a card save to provide a candidate spawn. The [checkpoint collection notes](docs/CUSTOM_STATE_CATALOG.md) give the command and validation limits. The catalog stores paths and hashes only; the states and matching memory cards stay local. The status and late-game menus are intentionally GS-only while a scene is not ready, which their scenarios verify explicitly.

The `celestial-peak-pause-tiles` scenario replays the pause menu for five seconds and checks a tile-edge contrast that catches long vertical filtering seams. The pause menu currently uses the GS path in both renderer modes, so its paired images alone would not catch that shared defect.

The `celestial-peak-status-glyphs` scenario checks another seam source: menu glyphs uploaded into 16×16 or 32×32 allocations whose draw UVs extend past the allocation. It also verifies that the translucent menu panel keeps Exact scene pixels behind its shade. The `capo-bronco-equipment-hires` and `black-box-items-hires` scenarios exercise related menu text at 1920×1080.

The `celestial-peak-sky-dialogue` scenario replays a bright outdoor sky behind dialogue. It checks that save-point glow retention does not turn the sky into a rectangular GS patch and that the dialogue panel remains intact.

The [portrait upscaling workflow](docs/PORTRAIT_UPSCALING.md) extracts menu and dialogue art from local save-state replays, restores the original textures, and builds a local cache used by both renderers. Generated artwork stays out of Git.

Run `python tools/visual_validation.py performance area07-save-orb --repeats 3` for paired Exact/GS CPU, GPU, and frame-time diagnosis from the same catalog input. The performance command measures at least five seconds after warmup in each renderer and links the per-frame timelines and likely causes in its report. The visual capture itself is not an FPS benchmark.

The [implementation plan](IMPLEMENTATION_PLAN.md) describes how to grow this checkpoint collection into wider renderer, playability, and platform gates.

## Game data

**No ISO, ROM, boot ELF, BIOS, memory card, save state, extracted archive, or generated game binary is included.** Supply your own legally obtained copy of the game. The repository's ignore rules also keep local captures and toolchains out of Git.

This is an independent research project and is not affiliated with Sony, Media.Vision, or the game's publishers. The upstream recompiler is separately maintained and retains its own MIT license.
