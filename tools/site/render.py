# SPDX-License-Identifier: GPL-2.0-or-later
r"""Render the website's pictures from this repository's packed assets. Run with the upscaling venv:

  D:\hires\venv\Scripts\python.exe -I tools/site/render.py all

Reads the packs in this repo (.HDS sprites, .TIS + .PVRZ areas, MOS portraits with their PVRZ pages)
and, for the "before" side of comparisons, the vanilla game files through the PST-EE-Forever repo's
readers (FOREVER_REPO and GAME_DIR come from .env / .env.sample). Writes PNG/JPG/GIF into docs/assets
and the gallery manifest docs/assets/data/gallery.json. Original assets are never modified.

Portraits, paperdolls and faces come from the upscaled masters in HIRES_WORK/portraits when they are
there: the packed files are DXT5, and its 4x4 blocks show at browser size (in game the pictures are
drawn much smaller). The ports' "before" side is read from the BG2:EE and IWD:EE installs.

Sub-commands: hds (dump one .HDS frame), portraits, sprites, effects, anims, areas, faces, hero,
manifest, all. Everything is idempotent: rerunning only rewrites what changed.
"""
import argparse, io, json, os, re, struct, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import settings  # noqa: E402

DOCS = os.path.join(ROOT, "docs")
IMG = os.path.join(DOCS, "assets", "img")
DATA = os.path.join(DOCS, "assets", "data")
PACKS = os.path.join(ROOT, "packs")
SPRITES = os.path.join(PACKS, "hd-creatures", "pst_forever", "assets", "hires", "sprites")
EFFECTS = os.path.join(PACKS, "hd-effects", "pst_forever", "assets", "hires", "effects")
ANIMS = os.path.join(PACKS, "hd-effects", "pst_forever", "assets", "hires", "anims")
AREAS = os.path.join(PACKS, "hd-areas", "pst_forever", "assets", "hires")
PORTRAITS = os.path.join(PACKS, "hd-portraits", "pst_forever", "assets", "hires", "portraits")
ENC_SPRITES = os.path.join(PACKS, "pst-encounters-hd-creatures", "pst_forever", "assets", "hires", "sprites")
ENC_STASH = os.path.join(ROOT, "stash", "pst-encounters-hd-sprites")

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

Image.MAX_IMAGE_PIXELS = None

# The Forever repo's readers: BAMs, TIS/WED, MOS, PVRZ.
FOREVER = settings.get("FOREVER_REPO")
sys.path += [os.path.join(FOREVER, "tools"), os.path.join(FOREVER, "tools", "hires"),
             os.path.join(FOREVER, "tools", "sprite_depth")]
import ieres  # noqa: E402
import ie  # noqa: E402
import mos as fmos  # noqa: E402
import sprite_depth as S  # noqa: E402

import portraits as fport  # noqa: E402
import enc_allowed  # noqa: E402

try:
    import zstandard
except ImportError:
    zstandard = None

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


def unpack(blob):
    if blob[:4] == ZSTD_MAGIC:
        if zstandard is None:
            raise RuntimeError("zstandard is required for zstd-packed streams")
        return zstandard.ZstdDecompressor().decompress(blob)
    return zlib.decompress(blob)


# ---------------------------------------------------------------- .HDS

def dds_rgba(data, w, h, fourcc):
    """Raw block-compressed pixel data -> RGBA, through Pillow's DDS plugin (as ie.decode_pvrz does)."""
    hdr = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x81007, h, w, len(data), 0, 1,
                      b"\0" * 44, 32, 4, fourcc, 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
    return Image.open(io.BytesIO(hdr + data)).convert("RGBA")


class Hds:
    """A .HDS file: HD frames (x4 RGBA blocks) plus the x1 picture the shader low-passes, per frame."""

    def __init__(self, path):
        b = self.raw = open(path, "rb").read()
        magic, ver, scale, margin, nf, nc, o_fr, o_cy, o_lu, nl, crc = struct.unpack_from("<4sHBBHHIIIII", b, 0)
        if magic != b"HDS1":
            raise ValueError(f"{path}: not HDS1 ({magic!r})")
        self.path, self.version, self.scale, self.margin = path, ver, scale, margin
        self.n, self.ncycles = nf, nc
        self.frames = [struct.unpack_from("<HHhhII", b, o_fr + i * 16) for i in range(nf)]
        self.cycles = [struct.unpack_from("<HH", b, o_cy + i * 4) for i in range(nc)]
        self.lookup = list(struct.unpack_from(f"<{nl}H", b, o_lu)) if nl else []

    def frame_size(self, i):
        w, h, _cx, _cy, _off, _size = self.frames[i]
        fw, fh = w + 2 * self.margin, h + 2 * self.margin
        return fw * self.scale, fh * self.scale, fw, fh

    def blob(self, i):
        _w, _h, _cx, _cy, off, size = self.frames[i]
        return unpack(self.raw[off:off + size]) if size else None

    def _parts(self, i):
        """(dxt5 byte count, x1 low byte count) of frame i's stream, as the engine's sprite_file.h does."""
        _w, _h, _cx, _cy, _off, _size = self.frames[i]
        _tw, _th, fw, fh = self.frame_size(i)
        dxt = ((fw * self.scale + 3) // 4) * ((fh * self.scale + 3) // 4) * 16  # DXT5: 16 bytes per 4x4 block
        low = fw * fh * 4
        return dxt, low

    def hd(self, i):
        """The x4 HD frame as RGBA (None when this frame was not upscaled)."""
        if not self.frames[i][5]:
            return None
        _tw, _th, fw, fh = self.frame_size(i)
        dxt, _low = self._parts(i)
        blob = self.blob(i)
        return dds_rgba(blob[:dxt], fw * self.scale, fh * self.scale, b"DXT5")

    def low(self, i):
        """The x1 picture stored with the frame (what the engine's shader starts from), as RGBA."""
        if not self.frames[i][5]:
            return None
        _tw, _th, fw, fh = self.frame_size(i)
        dxt, low = self._parts(i)
        blob = self.blob(i)
        rest = blob[dxt:dxt + low]
        if len(rest) < low:
            return None
        return Image.frombytes("RGBA", (fw, fh), rest)

    def cycle_frames(self, c):
        count, start = self.cycles[c]
        return [start + k for k in range(count)]

    def biggest_frame(self, cycle=0):
        """The frame with the most opaque pixels in a cycle (a clean pose to show)."""
        ids = self.cycle_frames(cycle) if cycle < len(self.cycles) else range(self.n)
        best, best_n = None, -1
        for i in ids:
            im = self.hd(i)
            if im is None:
                continue
            a = np.asarray(im)[..., 3]
            n = int((a > 8).sum())
            if n > best_n:
                best, best_n = i, n
        return best


# ---------------------------------------------------------------- vanilla BAM frames

def bam_rgba(bam, raw, i):
    """One BAM frame as RGBA. The transparent entry is the BAM's own (byte 11); entry 1 is the
    in-game shadow, dropped here. Anything else stays opaque."""
    f = bam.frames[i]
    idx = np.asarray(f.idx)
    pal = np.asarray(bam.palette)[..., :3]
    rgb = pal[idx]
    clear = (idx == raw[11]) | (idx == 1)
    alpha = np.where(clear, 0, 255).astype(np.uint8)
    return Image.fromarray(np.dstack([rgb, alpha[..., None]]), "RGBA")


def load_vanilla_bam(name):
    bam, raw = S.load_bam(name)
    return bam, raw


def matched_van(hds, van_img):
    """The game's frame on the HD frame's own canvas: upscaled by the HDS's factor and offset by
    its margin. Both sides of a comparison then share one canvas, so the slider aligns exactly."""
    w, h = van_img.size
    s, m = hds.scale, hds.margin
    canvas = Image.new("RGBA", ((w + 2 * m) * s, (h + 2 * m) * s), (0, 0, 0, 0))
    up = van_img.resize((w * s, h * s), Image.NEAREST)
    canvas.paste(up, (m * s, m * s), up)
    return canvas


def clean_frame(hd_img, x1_img, kind):
    """The engine's own display clean-up, emulated: the shipped .HDS frames are already cleaned at
    build time, but in game the display shader goes further — world-drawn effects take their colour
    as HD times the ratio of the HD low-pass to the x1 low-pass per channel (HIRES_PLAN.md), sprites
    keep nearest RGB inside with anti-aliased silhouette edges. Raw DXT5 decodes show the block
    chroma bleed and hard alpha the in-game shader hides, which is why pictures here once looked
    degraded next to the game."""
    from scipy import ndimage as ndi
    a = np.asarray(hd_img).astype(np.float32)
    rgb, alpha = a[..., :3], a[..., 3]
    if kind == "fx" and x1_img is not None:
        x = np.asarray(x1_img.convert("RGBA").resize(hd_img.size, Image.BILINEAR),
                      dtype=np.float32)[..., :3]
        lh = ndi.gaussian_filter(rgb, (2, 2, 0))
        lx = ndi.gaussian_filter(x, (2, 2, 0))
        rgb = rgb * (lh + 1.0) / (lx + 1.0)
    alpha = ndi.gaussian_filter(alpha, 0.7)
    out = np.dstack([np.clip(rgb, 0, 255), alpha[..., None]]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


# ---------------------------------------------------------------- areas

def tis_records(path):
    """(entries, tile_size) of an override-style .TIS file: header + count*12-byte records (page, x, y)."""
    d = open(path, "rb").read()
    if d[:8] != b"TIS V1  ":
        raise ValueError(f"{path}: not TIS V1 ({d[:8]!r})")
    count, size, hdr, ts = struct.unpack_from("<4I", d, 8)
    if size != 12:
        raise ValueError(f"{path}: record size {size}")
    entries = [struct.unpack_from("<3I", d, hdr + i * 12) for i in range(count)]
    return entries, ts


class PackTiles:
    """The HD tileset of one area, from this repo's .TIS and .PVRZ pages."""

    def __init__(self, resref):
        self.resref = resref
        self.entries, self.tile = tis_records(os.path.join(AREAS, f"{resref}.TIS"))
        self.prefix = resref[0] + resref[2:]
        self._pages = {}

    def page(self, n):
        if n not in self._pages:
            p = os.path.join(AREAS, f"{self.prefix}{n:02d}.PVRZ")
            self._pages[n] = ie.decode_pvrz(open(p, "rb").read())
        return self._pages[n]

    def composite(self, grid, prim, sec):
        """The whole area at HD tile size, on the WED grid from the game."""
        gw, gh = grid
        ts = self.tile
        img = Image.new("RGBA", (gw * ts, gh * ts))
        for i, p in enumerate(prim):
            if p >= len(self.entries):
                continue
            pg, x, y = self.entries[p]
            if pg == 0xFFFFFFFF:
                continue
            img.paste(self.page(pg).crop((x, y, x + ts, y + ts)), ((i % gw) * ts, (i // gw) * ts))
        return img


def vanilla_area(resref):
    """The game's own render of one area (its original tileset)."""
    img, a, _t = ie.render(resref)
    return img, a


def area_grid(resref):
    a = ie.area(resref)
    return (a["w"], a["h"]), a["prim"], a["sec"]


# ---------------------------------------------------------------- MOS / faces

def mos_pages_dir_pages(name):
    """The page numbers a MOS V2 (in this repo) names."""
    b = open(os.path.join(PORTRAITS, name + ".MOS"), "rb").read()
    if b[:8] != b"MOS V2  ":
        raise ValueError(f"{name}: not MOS V2 ({b[:8]!r})")
    w, h, n, off = struct.unpack_from("<4I", b, 8)
    pages = []
    for i in range(n):
        page, sx, sy, bw, bh, dx, dy = struct.unpack_from("<7I", b, off + i * 28)
        pages.append((page, sx, sy, bw, bh, dx, dy))
    return (w, h), pages


def render_repo_mos(name):
    """A picture from this repo's MOS + the MOS####.PVRZ pages shipped next to it."""
    (w, h), blocks = mos_pages_dir_pages(name)
    img = Image.new("RGBA", (w, h))
    cache = {}
    for page, sx, sy, bw, bh, dx, dy in blocks:
        if page not in cache:
            cache[page] = ie.decode_pvrz(open(os.path.join(PORTRAITS, f"MOS{page:04d}.PVRZ"), "rb").read())
        img.paste(cache[page].crop((sx, sy, sx + bw, sy + bh)), (dx, dy))
    return img


def bam_v2_frames(path, pages_dir):
    """A BAM V2's frames as RGBA, with its PVRZ pages from pages_dir."""
    b = open(path, "rb").read()
    if b[:4] == b"MOSC":
        b = zlib.decompress(b[12:])
    if b[:8] != b"BAM V2  ":
        raise ValueError(f"{path}: not BAM V2 ({b[:8]!r})")
    nf, nc, _u, of, oc, ob = struct.unpack_from("<6I", b, 8)
    fr = [struct.unpack_from("<HHhhHH", b, of + i * 12) for i in range(nf)]
    cyc = [struct.unpack_from("<HH", b, oc + i * 4) for i in range(nc)]
    cache = {}

    def page(n):
        if n not in cache:
            cache[n] = ie.decode_pvrz(open(os.path.join(pages_dir, f"MOS{n:04d}.PVRZ"), "rb").read())
        return cache[n]

    frames = []
    for w, h, _cx, _cy, poff, cnt in fr:
        img = Image.new("RGBA", (w, h))
        for i in range(cnt):
            pg, sx, sy, bw, bh, dx, dy = struct.unpack_from("<7I", b, ob + (poff + i) * 28)
            img.paste(page(pg).crop((sx, sy, sx + bw, sy + bh)), (dx, dy))
        frames.append(img)
    return frames, [list(range(s, s + n)) for n, s in cyc]


def vanilla_face_frames(name):
    """The game's animated face BAM (bottom bar), cycles as frame lists."""
    frames, centres, cycles = fmos.bam(name)
    return frames, cycles


# ---------------------------------------------------------------- GIF helpers

BG = (16, 14, 12)  # the site's card background: sprites sit on it like in the game's dark scenes


def on_bg(im, bg=BG):
    out = Image.new("RGB", im.size, bg)
    out.paste(im, (0, 0), im)
    return out


def to_gif(frames, path, duration=110, max_px=320, bg=BG):
    """Compose RGBA frames on the site background and write an animated GIF, capped in size."""
    ims = []
    for im in frames:
        if im is None:
            continue
        im = on_bg(im, bg)
        k = max_px / max(im.size)
        if k < 1:
            im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        ims.append(im)
    if not ims:
        return False
    q = [im.convert("P", palette=Image.ADAPTIVE, colors=255) for im in ims]
    q[0].save(path, save_all=True, append_images=q[1:], duration=duration, loop=0, disposal=2)
    return True


def to_webp(frames, path, duration):
    """Full-colour animation: a GIF's 255 colours turn into speckle on the faces."""
    ims = [on_bg(im) for im in frames if im is not None]
    if ims:
        ims[0].save(path, save_all=True, append_images=ims[1:], duration=duration, loop=0, quality=90, method=6)


def save_png(im, path, max_px=None):
    if max_px and max(im.size) > max_px:
        k = max_px / max(im.size)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path)
    return path


def save_jpg(im, path, max_px=None, quality=88):
    if max_px and max(im.size) > max_px:
        k = max_px / max(im.size)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.convert("RGB").save(path, quality=quality, optimize=True, progressive=True)
    return path


def changed(path, writer):
    """Run writer(path) only if it does not exist yet; True when the file is there."""
    if os.path.exists(path):
        return True
    writer(path)
    return True


# ---------------------------------------------------------------- vanilla name maps

def character_list():
    """[(BAM, friendly name, raw desc)] of every creature BAM the catalog knows."""
    src = os.path.join(FOREVER, "tools", "sprite_depth", "character_bams.txt")
    out = []
    for line in open(src, encoding="utf-8"):
        if line[0] == "#" or "\t" not in line:
            continue
        name, desc = line.rstrip("\n").split("\t")[:2]
        m = re.match(r"RESDATA\s+(.+?)\s+\S+\s*$", desc)
        out.append((name, m.group(1) if m else desc, desc))
    return out


def pick_creature(keywords):
    """First BAM whose friendly name matches a keyword; the standing/attack pose preferred."""
    lst = character_list()
    for kw in keywords:
        hits = [(n, d, r) for n, d, r in lst if kw.lower() in d.lower() and n.endswith("B")]
        if not hits:
            continue

        def rank(h):
            r = h[2]
            if "attack1" in r:
                return 0
            if re.search(r"\bstand\b|\bstance\b|\bstand\d?\b", r):
                return 1
            return 2

        hits.sort(key=rank)
        return hits[0][0], hits[0][1]
    return None


# ---------------------------------------------------------------- the picture sets

PARTY = ["Nameless One", "Morte", "Annah", "Dakkon", "Fall From Grace", "Ignus", "Nordom", "Vhailor"]
CREATURE_KEYWORDS = [
    "Abishai", "Advocate", "Campatuskanella", "Collector", "Cornugon", "Cranium Rat", "Dabus",
    "Fhjull", "Glabrezu", "Grillig", "Gronk", "Harmonium", "Horse Guy", "James Bird", "Lim-Lim",
    "Lemure", "Ghoul", "Skeleton", "Zombie", "Dustman", "Thug", "Tiefling", "Fell ",
    "Garolyth", "Godsman Guard", "Curst Guard", "Ebb Creakknees", "Lower Class", "Upper Class",
    "Skeleton, Worker", "Skeleton, Priest", "Zombie, Male", "Zombie, Female", "Merchant",
]
EFFECTS_PICK = ["S056FRBL", "IGSPARK", "S001ANGR", "S013MINR", "S013SPKL", "S022CURS",
                "S024GOUP", "S056ICBL", "BLOODM", "CH01NUKE", "A010SPIN", "A003INTR"]
ANIMS_PICK = ["ALLEY_S"]  # extended by what the anims folder actually holds (see cmd_anims)
# the Encounters mod's ports: every card on its allowed list, less the unused and doubled ones
ENC_SKIP = {"MDJC", "MASL", "MSOL"}   # an unused BG2 djinni; IWD's copies of BG2's deva and solar
ENC_LABEL = {"MDJL": "Djinni with Legs"}
ENC_POSE = ("SD", "G1", "SC", "G11")  # standing pose first
ENC_CYCLE = {"MGCL": 2, "MGCP": 2, "MDSW": 3, "MHAR": 1}  # these are hard to read from the front
AREA_PIXELS = 40_000_000              # the viewer's big area pictures: pixels per picture
AREAS_PICK = None  # None = pick by ARE names at run time (cmd_areas)


def ensure(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


# ---------------------------------------------------------------- the manifest

ORIGINS = {"pst": "Planescape: Torment", "bg2": "Baldur's Gate II", "iwd": "Icewind Dale"}
WHO = {"ANN": "Annah", "DKK": "Dakkon", "FFG": "Fall From Grace", "IGY": "Ignus",
       "MRT": "Morte", "NDM": "Nordom", "VHA": "Vhailor"}

# Areas whose type the mod's own documents state, for the sample the environments page shows.
# label, description, tags, featured. Everything else on the page stays generic and unfeatured.
AREA_INFO = {
    "AR0400": ("The Hive, Sigil", "The outdoor street of Sigil's Hive; the mod's own documents place Hive fights and night lighting here.",
               ["sigil", "outdoor"], True),
    "AR0500": ("Lower Ward, Sigil", "A market street of Sigil's Lower Ward.", ["sigil", "outdoor"], True),
    "AR0600": ("Clerks' Ward, Sigil", "Sigil's Clerks' Ward; the mod's documents carry the area's clerk dialogues.", ["sigil"], True),
    "AR0700": ("Curst", "The town of Curst: sandy ruins and walls on the Outlands road.", ["curst", "outdoor"], True),
    "AR0900": ("Curst outskirts", "The open ground around Curst: tents and ruins, the slavers' plain.", ["curst", "outdoor"], True),
    "AR0202": ("Mortuary", "Indoor stone rooms and tombs of Sigil's Mortuary.", ["mortuary", "interior", "crypts"], True),
    "AR0201": ("Mortuary", "One of the Mortuary's indoor stone rooms and tombs.", ["mortuary", "interior", "crypts"], False),
    "AR0203": ("Mortuary", "One of the Mortuary's indoor stone rooms and tombs.", ["mortuary", "interior", "crypts"], False),
    "AR13EN": ("Modron chamber", "An indoor chamber of the Modron plane.", ["interior", "modron"], True),
    "AR1400": ("Dead Nations road", "Outdoor stone ruins on the road to the Dead Nations.", ["outdoor"], True),
    "AR0800": ("Curst", "More ground of Curst.", ["curst", "outdoor"], False),
}


def cmd_manifest(a):
    """docs/assets/data/gallery.json: one entry per rendered picture set, read back from the files on disk."""
    import datetime
    cats = [
        {"id": "creatures", "title": "Creatures & NPCs",
         "blurb": "Character sprites the HD pack replaces in game: party, Sigil's citizens and the planes' monsters."},
        {"id": "portraits", "title": "Portraits",
         "blurb": "Character-sheet portraits, 600x600 where the game had 150x150."},
        {"id": "paperdolls", "title": "Paperdolls",
         "blurb": "The inventory figures, redrawn over a sharp background."},
        {"id": "faces", "title": "Animated faces",
         "blurb": "The bottom-bar faces, three times the size and smoother."},
        {"id": "effects", "title": "Spell effects",
         "blurb": "World-drawn spell effects at four times the resolution."},
        {"id": "anims", "title": "Area animations",
         "blurb": "Torment pipes, steam and other moving scenery, upscaled."},
        {"id": "areas", "title": "Environments",
         "blurb": "All 123 area tilesets at x4, here shown as a selection with the game's own beside them."},
        {"id": "encounters", "title": "Encounters mod",
         "blurb": "Creatures ported from Baldur's Gate II and Icewind Dale for the Encounters mod."},
    ]
    items = []

    def add(**kw):
        kw.setdefault("order", 100)
        items.append(kw)

    # creatures: the rendered pairs
    seen = set()
    for kw in CREATURE_KEYWORDS + PARTY:
        hit = pick_creature([kw])
        if not hit:
            continue
        bam, label = hit
        if bam in seen:
            continue
        seen.add(bam)
        hd = f"assets/img/sprites/{bam.lower()}_hd.png"
        van = f"assets/img/sprites/{bam.lower()}_van.png"
        if not os.path.exists(os.path.join(ROOT, "docs", hd)):
            continue
        party = bam in {pick_creature([p])[0] for p in PARTY if pick_creature([p])}
        add(id=bam.lower(), name=label, category="creatures", origin="pst",
            description=("Party member. " if party else "") + f"HD sprite of {label}, upscaled from the game's BAM.",
            image=hd, original=van if os.path.exists(os.path.join(ROOT, "docs", van)) else None,
            animation=None, tags=["sprite", "hd"] + (["party"] if party else []),
            source=f"packs/hd-creatures/pst_forever/assets/hires/sprites/{bam}.HDS",
            order=(0 if party else 50))
    # portraits and paperdolls: one per character, no gallery of Nameless One variations
    mos_names = sorted(f[:-4] for f in os.listdir(PORTRAITS) if f.endswith(".MOS"))
    for name in mos_names:
        if name.startswith(("STPNO", "IVPNO")):
            first = sorted(n for n in mos_names if n.startswith(name[:5]))[0]
            if name != first:
                continue
        who = WHO.get(name[3:])
        label = who or ("Nameless One" if name.startswith(("STPNO", "IVPNO")) else name)
        kind = "portraits" if name.startswith("STP") else "paperdolls"
        hd = f"assets/img/portraits/{name.lower()}_hd.png"
        van = f"assets/img/portraits/{name.lower()}_van.png"
        if not os.path.exists(os.path.join(ROOT, "docs", hd)):
            continue
        add(id=name.lower(), name=label, category=kind,
            description=("Character-sheet portrait, 600x600 (the game had 150x150)." if kind == "portraits"
                         else "Inventory paperdoll, redrawn over a sharp background.")
            + (" Party member." if who else ""),
            image=hd, original=van if os.path.exists(os.path.join(ROOT, "docs", van)) else None,
            animation=None, tags=["portrait" if kind == "portraits" else "paperdoll", "hd"] + (["party"] if who else []),
            source=f"packs/hd-portraits/pst_forever/assets/hires/portraits/{name}.MOS",
            order=(10 if kind == "portraits" else 20))
    # faces
    for f in sorted(os.listdir(os.path.join(IMG, "faces"))):
        if not f.endswith("_hd.webp"):
            continue
        name = f[:-8].upper()
        who = WHO.get(name[3:]) or ("Nameless One" if name.startswith("WMPNAM") else name)
        van = f"assets/img/faces/{name.lower()}_van.webp"
        add(id=name.lower(), name=f"{who} — animated face", category="faces",
            description="Animated face from the bottom bar, with in-between frames for up to 60 a second.",
            image=f"assets/img/faces/{f}",
            original=van if os.path.exists(os.path.join(ROOT, "docs", van)) else None,
            animation=f"assets/img/faces/{f}", tags=["face", "animation"],
            source=f"packs/hd-portraits/pst_forever/assets/hires/portraits/{name}.BAM",
            order=30)
    # effects and anims
    for name in EFFECTS_PICK:
        gif = f"assets/img/effects/{name.lower()}.gif"
        if not os.path.exists(os.path.join(ROOT, "docs", gif)):
            continue
        add(id=name.lower(), name=f"Effect {name}", category="effects",
            description="World-drawn effect at x4, its first animation cycle.",
            image=f"assets/img/effects/{name.lower()}_hd.png" if os.path.exists(
                os.path.join(ROOT, "docs", f"assets/img/effects/{name.lower()}_hd.png")) else gif,
            original=f"assets/img/effects/{name.lower()}_van.gif" if os.path.exists(
                os.path.join(ROOT, "docs", f"assets/img/effects/{name.lower()}_van.gif")) else None,
            animation=gif, tags=["effect", "animation", "hd"],
            source=f"packs/hd-effects/pst_forever/assets/hires/effects/{name}.HDS", order=40)
    for name in sorted(f[:-4] for f in os.listdir(ANIMS) if f.endswith(".HDS")):
        gif = f"assets/img/anims/{name.lower()}.gif"
        if not os.path.exists(os.path.join(ROOT, "docs", gif)):
            continue
        add(id=name.lower(), name=f"Area animation {name}", category="anims",
            description="Moving scenery, upscaled; first animation cycle.",
            image=f"assets/img/anims/{name.lower()}_hd.png" if os.path.exists(
                os.path.join(ROOT, "docs", f"assets/img/anims/{name.lower()}_hd.png")) else gif,
            original=None, animation=gif, tags=["area animation", "animation", "hd"],
            source=f"packs/hd-effects/pst_forever/assets/hires/anims/{name}.HDS", order=45)
    # areas
    for f in sorted(os.listdir(os.path.join(IMG, "areas"))):
        if not f.endswith("_hd.jpg") or "_tiles_" in f:
            continue
        res = f[:-7].upper()
        info = AREA_INFO.get(res)
        if info:
            label, desc, tags, featured = info
            name = label
            tags = ["area", "environment"] + tags
        else:
            name = f"Area {res}"
            desc = f"HD tileset of the game's area {res}."
            tags = ["area", "hd", "environment"]
            featured = False
        tiles_hd = f"assets/img/areas/{res.lower()}_tiles_hd.jpg"
        tiles_van = f"assets/img/areas/{res.lower()}_tiles_van.jpg"
        have_tiles = os.path.exists(os.path.join(ROOT, "docs", tiles_hd)) and \
            os.path.exists(os.path.join(ROOT, "docs", tiles_van))
        add(id=res.lower(), name=name, category="areas", description=desc,
            image=tiles_hd if have_tiles else f"assets/img/areas/{f}",
            original=tiles_van if have_tiles else f"assets/img/areas/{res.lower()}_van.jpg",
            full_image=f"assets/img/areas/{f}",
            full_original=f"assets/img/areas/{res.lower()}_van.jpg",
            huge_image=f"assets/img/areas/{res.lower()}_huge_hd.webp",
            huge_original=f"assets/img/areas/{res.lower()}_huge_van.webp",
            animation=None, tags=tags, featured=featured,
            source=f"packs/hd-areas/pst_forever/assets/hires/{res}.TIS", order=60)

    # the Encounters mod's ports from BG2 and IWD
    for pre, origin, label in enc_cards():
        pic = f"assets/img/encounters/{pre.lower()}"
        if not os.path.exists(os.path.join(DOCS, pic + "_hd.png")):
            continue
        base = next(pre + x for x in ENC_POSE if enc_file(pre + x))
        packed = enc_file(base).startswith(ENC_SPRITES)
        add(id=pre.lower(), name=label, category="encounters", origin=origin,
            description=f"From {ORIGINS[origin]}. " + ("In the Encounters creature pack." if packed else
                                                       "Upscaled and ready, but the Encounters mod doesn't use it yet."),
            image=pic + "_hd.png", original=pic + "_van.png", animation=None, tags=["encounters", "ported", origin],
            source=os.path.relpath(enc_file(base), ROOT).replace(os.sep, "/"), order=55)
    # drop generated pictures nothing references any more (pruned portrait variants and the like)
    keep = {it[k] for it in items for k in ("image", "original", "animation", "full_image", "full_original",
                                   "huge_image", "huge_original")
            if it.get(k)}
    removed = 0
    for sub in sorted(os.listdir(IMG)):
        d = os.path.join(IMG, sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            rel = f"assets/img/{sub}/{f}"
            if rel not in keep:
                os.remove(os.path.join(d, f))
                removed += 1
    if removed:
        print(f"pruned {removed} unreferenced pictures")

    items.sort(key=lambda it: (it["order"], it["id"]))
    man = {"generated": datetime.datetime.now().isoformat(timespec="seconds"),
           "note": "Rendered by tools/site/render.py; paths are relative to docs/.",
           "categories": cats, "origins": ORIGINS, "items": items}
    os.makedirs(DATA, exist_ok=True)
    blob = json.dumps(man, indent=1, ensure_ascii=False)
    with open(os.path.join(DATA, "gallery.json"), "w", encoding="utf-8") as f:
        f.write(blob)
    # the same data as a plain assignment: the site then needs no server and no fetch,
    # and opening the pages straight from disk works exactly as well
    with open(os.path.join(DATA, "gallery.js"), "w", encoding="utf-8") as f:
        f.write("// SPDX-License-Identifier: GPL-2.0-or-later\n"
                "// Written by tools/site/render.py manifest. The site reads window.GALLERY.\n"
                "window.GALLERY = " + blob + ";\n")
    print(f"manifest: {len(items)} items, {len(cats)} categories")
    return man


# ---------------------------------------------------------------- sub-commands

def cmd_portraits(a):
    made = []
    for f in sorted(os.listdir(PORTRAITS)):
        if not f.endswith(".MOS"):
            continue
        name = f[:-4]
        kind = "portrait" if name.startswith("STP") else "paperdoll"
        who = name[3:]
        hd_path = ensure(os.path.join(IMG, "portraits", f"{name.lower()}_hd.png"))
        van_path = ensure(os.path.join(IMG, "portraits", f"{name.lower()}_van.png"))
        if fport.ready(name):
            save_png(fport.hd_picture(name), hd_path)
        else:
            print(f"  {name}: no master, decoded from the pack")
            save_png(render_repo_mos(name), hd_path)
        try:
            if not os.path.exists(van_path):
                if kind == "portrait":
                    save_png(fmos.mos(name), van_path, max_px=1200)
                else:
                    save_png(fmos.mos(name), van_path, max_px=1200)
        except Exception as e:
            print(f"  vanilla {name} skipped: {e}")
        made.append((name, kind, who))
    print(f"portraits: {len(made)} MOS rendered")
    return made


def cmd_faces(a):
    """Animated faces: the first talking cycle, vanilla at the engine's 15 frames a second and ours with
    its in-between frames at 60. Both loops last equally long."""
    made = []
    for name in sorted({f[:-4] for f in os.listdir(PORTRAITS) if f.startswith("WMP") and f.endswith(".BAM")}):
        van_path = ensure(os.path.join(IMG, "faces", f"{name.lower()}_van.webp"))
        hd_path = ensure(os.path.join(IMG, "faces", f"{name.lower()}_hd.webp"))
        if not fport.ready(name):
            print(f"  face {name}: no master, skipped")
            continue
        old, cyc = fport.face_frames(name)
        new, cycles = fport.hd_faces(name)
        size = next(iter(new.values())).size
        ids = fport.dense_cycles(cyc)[1][:-1]
        keys = cycles[len(cyc) + 1][:-1]
        to_webp([Image.fromarray(old[i]).resize(size, Image.NEAREST).convert("RGBA") for i in ids], van_path, 68)
        to_webp([new[k] for k in keys], hd_path, 17)
        made.append(name)
    print(f"faces: {len(made)}")
    return made


def _sprite_pair(name, out_old, out_new, frame=None):
    """One creature: the game's BAM frame next to this repo's HD frame of the same index."""
    hds = Hds(os.path.join(SPRITES, name + ".HDS"))
    i = frame if frame is not None else hds.biggest_frame(0)
    if i is None:
        return None
    bam, raw = load_vanilla_bam(name)
    if i >= len(bam.frames):
        i = 0
    save_png(clean_frame(hds.hd(i), hds.low(i), "sprite"), out_new, max_px=640)
    # the vanilla side sits on the HD canvas: the two pictures then line up under the slider
    save_png(matched_van(hds, bam_rgba(bam, raw, i)), out_old, max_px=640)
    # and the HD side gets the engine's display clean-up, as in game
    save_png(clean_frame(hds.hd(i), hds.low(i), "sprite"), out_new, max_px=640)
    return i


def cmd_sprites(a):
    sel = a.names.split(",") if a.names else None
    made = []
    if sel:
        pairs = [(n.strip(), n.strip()) for n in sel]
    else:
        pairs = []
        for kw in CREATURE_KEYWORDS:
            hit = pick_creature([kw])
            if hit and hit[0] not in [p for p in pairs]:
                pairs.append(hit)
        for who in PARTY:
            hit = pick_creature([who])
            if hit and hit[0] not in [p for p in pairs]:
                pairs.append((hit[0], who))
    for bam_name, label in pairs:
        hds_path = os.path.join(SPRITES, bam_name + ".HDS")
        if not os.path.exists(hds_path):
            print(f"  {bam_name}: no .HDS in this repo, skipped")
            continue
        old = ensure(os.path.join(IMG, "sprites", f"{bam_name.lower()}_van.png"))
        new = ensure(os.path.join(IMG, "sprites", f"{bam_name.lower()}_hd.png"))
        try:
            i = _sprite_pair(bam_name, old, new)
            if i is not None:
                made.append((bam_name, label, i))
                print(f"  {bam_name} ({label}) frame {i}")
        except Exception as e:
            print(f"  {bam_name} failed: {e}")
    print(f"sprites: {len(made)} pairs")
    return made


def cmd_effects(a):
    made = []
    for name in EFFECTS_PICK:
        hds_path = os.path.join(EFFECTS, name + ".HDS")
        if not os.path.exists(hds_path):
            print(f"  effect {name}: no .HDS, skipped")
            continue
        try:
            hds = Hds(hds_path)
            cyc = 0 if hds.cycles else None
            ids = hds.cycle_frames(cyc) if cyc is not None else list(range(min(12, hds.n)))
            ids = [i for i in ids if hds.frames[i][5]][:16]
            hd_gif = ensure(os.path.join(IMG, "effects", f"{name.lower()}.gif"))
            if ids:
                to_gif([clean_frame(hds.hd(i), hds.low(i), "fx") for i in ids],
                       hd_gif, duration=110, max_px=300, bg=(10, 9, 8))
            # the vanilla cycle from the game's BAM, same frames, on the HD canvas so the slider aligns
            van_gif = ensure(os.path.join(IMG, "effects", f"{name.lower()}_van.gif"))
            try:
                bam, raw = load_vanilla_bam(name)
                vids = ids if ids else list(range(min(16, len(bam.frames))))
                vframes = [matched_van(hds, bam_rgba(bam, raw, i)) for i in vids
                           if i < len(bam.frames) and i < hds.n]
                if vframes:
                    to_gif(vframes, van_gif, duration=110, max_px=300, bg=(10, 9, 8))
            except Exception as e2:
                print(f"  effect {name}: vanilla skipped ({e2})")
            still_hd = ensure(os.path.join(IMG, "effects", f"{name.lower()}_hd.png"))
            if ids:
                save_png(clean_frame(hds.hd(ids[len(ids) // 2]), hds.low(ids[len(ids) // 2]), "fx"),
                         still_hd, max_px=512)
            made.append(name)
        except Exception as e:
            print(f"  effect {name} failed: {e}")
    print(f"effects: {len(made)}")
    return made


def cmd_anims(a):
    made = []
    names = sorted(f[:-4] for f in os.listdir(ANIMS) if f.endswith(".HDS"))
    pick = [n for n in ANIMS_PICK if os.path.exists(os.path.join(ANIMS, n + ".HDS"))]
    pick += [n for n in names if n not in pick][: a.count]
    for name in pick:
        try:
            hds = Hds(os.path.join(ANIMS, name + ".HDS"))
            cyc = 0 if hds.cycles else None
            ids = hds.cycle_frames(cyc) if cyc is not None else list(range(min(16, hds.n)))
            ids = [i for i in ids if hds.frames[i][5]][:20]
            gif = ensure(os.path.join(IMG, "anims", f"{name.lower()}.gif"))
            if ids:
                to_gif([clean_frame(hds.hd(i), hds.low(i), "fx") for i in ids],
                       gif, duration=120, max_px=360, bg=(10, 9, 8))
            still = ensure(os.path.join(IMG, "anims", f"{name.lower()}_hd.png"))
            if ids:
                mid = ids[len(ids) // 2]
                save_png(clean_frame(hds.hd(mid), hds.low(mid), "fx"), still, max_px=512)
            made.append(name)
        except Exception as e:
            print(f"  anim {name} failed: {e}")
    print(f"anims: {len(made)}")
    return made


def enc_cards():
    """[(prefix, 'bg2' or 'iwd', name)] of the ports the site shows."""
    return [(pre, {"bg2ee": "bg2", "iwdee": "iwd"}[gid], ENC_LABEL.get(pre, card))
            for pre, (gid, _aid, card) in sorted(enc_allowed.cards().items()) if pre not in ENC_SKIP]


def enc_file(name):
    for d in (ENC_SPRITES, ENC_STASH):
        p = os.path.join(d, name + ".HDS")
        if os.path.exists(p):
            return p
    return None


def enc_bam(gid, name):
    """The BG2:EE / IWD:EE file itself. The Encounters repo's reader is also called ie: loaded under its own name."""
    if not enc_allowed._games:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "enc_ie", os.path.join(enc_allowed.repo(), "research", "tools", "ie.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        enc_allowed._games.update({g: m.Game(g) for g in enc_allowed.GAME_ORDER})
    raw = enc_allowed.game(gid).read(name, "BAM")
    return S.decode_bam(raw), (zlib.decompress(raw[12:]) if raw[:4] == b"BAMC" else raw)


def enc_parts(gid, pre, split):
    """The files that make up one pose: [(Hds, bam, raw)]. BG2 cuts big creatures into a base and pieces."""
    base = next((pre + s for s in ENC_POSE if enc_file(pre + s)), None)
    if base is None:
        return None, []
    names = [base]
    if split:
        names = [pre + "G1"] + [f"{pre}G1{k}" for k in range(1, 10)]
    return base, [(Hds(enc_file(n)), *enc_bam(gid, n)) for n in names if enc_file(n)]


def enc_pose(parts, cycle):
    """(HD picture, original on the same canvas) of the cycle's fullest frame, all pieces at the same feet."""
    best = None
    for k in range(max(p[1].cycles[cycle][0] for p in parts)):
        at = []
        for hds, bam, raw in parts:
            ids = bam.cycle_frames(cycle) if cycle < len(bam.cycles) else []
            if k < len(ids) and ids[k] < hds.n and hds.frames[ids[k]][5]:
                at.append((hds, bam, raw, ids[k]))
        area = sum(int((bam_rgba(b, r, i).getchannel("A").getextrema()[1] > 0) and
                       np.count_nonzero(np.asarray(bam_rgba(b, r, i))[..., 3])) for _h, b, r, i in at)
        if area > (best[0] if best else 50):
            best = area, at
    if best is None:
        return None
    at = best[1]
    s, m = at[0][0].scale, at[0][0].margin
    fr = [(h, b, r, i, b.frames[i]) for h, b, r, i in at]
    x0, y0 = min(-f.cx for *_x, f in fr), min(-f.cy for *_x, f in fr)
    x1, y1 = max(f.w - f.cx for *_x, f in fr), max(f.h - f.cy for *_x, f in fr)
    size = ((x1 - x0 + 2 * m) * s, (y1 - y0 + 2 * m) * s)
    hd, van = Image.new("RGBA", size), Image.new("RGBA", size)
    for h, b, r, i, f in fr:
        pos = ((-f.cx - x0) * s, (-f.cy - y0) * s)
        hd.alpha_composite(h.hd(i), pos)
        van.alpha_composite(matched_van(h, bam_rgba(b, r, i)), pos)
    hd = clean_frame(hd, None, "sprite")
    # trim the empty border of both alike (a hovering creature's frame reaches down to its shadow)
    a, b = hd.getchannel("A").point(lambda v: 255 * (v > 8)).getbbox(), van.getbbox()
    box = (max(0, min(a[0], b[0]) - 8), max(0, min(a[1], b[1]) - 8),
           min(size[0], max(a[2], b[2]) + 8), min(size[1], max(a[3], b[3]) + 8))
    return hd.crop(box), van.crop(box)


def cmd_encounters(a):
    """The Encounters mod's ports, each next to the frame BG2:EE or IWD:EE has."""
    made = 0
    enc_bam("bg2ee", "MAIRG1")  # opens the games
    split = enc_allowed.split_prefixes()
    only = set(filter(None, getattr(a, "names", "").upper().split(",")))
    for pre, origin, label in enc_cards():
        if only and pre not in only:
            continue
        gid = origin + "ee"
        try:
            base, parts = enc_parts(gid, pre, pre in split)
            pose = None
            if parts:  # Demogorgon's first cycles are 1x1 placeholders: take the first one with a picture
                first = ENC_CYCLE.get(pre, 0)
                pose = next((p for p in (enc_pose(parts, c) for c in range(first, len(parts[0][1].cycles))) if p), None)
            if pose is None:
                print(f"  {pre} ({label}): nothing to show")
                continue
            if pre == "MEYE":  # a few stray shadow pixels far below the eye: keep the eye
                pose = [im.crop((0, 0, im.width, min(im.height, im.width))) for im in pose]
            save_png(pose[0], ensure(os.path.join(IMG, "encounters", f"{pre.lower()}_hd.png")))
            save_png(pose[1], ensure(os.path.join(IMG, "encounters", f"{pre.lower()}_van.png")))
            made += 1
        except Exception as e:
            print(f"  {pre} ({label}) failed: {e!r}")
    print(f"encounters: {made} ports")


def area_names():
    """(resref, area name) of the game's areas with an ARE file, for picking showcase areas."""
    out = {}
    for res in sorted({f[:-4].upper() for f in os.listdir(AREAS) if f.endswith(".TIS")}):
        try:
            d = ieres.read(res, "ARE")
        except Exception:
            continue
        if d is None:
            continue
        # the ARE header carries the area's name; find the first plausible string
        m = None
        for off in range(0, min(len(d) - 4, 512), 2):
            s = d[off:off + 32].split(b"\0")[0]
            if len(s) >= 4 and all(32 <= c < 127 for c in s):
                m = s.decode("latin1")
                break
        out[res] = m
    return out


def cmd_areas(a):
    made = []
    picks = a.areas.split(",") if a.areas else None
    if picks is None:
        names = area_names()
        picks = list(names)[: a.count]
    for res in picks:
        try:
            grid, prim, sec = area_grid(res)
            van_path = ensure(os.path.join(IMG, "areas", f"{res.lower()}_van.jpg"))
            hd_path = ensure(os.path.join(IMG, "areas", f"{res.lower()}_hd.jpg"))
            if not os.path.exists(van_path):
                img, _a = vanilla_area(res)
                save_jpg(img, van_path, max_px=2200)
            if not os.path.exists(hd_path):
                t = PackTiles(res)
                img = t.composite(grid, prim, sec)
                save_jpg(img, hd_path, max_px=2200)
            # a few tiles at a size the eye can read: centre crop, HD against the game's own pixels
            tiles_hd = ensure(os.path.join(IMG, "areas", f"{res.lower()}_tiles_hd.jpg"))
            tiles_van = ensure(os.path.join(IMG, "areas", f"{res.lower()}_tiles_van.jpg"))
            if not os.path.exists(tiles_hd) or not os.path.exists(tiles_van):
                gw, gh = grid
                n = min(6, gw, gh)
                x0, y0 = (gw - n) // 2, (gh - n) // 2
                vh, _a = vanilla_area(res)
                t = PackTiles(res)
                hh = t.composite(grid, prim, sec)
                vcrop = vh.crop((x0 * 64, y0 * 64, (x0 + n) * 64, (y0 + n) * 64)) \
                    .resize((n * 256, n * 256), Image.NEAREST)
                hcrop = hh.crop((x0 * 256, y0 * 256, (x0 + n) * 256, (y0 + n) * 256))
                save_jpg(hcrop, tiles_hd, max_px=n * 256)
                save_jpg(vcrop, tiles_van, max_px=n * 256)
            # the viewer's pictures: ours up to AREA_PIXELS, the game's at its own size
            huge_hd = os.path.join(IMG, "areas", f"{res.lower()}_huge_hd.webp")
            huge_van = os.path.join(IMG, "areas", f"{res.lower()}_huge_van.webp")
            if not os.path.exists(huge_hd):
                im = PackTiles(res).composite(grid, prim, sec).convert("RGB")
                k = min(1, (AREA_PIXELS / (im.width * im.height)) ** 0.5)
                im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS).save(huge_hd, quality=82, method=4)
            if not os.path.exists(huge_van):
                vanilla_area(res)[0].convert("RGB").save(huge_van, quality=88, method=4)
            made.append(res)
            print(f"  {res}: {grid[0]}x{grid[1]} cells")
        except Exception as e:
            print(f"  area {res} failed: {e}")
    print(f"areas: {len(made)}")
    return made


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("portraits")
    p = sub.add_parser("faces")
    p = sub.add_parser("sprites")
    p.add_argument("--names", default="")
    p = sub.add_parser("effects")
    p = sub.add_parser("anims")
    p.add_argument("--count", type=int, default=6)
    p = sub.add_parser("areas")
    p.add_argument("--areas", default="")
    p.add_argument("--count", type=int, default=12)
    p = sub.add_parser("encounters")
    p.add_argument("--names", default="", help="only these prefixes, e.g. MDEM,MTRO")
    sub.add_parser("manifest")
    sub.add_parser("all")
    a = ap.parse_args()
    if a.cmd == "all":
        cmd_portraits(a)
        cmd_faces(a)
        cmd_sprites(a)
        cmd_effects(a)
        cmd_anims(a)
        cmd_areas(a)
        cmd_encounters(a)
        cmd_manifest(a)
    elif a.cmd == "manifest":
        cmd_manifest(a)
    elif a.cmd == "portraits":
        cmd_portraits(a)
    elif a.cmd == "faces":
        cmd_faces(a)
    elif a.cmd == "sprites":
        cmd_sprites(a)
    elif a.cmd == "effects":
        cmd_effects(a)
    elif a.cmd == "anims":
        cmd_anims(a)
    elif a.cmd == "areas":
        cmd_areas(a)
    elif a.cmd == "encounters":
        cmd_encounters(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())