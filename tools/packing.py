# SPDX-License-Identifier: GPL-2.0-or-later
"""zstd for our data files: .HDS (HD creatures, effects, area animations), .HDM (motion maps), .DEP (creature depth) and the
lighting maps (height.bin, normal.bin, ao.bin: the whole file is one stream). The mod reads them with src/core/unpack.cpp.

  python -I tools/packing.py [--game DIR | PATH ...] [--jobs N]     repack every file that is still zlib or not packed

Only the packing changes, never a picture: each new file is unpacked again and compared with the old one before it takes its
place. Safe to stop and run again. Needs `python -m pip install zstandard` (no --user: -I leaves the user folder out).
"""
import argparse, os, struct, sys, zlib
from concurrent.futures import ProcessPoolExecutor, as_completed

import zstandard

GAME = r"C:\GOG Games\Planescape Torment - Enhanced Edition"
MAGIC = b"\x28\xb5\x2f\xfd"
MAPS = {"height.bin": b"GLH1", "normal.bin": b"GLN1", "ao.bin": b"GLA1"}
LEVEL = 19


def pack(raw):
  return zstandard.ZstdCompressor(level=LEVEL, write_checksum=True).compress(raw)


def unpack(blob):
  return zstandard.ZstdDecompressor().decompress(blob) if blob[:4] == MAGIC else zlib.decompress(blob)


def slots(b):
  """Where the offset + size (2 u32) of each stream stand in a .HDS, .HDM or .DEP file."""
  if b[:4] == b"HDS1": n, at, step, field = struct.unpack_from("<H", b, 8)[0], struct.unpack_from("<I", b, 12)[0], 16, 8
  elif b[:4] == b"HDM1": n, at, step, field = struct.unpack_from("<H", b, 6)[0], 16, 24, 16
  elif b[:4] == b"SPD1": n, at, step, field = struct.unpack_from("<H", b, 8)[0], struct.unpack_from("<I", b, 12)[0], 20, 12
  else: raise ValueError(f"unknown file {b[:4]!r}")
  return [at + i * step + field for i in range(n)]


def streams(b):
  """{slot: unpacked bytes} (b"" = no stream)."""
  out = {}
  for s in slots(b):
    off, size = struct.unpack_from("<II", b, s)
    if off + size > len(b): raise ValueError("a stream ends past the file")
    out[s] = unpack(b[off:off + size]) if size else b""
  return out


def repack(b):
  """The same file with every stream in zstd; None = it is already."""
  table = [(s, *struct.unpack_from("<II", b, s)) for s in slots(b)]
  used = [t for t in table if t[2]]
  if all(b[o:o + 4] == MAGIC for _, o, _ in used): return None
  first = min(o for _, o, _ in used)
  if any(s + 8 > first for s in slots(b)): raise ValueError("streams before the tables")
  head, body, done = bytearray(b[:first]), [], {}
  at = first
  for s, o, n in used:
    if (o, n) not in done:
      blob = b[o:o + n] if b[o:o + 4] == MAGIC else pack(unpack(b[o:o + n]))
      done[o, n] = at, len(blob)
      body.append(blob)
      at += len(blob)
    struct.pack_into("<II", head, s, *done[o, n])
  return bytes(head) + b"".join(body)


def tables(b):
  """Everything that is not a stream, with the streams' places blanked: must not change."""
  b = bytearray(b[:min((struct.unpack_from("<II", b, s)[0] for s in slots(b) if struct.unpack_from("<II", b, s)[1]), default=len(b))])
  for s in slots(b): b[s:s + 8] = bytes(8)
  return bytes(b)


def repack_file(path):
  """(path, size before, size after); the file is replaced only once the new one is proven equal."""
  old = open(path, "rb").read()
  name = os.path.basename(path).lower()
  if name in MAPS:
    if old[:4] == MAGIC: return path, len(old), len(old)
    if old[:4] != MAPS[name]: raise ValueError(f"{path}: not a lighting map")
    new = pack(old)
    same = unpack(new) == old
  else:
    new = repack(old)
    if new is None: return path, len(old), len(old)
    same = tables(new) == tables(old) and streams(new) == streams(old)
  if not same: raise ValueError(f"{path}: the packed file differs, the old one stays")
  with open(path + ".part", "wb") as f:
    f.write(new)
  if open(path + ".part", "rb").read() != new: raise ValueError(f"{path}: written wrong, the old one stays")
  t = os.stat(path)
  os.utime(path + ".part", ns=(t.st_atime_ns, t.st_mtime_ns))  # the art tools rebuild by date
  os.replace(path + ".part", path)
  return path, len(old), len(new)


def ours(path):
  return os.path.basename(path).lower() in MAPS or path.upper().endswith((".HDS", ".HDM", ".DEP"))


def is_packed(path):
  """All zstd already? Reads the tables and the first bytes of every stream."""
  with open(path, "rb") as f:
    b = f.read()
  if os.path.basename(path).lower() in MAPS: return b[:4] == MAGIC
  return all(b[o:o + 4] == MAGIC for o, n in (struct.unpack_from("<II", b, s) for s in slots(b)) if n)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("paths", nargs="*")
  ap.add_argument("--game", default=GAME)
  ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 4))
  a = ap.parse_args()
  files = []
  for p in a.paths or [os.path.join(a.game, "pst_forever", "assets", d) for d in ("hires", "lighting", "sprites")]:
    files += [p] if os.path.isfile(p) else [os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs if ours(f)]
  files.sort(key=lambda p: -os.path.getsize(p))
  kinds, bad = {}, 0
  with ProcessPoolExecutor(a.jobs) as ex:
    todo = {ex.submit(repack_file, p): p for p in files}
    for i, f in enumerate(as_completed(todo), 1):
      try: path, old, new = f.result()
      except Exception as e:
        bad += 1
        print(f"FAILED {todo[f]}: {e}", flush=True)
        continue
      k = kinds.setdefault(os.path.basename(path).lower() if os.path.basename(path).lower() in MAPS else path[-4:].upper(), [0, 0, 0])
      k[0] += 1; k[1] += old; k[2] += new
      if i % 200 == 0 or i == len(files): print(f"{i}/{len(files)} files", flush=True)
  for k, (n, old, new) in sorted(kinds.items()): print(f"{k:12s} {n:5d} files  {old / 1e6:8.0f} MB -> {new / 1e6:8.0f} MB")
  print(f"packing: {'FAILED ' + str(bad) if bad else 'ok'}, {len(files)} files")
  return 1 if bad else 0


if __name__ == "__main__":
  sys.exit(main())
