# SPDX-License-Identifier: GPL-2.0-or-later
"""One zip with everything for PST EE Forever: lighting, HD areas, creatures, effects and portraits. For uploading by hand;
no GitHub Action runs it. The x4 one comes from packs/, the x2 one takes areas, creatures and effects from packs-x2/ (lighting
and portraits have only one size). The Encounters packs stay out: they need that mod.

  python -I tools/aio_zip.py x4|x2 [--out dist]    -> dist/pst_forever-all-in-one-x4.zip, read back and checked
"""
import argparse, json, os, sys, zipfile, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from packs import PACKS_DIR, MANIFEST_DIR, DIST_DIR  # noqa: E402

PARTS = ["lighting", "hd-areas", "hd-creatures", "hd-effects", "hd-portraits"]
HALVED = {"hd-areas", "hd-creatures", "hd-effects"}
X2_DIR = os.path.join(os.path.dirname(PACKS_DIR), "packs-x2")
README = """All-in-one HD art and lighting (%(size)s) for PST Forever
Planescape: Torment: Enhanced Edition (GOG 3.2.2.0, 64-bit)

Everything in one download: dynamic lighting, HD areas, HD creatures, HD spell effects and area animations, and HD
portraits and paperdolls. With this and PST Forever itself you have it all, so skip the separate downloads.

%(note)s

You need PST Forever v0.2.7 or newer.

Install: put PST Forever in first, then unzip this into the game folder, the one with Torment.exe
(e.g. C:\\GOG Games\\Planescape Torment - Enhanced Edition). Let it overwrite older files.
Turn off: each part has its own switch in pst_forever_config.exe.
Remove: delete pst_forever\\assets\\hires, pst_forever\\assets\\lighting and pst_forever\\assets\\sprites\\depth.
Your saves work with or without it.

The art is the game's own, upscaled with an AI model (SeedVR2).
"""
NOTE = {"x4": "This is the full-size (x4) version. If the game runs badly on your PC, get the x2 one and unzip it over this.",
        "x2": "This is the half-size (x2) version, for PCs that struggle with the x4 one. Areas, creatures and effects are half the\n"
              "size; lighting and portraits are the same in both. To switch, unzip the x4 one over it."}


def entries(size):
    """(name in the zip, file, manifest row, is the file halved) of every file; stops on a missing or doubled one."""
    seen, out = set(), []
    for pack in PARTS:
        half = size == "x2" and pack in HALVED
        base = os.path.join(X2_DIR if half else PACKS_DIR, pack)
        with open(os.path.join(MANIFEST_DIR, pack + ".json"), encoding="utf-8") as f:
            rows = json.load(f)["entries"]
        for e in rows:
            n = e["n"]
            if n.count("/") == 1 and n.lower().endswith(".txt"):
                continue  # each pack's own readme
            path = os.path.join(base, *n.split("/"))
            if not os.path.isfile(path):
                sys.exit("missing file: " + path)
            if n.lower() in seen:
                sys.exit("in two packs: " + n)
            seen.add(n.lower())
            out.append((n, path, e, half))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("size", choices=["x4", "x2"])
    ap.add_argument("--out", default=DIST_DIR)
    a = ap.parse_args()
    todo = entries(a.size)
    os.makedirs(a.out, exist_ok=True)
    dst = os.path.join(a.out, "pst_forever-all-in-one-%s.zip" % a.size)
    halved = 0
    with zipfile.ZipFile(dst + ".tmp", "w", allowZip64=True) as z:
        z.writestr("pst_forever/README_all-in-one.txt", (README % {"size": a.size, "note": NOTE[a.size]}).replace("\n", "\r\n"),
                   zipfile.ZIP_DEFLATED)
        for n, path, e, half in todo:
            with open(path, "rb") as f:
                b = f.read()
            if not half and zlib.crc32(b) != e["crc"]:
                sys.exit("CRC differs from the manifest: " + n)
            if n.lower().endswith(".hds"):
                if a.size == "x2" and half and b[6] > 2:
                    sys.exit("not half size: " + n)
                halved += half
            zi = zipfile.ZipInfo(n, tuple(e["t"]))
            zi.external_attr = e["x"]
            z.writestr(zi, b, e["c"])
    with zipfile.ZipFile(dst + ".tmp") as z:
        bad = z.testzip()
        if bad or len(z.namelist()) != len(todo) + 1:
            sys.exit("the zip reads back wrong: %s" % bad)
    os.replace(dst + ".tmp", dst)
    print("%s: %d files, %.2f GB%s" % (dst, len(todo) + 1, os.path.getsize(dst) / 1e9, ", %d half-size sprites" % halved if halved else ""))


if __name__ == "__main__":
    main()
