#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 5a - build content_map.json and the provenance/change record.

Produces the element -> source mapping the output contract asks for
(content_map) plus a change/provenance record. In generate mode the
record states the figure was deterministically generated from the spec
(no manual edits); in edit mode it references the edit_svg
change_records.json instead.

Usage:
  python build_content_map.py --spec /app/work/schematic_spec.json \
      --figure-dir /app/work/figure --out /app/work/content_map.json \
      [--export-report /app/work/figure/export_report.json] \
      [--check-report /app/work/check/check_report.json] \
      [--edit-records /app/work/figure/change_records.json] \
      [--change-records-out /app/work/figure/change_records.json]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, write_json


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--figure-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--export-report", default=None)
    ap.add_argument("--check-report", default=None)
    ap.add_argument("--edit-records", default=None)
    ap.add_argument("--change-records-out", default=None)
    ap.add_argument("--parsed", default=None,
                    help="parsed dir with materials.json for source "
                         "version hashes")
    args = ap.parse_args(argv)

    spec = read_json(args.spec, default=None)
    if spec is None:
        eprint("[cmap] cannot read spec")
        return 2
    elements = []
    for e in spec.get("entities") or []:
        ev = e.get("evidence") or {}
        elements.append({
            "figure_id": "node:%s" % e.get("id"),
            "kind": "entity", "label": e.get("label"),
            "type": e.get("type"), "group": e.get("group"),
            "sublabel": e.get("sublabel"), "unit": e.get("unit"),
            "data": e.get("data"),
            "source_file": ev.get("source_file"),
            "locator": ev.get("locator"),
            "quote": (ev.get("quote") or "")[:200],
            "evidence_status": e.get("evidence_status", "material"),
        })
    for it in spec.get("relations") or spec.get("interactions") or []:
        ev = it.get("evidence") or {}
        elements.append({
            "figure_id": "edge:%s" % it.get("id"),
            "kind": "relation", "type": it.get("type"),
            "source": it.get("source"), "target": it.get("target"),
            "label": it.get("label"), "strength": it.get("strength"),
            "feedback": bool(it.get("feedback")),
            "source_file": ev.get("source_file"),
            "locator": ev.get("locator"),
            "quote": (ev.get("quote") or "")[:200],
            "evidence_status": it.get("evidence_status", "material"),
        })
    exports = None
    if args.export_report:
        er = read_json(args.export_report, default=None)
        if er:
            exports = {fmt: {"success": v.get("success"),
                             "tool": v.get("tool"),
                             "size_bytes": v.get("size_bytes"),
                             "dpi": v.get("dpi"),
                             "pixel_inspection":
                                 v.get("pixel_inspection")}
                       for fmt, v in (er.get("exports") or {}).items()}
    checks = None
    if args.check_report:
        cr = read_json(args.check_report, default=None)
        if cr:
            checks = {"status": cr.get("status"),
                      "n_errors": len(cr.get("errors") or []),
                      "n_warnings": len(cr.get("warnings") or []),
                      "stats": cr.get("stats")}
    src_versions = {}
    if args.parsed:
        mats = read_json(os.path.join(args.parsed, "materials.json"),
                         default=[]) or []
        for m in mats:
            if m.get("sha256"):
                src_versions[os.path.basename(m.get("path") or "")] = \
                    {"sha256": m["sha256"],
                     "size_bytes": m.get("size_bytes"),
                     "role": m.get("role")}
    cmap = {
        "ts": now_iso(),
        "spec_version": {"file": os.path.abspath(args.spec),
                         "frozen_by": "spec_resolved.json"},
        "source_versions": src_versions,
        "elements": elements,
        "encoding": spec.get("encoding"),
        "exports": exports,
        "compliance_checks": checks,
        "edit_records": os.path.abspath(args.edit_records)
                        if args.edit_records else None,
    }
    write_json(args.out, cmap)

    if args.change_records_out and not args.edit_records:
        rec = {
            "ts": now_iso(), "mode": "generate",
            "structure_preserved": True,
            "note": "figure deterministically generated from "
                    "schematic_spec.json by build_schematic.py; no manual "
                    "edits; re-render from the same spec reproduces the "
                    "same structure",
            "ops_total": 0, "ops_applied": 0, "records": [],
        }
        write_json(args.change_records_out, rec)
    eprint("[cmap] elements=%d -> %s"
           % (len(elements), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
