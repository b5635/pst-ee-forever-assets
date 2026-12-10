# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared pack table for the asset repo tools."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS_DIR = os.path.join(ROOT, "packs")
MANIFEST_DIR = os.path.join(ROOT, "manifests")
DIST_DIR = os.path.join(ROOT, "dist")

# pack name -> words that identify its zip by file name (lowercase, spaces and dashes ignored)
PACKS = {
    "lighting": ["lighting"],
    "hd-areas": ["hdareas"],
    "hd-creatures": ["hdcreatures"],
    "hd-effects": ["hdeffects"],
    "hd-portraits": ["hdportraits"],
}


def guess_pack(zip_name):
    key = "".join(c for c in os.path.basename(zip_name).lower() if c.isalnum())
    for pack, words in PACKS.items():
        if all(w in key for w in words):
            return pack
    return None


def out_name(pack):
    return "pst_forever-%s.zip" % pack
