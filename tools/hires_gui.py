# SPDX-License-Identifier: GPL-2.0-or-later
"""The upscaling window: what's done and what isn't, which PCs do the work, start and stop the upscalers, pack and push.

  python tools/hires_gui.py        (or double-click hires_gui.bat)

Tabs:
  Catalog   tools/catalog.py as a tree. Pick a category or group and "Upscale what's left" fills in the Upscale tab.
  PCs       the PCs from .env. Check them, switch them on and off, add a new one. Saved into .env.
  Upscale   runs Forever's and the Encounters mod's scripts on the PCs that are switched on.
  Package   build the Encounters zips, import zips into packs/, rebuild zips, commit and push.
Standard library only. Paths and PCs come from .env (see .env.sample).
"""
import glob, json, os, queue, re, shutil, subprocess, sys, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog, monitor, settings  # noqa: E402
from packs import PACKS, guess_pack  # noqa: E402

ROOT = settings.ROOT
NO_WINDOW = 0x08000000

# ---- jobs ---------------------------------------------------------------------------------------------------------------

JOBS = [
    # key (matches the catalog), title, what "Only" means
    ("forever-creatures", "PST Forever: creatures", "regex on BAM names"),
    ("forever-effects", "PST Forever: spell effects", "regex on BAM names"),
    ("forever-anims", "PST Forever: area animations", "regex on BAM names"),
    ("forever-areas", "PST Forever: areas", "area names, comma separated"),
    ("forever-portraits", "PST Forever: portraits", "regex on picture names"),
    ("encounters-creatures", "PST Encounters: ported creatures", "regex on BAM names"),
    ("encounters-allowed", "PST Encounters: every allowed sprite (ported or not)", "regex on BAM names"),
    ("encounters-depth", "PST Encounters: sprite depth maps, for lighting (this PC only)", "regex on BAM names"),
    ("encounters-areas", "PST Encounters: ambush maps", "not used (it does every map without an x4 yet)"),
    ("encounters-lighting", "PST Encounters: ambush map lighting (this PC only)", "area names, comma separated"),
]
JOB_TITLES = {k: t for k, t, _ in JOBS}
FARM_KINDS = {"forever-creatures": "sprites", "forever-effects": "effects", "forever-anims": "anims"}


def missing_plan(items, ws, build, every_allowed):
    """Everything still to do, one job after the other: (steps, graceful stop, [lines saying what runs])."""
    left = {}
    for it in items:
        if it["status"] in ("todo", "partial"):
            left[it["category"]] = left.get(it["category"], 0) + 1
    steps, what, graceful = [], [], None
    kinds = [FARM_KINDS[k] for k in FARM_KINDS if left.get(k)]
    if kinds:
        st, graceful, _ = job_plan("farm:" + ",".join(kinds), "", build, ws)
        steps += st
        what.append("PST Forever farm (" + ", ".join(kinds) + "): " + ", ".join(f"{left[k]} {k[8:]}" for k in FARM_KINDS if left.get(k)))
    enc = ["encounters-areas"] + (["encounters-allowed"] if every_allowed else ["encounters-creatures"])
    for k in ["forever-areas", "forever-portraits"] + enc + ["encounters-depth", "encounters-lighting"]:
        n = left.get(k, 0) + (left.get("encounters-creatures", 0) if k == "encounters-allowed" else 0)
        if n:
            steps += job_plan(k, "", build, ws, every_allowed)[0]
            what.append(f"{JOB_TITLES[k]}: {n}" + (" (and the allowed sprites)" if k == "encounters-depth" and every_allowed else ""))
    return steps, graceful, what


def paths():
    e = settings.load()
    hp = e.get("HIRES_PYTHON") or sys.executable
    fr = e.get("FOREVER_REPO", "")
    return {"hp": hp, "forever": fr, "fh": os.path.join(fr, "tools", "hires"),
            "mapgen": os.path.join(e.get("ENCOUNTERS_REPO", ""), "research", "tools", "mapgen"),
            "dist": os.path.join(e.get("MAPGEN_ROOT", ""), "dist"), "launch": os.path.join(HERE, "launch.py")}


def job_plan(key, only, build, ws, every_allowed=False):
    """(steps, graceful stop command or None, status command). A step is [(label, argv, cwd)], run side by side."""
    p = paths()
    hp, L, fh = p["hp"], p["launch"], p["fh"]
    urls = ",".join(w.url for w in ws)
    one = lambda label, argv, cwd=None: [(label, argv, cwd or p["forever"])]
    if key in FARM_KINDS or key.startswith("farm:"):
        kind = key[5:] if key.startswith("farm:") else FARM_KINDS[key]
        argv = [hp, "-I", L, "farm", "--kinds", kind, "--servers", urls] + (["--only", only] if only else []) + ([] if build else ["--no-build"])
        return [one("farm", argv)], [hp, "-I", os.path.join(fh, "farm.py"), "--stop"], [hp, "-I", L, "farm", "--status", "--kinds", kind]
    if key == "forever-areas":
        step = []
        for i, w in enumerate(ws):
            argv = [hp, "-I", os.path.join(fh, "batch.py"), "--server", w.url] + (["--largest-first"] if i else []) + \
                   (["--piece", str(w.piece)] if w.piece else []) + (["--only", only] if only else []) + ([] if build else ["--no-install"])
            step.append((w.name, argv, p["forever"]))
        return [step], None, [hp, "-I", os.path.join(fh, "batch.py"), "--status"]
    if key == "forever-portraits":
        o = ["--only", only] if only else []
        steps = [one("run", [hp, "-I", os.path.join(fh, "portraits.py"), "run", "--server", urls] + o),
                 one("tween", [hp, "-I", os.path.join(fh, "portraits.py"), "tween", "--server", ws[0].url] + o)]
        if build:
            steps.append(one("build", [hp, "-I", os.path.join(fh, "portraits.py"), "build"] + o))
        return steps, None, [hp, "-I", os.path.join(fh, "portraits.py"), "status"]
    if key in ("encounters-creatures", "encounters-allowed"):
        a = ["--all"] if key == "encounters-allowed" else []
        o = ["--only", only] if only else []
        steps = [one("farm", [hp, "-I", L, "enc-sprites"] + a + ["farm", "--servers", urls] + o, p["mapgen"])]
        if build:
            steps.append(one("build", [hp, "-I", L, "enc-sprites"] + a + ["build"] + o, p["mapgen"]))
        return steps, None, [hp, "-I", L, "enc-sprites"] + a + ["status"]
    if key == "encounters-depth":
        dp = settings.get("DEPTH_PYTHON") or hp
        argv = [dp, "-I", L, "enc-depth"] + (["--all"] if every_allowed else []) + (["--only", only] if only else [])
        return [one("depth", argv, p["mapgen"])], None, [sys.executable, "-I", os.path.join(HERE, "catalog.py"), "--list",
                                                          "encounters-depth", "--status", "todo"]
    if key == "encounters-lighting":
        dp = settings.get("DEPTH_PYTHON") or hp
        argv = [dp, "-I", os.path.join(HERE, "enc_lighting.py")] + (["--only", only] if only else [])
        return [one("lighting", argv, HERE)], None, [sys.executable, "-I", os.path.join(HERE, "catalog.py"), "--list",
                                                      "encounters-lighting", "--status", "todo"]
    if key == "encounters-areas":
        servers = ",".join(f"{w.url}={w.grid}" for w in ws)
        steps = [one("maps", [hp, "-I", os.path.join(p["mapgen"], "hd_batch.py"), "--servers", servers], p["mapgen"])]
        if build:
            steps.append(one("tiles", [hp, "-I", L, "enc-tiles"], p["mapgen"]))
        return steps, None, [sys.executable, "-I", os.path.join(HERE, "catalog.py"), "--list", "encounters-areas", "--status", "todo,partial"]
    raise KeyError(key)


class Runner:
    """One job at a time: steps one after the other, the commands of a step side by side, output into a queue."""

    def __init__(self, out):
        self.out, self.procs, self.thread, self.stopping, self.graceful = out, [], None, 0, None

    @property
    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    def start(self, title, steps, graceful=None, then=None):
        if self.busy:
            return False
        self.stopping, self.graceful = 0, graceful
        self.thread = threading.Thread(target=self._run, args=(title, steps, then), daemon=True)
        self.thread.start()
        return True

    def _pump(self, label, p):
        for line in p.stdout:
            self.out.put(f"[{label}] {line.rstrip()}" if label else line.rstrip())

    def _run(self, title, steps, then):
        t0 = time.time()
        self.out.put(f"=== {title} ===")
        ok = True
        for step in steps:
            if self.stopping:
                break
            self.procs = []
            pumps = []
            for label, argv, cwd in step:
                self.out.put("> " + subprocess.list2cmdline(argv))
                try:
                    p = subprocess.Popen(argv, cwd=cwd if cwd and os.path.isdir(cwd) else None, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                                         errors="replace", creationflags=NO_WINDOW, env={**os.environ, "PYTHONUNBUFFERED": "1"})
                except OSError as e:
                    self.out.put(f"can't start it: {e}")
                    ok = False
                    continue
                self.procs.append(p)
                t = threading.Thread(target=self._pump, args=(label if len(step) > 1 else "", p), daemon=True)
                t.start()
                pumps.append(t)
            for p in self.procs:
                p.wait()
            for t in pumps:
                t.join()
            codes = [p.returncode for p in self.procs]
            if any(codes):
                self.out.put(f"exit codes {codes}")
                ok = False
                break
        mins = (time.time() - t0) / 60
        self.out.put(f"=== {'stopped' if self.stopping else 'done' if ok else 'FAILED'} after {mins:.1f} min ===")
        self.procs = []
        if then:
            self.out.put(("__then__", then, ok and not self.stopping))

    def stop(self):
        """First press: the job's own stop (farm.py --stop: ends after the clips in work), if it has one. Second press: kill."""
        if not self.busy:
            return
        self.stopping += 1
        if self.stopping == 1 and self.graceful:
            self.out.put("asked it to stop after the clips it's working on. Press Stop again to kill it now.")
            subprocess.run(self.graceful, capture_output=True, creationflags=NO_WINDOW)
            return
        self.kill()

    def kill(self):
        self.stopping = max(self.stopping, 1)
        for p in self.procs:
            if p.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
        self.out.put("killed.")


# ---- PCs ----------------------------------------------------------------------------------------------------------------

def probe(w):
    """A short line about the PC: its GPU and queue, or why it doesn't answer."""
    try:
        with urllib.request.urlopen(w.url + "/system_stats", timeout=5) as r:
            st = json.loads(r.read())
        d = (st.get("devices") or [{}])[0]
        gpu = re.sub(r"^cuda:\d+\s*", "", d.get("name", "?")).split(" : ")[0]
        vram = f"{d.get('vram_free', 0) / 2**30:.1f}/{d.get('vram_total', 0) / 2**30:.0f} GB free"
        try:
            with urllib.request.urlopen(w.url + "/queue", timeout=5) as r:
                q = json.loads(r.read())
            busy = f", {len(q.get('queue_running', []))} running, {len(q.get('queue_pending', []))} waiting"
        except Exception:
            busy = ""
        return f"ready: {gpu}, {vram}{busy}"
    except Exception:
        if w.share and os.path.isdir(w.share):
            return "ComfyUI is off. It starts by itself when a job asks for it."
        return "can't reach this PC (off, asleep, or the share isn't set up)"


def wake(w):
    """What upscale.KeepAlive does: a new number in comfy.want, and the helper's watcher starts ComfyUI."""
    with open(os.path.join(w.share, "comfy.want"), "w") as f:
        f.write(f"{time.time():.0f} {os.getpid()}")
    if w.local:
        ps = os.path.join(paths()["fh"], "comfy_host.ps1")
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps, "-Root", w.share, "-ExitWhenIdle"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW | 0x00000200)


HELPER_HELP = """Adding a PC to the upscaling

On the new PC (once):
 1. Copy the main PC's ComfyUI folder over: D:\\hires\\ComfyUI and D:\\hires\\venv, with the SeedVR2 models in
    ComfyUI\\models (seedvr2_7b_int8_convrot, seedvr2_3b_int8_convrot, seedvr2_ema_vae_fp16). Any folder works,
    for example D:\\helper.
 2. Share that folder on the network under the name "helper", with write access for the main PC.
    Forever's scripts look for \\\\<PC>\\helper, so the name matters.
 3. Let port 8188 through the Windows firewall (private networks).
 4. Here: Add PC, with URL http://<its IP>:8188 and share \\\\<its IP>\\helper, then "Copy helper scripts".
 5. On the new PC: double-click install_comfy_host.cmd in that folder. From then on it starts ComfyUI by itself
    whenever a job here asks for it, and stops it again after 20 idle minutes.

Cards with 8 GB: set Max clip px to 900000, Map grid to 3x3 and Area piece to 640.
Then press Check. "ComfyUI is off" is fine: it wakes up when a job starts.
"""


# ---- the window ---------------------------------------------------------------------------------------------------------

def window():
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
    root = tk.Tk()
    root.title("PST upscaling")
    root.geometry("1300x900")
    q = queue.Queue()
    runner = Runner(q)
    state = {"items": [], "errors": {}, "ws": settings.workers()}

    nb = ttk.Notebook(root)
    nb.pack(fill="both", expand=True, padx=8, pady=(8, 0))
    log = tk.Text(root, height=12, font=("Consolas", 9), state="disabled", wrap="none")
    bottom = ttk.Frame(root)
    bottom.pack(fill="x", padx=8)
    note = ttk.Label(bottom, text="")
    note.pack(side="left")
    log.pack(fill="both", padx=8, pady=8)

    def say(m):
        log["state"] = "normal"
        log.insert("end", m + "\n")
        if int(log.index("end-1c").split(".")[0]) > 5000:
            log.delete("1.0", "1000.0")
        log.see("end")
        log["state"] = "disabled"

    mon = monitor.Monitor(state["ws"])

    def run(title, steps, graceful=None, then=None):
        if not runner.start(title, steps, graceful, then):
            messagebox.showinfo("Busy", "Something is still running. Wait for it or press Stop on the Upscale tab.")
            return False
        if not title.startswith(("status:", "push", "build zips", "import")):
            mon.start_job(title)
        return True

    # -- Catalog tab
    cat = ttk.Frame(nb, padding=6)
    nb.add(cat, text="Catalog")
    bar = ttk.Frame(cat)
    bar.pack(fill="x")
    cols = ("total",) + catalog.STATUSES
    panes = ttk.PanedWindow(cat, orient="horizontal")
    panes.pack(fill="both", expand=True, pady=6)
    tree = ttk.Treeview(panes, columns=cols, height=18)
    tree.heading("#0", text="What")
    tree.column("#0", width=380)
    for c in cols:
        tree.heading(c, text=c)
        tree.column(c, width=62, anchor="e")
    panes.add(tree, weight=3)
    side = ttk.Frame(panes)
    panes.add(side, weight=2)
    side_top = ttk.Frame(side)
    side_top.pack(fill="x")
    side_title = ttk.Label(side_top, text="Pick a category or group.")
    side_title.pack(side="left")
    show = tk.StringVar(value="Not done")
    show_box = ttk.Combobox(side_top, textvariable=show, values=["Not done", "All"], state="readonly", width=9)
    show_box.pack(side="right")
    names = ttk.Treeview(side, columns=("status", "note"), height=9)
    names.heading("#0", text="Name")
    names.heading("status", text="Status")
    names.heading("note", text="Note")
    names.column("#0", width=110)
    names.column("status", width=60)
    names.column("note", width=220)
    names.pack(fill="both", expand=True)
    up_left = ttk.Button(side, text="Upscale what's left here")
    up_left.pack(anchor="w", pady=4)
    pv = ttk.LabelFrame(side, text="Old | new (click a name)", padding=4)
    pv.pack(fill="both", expand=True)
    pv_imgs = ttk.Frame(pv)
    pv_imgs.pack(fill="both", expand=True)
    pv_old, pv_new = ttk.Label(pv_imgs), ttk.Label(pv_imgs)
    pv_old.pack(side="left", anchor="n")
    pv_new.pack(side="left", anchor="n", padx=6)
    pv_row = ttk.Frame(pv)
    pv_row.pack(fill="x")
    pv_note = ttk.Label(pv_row, text="", foreground="gray")
    pv_note.pack(side="left")
    pv_state = {"key": None, "photos": []}

    def fill_tree():
        tree.delete(*tree.get_children())
        cs = catalog.counts(state["items"])
        projects = {}
        for key, proj, title, pack, _f in catalog.CATEGORIES:
            if proj not in projects:
                projects[proj] = tree.insert("", "end", text=proj, open=True)
            if key in state["errors"]:
                tree.insert(projects[proj], "end", iid=key, text=f"{title}: {state['errors'][key]}")
                continue
            d = cs.get(key, dict.fromkeys(catalog.STATUSES, 0))
            tree.insert(projects[proj], "end", iid=key, text=f"{title}  ({pack})", values=(sum(d.values()), *d.values()))
            nd = catalog.not_done(key)
            for g, gd in sorted(catalog.group_counts(state["items"], key).items(), key=lambda x: (-sum(x[1][s] for s in nd), x[0])):
                tree.insert(key, "end", iid=f"{key}\t{g}", text=g, values=(sum(gd.values()), *gd.values()))

    def refresh(write=False):
        note["text"] = "reading the catalog..."

        def work():
            items, errors = catalog.collect(log=lambda m: q.put(m))
            if write:
                for p in catalog.write(items, errors):
                    q.put("wrote " + os.path.relpath(p, ROOT))
            q.put(("__catalog__", items, errors))
        threading.Thread(target=work, daemon=True).start()

    def selected():
        s = tree.selection()
        if not s or s[0] not in {k for k, *_ in catalog.CATEGORIES} and "\t" not in s[0]:
            return None, None
        key, _, group = s[0].partition("\t")
        return key, group or None

    def on_pick(_e=None):
        names.delete(*names.get_children())
        key, group = selected()
        if not key:
            return
        every = show.get() == "All"
        left = [it for it in state["items"] if it["category"] == key and (group is None or it["group"] == group)
                and (every or it["status"] in catalog.not_done(key))]
        side_title["text"] = f"{catalog.TITLES[key]}{': ' + group if group else ''}: {len(left)}{'' if every else ' not done'}"
        for it in left[:5000]:
            names.insert("", "end", iid=f"{key}\t{it['name']}", text=it["name"], values=(it["status"], it["note"]))

    def preview(force=False):
        s = names.selection()
        if not s:
            return
        key, name = s[0].split("\t")
        out = os.path.join(ROOT, ".cache", "preview", key, name)
        pv_state["key"] = s[0]
        if not force and os.path.exists(os.path.join(out, "info.json")):
            return show_preview(s[0], out)
        pv_old["image"] = pv_new["image"] = ""
        pv_old["text"], pv_new["text"] = "loading...", ""
        pv_note["text"] = ""

        def work():
            r = subprocess.run([paths()["hp"], "-I", os.path.join(HERE, "preview.py"), key, name, out], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
            q.put(("__preview__", s[0], out, "" if r.returncode == 0 else (r.stderr or r.stdout).strip().splitlines()[-1:]))
        threading.Thread(target=work, daemon=True).start()

    def show_preview(sel, out, err=""):
        if sel != pv_state["key"]:
            return  # another name was clicked meanwhile
        pv_state["photos"] = []
        if err:
            pv_old["image"], pv_old["text"], pv_new["text"] = "", "no preview: " + " ".join(err), ""
            return
        info = json.load(open(os.path.join(out, "info.json")))
        for lab, f in ((pv_old, "old.png"), (pv_new, "new.png")):
            path = os.path.join(out, f)
            if os.path.exists(path):
                ph = tk.PhotoImage(file=path)
                pv_state["photos"].append(ph)
                lab["image"], lab["text"] = ph, ""
            else:
                lab["image"], lab["text"] = "", "no new picture yet"
        new = f", new {info['new_size'][0]}x{info['new_size'][1]}" if info.get("new_size") else ""
        pv_note["text"] = f"{info['note']}. Old {info['old_size'][0]}x{info['old_size'][1]}{new}"

    ttk.Button(pv_row, text="Make again", command=lambda: preview(True)).pack(side="right")
    names.bind("<<TreeviewSelect>>", lambda e: preview())
    show_box.bind("<<ComboboxSelected>>", on_pick)

    def upscale_left():
        key, group = selected()
        if not key:
            return messagebox.showinfo("Upscale", "Pick a category or group first.")
        left = [it["name"] for it in state["items"] if it["category"] == key and (group is None or it["group"] == group)
                and it["status"] in ("todo", "partial")]
        job.set(JOB_TITLES[key])
        if key == "forever-areas":
            only.set(",".join(left) if group else "")
        elif key == "encounters-areas":
            only.set("")
        else:
            only.set(f"^({'|'.join(map(re.escape, left))})$" if group and left else "")
        nb.select(upt)

    tree.bind("<<TreeviewSelect>>", on_pick)
    up_left["command"] = upscale_left
    ttk.Button(bar, text="Refresh", command=refresh).pack(side="left")
    ttk.Button(bar, text="Upscale everything missing", command=lambda: do_all()).pack(side="right")
    ttk.Button(bar, text="Refresh and write catalog/", command=lambda: refresh(True)).pack(side="left", padx=6)
    ttk.Button(bar, text="Open CATALOG.md", command=lambda: os.startfile(os.path.join(ROOT, "catalog", "CATALOG.md"))
               if os.path.exists(os.path.join(ROOT, "catalog", "CATALOG.md")) else None).pack(side="left")

    # -- Progress tab
    pg = ttk.Frame(nb, padding=8)
    nb.add(pg, text="Progress")
    pg_text = ttk.Label(pg, text="", font=("Segoe UI", 10, "bold"))
    pg_text.pack(anchor="w")
    pg_bar = ttk.Progressbar(pg, mode="determinate", maximum=1000)
    pg_bar.pack(fill="x", pady=6)
    mcols = (("health", 70, "Health"), ("doing", 230, "Working on"), ("done", 55, "Done"), ("failed", 55, "Failed"),
             ("avg", 70, "Avg/clip"), ("last", 200, "Last finished"), ("queue", 55, "Waiting"), ("vram", 90, "VRAM free"),
             ("why", 380, "Notes"))
    mtree = ttk.Treeview(pg, columns=[c for c, *_ in mcols], height=8)
    mtree.heading("#0", text="PC")
    mtree.column("#0", width=170)
    for c, wd, t in mcols:
        mtree.heading(c, text=t)
        mtree.column(c, width=wd, anchor="e" if c in ("done", "failed", "avg", "queue") else "w")
    for tag, colour in (("ok", "#1b7a2b"), ("failing", "#b00020"), ("off", "#b00020"), ("asleep", "#777777"), ("not used", "#999999"),
                        ("slow", "#b36b00"), ("stuck?", "#b36b00"), ("idle", "#b36b00")):
        mtree.tag_configure(tag, foreground=colour)
    mtree.pack(fill="both", expand=True)
    ttk.Label(pg, foreground="gray", text="Health: ok, slow (last clip much slower than usual), failing (2+ failures in 15 min), "
              "stuck? (same piece for 20+ min), idle (answers but gets no work), asleep (ComfyUI off, no job running), off (a job runs but it doesn't answer).\n"
              "Working on comes from each PC's ComfyUI, so it also shows work started outside this window. "
              "A farm started by hand (farm.py --detach) is followed through its farm.log.").pack(anchor="w", pady=6)

    def mon_draw():
        frac, text = mon.overall()
        pg_text["text"] = text
        pg_bar["value"] = int((frac or 0) * 1000)
        have = set(mtree.get_children())
        for wid, name, row in mon.rows():
            if wid in have:
                mtree.item(wid, text=name, values=row, tags=(row[0],))
            else:
                mtree.insert("", "end", iid=wid, text=name, values=row, tags=(row[0],))
        for gone in have - {wid for wid, *_ in mon.rows()}:
            mtree.delete(gone)
        root.after(2000, mon_draw)

    def mon_probe():
        while True:
            for pc in list(mon.pcs.values()):
                st, qq = monitor.ask(pc.w.url, timeout=4)
                q.put(("__mon__", pc.w.id, st, qq))
            time.sleep(8)

    farm_tail = {"pos": None}

    def tail_farm_log():
        """A farm started outside this window: follow its log."""
        path = os.path.join(settings.get("HIRES_WORK"), "farm.log")
        try:
            size = os.path.getsize(path)
        except OSError:
            return root.after(5000, tail_farm_log)
        if farm_tail["pos"] is None or size < farm_tail["pos"]:
            farm_tail["pos"] = size  # start at the end: old runs don't count
        elif size > farm_tail["pos"] and not runner.busy:
            with open(path, encoding="utf-8", errors="replace") as f:
                f.seek(farm_tail["pos"])
                new = f.read()
            farm_tail["pos"] = size
            if not mon.running:
                mon.start_job("farm started outside this window")
            for l in new.splitlines():
                mon.line(l)
                if "farm: done" in l or "farm: stopped" in l:
                    mon.end_job()
        else:
            farm_tail["pos"] = size
        root.after(5000, tail_farm_log)

    # -- PCs tab
    pcs = ttk.Frame(nb, padding=6)
    nb.add(pcs, text="PCs")
    pbar = ttk.Frame(pcs)
    pbar.pack(fill="x")
    pcols = ("use", "url", "max_px", "grid", "piece", "state")
    ptree = ttk.Treeview(pcs, columns=pcols, height=10)
    ptree.heading("#0", text="PC")
    ptree.column("#0", width=180)
    for c, wd, t in (("use", 50, "Use"), ("url", 190, "URL"), ("max_px", 80, "Max clip px"), ("grid", 60, "Map grid"),
                     ("piece", 70, "Area piece"), ("state", 420, "State")):
        ptree.heading(c, text=t)
        ptree.column(c, width=wd)
    ptree.pack(fill="both", expand=True, pady=6)
    pinfo = ttk.Label(pcs, text="")
    pinfo.pack(anchor="w")
    probes = {}

    def fill_pcs():
        ptree.delete(*ptree.get_children())
        for w in state["ws"]:
            ptree.insert("", "end", iid=w.id, text=w.name, values=("yes" if w.enabled else "no", w.url, w.max_px or "any", w.grid,
                                                                   w.piece or "default", probes.get(w.id, "")))
        on = [w.name for w in state["ws"] if w.enabled]
        pinfo["text"] = (f"{len(on)} of {len(state['ws'])} PCs will do the work: {', '.join(on)}." if on else "No PC is switched on.") + \
            ("   (No .env yet: these are the sample values. Any change makes a .env.)" if settings.using_sample() else "")

    def check():
        for w in state["ws"]:
            probes[w.id] = "checking..."

            def one(w=w):
                q.put(("__probe__", w.id, probe(w)))
            threading.Thread(target=one, daemon=True).start()
        fill_pcs()

    def pick_pc():
        s = ptree.selection()
        return next((w for w in state["ws"] if s and w.id == s[0]), None)

    def save():
        settings.save_workers(state["ws"])
        mon.set_workers(state["ws"])
        fill_pcs()

    def toggle():
        w = pick_pc()
        if w:
            w.enabled = not w.enabled
            save()

    def edit(w=None):
        new = w is None
        d = tk.Toplevel(root)
        d.title("Add a PC" if new else f"Edit {w.name}")
        d.transient(root)
        d.grab_set()
        vals = w.values() if w else {"NAME": "", "URL": "http://192.168.1.x:8188", "SHARE": r"\\192.168.1.x\helper",
                                     "MAX_PX": "", "GRID": "2x2", "PIECE": "", "ENABLED": "1"}
        labels = {"NAME": "Name", "URL": "ComfyUI URL", "SHARE": "Its folder, as this PC sees it", "MAX_PX": "Max clip px (blank = any)",
                  "GRID": "Map grid (2x2, 3x3)", "PIECE": "Area piece (blank = default)"}
        var = {}
        for i, (k, t) in enumerate(labels.items()):
            ttk.Label(d, text=t).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            var[k] = tk.StringVar(value=vals[k])
            ttk.Entry(d, textvariable=var[k], width=42).grid(row=i, column=1, padx=8, pady=3)
        en = tk.BooleanVar(value=vals["ENABLED"] == "1")
        ttk.Checkbutton(d, text="Use this PC", variable=en).grid(row=len(labels), column=1, sticky="w", padx=8)

        def ok():
            v = {k: x.get().strip() for k, x in var.items()}
            if not re.match(r"^https?://[^/\s]+$", v["URL"].rstrip("/")):
                return messagebox.showerror("PC", "The URL should look like http://192.168.1.20:8188", parent=d)
            if v["GRID"] and not re.fullmatch(r"\d+x\d+", v["GRID"]):
                return messagebox.showerror("PC", "Map grid should look like 2x2.", parent=d)
            for k in ("MAX_PX", "PIECE"):
                if v[k] and not v[k].isdigit():
                    return messagebox.showerror("PC", f"{labels[k]} should be a number or blank.", parent=d)
            target = w
            if new:
                target = settings.Worker(settings.new_id(state["ws"], v["NAME"] or "pc"), {})
                state["ws"].append(target)
            target.name, target.url, target.share = v["NAME"] or target.id, v["URL"].rstrip("/"), v["SHARE"]
            target.max_px, target.grid, target.piece = int(v["MAX_PX"] or 0), v["GRID"] or "2x2", int(v["PIECE"] or 0)
            target.enabled = en.get()
            save()
            d.destroy()
            check()
        bb = ttk.Frame(d)
        bb.grid(row=len(labels) + 1, column=0, columnspan=2, pady=8)
        ttk.Button(bb, text="Save", command=ok).pack(side="left", padx=4)
        ttk.Button(bb, text="Cancel", command=d.destroy).pack(side="left")

    def remove():
        w = pick_pc()
        if w and messagebox.askyesno("Remove", f"Take {w.name} off the list? (Nothing on that PC changes.)"):
            state["ws"].remove(w)
            save()

    def wake_pc():
        w = pick_pc()
        if not w:
            return
        try:
            wake(w)
            say(f"asked {w.name} to start ComfyUI. Press Check in a minute.")
        except OSError as e:
            messagebox.showerror("Start ComfyUI", f"Can't write to {w.share}: {e}")

    def copy_scripts():
        w = pick_pc()
        if not w or w.local:
            return messagebox.showinfo("Copy", "Pick a helper PC (not this one).")
        src = paths()["fh"]
        if not messagebox.askyesno("Copy", f"Copy comfy_host.ps1 and install_comfy_host.cmd from\n{src}\ninto {w.share}?"):
            return
        try:
            for f in ("comfy_host.ps1", "install_comfy_host.cmd"):
                shutil.copy2(os.path.join(src, f), os.path.join(w.share, f))
            say(f"copied the helper scripts to {w.share}. On that PC, double-click install_comfy_host.cmd once.")
        except OSError as e:
            messagebox.showerror("Copy", str(e))

    def helper_help():
        d = tk.Toplevel(root)
        d.title("Adding a PC")
        t = tk.Text(d, width=100, height=24, wrap="word", font=("Segoe UI", 10))
        t.insert("1.0", HELPER_HELP)
        t["state"] = "disabled"
        t.pack(padx=8, pady=8)

    for text, cmd in (("Check", check), ("Use / don't use", toggle), ("Add PC...", edit), ("Edit...", lambda: pick_pc() and edit(pick_pc())),
                      ("Remove", remove), ("Start ComfyUI there", wake_pc), ("Copy helper scripts", copy_scripts),
                      ("How to add a PC", helper_help)):
        ttk.Button(pbar, text=text, command=cmd).pack(side="left", padx=(0, 6))
    ptree.bind("<Double-1>", lambda e: pick_pc() and edit(pick_pc()))

    # -- Upscale tab
    upt = ttk.Frame(nb, padding=8)
    nb.add(upt, text="Upscale")
    job = tk.StringVar(value=JOBS[0][1])
    only = tk.StringVar()
    build = tk.BooleanVar(value=True)
    every_allowed = tk.BooleanVar(value=True)
    g = ttk.Frame(upt)
    g.pack(fill="x")
    ttk.Label(g, text="What").grid(row=0, column=0, sticky="w")
    ttk.Combobox(g, textvariable=job, values=[t for _, t, _ in JOBS], state="readonly", width=40).grid(row=0, column=1, sticky="w", padx=6)
    ttk.Label(g, text="Only").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(g, textvariable=only, width=90).grid(row=1, column=1, sticky="w", padx=6)
    hint = ttk.Label(g, text="", foreground="gray")
    hint.grid(row=2, column=1, sticky="w", padx=6)
    ttk.Checkbutton(g, text="Build the game files when the upscaling is done", variable=build).grid(row=3, column=1, sticky="w", padx=6, pady=4)
    who = ttk.Label(upt, text="")
    who.pack(anchor="w", pady=6)
    ub = ttk.Frame(upt)
    ub.pack(fill="x")
    ttk.Label(upt, text="Finished work is kept: starting the same job again carries on where it stopped. "
                        "Stop asks the farm to finish its current clips; press it again to kill it.", foreground="gray").pack(anchor="w", pady=6)

    def key_of():
        return next(k for k, t, _ in JOBS if t == job.get())

    def on_job(*_):
        hint["text"] = "Only: " + next(h for _, t, h in JOBS if t == job.get()) + ". Blank = everything."
        on = [w.name for w in state["ws"] if w.enabled]
        who["text"] = f"Runs on: {', '.join(on) if on else 'nothing (switch a PC on in the PCs tab)'}"
    job.trace_add("write", on_job)

    def start():
        ws = [w for w in state["ws"] if w.enabled]
        if not ws:
            return messagebox.showinfo("Upscale", "Switch at least one PC on in the PCs tab.")
        key = key_of()
        steps, graceful, _st = job_plan(key, only.get().strip(), build.get(), ws)
        run(JOB_TITLES[key], steps, graceful, then="catalog")

    def do_all():
        ws = [w for w in state["ws"] if w.enabled]
        if not ws:
            return messagebox.showinfo("Upscale", "Switch at least one PC on in the PCs tab.")
        if not state["items"]:
            return messagebox.showinfo("Upscale", "The catalog isn't read yet. Wait a moment and try again.")
        steps, graceful, what = missing_plan(state["items"], ws, build.get(), every_allowed.get())
        if not steps:
            return messagebox.showinfo("Upscale", "Nothing is missing.")
        if messagebox.askyesno("Upscale everything missing", "These run one after the other on " + ", ".join(w.name for w in ws) +
                               ":\n\n" + "\n".join(what) + "\n\nThis can take many hours. Start?"):
            nb.select(upt)
            run("everything missing", steps, graceful, then="catalog")

    def status():
        key = key_of()
        _s, _g, st = job_plan(key, "", True, [w for w in state["ws"] if w.enabled] or state["ws"][:1])
        run(f"status: {JOB_TITLES[key]}", [[("", st, paths()["forever"] if key.startswith("forever") else paths()["mapgen"])]])

    ttk.Button(ub, text="Start", command=start).pack(side="left")
    ttk.Button(ub, text="Stop", command=runner.stop).pack(side="left", padx=6)
    ttk.Button(ub, text="How far along?", command=status).pack(side="left")
    ttk.Button(ub, text="Upscale everything missing", command=lambda: do_all()).pack(side="left", padx=(24, 0))
    ttk.Checkbutton(ub, text="Encounters: every allowed sprite, not only the ported ones", variable=every_allowed).pack(side="left", padx=6)
    ttk.Button(ub, text="Open the farm log", command=lambda: os.startfile(os.path.join(settings.get("HIRES_WORK"), "farm.log"))
               if os.path.exists(os.path.join(settings.get("HIRES_WORK"), "farm.log")) else None).pack(side="left", padx=6)

    # -- Package tab
    pk = ttk.Frame(nb, padding=8)
    nb.add(pk, text="Package")
    allow = tk.BooleanVar(value=True)
    py = sys.executable

    def imp_step(zips):
        return [[(os.path.basename(z), [py, "-I", os.path.join(HERE, "import_zip.py"), z] + (["--pack", guess_pack(z)] if guess_pack(z) else []), ROOT)]
                for z in zips]

    def enc_zips():
        p = paths()
        zips = [os.path.join(p["dist"], n) for n in ("pst_encounters-hd-areas.zip", "pst_encounters-hd-creatures.zip")]
        steps = [[("hd_pack", [p["hp"], "-I", os.path.join(p["mapgen"], "hd_pack.py")] + (["--allow-missing"] if allow.get() else []), p["mapgen"])]]
        stash = [[("stash", [py, "-I", os.path.join(HERE, "enc_stash.py")], ROOT)]]
        run("Encounters: build and import both zips", steps + imp_step(zips) + stash, then="catalog")

    def import_folder():
        d = filedialog.askdirectory(title="Folder with the new zips")
        if not d:
            return
        zips = [z for z in sorted(glob.glob(os.path.join(d, "*.zip"))) if guess_pack(z)]
        if not zips:
            return messagebox.showinfo("Import", "No pack zips there (pst_forever-*.zip, pst_encounters-hd-*.zip...).")
        if messagebox.askyesno("Import", "Import these into packs/?\n\n" + "\n".join(os.path.basename(z) + "  ->  " + guess_pack(z) for z in zips)):
            run("import zips", imp_step(zips), then="catalog")

    def forever_pack():
        bat = os.path.join(settings.get("FOREVER_REPO"), "pack_release.bat")
        if os.path.exists(bat):
            os.startfile(bat)
        else:
            messagebox.showerror("Forever", f"{bat} isn't there. Check FOREVER_REPO in .env.")

    def forever_lighting():
        fr = settings.get("FOREVER_REPO", "")
        tool = os.path.join(fr, "tools", "pack_release.py")
        if not os.path.exists(tool):
            return messagebox.showerror("Forever", f"{tool} isn't there. Check FOREVER_REPO in .env.")
        v = "v0.0.0"
        for line in open(os.path.join(fr, "CHANGELOG.md"), encoding="utf-8"):
            m = re.match(r"^## (v\d+\.\d+\.\d+)\b", line)
            if m:
                v = m.group(1)
                break
        out = os.path.join(ROOT, ".cache", "forever_pack")
        z = os.path.join(out, f"pst_forever-lighting-{v}.zip")
        run("Forever lighting zip", [[("pack", [py, "-I", tool, "--version", v, "--only", "lighting", "--out", out], fr)]] + imp_step([z]),
            then="catalog")

    def push():
        if messagebox.askyesno("Push", "Commit everything new in packs/, manifests/ and stash/ and push it to GitHub in batches?\n\n"
                               "The last push starts the release build, which publishes all the zips."):
            run("push", [[("", [py, "-I", os.path.join(HERE, "push_batches.py")], ROOT)]])

    rows = [
        ("Encounters: build both zips and import them", enc_zips,
         "Runs the mod's hd_pack.py (only the maps and creatures the mod really uses), then imports both zips into packs/.\n"
         "Sprites that were upscaled but aren't used yet go to stash/: kept in the repo, never in a zip."),
        (None, None, None),
        ("Encounters: build the lighting zip and import it", lambda: run("Encounters lighting zip", [[("", [py, "-I", os.path.join(HERE, "enc_lighting_zip.py"), "--import"], ROOT)]], then="catalog"),
         "Depth maps of the creatures the mod uses and the ambush maps' lighting into pst_encounters-lighting.zip."),
        ("Forever: build the Lighting zip and import it", forever_lighting,
         "Forever's pack_release.py for its Lighting zip only (area lighting, sprite depth, vfx tables), then imports it."),
        ("Forever: open its pack window", forever_pack, "Forever's own pack_release.bat. It writes the zips into its build\\package folder."),
        ("Import zips from a folder...", import_folder, "Any pack zip: Forever's, or the Encounters ones. Unchanged files are left alone.\n"
         "The catalog's \"Other game files no download has\" lists Forever files that need a newer Lighting zip."),
        ("Rebuild all zips here (check)", lambda: run("build zips", [[("", [py, "-I", os.path.join(HERE, "build_zip.py"), "--all", "--split", "1900"], ROOT)]]),
         "What the GitHub release does, into dist\\. Every file is checked against its CRC."),
        ("Show what would be pushed", lambda: run("push plan", [[("", [py, "-I", os.path.join(HERE, "push_batches.py"), "--dry-run"], ROOT)]]),
         "The batches push_batches.py would make. Changes nothing."),
        ("Commit and push", push, "Commits in batches under GitHub's 2 GB limit and pushes. The last one starts the release build."),
    ]
    r = 0
    for text, cmd, desc in rows:
        if text is None:
            ttk.Checkbutton(pk, text="Build the creature zip even if some creatures aren't upscaled yet", variable=allow).grid(row=r, column=1, sticky="w", pady=(0, 10))
            r += 1
            continue
        ttk.Button(pk, text=text, command=cmd, width=40).grid(row=r, column=0, sticky="w", pady=3)
        ttk.Label(pk, text=desc, foreground="gray").grid(row=r, column=1, sticky="w", padx=8)
        r += 1

    # -- the loop
    def poll():
        while not q.empty():
            m = q.get()
            if isinstance(m, tuple):
                if m[0] == "__catalog__":
                    state["items"], state["errors"] = m[1], m[2]
                    fill_tree()
                    on_pick()
                    cs = catalog.counts(m[1])
                    todo = sum(d["todo"] + d["partial"] for d in cs.values())
                    note["text"] = f"catalog: {len(m[1])} things, {todo} not upscaled yet"
                elif m[0] == "__preview__":
                    show_preview(m[1], m[2], m[3])
                elif m[0] == "__mon__":
                    mon.probe(m[1], m[2], m[3])
                elif m[0] == "__probe__":
                    probes[m[1]] = m[2]
                    fill_pcs()
                elif m[0] == "__then__" and m[1] == "catalog":
                    refresh()
                continue
            mon.line(m)
            if m.startswith("=== ") and m.rstrip().endswith("min ==="):
                mon.end_job()
            say(m)
        root.after(150, poll)

    def close():
        if not runner.busy:
            return root.destroy()
        if messagebox.askyesno("Close", "A job is still running. Stop it and close?\n\nFinished clips are kept; "
                               "the job carries on from there next time."):
            runner.kill()
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    on_job()
    fill_pcs()
    refresh()
    check()
    poll()
    mon_draw()
    tail_farm_log()
    threading.Thread(target=mon_probe, daemon=True).start()
    return root


if __name__ == "__main__":
    window().mainloop()
