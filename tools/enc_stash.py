# SPDX-License-Identifier: GPL-2.0-or-later
"""Keeps the Encounters HD sprites the mod doesn't use yet in the repo, outside every release zip.

The creatures zip (hd_pack.py) only has the families some ambush group spawns. Everything else that was upscaled (the
other allowed BG2/IWD sprites) is copied to stash/pst-encounters-hd-sprites/ so it is version controlled and no GPU
time is lost. Nothing under stash/ is packed: build_zip.py and the release workflow only read packs/. Once the mod
uses a creature, hd_pack.py packs it from the build folder and this script drops it from the stash.

  python -I tools/enc_stash.py [--dry-run]
"""
import argparse, glob, json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import settings  # noqa: E402

STASH = os.path.join(ROOT, "stash", "pst-encounters-hd-sprites")


def packed_names():
    """BAM names in the creatures pack's manifest."""
    p = os.path.join(ROOT, "manifests", "pst-encounters-hd-creatures.json")
    if not os.path.isfile(p):
        return set()
    m = json.load(open(p, encoding="utf-8"))
    names = [e["n"] for e in m.get("entries", [])]
    return {os.path.splitext(os.path.basename(n))[0].upper() for n in names if n.upper().endswith(".HDS")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    out = os.path.join(settings.get("MAPGEN_ROOT"), "hd_sprites", "out")
    packed = packed_names()
    if not packed:
        sys.exit("no creatures manifest yet: build and import the Encounters zips first")
    want = {os.path.basename(p)[:-4].upper(): p for p in glob.glob(os.path.join(out, "*.HDS"))}
    want = {n: p for n, p in want.items() if n not in packed}
    have = {os.path.basename(p)[:-4].upper(): p for p in glob.glob(os.path.join(STASH, "*.HDS"))}
    copied = same = dropped = 0
    if not a.dry_run:
        os.makedirs(STASH, exist_ok=True)
    for n, src in sorted(want.items()):
        dst = os.path.join(STASH, n + ".HDS")
        if n in have and os.path.getsize(have[n]) == os.path.getsize(src) and os.path.getmtime(have[n]) >= os.path.getmtime(src):
            same += 1
            continue
        copied += 1
        if not a.dry_run:
            shutil.copy2(src, dst + ".part")
            os.replace(dst + ".part", dst)
    for n, p in have.items():
        if n not in want:  # packed now, or no longer built
            dropped += 1
            if not a.dry_run:
                os.remove(p)
    size = sum(os.path.getsize(p) for p in want.values()) / 2 ** 30
    print(f"stash: {len(want)} unused sprites ({size:.1f} GB), {copied} copied, {same} unchanged, {dropped} dropped"
          f"{' (dry run)' if a.dry_run else ''} -> {os.path.relpath(STASH, ROOT)}")


if __name__ == "__main__":
    main()
