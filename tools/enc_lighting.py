# SPDX-License-Identifier: GPL-2.0-or-later
"""Lighting maps (lights.txt, height.bin, normal.bin, ao.bin) for the Encounters mod's ambush maps, made with GemRB's
tools/lighting/scenegen.py, the same generator that made PST:EE Forever's area lighting. Run it with DEPTH_PYTHON
(GemRB's tools/upscale venv: torch, cv2, transformers).

scenegen reads areas out of the game's BIFs and only decodes palette tilesets. The ambush maps are loose files in
mod/pst_encounters/areas with PVRZ tilesets, so this script hands scenegen a resource index over that folder and
decodes the PVRZ pages (DXT1) itself. GemRB's files are only imported, never changed.

  python -I tools/enc_lighting.py [--only AR9501,AR9502] [--force] [--stage all|survey|lights|depth|surface|detect]

Output: <MAPGEN_ROOT>/lighting/<AREA>/ (enc_lighting_zip.py packs every folder that has all four files).
"""
import argparse, glob, os, re, struct, sys, zlib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings  # noqa: E402

import numpy as np  # noqa: E402

FILES = ("lights.txt", "height.bin", "normal.bin", "ao.bin")


def areas_dir():
    return os.path.join(settings.get("ENCOUNTERS_REPO"), "mod", "pst_encounters", "areas")


def out_dir():
    return os.path.join(settings.get("MAPGEN_ROOT"), "lighting")


def ambush_maps():
    return sorted(f[:-4].upper() for f in os.listdir(areas_dir()) if re.fullmatch(r"AR95\d\d\.WED", f.upper()))


def no_walls(wed):
    """The WED with no wall polygons. The ambush maps' polygons are rough boxes that reach over open ground, and the depth
    stage stood a building there: a dark house shape in every light nearby. The depth model finds the real buildings."""
    out = bytearray(wed)
    struct.pack_into("<I", out, struct.unpack_from("<I", wed, 0x14)[0], 0)
    return bytes(out)


class FolderIndex:
    """The part of GemRB's ie_formats.ResourceIndex that scenegen uses, over one folder of loose files."""

    def __init__(self, folder):
        self.files = {}
        for p in glob.glob(os.path.join(folder, "*.*")):
            stem, ext = os.path.splitext(os.path.basename(p))
            self.files[(stem.upper(), ext[1:].lower())] = p
        self.found_bifs, self.missing_bifs = 0, []

    def __len__(self):
        return len(self.files)

    def has(self, name, ext):
        return (name.upper(), ext.lower()) in self.files

    def get(self, name, ext):
        with open(self.files[(name.upper(), ext.lower())], "rb") as f:
            data = f.read()
        return no_walls(data) if ext.lower() == "wed" else data

    def names(self, ext):
        return sorted(n for n, e in self.files if e == ext.lower())


def dxt1(data, w, h):
    """DXT1 blocks -> RGBA uint8 (h, w, 4)."""
    b = np.frombuffer(data, np.uint8, (w // 4) * (h // 4) * 8).reshape(-1, 8)
    c0 = b[:, 0].astype(np.uint32) | b[:, 1].astype(np.uint32) << 8
    c1 = b[:, 2].astype(np.uint32) | b[:, 3].astype(np.uint32) << 8

    def rgb(c):
        r, g, bl = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return np.stack([r * 255 // 31, g * 255 // 63, bl * 255 // 31], -1).astype(np.int32)
    p0, p1 = rgb(c0), rgb(c1)
    four = (c0 > c1)[:, None]
    pal = np.stack([p0, p1, np.where(four, (2 * p0 + p1) // 3, (p0 + p1) // 2),
                    np.where(four, (p0 + 2 * p1) // 3, 0)], 1)                        # (n, 4, 3)
    alpha = np.where(four, 255, np.array([255, 255, 255, 0]))                          # (n, 4)
    bits = b[:, 4].astype(np.uint32) | b[:, 5].astype(np.uint32) << 8 | b[:, 6].astype(np.uint32) << 16 | \
        b[:, 7].astype(np.uint32) << 24
    idx = (bits[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3                 # (n, 16)
    n = np.arange(len(b))[:, None]
    px = np.concatenate([pal[n, idx], alpha[n, idx][..., None]], -1).astype(np.uint8)  # (n, 16, 4)
    return px.reshape(h // 4, w // 4, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(h, w, 4)


def pvrz_page(raw):
    pvr = zlib.decompress(raw[4:])
    h, w = struct.unpack_from("<II", pvr, 24)
    meta = struct.unpack_from("<I", pvr, 48)[0]
    return dxt1(pvr[52 + meta:], w, h)


def tis_tiles(data, folder, tis):
    """PVRZ tileset (12-byte entries: page, x, y) -> (count, 64, 64, 4) RGBA, like extract.decode_tis_tiles."""
    count, size, off = struct.unpack_from("<III", data, 8)
    if size != 12:
        raise ValueError(f"{tis}: not a PVRZ tileset")
    pages, out = {}, np.zeros((count, 64, 64, 4), np.uint8)
    prefix = tis[0] + tis[2:6]
    for t in range(count):
        page, x, y = struct.unpack_from("<iII", data, off + 12 * t)
        if page < 0:
            continue
        if page not in pages:
            with open(os.path.join(folder, f"{prefix}{page:02d}.PVRZ"), "rb") as f:
                pages[page] = pvrz_page(f.read())
        out[t] = pages[page][y:y + 64, x:x + 64]
    return out


def setup():
    """Import scenegen with the folder index and the PVRZ decoder in place; returns the scenegen module."""
    lighting = settings.get("GEMRB_LIGHTING") or r"D:\gemrb\tools\lighting"
    sys.path.insert(0, lighting)
    os.environ.setdefault("HF_HOME", os.path.join(os.path.dirname(lighting), "upscale", "models", "hf"))
    import common, extract, scenegen  # noqa: E401
    folder = areas_dir()
    work = Path(settings.get("MAPGEN_ROOT")) / "lighting_work"
    common.WORK = work
    plain = extract.decode_tis_tiles
    current = {}

    def decode(data):  # load_area passes only the bytes: tell the PVRZ ones by their 12-byte entries
        if data[:8] == b"TIS V1  " and struct.unpack_from("<I", data, 12)[0] == 12:
            return tis_tiles(data, folder, current["tis"])
        return plain(data)
    read_wed = extract.read_wed

    def wed(data):
        ov = read_wed(data)
        if ov and ov[0].get("tis"):
            current["tis"] = ov[0]["tis"].upper()
        return ov
    extract.decode_tis_tiles, extract.read_wed = decode, wed
    scenegen.ie_formats.ResourceIndex = lambda game, cache: FolderIndex(folder)
    return scenegen


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="", help="areas, comma separated (default every AR95xx map)")
    ap.add_argument("--stage", default="all")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    weds = [w.strip().upper() for w in a.only.split(",") if w.strip()] or ambush_maps()
    sg = setup()
    os.makedirs(out_dir(), exist_ok=True)
    argv = ["--stage", a.stage, "--only", ",".join(weds), "--game", settings.get("GAME_DIR"), "--out", out_dir()]
    code = sg.main(argv + (["--force"] if a.force else []))
    if code == 0 and a.stage == "all":  # "all" runs lights before detect: once more, so lights use the detected fires
        code = sg.main(["--stage", "lights", "--only", ",".join(weds), "--game", settings.get("GAME_DIR"),
                        "--out", out_dir(), "--force"])
    done = [w for w in weds if all(os.path.isfile(os.path.join(out_dir(), w, f)) for f in FILES)]
    print(f"enc-lighting: {len(done)}/{len(weds)} maps have all four files in {out_dir()}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
