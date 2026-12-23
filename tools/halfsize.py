# SPDX-License-Identifier: GPL-2.0-or-later
"""Half-size (x2) variants of the HD sprite and area packs, built from the x4 packs in packs/.

  python -I tools/halfsize.py --pack hd-creatures [--out dist] [--jobs N] [--deep] [--only REGEX]
  python -I tools/halfsize.py --all [--out dist] ...

The x4 packs are the source: every .HDS whose scale is 4 is rebuilt at scale 2 (the picture halved with a
box filter, BC3 re-encoded), and the .HDM motion maps, the files that are already x2 or lower, and every
other file are copied through. The result is zipped as <zip>-x2.zip next to the x4 zip's name, so a PC that
struggles with the x4 art can install the x2 one instead. The two hold the same files: install one or the
other, never both.

Why x2 works in game: the .HDS header carries the scale (src/modules/hires/sprite_file.h), the loader takes
any scale from 2 to 8, and big spell effects are already shipped at x2 (tools/hires/effects.py stores the
frames over 90,000 x1 pixels at SCALE // 2). The x1 low-pass of a version 1 file is rebuilt from the halved
picture exactly the way sprites.py builds it (premultiplied, boxed to x1, blurred); the version 2 files keep
their x1 block map as it is (it does not depend on the scale) and their per-texel block map is halved with a
2x2 majority vote, the x1 block breaking ties.

Areas: a .TIS says how big its tiles are, and the mod reads the scale from that (src/modules/hires/tile_scale.h:
128 px = x2). The 2048 px pages become 1024 px, and every tile position in the .TIS is halved with them. A tile and
its border take 264 px, so 132 px here: still whole 4x4 DXT blocks, and no block holds two tiles. The border goes
from 4 px to 2.

The streams are zstd when `zstandard` is installed (the same packing the x4 packs use, tools/packing.py) and
zlib otherwise; the game reads both (src/core/unpack.cpp). Needs numpy and Pillow (BC3 through its DDS
plugin, the same codec sprites.py encodes with).
"""
import argparse, io, os, re, shutil, struct, sys, zipfile, zlib
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from packs import PACKS, PACKS_DIR, DIST_DIR, out_name  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

try:
    import zstandard
    def pack_stream(b): return zstandard.ZstdCompressor(level=19, write_checksum=True).compress(b)
    COMP = "zstd"
except ImportError:
    def pack_stream(b): return zlib.compress(b, 9)
    COMP = "zlib"

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
BLUR = 1.2                 # x1 px, as sprites.py: the low-pass the shader matches the engine's draw with
NO_REGION = 255
HALF_PACKS = ["hd-creatures", "hd-effects", "pst-encounters-hd-creatures",
              "hd-areas", "pst-encounters-hd-areas"]
SPLIT_MB = 1900            # GitHub takes 2 GiB a file; the x2 zips are far below this, but stay safe

# ---- .HDS parsing (mirrors src/modules/hires/sprite_file.cpp ParseHds) ----

class Bad(Exception):
    pass


def u16(b, o): return struct.unpack_from("<H", b, o)[0]
def u32(b, o): return struct.unpack_from("<I", b, o)[0]


def parse_hds(b):
    """Header, frame table, cycle table and lookup of an .HDS. Raises Bad on anything the loader would reject."""
    if len(b) < 32 or b[:4] != b"HDS1":
        raise Bad("not an HDS1 file")
    f = {"ver": u16(b, 4), "scale": b[6], "margin": b[7]}
    if f["ver"] not in (1, 2):
        raise Bad("version %d" % f["ver"])
    if not 2 <= f["scale"] <= 8 or f["margin"] > 8:
        raise Bad("scale %d or margin %d out of range" % (f["scale"], f["margin"]))
    f["nf"], f["nc"] = u16(b, 8), u16(b, 10)
    f["o_fr"], f["o_cy"], f["o_lu"], f["nl"] = u32(b, 12), u32(b, 16), u32(b, 20), u32(b, 24)
    f["crc"] = u32(b, 28)
    n = len(b)
    if f["o_fr"] + f["nf"] * 16 > n or f["o_cy"] + f["nc"] * 4 > n or f["o_lu"] + f["nl"] * 2 > n:
        raise Bad("tables end past the file")
    f["frames"] = [struct.unpack_from("<HHhhII", b, f["o_fr"] + i * 16) for i in range(f["nf"])]
    for w, h, cx, cy, off, size in f["frames"]:
        if w > 1024 or h > 1024 or (size and off + size > n):
            raise Bad("a frame lies outside the file")
    f["cycles"] = [struct.unpack_from("<HH", b, f["o_cy"] + i * 4) for i in range(f["nc"])]
    f["lookup"] = list(struct.unpack_from("<%dH" % f["nl"], b, f["o_lu"])) if f["nl"] else []
    return f


def tex_wh(fr, margin, scale):
    return (fr[0] + 2 * margin) * scale, (fr[1] + 2 * margin) * scale


def bc3_bytes(w, h): return ((w + 3) // 4) * ((h + 3) // 4) * 16


def low_bytes(fr, margin): return (fr[0] + 2 * margin) * (fr[1] + 2 * margin) * 4


def unpack_stream(blob):
    if blob[:4] == ZSTD_MAGIC:
        try:
            return zstandard.ZstdDecompressor().decompress(blob)
        except Exception as e:
            raise Bad("zstd stream: %s" % e)
    try:
        return zlib.decompress(blob)
    except Exception as e:
        raise Bad("zlib stream: %s" % e)


# ---- BC3 (DXT5) through Pillow's DDS plugin ----
# The blobs in an .HDS carry no header. Decoding wraps one in the 128-byte DDS header Pillow itself writes
# (a 4x4 encode, once per process): only the height (offset 12) and width (offset 16) are patched per frame,
# everything else of the header is dimension independent. Encoding is the same call sprites.py uses, and the
# 128 header bytes are stripped again.

_tmpl = {}


def _dds_template(fourcc):
    if fourcc not in _tmpl:
        buf = io.BytesIO()
        Image.fromarray(np.zeros((4, 4, 4), np.uint8), "RGBA").save(buf, format="DDS", pixel_format=fourcc)
        _tmpl[fourcc] = bytearray(buf.getvalue()[:128])
    return _tmpl[fourcc]


def dds_decode(blob, w, h, fourcc):
    hdr = bytearray(_dds_template(fourcc))
    struct.pack_into("<I", hdr, 12, h)
    struct.pack_into("<I", hdr, 16, w)
    try:
        img = Image.open(io.BytesIO(bytes(hdr) + blob))
        return np.asarray(img.convert("RGBA"))
    except Exception as e:
        raise Bad("%s decode (%dx%d): %s" % (fourcc, w, h, e))


def dds_encode(rgba, fourcc):
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="DDS", pixel_format=fourcc)
    return buf.getvalue()[128:]


def bc3_decode(blob, w, h): return dds_decode(blob, w, h, "DXT5")


def bc3_encode(rgba): return dds_encode(rgba, "DXT5")


# ---- the picture work ----

def box_down(rgba, factor):
    """Box filter: every factor x factor block becomes one pixel, averaged (the BOX downscale of the BG2 HD
    project's sprite recipe). Exact integer factors only."""
    h, w = rgba.shape[:2]
    if h % factor or w % factor:
        raise Bad("box_down: %dx%d not divisible by %d" % (w, h, factor))
    p = rgba.astype(np.float32).reshape(h // factor, factor, w // factor, factor, 4)
    return np.clip(np.rint(p.mean((1, 3))), 0, 255).astype(np.uint8)


def blur5(a, k):
    """Separable 5-tap blur with zero padding, axis 0 first then axis 1, as scipy's convolve1d does
    (sprites.py low_pass). The kernel is symmetric, so convolution and correlation agree."""
    for axis in (0, 1):
        pad = [(0, 0)] * a.ndim
        pad[axis] = (2, 2)
        p = np.pad(a, pad, mode="constant")
        out = np.zeros_like(a)
        for t in range(5):
            sl = [slice(None)] * a.ndim
            sl[axis] = slice(t, t + a.shape[axis])
            out += k[t] * p[tuple(sl)]
        a = out
    return a


def low_pass(rgba, scale):
    """The picture premultiplied, boxed down to x1 and blurred, exactly sprites.py low_pass()."""
    p = rgba.astype(np.float32)
    p[..., :3] *= p[..., 3:] / 255
    h, w = p.shape[:2]
    low = p.reshape(h // scale, scale, w // scale, scale, 4).mean((1, 3))
    k = np.exp(-np.arange(-2, 3) ** 2 / (2 * BLUR ** 2))
    k /= k.sum()
    return np.clip(np.round(blur5(low, k)), 0, 255).astype(np.uint8)


def _upsample_nearest(a, h2, w2):
    """a (h, w) grown to (h2, w2) by taking the nearest source pixel: for a whole-number ratio that is a
    plain repeat, which is what the x1 block map needs to line up with the halved block map."""
    h, w = a.shape
    yi = np.arange(h2) * h // h2
    xi = np.arange(w2) * w // w2
    return a[np.ix_(yi, xi)]


def region_down(map4, x1, factor):
    """The per-HD-texel palette block map halved: a majority vote over each factor x factor block of the
    source map, the x1 block map (grown to the output shape) breaking ties, so borders stay on the palette
    blocks the BAM really has."""
    h, w = map4.shape
    h2, w2 = h // factor, w // factor
    s = map4.reshape(h2, factor, w2, factor).transpose(0, 2, 1, 3).reshape(h2, w2, factor * factor)
    counts = np.stack([(s == k).sum(-1) for k in range(8)]).astype(np.int16)  # (8, h2, w2)
    x1_up = _upsample_nearest(x1, h2, w2)
    # A doubled count always outranks the bonus, so the majority still decides; only exact ties lean to x1.
    bonus = ((np.arange(8)[:, None, None] == x1_up[None]) & (x1_up[None] != NO_REGION)).astype(np.int16)
    return (counts * 2 + bonus).argmax(0).astype(np.uint8)


# ---- converting one .HDS ----

def convert_hds(data, deep=False):
    """x4 (or x8) .HDS -> the same file at half the scale. Returns None when the file is copied through
    (scale already 2 or lower). `deep` decodes every frame and checks the picture dimensions."""
    f = parse_hds(data)
    if f["scale"] not in (4, 8):
        return None
    scale, margin = f["scale"], f["margin"]
    ns = scale // 2
    factor = scale // ns
    regions = f["ver"] == 2
    head = struct.pack("<4sHBBHHIIIII", b"HDS1", f["ver"], ns, margin, f["nf"], f["nc"],
                       32, 32 + f["nf"] * 16, 32 + f["nf"] * 16 + f["nc"] * 4, f["nl"], f["crc"])
    table = bytearray()
    blobs = []
    at = 32 + f["nf"] * 16 + f["nc"] * 4 + f["nl"] * 2
    for i, fr in enumerate(f["frames"]):
        w, h, cx, cy, off, size = fr
        if not size:
            table += struct.pack("<HHhhII", w, h, cx, cy, 0, 0)
            continue
        tw, th = tex_wh(fr, margin, scale)
        nbc, nlow = bc3_bytes(tw, th), low_bytes(fr, margin)
        nreg = tw * th if regions else 0
        blob = data[off:off + size]
        raw = unpack_stream(blob)
        want = nbc + nlow + nreg
        if len(raw) != want:
            raise Bad("frame %d: stream is %d bytes, the format says %d" % (i, len(raw), want))
        bc, low, reg = raw[:nbc], raw[nbc:nbc + nlow], raw[nbc + nlow:]
        rgba = bc3_decode(bc, tw, th)
        if rgba.shape[:2] != (th, tw):
            raise Bad("frame %d: decoded %s, expected %dx%d" % (i, rgba.shape[:2], tw, th))
        tw2, th2 = tw // factor, th // factor
        rgba2 = box_down(rgba, factor)
        bc2 = bc3_encode(rgba2)
        if len(bc2) != bc3_bytes(tw2, th2):
            raise Bad("frame %d: re-encoded BC3 is %d bytes" % (i, len(bc2)))
        if regions:
            low2 = low  # the x1 block map does not depend on the scale
            fw, fh = tw // scale, th // scale
            x1 = np.frombuffer(low, np.uint8).reshape(fh, fw, 4)[..., 3]
            reg2 = region_down(np.frombuffer(reg, np.uint8).reshape(th, tw), x1, factor).tobytes()
        else:
            low2 = low_pass(rgba2, ns).tobytes()
            reg2 = b""
        nb = pack_stream(bc2 + low2 + reg2)
        table += struct.pack("<HHhhII", w, h, cx, cy, at, len(nb))
        blobs.append(nb)
        at += len(nb)
        if deep:
            back = bc3_decode(bc2, tw2, th2)
            if back.shape[:2] != (th2, tw2):
                raise Bad("frame %d: re-decoded %s, expected %dx%d" % (i, back.shape[:2], tw2, th2))
    cycles = b"".join(struct.pack("<HH", *c) for c in f["cycles"])
    lookup = struct.pack("<%dH" % f["nl"], *f["lookup"]) if f["nl"] else b""
    return head + table + cycles + lookup + b"".join(blobs)


def check_hds(data):
    """Cheap structural check of a written file: the loader's own rules, the stream sizes the format implies,
    and the BC3 byte counts. (With --deep the converter also decodes every picture.)"""
    f = parse_hds(data)
    for i, fr in enumerate(f["frames"]):
        off, size = fr[4], fr[5]
        if not size:
            continue
        tw, th = tex_wh(fr, f["margin"], f["scale"])
        nbc, nlow = bc3_bytes(tw, th), low_bytes(fr, f["margin"])
        want = nbc + nlow + (tw * th if f["ver"] == 2 else 0)
        raw = unpack_stream(data[off:off + size])
        if len(raw) != want:
            raise Bad("frame %d: stream %d bytes, format wants %d" % (i, len(raw), want))
    return f


# ---- converting area tilesets (.TIS + .PVRZ, as the mod's tools/hires/build_area.py writes them) ----

PVR_MAGIC = 0x03525650
PVR_FORMATS = {7: ("DXT1", 8), 11: ("DXT5", 16)}  # PVR3 pixel format -> Pillow's name, bytes per 4x4 block
AREA_PAD = 4               # the border around each x4 tile


def parse_tis(b):
    """(tile dimension, [(page, x, y)]) of a PVRZ-based .TIS."""
    if len(b) < 24 or b[:8] != b"TIS V1  ":
        raise Bad("not a TIS V1 file")
    n, size, off, dim = struct.unpack_from("<4I", b, 8)
    if size != 12 or off != 24 or len(b) != off + n * size:
        raise Bad("TIS: unexpected layout")
    return dim, [struct.unpack_from("<3I", b, off + i * 12) for i in range(n)]


def convert_tis(data):
    """x4 .TIS -> x2: tile dimension and positions halved. None when it is x2 or lower already."""
    dim, entries = parse_tis(data)
    if dim <= 128:
        return None
    if dim != 256:
        raise Bad("TIS: tile dimension %d" % dim)
    out = bytearray(data[:20]) + struct.pack("<I", dim // 2)
    for page, x, y in entries:
        if page != 0xFFFFFFFF:
            if (x - AREA_PAD) % (dim + 2 * AREA_PAD) or (y - AREA_PAD) % (dim + 2 * AREA_PAD):
                raise Bad("TIS: a tile at %d,%d is off the grid" % (x, y))
            x, y = x // 2, y // 2
        out += struct.pack("<3I", page, x, y)
    return bytes(out)


def pvrz_decode(data):
    """(pixel format, RGBA array) of a .PVRZ page."""
    pvr = unpack_stream(data[4:])
    if len(pvr) != u32(data, 0) or len(pvr) < 52:
        raise Bad("PVRZ: wrong length")
    h = struct.unpack_from("<13I", pvr)
    if h[0] != PVR_MAGIC or h[2] not in PVR_FORMATS or h[12]:
        raise Bad("PVRZ: unexpected header")
    fourcc, block = PVR_FORMATS[h[2]]
    height, width = h[6], h[7]
    if len(pvr) != 52 + (width // 4) * (height // 4) * block:
        raise Bad("PVRZ: payload does not fit %dx%d" % (width, height))
    return h[2], dds_decode(pvr[52:], width, height, fourcc)


def convert_pvrz(data):
    """A page at half the size, in the same pixel format."""
    fmt, rgba = pvrz_decode(data)
    small = box_down(rgba, 2)
    h, w = small.shape[:2]
    pvr = struct.pack("<13I", PVR_MAGIC, 0, fmt, 0, 0, 0, h, w, 1, 1, 1, 1, 0) + dds_encode(small, PVR_FORMATS[fmt][0])
    return struct.pack("<I", len(pvr)) + zlib.compress(pvr, 9)  # the engine reads these: zlib only


def check_areas(stage):
    """Every page a tile names is there and holds the whole tile, and pages and tiles were halved together."""
    for dirpath, _, names in os.walk(stage):
        pages = {n.upper(): os.path.join(dirpath, n) for n in names if n.upper().endswith(".PVRZ")}
        size = {}
        for n in names:
            if not n.upper().endswith(".TIS"):
                continue
            dim, entries = parse_tis(open(os.path.join(dirpath, n), "rb").read())
            prefix = n[0] + n[2:-4]
            for page, x, y in entries:
                if page == 0xFFFFFFFF:
                    continue
                key = ("%s%02d.PVRZ" % (prefix, page)).upper()
                if key not in pages:
                    raise Bad("%s: page %s is missing" % (n, key))
                if key not in size:
                    with open(pages[key], "rb") as f:
                        f.seek(4)
                        head = zlib.decompressobj().decompress(f.read(4096), 52)
                    size[key] = struct.unpack_from("<2I", head, 24)
                if y + dim > size[key][0] or x + dim > size[key][1]:
                    raise Bad("%s: a tile runs off page %s" % (n, key))


# ---- the pack walk ----

README_FIX = [("at four times the resolution", "at two times the resolution"),
              ("HD spell effects and area animations for", "HD spell effects and area animations (half size) for"),
              ("HD areas for", "HD areas (half size) for"),
              ("HD creatures for", "HD creatures (half size) for")]
README_NOTE = ("\nThis is the half-size (x2) version, made by shrinking the x4 art. Try it if the x4 pack runs badly\n"
               "on your PC. It has the same files as the x4 pack, so whichever one you unzip last is the one\n"
               "you get. To switch, unzip the other one over it.\n")


def readme_text(name, src):
    t = src.replace("\r\n", "\n")
    for a, b in README_FIX:
        t = t.replace(a, b, 1)
    t = t.replace("\n\n", "\n\n" + README_NOTE, 1)
    return t


def _work_one(deep, job):
    """A ProcessPoolExecutor task: one .HDS, .TIS or .PVRZ in, the halved bytes (or None to copy through) out."""
    full, rel = job
    with open(full, "rb") as f:
        data = f.read()
    ext = os.path.splitext(rel)[1].lower()
    out = convert_tis(data) if ext == ".tis" else convert_pvrz(data) if ext == ".pvrz" else convert_hds(data, deep)
    return rel, len(data), out


def convert_tree(pack, jobs, only, deep, stage):
    """Convert every file of packs/<pack> into stage (a mirror of the pack tree). Returns the counts."""
    src_root = os.path.join(PACKS_DIR, pack)
    if not os.path.isdir(src_root):
        return None
    rx = re.compile(only) if only else None
    todo, copied = [], []
    for dirpath, _, names in os.walk(src_root):
        for name in names:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, src_root)
            if rx and not rx.search(rel):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in (".hds", ".tis", ".pvrz"):
                todo.append((full, rel))
            else:  # .HDM motion maps, READMEs and anything else: copied through
                copied.append((full, rel))
    for full, rel in copied:
        dst = os.path.join(stage, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.basename(rel).upper().startswith("README"):
            with open(full, "rb") as f:
                text = f.read().decode("utf-8", "replace")
            with open(dst, "w", encoding="utf-8", newline="\n") as f:
                f.write(readme_text(rel, text))
        else:
            data = open(full, "rb").read()
            with open(dst, "wb") as f:
                f.write(data)
    done = conv = skip = 0
    size_in = size_out = 0
    from functools import partial
    with ProcessPoolExecutor(jobs) as ex:
        results = ex.map(partial(_work_one, deep), todo)
        for (full, rel), (_, n_in, out) in zip(todo, results):
            done += 1
            dst = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if out is None:
                with open(full, "rb") as f:
                    out = f.read()
                skip += 1
            else:
                conv += 1
                if rel.lower().endswith(".hds"):
                    check_hds(out)
            with open(dst, "wb") as f:
                f.write(out)
            size_in += n_in
            size_out += len(out)
            if done % 100 == 0 or done == len(todo):
                print("  %s: %d/%d files (%d halved, %d copied through)" % (pack, done, len(todo), conv, skip),
                      flush=True)
    if not only:
        check_areas(stage)
    return {"hds": len(todo), "halved": conv, "copied_hds": skip, "other": len(copied),
            "bytes_in": size_in, "bytes_out": size_out}


def write_zip(pack, stage, out_dir):
    """Zip the staged tree as <zip>-x2.zip. Art files are stored (their streams are already compressed),
    everything else deflated. A fixed date keeps the zip the same every build."""
    name = out_name(pack)[:-4] + "-x2.zip"
    out = os.path.join(out_dir, name)
    entries = []
    for dirpath, _, names in os.walk(stage):
        for n in names:
            full = os.path.join(dirpath, n)
            entries.append((os.path.relpath(full, stage).replace("\\", "/"), full))
    entries.sort()
    with zipfile.ZipFile(out, "w", allowZip64=True) as zf:
        for rel, full in entries:
            zi = zipfile.ZipInfo(rel, (1980, 1, 1, 0, 0, 0))
            zi.external_attr = 0o100644 << 16
            ext = os.path.splitext(rel)[1].lower()
            zi.compress_type = zipfile.ZIP_STORED if ext in (".hds", ".hdm", ".pvrz") else zipfile.ZIP_DEFLATED
            with open(full, "rb") as f:
                zf.writestr(zi, f.read(), compress_type=zi.compress_type)
    size = os.path.getsize(out)
    print("%s: %d entries, %.1f MB" % (name, len(entries), size / 1e6))
    if size > SPLIT_MB * 1024 * 1024:
        part, n = SPLIT_MB * 1024 * 1024, 0
        with open(out, "rb") as src:
            while True:
                chunk = src.read(part)
                if not chunk:
                    break
                n += 1
                with open("%s.%03d" % (out, n), "wb") as dst:
                    dst.write(chunk)
        os.remove(out)
        print("  split into %d parts" % n)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pack", choices=HALF_PACKS)
    ap.add_argument("--all", action="store_true", help="every sprite and area pack")
    ap.add_argument("--out", default=DIST_DIR)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 1))
    ap.add_argument("--only", help="a regex on the file names to convert (for testing)")
    ap.add_argument("--deep", action="store_true", help="decode every picture while converting (slow, thorough)")
    a = ap.parse_args()
    packs = HALF_PACKS if a.all or not a.pack else [a.pack]
    if not a.pack and not a.all:
        ap.error("--pack or --all")
    os.makedirs(a.out, exist_ok=True)
    print("stream compression: %s" % COMP)
    for p in packs:
        src = os.path.join(PACKS_DIR, p)
        if not os.path.isdir(src):
            print("%s: nothing imported yet, no zip" % p)
            continue
        stage = os.path.join(a.out, p + "-x2")
        if os.path.isdir(stage):
            shutil.rmtree(stage)
        os.makedirs(stage)
        stats = convert_tree(p, a.jobs, a.only, a.deep, stage)
        if stats is None:
            continue
        print("%s: %d art files, %d halved, %d copied through at x2 or lower, %d other files, %.0f MB -> %.0f MB"
              % (p, stats["hds"], stats["halved"], stats["copied_hds"], stats["other"],
                 stats["bytes_in"] / 1e6, stats["bytes_out"] / 1e6))
        write_zip(p, stage, a.out)


if __name__ == "__main__":
    main()
