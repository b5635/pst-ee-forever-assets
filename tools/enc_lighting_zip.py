# SPDX-License-Identifier: GPL-2.0-or-later
"""pst_encounters-lighting.zip: what PST Forever's dynamic lighting needs for the Encounters mod's own content.

  python -I tools/enc_lighting_zip.py [--import]

  pst_forever/assets/sprites/depth/<BAM>.DEP      depth maps of the ported creatures some ambush group spawns
                                                   (made by `launch.py enc-depth` into <MAPGEN_ROOT>/depth)
  pst_forever/assets/lighting/<AREA>/...           lighting maps of the ambush maps, once <MAPGEN_ROOT>/lighting/<AREA>/ has them
                                                   (lights.txt, height.bin, normal.bin, ao.bin; no generator for the mod's maps yet)

Only what the mod uses goes in, like hd_pack.py. Missing depth maps are listed and left out. --import: into packs/ as well.
"""
import argparse, os, subprocess, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import settings  # noqa: E402

DATE = (2026, 12, 19, 0, 0, 0)  # fixed, so the same files make the same zip
LIGHT_FILES = ("lights.txt", "height.bin", "normal.bin", "ao.bin")


def used_bams():
    """Port BAMs of the families some ambush group spawns (hd_pack.port_families)."""
    sys.path.insert(0, os.path.join(settings.get("ENCOUNTERS_REPO"), "research", "tools", "mapgen"))
    import hd_pack
    fam = hd_pack.port_families()
    bams = sorted(f[:-4].upper() for f in os.listdir(os.path.join(hd_pack.MOD, "ports")) if f.upper().endswith(".BAM"))
    return [b for b in bams if any(b.startswith(r) for r in fam.values())]


def files():
    root = settings.get("MAPGEN_ROOT")
    out, missing = [], []
    for b in used_bams():
        p = os.path.join(root, "depth", b + ".DEP")
        (out.append((p, f"pst_forever/assets/sprites/depth/{b}.DEP")) if os.path.exists(p) else missing.append(b))
    light = os.path.join(root, "lighting")
    for ar in sorted(os.listdir(light)) if os.path.isdir(light) else ():
        have = [f for f in LIGHT_FILES if os.path.exists(os.path.join(light, ar, f))]
        if len(have) == len(LIGHT_FILES):
            out += [(os.path.join(light, ar, f), f"pst_forever/assets/lighting/{ar}/{f}") for f in have]
    return out, missing


def write_zip(path, fs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path + ".part", "w") as zf:
        for src, arc in fs:
            zi = zipfile.ZipInfo(arc, DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            with open(src, "rb") as f:
                zf.writestr(zi, f.read())
    os.replace(path + ".part", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--import", dest="imp", action="store_true")
    a = ap.parse_args()
    fs, missing = files()
    if missing:
        print(f"{len(missing)} used BAMs have no depth map yet (launch.py enc-depth): {' '.join(missing[:12])}{' ...' if len(missing) > 12 else ''}")
    if not fs:
        sys.exit("nothing to pack yet")
    path = os.path.join(settings.get("MAPGEN_ROOT"), "dist", "pst_encounters-lighting.zip")
    write_zip(path, fs)
    print(f"{path}: {len(fs)} files, {os.path.getsize(path) / 1e6:.1f} MB")
    if a.imp:
        subprocess.run([sys.executable, "-I", os.path.join(HERE, "import_zip.py"), path, "--pack", "pst-encounters-lighting"], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
