# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared pack table for the asset repo tools."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS_DIR = os.path.join(ROOT, "packs")
MANIFEST_DIR = os.path.join(ROOT, "manifests")
DIST_DIR = os.path.join(ROOT, "dist")

# pack name -> words that identify its zip by file name (lowercase, spaces and dashes ignored).
# The Planescape Torment Encounters packs come first: their names hold "hdareas" / "hdcreatures" too.
PACKS = {
    "pst-encounters-hd-areas": ["pstencounters", "hdareas"],
    "pst-encounters-hd-creatures": ["pstencounters", "hdcreatures"],
    "pst-encounters-lighting": ["pstencounters", "lighting"],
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


# Packs of other mods keep their own zip names.
ZIP_NAMES = {
    "pst-encounters-hd-areas": "pst_encounters-hd-areas.zip",
    "pst-encounters-hd-creatures": "pst_encounters-hd-creatures.zip",
    "pst-encounters-lighting": "pst_encounters-lighting.zip",
}


def out_name(pack):
    return ZIP_NAMES.get(pack, "pst_forever-%s.zip" % pack)
