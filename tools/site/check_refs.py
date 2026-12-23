# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the website's references: every path the gallery manifest names must exist under docs/.

  python -I tools/site/check_refs.py

Exits 1 and prints what is missing otherwise. Run by the Site QA workflow on every push that
touches docs/, and by hand after adding pictures.
"""
import json, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
DOCS = os.path.join(ROOT, "docs")


def main():
    bad = 0
    man = json.load(open(os.path.join(DOCS, "assets", "data", "gallery.json"), encoding="utf-8"))
    for it in man["items"]:
        for key in ("image", "original", "animation", "full_image", "full_original", "huge_image", "huge_original"):
            p = it.get(key)
            if not p:
                continue
            full = os.path.join(DOCS, p.replace("/", os.sep))
            if not os.path.isfile(full):
                print(f"missing: {it['id']}: {key} -> {p}")
                bad += 1
    # every <img src> / background url / link in the pages must exist too
    pat = re.compile(r"""(?:src|href)=["']([^"']+)["']|url\(['"]?([^'")]+)['"]?\)""")
    for f in sorted(os.listdir(DOCS)):
        if not f.endswith(".html"):
            continue
        html = open(os.path.join(DOCS, f), encoding="utf-8").read()
        for m in pat.finditer(html):
            u = m.group(1) or m.group(2)
            if u.startswith(("http", "data:", "#", "mailto:")) or u.endswith(".json") or u.endswith(".js") or u.endswith(".css"):
                continue
            if not os.path.isfile(os.path.join(DOCS, u.replace("/", os.sep))):
                print(f"missing in {f}: {u}")
                bad += 1
    print(f"check_refs: {'FAILED ' + str(bad) if bad else 'ok'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())