# SPDX-License-Identifier: GPL-2.0-or-later
"""Runs Forever's and the Encounters mod's upscaling scripts with the PCs from .env. Run it with HIRES_PYTHON
(the scripts need numpy, scipy and Pillow). Their own files are only imported, never changed.

  launch.py farm [farm.py args]          Forever's tools/hires/farm.py, with each PC's MAX_PX as its clip limit
  launch.py enc-sprites [--all] [hd_sprites.py args]   the Encounters mod's hd_sprites.py, same limits; --all adds every
                                         allowed BG2/IWD sprite (enc_allowed.py), not only the ported ones
  launch.py enc-tiles [AREA ...]         HD tilesets from finished x4 maps (areagen.build_hd), only where missing or older
  launch.py enc-depth [--all] [--only RE] [--force]   sprite depth maps (.DEP, for Forever's lighting) of the mod's ported
                                         creatures, with Forever's tools/sprite_depth (run it with DEPTH_PYTHON: torch);
                                         --all adds every allowed sprite. Written to <MAPGEN_ROOT>/depth

The window (hires_gui.py) builds these command lines; you can also run them by hand.
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings  # noqa: E402

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")


def caps():
    return {w.url: w.max_px for w in settings.workers() if w.max_px}


def farm(args):
    sys.path.insert(0, os.path.join(settings.get("FOREVER_REPO"), "tools", "hires"))
    import farm as F
    F.SERVERS.update(caps())
    sys.argv = [F.__file__] + args
    return F.main()


def mapgen():
    d = os.path.join(settings.get("ENCOUNTERS_REPO"), "research", "tools", "mapgen")
    sys.path.insert(0, d)
    os.chdir(d)
    return d


def allow_all(H, quiet=False):
    """hd_sprites over the mod's ports plus every allowed BG2/IWD sprite (enc_allowed.py): names, BAM loading and the split
    creatures see both. Built .HDS files go to the same out folder; hd_pack.py still packs only what the mod uses."""
    import re
    import enc_allowed as A
    keep = A.bams()[0]
    S, ports_names, ports_load, ports_fam = H.S, H.names, H.load_bam, H.families
    split = A.split_prefixes()

    def names(only=""):
        out = sorted(set(ports_names()) | set(keep))
        return [n for n in out if not only or re.search(only, n, re.I)]

    def load_bam(name):
        if name.upper() in keep:
            raw = A.read_bam(name)
            return S.decode_bam(raw), raw
        return ports_load(name)

    def families():
        out = ports_fam()
        alln = names()
        for n in keep:
            if n[:4] in split and re.fullmatch(r"\w{4}G\d", n):
                out[n] = [n] + [x for x in alln if x.startswith(n) and len(x) == len(n) + 1]
        return out

    H.names, H.load_bam, H.families = names, load_bam, families
    S.load_bam = load_bam
    if not quiet:
        print(f"all allowed sprites: {len(keep)} BAMs besides the mod's ports", flush=True)


def _allow_all_in_worker():
    """hd_sprites' build workers are fresh processes: patch their copy of the module the same way."""
    mapgen()
    import hd_sprites as H
    allow_all(H, quiet=True)


def enc_sprites(args):
    mapgen()
    import hd_sprites as H
    import argparse
    if "--all" in args:
        args = [a for a in args if a != "--all"]
        allow_all(H)
        H.POOL_INIT = _allow_all_in_worker
    os.environ["BUILD_CPU_PCT"] = settings.get("BUILD_CPU_PCT") or "60"
    H.CAP.update({w.host: w.max_px for w in settings.workers() if w.max_px})
    ap = argparse.ArgumentParser(prog="launch.py enc-sprites")  # the same arguments as hd_sprites.py's own
    ap.add_argument("cmd", choices=["status", "up", "build", "stitch", "farm"])
    ap.add_argument("--servers", default=H.FARM)
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(args)
    {"status": H.status, "up": H.up, "build": H.build, "stitch": H.st_up, "farm": H.farm}[a.cmd](a)
    return 0


def enc_tiles(args):
    mapgen()
    import areagen, mapset
    hd = os.path.join(settings.get("MAPGEN_ROOT"), "hd")
    done = 0
    for m in mapset.maps():
        ar = m[0]
        if args and ar not in args:
            continue
        src = os.path.join(hd, f"{ar}-x4.png")
        tis = os.path.join(areagen.OUT, ar, "hd", f"{ar}.TIS")
        if not os.path.exists(src):
            print(f"{ar}: no x4 map yet", flush=True)
            continue
        if os.path.exists(tis) and os.path.getmtime(tis) >= os.path.getmtime(src):
            continue
        n = areagen.build_hd(ar)
        print(f"{ar}: HD tileset, {n} files", flush=True)
        done += 1
    print(f"enc-tiles: {done} built", flush=True)
    return 0


def port_bams():
    d = os.path.join(settings.get("ENCOUNTERS_REPO"), "mod", "pst_encounters", "ports")
    return d, sorted(f[:-4].upper() for f in os.listdir(d) if f.upper().endswith(".BAM"))


def moved_shadows():
    """{BAM: entry} from the mod's lib/bamshadow.tsv (ports.py moved these shadows off palette entry 1)."""
    p = os.path.join(settings.get("ENCOUNTERS_REPO"), "mod", "pst_encounters", "lib", "bamshadow.tsv")
    rows = [l.split("\t") for l in open(p).read().splitlines() if l and l[0] != "#"] if os.path.exists(p) else []
    return {r[0].upper(): int(r[1]) for r in rows}


def enc_depth(args):
    import argparse, re
    ap = argparse.ArgumentParser(prog="launch.py enc-depth")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--batch", type=int, default=8)
    a = ap.parse_args(args)
    sys.path.insert(0, os.path.join(settings.get("FOREVER_REPO"), "tools", "sprite_depth"))
    import sprite_depth as SD
    ports, names = port_bams()
    moved = moved_shadows()
    keep = {}
    if a.all:
        import enc_allowed
        keep = enc_allowed.bams()[0]
    names = sorted(set(names) | set(keep))
    if a.only:
        names = [n for n in names if re.search(a.only, n, re.I)]

    def load_bam(name):
        p = os.path.join(ports, name.upper() + ".BAM")
        raw = open(p, "rb").read() if os.path.exists(p) else enc_allowed.read_bam(name)
        bam = SD.decode_bam(raw)
        if name.upper() in moved:
            SD.normalise_shadow(bam, moved[name.upper()], 0)
        return bam, raw

    SD.OUT_DIR = os.path.join(settings.get("MAPGEN_ROOT"), "depth")
    SD.read_list = lambda: names
    SD.heroes = lambda: []  # Forever's run() adds its own hero sprites, which are not this mod's
    SD.load_bam = load_bam
    print(f"enc-depth: {len(names)} BAMs -> {SD.OUT_DIR}", flush=True)
    SD.run(argparse.Namespace(only="", limit=0, force=a.force, dome_only=False, batch=a.batch))
    return 0


def main():
    cmds = {"farm": farm, "enc-sprites": enc_sprites, "enc-tiles": enc_tiles, "enc-depth": enc_depth}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    return cmds[sys.argv[1]](sys.argv[2:]) or 0


if __name__ == "__main__":
    sys.exit(main())
