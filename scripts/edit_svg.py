#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 3E - source-preserving editing of an existing SVG figure.

Applies an edits.json operation list to an existing SVG. Only the
targeted elements are modified; every other element is preserved
(structure, attributes, text). Each operation is recorded in
change_records.json with before/after values and whether it matched;
an operation that matches nothing is an error (exit 1), never silently
dropped.

Supported operations (see templates/edits.json):
  rename-label : {"op":"rename-label","match":"<old text>",
                  "value":"<new text>","reason":"...","evidence":{...}}
  set-fill     : {"op":"set-fill","target":"<element id>","value":"#RRGGBB"}
  set-stroke   : {"op":"set-stroke","target":"<element id>",
                  "value":"#RRGGBB","width":2.0}
  set-marker   : {"op":"set-marker","target":"<path id>",
                  "value":"mk-arrow|mk-open|none"}
  move         : {"op":"move","target":"<element id>","dx":10,"dy":-5}

Usage:
  python edit_svg.py --source /input/figure.svg \
      --edits /app/work/edits.json --outdir /app/work/figure
"""
import argparse
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, write_json

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def qn(tag):
    return "{%s}%s" % (SVG_NS, tag)


def localname(tag):
    return tag.rsplit("}", 1)[-1]


def iter_all(root):
    yield root
    for child in root:
        for el in iter_all(child):
            yield el


def element_text(el):
    return "".join(el.itertext())


def apply_op(root, op, record):
    kind = op.get("op")
    applied = False
    if kind == "rename-label":
        match = op.get("match") or ""
        for el in iter_all(root):
            if localname(el.tag) == "text" \
                    and element_text(el).strip() == match.strip():
                record["before"] = element_text(el)
                el.text = op.get("value") or ""
                for t in el.iter(qn("tspan")):
                    t.text = ""
                record["after"] = op.get("value") or ""
                record["target_id"] = el.get("id")
                applied = True
                break
        if not applied:
            record["error"] = "no <text> element with content '%s'" % match
    elif kind in ("set-fill", "set-stroke"):
        target = op.get("target") or ""
        attr = "fill" if kind == "set-fill" else "stroke"
        shape_tags = ("rect", "ellipse", "circle", "path", "line",
                      "polygon", "polyline")
        for el in iter_all(root):
            if el.get("id") == target:
                if localname(el.tag) == "g":
                    # group target: restyle the shapes inside it
                    hit = 0
                    for sub in iter_all(el):
                        if localname(sub.tag) in shape_tags:
                            record.setdefault("before", sub.get(attr))
                            sub.set(attr, op.get("value") or "")
                            if kind == "set-stroke" \
                                    and op.get("width") is not None:
                                sub.set("stroke-width",
                                        str(op["width"]))
                            hit += 1
                    applied = hit > 0
                    record["after"] = op.get("value")
                    record["descendants_restyled"] = hit
                    if not applied:
                        record["error"] = "group '%s' contains no " \
                                          "restyleable shapes" % target
                else:
                    record["before"] = el.get(attr)
                    el.set(attr, op.get("value") or "")
                    record["after"] = op.get("value")
                    if kind == "set-stroke" \
                            and op.get("width") is not None:
                        record["before_width"] = el.get("stroke-width")
                        el.set("stroke-width", str(op["width"]))
                    applied = True
                break
        if not applied and "error" not in record:
            record["error"] = "no element with id '%s'" % target
    elif kind == "set-marker":
        target = op.get("target") or ""
        val = op.get("value") or "none"
        path = None
        for el in iter_all(root):
            if el.get("id") == target:
                if localname(el.tag) == "path":
                    path = el
                elif localname(el.tag) == "g":
                    for sub in iter_all(el):
                        if localname(sub.tag) == "path":
                            path = sub
                            break
                break
        if path is not None:
            record["before"] = path.get("marker-end")
            if val == "none":
                if "marker-end" in path.attrib:
                    del path.attrib["marker-end"]
                record["after"] = None
            else:
                path.set("marker-end", "url(#%s)" % val)
                record["after"] = "url(#%s)" % val
            applied = True
        else:
            record["error"] = "no <path> at id '%s'" % target
    elif kind == "move":
        target = op.get("target") or ""
        dx, dy = float(op.get("dx") or 0), float(op.get("dy") or 0)
        for el in iter_all(root):
            if el.get("id") == target:
                old = el.get("transform") or ""
                el.set("transform", (old + " translate(%g,%g)"
                                     % (dx, dy)).strip())
                record["before"] = old or None
                record["after"] = el.get("transform")
                applied = True
                break
        if not applied:
            record["error"] = "no element with id '%s'" % target
    else:
        record["error"] = "unknown op '%s'" % kind
    record["applied"] = applied
    return applied


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--edits", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--out-name", default="figure_edited.svg")
    args = ap.parse_args(argv)

    ops = read_json(args.edits, default=None)
    if not isinstance(ops, list):
        eprint("[edit] edits.json must be a JSON list of operations")
        return 2
    try:
        tree = ET.parse(args.source)
    except Exception as exc:
        eprint("[edit] cannot parse source SVG %s: %s" % (args.source,
                                                          exc))
        return 2
    root = tree.getroot()
    n_before = sum(1 for _ in iter_all(root))

    records = []
    n_ok = 0
    for i, op in enumerate(ops):
        rec = {"index": i, "op": op.get("op"), "reason": op.get("reason"),
               "evidence": op.get("evidence"), "ts": now_iso()}
        if apply_op(root, op, rec):
            n_ok += 1
        else:
            eprint("[edit][error] op %d (%s) not applied: %s"
                   % (i, op.get("op"), rec.get("error")))
        records.append(rec)
    n_after = sum(1 for _ in iter_all(root))

    os.makedirs(args.outdir, exist_ok=True)
    out_path = os.path.join(args.outdir, args.out_name)
    tree.write(out_path, encoding="unicode", xml_declaration=True)
    write_json(os.path.join(args.outdir, "change_records.json"), {
        "ts": now_iso(), "source": os.path.abspath(args.source),
        "output": os.path.abspath(out_path),
        "elements_before": n_before, "elements_after": n_after,
        "structure_preserved": n_before == n_after,
        "ops_total": len(ops), "ops_applied": n_ok,
        "records": records})
    eprint("[edit] ops %d/%d applied; elements %d -> %d -> %s"
           % (n_ok, len(ops), n_before, n_after, out_path))
    return 0 if n_ok == len(ops) and n_before == n_after else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
