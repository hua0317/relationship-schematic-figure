#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command pipeline: build -> export -> check -> content_map.

Reduces orchestration to a single call so the agent spends its budget on
reading the source and authoring the spec, not on wiring stages. Each
stage's outcome is printed compactly and recorded in pipeline_report.json;
the exit code equals the verification gate result (0 pass, 1 gate errors,
2 infrastructure failure), so the agent knows exactly where it stands.

Usage (generate mode):
  python run_pipeline.py --spec /app/work/schematic_spec.json \
      --parsed /app/work/parsed --figure-dir /app/work/figure \
      --check-dir /app/work/check [--formats png,pdf] [--dpi 300]

Usage (edit mode A, after edits):
  python run_pipeline.py --spec /app/work/schematic_spec.json \
      --parsed /app/work/parsed --figure-dir /app/work/figure \
      --check-dir /app/work/check --no-build \
      --svg /app/work/figure/figure_edited.svg \
      --change-records /app/work/figure/change_records.json
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, write_json

HERE = os.path.dirname(os.path.abspath(__file__))


def stage(name, cmd, report):
    r = subprocess.run([sys.executable] + cmd,
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    tail = "\n".join((r.stderr or "").strip().splitlines()[-3:])
    report["stages"].append({"stage": name, "cmd": " ".join(cmd),
                             "rc": r.returncode, "tail": tail})
    eprint("[pipeline] %s rc=%d %s"
           % (name, r.returncode, tail.splitlines()[-1] if tail else ""))
    return r.returncode


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--figure-dir", required=True)
    ap.add_argument("--check-dir", required=True)
    ap.add_argument("--formats", default="png,pdf")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--no-build", action="store_true",
                    help="skip build (edit mode: SVG already edited)")
    ap.add_argument("--svg", default=None,
                    help="SVG to check/export (default: figure-dir/"
                         "figure.svg)")
    ap.add_argument("--svg-level", default="full",
                    choices=["full", "basic"])
    ap.add_argument("--change-records", default=None)
    args = ap.parse_args(argv)

    report = {"ts": now_iso(), "spec": os.path.abspath(args.spec),
              "stages": []}
    svg = args.svg or os.path.join(args.figure_dir, "figure.svg")
    layout = os.path.join(args.figure_dir, "layout.json")
    export_report = os.path.join(args.figure_dir, "export_report.json")
    content_map = os.path.join(os.path.dirname(args.figure_dir.rstrip(
        os.sep)), "content_map.json")

    if not args.no_build:
        rc = stage("build", [os.path.join(HERE, "build_schematic.py"),
                             "--spec", args.spec,
                             "--outdir", args.figure_dir], report)
        if rc != 0:
            write_json(os.path.join(args.check_dir,
                                    "pipeline_report.json"), report)
            return 2

    rc = stage("export", [os.path.join(HERE, "export_figure.py"),
                          "--svg", svg, "--outdir", args.figure_dir,
                          "--formats", args.formats,
                          "--dpi", str(args.dpi)], report)
    export_rc = rc  # export failures are also caught by the gate

    check_cmd = [os.path.join(HERE, "check_schematic.py"),
                 "--spec", args.spec, "--svg", svg,
                 "--parsed", args.parsed,
                 "--export-report", export_report,
                 "--outdir", args.check_dir,
                 "--svg-level", args.svg_level]
    if os.path.isfile(layout) and args.svg_level == "full":
        check_cmd += ["--layout", layout]
    if args.change_records:
        check_cmd += ["--change-records", args.change_records]
    gate = stage("check", check_cmd, report)

    if gate == 0:
        cmap_cmd = [os.path.join(HERE, "build_content_map.py"),
                    "--spec", args.spec, "--figure-dir", args.figure_dir,
                    "--out", content_map,
                    "--export-report", export_report,
                    "--parsed", args.parsed,
                    "--check-report", os.path.join(
                        args.check_dir, "check_report.json")]
        if args.change_records:
            cmap_cmd += ["--edit-records", args.change_records]
        else:
            cmap_cmd += ["--change-records-out", os.path.join(
                args.figure_dir, "change_records.json")]
        stage("content_map", cmap_cmd, report)

        # editability round-trip proof on a copy (generate mode only;
        # never fatal - result recorded in editability_proof.json)
        if not args.change_records:
            stage("editability_proof",
                  [os.path.join(HERE, "prove_editability.py"),
                   "--svg", svg, "--spec", args.spec,
                   "--outdir", args.figure_dir], report)
            # data-driven re-render proof (task: "改动数据后图能否同步
            # 更新") - also never fatal, recorded honestly
            stage("datadriven_proof",
                  [os.path.join(HERE, "prove_datadriven.py"),
                   "--spec", args.spec,
                   "--figure-dir", args.figure_dir,
                   "--parsed", args.parsed], report)

    report["gate_rc"] = gate
    report["export_rc"] = export_rc
    report["content_map"] = content_map if gate == 0 else None
    write_json(os.path.join(args.check_dir, "pipeline_report.json"),
               report)
    summary = read_json(os.path.join(args.check_dir, "check_report.json"),
                        default={}) or {}
    eprint("[pipeline] done: gate=%s errors=%d warnings=%d"
           % ("pass" if gate == 0 else "FAIL(%d)" % gate,
              len(summary.get("errors") or []),
              len(summary.get("warnings") or [])))
    return gate if gate != 0 else (0 if export_rc == 0 else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
