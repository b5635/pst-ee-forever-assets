# SPDX-License-Identifier: GPL-2.0-or-later
"""Old and new picture of one catalog item, for the window's preview. Run it with HIRES_PYTHON (numpy, Pillow, Forever's modules).

  preview.py CATEGORY NAME OUT_DIR      writes OUT_DIR/old.png, OUT_DIR/new.png (when there is a new one) and OUT_DIR/info.json

Sprites and effects: the middle frame of the first upscaled clip, old next to new at the same size (old blown up without
smoothing). Without clips on this PC: the BAM's biggest frame, and no new picture. Areas: the busiest piece of the map.
Portraits: the whole picture. Both pictures are shrunk by the same factor to fit BOX.
"""
import glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import settings  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
BOX = 400
CROP = 160  # x1 px of map shown for areas


def forever(mod):
    sys.path.insert(0, os.path.join(settings.get("FOREVER_REPO"), "tools", "hires"))
    import importlib
    m = importlib.import_module(mod)
    work = settings.get("HIRES_WORK")
    if mod == "sprites":
        m.WORK = os.path.join(work, "sprites", "each")
    elif mod == "effects":
        m.WORK = os.path.join(work, "effects", "each")
    elif mod == "area_anims":
        m.WORK, m.MAPS = os.path.join(work, "anims"), work
    return m


def mapgen(all_allowed=False):
    d = os.path.join(settings.get("ENCOUNTERS_REPO"), "research", "tools", "mapgen")
    sys.path.insert(0, d)
    import hd_sprites as H
    if all_allowed:
        import launch
        launch.allow_all(H)
    return H


def first_clip(work, name):
    fs = sorted(glob.glob(os.path.join(work, f"{name}_[0-9][0-9].npz")))
    return np.load(fs[0]) if fs else None


BG = np.array((92, 78, 64), np.float32)  # Forever's floor brown (sprites.py BG): what the upscaler sees around a sprite


def bam_frame0(bam):
    """RGB of the biggest frame on floor brown, from a sprite_depth-decoded BAM (entry 0 clear, entry 1 shadow)."""
    f = max(bam.frames, key=lambda f: int((f.idx > 1).sum()) if f.idx.size else 0, default=None)
    if f is not None and f.idx.size and (f.idx > 1).any():
        rgb = bam.palette[f.idx][..., :3].astype(np.float32)
        out = np.where((f.idx == 0)[..., None], BG, rgb)
        out = np.where((f.idx == 1)[..., None], BG * 0.5, out)
        return np.round(out).astype(np.uint8)
    return np.zeros((8, 8, 3), np.uint8)


def sprite_like(kind, name):
    """(old x1 RGB or RGBA, new x4 RGB or None, note)."""
    if kind in ("forever-creatures", "encounters-creatures", "encounters-allowed"):
        if kind == "forever-creatures":
            SP = forever("sprites")
        else:
            SP = mapgen(kind == "encounters-allowed").SP
        load, cell_old = SP.S.load_bam, lambda bam, i, cell: SP.frame_cell(bam, i, cell)
        work = SP.WORK
    elif kind == "forever-effects":
        m = forever("effects")
        load, cell_old, work = m.load_bam, m.frame_cell, m.WORK
    else:  # forever-anims
        m = forever("area_anims")
        load, cell_old, work = (lambda n: (m.load(n), None)), (lambda bam, i, cell: m.picture(name, i)[0]), m.WORK
    z = first_clip(work, name)
    if z is None:
        bam = load(name)[0]
        return bam_frame0(bam), None, "not upscaled on this PC yet (or only the packed file is here)"
    j = len(z["frame"]) // 2
    i, cell = int(z["frame"][j]), tuple(int(v) for v in z["cell"])
    return cell_old(load(name)[0], i, cell), z["rgb"][j], f"frame {i}"


def busiest(a):
    """Top left of the CROP square with the most detail (brightness and edges), near the middle when it's a tie."""
    g = a.astype(np.float32).mean(-1)
    best, at = -1.0, (max(0, a.shape[1] // 2 - CROP // 2), max(0, a.shape[0] // 2 - CROP // 2))
    for y in range(0, max(1, a.shape[0] - CROP), CROP // 2):
        for x in range(0, max(1, a.shape[1] - CROP), CROP // 2):
            p = g[y:y + CROP, x:x + CROP]
            score = p.mean() + 4 * np.abs(np.diff(p, axis=1)).mean()
            if score > best:
                best, at = score, (x, y)
    return at


def area(kind, name):
    if kind == "forever-areas":
        d = os.path.join(settings.get("HIRES_WORK"), name)
        x1, x4 = os.path.join(d, f"{name}-x1.png"), os.path.join(d, f"{name}-master-x4.png")
    else:
        H = mapgen()
        import mapset
        art = next(m[4] for m in mapset.maps() if m[0] == name)
        x1, x4 = art, os.path.join(settings.get("MAPGEN_ROOT"), "hd", f"{name}-x4.png")
    if not os.path.exists(x1):
        raise SystemExit(f"no x1 picture of {name} on this PC")
    a = Image.open(x1).convert("RGB")
    x, y = busiest(np.asarray(a))
    old = np.asarray(a.crop((x, y, x + CROP, y + CROP)))
    if not os.path.exists(x4):
        return old, None, "not upscaled yet"
    b = Image.open(x4).convert("RGB")
    k = b.width // a.width
    return old, np.asarray(b.crop((x * k, y * k, (x + CROP) * k, (y + CROP) * k))), f"busiest {CROP} px of the map, at {x},{y}"


def portrait(name):
    m = forever("portraits")
    mos = m.mos
    if name.startswith("WMP"):
        old, cyc = m.face_frames(name)
        i = cyc[0][len(cyc[0]) // 2]
        o = np.asarray(Image.fromarray(old[i]).convert("RGB"))
        if not m.ready(name):
            return o, None, "not upscaled on this PC"
        new, _ = m.hd_faces(name)
        return o, np.asarray(new[i].convert("RGB")), f"face frame {i}"
    o = np.asarray(mos.mos(name).convert("RGB"))
    if not m.ready(name):
        return o, None, "not upscaled on this PC"
    return o, np.asarray(m.hd_picture(name).convert("RGB")), "whole picture"


def save(old, new, out, note):
    os.makedirs(out, exist_ok=True)
    o = Image.fromarray(old)
    k = 4 if new is None else max(1, round(new.shape[1] / old.shape[1]))
    o = o.resize((o.width * k, o.height * k), Image.NEAREST)
    n = Image.fromarray(new) if new is not None else None
    w = max(o.width, n.width if n else 0)
    h = max(o.height, n.height if n else 0)
    f = min(1.0, BOX / max(w, h))
    fit = lambda im, rs: im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), rs) if f < 1 else im
    fit(o, Image.NEAREST).save(os.path.join(out, "old.png"))
    if n:
        fit(n, Image.LANCZOS).save(os.path.join(out, "new.png"))
    elif os.path.exists(os.path.join(out, "new.png")):
        os.remove(os.path.join(out, "new.png"))
    json.dump({"note": note, "old_size": list(old.shape[:2][::-1]), "new_size": list(new.shape[:2][::-1]) if new is not None else None},
              open(os.path.join(out, "info.json"), "w"))


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    kind, name, out = sys.argv[1:]
    if kind not in ("forever-areas", "encounters-areas", "forever-portraits", "forever-creatures", "forever-effects",
                    "forever-anims", "encounters-creatures", "encounters-allowed"):
        sys.exit("no old/new pictures for this kind")
    if kind in ("forever-areas", "encounters-areas"):
        old, new, note = area(kind, name)
    elif kind == "forever-portraits":
        old, new, note = portrait(name)
    else:
        old, new, note = sprite_like(kind, name)
    save(np.ascontiguousarray(old[..., :3]) if old.ndim == 3 else old, new, out, note)
    print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
