#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pixel inspection of exported PNG figures (execution-contract requires
"inspect pixels" after export).

Reports: width/height, non-white pixel fraction, distinct color count,
and a blank verdict. Backend order: Pillow -> matplotlib.image ->
pure-stdlib PNG reader (8-bit RGB/RGBA/palette/grayscale, non-interlaced).
Missing backends are recorded, never hidden.
"""
import io
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint


def _stats_from_pixels(width, height, px_iter, max_colors=4096):
    total = width * height
    nonwhite = 0
    colors = set()
    for r, g, b in px_iter:
        if not (r > 242 and g > 242 and b > 242):
            nonwhite += 1
        if len(colors) < max_colors:
            colors.add((r, g, b))
    frac = (nonwhite / total) if total else 0.0
    return {"nonwhite_fraction": round(frac, 5),
            "distinct_colors_sampled": len(colors),
            "blank": frac < 0.001}


def _inspect_pil(path):
    from PIL import Image
    img = Image.open(path).convert("RGB")
    w, h = img.size
    small = img.resize((min(w, 800), max(1, int(h * min(w, 800) / w))))
    px = list(small.getdata())
    st = _stats_from_pixels(small.size[0], small.size[1], iter(px))
    st["width"], st["height"] = w, h
    return st


def _inspect_mpl(path):
    import matplotlib.image as mpimg
    arr = mpimg.imread(path)
    h, w = arr.shape[0], arr.shape[1]
    if arr.dtype != "uint8":
        arr = (arr * 255).astype("uint8")
    rgb = arr[:, :, :3].reshape(-1, 3)
    step = max(1, len(rgb) // 200000)
    px = [tuple(int(v) for v in rgb[i]) for i in range(0, len(rgb), step)]
    st = _stats_from_pixels(len(px), 1, iter(px))
    st["width"], st["height"] = w, h
    return st


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _inspect_stdlib(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos = 8
    width = height = bitd = colt = None
    idat = []
    palette = []
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR":
            (width, height, bitd, colt, _comp, _filt, inter) = \
                struct.unpack(">IIBBBBB", chunk)
            if inter:
                raise ValueError("interlaced PNG unsupported")
        elif ctype == b"PLTE":
            palette = [tuple(chunk[i:i + 3]) for i in
                       range(0, len(chunk), 3)]
        elif ctype == b"IDAT":
            idat.append(chunk)
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if bitd != 8:
        raise ValueError("only 8-bit PNG supported (bitd=%s)" % bitd)
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colt)
    if channels is None:
        raise ValueError("unsupported color type %s" % colt)
    raw = zlib.decompress(b"".join(idat))
    stride = width * channels
    prev = bytearray(stride)
    px = []
    off = 0
    for _y in range(height):
        ftype = raw[off]
        off += 1
        line = bytearray(raw[off:off + stride])
        off += stride
        for i in range(stride):
            a = line[i - channels] if i >= channels else 0
            b = prev[i]
            c = prev[i - channels] if i >= channels else 0
            if ftype == 1:
                line[i] = (line[i] + a) & 0xFF
            elif ftype == 2:
                line[i] = (line[i] + b) & 0xFF
            elif ftype == 3:
                line[i] = (line[i] + (a + b) // 2) & 0xFF
            elif ftype == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 0xFF
        prev = line
        for x in range(0, stride, channels):
            if colt == 2:
                px.append((line[x], line[x + 1], line[x + 2]))
            elif colt == 6:
                px.append((line[x], line[x + 1], line[x + 2]))
            elif colt == 3:
                idx = line[x]
                px.append(palette[idx] if idx < len(palette)
                          else (255, 255, 255))
            else:
                v = line[x]
                px.append((v, v, v))
    st = _stats_from_pixels(width, height, iter(px))
    st["width"], st["height"] = width, height
    return st


def inspect_png(path):
    """Return pixel-inspection dict; 'backend' records what was used."""
    if not (path and os.path.isfile(path)):
        return {"error": "file missing: %s" % path, "blank": None}
    for name, fn in (("pillow", _inspect_pil),
                     ("matplotlib.image", _inspect_mpl),
                     ("stdlib-png", _inspect_stdlib)):
        try:
            st = fn(path)
            st["backend"] = name
            return st
        except Exception as exc:
            eprint("[pixels] %s failed on %s: %s" % (name, path, exc))
    return {"error": "all pixel backends failed", "blank": None}
