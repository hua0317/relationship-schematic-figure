#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CJK-aware font resolution + per-glyph coverage check.

Used by export_figure.py (matplotlib fallback renderer) and
check_schematic.py (tofu prevention gate). Requires matplotlib only;
when matplotlib is unavailable the caller degrades honestly.

The default DejaVu Sans has no CJK glyphs, so Chinese labels render as
tofu boxes unless an installed CJK family leads the fallback chain
(matplotlib >= 3.6 falls back per glyph across font.sans-serif).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint

CJK_PREFERENCE = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK TC",
    "Source Han Sans SC", "Source Han Sans CN", "Source Han Sans",
    "WenQuanYi Zen Hei", "WenQuanYi Micro Hei",
    "Microsoft YaHei", "SimHei", "SimSun", "PingFang SC",
    "Arial Unicode MS",
]
LATIN_PREFERENCE = ["Arial", "Helvetica", "Liberation Sans",
                    "DejaVu Sans"]


def matplotlib_available():
    try:
        import matplotlib  # noqa: F401
        return True
    except Exception:
        return False


def available_families():
    import matplotlib.font_manager as fm
    fams = {}
    for f in fm.fontManager.ttflist:
        fams.setdefault(f.name, f.fname)
    return fams


def resolve(cjk=True):
    """Ordered fallback chain of installed fonts; CJK group leads when
    cjk=True so Chinese labels never fall through to a Latin-only font."""
    fams = available_families()
    groups = ([CJK_PREFERENCE, LATIN_PREFERENCE] if cjk
              else [LATIN_PREFERENCE, CJK_PREFERENCE])
    order = []
    for g in groups:
        order += g
    order.append("DejaVu Sans")
    chain, seen = [], set()
    for name in order:
        if name in fams and name not in seen:
            chain.append({"family": name, "path": fams[name]})
            seen.add(name)
    if not chain:
        chain = [{"family": "sans-serif", "path": None}]
    eprint("[fonts] chain: %s" % " > ".join(c["family"] for c in chain))
    return {"family": chain[0]["family"], "path": chain[0]["path"],
            "chain": chain}


def apply_rcparams(cjk=True):
    """CJK-safe rcParams; editable text in SVG, TrueType in PDF."""
    import matplotlib
    info = resolve(cjk=cjk)
    matplotlib.rcParams["font.sans-serif"] = [c["family"]
                                              for c in info["chain"]]
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    return info


def char_covered(font_path, ch):
    if not font_path or not os.path.isfile(font_path):
        return False
    try:
        from matplotlib.ft2font import FT2Font
        return FT2Font(font_path).get_char_index(ord(ch)) != 0
    except Exception:
        return False


def coverage_report(strings, font_paths):
    """{char: count} of non-ASCII characters (Latin-1, Greek, CJK,
    fullwidth) covered by NO font in the chain."""
    paths = [p for p in (font_paths or []) if p]
    missing = {}
    for s in strings:
        for ch in str(s):
            if ord(ch) < 0x00A0:
                continue
            if not any(char_covered(p, ch) for p in paths):
                missing[ch] = missing.get(ch, 0) + 1
    return missing


def check_strings(strings, cjk=True):
    """Return (status, detail): 'unverified' without matplotlib,
    ('ok'|'missing', report) otherwise."""
    if not matplotlib_available():
        return "unverified", "matplotlib unavailable; glyph coverage " \
                             "not checked"
    info = resolve(cjk=cjk)
    missing = coverage_report(strings,
                              [c["path"] for c in info["chain"]])
    if missing:
        return "missing", {"chain": [c["family"] for c in info["chain"]],
                           "uncovered": missing}
    return "ok", {"chain": [c["family"] for c in info["chain"]]}
