# SPDX-License-Identifier: GPL-2.0-or-later
"""Extract a pack zip into packs/<pack>/ and write manifests/<pack>.json.

Use it for the first import and for every update: files that did not change
are left alone, files the zip no longer has are deleted.

  python -I tools/import_zip.py "E:/ffDownloads/PST EE Forever HD Areas ....zip" [--pack hd-areas]
"""
import argparse, json, os, shutil, sys, zipfile, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from packs import PACKS, PACKS_DIR, MANIFEST_DIR, guess_pack, out_name  # noqa: E402


def crc_of(path):
    c = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                return c & 0xFFFFFFFF
            c = zlib.crc32(b, c)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--pack", choices=sorted(PACKS))
    a = ap.parse_args()
    pack = a.pack or guess_pack(a.zip)
    if not pack:
        sys.exit("cannot tell which pack this is from the name; pass --pack %s" % "|".join(PACKS))
    dest = os.path.join(PACKS_DIR, pack)
    os.makedirs(dest, exist_ok=True)
    os.makedirs(MANIFEST_DIR, exist_ok=True)
    zf = zipfile.ZipFile(a.zip)
    entries, wanted, wrote, kept = [], set(), 0, 0
    for zi in zf.infolist():
        name = zi.filename
        if zi.is_dir():
            continue
        parts = name.split("/")
        if name.startswith("/") or ".." in parts or ":" in name:
            sys.exit("unsafe path in zip: " + name)
        target = os.path.join(dest, *parts)
        wanted.add(os.path.normcase(os.path.abspath(target)))
        entries.append({"n": name, "c": zi.compress_type, "t": list(zi.date_time),
                        "x": zi.external_attr, "s": zi.file_size, "crc": zi.CRC})
        if os.path.isfile(target) and os.path.getsize(target) == zi.file_size and crc_of(target) == zi.CRC:
            kept += 1
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zf.open(zi) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        if crc_of(target) != zi.CRC:
            sys.exit("CRC mismatch after extracting " + name)
        wrote += 1
    removed = 0
    for d, _, files in os.walk(dest):
        for f in files:
            p = os.path.join(d, f)
            if os.path.normcase(os.path.abspath(p)) not in wanted:
                os.remove(p)
                removed += 1
    for d, _, _ in sorted(os.walk(dest), key=lambda x: -len(x[0])):
        if d != dest and not os.listdir(d):
            os.rmdir(d)
    man = {"pack": pack, "zip": out_name(pack), "source": os.path.basename(a.zip), "count": len(entries)}
    with open(os.path.join(MANIFEST_DIR, pack + ".json"), "w", newline="\n") as f:
        f.write("{\n")
        for k, v in man.items():
            f.write("  %s: %s,\n" % (json.dumps(k), json.dumps(v)))
        f.write('  "entries": [\n')
        f.write(",\n".join("    " + json.dumps(e, separators=(",", ":")) for e in entries))
        f.write("\n  ]\n}\n")
    print("%s: %d files, wrote %d, unchanged %d, removed %d" % (pack, len(entries), wrote, kept, removed))


if __name__ == "__main__":
    main()
