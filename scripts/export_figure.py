#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 3b - export the SVG figure to PNG/PDF through a probe chain.

Probe order: cairosvg -> rsvg-convert -> inkscape -> chromium headless ->
matplotlib fallback (simplified re-render from layout.json; clearly
recorded as a fallback preview). Every step's outcome is written to
export_report.json; if the whole chain fails for a format, that failure
is recorded honestly - the SVG is NEVER renamed to fake an export.

Usage:
  python export_figure.py --svg /app/work/figure/figure.svg \
      --outdir /app/work/figure --formats png,pdf [--dpi 300]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, write_json

CHROMIUM_NAMES = ("chromium", "chromium-browser", "google-chrome",
                  "google-chrome-stable", "chrome", "msedge", "edge")

CHROMIUM_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
    "/opt/google/chrome/chrome",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


def which(name):
    return shutil.which(name)


def try_cairosvg(svg, out, fmt, dpi):
    try:
        import cairosvg
    except Exception as exc:
        return None, "cairosvg unavailable: %s" % exc
    try:
        if fmt == "png":
            cairosvg.svg2png(url=svg, write_to=out, dpi=dpi)
        elif fmt == "eps":
            cairosvg.svg2ps(url=svg, write_to=out)
        else:
            cairosvg.svg2pdf(url=svg, write_to=out)
        return "cairosvg", None
    except Exception as exc:
        return None, "cairosvg failed: %s" % exc


def try_tiff(svg, out, fmt, dpi):
    """TIFF via a temporary PNG (normal chain) + Pillow/matplotlib."""
    if fmt != "tiff":
        return None, "not a tiff request"
    tmp = out + ".__tmp.png"
    tool = None
    for fn in (try_cairosvg, try_rsvg, try_inkscape, try_chromium):
        tool, _err = fn(svg, tmp, "png", dpi)
        if tool:
            break
    if not tool:
        layout_path = os.path.join(os.path.dirname(
            os.path.abspath(svg)), "layout.json")
        tool, _err = try_matplotlib(svg, tmp, "png", dpi, layout_path)
    if not tool:
        return None, "no PNG rasterizer available for TIFF stage"
    try:
        from PIL import Image
        img = Image.open(tmp)
        img.save(out, compression="tiff_lzw", dpi=(dpi, dpi))
        return "tiff:%s+pillow" % tool, None
    except Exception as exc:
        try:
            import matplotlib.image as mpimg
            mpimg.imsave(out, mpimg.imread(tmp), dpi=dpi,
                         format="tiff")
            return "tiff:%s+matplotlib" % tool, None
        except Exception as exc2:
            return None, "tiff backends failed: %s / %s" % (exc, exc2)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def try_rsvg(svg, out, fmt, dpi):
    exe = which("rsvg-convert")
    if not exe:
        return None, "rsvg-convert not found"
    if fmt != "png":
        return None, "rsvg-convert pdf unsupported in this chain"
    try:
        r = subprocess.run([exe, "-f", "png", "-d", str(dpi), "-p",
                            str(dpi), "-o", out, svg],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and os.path.isfile(out):
            return "rsvg-convert", None
        return None, "rsvg-convert rc=%d %s" % (
            r.returncode, (r.stderr or b"")[:200])
    except Exception as exc:
        return None, "rsvg-convert failed: %s" % exc


def try_inkscape(svg, out, fmt, dpi):
    exe = which("inkscape")
    if not exe:
        return None, "inkscape not found"
    try:
        if fmt == "png":
            cmd = [exe, svg, "--export-type=png",
                   "--export-filename=%s" % out, "--export-dpi=%d" % dpi]
        elif fmt == "eps":
            cmd = [exe, svg, "--export-type=eps",
                   "--export-filename=%s" % out]
        else:
            cmd = [exe, svg, "--export-type=pdf",
                   "--export-filename=%s" % out]
        r = subprocess.run(cmd, capture_output=True, timeout=180)
        if r.returncode == 0 and os.path.isfile(out):
            return "inkscape", None
        return None, "inkscape rc=%d %s" % (
            r.returncode, (r.stderr or b"")[:200])
    except Exception as exc:
        return None, "inkscape failed: %s" % exc


def try_chromium(svg, out, fmt, dpi):
    exe = None
    for name in CHROMIUM_NAMES:
        exe = which(name)
        if exe:
            break
    if not exe:
        for p in CHROMIUM_PATHS:
            if os.path.isfile(p):
                exe = p
                break
    if not exe:
        return None, "no chromium-family browser found"
    profile = tempfile.mkdtemp(prefix="figexport_chrome_")
    try:
        url = "file://" + os.path.abspath(svg).replace(os.sep, "/")
        # --user-data-dir: headless refuses to start when the default
        # profile is held by a running interactive browser instance
        base_flags = [exe, "--headless", "--disable-gpu",
                      "--user-data-dir=%s" % profile,
                      "--no-first-run", "--disable-extensions"]
        if fmt == "png":
            cmd = base_flags + [
                "--screenshot=%s" % os.path.abspath(out),
                "--window-size=1400,1000",
                "--force-device-scale-factor=%d" % max(1, dpi // 96),
                "--default-background-color=FFFFFFFF", url]
        else:
            cmd = base_flags + [
                "--print-to-pdf=%s" % os.path.abspath(out),
                "--no-pdf-header-footer", url]
        r = subprocess.run(cmd, capture_output=True, timeout=180)
        if r.returncode == 0 and os.path.isfile(out) \
                and os.path.getsize(out) > 0:
            return "chromium(%s)" % os.path.basename(exe), None
        return None, "chromium rc=%d %s" % (
            r.returncode, (r.stderr or b"")[:200])
    except Exception as exc:
        return None, "chromium failed: %s" % exc
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def try_matplotlib(svg, out, fmt, dpi, layout_path):
    """Last-resort fallback: simplified re-render from layout.json."""
    if not os.path.isfile(layout_path):
        return None, "layout.json missing; matplotlib fallback needs it"
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import (Ellipse, FancyBboxPatch,
                                        Rectangle)
        import fonts as _fonts
        _fonts.apply_rcparams(cjk=True)
    except Exception as exc:
        return None, "matplotlib unavailable: %s" % exc
    lay = read_json(layout_path, default=None)
    if not lay:
        return None, "layout.json unreadable"
    try:
        cv = lay["canvas"]
        W = cv["width"]
        H = cv.get("height_with_legend") or cv["height"]
        fig, ax = plt.subplots(figsize=(W / 100.0, H / 100.0), dpi=100)
        ax.set_xlim(0, W)
        ax.set_ylim(H, 0)
        ax.axis("off")
        for b in (lay.get("group_boxes") or []):
            ax.add_patch(Rectangle(
                (b["x0"], b["y0"]), b["x1"] - b["x0"],
                b["y1"] - b["y0"], facecolor="#F4F6F8", alpha=0.55,
                edgecolor="#9AA7B4", lw=1))
            ax.text(b["x0"] + 10, b["y0"] + 16, b.get("label", ""),
                    fontsize=9, color="#5B6B7A")
        for eid, e in lay["edges"].items():
            ns = lay["nodes"][e["source"]]
            nt = lay["nodes"][e["target"]]
            ls = "--" if e["dash"] else "-"
            ax.annotate("", xy=(e["p1"][0], e["p1"][1]),
                        xytext=(e["p0"][0], e["p0"][1]),
                        arrowprops=dict(arrowstyle="->", color="#333333",
                                        lw=e["width"], linestyle=ls))
            if e.get("label"):
                lx, ly = e["p1"][0], e["p1"][1]
                if e.get("ctrl"):
                    lx = 0.25 * e["p0"][0] + 0.5 * e["ctrl"][0] \
                        + 0.25 * e["p1"][0]
                    ly = 0.25 * e["p0"][1] + 0.5 * e["ctrl"][1] \
                        + 0.25 * e["p1"][1]
                elif e.get("waypoints"):
                    w = e["waypoints"]
                    lx = (w[1][0] + w[2][0]) / 2
                    ly = w[1][1] - 8
                ax.text(lx, ly, e["label"], fontsize=8, ha="center",
                        color="#444444")
        for nid, n in lay["nodes"].items():
            if n["shape"] == "ellipse":
                ax.add_patch(Ellipse((n["x"], n["y"]), n["w"],
                                     n["h"] + 8, facecolor=n["fill"],
                                     edgecolor="#333333", lw=1.4))
            else:
                ax.add_patch(FancyBboxPatch(
                    (n["x"] - n["w"] / 2, n["y"] - n["h"] / 2),
                    n["w"], n["h"],
                    boxstyle="round,pad=1,rounding_size=6",
                    facecolor=n["fill"], edgecolor="#333333", lw=1.4))
            lines = [n["label"]]
            if n.get("sublabel"):
                lines.append(n["sublabel"])
            dv = (n.get("data") or {}).get("value")
            if dv is not None:
                lines.append(("%s %s" % (dv,
                                         n.get("unit") or "")).strip())
            ax.text(n["x"], n["y"], "\n".join(lines), ha="center",
                    va="center", fontsize=9)
        if cv["title"]:
            ax.text(W / 2, 24, cv["title"], ha="center", fontsize=13,
                    weight="bold")
        if fmt == "png":
            fig.savefig(out, dpi=dpi, facecolor="white",
                        bbox_inches="tight")
        elif fmt == "tiff":
            fig.savefig(out, dpi=dpi, facecolor="white",
                        bbox_inches="tight", format="tiff")
        elif fmt in ("eps", "ps"):
            # journals usually require embedded scalable fonts:
            # ps.fonttype=42 embeds TrueType instead of bitmap Type 3
            plt.rcParams["ps.fonttype"] = 42
            fig.savefig(out, facecolor="white", bbox_inches="tight",
                        format=fmt)
        else:
            fig.savefig(out, facecolor="white", bbox_inches="tight")
        plt.close(fig)
        return "matplotlib-fallback", None
    except Exception as exc:
        return None, "matplotlib fallback failed: %s" % exc


def export(svg, outdir, formats, dpi):
    layout_path = os.path.join(os.path.dirname(os.path.abspath(svg)),
                               "layout.json")
    base = os.path.splitext(os.path.basename(svg))[0]
    report = {"ts": now_iso(), "svg": os.path.abspath(svg),
              "requested_formats": formats, "dpi": dpi, "exports": {}}
    for fmt in formats:
        out = os.path.join(outdir, "%s.%s" % (base, fmt))
        # the SVG IS the editable source: never delete or overwrite it
        if os.path.abspath(out) == os.path.abspath(svg):
            report["exports"][fmt] = {
                "success": True, "tool": "source-is-svg",
                "path": out, "size_bytes": os.path.getsize(out),
                "note": "vector source kept as the SVG deliverable; "
                        "no conversion needed", "attempts": []}
            eprint("[export] %s: OK (source-is-svg)" % fmt)
            continue
        # never let a stale artifact from a previous run pass as fresh
        if os.path.exists(out):
            os.remove(out)
        attempts = []
        tool = None
        if fmt == "tiff":
            chain = (try_tiff,)
        elif fmt == "eps":
            chain = (try_cairosvg, try_inkscape)
        elif fmt == "svg":
            try:
                import shutil
                shutil.copyfile(svg, out)
                tool, err = "copy", None
            except Exception as exc:
                tool, err = None, str(exc)
            attempts.append({"tool": "copy", "ok": bool(tool),
                             "error": err})
        else:
            chain = (try_cairosvg, try_rsvg, try_inkscape, try_chromium)
        if fmt not in ("svg",):
            for fn in chain:
                tool, err = fn(svg, out, fmt, dpi)
                attempts.append({"tool": fn.__name__.replace("try_", ""),
                                 "ok": bool(tool), "error": err})
                if tool:
                    break
        if not tool and fmt in ("png", "pdf", "eps", "tiff"):
            tool, err = try_matplotlib(svg, out, fmt, dpi, layout_path)
            attempts.append({"tool": "matplotlib-fallback",
                             "ok": bool(tool), "error": err})
        ok = bool(tool) and os.path.isfile(out) \
            and os.path.getsize(out) > 0
        entry = {"success": ok, "tool": tool, "path": out if ok else None,
                 "attempts": attempts}
        if ok:
            entry["size_bytes"] = os.path.getsize(out)
            if fmt in ("png", "tiff"):
                entry["dpi"] = dpi
            if fmt == "png":
                import pixels as _pixels
                entry["pixel_inspection"] = _pixels.inspect_png(out)
                eprint("[export] png pixels: %sx%s nonwhite=%s blank=%s"
                       % (entry["pixel_inspection"].get("width"),
                          entry["pixel_inspection"].get("height"),
                          entry["pixel_inspection"]
                          .get("nonwhite_fraction"),
                          entry["pixel_inspection"].get("blank")))
        report["exports"][fmt] = entry
        eprint("[export] %s: %s (%s)" % (fmt, "OK" if ok else "FAILED",
                                         tool or "all tools failed"))
    write_json(os.path.join(outdir, "export_report.json"), report)
    return report


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--formats", default="png,pdf")
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args(argv)
    if not os.path.isfile(args.svg):
        eprint("[export] svg not found: %s" % args.svg)
        return 2
    os.makedirs(args.outdir, exist_ok=True)
    formats = [f.strip() for f in args.formats.split(",") if f.strip()]
    report = export(args.svg, args.outdir, formats, args.dpi)
    failed = [f for f in formats
              if not report["exports"].get(f, {}).get("success")]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
