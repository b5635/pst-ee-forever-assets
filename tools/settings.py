# SPDX-License-Identifier: GPL-2.0-or-later
"""PC-specific settings for the upscaling tools: paths and the PCs that upscale.

Read from .env at the repo root (not committed), on top of .env.sample (committed, the main PC's values).
Without a .env the sample is used as it is, and `using_sample()` says so.
"""
import os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = os.path.join(ROOT, ".env")
SAMPLE = os.path.join(ROOT, ".env.sample")
WORKER_KEYS = ("NAME", "URL", "SHARE", "MAX_PX", "GRID", "PIECE", "ENABLED")


def _read(path):
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line[0] == "#" or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[k.strip()] = v
    return out


def load():
    """{key: value}: the sample, then .env over it."""
    env = _read(SAMPLE)
    env.update(_read(ENV))
    return env


def using_sample():
    return not os.path.exists(ENV)


def get(key, default=""):
    return load().get(key, default) or default


class Worker:
    def __init__(self, wid, env):
        self.id = wid
        g = lambda k, d="": env.get(f"WORKER_{wid}_{k}", d) or d
        self.name = g("NAME", wid)
        self.url = g("URL").rstrip("/")
        self.share = g("SHARE")
        self.max_px = int(g("MAX_PX") or 0)
        self.grid = g("GRID", "2x2")
        self.piece = int(g("PIECE") or 0)
        self.enabled = g("ENABLED", "1") not in ("0", "no", "false", "")

    @property
    def host(self):
        return re.sub(r"^\w+://", "", self.url).split(":")[0].split("/")[0]

    @property
    def local(self):
        return self.host in ("127.0.0.1", "localhost")

    def values(self):
        return {"NAME": self.name, "URL": self.url, "SHARE": self.share, "MAX_PX": str(self.max_px or ""),
                "GRID": self.grid, "PIECE": str(self.piece or ""), "ENABLED": "1" if self.enabled else "0"}


def workers(env=None):
    env = env or load()
    ids = [w.strip() for w in env.get("WORKERS", "").split(",") if w.strip()]
    return [Worker(w, env) for w in ids]


def save_workers(ws):
    """Writes the worker list into .env (made from the sample first if there is none). Other lines stay as they are."""
    if not os.path.exists(ENV):
        with open(SAMPLE, encoding="utf-8") as f, open(ENV, "w", encoding="utf-8") as g:
            g.write(f.read())
    with open(ENV, encoding="utf-8") as f:
        lines = f.read().splitlines()
    keep = [l for l in lines if not re.match(r"\s*(WORKERS|WORKER_\w+)\s*=", l)]
    while keep and not keep[-1].strip():
        keep.pop()
    out = keep + ["", "WORKERS=" + ",".join(w.id for w in ws)]
    for w in ws:
        out.append("")
        out += [f"WORKER_{w.id}_{k}={v}" for k, v in w.values().items()]
    with open(ENV + ".part", "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(out) + "\n")
    os.replace(ENV + ".part", ENV)


def new_id(ws, name):
    base = re.sub(r"\W+", "", name.lower()) or "pc"
    have = {w.id for w in ws}
    i, wid = 1, base
    while wid in have:
        i += 1
        wid = f"{base}{i}"
    return wid
