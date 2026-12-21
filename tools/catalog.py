# SPDX-License-Identifier: GPL-2.0-or-later
"""What has been upscaled and what hasn't, for PST Forever and the Planescape Torment Encounters mod.

  python -I tools/catalog.py                    rewrite catalog/ (CATALOG.md, catalog.json, catalog.csv) and print the summary
  python -I tools/catalog.py --no-write         only print
  python -I tools/catalog.py --list KEY [--status todo,partial]    names, one per line (KEY: see the summary)

Each thing that can be upscaled gets one status:
  packed   in this repo's packs/ (goes out with the next release)
  built    made on this PC, but not in packs/ yet, or different from the copy there (import it)
  partial  some of the upscaling is done (clips, pieces or the x4 master), not built yet
  todo     nothing done yet
  skip     nothing to upscale (empty placeholder animation)
Paths come from .env (see .env.sample). Standard library only; reads Forever's and the Encounters mod's files, never writes them.
"""
import argparse, ast, csv, datetime, glob, io, json, os, re, struct, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings  # noqa: E402

ROOT = settings.ROOT
PACKS = os.path.join(ROOT, "packs")
OUT_DIR = os.path.join(ROOT, "catalog")
STATUSES = ("packed", "built", "partial", "todo", "skip")
HIRES = "pst_forever/assets/hires"


class Ctx:
    def __init__(self):
        e = settings.load()
        self.forever = e.get("FOREVER_REPO", "")
        self.enc = e.get("ENCOUNTERS_REPO", "")
        self.game = e.get("GAME_DIR", "")
        self.work = e.get("HIRES_WORK", "")
        self.mapgen = e.get("MAPGEN_ROOT", "")
        self.game_hires = os.path.join(self.game, "pst_forever", "assets", "hires")
        self._key = None

    def ieres(self):
        """Forever's tools/ieres.py (standard library), pointed at our game folder."""
        sys.path.insert(0, os.path.join(self.forever, "tools"))
        import ieres
        ieres.GAME = self.game
        return ieres


def packed_file(pack, rel):
    p = os.path.join(PACKS, pack, *rel.split("/"))
    return p if os.path.isfile(p) else None


def size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return -1


def status_of(packed, built, partial=False, skip=False):
    """(status, note) from the paths found."""
    if built and packed:
        return ("packed", "") if size(built) == size(packed) else ("built", "newer than the copy in packs/")
    if built:
        return "built", "not in packs/ yet"
    if packed:
        return "packed", ""
    if skip:
        return "skip", "nothing to upscale"
    return ("partial", "") if partial else ("todo", "")


def clips_in(folder):
    """{NAME: count} of NAME_NN.npz clip files."""
    out = {}
    for f in os.listdir(folder) if os.path.isdir(folder) else ():
        m = re.match(r"(.+)_\d+\.npz$", f, re.I)
        if m:
            n = m.group(1).upper()
            out[n] = out.get(n, 0) + 1
    return out


def not_done(cat):
    """Statuses that still need work. Allowed sprites that are built are done: they wait for the mod to use them."""
    return ("partial", "todo") if cat == "encounters-allowed" else ("built", "partial", "todo")


def item(cat, group, name, st, note="", **extra):
    return dict(category=cat, group=group, name=name, status=st[0], note=note or st[1], **extra)


# ---- PST Forever -------------------------------------------------------------------------------------------------------

def forever_areas(c):
    I = c.ieres()
    weds = sorted(n for (n, e) in I.load_key() if e == "WED")
    out = []
    for w in weds:
        d = os.path.join(c.work, w)
        built = os.path.join(d, "build", w + ".TIS")
        built = built if os.path.exists(os.path.join(d, "done.json")) and os.path.isfile(built) else None
        partial = os.path.isdir(os.path.join(d, "parts")) or bool(glob.glob(os.path.join(d, "*-x4*.png")))
        out.append(item("forever-areas", w[:4] + "xx", w, status_of(packed_file("hd-areas", f"{HIRES}/{w}.TIS"), built, partial)))
    return out


def _rows(path):
    with open(path, encoding="utf-8") as f:
        return [l.rstrip("\n").split("\t") for l in f if l.strip() and l[0] != "#" and "\t" in l]


def forever_creatures(c):
    hires = os.path.join(c.forever, "tools", "hires")
    rows = _rows(os.path.join(c.forever, "tools", "sprite_depth", "character_bams.txt"))
    names = {}
    for r in rows:
        if r[0] in ("POSMAIN", "IGHEAD"):  # drawn as area animations (sprites.py NOT_HERE)
            continue
        words = r[1].split(" ")
        names.setdefault(r[0], " ".join(words[1:-1]) if len(words) > 2 else r[1])
    for r in _rows(os.path.join(hires, "ground_bams.txt")):
        names.setdefault(r[0], "Loot pile icons")
    clips = clips_in(os.path.join(c.work, "sprites", "each"))
    out = []
    for n, who in sorted(names.items(), key=lambda x: (x[1], x[0])):
        built = os.path.join(c.game_hires, "sprites", n + ".HDS")
        st = status_of(packed_file("hd-creatures", f"{HIRES}/sprites/{n}.HDS"), built if os.path.isfile(built) else None, n in clips)
        out.append(item("forever-creatures", who, n, st))
    return out


def _effect_like(c, cat, sub, work_sub, names):
    clips = clips_in(os.path.join(c.work, *work_sub))
    out = []
    for n, group in names:
        built = next((p for p in (os.path.join(c.game_hires, sub, n + x) for x in (".HDS", ".HDM")) if os.path.isfile(p)), None)
        packed = packed_file("hd-effects", f"{HIRES}/{sub}/{n}.HDS")
        if built and not built.endswith(".HDS"):
            built = None
        out.append(item(cat, group, n, status_of(packed, built, n in clips)))
    return out


def forever_effects(c):
    rows = _rows(os.path.join(c.forever, "tools", "hires", "effect_bams.txt"))
    return _effect_like(c, "forever-effects", "effects", ("effects", "each"), [(r[0], r[3] if len(r) > 3 else "") for r in rows])


def forever_anims(c):
    """Area animations: every BAM an ARE places (area_anims.py placed()), grouped by the first area that has it."""
    I = c.ieres()
    first = {}
    for n, e in sorted(I.load_key()):
        if e != "ARE":
            continue
        d = I.read(n, e)
        if not d:
            continue
        wed = d[8:16].split(b"\0")[0].decode("latin1").upper()
        cnt, off = struct.unpack_from("<II", d, 0xAC)
        for i in range(cnt):
            q = off + i * 76
            b = d[q + 0x28:q + 0x30].split(b"\0")[0].decode("latin1").upper()
            if b and b != "POSSHAD":  # area_anims.py LEAVE
                first.setdefault(b, wed)
    return _effect_like(c, "forever-anims", "anims", ("anims",), sorted(first.items(), key=lambda x: (x[1], x[0])))


def forever_portraits(c):
    src = open(os.path.join(c.forever, "tools", "hires", "portraits.py"), encoding="utf-8").read()
    lists = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "id", "") in ("WHO", "NOONE"):
            lists[node.targets[0].id] = ast.literal_eval(node.value)
    who, noone = lists["WHO"], lists["NOONE"]
    names = [(k + w, k) for k in ("STP", "IVP") for w in who + noone] + [("WMP" + w, "WMP") for w in who + ["NAM1"]]
    kinds = {"STP": "Character sheet portraits", "IVP": "Paperdolls", "WMP": "Bottom bar faces"}
    out = []
    for n, k in names:
        ext = ".BAM" if k == "WMP" else ".MOS"
        built = os.path.join(c.game_hires, "portraits", n + ext)
        st = status_of(packed_file("hd-portraits", f"{HIRES}/portraits/{n}{ext}"), built if os.path.isfile(built) else None)
        out.append(item("forever-portraits", kinds[k], n, st))
    return out


def forever_lighting(c):
    """Lighting maps per area (GemRB's tools/lighting/scenegen.py) in the lighting pack."""
    I = c.ieres()
    out = []
    for w in sorted(n for (n, e) in I.load_key() if e == "WED"):
        got = [packed_file("lighting", f"pst_forever/assets/lighting/{w}/{f}") for f in ("lights.txt", "height.bin", "normal.bin", "ao.bin")]
        inst = os.path.join(c.game, "pst_forever", "assets", "lighting", w, "height.bin")
        st = ("packed", "") if all(got) else ("built", "in the game folder only") if os.path.exists(inst) else ("todo", "no lighting maps")
        out.append(item("forever-lighting", w[:4] + "xx", w, st))
    return out


def forever_depth(c):
    """Sprite depth maps (.DEP) of every creature BAM (Forever's tools/sprite_depth) in the lighting pack."""
    rows = _rows(os.path.join(c.forever, "tools", "sprite_depth", "character_bams.txt"))
    out = []
    for r in rows:
        words = r[1].split(" ")
        who = " ".join(words[1:-1]) if len(words) > 2 else r[1]
        inst = os.path.join(c.game, "pst_forever", "assets", "sprites", "depth", r[0] + ".DEP")
        packed = packed_file("lighting", f"pst_forever/assets/sprites/depth/{r[0]}.DEP")
        # the installed copy differs in bytes from the packed one (the zips are repacked with zstd): packed counts
        st = ("packed", "") if packed else status_of(None, inst if os.path.isfile(inst) else None)
        if st[0] == "todo":
            st = ("todo", "no depth map (sprite_depth.py run)")
        out.append(item("forever-depth", who, r[0], st))
    return out


def forever_uncovered(c):
    """Files in the game's pst_forever folder that neither the newest mod zip (Forever's build/package) nor any pack here has.
    Settings, logs and caches are the player's own and don't count."""
    import zipfile
    have = set()
    for m in glob.glob(os.path.join(ROOT, "manifests", "*.json")):
        with open(m, encoding="utf-8") as f:
            have |= {e["n"].lower() for e in json.load(f)["entries"]}
    def ver(p):
        m = re.search(r"v(\d+)\.(\d+)\.(\d+)\.zip$", p)
        return tuple(map(int, m.groups())) if m else (-1,)
    mods = sorted(glob.glob(os.path.join(c.forever, "build", "package", "v*", "pst_forever-v*.zip")), key=ver)
    if not mods:
        raise RuntimeError("no mod zip in Forever's build/package: make one with its pack window")
    have |= {n.lower() for n in zipfile.ZipFile(mods[-1]).namelist()}
    base = os.path.join(c.game, "pst_forever")
    out = []
    for d, _, fs in os.walk(base):
        for f in fs:
            rel = os.path.relpath(os.path.join(d, f), base).replace("\\", "/")
            top = rel.split("/")[0].lower()
            if top in ("logs", "cache", "config_media") or "/" not in rel and f.lower().endswith((".ini", ".bak", ".log")):
                continue
            if ("pst_forever/" + rel).lower() not in have:
                out.append(item("forever-uncovered", os.path.dirname(rel) or "(top)", rel, ("built", ""),
                                f"in the game folder, in no zip (checked against {os.path.basename(mods[-1])})"))
    return out


# ---- Planescape Torment Encounters -------------------------------------------------------------------------------------

def _mapgen_import(c, *mods):
    sys.path.insert(0, os.path.join(c.enc, "research", "tools", "mapgen"))
    return [__import__(m) for m in mods]


def encounters_areas(c):
    (mapset,) = _mapgen_import(c, "mapset")
    mod_areas = {f[:-4].upper() for f in os.listdir(os.path.join(c.enc, "mod", "pst_encounters", "areas")) if f.upper().endswith(".ARE")}
    out = []
    for m in mapset.maps():
        ar = m[0]
        hd = os.path.join(c.mapgen, "hd")
        master = os.path.isfile(os.path.join(hd, f"{ar}-x4.png"))
        built = os.path.join(c.mapgen, "mod_build", ar, "hd", ar + ".TIS")
        st = status_of(packed_file("pst-encounters-hd-areas", f"{HIRES}/{ar}.TIS"), built if os.path.isfile(built) else None,
                       master or os.path.isdir(os.path.join(hd, f"{ar}-x4-parts")))
        note = "x4 master done, HD tileset not built (areagen.py --tiles)" if st[0] == "partial" and master else ""
        out.append(item("encounters-areas", "Ambush maps" if ar in mod_areas else "Maps the mod doesn't install", ar, st, note))
    return out


def tiny_bam(path):
    """True when every frame is 8x8 or smaller (BG2 placeholder animations: Forever's sprites.jobs() makes no clips)."""
    b = open(path, "rb").read()
    if b[:4] == b"BAMC":
        b = zlib.decompress(b[12:])
    if b[:8] != b"BAM V1  ":
        return False
    n = struct.unpack_from("<H", b, 8)[0]
    off = struct.unpack_from("<I", b, 12)[0]
    return all(max(struct.unpack_from("<HH", b, off + i * 12)) <= 8 for i in range(n))


def encounters_creatures(c):
    ports = os.path.join(c.enc, "mod", "pst_encounters", "ports")
    fam = {}  # resref -> animation id
    for ini in os.listdir(ports):
        if ini.upper().endswith(".INI"):
            m = re.search(r"^resref=(\w+)", open(os.path.join(ports, ini), encoding="latin-1").read(), re.M)
            if m:
                fam[m.group(1).upper()] = int(ini[:-4], 16)
    used = set()
    try:
        (modgen,) = _mapgen_import(c, "modgen")
        ids = {modgen.C[r]["anim"] for g in modgen.G for r in modgen.members(g) if modgen.C[r].get("anim") is not None}
        used = {r for r, a in fam.items() if a in ids}
    except Exception as e:  # the mod's tables changed shape: everything counts as in use
        print(f"encounters-creatures: can't tell which ports are used ({e})", file=sys.stderr)
        used = set(fam)
    sp = os.path.join(c.mapgen, "hd_sprites")
    clips = clips_in(os.path.join(sp, "work"))
    out = []
    for f in sorted(os.listdir(ports)):
        if not f.upper().endswith(".BAM"):
            continue
        b = f[:-4].upper()
        res = max((r for r in fam if b.startswith(r)), key=len, default=None)
        if res is None:
            continue
        built = os.path.join(sp, "out", b + ".HDS")
        st = status_of(packed_file("pst-encounters-hd-creatures", f"{HIRES}/sprites/{b}.HDS"), built if os.path.isfile(built) else None,
                       b in clips, skip=tiny_bam(os.path.join(ports, f)))
        group = f"{res} (0x{fam[res]:04X})" + ("" if res in used else ", not used by any ambush group")
        out.append(item("encounters-creatures", group, b, st, in_use=res in used))
    return out


def encounters_depth(c):
    """Depth maps (.DEP) of the mod's ported creatures, for Forever's dynamic lighting (launch.py enc-depth)."""
    ports = os.path.join(c.enc, "mod", "pst_encounters", "ports")
    fam = {}
    for ini in os.listdir(ports):
        if ini.upper().endswith(".INI"):
            m = re.search(r"^resref=(\w+)", open(os.path.join(ports, ini), encoding="latin-1").read(), re.M)
            if m:
                fam[m.group(1).upper()] = int(ini[:-4], 16)
    out = []
    for f in sorted(os.listdir(ports)):
        if not f.upper().endswith(".BAM"):
            continue
        b = f[:-4].upper()
        res = max((r for r in fam if b.startswith(r)), key=len, default=None)
        if res is None:
            continue
        built = os.path.join(c.mapgen, "depth", b + ".DEP")
        st = status_of(packed_file("pst-encounters-lighting", f"pst_forever/assets/sprites/depth/{b}.DEP"),
                       built if os.path.isfile(built) else None, skip=tiny_bam(os.path.join(ports, f)))
        out.append(item("encounters-depth", f"{res} (0x{fam[res]:04X})", b, st))
    return out


def encounters_lighting(c):
    """Forever's lighting maps of the ambush maps: GemRB's tools/lighting/scenegen.py through enc_lighting.py, which feeds it
    the mod's loose area files and decodes their PVRZ tilesets."""
    (mapset,) = _mapgen_import(c, "mapset")
    out = []
    for m in mapset.maps():
        ar = m[0]
        d = os.path.join(c.mapgen, "lighting", ar)
        built = os.path.join(d, "height.bin") if all(os.path.exists(os.path.join(d, f)) for f in ("lights.txt", "height.bin", "normal.bin", "ao.bin")) else None
        st = status_of(packed_file("pst-encounters-lighting", f"pst_forever/assets/lighting/{ar}/height.bin"), built)
        out.append(item("encounters-lighting", "Ambush maps", ar, st,
                        ""))
    return out


def encounters_allowed(c):
    """Every other sprite on the mod's allowed list (enc_allowed.py). Upscaled ahead of time; packed only once the mod ports it."""
    import enc_allowed
    keep, _left = enc_allowed.bams()
    sp = os.path.join(c.mapgen, "hd_sprites")
    clips = clips_in(os.path.join(sp, "work"))
    out = []
    for b, info in sorted(keep.items()):
        built = os.path.join(sp, "out", b + ".HDS")
        st = status_of(None, built if os.path.isfile(built) else None, b in clips)
        if st[0] == "built":
            kept = os.path.join(ROOT, "stash", "pst-encounters-hd-sprites", b + ".HDS")
            kept = os.path.isfile(kept) and os.path.getsize(kept) == os.path.getsize(built)
            st = ("built", ("kept in stash/ (in the repo); " if kept else "not in the repo yet (enc_stash.py); ") + "packed once the mod uses it")
        out.append(item("encounters-allowed", f"{info['card']} [{info['prefix']}]", b, st))
    return out


CATEGORIES = [
    # key, project, title, pack, function
    ("forever-areas", "PST Forever", "HD areas", "hd-areas", forever_areas),
    ("forever-creatures", "PST Forever", "HD creatures", "hd-creatures", forever_creatures),
    ("forever-effects", "PST Forever", "HD spell effects", "hd-effects", forever_effects),
    ("forever-anims", "PST Forever", "HD area animations", "hd-effects", forever_anims),
    ("forever-portraits", "PST Forever", "HD portraits", "hd-portraits", forever_portraits),
    ("forever-lighting", "PST Forever", "Area lighting maps", "lighting", forever_lighting),
    ("forever-depth", "PST Forever", "Sprite depth maps (lighting)", "lighting", forever_depth),
    ("forever-uncovered", "PST Forever", "Other game files no download has", "lighting (or the mod zip)", forever_uncovered),
    ("encounters-areas", "PST Encounters", "HD ambush maps", "pst-encounters-hd-areas", encounters_areas),
    ("encounters-creatures", "PST Encounters", "HD ported creatures", "pst-encounters-hd-creatures", encounters_creatures),
    ("encounters-allowed", "PST Encounters", "HD allowed sprites, not ported yet", "none until the mod uses them", encounters_allowed),
    ("encounters-depth", "PST Encounters", "Sprite depth maps (lighting)", "pst-encounters-lighting", encounters_depth),
    ("encounters-lighting", "PST Encounters", "Area lighting maps", "pst-encounters-lighting", encounters_lighting),
]
TITLES = {k: t for k, _p, t, _pk, _f in CATEGORIES}


def collect(only=None, log=lambda m: print(m, file=sys.stderr)):
    c = Ctx()
    items, errors = [], {}
    for key, _proj, title, _pack, fn in CATEGORIES:
        if only and key not in only:
            continue
        try:
            items += fn(c)
        except Exception as e:
            errors[key] = f"{type(e).__name__}: {e}"
            log(f"{key}: {errors[key]}")
    return items, errors


def counts(items):
    out = {}
    for it in items:
        d = out.setdefault(it["category"], dict.fromkeys(STATUSES, 0))
        d[it["status"]] += 1
    return out


def group_counts(items, cat):
    out = {}
    for it in items:
        if it["category"] == cat:
            d = out.setdefault(it["group"], dict.fromkeys(STATUSES, 0))
            d[it["status"]] += 1
    return out


def summary_lines(items, errors):
    cs = counts(items)
    w = max(len(k) for k, *_ in CATEGORIES)
    lines = [f"{'key':{w}s}  {'total':>6s} " + " ".join(f"{s:>7s}" for s in STATUSES)]
    for key, *_ in CATEGORIES:
        if key in errors:
            lines.append(f"{key:{w}s}  ERROR {errors[key]}")
        elif key in cs:
            d = cs[key]
            lines.append(f"{key:{w}s}  {sum(d.values()):6d} " + " ".join(f"{d[s]:7d}" for s in STATUSES))
    return lines


def markdown(items, errors, when):
    cs = counts(items)
    t = ["# Upscaling catalog", "",
         f"Made by `tools/catalog.py` on {when}. Don't edit by hand: run `catalog.bat` (or the window's Catalog tab) again.", "",
         "Status: **packed** = in `packs/`, goes out with the next release. **built** = made on the main PC but not imported yet "
         "(or newer than the copy in `packs/`). **partial** = some clips or pieces done. **todo** = nothing yet. "
         "**skip** = nothing to upscale.", ""]
    for proj in ("PST Forever", "PST Encounters"):
        t += [f"## {proj}", "", "| What | Pack | Total | Packed | Built | Partial | Todo | Skip |", "|---|---|---:|---:|---:|---:|---:|---:|"]
        for key, p, title, pack, _f in CATEGORIES:
            if p != proj:
                continue
            if key in errors:
                t.append(f"| {title} | `{pack}` | error: {errors[key]} | | | | | |")
                continue
            d = cs.get(key, dict.fromkeys(STATUSES, 0))
            t.append(f"| {title} (`{key}`) | `{pack}` | {sum(d.values())} | " + " | ".join(str(d[s]) for s in STATUSES) + " |")
        t.append("")
    for key, proj, title, pack, _f in CATEGORIES:
        gs = group_counts(items, key)
        if not gs:
            continue
        open_ = {g: d for g, d in gs.items() if sum(d[s] for s in not_done(key))}
        t += [f"### {proj}: {title}", ""]
        if not open_:
            t += [f"All {len(gs)} groups are done.", ""]
            continue
        t += [f"{len(gs) - len(open_)} of {len(gs)} groups are done. The rest:", "",
              "| Group | Packed | Built | Partial | Todo | Not done yet |", "|---|---:|---:|---:|---:|---|"]
        for g in sorted(open_):
            d = open_[g]
            names = [it["name"] for it in items if it["category"] == key and it["group"] == g and it["status"] in not_done(key)]
            shown = " ".join(names[:12]) + (f" (+{len(names) - 12})" if len(names) > 12 else "")
            t.append(f"| {g} | {d['packed']} | {d['built']} | {d['partial']} | {d['todo']} | {shown} |")
        t.append("")
    return "\n".join(t) + "\n"


def write(items, errors):
    os.makedirs(OUT_DIR, exist_ok=True)
    when = datetime.date.today().isoformat()
    data = {"generated": when, "statuses": STATUSES, "categories": [
        {"key": k, "project": p, "title": t, "pack": pk, "counts": counts(items).get(k), "error": errors.get(k)}
        for k, p, t, pk, _f in CATEGORIES], "items": items}
    files = {"catalog.json": json.dumps(data, indent=1) + "\n", "CATALOG.md": markdown(items, errors, when)}
    s = io.StringIO()
    w = csv.writer(s, lineterminator="\n")
    w.writerow(["category", "group", "name", "status", "note"])
    for it in items:
        w.writerow([it["category"], it["group"], it["name"], it["status"], it["note"]])
    files["catalog.csv"] = s.getvalue()
    for name, text in files.items():
        with open(os.path.join(OUT_DIR, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return [os.path.join(OUT_DIR, n) for n in files]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--list", metavar="KEY", choices=[k for k, *_ in CATEGORIES])
    ap.add_argument("--status", default="todo,partial,built", help="with --list: which statuses (default todo,partial,built)")
    a = ap.parse_args()
    if a.list:
        items, errors = collect({a.list})
        if errors:
            sys.exit(errors[a.list])
        want = set(a.status.split(","))
        for it in items:
            if it["status"] in want:
                print(it["name"])
        return 0
    if settings.using_sample():
        print("no .env: using .env.sample as it is", file=sys.stderr)
    items, errors = collect()
    print("\n".join(summary_lines(items, errors)))
    if not a.no_write:
        for p in write(items, errors):
            print("wrote", os.path.relpath(p, ROOT))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
