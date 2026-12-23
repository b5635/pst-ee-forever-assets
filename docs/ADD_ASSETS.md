# Adding assets and gallery entries

Two different jobs: putting new *game files* into the repository, and putting new *pictures* on the
website. They are separate steps on purpose — the packs are the mod's downloads, the website is
documentation rendered from them.

## 1. New game files

The packs are built elsewhere and imported; see the main README ("Updating the assets"):

```
python -I tools/import_zip.py PATH\TO\NEW.zip     (or import_zips.bat [folder] for several)
push_batches.bat
```

The importer works out which pack a file belongs to from its name (`--pack hd-areas` to say it
yourself), rewrites only what changed and rewrites `manifests/<pack>.json`. Nothing on the website
changes from this step alone: the gallery reads rendered pictures, not the packs.

## 2. New pictures on the website

The pictures live in `docs/assets/img/` and are listed in `docs/assets/data/gallery.json`; the same
manifest script also writes `gallery.js`, which the pages load without a server.
`tools/site/render.py` makes both; it is idempotent and never touches the packs.

Run it with the upscaling venv (it needs numpy, Pillow, scipy and zstandard, plus the mod repo and
the game for the "original" side of comparisons; the ports also need the Encounters repo and the
BG2:EE and IWD:EE installs):

```
D:\hires\venv\Scripts\python.exe -I tools/site/render.py all
```

Sub-commands: `portraits`, `faces`, `sprites`, `effects`, `anims`, `areas`, `encounters`, `manifest`.
`areas` only writes what is missing; the others render again.

To show something new:

1. **A sprite or effect:** add its BAM/resref to the selection lists at the top of
   `tools/site/render.py` (`CREATURE_KEYWORDS`, `PARTY`, `EFFECTS_PICK`, or pass
   `sprites --names NAME1,NAME2`). `cmd_sprites` then renders the game's frame and the repository's
   HD frame of the same index into `docs/assets/img/sprites/`.
2. **An area:** `areas --areas AR0100,AR0200,...` composites the repository's tileset over the area's
   walk grid, and the game's own tileset beside it.
3. **A BG2 or IWD port:** `encounters` renders every creature on the Encounters mod's allowed list that has
   an `.HDS` in the pack or in `stash/`, next to the frame from its own game. `--names MTRO,MDEM` does only
   those. `ENC_SKIP`, `ENC_LABEL` and `ENC_CYCLE` in `render.py` leave one out, rename it or pick another pose.
4. **Anything else:** render it however you like into `docs/assets/img/`, then add one entry to
   `gallery.json` by hand — or add a small function to `cmd_manifest` so it stays reproducible.

A gallery entry looks like this:

```json
{
  "id": "cat1absb",
  "name": "Abishai",
  "category": "creatures",
  "description": "HD sprite of Abishai, upscaled from the game's BAM.",
  "image": "assets/img/sprites/cat1absb_hd.png",
  "original": "assets/img/sprites/cat1absb_van.png",
  "animation": null,
  "tags": ["sprite", "hd"],
  "source": "packs/hd-creatures/pst_forever/assets/hires/sprites/CAT1ABSB.HDS",
  "order": 50
}
```

- `image` is the enhanced (or only) picture; `original`, when present, makes the entry comparable:
  the site builds a slider from it. `animation` overrides the still picture on the gallery cards and
  in the viewer.
- `full_image` / `full_original` are what the viewer opens instead of the card's crop, and `huge_image` /
  `huge_original` replace those once loaded (desktop only). Areas use both.
- `origin` (`pst`, `bg2`, `iwd`) is the game a creature comes from; the creatures page filters by it.
- `category` must be one of the ids in the manifest's `categories` list; a category with items shows
  up as a filter chip on its own.
- `source` is where the file came from in the repository — keep it truthful; it is how a reader
  checks the claim.
- Fill only what you know. An empty `description` is fine; a wrong one is not.

Afterwards:

```
python -I tools/site/check_refs.py      (or let the Site QA workflow do it)
```

## 3. Publishing

The website is the `docs/` folder of this repository, published by GitHub Pages from the `main`
branch (Settings → Pages → "Deploy from a branch" → `main`, folder `/docs`). There is no build step:
the HTML, CSS and JavaScript are static, and `gallery.json` is committed with them. Push `docs/`
and the site updates on the next Pages deploy; the Site QA workflow fails the push if a referenced
picture is missing.