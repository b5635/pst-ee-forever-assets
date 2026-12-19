# SPDX-License-Identifier: GPL-2.0-or-later
"""What each upscaling PC is doing, how fast, and whether it's healthy. Used by the window's Progress tab.

Two sources:
  - the output lines of the running job (Forever's farm.py, batch.py and portraits.py, the Encounters mod's hd_sprites.py
    farm and hd_batch.py): clips done, seconds per clip, failures, totals and the scripts' own ETA
  - each PC's ComfyUI, asked every few seconds: what it's running right now, how many jobs wait, free VRAM
Standard library only.
"""
import json, re, statistics, time, urllib.parse, urllib.request

FAIL_WINDOW = 15 * 60   # s: failures this recent count against a PC
STALL = 20 * 60         # s: a PC with a job in hand and no finished clip for this long looks stuck
IDLE_WARN = 5 * 60      # s: a PC that answers but has had nothing to do for this long while a job runs


def host_of(s):
    """'http://192.168.1.17:8188' or '192.168.1.17:8188' or '192.168.1.17' -> '192.168.1.17'"""
    s = re.sub(r"^\w+://", "", s.strip())
    return s.split("/")[0].split(":")[0]


class PC:
    def __init__(self, w):
        self.w = w
        self.host = host_of(w.url)
        self.reset()
        self.answers, self.vram, self.gpu, self.queue, self.running = None, "", "", 0, ""
        self.running_since, self.last_seen, self.idle_since = None, None, None

    def reset(self):
        self.done, self.secs, self.fails, self.last_item, self.last_done = 0, [], [], "", None
        self.last_error = ""

    def health(self, job_running, now=None):
        """(short word, why)"""
        now = now or time.time()
        recent = [t for t, _ in self.fails if now - t < FAIL_WINDOW]
        if self.answers is False:
            if not job_running:
                return ("asleep", "ComfyUI is off. It starts when a job asks for it")
            return ("off", "ComfyUI doesn't answer" + ("; the job waits for it to start" if self.w.enabled else ""))
        if not self.w.enabled:
            return ("not used", "switched off in the PCs tab")
        if len(recent) >= 2:
            return ("failing", f"{len(recent)} failures in {FAIL_WINDOW // 60} min: {self.last_error[:120]}")
        if job_running and self.running and self.running_since and now - self.running_since > STALL and \
                (not self.last_done or now - self.last_done > STALL):
            return ("stuck?", f"on the same piece for {int((now - self.running_since) / 60)} min")
        if len(self.secs) >= 4 and self.secs[-1] > 2.5 * statistics.median(self.secs) and self.secs[-1] > 60:
            return ("slow", f"last clip {self.secs[-1]:.0f} s, usually {statistics.median(self.secs):.0f} s")
        if job_running and self.answers and not self.running and not self.queue and self.idle_since and now - self.idle_since > IDLE_WARN:
            return ("idle", "nothing to do for a while (clips too big for its Max clip px, or the rest is with other PCs)")
        if recent:
            return ("ok", f"1 failure lately: {self.last_error[:120]}")
        return ("ok", "")

    def row(self, job_running, now=None):
        now = now or time.time()
        word, why = self.health(job_running, now)
        doing = self.running or ("waiting for work" if self.answers else "")
        if self.running and self.running_since:
            doing += f" ({int(now - self.running_since)} s)"
        avg = f"{statistics.mean(self.secs[-20:]):.0f} s" if self.secs else ""
        last = f"{self.last_item} {int(now - self.last_done)} s ago" if self.last_done else ""
        q = f"{self.queue}" if self.answers else ""
        return (word, doing, self.done, len(self.fails), avg, last, q, self.vram, why)


class Monitor:
    """Feed it output lines (line()) and ComfyUI answers (probe()); read rows() and overall()."""

    def __init__(self, workers):
        self.pcs = {}
        self.set_workers(workers)
        self.start_job("")

    def set_workers(self, workers):
        old = self.pcs
        self.pcs = {}
        for w in workers:
            pc = old.get(w.id) or PC(w)
            pc.w, pc.host = w, host_of(w.url)
            self.pcs[w.id] = pc

    def start_job(self, title):
        self.title, self.t0, self.total, self.done, self.script_eta, self.running = title, time.time(), 0, 0, None, bool(title)
        self.pct, self.items_total = None, 0
        for pc in self.pcs.values():
            pc.reset()

    def end_job(self):
        self.running = False

    def by_host(self, s):
        h = host_of(s)
        for pc in self.pcs.values():
            if pc.host == h or (h in ("127.0.0.1", "localhost") and pc.w.local):
                return pc
        return None

    def by_name(self, label):
        for pc in self.pcs.values():
            if pc.w.name == label:
                return pc
        return None

    def _done(self, pc, item, secs):
        self.done += 1
        if pc:
            pc.done += 1
            pc.last_item, pc.last_done = item, time.time()
            if secs is not None:
                pc.secs.append(float(secs))

    def _fail(self, pc, msg):
        if pc:
            pc.fails.append((time.time(), msg))
            pc.last_error = msg

    def line(self, text):
        """One output line of the running job. Lines of side-by-side commands start with [PC name]."""
        label = None
        m = re.match(r"^\[([^\]]+)\] (.*)$", text)
        if m and self.by_name(m.group(1)):
            label, text = m.group(1), m.group(2)
        t = re.sub(r"^(\d\d-\d\d \d\d:\d\d:\d\d|\d\d:\d\d:\d\d) ", "", text)  # farm.py / portraits.py time stamps
        # Forever farm.py
        m = re.match(r"farm: (\d+) clips to do", t)
        if m:
            self.total += int(m.group(1))
            return
        m = re.match(r"([\d.]+)% (\w+) (\S+) clip (\d+): .* in (\d+) s on (\S+), (\d+) clips left, about ([\d.]+) h", t)
        if m:
            self.pct, self.script_eta = float(m.group(1)), float(m.group(8)) * 3600
            self._done(self.by_host(m.group(6)), f"{m.group(3)} clip {m.group(4)}", m.group(5))
            return
        m = re.match(r"(\S+) clip (\d+) on (\S+): FAILED(.*)", t)
        if m:
            self._fail(self.by_host(m.group(3)), f"{m.group(1)} clip {m.group(2)}:{m.group(4)}")
            return
        # Encounters hd_sprites.py farm
        m = re.match(r"farm: (\d+) clips over \d+ servers", t)
        if m:
            self.total += int(m.group(1))
            return
        m = re.match(r"\[(\d+)/(\d+)\] (\S+) clip (\d+) on (\S+): (\d+) s \(eta (\d+) min\)", t)
        if m:
            self.script_eta = int(m.group(7)) * 60
            self._done(self.by_host(m.group(5)), f"{m.group(3)} clip {m.group(4)}", m.group(6))
            return
        m = re.match(r"(\S+): (\S+) clip (\d+) FAILED \((.*)\), try", t)
        if m:
            self._fail(self.by_host(m.group(1)), f"{m.group(2)} clip {m.group(3)}: {m.group(4)}")
            return
        # launch.py enc-depth (Forever's sprite_depth.py run, on this PC)
        m = re.match(r"enc-depth: (\d+) BAMs", t)
        if m:
            self.total += int(m.group(1))
            return
        m = re.match(r"\[(\d+)/(\d+)\] (\S+) frames=\d+ .* t=([\d.]+)s", t)
        if m:
            self._done(next((p for p in self.pcs.values() if p.w.local), None), m.group(3), m.group(4))
            return
        m = re.match(r"done: (\d+) BAMs written \((\d+) up to date\)", t)
        if m:
            self.done += int(m.group(2))
            return
        # Encounters hd_batch.py
        m = re.match(r"(AR\w+) -> (\S+)$", t)
        if m:
            self.items_total += 1
            return
        m = re.match(r"(AR\w+) done on (\S+)", t)
        if m:
            self._done(self.by_host(m.group(2)), m.group(1), None)
            return
        m = re.match(r"(AR\w+) FAILED on (\S+) ?(.*)", t)
        if m:
            self._fail(self.by_host(m.group(2)), f"{m.group(1)}: {m.group(3)[-120:]}")
            return
        # Forever batch.py (one process per PC, lines tagged with the PC's name)
        pc = self.by_name(label) if label else None
        m = re.match(r"(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?(?:\[\S+\] )?batch: (\d+) areas", t)
        if m:
            self.total = max(self.total, int(m.group(1)))
            return
        m = re.match(r"(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?(?:\[\S+\] )?batch: \d+/\d+ (\w+) (\w+)", t)
        if m:
            if m.group(2) == "fail":
                self._fail(pc, f"{m.group(1)} failed")
            elif m.group(2) != "taken":
                self._done(pc, m.group(1), None)
            return
        # Forever portraits.py run
        m = re.match(r"(\d+) pieces to do", t)
        if m:
            self.total += int(m.group(1))
            return
        m = re.match(r"(\S+) (\S+): \d+ frames in (\d+) s on (\S+)", t)
        if m:
            self._done(self.by_host(m.group(4)), f"{m.group(1)} {m.group(2)}", m.group(3))
            return
        m = re.match(r"(\S+) (\S+): FAILED on (\S+): (.*)", t)
        if m:
            self._fail(self.by_host(m.group(3)), f"{m.group(1)}: {m.group(4)[-120:]}")
            return
        m = re.match(r"batch: (\S+) does not answer", t)
        if m:
            pc = self.by_host(m.group(1))
            if pc:
                pc.answers = False

    def probe(self, pc_id, stats, queue):
        """ComfyUI's /system_stats and /queue (None = no answer)."""
        pc = self.pcs.get(pc_id)
        if not pc:
            return
        now = time.time()
        pc.answers = stats is not None
        if not pc.answers:
            pc.running, pc.queue = "", 0
            return
        pc.last_seen = now
        d = (stats.get("devices") or [{}])[0]
        pc.gpu = re.sub(r"^cuda:\d+\s*", "", d.get("name", "")).split(" : ")[0]
        pc.vram = f"{d.get('vram_free', 0) / 2**30:.1f}/{d.get('vram_total', 0) / 2**30:.0f} GB"
        run = (queue or {}).get("queue_running", [])
        pc.queue = len((queue or {}).get("queue_pending", []))
        name = running_name(run[0]) if run else ""
        if name != pc.running:
            pc.running, pc.running_since = name, now if name else None
        if name or pc.queue:
            pc.idle_since = None
        elif pc.idle_since is None:
            pc.idle_since = now

    def overall(self):
        """(fraction or None, text)"""
        el = time.time() - self.t0
        total = self.total or self.items_total
        frac = self.pct / 100 if self.pct is not None else (self.done / total if total else None)
        eta = self.script_eta
        if eta is None and total and self.done:
            eta = el / self.done * (total - self.done)
        parts = [self.title or "no job running"]
        if total:
            parts.append(f"{self.done} of {total} done" + (f" ({100 * frac:.1f}%)" if frac is not None else ""))
        elif self.done:
            parts.append(f"{self.done} done")
        if self.running:
            parts.append(f"running {fmt(el)}")
            if eta is not None:
                parts.append(f"about {fmt(eta)} left")
        rate = sum(1 for pc in self.pcs.values() for _ in pc.secs) / el * 3600 if el > 60 else 0
        if rate:
            parts.append(f"{rate:.0f} clips an hour")
        return frac, ", ".join(parts)

    def rows(self):
        return [(pc.w.id, pc.w.name, pc.row(self.running)) for pc in self.pcs.values()]


def running_name(entry):
    """The piece a ComfyUI queue entry works on: its SaveImage file prefix (pstf_sprites/NAME_07 -> NAME_07)."""
    try:
        prompt = entry[2]
        for node in prompt.values():
            if node.get("class_type") == "SaveImage":
                return str(node["inputs"].get("filename_prefix", "")).split("/")[-1] or "a job"
        return "a job"
    except Exception:
        return "a job"


def fmt(s):
    s = int(s)
    if s < 3600:
        return f"{s // 60} min"
    if s < 48 * 3600:
        return f"{s // 3600} h {s % 3600 // 60:02d} min"
    return f"{s / 86400:.1f} days"


def ask(url, timeout=5):
    """(system_stats, queue) of one ComfyUI, or (None, None)."""
    try:
        with urllib.request.urlopen(url + "/system_stats", timeout=timeout) as r:
            st = json.loads(r.read())
    except Exception:
        return None, None
    try:
        with urllib.request.urlopen(url + "/queue", timeout=timeout) as r:
            q = json.loads(r.read())
    except Exception:
        q = {}
    return st, q
