# SPDX-License-Identifier: GPL-2.0-or-later
"""The BG2:EE and IWD:EE creature sprites the Encounters mod may use (the main page of its sprite gallery), as BAMs to upscale.

  python -I tools/enc_allowed.py          how many cards and BAMs, and which are left out

Source: <ENCOUNTERS_REPO>/docs/sprite_gallery/sprite_index.csv, rows on page "main" (filtered-out and wrong-size rows stay out).
A card's BAMs are every BAM in its game whose name starts with the card's prefix, as research/tools/mapgen/ports.py takes them.
BG2:EE wins when both games have the prefix. Left out: BAMs the mod has ported already (the ports folder is used for those),
empty placeholders (every frame 8x8 or smaller), and names PST already has (an .HDS of that name would replace PST's own).
Reads the games through research/tools/ie.py (read-only). Standard library only.
"""
import csv, json, os, struct, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings  # noqa: E402

CACHE = os.path.join(settings.ROOT, ".cache", "enc_allowed.json")
GAME_ORDER = ("bg2ee", "iwdee")
_games, _bams = {}, None


def repo():
    return settings.get("ENCOUNTERS_REPO")


def game(gid):
    if gid not in _games:
        sys.path.insert(0, os.path.join(repo(), "research", "tools"))
        from ie import Game
        _games[gid] = Game(gid)
    return _games[gid]


def cards():
    """{prefix: (game, animation id or None, card name)} of the gallery's main page."""
    out = {}
    path = os.path.join(repo(), "docs", "sprite_gallery", "sprite_index.csv")
    with open(path, encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["page"] == "main" and r["bam_prefix"]]
    for r in sorted(rows, key=lambda r: GAME_ORDER.index(r["game"]) if r["game"] in GAME_ORDER else 9):
        aid = int(r["animation_id"], 16) if r["animation_id"].startswith("0x") else None
        out.setdefault(r["bam_prefix"].upper(), (r["game"], aid, r["card"]))
    return out


def tiny(raw):
    if raw[:4] == b"BAMC":
        raw = zlib.decompress(raw[12:])
    if raw[:8] != b"BAM V1  ":
        return False
    n, off = struct.unpack_from("<H", raw, 8)[0], struct.unpack_from("<I", raw, 12)[0]
    return all(max(struct.unpack_from("<HH", raw, off + i * 12)) <= 8 for i in range(n))


def ported():
    d = os.path.join(repo(), "mod", "pst_encounters", "ports")
    return {f[:-4].upper() for f in os.listdir(d) if f.upper().endswith(".BAM")} if os.path.isdir(d) else set()


def bams():
    """({BAM: {prefix, game, aid, card}}, {BAM: why it's left out}). Cached by game file sizes."""
    global _bams
    if _bams is not None:
        return _bams
    cs = cards()
    cache = {}
    try:
        cache = json.load(open(CACHE, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    have_port, pst = ported(), None
    keep, left, seen = {}, {}, {}
    names = {gid: [n for n, _ in game(gid).names("BAM")] for gid in {c[0] for c in cs.values()}}
    for pre, (gid, aid, card) in sorted(cs.items()):
        for b in names.get(gid, ()):
            if not b.startswith(pre) or b in seen:
                continue
            seen[b] = pre
            if b in have_port:
                continue  # the ports folder has it (with its moved shadow)
            if pst is None:
                pst = {n for n, _ in game("pstee_clean").names("BAM")}
            if b in pst:
                left[b] = "PST has a BAM of that name"
                continue
            k = f"{gid}/{b}"
            if k not in cache:
                cache[k] = tiny(game(gid).read(b, "BAM"))
            if cache[k]:
                left[b] = "empty placeholder"
                continue
            keep[b] = {"prefix": pre, "game": gid, "aid": aid, "card": card}
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f)
    _bams = keep, left
    return _bams


def read_bam(name):
    info = bams()[0].get(name.upper())
    return game(info["game"]).read(name, "BAM") if info else None


def split_prefixes():
    """Prefixes whose animation INI says split_bams=1 (big creatures stored as pieces: hd_sprites stitches them)."""
    out = set()
    for pre, (gid, aid, _card) in cards().items():
        if aid is None:
            continue
        t = game(gid).text("%04X" % aid, "INI") or ""
        if any(l.strip().lower().replace(" ", "") == "split_bams=1" for l in t.splitlines()):
            out.add(pre)
    return out


def main():
    keep, left = bams()
    cs = cards()
    print(f"{len(cs)} cards on the main page, {len(keep)} BAMs to upscale beyond the mod's ports, {len(left)} left out")
    why = {}
    for b, w in left.items():
        why.setdefault(w, []).append(b)
    for w, bs in sorted(why.items()):
        print(f"  {w}: {len(bs)} ({' '.join(sorted(bs)[:10])}{' ...' if len(bs) > 10 else ''})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
