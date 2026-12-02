# Portrait upscaling

Wild ARMs 5 uploads menu faces as 128×54 PSMT8 sprites, dialogue faces as
128×128 sprites, and the larger Asgard menu portrait as 256×128. At a 4K
window, the original nearest-neighbour read makes those source pixels highly
visible. The renderer now recognizes these sprite sizes and samples local
upscales of the game's own textures inside the same draw rectangles. Text,
panel borders, and 3D materials are unaffected. Both EXACT and GS use the
same portrait sampler. A portrait absent from the local cache uses a bounded
cubic reconstruction of its original source texture.

The local cache currently contains ten distinct textures found in the
available save-state collection: the six party menu faces, Asgard, dialogue
faces for Dean and Avril, and a sepia dialogue character. Menu art was
restored at 4×, except Asgard at 2×; dialogue art was restored at 2×. The
source textures and restored images remain in ignored `work/portraits/` and
are not part of the repository or game archive. The cache is loaded at
startup by `tools/start_game.ps1` when present. The open game process needs a
new launch to load it.

## Collect more portraits from a save state

Download the official
[waifu2x-ncnn-vulkan Windows release](https://github.com/nihui/waifu2x-ncnn-vulkan/releases)
and place it under `work/portraits/waifu2x/` (the refresh script also accepts
`--waifu2x` to point elsewhere). Then run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/collect_portraits.ps1 `
  -State work/path/to/report.state `
  -Card work/path/to/report.state.ps2 `
  -Frame 77905 `
  -Name new-dialogue
```

The tool replays a few frames without taking input focus, dumps each detected
portrait at the draw that uses it, converts the indexed texture and its
palette, upscales the existing artwork, and rebuilds
`work/portraits/cache/portraits.bin`. It also saves a matched EXACT/GS
capture. `PS2_DUMP_PORTRAITS_DIR` and `PS2_TRACE_DRAWS` are set only for that
diagnostic replay. Neither dump mode nor the external upscaler runs during
normal gameplay. The generated cache matches each portrait by source texels
and palette rather than by transient VRAM address, which is reused by many
characters.

To rebuild from already collected dumps:

```powershell
python tools/refresh_portrait_cache.py
```

## Validation

Matched 3840×2160 captures of the Black Box party menu and the current Avril
dialogue show the restored art in EXACT and GS, with unchanged portrait
rectangles. The party menu and Celestial Peak dialogue also passed their
300-presentation, five-second paired replays. The remaining portraits in
unvisited story scenes need to be collected from additional states; the
source-based fallback handles them until they are cached.
