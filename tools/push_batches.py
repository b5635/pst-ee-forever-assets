# SPDX-License-Identifier: GPL-2.0-or-later
"""Commit and push everything that is new or changed, in batches that stay under GitHub's 2 GB push limit.

Each batch = one commit + one push (default budget 1200 MB). All but the last commit say [skip ci] so
only the last push starts the release build. Safe to run again after an interruption: it picks up
whatever is not committed yet.

  python -I tools/push_batches.py [--budget-mb 1200] [--dry-run] [--no-push]
"""
import argparse, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARD_FILE_MB = 95  # GitHub refuses files over 100 MB


def git(*args, check=True, text=True):
    r = subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=text)
    if check and r.returncode:
        sys.exit("git %s failed:\n%s%s" % (" ".join(args), r.stdout, r.stderr))
    return r


def changed():
    out = git("status", "--porcelain=v1", "-z", "-uall", text=False).stdout.split(b"\0")
    files = []
    for rec in out:
        if len(rec) > 3:
            files.append(rec[3:].decode("utf-8"))
    return files


def run_push():
    for attempt in range(3):
        r = subprocess.run(["git", "-C", ROOT, "push", "-u", "origin", "HEAD"])
        if r.returncode == 0:
            return
        print("push failed (try %d/3)" % (attempt + 1))
    sys.exit("push kept failing; run again to continue")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-mb", type=int, default=1200)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("-m", "--message", default="Update assets")
    a = ap.parse_args()
    budget = a.budget_mb * 1024 * 1024
    if a.budget_mb > 1800:
        sys.exit("budget over 1800 MB risks the 2 GB push limit")
    files = sorted(changed())
    if not files:
        print("nothing to commit")
        return
    sized = []
    for f in files:
        p = os.path.join(ROOT, f)
        s = os.path.getsize(p) if os.path.isfile(p) else 0
        if s > HARD_FILE_MB * 1024 * 1024:
            sys.exit("%s is %.0f MB: GitHub refuses files over 100 MB" % (f, s / 1e6))
        sized.append((f, s))
    batches, cur, cur_size = [], [], 0
    for f, s in sized:
        # also cap the file count so one commit stays manageable
        if cur and (cur_size + s > budget or len(cur) >= 3000):
            batches.append(cur)
            cur, cur_size = [], 0
        cur.append(f)
        cur_size += s
    batches.append(cur)
    sizes = {f: s for f, s in sized}
    print("%d files, %.2f GB, %d batches" % (len(files), sum(sizes.values()) / 1e9, len(batches)))
    if a.dry_run:
        for i, b in enumerate(batches, 1):
            print("  batch %d: %d files, %.0f MB, %s .. %s" % (i, len(b), sum(sizes[f] for f in b) / 1e6, b[0], b[-1]))
        return
    for i, b in enumerate(batches, 1):
        last = i == len(batches)
        print("batch %d/%d: %d files, %.0f MB" % (i, len(batches), len(b), sum(sizes[f] for f in b) / 1e6))
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt", encoding="utf-8", newline="\n") as t:
            t.write("\n".join(b) + "\n")
        try:
            git("add", "-A", "--pathspec-from-file=" + t.name)
        finally:
            os.remove(t.name)
        msg = "%s (%d/%d)%s" % (a.message, i, len(batches), "" if last else " [skip ci]")
        git("commit", "-m", msg, "-m", "%d files, %.0f MB. Last file: %s" % (len(b), sum(sizes[f] for f in b) / 1e6, b[-1]))
        if not a.no_push:
            run_push()
    print("done" + ("" if a.no_push else ": pushed, the release build starts on GitHub"))


if __name__ == "__main__":
    main()
