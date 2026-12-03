#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Edit round-trip proof on a COPY of the figure.

The task judges "can someone open the source, change one label and
re-export". This script proves it at runtime without touching the
deliverable: copy figure.svg, rename-label one node to a probe string
through edit_svg.py, confirm the text actually changed, re-export a PNG
through the normal export chain, pixel-check it, and write
editability_proof.json. Never fatal: a failed proof is recorded with
status and reason (exit 0) so the gate/pipeline decides how to weigh it.

Usage:
  python prove_editability.py --svg /app/work/figure/figure.svg \
      --spec /app/work/schematic_spec.json --outdir /app/work/figure
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, read_text, write_json

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args(argv)

    proof = {"ts": now_iso(), "svg": os.path.abspath(args.svg),
             "status": "failed", "steps": []}

    def step(name, ok, detail=""):
        proof["steps"].append({"step": name, "ok": bool(ok),
                               "detail": str(detail)[:200]})
        eprint("[editproof] %s: %s %s"
               % (name, "ok" if ok else "FAIL", detail))
        return ok

    spec = read_json(args.spec, default=None)
    if not spec or not (spec.get("entities") or []):
        step("read spec", False, "no entities")
        write_json(os.path.join(args.outdir, "editability_proof.json"),
                   proof)
        return 0
    ent = spec["entities"][0]
    probe_dir = os.path.join(args.outdir, "_editproof")
    os.makedirs(probe_dir, exist_ok=True)
    copy_svg = os.path.join(probe_dir, "figure_copy.svg")
    shutil.copyfile(args.svg, copy_svg)
    # layout.json lets the matplotlib export fallback work in the probe dir
    lay = os.path.join(os.path.dirname(os.path.abspath(args.svg)),
                       "layout.json")
    if os.path.isfile(lay):
        shutil.copyfile(lay, os.path.join(probe_dir, "layout.json"))
    step("copy source", True, copy_svg)

    old = ent.get("label") or ent["id"]
    new = (old + "_EDITED")[:24]
    edits = os.path.join(probe_dir, "edits.json")
    write_json(edits, [{"op": "rename-label", "match": old,
                        "value": new,
                        "reason": "editability round-trip proof"}])
    edited = os.path.join(probe_dir, "figure_copy_edited.svg")
    rc = subprocess.run([sys.executable,
                         os.path.join(HERE, "edit_svg.py"),
                         "--source", copy_svg, "--edits", edits,
                         "--outdir", probe_dir,
                         "--out-name", "figure_copy_edited.svg"],
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace").returncode
    if not step("edit_svg rename-label", rc == 0 and os.path.isfile(edited),
                "rc=%d" % rc):
        write_json(os.path.join(args.outdir, "editability_proof.json"),
                   proof)
        return 0

    text = read_text(edited, default="")
    step("label actually changed", new in text and old != new,
         "probe label present: %s" % (new in text))

    rc = subprocess.run([sys.executable,
                         os.path.join(HERE, "export_figure.py"),
                         "--svg", edited, "--outdir", probe_dir,
                         "--formats", "png"],
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace").returncode
    rep = read_json(os.path.join(probe_dir, "export_report.json"),
                    default={}) or {}
    png = (rep.get("exports") or {}).get("png") or {}
    pix = png.get("pixel_inspection") or {}
    ok = (rc == 0 and png.get("success")
          and pix.get("blank") is False)
    step("re-export png + pixel check", ok,
         "tool=%s nonwhite=%s" % (png.get("tool"),
                                  pix.get("nonwhite_fraction")))
    proof["status"] = "proven" if all(
        s["ok"] for s in proof["steps"]) else "failed"
    proof["tool"] = png.get("tool")
    write_json(os.path.join(args.outdir, "editability_proof.json"),
               proof)
    eprint("[editproof] status=%s" % proof["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
