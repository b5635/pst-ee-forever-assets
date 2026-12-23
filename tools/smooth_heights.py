# SPDX-License-Identifier: GPL-2.0-or-later
"""Takes the vertical stripes out of the lighting height maps (height.bin) and the normals made from them (normal.bin).

  python -I tools/smooth_heights.py [--game DIR | --maps DIR] [--only REGEX] [--dry] [--backup DIR] [--jobs N]
                                         [--manifest FILE]

The generator (GemRB tools/lighting/depth.py, column_cap) stands a wall on the next walkable search-map cell below it, pixel
column by pixel column. Cells are 16x12 px, so the foot of a curved or slanted wall is a staircase, and a light close to it drew
one bright or dark stripe per stair (AR0400, the ribs next to Ignus). A wall with no floor under it got a flat 256 px.
Here each run of a column that stands on one foot line gets one value, smoothed with the runs left and right of it; the flat
256 px parts then lean towards the walls beside them. Floor, creatures' ground and the depth model's own heights stay as they are.

A smoothed height.bin carries the mark "SMO1" in its 8 spare header bytes, so running this again changes nothing.
"""
import argparse, json, os, re, struct, sys, time, zlib
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # append: tools/re.py must not hide the real re
import packing

HEAD = 32
MARK = b"SMO1"
FLAT = 256.0    # column_cap's height where it found no floor
FOOT_EDGE = 96  # px: feet further apart than this are two walls, not a stair
MIN_RUN = 8     # texels: shorter runs are the depth model's own heights that line up by chance
STEPS = 300     # smoothing steps: sigma = sqrt(2 * 0.25 * 300) = 12 texels = 24 px, more than one cell


def read_map(raw, magic, dtype, channels):
  m, version, w, h, texel, unit = struct.unpack_from("<4sIIIIf", raw)
  if m != magic or version != 1: raise ValueError(f"not a {magic.decode()} map")
  a = np.frombuffer(raw, dtype=dtype, offset=HEAD, count=w * h * channels)
  return a.reshape((h, w, channels) if channels > 1 else (h, w)), texel, unit


def smooth(h, texel):
  """Heights with straight wall feet. h: float px, one per texel."""
  rows, cols = h.shape
  y = (np.arange(rows, dtype=np.float32) * texel)[:, None]
  foot = h + y  # screen row of the floor line this texel stands on
  flat = np.abs(h - FLAT) < 0.01
  link = (np.abs(foot[1:] - foot[:-1]) < 0.02) & (h[1:] > 2) & (h[:-1] > 2) & ~flat[1:] & ~flat[:-1]
  run = np.zeros(h.shape, bool)
  run[1:] |= link
  run[:-1] |= link
  start = run.copy()
  start[1:] &= ~link
  ids = np.cumsum(start.T.ravel()).reshape(cols, rows).T
  run &= np.bincount(ids[run], minlength=ids.max() + 1)[ids] >= MIN_RUN
  if not run.any(): return h.copy()
  start &= run
  ids = (np.cumsum(start.T.ravel()) - 1).reshape(cols, rows).T
  out = h.copy()
  n = int(start.sum())
  val = np.zeros(n)
  val[ids[start]] = foot[start]
  # runs side by side, weighted by the rows they share
  side = run[:, 1:] & run[:, :-1] & (np.abs(foot[:, 1:] - foot[:, :-1]) < FOOT_EDGE)
  pair, rows_shared = np.unique(ids[:, :-1][side].astype(np.int64) * n + ids[:, 1:][side], return_counts=True)
  a, b = pair // n, pair % n
  to_right = rows_shared / np.bincount(a, rows_shared, n)[a]
  to_left = rows_shared / np.bincount(b, rows_shared, n)[b]
  for _ in range(STEPS):
    d = val[b] - val[a]
    val += 0.25 * (np.bincount(a, to_right * d, n) - np.bincount(b, to_left * d, n))
  out[run] = (val[ids] - y)[run]
  if flat.any(): lean_flat(out, flat, run)
  return np.where(run | flat, np.maximum(out, np.minimum(h, 8)), h).astype(np.float32)


def lean_flat(h, flat, run):
  """The made-up flat parts take the height of the walls they touch; the walls take nothing from them."""
  near = flat | run
  ys, xs = np.nonzero(flat)
  box = np.s_[max(ys.min() - 1, 0):ys.max() + 2, max(xs.min() - 1, 0):xs.max() + 2]
  g, flat, near = h[box], flat[box], near[box]
  lx, ly = near[:, 1:] & near[:, :-1], near[1:] & near[:-1]
  for _ in range(STEPS):
    dx = (g[:, 1:] - g[:, :-1]) * lx * 0.24
    dy = (g[1:] - g[:-1]) * ly * 0.24
    d = np.zeros_like(g)
    d[:, :-1] += dx
    d[:, 1:] -= dx
    d[:-1] += dy
    d[1:] -= dy
    g += d * flat


def normals(h, texel):
  """As GemRB's height_to_normals: floor (0,0,1), a wall facing the camera (0,1,0)."""
  dy, dx = np.gradient(h, texel)
  n = np.stack([-dx, -dy, 1 + dy], -1)
  n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-8)
  return np.where(((n[..., 2] + n[..., 1]) < 0)[..., None], -n, n)


def grow(mask):
  out = mask.copy()
  out[1:] |= mask[:-1]
  out[:-1] |= mask[1:]
  out[:, 1:] |= mask[:, :-1]
  out[:, :-1] |= mask[:, 1:]
  return out


def fix(height_raw, normal_raw):
  """(height_raw, normal_raw, changed texels), or None when it was smoothed before."""
  if height_raw[24:28] == MARK: return None
  q, texel, unit = read_map(height_raw, b"GLH1", "<u2", 1)
  nrm, _, _ = read_map(normal_raw, b"GLN1", np.uint8, 3)
  if nrm.shape[:2] != q.shape: raise ValueError("height and normal maps differ in size")
  h = q.astype(np.float32) * unit
  new_h = smooth(h, texel)
  moved = np.abs(new_h - h) > 0.25
  touched = grow(moved)[..., None]
  packed = np.clip(np.rint((normals(new_h, texel) * 0.5 + 0.5) * 255), 0, 255).astype(np.uint8)
  new_q = np.where(moved, np.clip(np.rint(new_h / unit), 0, 65535), q).astype("<u2")
  return (height_raw[:24] + MARK + height_raw[28:HEAD] + new_q.tobytes(),
          normal_raw[:HEAD] + np.where(touched, packed, nrm).tobytes(), int(moved.sum()))


def save(path, blob):
  """Written next to the old file, then swapped in; keeps nothing half done."""
  with open(path + ".tmp", "wb") as f: f.write(blob)
  os.replace(path + ".tmp", path)


def area(folder, dry, backup):
  t = time.time()
  paths = [os.path.join(folder, n) for n in ("height.bin", "normal.bin")]
  blobs = [open(p, "rb").read() for p in paths]
  plain = [b[:4] in (b"GLH1", b"GLN1") for b in blobs]  # the Encounters mod's maps are not packed, and stay so
  got = fix(*(b if p else packing.unpack(b) for b, p in zip(blobs, plain)))
  if got is None: return "smoothed before"
  if not dry:
    if backup:
      to = os.path.join(backup, os.path.basename(folder))
      os.makedirs(to, exist_ok=True)
      for p, b in zip(paths, blobs):
        dst = os.path.join(to, os.path.basename(p))
        if not os.path.exists(dst): save(dst, b)
    # normals first: the mark that says "done" is in height.bin
    for i in (1, 0):
      p, raw = paths[i], got[i]
      blob = raw if plain[i] else packing.pack(raw)
      if not plain[i] and packing.unpack(blob) != raw: raise ValueError("packing check failed")
      save(p, blob)
  return f"{got[2]} texels moved ({time.time() - t:.1f} s)"


def update_manifest(path, root):
  """Sizes and CRCs of the maps in an asset repo manifest (one entry a line; build_zip.py checks them)."""
  prefix, lines, n = "pst_forever/assets/lighting/", open(path, encoding="utf-8", newline="").read().split("\n"), 0
  for i, line in enumerate(lines):
    if not line.lstrip().startswith('{"n":'): continue
    e = json.loads(line.strip().rstrip(","))
    if not (e["n"].startswith(prefix) and e["n"].endswith(("/height.bin", "/normal.bin"))): continue
    with open(os.path.join(root, *e["n"][len(prefix):].split("/")), "rb") as f: b = f.read()
    if (e["s"], e["crc"]) == (len(b), zlib.crc32(b)): continue
    e["s"], e["crc"] = len(b), zlib.crc32(b)
    lines[i] = "    " + json.dumps(e, separators=(",", ":")) + ("," if line.rstrip().endswith(",") else "")
    n += 1
  with open(path, "w", encoding="utf-8", newline="") as f: f.write("\n".join(lines))
  return n


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--game", default=packing.GAME)
  ap.add_argument("--maps", help="folder with one folder per area (default: the game's pst_forever\\assets\\lighting)")
  ap.add_argument("--only", default="")
  ap.add_argument("--dry", action="store_true", help="count only, write nothing")
  ap.add_argument("--backup", help="keep the old files here")
  ap.add_argument("--jobs", type=int, default=6)
  ap.add_argument("--manifest", help="asset repo manifest to update with the new sizes and CRCs")
  o = ap.parse_args()
  root = o.maps or os.path.join(o.game, "pst_forever", "assets", "lighting")
  names = [n for n in sorted(os.listdir(root)) if re.search(o.only, n) and
           all(os.path.isfile(os.path.join(root, n, f)) for f in ("height.bin", "normal.bin"))]
  bad = 0
  with ProcessPoolExecutor(o.jobs) as pool:
    jobs = {pool.submit(area, os.path.join(root, n), o.dry, o.backup): n for n in names}
    for j in as_completed(jobs):
      try: print(jobs[j], j.result(), flush=True)
      except Exception as e:
        bad += 1
        print(jobs[j], "FAILED", e, flush=True)
  print(f"{len(names)} areas, {bad} failed")
  if o.manifest and not o.dry: print(f"manifest: {update_manifest(o.manifest, root)} entries updated")
  return 1 if bad else 0


if __name__ == "__main__": sys.exit(main())
