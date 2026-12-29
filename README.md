# pst-ee-forever-assets

The big art and data files for [PST EE Forever](https://www.nexusmods.com/planescapetormentenhancededition/mods/27),
kept as plain files so they can live in git. A GitHub Action zips them back into the
downloads on every push.

**Showcase & documentation site:** <https://b5635.github.io/pst-ee-forever-assets/>
(published from this repository's `docs/` folder; see [the website](#the-website) below)

![The showcase site: hero area picture, before/after sliders and sprite strips](docs/assets/img/site-preview.jpg)

The site is a static archive of what the packs contain. [`tools/site/render.py`](docs/ADD_ASSETS.md) renders every
picture: the "original" side comes from the games' own files, the rebuilt side from this repository. The exceptions are
portraits, paperdolls and faces. Those come from the upscaled masters the packs were built from, because the packed
files use DXT5 texture compression and its 4x4 blocks show at browser size. Nothing is hand-edited.

## Asset categories

| Pack folder | Zip | What it is | Needs |
|---|---|---|---|
| `packs/lighting` | `pst_forever-lighting.zip` | Lighting maps of all 123 areas and depth maps of 1,154 creature sprites, plus 680 for the eight character maker heroes, and height/normal/AO streams | Dynamic lighting |
| `packs/hd-areas` | `pst_forever-hd-areas.zip` | All 123 area tilesets at x4, doors included | HD areas (split in two parts) |
| `packs/hd-creatures` | `pst_forever-hd-creatures.zip` | 1,157 creature sprites at x4, plus 680 for the eight character maker heroes | HD creature sprites (split in three parts) |
| `packs/hd-effects` | `pst_forever-hd-effects.zip` | 237 spell effects and 107 area animations at x4 | HD spell effects and area animations |
| `packs/hd-portraits` | `pst_forever-hd-portraits.zip` | Portraits 600x600 (was 150x150), paperdolls redrawn, faces 3x and smoother; the eight character maker heroes too | HD portraits and paperdolls |
| `packs/pst-encounters-hd-areas` | `pst_encounters-hd-areas.zip` | Planescape Torment Encounters mod: HD ambush maps | Encounters mod |
| `packs/pst-encounters-hd-creatures` | `pst_encounters-hd-creatures.zip` | Planescape Torment Encounters mod: HD sprites of its new creatures | Encounters mod |
| `packs/pst-encounters-lighting` | `pst_encounters-lighting.zip` | Encounters mod: depth maps of its creatures and lighting of its ambush maps, for Forever's lighting | Encounters mod |
| `stash/pst-encounters-hd-sprites` | (none) | Encounters HD sprites upscaled but not used by the mod yet. Kept so the GPU time isn't lost; never packed | — |

Each zip unzips into the game folder: `packs/<name>/pst_forever/...` is `<game>\pst_forever\...`.
`manifests/<name>.json` keeps the zip's file order, stored/deflated choice, dates and CRCs, so the rebuilt
zip holds the same files as the original. (The bytes of the zip file itself can differ.)

Counts per category, and what is still missing, are in `catalog/CATALOG.md` (regenerate with `catalog.bat`).

## Before and after

The site's [before/after page](https://b5635.github.io/pst-ee-forever-assets/compare.html) pairs every
rebuilt file with the game's own: a rebuilt sprite against the BAM it was rebuilt from, a tileset against
the area it replaces. Nothing is paired by filename alone. Two examples from this repository:

| Original (game's files) | Rebuilt (this repository) |
|---|---|
| ![Abishai, original](docs/assets/img/sprites/cat1absb_van.png) | ![Abishai, rebuilt](docs/assets/img/sprites/cat1absb_hd.png) |
| ![Annah, original](docs/assets/img/sprites/dat1annb_van.png) | ![Annah, rebuilt](docs/assets/img/sprites/dat1annb_hd.png) |
| <img src="docs/assets/img/portraits/stpmrt_van.png" width="300" alt="Morte portrait, original"> | <img src="docs/assets/img/portraits/stpmrt_hd.png" width="300" alt="Morte portrait, rebuilt"> |
| <img src="docs/assets/img/areas/ar0100_tiles_van.webp" width="384" alt="Area AR0100, original tiles, close-up"> | <img src="docs/assets/img/areas/ar0100_tiles_hd.webp" width="384" alt="Area AR0100, rebuilt tiles, close-up"> |

The Morte pair and the area pair are both shown at the same size: the original portrait is the game's own
150x150, the area pair is a close-up of the same 12x7 cells of the first area in the game — left at the game's
64-pixel tiles, right at the pack's 256-pixel tiles, at the same zoom. Open either area picture full size to see
the difference tile by tile. The site lets you slide, zoom and open all 170 pairs over the whole window, and the
whole map pair (all 42x30 cells) is on the [compare page](https://b5635.github.io/pst-ee-forever-assets/compare.html) too.

## In motion

Spell effects and area animations, first cycle of the rebuilt file (they are drawn additively in game; here
they sit on a dark ground):

![Fire burst, rebuilt loop](docs/assets/img/effects/s056frbl.gif)
![Ice burst, rebuilt loop](docs/assets/img/effects/s056icbl.gif)
![Anger spell, rebuilt loop](docs/assets/img/effects/s001angr.gif)

The bottom-bar faces run at up to 60 frames a second where the game had about 15;
[`animations.html`](https://b5635.github.io/pst-ee-forever-assets/animations.html) on the site shows them
beside the game's own cycles.

## The website

`docs/` is a static site: plain HTML, CSS and JavaScript, no build step, published by GitHub Pages from the
`main` branch (Settings → Pages → *Deploy from a branch* → `main`, folder `/docs`). Pages:

| Page | What it does |
|---|---|
| `index.html` | Hero, featured comparisons, party, animations, environments |
| `gallery.html` | Every rendered picture, filterable by category and first letter (only choices that have pictures are shown), with a full-window viewer: zoom, pan, slider, fullscreen |
| `compare.html` | Draggable before/after sliders; side-by-side, zoom and full size on every card |
| `creatures.html` | Party and creature sprites, plus the ones ported from Baldur's Gate II and Icewind Dale, original beside rebuilt |
| `environments.html` | A curated sample of area types — Sigil, Curst, the Mortuary, indoors and outdoors — as close-ups at full detail, with comparisons |
| `animations.html` | Spell effects, area animations and faces as loops |
| `enhancements.html` | Lighting/depth data, paperdolls, smooth faces, the Encounters packs |
| `about.html` | What the project is, how the files are built, credits, licensing |

The pictures live in `docs/assets/img/`, the catalogue of them in `docs/assets/data/gallery.json`
(`name`, `category`, `description`, original/enhanced paths, animation, tags, source, order). The same
data is committed as `gallery.js`, which the pages load directly, so the site also works opened straight
from disk.
[`docs/ADD_ASSETS.md`](docs/ADD_ASSETS.md) explains how to add pictures and entries;
`tools/site/render.py` renders them from the packs and writes the manifest;
`tools/site/check_refs.py` (run by the *Site QA* workflow on every push that touches `docs/`) fails the
build if any referenced picture is missing.

Render them yourself, if you have the mod's repository and the game:

```
D:\hires\venv\Scripts\python.exe -I tools/site/render.py all
```

## Repository layout

```
packs/       the game files, as the zips hold them (pst_forever/... trees)
packs-x2/    the same art at half size (x2), for slower PCs
manifests/   one json per pack: the zip's file order, dates and CRCs
catalog/     CATALOG.md / .json / .csv: what is upscaled and what isn't
stash/       upscaled sprites in no zip (kept, not packed)
tools/       import, pack, batch-push, catalog, the window, the site renderer
docs/        the website (published by GitHub Pages) and its pictures
.github/     the two workflows: Build release zips, Site QA
```

## Half-size (x2) packs

For PCs that struggle with the x4 art, `tools/halfsize.py` makes x2 versions of the area, creature and effect
packs. It shrinks the x4 files, so nothing gets upscaled again. A picture at x2 takes about a quarter of the
video memory.

```
python -I tools/halfsize.py --all
```

The zips land in `dist/` with `-x2` at the end of the name. They have the same files as the x4 packs, so to switch,
unzip one over the other in the game folder. You can mix them too, for example x2 areas with x4 creatures.

The unzipped x2 files are in `packs-x2/`. The release workflow doesn't read that folder: it makes its own x2 zips from
`packs/` on every build, so they always match the x4 art. Run the script again and copy the result over if you want
`packs-x2/` to catch up after an art change.

## Lighting maps without stripes

`tools/smooth_heights.py` takes the vertical stripes out of the wall heights in the lighting pack. The maps in `packs/lighting`
and `packs/pst-encounters-lighting` are already done. New or regenerated ones need it once, and running it again changes nothing. It needs numpy and zstandard.

```
python -I tools/smooth_heights.py --maps packs/lighting/pst_forever/assets/lighting --manifest manifests/lighting.json
```

`--manifest` writes the new sizes and CRCs, so the zip build accepts the changed files. For the Encounters maps, run it on
`<MAPGEN_ROOT>/lighting` after `enc_lighting.py` and before `enc_lighting_zip.py`.

## Roofs are not walls

GemRB's depth stage used to cap every wall height at the next floor pixel below it. Under a roof that floor can be the
floor behind the roof, so tall roofs were cut into hard rectangles; AR0200's Smoldering Corpse Bar cones showed it as
the lighting was on. The guard now only lifts walls the depth net left flat and no longer caps a wall to that floor.
`tools/regen_lighting.py` carries the same fixed guard, so regenerating from it does not bring the rectangles back.
On 2026-12-28 the height, normal and AO maps of 121 of the 123 core areas (AR0200 first, then the rest minus AR0609
and AR0612) were regenerated from the fixed stage, smoothed with `tools/smooth_heights.py` and packed. AR0609 and
AR0612 keep their old maps: the classic data used to regenerate has a 32-row WED there while the game uses 13 rows,
so those two need the game's own tile data. The `lights.txt` light positions and kinds were kept as they were; their
emitter heights were not recalculated. AR0200 got one optional line in its `lights.txt` (below) for the cone's normal
shading.

## Regenerating the maps

`tools/regen_lighting.py` runs the depth stage from `GEMRB_LIGHTING` on the classic game in `CLASSIC_GAME` (or `--game`),
makes the normals and AO, smooths, packs, and with `--apply` writes `packs/lighting` and the manifest. `--install` also
copies the maps into a game (`--install` alone uses `GAME_DIR`). Run it with `DEPTH_PYTHON`:

```
"%DEPTH_PYTHON%" -I tools/regen_lighting.py --only AR0200 --apply --install
"%DEPTH_PYTHON%" -I tools/regen_lighting.py --apply --install     # every area
```

`--only` and `--skip` take comma-separated area names; without them every area in the pack is processed. Staged raw maps
go to `work/lighting_regen` unless `--out` says otherwise. The tool reads the classic game's WEDs, so it skips AR0609
and AR0612 with the warning above; the other areas keep the existing `lights.txt` files and do not recompute emitters.

## Per-area normal strength

An area's `lights.txt` can add a line `normal_strength PERCENT` (0 to 100) after its `size` line. It overrides the
global `[lighting] normal_strength` for that area's background shading; areas without it use the global setting.
AR0200 has `normal_strength 40`. At the default 80 the bar's big cone showed a hard light terminator down its centre:
the normal map itself is smooth, and the line was the diffuse terminator, not a seam or a depth error. The maps are not
changed by this line. `tools/regen_lighting.py` leaves `lights.txt` alone, so the line survives a map regeneration; a
new run of GemRB's own lights stage does not write it.

## Releases

Every push to `main` that touches `packs/` or `manifests/` starts the **Build release zips** workflow. It makes a
release named `assets-<date>-<commit>` with all the zips, x2 ones included. GitHub takes 2 GiB a file at most, so
a zip bigger than that is cut into `.zip.001`, `.zip.002`. Join them before use:

```
copy /b pst_forever-hd-areas.zip.001+pst_forever-hd-areas.zip.002 pst_forever-hd-areas.zip
cat pst_forever-hd-areas.zip.* > pst_forever-hd-areas.zip
```

A commit with `[skip ci]` in the message does not start a build.

## Planescape Torment Encounters packs

The two `pst-encounters-*` packs belong to a separate mod (random BG2-style ambushes on Sigil's streets), not to
PST EE Forever. They only matter to people who use both, which is why they're their own zips. They're built in the
`pst-encounters` repo: `research/tools/mapgen/hd_pack.py` puts in only the maps and creatures the mod really uses,
and `hd_pack.py --import` runs `tools/import_zip.py` on both zips. After that, `push_batches.bat` as usual.
The window's Package tab does the same with one button ("Encounters: build both zips and import them"), and
`catalog/CATALOG.md` shows which of the mod's creatures still need upscaling.

## Updating the assets

You made new HD art, or have a new zip from `pack_release.py`?

1. `python -I tools/import_zip.py PATH\TO\NEW.zip` (or `import_zips.bat [folder]` for all of them). It works out the
   pack from the file name (`--pack hd-areas` to say it yourself), rewrites only files that changed, deletes files the
   zip no longer has, and rewrites the manifest.
2. `push_batches.bat` commits and pushes everything new.

The two together are what the main repo's `docs/ASSET_REPO.md` describes.

## Why batches

GitHub rejects a push over 2 GB, and the whole set is about 8 GB. `tools/push_batches.py` splits whatever is
new into commits of at most 1200 MB (`--budget-mb`), pushes after each one, and marks all but the last
`[skip ci]` so only one release is built. If it stops half way (network, Ctrl+C), run it again: it only
looks at what is not committed yet. `--dry-run` shows the plan. No single file may pass 100 MB; the script refuses to start if one does.

## Upscaling: catalog and window

You don't need Claude to keep the HD art going. Two things here do it:

- `catalog.bat` writes `catalog/` (`CATALOG.md`, `catalog.json`, `catalog.csv`): every area, creature BAM, effect,
  area animation and portrait of PST Forever, plus the Encounters mod's ambush maps, its ported creatures and every
  other sprite on its allowed list (`tools/enc_allowed.py`: the main page of the mod's sprite gallery), each marked
  packed, built, partial, todo or skip. `CATALOG.md` lists by group what's still missing. It takes a few seconds and only reads.
- `hires_gui.bat` opens the window:
  - **Catalog**: the same thing as a tree. Pick a category or a group, then "Upscale what's left here". Click a name
    to see the old picture next to the new one (made when you click, then kept in `.cache/preview`).
    "Upscale everything missing" runs every job that still has work, one after the other.
  - **Progress**: the running job's progress bar and time left, and per PC: health (ok, slow, failing, stuck?, idle,
    asleep, off), what its ComfyUI is working on right now, clips done and failed, average time per clip, free VRAM.
    It also follows a farm started by hand (`farm.py --detach`) through its `farm.log`.
  - **PCs**: the PCs that upscale. Check shows each one's GPU and queue. Switch PCs on and off, add or edit them,
    copy the helper scripts over, or wake ComfyUI on one. "How to add a PC" has the steps for a new helper.
  - **Upscale**: runs Forever's `farm.py`, `batch.py` or `portraits.py`, or the Encounters mod's `hd_sprites.py` and
    `hd_batch.py`, on every PC that's switched on. Stop once to let it finish the clips it's on, twice to kill it.
    Finished work is kept, so starting again carries on. "PST Encounters: every allowed sprite" upscales all
    allowed BG2/IWD sprites ahead of time, ported or not. The zips still only get what the mod uses.
  - **Package**: build and import the two Encounters zips, open Forever's pack window, import zips from a folder,
    rebuild the zips to check them, and commit and push.

Paths and PCs live in `.env`, which isn't committed because it differs per PC. Copy `.env.sample` (the main PC's
values) to `.env` and change what's different. The window saves PC changes into `.env` itself.
Besides HD art the catalog checks lighting data: Forever's area lighting maps and sprite depth maps, game files that no
download has, and for the Encounters mod the depth maps of its creatures (`launch.py enc-depth`, run with `DEPTH_PYTHON`) and
lighting maps for its ambush maps (`enc_lighting.py`, also with `DEPTH_PYTHON`). That one runs GemRB's `scenegen.py`
on the mod's loose area files and decodes their PVRZ tilesets itself, since scenegen only reads palette ones.
The upscalers run with `HIRES_PYTHON` (they need numpy, scipy and Pillow). The catalog and the window only need plain Python.
Building the Encounters .HDS files is CPU work and runs on several cores at low priority. `BUILD_CPU_PCT` (default 60)
sets how much of the CPU it may use, and it starts fewer workers when memory is short (one per 1.5 GB free).

## Tools

| Command | What it does |
|---|---|
| `tools/import_zip.py ZIP [--pack P]` | zip -> `packs/P/` + manifest |
| `tools/build_zip.py --pack P \| --all [--split MB] [--out DIR]` | pack -> zip in `dist/`, checks every CRC |
| `tools/halfsize.py --pack P \| --all [--out DIR] [--jobs N]` | x2 versions of the area, creature and effect packs, as `-x2.zip` in `dist/` (needs numpy, Pillow and zstandard) |
| `tools/aio_zip.py x4\|x2 [--out DIR]` | one zip with lighting, areas, creatures, effects and portraits, for uploading by hand (the x2 one reads `packs-x2/`) |
| `tools/push_batches.py [--budget-mb N] [--dry-run] [--no-push] [-m MSG]` | batched commit and push |
| `tools/catalog.py [--no-write] [--list KEY [--status todo,partial]]` | what's upscaled and what isn't, into `catalog/` |
| `tools/hires_gui.py` | the upscaling window (`hires_gui.bat`) |
| `tools/launch.py farm\|enc-sprites\|enc-tiles ...` | runs the upscalers with the PCs from `.env` (the window uses it) |
| `tools/settings.py` | reads `.env` on top of `.env.sample` |
| `tools/enc_allowed.py` | the Encounters mod's allowed BG2/IWD sprites, as BAMs to upscale |
| `tools/monitor.py` | reads job output and each PC's ComfyUI for the Progress tab |
| `tools/enc_stash.py [--dry-run]` | copies upscaled Encounters sprites the mod doesn't use yet to `stash/`, which is in the repo but in no zip |
| `tools/enc_lighting.py [--only AR9501,..]` | lighting maps of the ambush maps with GemRB's scenegen (run with `DEPTH_PYTHON`) |
| `tools/enc_lighting_zip.py [--import]` | `pst_encounters-lighting.zip` from the depth maps of the creatures the mod uses and the ambush maps' lighting |
| `tools/preview.py CATEGORY NAME OUT` | old and new picture of one item (the window's preview) |
| `tools/site/render.py SUBCOMMAND` | the website's pictures: `portraits`, `faces`, `sprites`, `effects`, `anims`, `areas`, `encounters`, `manifest`, `all` |
| `tools/site/check_refs.py` | fails if any picture the site or the manifest names is missing |

`.gitattributes` turns off every line-ending and diff conversion. Do not change it: it would corrupt the binaries.
Keep `core.autocrlf=false` here.

The Nexus Mods page stays the place players download from; the releases here are a mirror and a history.

## Credits and licensing

- **PST EE Forever** and the **Planescape Torment Encounters** mod belong to their author; the Nexus page linked
  above is the mod's home.
- The graphical assets are the game's own art, upscaled with an AI model (SeedVR2) across a farm of PCs; the
  lighting and depth data are built with the mod's own tools and GemRB's scenegen. *Planescape: Torment* and its
  Enhanced Edition belong to their rights holders; the pictures here document the mod and are distributed with it,
  for people who own the game. Nothing here claims the game's art is free to redistribute.
- The scripts and tools in this repository are **GPL-2.0-or-later**; see [LICENSE](LICENSE). The license
  covers the code only — the asset note above still applies to every picture and data file.

## Links

- This repository: <https://github.com/b5635/pst-ee-forever-assets>
- The showcase site: <https://b5635.github.io/pst-ee-forever-assets/>
- PST EE Forever on Nexus Mods: <https://www.nexusmods.com/planescapetormentenhancededition/mods/27>