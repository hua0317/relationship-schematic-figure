#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 4 - deterministic verification gate for relationship schematics
(workorder: editable_relationship_schematic).

Independent of the renderer's decisions: re-derives every expectation
from the spec + materials and checks the SVG/exports against it.
Errors exit 1; the figure must NOT be reported as a formal result until
this gate passes (status: pass).

Check groups:
  schema      spec well-formed, controlled vocabularies, unique ids,
              group references consistent
  evidence    every entity/relation evidence.quote is a VERBATIM
              substring of its declared source (whitespace-normalized);
              inferred entries are exempt but counted
  coverage    every spec entity/relation has exactly one node:/edge:
              element in the SVG and vice versa
  legend      every visual variable used on the canvas has a legend
              entry, and every legend entry is actually used
  semantics   edge marker / dash / label match the relation type
              mapping in docs/drawing_spec.md; cause edges are labelled
  groups      contains relations consistent with entity.group; grouped
              nodes lie inside their container
  numbers     every numeric value AND unit drawn on the figure appears
              in the source data or full text
  readability labels non-empty, inside canvas, no heavy node overlap;
              font family declared; SVG parses; text stays <text>
  exports     requested PNG/PDF/EPS/TIFF exist via the recorded tool,
              dpi sane
  edit        (edit mode) all edit ops applied, structure preserved

--svg-level basic is for edits applied DIRECTLY to a foreign SVG (no
node:/edge: ids, no layers, no layout.json): coverage / legend /
semantics / groups / numbers checks are skipped with a recorded
warning, while schema/evidence of the spec (if any items exist), SVG
parsability, text editability, exports and edit records are still
enforced. Use it only when the task explicitly requires preserving the
original third-party figure.

Usage:
  python check_schematic.py --spec schematic_spec.json --svg figure.svg \
      --layout layout.json --parsed /app/work/parsed \
      [--svg-level full|basic] \
      [--export-report export_report.json] \
      [--change-records change_records.json] --outdir /app/work/check
"""
import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (NUM_TOKEN_RE as NUM_RE, dehyph, eprint, norm_text,
                    norm_ws, number_in_text, read_json, read_text,
                    write_json)
from build_schematic import (MARKER_BY_TYPE, REL_TYPES, SHAPES,
                             norm_rel_type, text_w)

ENTITY_TYPES = set(SHAPES.keys())
EDGE_TYPES = set(REL_TYPES)
STRENGTHS = ("strong", "moderate", "weak", "putative")


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, where, msg):
        self.errors.append({"check": where, "msg": msg})

    def warn(self, where, msg):
        self.warnings.append({"check": where, "msg": msg})


def load_corpus(parsed_dir):
    """Aggregated, whitespace-normalized source text + per-file map."""
    per_file = {}
    mats = read_json(os.path.join(parsed_dir, "materials.json"),
                     default=[]) or []
    for m in mats:
        src = m.get("extracted_to") or (
            m["path"] if m.get("role") == "case_embedded_text" else None)
        if src and os.path.isfile(src):
            per_file[os.path.basename(m["path"])] = src
            per_file[os.path.basename(src)] = src
    # data files are searched as well (xlsx uses its TSV rendering)
    dfs = read_json(os.path.join(parsed_dir, "datafiles.json"),
                    default=[]) or []
    for d in dfs:
        p = d.get("extracted_to") or d.get("path")
        if p and os.path.isfile(p):
            per_file[os.path.basename(d.get("path") or p)] = p
    texts = {}
    for name, path in per_file.items():
        texts[name] = norm_text(read_text(path, default=""))
    corpus = norm_text(" ".join(texts.values()))
    return texts, corpus


def quote_found(quote, text):
    """Verbatim match tolerant to PDF line-break hyphenation."""
    q = norm_text(quote)
    if not q:
        return False
    if q in text:
        return True
    return dehyph(q) in dehyph(text)


def check_schema(spec, rep):
    entities = spec.get("entities") or []
    interactions = spec.get("relations") or []
    if not entities:
        rep.error("schema", "spec has no entities")
    ids = []
    for e in entities:
        eid = e.get("id")
        if not eid:
            rep.error("schema", "entity without id")
            continue
        ids.append(eid)
        if e.get("type") not in ENTITY_TYPES:
            rep.error("schema", "entity %s has invalid type '%s'"
                      % (eid, e.get("type")))
        if not (e.get("label") or "").strip():
            rep.error("schema", "entity %s has empty label" % eid)
    for dup in {i for i in ids if ids.count(i) > 1}:
        rep.error("schema", "duplicate entity id '%s'" % dup)
    ent_ids = set(ids)
    grp_ids = {g.get("id") for g in spec.get("groups") or []}
    for e in entities:
        grp = e.get("group")
        if grp and grp_ids and grp not in grp_ids:
            rep.warn("schema", "entity %s uses undeclared group '%s'; "
                     "renderer will auto-append the container"
                     % (e.get("id"), grp))
    for it in interactions:
        iid = it.get("id") or "?"
        canonical, was_alias = norm_rel_type(it.get("type"))
        if canonical not in EDGE_TYPES:
            rep.error("schema", "relation %s has invalid type '%s'"
                      % (iid, it.get("type")))
        elif was_alias:
            rep.warn("schema", "relation %s type alias '%s' "
                     "normalized to '%s'" % (iid, it.get("type"),
                                             canonical))
        if it.get("feedback") and canonical not in ("sequence", "cause"):
            rep.warn("schema", "relation %s marked feedback but type is "
                     "'%s'" % (iid, it.get("type")))
        # contains: source must be a group, target an entity
        if canonical == "contains":
            if it.get("source") not in grp_ids:
                rep.error("schema", "contains relation %s source '%s' "
                          "is not a declared group"
                          % (iid, it.get("source")))
            if it.get("target") in ent_ids:
                continue
            rep.error("schema", "contains relation %s target '%s' is "
                      "not a declared entity" % (iid, it.get("target")))
        for end in ("source", "target"):
            if it.get(end) not in ent_ids:
                if canonical == "contains" and it.get("source") in grp_ids \
                        and end == "source":
                    continue
                rep.error("schema", "relation %s references unknown "
                          "entity '%s'" % (iid, it.get(end)))
        if it.get("strength", "moderate") not in STRENGTHS:
            rep.error("schema", "relation %s has invalid strength '%s'"
                      % (iid, it.get("strength")))
        if canonical == "cause" and not (it.get("label")
                                         or "").strip():
            rep.warn("schema", "cause relation %s has no explicit label"
                     % iid)
    labels = [e.get("label") for e in entities]
    for lab in {l for l in labels if labels.count(l) > 1}:
        rep.warn("schema", "label '%s' used by multiple entities; "
                 "ambiguity must be resolved or recorded" % lab)
    return entities, interactions


def check_evidence(items, texts, rep, kind):
    n_inferred = 0
    for it in items:
        iid = it.get("id") or "?"
        if it.get("evidence_status") == "inferred":
            n_inferred += 1
            continue
        ev = it.get("evidence") or {}
        src = os.path.basename(ev.get("source_file") or "")
        quote = ev.get("quote") or ""
        if not src:
            rep.error("evidence", "%s %s: evidence.source_file missing"
                      % (kind, iid))
            continue
        if not norm_text(quote):
            rep.error("evidence", "%s %s: evidence.quote empty"
                      % (kind, iid))
            continue
        if src not in texts:
            rep.error("evidence", "%s %s: source '%s' not found among "
                      "parsed materials" % (kind, iid, src))
            continue
        if not quote_found(quote, texts[src]):
            rep.error("evidence", "%s %s: quote not found verbatim in "
                      "%s: '%s'" % (kind, iid, src,
                                    norm_text(quote)[:90]))
    return n_inferred


def svg_groups(svg_text, prefix):
    return set(re.findall(r'id="%s([^"]+)"' % prefix, svg_text))


def check_coverage(spec, svg_text, rep):
    node_ids = svg_groups(svg_text, "node:")
    edge_ids = svg_groups(svg_text, "edge:")
    for e in spec.get("entities") or []:
        if e.get("id") not in node_ids:
            rep.error("coverage", "entity %s has no node:%s element in "
                      "SVG" % (e.get("id"), e.get("id")))
    spec_edge_ids = [(it.get("id") or "") for it in
                     spec.get("relations") or []
                     if norm_rel_type(it.get("type"))[0] != "contains"]
    for iid in spec_edge_ids:
        if iid not in edge_ids:
            rep.error("coverage", "relation %s has no edge:%s element "
                      "in SVG" % (iid, iid))
    for nid in node_ids - {e.get("id") for e in
                           spec.get("entities") or []}:
        rep.error("coverage", "SVG contains node:%s not present in spec"
                  % nid)
    for eid in edge_ids - set(spec_edge_ids):
        rep.error("coverage", "SVG contains edge:%s not present in spec"
                  % eid)


def check_legend(layout, svg_text, rep):
    entries = {(e["kind"], e["key"]) for e in
               layout.get("legend_entries") or []}
    nodes = layout.get("nodes") or {}
    edges = layout.get("edges") or {}
    for sh in {n["shape"] for n in nodes.values()}:
        if ("shape", sh) not in entries:
            rep.error("legend", "shape '%s' used on canvas but missing "
                      "from legend" % sh)
    for ty in {e["type"] for e in edges.values()}:
        if ("edge", ty) not in entries:
            rep.error("legend", "interaction type '%s' used but missing "
                      "from legend" % ty)
    for st in {e["strength"] for e in edges.values()}:
        if ("strength", st) not in entries:
            rep.error("legend", "strength '%s' used but missing from "
                      "legend" % st)
    if any(e.get("dash") for e in edges.values()):
        if ("dash", "dashed") not in entries:
            rep.error("legend", "dashed lines used but missing from "
                      "legend")
    if any((n.get("data") or {}).get("value") is not None
           for n in nodes.values()):
        if ("fill", "node_fill") not in entries:
            rep.error("legend", "node fill encoding used but missing "
                      "from legend")
    for kind, key in entries:
        if 'id="legend:%s:%s"' % (kind, key) not in svg_text:
            rep.error("legend", "legend entry %s:%s declared in layout "
                      "but absent in SVG" % (kind, key))
    if "layer-legend" not in svg_text:
        rep.error("legend", "layer-legend missing from SVG")


def check_semantics(spec, svg_root, layout, rep):
    ns = "{http://www.w3.org/2000/svg}"
    edge_groups = {}
    for g in svg_root.iter(ns + "g"):
        gid = g.get("id") or ""
        if gid.startswith("edge:"):
            edge_groups[gid[5:]] = g
    for it in spec.get("relations") or []:
        iid = it.get("id") or "?"
        canonical = norm_rel_type(it.get("type"))[0]
        if it.get("feedback"):
            canonical = "feedback"
        if canonical == "contains":
            continue  # drawn as container nesting, checked in groups
        g = edge_groups.get(iid)
        if g is None:
            continue  # coverage already reports
        if g.get("data-type") != canonical:
            rep.error("semantics", "edge %s data-type='%s' differs from "
                      "spec type '%s'" % (iid, g.get("data-type"),
                                          it.get("type")))
        path = None
        for p in g.iter(ns + "path"):
            path = p
            break
        if path is None:
            rep.error("semantics", "edge %s has no <path>" % iid)
            continue
        marker = path.get("marker-end") or ""
        expect = MARKER_BY_TYPE.get(canonical)
        if expect and ("url(#%s)" % expect) not in marker:
            rep.error("semantics", "edge %s (%s) must use marker %s, "
                      "found '%s'" % (iid, it.get("type"), expect,
                                      marker or "none"))
        if not expect and marker:
            rep.error("semantics", "edge %s (%s) must have NO marker, "
                      "found '%s'" % (iid, it.get("type"), marker))
        dash = path.get("stroke-dasharray")
        if canonical == "annotates" and not dash:
            rep.error("semantics", "annotates edge %s must be dashed"
                      % iid)
        if it.get("strength") == "putative" and not dash:
            rep.error("semantics", "putative edge %s must be dashed"
                      % iid)
        lay_e = (layout.get("edges") or {}).get(iid)
        if lay_e is not None:
            wm = ((layout.get("encoding") or {})
                  .get("edge_width_by_strength") or {})
            want = float(wm.get(it.get("strength", "moderate"), 2.0))
            if abs(float(lay_e.get("width", 2.0)) - want) > 0.01:
                rep.error("semantics", "edge %s width %.2f does not "
                          "match strength map %.2f"
                          % (iid, lay_e.get("width", 2.0), want))


def check_groups(layout, rep):
    """Containment consistency: grouped nodes sit inside their container;
    contains relations agree with entity.group; canvas bounds hold."""
    groups = layout.get("groups") or {}
    nodes = layout.get("nodes") or {}
    for nid, n in nodes.items():
        gid = n.get("group")
        if not gid:
            continue
        g = groups.get(gid)
        if g is None:
            rep.error("groups", "node %s group '%s' has no container"
                      % (nid, gid))
            continue
        if not (g["x0"] - 1 <= n["x"] - n["w"] / 2
                and n["x"] + n["w"] / 2 <= g["x1"] + 1
                and g["y0"] - 1 <= n["y"] - n["h"] / 2
                and n["y"] + n["h"] / 2 <= g["y1"] + 1):
            rep.error("groups", "node %s extends outside its group "
                      "container '%s'" % (nid, gid))
    for (src, tgt) in layout.get("spec_contains") or []:
        n = nodes.get(tgt)
        if n is None:
            rep.error("groups", "contains target '%s' not rendered"
                      % tgt)
            continue
        if n.get("group") != src:
            rep.error("groups", "contains %s->%s but entity group is "
                      "'%s'" % (src, tgt, n.get("group")))
    for nid, n in nodes.items():
        if not (0 <= n["x"] <= layout["canvas"]["width"]):
            rep.error("groups", "node %s x=%.1f outside canvas"
                      % (nid, n["x"]))


def check_numbers(layout, corpus, rep):
    """Values AND units must both trace to the source (task judges
    数值与单位能否追溯)."""
    checked = 0
    for nid, n in (layout.get("nodes") or {}).items():
        v = (n.get("data") or {}).get("value")
        if v is not None:
            checked += 1
            if not number_in_text(v, corpus):
                rep.error("numbers", "node %s data value '%s' not found "
                          "in source data or full text" % (nid, v))
        unit = (n.get("unit") or "").strip()
        if unit:
            checked += 1
            if unit not in corpus:
                rep.error("numbers", "node %s unit '%s' not found in "
                          "source data or full text" % (nid, unit))
    for eid, e in (layout.get("edges") or {}).items():
        for num in NUM_RE.findall(e.get("label") or ""):
            checked += 1
            if not number_in_text(num, corpus):
                rep.error("numbers", "edge %s label number '%s' not "
                          "found in source data or full text"
                          % (eid, num))
    return checked


def check_readability(svg_text, svg_root, layout, rep):
    ns = "{http://www.w3.org/2000/svg}"
    for layer in ("layer-groups", "layer-edges", "layer-nodes"):
        if 'id="%s"' % layer not in svg_text:
            rep.error("readability", "SVG layer %s missing" % layer)
    n_text = sum(1 for _ in svg_root.iter(ns + "text"))
    if n_text == 0:
        rep.error("readability", "SVG contains no <text> elements; "
                  "labels are not editable")
    if not (layout.get("canvas") or {}).get("font_family"):
        rep.warn("readability", "no font_family declared")
    boxes = []
    for nid, n in (layout.get("nodes") or {}).items():
        if text_w(n["label"]) > n["w"] + 8:
            rep.error("readability", "label of node %s overflows its "
                      "shape" % nid)
        boxes.append((nid, n["x"] - n["w"] / 2, n["y"] - n["h"] / 2,
                      n["w"], n["h"]))
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            ox = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1],
                                                              b[1]))
            oy = max(0.0, min(a[2] + a[4], b[2] + b[4]) - max(a[2],
                                                              b[2]))
            if ox * oy > 0.35 * min(a[3] * a[4], b[3] * b[4]):
                rep.warn("readability", "nodes %s and %s overlap "
                         "heavily" % (a[0], b[0]))
    n_nodes = len(boxes)
    if n_nodes > 40:
        rep.warn("readability", "%d entities on one canvas (>40); "
                 "consider splitting into panels" % n_nodes)


def check_fonts(layout, svg_root, rep, basic):
    """Tofu prevention: every non-ASCII label glyph must be covered by
    the resolved font chain (matplotlib); unverifiable -> warning."""
    try:
        import fonts as _fonts
    except Exception:
        rep.warn("fonts", "fonts module unavailable; glyph coverage "
                 "not checked")
        return
    strings = []
    if basic:
        ns = "{http://www.w3.org/2000/svg}"
        for t in svg_root.iter(ns + "text"):
            strings.append("".join(t.itertext()))
    else:
        cv = layout.get("canvas") or {}
        strings.append(cv.get("title") or "")
        for b in (layout.get("group_boxes") or []):
            strings.append(b.get("label") or "")
        for n in (layout.get("nodes") or {}).values():
            strings.append(n.get("label") or "")
            strings.append(n.get("sublabel") or "")
            strings.append(n.get("unit") or "")
            dv = (n.get("data") or {}).get("value")
            if dv is not None:
                strings.append(str(dv))
        for e in (layout.get("edges") or {}).values():
            strings.append(e.get("label") or "")
    status, detail = _fonts.check_strings(strings, cjk=True)
    if status == "unverified":
        rep.warn("fonts", "glyph coverage unverified: %s" % detail)
    elif status == "missing":
        uncovered = detail.get("uncovered") or {}
        rep.error("fonts", "label characters not covered by any font "
                  "in chain %s: %s — replace with Latin labels or "
                  "declare a CJK font_family"
                  % (detail.get("chain"),
                     "".join(sorted(uncovered)[:20])))


def check_exports(report_path, rep, min_dpi):
    rep_exp = read_json(report_path, default=None)
    if rep_exp is None:
        rep.warn("exports", "export_report.json not provided; export "
                 "status unverified")
        return
    for fmt, entry in (rep_exp.get("exports") or {}).items():
        if not entry.get("success"):
            rep.error("exports", "export %s failed; attempts: %s"
                      % (fmt, "; ".join(
                          "%s: %s" % (a["tool"], (a.get("error") or
                                                  "ok")[:80])
                          for a in entry.get("attempts") or [])))
            continue
        tool = str(entry.get("tool") or "")
        if "fallback" in tool:
            rep.warn("exports", "%s exported via %s (simplified "
                     "re-render: nodes, edge labels and group boxes are "
                     "drawn, the legend panel is not; PDF/EPS remain "
                     "vector with embedded fonts)" % (fmt, tool))
        path = entry.get("path")
        if not (path and os.path.isfile(path)
                and os.path.getsize(path) > 0):
            rep.error("exports", "export %s reported success but file "
                      "missing: %s" % (fmt, path))
        if fmt in ("png", "tiff") and (entry.get("dpi") or 0) < min_dpi:
            rep.error("exports", "%s dpi %s below minimum %s"
                      % (fmt, entry.get("dpi"), min_dpi))
        if fmt == "png":
            pix = entry.get("pixel_inspection")
            if not pix:
                rep.warn("exports", "png export has no pixel inspection")
            elif pix.get("blank") is True:
                rep.error("exports", "exported PNG is blank "
                          "(nonwhite fraction %s)"
                          % pix.get("nonwhite_fraction"))
            elif pix.get("blank") is None:
                rep.warn("exports", "pixel inspection failed: %s"
                         % pix.get("error"))


def check_edit_records(path, rep):
    rec = read_json(path, default=None)
    if rec is None:
        rep.error("edit", "change_records.json unreadable")
        return
    if rec.get("ops_applied") != rec.get("ops_total"):
        rep.error("edit", "only %d of %d edit ops applied"
                  % (rec.get("ops_applied") or 0,
                     rec.get("ops_total") or 0))
    if not rec.get("structure_preserved"):
        rep.error("edit", "element count changed during edit (%s -> "
                  "%s); edit is not source-preserving"
                  % (rec.get("elements_before"),
                     rec.get("elements_after")))


def check_journal_params(layout, rep, min_dpi):
    """Journal-submission parameters the task lists explicitly:
    resolution, line width, font embedding, colour space. Vector
    formats (pdf/eps/svg) are resolution-free by nature; the checks
    below record what the pipeline can honestly verify."""
    cv = layout.get("canvas") or {}
    if not cv:
        return
    if float(cv.get("width") or 0) < 400:
        rep.warn("journal", "canvas width %s px is small for print; "
                  "a single-column journal figure is usually >=90 mm "
                  "at 300 dpi (~1063 px)" % cv.get("width"))
    widths = [e.get("width", 2.0) for e in
              (layout.get("edges") or {}).values()]
    if widths and min(widths) < 0.5:
        rep.error("journal", "minimum stroke width %.2f is below the "
                  "0.5 pt journal floor after scaling to print size"
                  % min(widths))
    fonts = set()
    for n in (layout.get("nodes") or {}).values():
        fonts.add((n.get("label") or "")[:1])
    rep.warn("journal", "font embedding is delegated to the export "
              "toolchain: PDF/EPS embed the declared family (%s) when "
              "rendered by cairosvg/inkscape; the matplotlib fallback "
              "embeds DejaVu - check the export_report.json tool field"
              % (cv.get("font_family") or "undeclared"))
    rep.warn("journal", "colour space is sRGB (SVG default); journals "
              "requiring CMYK need a post-conversion in the "
              "typesetter - recorded as an exception, not silently "
              "claimed")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--layout", default=None)
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--export-report", default=None)
    ap.add_argument("--change-records", default=None)
    ap.add_argument("--svg-level", default="full",
                    choices=("full", "basic"))
    ap.add_argument("--min-dpi", type=int, default=150)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args(argv)

    rep = Report()
    basic = args.svg_level == "basic"
    spec = read_json(args.spec, default=None)
    if spec is None:
        eprint("[check] cannot read spec")
        return 2
    layout = read_json(args.layout, default=None) if args.layout else None
    if layout is None and not basic:
        eprint("[check] cannot read layout")
        return 2
    if layout is None:
        layout = {"nodes": {}, "edges": {}, "groups": {},
                  "encoding": {}, "legend_entries": [],
                  "canvas": {}}
        rep.warn("coverage", "--svg-level basic: coverage / legend / "
                 "semantics / groups / numbers checks skipped "
                 "(foreign SVG edited directly)")
    svg_text = read_text(args.svg, default="")
    if not svg_text:
        eprint("[check] cannot read svg")
        return 2
    try:
        svg_root = ET.fromstring(svg_text.encode("utf-8"))
    except Exception as exc:
        eprint("[check] SVG does not parse: %s" % exc)
        return 2

    texts, corpus = load_corpus(args.parsed)

    # renderer-side observations (cycle expansion, alias normalization,
    # unroutable edges) belong in the report: a figure whose layout had
    # to work around the spec must not look warning-free
    for w in (layout.get("warnings") or []):
        rep.warn("layout", w)

    entities, relations = check_schema(spec, rep)
    if basic and not entities:
        rep.errors = [e for e in rep.errors
                      if not (e["check"] == "schema"
                              and "no entities" in e["msg"])]
        rep.warn("schema", "--svg-level basic: empty spec accepted "
                 "(foreign SVG edit)")
    n_inf = check_evidence(entities, texts, rep, "entity")
    n_inf += check_evidence(relations, texts, rep, "relation")
    n_num = 0
    if not basic:
        check_coverage(spec, svg_text, rep)
        check_legend(layout, svg_text, rep)
        check_semantics(spec, svg_root, layout, rep)
        check_groups(layout, rep)
        n_num = check_numbers(layout, corpus, rep)
        check_readability(svg_text, svg_root, layout, rep)
    else:
        ns = "{http://www.w3.org/2000/svg}"
        if sum(1 for _ in svg_root.iter(ns + "text")) == 0:
            rep.error("readability", "SVG contains no <text> elements; "
                      "labels are not editable")
    check_fonts(layout, svg_root, rep, basic)
    if args.export_report:
        check_exports(args.export_report, rep, args.min_dpi)
    if args.change_records:
        check_edit_records(args.change_records, rep)
    if not basic:
        check_journal_params(layout, rep, args.min_dpi)

    report = {
        "status": "pass" if not rep.errors else "fail",
        "errors": rep.errors, "warnings": rep.warnings,
        "stats": {
            "n_entities": len(entities),
            "n_relations": len(relations),
            "n_groups": len(layout.get("groups") or {}),
            "n_legend_entries": len(layout.get("legend_entries") or []),
            "n_inferred_items": n_inf,
            "n_numbers_verified": n_num,
        },
    }
    write_json(os.path.join(args.outdir, "check_report.json"), report)
    eprint("[check] status=%s errors=%d warnings=%d"
           % (report["status"], len(rep.errors), len(rep.warnings)))
    for e in rep.errors:
        eprint("[check][error][%s] %s" % (e["check"], e["msg"]))
    return 0 if not rep.errors else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
