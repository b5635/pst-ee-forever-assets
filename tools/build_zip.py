# SPDX-License-Identifier: GPL-2.0-or-later
"""Rebuild a pack's zip from packs/<pack>/ and manifests/<pack>.json.

Same entries, same order, same stored/deflated choice and dates as the original.
Every file is checked against the manifest CRC while it is written.
A zip over --split MB (GitHub releases take 2 GiB a file) is cut into .zip.001, .002 ...

  python -I tools/build_zip.py --pack hd-areas [--out dist] [--split 1900]
  python -I tools/build_zip.py --all
"""
import argparse, json, os, sys, zipfile, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from packs import PACKS, PACKS_DIR, MANIFEST_DIR, DIST_DIR  # noqa: E402


def build(pack, out_dir, split_mb):
    with open(os.path.join(MANIFEST_DIR, pack + ".json"), encoding="utf-8") as f:
        man = json.load(f)
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, man["zip"])
    base = os.path.join(PACKS_DIR, pack)
    with zipfile.ZipFile(out, "w", allowZip64=True) as zf:
        for e in man["entries"]:
            path = os.path.join(base, *e["n"].split("/"))
            if not os.path.isfile(path):
                sys.exit("missing file: " + path)
            zi = zipfile.ZipInfo(e["n"], tuple(e["t"]))
            zi.compress_type = e["c"]
            zi.external_attr = e["x"]
            zi.file_size = e["s"]
            crc = 0
            with open(path, "rb") as src, zf.open(zi, "w", force_zip64=True) as dst:
                while True:
                    b = src.read(1 << 20)
                    if not b:
                        break
                    crc = zlib.crc32(b, crc)
                    dst.write(b)
            if (crc & 0xFFFFFFFF) != e["crc"]:
                sys.exit("CRC differs from the manifest: " + e["n"])
    size = os.path.getsize(out)
    print("%s: %d entries, %.1f MB" % (out, len(man["entries"]), size / 1e6))
    if split_mb and size > split_mb * 1024 * 1024:
        part, n = split_mb * 1024 * 1024, 0
        with open(out, "rb") as src:
            while True:
                chunk = src.read(part)
                if not chunk:
                    break
                n += 1
                with open("%s.%03d" % (out, n), "wb") as dst:
                    dst.write(chunk)
        os.remove(out)
        print("  split into %d parts (join: copy /b a+b out.zip, or cat a b > out.zip)" % n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", choices=sorted(PACKS))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", default=DIST_DIR)
    ap.add_argument("--split", type=int, default=0, help="MB per part, 0 = never split")
    a = ap.parse_args()
    if not a.pack and not a.all:
        ap.error("--pack or --all")
    for p in (sorted(PACKS) if a.all else [a.pack]):
        if a.all and not os.path.exists(os.path.join(MANIFEST_DIR, p + ".json")):
            print(p + ": nothing imported yet, no zip")
            continue
        build(p, a.out, a.split)


if __name__ == "__main__":
    main()
