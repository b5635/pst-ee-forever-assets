# SPDX-License-Identifier: GPL-2.0-or-later
"""Regenerate the core areas' lighting maps.

Runs the depth stage of GemRB's lighting generator, makes the normal and AO maps from that
height, smooths the wall heights, packs the three maps, and (with --apply) writes them into
packs/lighting and the manifest. Use the Python that has torch and transformers
(settings DEPTH_PYTHON):

  DEPTH_PYTHON -I tools/regen_lighting.py --only AR0200
  DEPTH_PYTHON -I tools/regen_lighting.py --only AR0200 --apply
  DEPTH_PYTHON -I tools/regen_lighting.py --apply --install

The depth guard in the generator used to cap a wall at the next floor pixel below it. Under a
roof that floor can be the floor behind the roof, which cut AR0200's bar cones into a hard
rectangle in the lighting. This tool always installs the roof-safe guard (same as the fixed
GemRB depth.py): it lifts flat walls but never caps a height to that floor. It leaves lights.txt
alone; the height of emitters is not recalculated.

The classic game must be passed with --game or CLASSIC_GAME; the EE game's art cannot be read by
GemRB's tileset decoder. Areas whose classic WED dimensions do not match the maps already in
the pack (AR0609 and AR0612 on this PC) are skipped: they need the game's own tile data.
"""
from __future__ import annotations

import argparse
import datetime
import gc
import json
import re
import shutil
import struct
import sys
import time
import traceback
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import packing  # noqa: E402
import settings  # noqa: E402
import smooth_heights  # noqa: E402

GEMRB = Path(settings.get("GEMRB_LIGHTING") or r"D:\gemrb\tools\lighting")
sys.path.insert(0, str(GEMRB))

import common  # noqa: E402
import depth  # noqa: E402
import ie_formats  # noqa: E402
import surface  # noqa: E402

PACK = ROOT / "packs" / "lighting" / "pst_forever" / "assets" / "lighting"
MANIFEST = ROOT / "manifests" / "lighting.json"
FILES = ("height.bin", "normal.bin", "ao.bin")
DEFAULT_MODEL = "xingyang1/Distill-Any-Depth-Large-hf"
DEFAULT_DEPTH_INPUT = 518


def guard_height_roof_safe(h: np.ndarray, floor_mask: np.ndarray, wall_only: np.ndarray) -> np.ndarray:
    """GemRB depth.py's guard without the cap to the floor below (the AR0200 cone bug)."""
    cap = depth.column_cap(floor_mask)
    out = np.clip(h, 0.0, depth.H_CLAMP).astype(np.float32, copy=True)
    lift = wall_only & (out <= 4.0)
    if np.any(lift):
        out = np.where(lift, np.maximum(cap, 8.0), out)
    return np.clip(out, 0.0, depth.H_CLAMP).astype(np.float32)


def map_dims(path: Path) -> tuple[int, int]:
    b = path.read_bytes()
    raw = packing.unpack(b) if b[:4] == packing.MAGIC else b
    magic, _version, w, h, _texel, _unit = struct.unpack_from("<4sIIIIf", raw)
    if magic not in (b"GLH1", b"GLN1", b"GLA1"):
        raise ValueError(f"{path}: not a lighting map")
    return int(w), int(h)


def wed_dims(index: ie_formats.ResourceIndex, wed: str) -> tuple[int, int]:
    data = common.require_resource(index, wed, "wed")
    count = struct.unpack_from("<I", data, 8)[0]
    if not count:
        raise ValueError(f"{wed}: WED has no overlays")
    off = struct.unpack_from("<I", data, 16)[0]
    w, h = struct.unpack_from("<2H", data, off)
    return int(w) * 32, int(h) * 32


def write_maps(area: common.Area, result, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    depth.write_height_bin(out / "height.bin", result.height)
    normal = depth.height_to_normals(surface.blur_height(result.height, area.wall_mask))
    surface.write_normal_bin(out / "normal.bin", surface.downsample_normals(normal))
    surface.write_ao_bin(out / "ao.bin", surface.compute_ao(result.height, area.floor_mask, area.lm))


def update_manifest(areas: set[str]) -> int:
    """Sizes, CRCs and dates of the maps in the pack manifest; other lines stay as they are."""
    with open(MANIFEST, encoding="utf-8", newline="") as f:
        text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    changed = 0
    pat = re.compile(r"^pst_forever/assets/lighting/([^/]+)/(height\.bin|normal\.bin|ao\.bin)$")
    for i, line in enumerate(lines):
        s = line.strip()
        comma = s.endswith(",")
        if not s.startswith("{"):
            continue
        try:
            entry = json.loads(s[:-1] if comma else s)
        except Exception:
            continue
        m = pat.match(entry.get("n", ""))
        if not m or m.group(1) not in areas:
            continue
        p = PACK / m.group(1) / m.group(2)
        b = p.read_bytes()
        entry["s"] = len(b)
        entry["crc"] = zlib.crc32(b)
        t = datetime.datetime.fromtimestamp(p.stat().st_mtime)
        entry["t"] = [t.year, t.month, t.day, t.hour, t.minute, t.second]
        indent = line[:len(line) - len(line.lstrip())]
        lines[i] = indent + json.dumps(entry, separators=(",", ":")) + ("," if comma else "")
        changed += 1
    with open(MANIFEST, "w", encoding="utf-8", newline="") as f:
        f.write(nl.join(lines))
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="comma-separated area names (default: all areas in the pack)")
    ap.add_argument("--skip", default="", help="comma-separated areas to leave out")
    ap.add_argument("--out", default=str(ROOT / "work" / "lighting_regen"), help="staging folder")
    ap.add_argument("--game", default=settings.get("CLASSIC_GAME") or "",
                    help="classic Planescape install (CHITIN.KEY); default CLASSIC_GAME")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="depth model (default: the one used for the maps)")
    ap.add_argument("--depth-input", type=int, default=DEFAULT_DEPTH_INPUT,
                    help="depth model input size (default: 518)")
    ap.add_argument("--apply", action="store_true", help="copy packed maps into packs/lighting and update the manifest")
    ap.add_argument("--install", nargs="?", const=settings.get("GAME_DIR"), default=None, metavar="GAME_DIR",
                    help="also copy into this game; without a value use settings GAME_DIR (implies --apply)")
    ap.add_argument("--no-smooth", action="store_true", help="do not run smooth_heights.py")
    ap.add_argument("--backup", default="", help="keep pre-smoothing height/normal files here")
    args = ap.parse_args()

    if args.install is not None:
        args.apply = True
    if not args.game:
        ap.error("no classic game folder: pass --game or set CLASSIC_GAME")
    game = Path(args.game)
    if not any((game / n).is_file() for n in ("CHITIN.KEY", "chitin.key")):
        ap.error(f"not a classic Planescape install (no CHITIN.KEY): {game}")

    all_areas = sorted(p.name for p in PACK.iterdir()
                       if p.is_dir() and all((p / f).is_file() for f in FILES))
    only = {x.strip().upper() for x in args.only.split(",") if x.strip()}
    skip = {x.strip().upper() for x in args.skip.split(",") if x.strip()}
    areas = [a for a in all_areas if (not only or a in only) and a not in skip]
    if only:
        missing = sorted(only - set(all_areas))
        if missing:
            print("not in the pack: " + ", ".join(missing), file=sys.stderr)
    if not areas:
        print("nothing selected", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"lighting: {len(areas)} areas, classic {game}", flush=True)
    print("depth guard: roof-safe (does not cap a wall to the floor below)", flush=True)

    index = ie_formats.ResourceIndex(game, common.BIF_CACHE)
    print(f"lighting: {len(index)} resources", flush=True)
    processor, model, torch_mod = depth.load_depth_model(args.model)
    print(f"lighting: model {args.model} at {args.depth_input}", flush=True)

    # The asset repo carries the guard fix even if the GemRB checkout predates it.
    depth.guard_height = guard_height_roof_safe

    generated: list[str] = []
    skipped: list[str] = []
    failed: list[str] = []
    for number, wed in enumerate(areas, 1):
        started = time.time()
        try:
            before = map_dims(PACK / wed / "height.bin")
            want = wed_dims(index, wed)
            if before != want:
                skipped.append(wed)
                print(f"{number}/{len(areas)} {wed}: SKIP (classic WED {want[0]}x{want[1]} != maps {before[0]}x{before[1]})", flush=True)
                continue
            area = common.load_area(index, wed)
            if (area.rgb.shape[1] // 2, area.rgb.shape[0] // 2) != before:
                raise ValueError(f"art {area.rgb.shape[1]}x{area.rgb.shape[0]} does not match maps {before[0]}x{before[1]}")
            result = depth.process_area(area, processor, model, torch_mod, args.depth_input)
            aout = out / wed
            write_maps(area, result, aout)
            message = "no smoothing" if args.no_smooth else smooth_heights.area(str(aout), False, args.backup or None)
            for f in FILES:
                packing.repack_file(str(aout / f))
            generated.append(wed)
            print(f"{number}/{len(areas)} {wed} {time.time() - started:.1f}s {message}", flush=True)
            del area, result
        except Exception as exc:
            failed.append(wed)
            print(f"{number}/{len(areas)} {wed} FAILED {exc}", flush=True)
            traceback.print_exc()
        finally:
            gc.collect()
            try:
                torch_mod.cuda.empty_cache()
            except Exception:
                pass

    if args.apply and generated:
        for wed in generated:
            for f in FILES:
                shutil.copy2(out / wed / f, PACK / wed / f)
        entries = update_manifest(set(generated))
        print(f"applied {len(generated)} areas to {PACK} ({entries} manifest entries)", flush=True)
        if args.install is not None:
            install = Path(args.install) / "pst_forever" / "assets" / "lighting"
            if not install.is_dir():
                print(f"install: {install} is not a folder; nothing copied", file=sys.stderr)
            else:
                for wed in generated:
                    for f in FILES:
                        shutil.copy2(PACK / wed / f, install / wed / f)
                print(f"installed {len(generated)} areas in {install}", flush=True)
    elif generated:
        print(f"staged {len(generated)} areas in {out}; not applied (use --apply)", flush=True)

    if skipped:
        print("skipped: " + " ".join(skipped), flush=True)
    if failed:
        print("failed: " + " ".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
