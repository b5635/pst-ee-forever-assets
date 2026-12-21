# pst-ee-forever-assets

The big art and data files for [PST EE Forever](https://www.nexusmods.com/planescapetormentenhancededition/mods/27),
kept as plain files so they can live in git. A GitHub Action zips them back into the
downloads on every push.

| Pack folder | Zip | Needs |
|---|---|---|
| `packs/lighting` | `pst_forever-lighting.zip` | Dynamic lighting maps |
| `packs/hd-areas` | `pst_forever-hd-areas.zip` | HD areas (split in two parts) |
| `packs/hd-creatures` | `pst_forever-hd-creatures.zip` | HD creature sprites (split in two parts) |
| `packs/hd-effects` | `pst_forever-hd-effects.zip` | HD spell effects and area animations |
| `packs/hd-portraits` | `pst_forever-hd-portraits.zip` | HD portraits and paperdolls |
| `packs/pst-encounters-hd-areas` | `pst_encounters-hd-areas.zip` | Planescape Torment Encounters mod: HD ambush maps |
| `packs/pst-encounters-hd-creatures` | `pst_encounters-hd-creatures.zip` | Planescape Torment Encounters mod: HD sprites of its new creatures |
| `packs/pst-encounters-lighting` | `pst_encounters-lighting.zip` | Planescape Torment Encounters mod: depth maps of its new creatures and lighting of its ambush maps, for Forever's lighting |
| `stash/pst-encounters-hd-sprites` | (none) | Encounters HD sprites that are upscaled but not used by the mod yet. Kept so the GPU time isn't lost; never packed |

Each zip unzips into the game folder: `packs/<name>/pst_forever/...` is `<game>\pst_forever\...`.
`manifests/<name>.json` keeps the zip's file order, stored/deflated choice, dates and CRCs, so the rebuilt
zip holds the same files as the original. (The bytes of the zip file itself can differ.)

## Releases

Every push to `main` that touches `packs/` or `manifests/` starts the **Build release zips** workflow. It makes a
release named `assets-<date>-<commit>` with all the zips. GitHub takes 2 GiB a file at most, so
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

`.gitattributes` turns off every line-ending and diff conversion. Do not change it: it would corrupt the binaries.
Keep `core.autocrlf=false` here.

The Nexus Mods page stays the place players download from; the releases here are a mirror and a history.
