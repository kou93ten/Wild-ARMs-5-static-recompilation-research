# Local visual checkpoint collection

The diagnostic catalog in `visual_validation_catalog.json` keeps only paths,
hashes, and input schedules. Native states, matching memory cards, the disc,
and all frame captures stay outside Git. The runner verifies both hashes before
launching a scenario, uses a scratch copy of the card, and records 300 paired
Exact/GS presentations at the current 60 FPS target.

| Checkpoint group | Distinct content | Automated route |
| --- | --- | --- |
| Early F9 field and menus | Area 04 forest and dialogue, status and equipment screens, early battle effects | Static and moving Exact/GS sequences; explicit GS-only status menu expectation |
| Celestial Peak pause menu | Six illustrated tiles, including the selected tile with a formerly visible dark vertical edge | 300-frame paired replay plus a numeric edge-contrast check that rejects the original seam |
| Celestial Peak Status detail | Selected Status label, Dean and Original Commands text, translucent panel with a rotating model behind it | 1920×1080 five-second paired replay; glyph-seam contrast and native-panel checks; matched 4K captures of the model behind the shade |
| Celestial Peak sky dialogue | Dean's dialogue against a bright blue sky, with no save point visible | Five-second Exact/GS replay; requires high-resolution sky inside the former rectangular patch while preserving the dialogue panel |
| Capo Bronco equipment and Black Box items | Other character, item, stat, and controller-label layouts using the menu glyph texture ring | Separate 1920×1080 five-second paired replays; comparison against their earlier builds |
| Black Box Area 01 | Late-game save point, new room art, level-100 save with all Ex.Keys and extensive badges according to the source save description | Walk forward from a genuine in-game loaded save; check the save-point halo every frame |
| Black Box Area 02 | Different late-game room, walls, vessels, lighting, encounter-enabled field | Scripted camera sweep from a state reached through the Area 01 doorway |
| Black Box Duel battle | Different enemies and late-game party stats | In-game Duel Sign encounter from Area 02; paired battle sequence |
| Black Box party menu | Six level-100 characters plus Asgard; their HP/MP and 3,013,946 Gella are visible | Circle from the late-game Area 01 state; direct reload of the derived menu state |
| Black Box items menu | Teleport Orb, Exodus Orb, Giant's Ocarina, 99 Tents, 99 Nectar, Blank Medium, apples and Dragon Fossils are visible | Cross from the party menu; direct reload of the derived items state |
| Early Area 01 | A separate level-1 public save, village path, buildings and NPCs, with much earlier story and inventory | In-game title-menu load into a native checkpoint; five-second scripted walk toward the village |
| Edited early world map | Level-1 Dean and early inventory in Southwest Filgaia | Transplant the world-map spawn from an F9 game save into the early save; in-game load, scripted walk, and paired render check |
| Edited three-character world map | Rebecca, Dean, and Avril at levels 4/4/3 in Southwest Filgaia | Transplant the same spawn into a later F9 save; in-game load, scripted walk, and paired render check |
| Edited late forest | Six level-100 characters and late items in the earlier Area 07 forest | Transplant the F9 forest spawn into the late save; in-game load, scripted walk, and paired render check |
| Edited early forest | Level-1 Dean and early inventory in Area 07 | Transplant the F9 forest spawn into the early save; in-game load and scripted walk |
| Edited early Black Box | Level-1 Dean and early inventory in late-game Black Box Area 01 | Transplant the late save's field spawn into the early save; in-game load and scripted walk |
| Edited early Area 04 | Level-1 Dean in the F9 forest room with the chests | Reuse place 7, set room 3, and take coordinates from the live F9 state; in-game load and scripted walk |
| Edited early Black Box Area 02 | Level-1 Dean in the late-game red chamber | Reuse place 29, set room 1, and take coordinates from the scripted Area 02 state; in-game load and scripted walk |
| Edited late Area 08 | Six level-100 characters and late items in a further forest path | Reuse place 7, set room 7, and take coordinates from a separate F9 field state; in-game load and scripted walk |
| Edited late forest Area 01 | Six level-100 characters and late items in the opening forest path | Reuse place 7, set room 0, and take coordinates from a field F9 state with no card save for that room |
| Edited late western world map | Six level-100 characters and late items on a distinct western Filgaia path | Reuse place 61 / room 0 with coordinates from the W01 F9 camera state; in-game load and scripted walk |

The menu-glyph change was also compared at matched 1920×1080 frames in seven
existing states: early status and equipment, Black Box party and items,
forest dialogue, Sol Niger analysis, and a Black Box battle. The new Status
scenario checks that the old long glyph stroke is absent and that the model
continues through the translucent panel. The equipment scenario checks the
text region against GS so panel compositing cannot make labels grainy.

The sky-dialogue scene exposed a broad save-glow brightness check that treated
blue sky as an unrendered glow, exposing a rectangular GS-resolution patch.
It now accepts only green or neutral glow-like pixels over a non-blue backdrop
until effect geometry provides bounds; the bounded path also keeps the blurred
fringe. Dialogue GS bounds follow the visible panel rather than including a
strip of sky above it.
The Black Box Area 01 walk checks that the blurred fringe at the save point
still survives this narrower rule.

The western world-map walk exposed a renderer defect that the older saves did
not: a 16×16 map particle reused the battle light's texture base and caused a
broad bright patch in Exact output. Constraining that GS-preserved battle light
to its observed 256×256 texture and blend state reduced the offending frame's
temporal residual from 52.0 to 3.0 and its spatial luminance error from 26.8
to 6.1. The 300-frame scenario now guards that transition.

The late-game source is the local `wild-arms-5-20396.zip`/PSV from the public
GameFAQs archive. Its description says “before point of no return,” level 100,
all Ex.Keys, Sheriff Stars, and many badges. The Black Box
states were reached by loading the late-game save in the game's own menu and
then moving through the Area 01 doorway; story progress and item bytes were
not patched. The Area 02 encounter was triggered using the game's Duel Sign.
The party and items states were created by scripted Circle and Cross presses,
then independently reloaded with copies of the matching card. Their local
manifests record those inputs and the observed content.

The early Area 01 state comes from the separate `wild-arms-5-19567.zip` PSV.
It was imported into its own card and loaded through the game's title menu.
The headless boot needed `PS2_EE_LIVE=1` to translate an uncovered game-code
window; the resulting native state reloads directly. Its local manifest and
card hashes distinguish it from the late-game save. This is different story
and party progress, although Area 01 itself was present in older F9 captures.
The Black Box rooms and the edited forest Areas 01 and 08 broaden field
coverage beyond the original F9 catalog.

## Make a variant from existing saves

`tools/create_wa5_save_variant.py` edits a **copy** of an existing PS2 memory
card. It keeps the source save's story, party, equipment, and inventory, and
copies a verified field spawn from a donor save on another card. The spawn has
a place ID at `0x23d0`, a separate room index at `0x23d4`, and player position
at `0x23b0`. An F9 Area 07 save, for example, is place 7 / room 6; the live F9
Area 04 state is place 7 / room 3. The late Black Box save is place 29 / room 0;
the doorway state in Black Box Area 02 is place 29 / room 1. The editor changes
the matching location label and recomputes the game's 16-bit checksum, then
rebuilds and validates the memory card's ECC. The checksum formula, verified
against six independent payloads, is CRC-HQX over bytes 4 onward with seed
zero, XOR `0xCB98`. The source cards are never modified. For example, with
local cards present:

```powershell
python tools/create_wa5_save_variant.py `
  --card work/visual-scenarios/early-area01/card.ps2 `
  --slot BASLUS-21615WA121000 `
  --donor-card work/native-play/20261112-175240-a58030/reports/2026-11-12_18-10-52_f260123/report.state.ps2 `
  --donor-slot BASLUS-21615WA121002 `
  --name early-forest-candidate `
  --output-dir work/visual-scenarios/early-forest-candidate
```

Using the same donor with `--room-id 3 --position 2737.5413 1500
-1348.3329` reaches the distinct Area 04 forest room. These coordinates were
read from the live F9 Area 04 state, not guessed from the room number.
`--donor-state PATH_TO_FIELD_REPORT.STATE` reads the place, room, and position
directly from a PS2STATE v9 field checkpoint, making the explicit overrides
unnecessary. Regenerating the Area 08 card this way produced the **same card
SHA-256** as the card made from the extracted room/position values. A dialogue
state with zero player coordinates is rejected before a candidate is written.
The F9 inventory JSON supplies the correct `state` and matching `card` paths;
choose a visible field row with a nonzero `player_xyz`, then pass its `state`
as `--donor-state` and a save-bearing card as `--donor-card`.

The output has an isolated `card.ps2`, edited `save.bin`, and provenance
`manifest.json` under ignored `work/`. A 10 KB donor payload may also be given
with `--donor-save`. `--position X Y Z`, `--place-id ID`, and `--room-id ID` permit exploratory
spawns, but their output is only a candidate. A valid checksum proves the save
loads; it does not prove that the coordinate is on walkable terrain. For
an automated in-game load, pass that card to
`pwsh -NoProfile -File tools/run_native_checkpoint.ps1 -Scenario saved-field -CardSource <candidate-card> -Frames 5700 -SaveStateAt 5600 -FrameAt 5700 -Aspect '16:9' -LiveEE`.
The `-LiveEE` option covers game code the static translator has not yet
translated. Inspect the frame and save the resulting native
state with the matching card before adding the pair to the catalog.

For example, changing the late Black Box save's place ID from 29 to 30 reached the
previously unseen Puzzle Box map but dropped Dean outside the playable area.
Likewise, guessing adjacent IDs for an F9 Area 04 position produced black
rooms. Those candidates are **excluded** from the visual catalog. Add a fixture only
after the game loads it, the area and roster are inspected, movement succeeds,
and a 300-presentation Exact/GS comparison passes with independent GS anchors.

This lets the suite combine an early one-character save, a three-character F9
save, and a late six-character save with different verified field spawns. It
does not invent story flags or inventory entries: those remain from the source
save. New party or item combinations therefore require a source with those
values, or a separately verified edit to their still-undocumented fields.

Two additional W01 shore states exercise previously unseen terrain within
that map; they change only the verified player position in a copied native
state. They do not count as new map or story coverage. The W03 Shell Worm
checkpoint comes from a PCSX2 hybrid state with a different battle scene, but
its current Exact HUD is visibly corrupted and the return to field stays
black. Keep it as a separate investigation fixture; a paired GS comparison
cannot certify the imported machine state as an ordinary save.

Run `pwsh -NoProfile -File tools/inventory_visual_states.ps1` to inspect the
local F9 contact sheet. Its JSON inventory now exposes place, room, and live
player coordinates for each state, so a field without its own memory-card
save can still supply a candidate spawn. Menu, dialogue, and battle states can
have a zero or stale player position; use visible field states as coordinate
donors. Run `python tools/visual_validation.py preflight` and
`python tools/visual_validation.py status` to see which catalog fixtures and
five-second results are actually present. The ordinary batch launcher does not
enable any of this diagnostic capture.
