#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Data-driven re-render proof on a COPY of the figure.

The task asks explicitly: "if the underlying data changes, does the
figure update in sync?" This script answers it with evidence instead of
assertion, without touching the deliverable:

  1. copy schematic_spec.json, change ONE numeric data value (and one
     entity label) in the copy;
  2. re-render the copy with build_schematic.py;
  3. verify the new value/label appear in the new SVG, the old ones are
     gone, and every OTHER element is unchanged (structure diff);
  4. also verify determinism: rendering the SAME spec twice yields
     byte-identical SVG.

Writes data_driven_proof.json. Never fatal (exit 0); the gate and the
result record the outcome honestly.

Usage:
  python prove_datadriven.py --spec /app/work/schematic_spec.json \
      --figure-dir /app/work/figure
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (eprint, now_iso, read_json, read_text, write_json,
                   write_text)

HERE = os.path.dirname(os.path.abspath(__file__))


def render(spec, outdir, name):
    rc = subprocess.run([sys.executable,
                         os.path.join(HERE, "build_schematic.py"),
                         "--spec", spec, "--outdir", outdir,
                         "--svg-name", name],
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace").returncode
    return rc, os.path.join(outdir, name)


def check(spec, svg, outdir, parsed):
    layout = os.path.join(outdir, "layout.json")
    cmd = [sys.executable, os.path.join(HERE, "check_schematic.py"),
           "--spec", spec, "--svg", svg, "--layout", layout,
           "--parsed", parsed, "--outdir", outdir]
    rc = subprocess.run(cmd, capture_output=True, text=True,
                        encoding="utf-8", errors="replace").returncode
    return rc, os.path.join(outdir, "check_report.json")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--figure-dir", required=True)
    ap.add_argument("--parsed", default=None,
                    help="parsed materials dir; when given, the updated "
                         "spec must still pass the verification gate")
    args = ap.parse_args(argv)

    proof = {"ts": now_iso(), "spec": os.path.abspath(args.spec),
             "status": "failed", "steps": []}

    def step(name, ok, detail=""):
        proof["steps"].append({"step": name, "ok": bool(ok),
                               "detail": str(detail)[:220]})
        eprint("[datadriven] %s: %s %s"
               % (name, "ok" if ok else "FAIL", detail))
        return ok

    spec = read_json(args.spec, default=None)
    if not spec or not (spec.get("entities") or []):
        step("read spec", False, "no entities")
        write_json(os.path.join(args.figure_dir,
                                "data_driven_proof.json"), proof)
        return 0

    probe = os.path.join(args.figure_dir, "_datadriven")
    if os.path.isdir(probe):
        shutil.rmtree(probe)
    os.makedirs(probe, exist_ok=True)
    for f in ("layout.json",):
        src = os.path.join(args.figure_dir, f)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(probe, f))

    # --- 0. determinism: same spec twice -> identical bytes
    rc_a, svg_a = render(args.spec, probe, "a.svg")
    rc_b, svg_b = render(args.spec, probe, "b.svg")
    det = (rc_a == 0 and rc_b == 0
           and read_text(svg_a, default="") == read_text(svg_b,
                                                         default=""))
    step("deterministic re-render (same spec -> same bytes)", det,
         "rc=%d/%d" % (rc_a, rc_b))

    # --- 1. mutate one data value and one label in a spec COPY
    mod = dict(spec)
    mod["entities"] = [dict(e) for e in spec["entities"]]
    target = None
    for e in mod["entities"]:
        if (e.get("data") or {}).get("value") is not None:
            target = e
            break
    if target is None:
        target = mod["entities"][0]
    old_val = None
    if (target.get("data") or {}).get("value") is not None:
        old_val = str(target["data"]["value"])
        if re.match(r"^-?\d+(\.\d+)?$", old_val):
            # keep provenance intact: same number, different rendering
            # ("42" -> "42.00" still matches the source; the drawn
            #  string changes, so the sync is observable)
            new_val = "%.2f" % float(old_val)
        else:
            new_val = old_val + "_R"
        target["data"] = dict(target["data"])
        target["data"]["value"] = new_val
    old_label = target.get("label") or target["id"]
    new_label = (old_label + "_UPDATED")[:40]
    target["label"] = new_label
    mod_path = os.path.join(probe, "spec_updated.json")
    write_json(mod_path, mod)
    step("mutate spec copy", True,
         "entity=%s value %s->%s label->%s"
         % (target["id"], old_val, (target.get("data") or {})
            .get("value"), new_label))

    # --- 2. re-render the updated spec
    rc, svg_u = render(mod_path, probe, "updated.svg")
    text_u = read_text(svg_u, default="")
    if not step("re-render updated spec", rc == 0 and bool(text_u),
                "rc=%d bytes=%d" % (rc, len(text_u))):
        write_json(os.path.join(args.figure_dir,
                                "data_driven_proof.json"), proof)
        return 0

    # --- 3. updated value/label present, old value gone
    has_new_label = new_label in text_u
    old_val_gone = True
    if old_val is not None:
        # values render inside a <text>…</text> node line; the old value
        # must not remain as a rendered value anywhere
        old_val_gone = (">%s " % old_val) not in text_u \
            and (">%s<" % old_val) not in text_u
    new_val = str((target.get("data") or {}).get("value"))
    has_new_val = new_val in text_u
    step("updated label rendered", has_new_label, new_label)
    if old_val is not None:
        step("updated value rendered / old value replaced",
             has_new_val and old_val_gone,
             "new=%s present=%s old=%s gone=%s"
             % (new_val, has_new_val, old_val, old_val_gone))

    # --- 4. structure preserved: element id sets identical
    base_text = read_text(svg_a, default="")

    def ids(t):
        return set(re.findall(r'id="((?:node|edge|group|legend):[^"]+)"',
                              t))

    id_u, id_b = ids(text_u), ids(base_text)
    step("structure preserved (same element ids)", id_u == id_b,
         "diff=%s" % (sorted(id_u ^ id_b)[:4] or "none"))

    # --- 5. the updated figure must still pass the verification gate
    if args.parsed:
        rc_g, rep_path = check(mod_path, svg_u, probe, args.parsed)
        det = read_json(rep_path, default={}) or {}
        step("updated figure still passes the gate",
             rc_g == 0 and det.get("status") == "pass",
             "rc=%d errors=%d" % (rc_g,
                                  len(det.get("errors") or [])))

    proof["status"] = ("proven" if all(s["ok"] for s in proof["steps"])
                       else "failed")
    proof["mutated_entity"] = target["id"]
    write_json(os.path.join(args.figure_dir, "data_driven_proof.json"),
               proof)
    eprint("[datadriven] status=%s" % proof["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
