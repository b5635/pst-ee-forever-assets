# pst-ee-forever-assets

The big art and data files for [PST EE Forever](https://www.nexusmods.com/planescapetormentenhancededition/mods/27),
kept as plain files so they can live in git. A GitHub Action zips them back into the five
downloads on every push.

| Pack folder | Zip | Needs |
|---|---|---|
| `packs/lighting` | `pst_forever-lighting.zip` | Dynamic lighting maps |
| `packs/hd-areas` | `pst_forever-hd-areas.zip` | HD areas (split in two parts) |
| `packs/hd-creatures` | `pst_forever-hd-creatures.zip` | HD creature sprites (split in two parts) |
| `packs/hd-effects` | `pst_forever-hd-effects.zip` | HD spell effects and area animations |
| `packs/hd-portraits` | `pst_forever-hd-portraits.zip` | HD portraits and paperdolls |

Each zip unzips into the game folder: `packs/<name>/pst_forever/...` is `<game>\pst_forever\...`.
`manifests/<name>.json` keeps the zip's file order, stored/deflated choice, dates and CRCs, so the rebuilt
zip holds the same files as the original. (The bytes of the zip file itself can differ.)

## Releases

Every push to `main` that touches `packs/` or `manifests/` starts the **Build release zips** workflow. It makes a
release named `assets-<date>-<commit>` with the five zips. GitHub takes 2 GiB a file at most, so
a zip bigger than that is cut into `.zip.001`, `.zip.002`. Join them before use:

```
copy /b pst_forever-hd-areas.zip.001+pst_forever-hd-areas.zip.002 pst_forever-hd-areas.zip
cat pst_forever-hd-areas.zip.* > pst_forever-hd-areas.zip
```

A commit with `[skip ci]` in the message does not start a build.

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

## Tools

| Command | What it does |
|---|---|
| `tools/import_zip.py ZIP [--pack P]` | zip -> `packs/P/` + manifest |
| `tools/build_zip.py --pack P \| --all [--split MB] [--out DIR]` | pack -> zip in `dist/`, checks every CRC |
| `tools/push_batches.py [--budget-mb N] [--dry-run] [--no-push] [-m MSG]` | batched commit and push |

`.gitattributes` turns off every line-ending and diff conversion. Do not change it: it would corrupt the binaries.
Keep `core.autocrlf=false` here.

The Nexus Mods page stays the place players download from; the releases here are a mirror and a history.
