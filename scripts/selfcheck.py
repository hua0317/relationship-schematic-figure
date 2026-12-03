#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic regression suite for the relationship-schematic skill
(workorder: editable_relationship_schematic).

Builds a small synthetic case (sample-prep workflow with phases, a
containment group, a causal branch, an annotation and a QC feedback
loop) in a temp directory, then verifies:

  * the positive fixture passes build_schematic + check_schematic
    (exit 0, status pass);
  * every negative fixture is caught by the intended check with a
    non-zero exit code;
  * DATA-DRIVEN RE-RENDER: changing a value in the spec updates the
    figure in sync (new value present, old value gone, element ids
    unchanged) and rendering the same spec twice is byte-identical;
  * edit_svg applies a valid edit and rejects an unmatchable one.

Run:  python selfcheck.py        (exit 0 = all regressions green)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import norm_text as norm

FULLTEXT = """<!-- p1 -->
The sample preparation workflow consists of a front-end phase and an
analysis phase. In the front-end phase, samples are received and logged.
Sample receipt is followed by extraction with buffer B. Extraction then
leads to purification on a spin column. Purification is followed by
quantification; the yield was 42 ng per sample. In the analysis phase,
quantified libraries are loaded onto the instrument. Instrument loading
results in a raw signal file. A checksum annotation marks each file. If
the QC report fails, the quantification step is repeated before
continuing. Degradation- products are removed by a cleanup module, part
of the front-end phase. Stage A drives stage B. Stage B drives stage C,
then a loop back from stage C to stage A closes the iteration.
"""


def ev(quote):
    return {"source_file": "protocol.md", "locator": "p1",
            "quote": quote}


def base_spec():
    return {
        "title": "Sample prep workflow (synthetic fixture)",
        "mode": "generate",
        "canvas": {"width": 1100, "direction": "LR",
                   "font_family": "Arial, Helvetica, sans-serif"},
        "groups": [
            {"id": "front-end", "label": "Front-end phase",
             "kind": "phase"},
            {"id": "analysis", "label": "Analysis phase", "kind": "phase"},
        ],
        "entities": [
            {"id": "receipt", "label": "Sample receipt", "type": "stage",
             "group": "front-end",
             "evidence": ev("samples are received and logged")},
            {"id": "extraction", "label": "Extraction", "type": "step",
             "group": "front-end", "sublabel": "buffer B",
             "evidence": ev("extraction with buffer B")},
            {"id": "purification", "label": "Purification",
             "type": "step", "group": "front-end",
             "evidence": ev("leads to purification on a spin column")},
            {"id": "quantification", "label": "Quantification",
             "type": "step", "group": "front-end",
             "data": {"value": "42", "metric": "yield"},
             "unit": "ng",
             "evidence": ev("the yield was 42 ng per sample")},
            {"id": "cleanup", "label": "Cleanup module",
             "type": "component", "group": "front-end",
             "evidence": ev("removed by a cleanup module")},
            {"id": "loading", "label": "Instrument loading",
             "type": "step", "group": "analysis",
             "evidence": ev("quantified libraries are loaded onto the "
                            "instrument")},
            {"id": "signal", "label": "Raw signal file", "type": "output",
             "group": "analysis",
             "evidence": ev("results in a raw signal file")},
            {"id": "qc", "label": "QC status", "type": "concept",
             "evidence": ev("If the QC report fails")},
        ],
        "relations": [
            {"id": "r1", "source": "receipt", "target": "extraction",
             "type": "sequence", "strength": "strong",
             "evidence": ev("Sample receipt is followed by extraction")},
            {"id": "r2", "source": "extraction", "target": "purification",
             "type": "cause", "label": "leads to", "strength": "strong",
             "evidence": ev("Extraction then leads to purification")},
            {"id": "r3", "source": "purification",
             "target": "quantification", "type": "sequence",
             "strength": "moderate",
             "evidence": ev("Purification is followed by quantification")},
            {"id": "r4", "source": "quantification", "target": "loading",
             "type": "sequence", "strength": "strong",
             "evidence": ev("quantified libraries are loaded onto the "
                            "instrument")},
            {"id": "r5", "source": "loading", "target": "signal",
             "type": "cause", "label": "results in", "strength": "strong",
             "evidence": ev("Instrument loading results in a raw signal "
                            "file")},
            {"id": "r6", "source": "signal", "target": "qc",
             "type": "annotates", "label": "checksum", "strength": "weak",
             "evidence": ev("A checksum annotation marks each file")},
            {"id": "r7", "source": "qc", "target": "quantification",
             "type": "sequence", "feedback": True,
             "label": "QC fail: repeat", "strength": "moderate",
             "evidence": ev("the quantification step is repeated")},
            {"id": "r8", "source": "front-end", "target": "cleanup",
             "type": "contains", "strength": "strong",
             "evidence": ev("part of the front-end phase")},
        ],
        "encoding": {
            "node_fill": {"categorical": {"front-end": "#DCE9F7",
                                          "analysis": "#E4F2E1"}},
            "edge_width_by_strength": {"strong": 3.0, "moderate": 2.0,
                                       "weak": 1.2, "putative": 1.2},
            "edge_dash_putative": "4,3"},
        "panels": [],
        "notes": "synthetic regression fixture",
    }


def run_py(script, *args):
    r = subprocess.run([sys.executable, os.path.join(HERE, script)]
                       + list(args), capture_output=True, timeout=300)
    out = (r.stdout or b"").decode("utf-8", "replace") + \
        (r.stderr or b"").decode("utf-8", "replace")
    return r.returncode, out


class Fixture:
    def __init__(self, root, extra_text=""):
        self.root = root
        self.parsed = os.path.join(root, "parsed")
        self.work = os.path.join(root, "figure")
        self.check_dir = os.path.join(root, "check")
        os.makedirs(self.parsed, exist_ok=True)
        src = os.path.join(self.parsed, "fulltext_1.md")
        with open(src, "w", encoding="utf-8") as f:
            f.write(FULLTEXT + extra_text)
        with open(os.path.join(self.parsed, "materials.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{"path": "/input/protocol.md",
                        "role": "schematic_source_pdf",
                        "size_bytes": len(FULLTEXT),
                        "extracted_to": src, "backend": "fixture",
                        "pages": 1}], f)
        with open(os.path.join(self.parsed, "datafiles.json"), "w",
                  encoding="utf-8") as f:
            json.dump([], f)
        self.spec_path = os.path.join(root, "spec.json")
        self.svg = os.path.join(self.work, "figure.svg")
        self.layout = os.path.join(self.work, "layout.json")

    def write_spec(self, spec):
        with open(self.spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)

    def build(self, spec, name="figure.svg"):
        self.write_spec(spec)
        return run_py("build_schematic.py", "--spec", self.spec_path,
                      "--outdir", self.work, "--svg-name", name)

    def check(self, extra=None):
        args = ["--spec", self.spec_path, "--svg", self.svg,
                "--layout", self.layout, "--parsed", self.parsed,
                "--outdir", self.check_dir] + (extra or [])
        return run_py("check_schematic.py", *args)

    def warnings(self):
        p = os.path.join(self.check_dir, "check_report.json")
        if not os.path.isfile(p):
            return ""
        return json.dumps(json.load(open(p, encoding="utf-8")).get(
            "warnings"), ensure_ascii=False)

    def errors(self):
        p = os.path.join(self.check_dir, "check_report.json")
        if not os.path.isfile(p):
            return []
        return [e["msg"] for e in json.load(open(p, encoding="utf-8"))
                .get("errors") or []]


def main():
    results = []

    def record(name, ok, detail=""):
        results.append((name, ok, detail))
        print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))

    tmp = tempfile.mkdtemp(prefix="rsf_selfcheck_")
    try:
        # ---- positive -------------------------------------------------
        fx = Fixture(os.path.join(tmp, "pos"))
        rc, out = fx.build(base_spec())
        rc2, out2 = fx.check()
        rep = json.load(open(os.path.join(fx.check_dir,
                                          "check_report.json"),
                             encoding="utf-8"))
        record("positive passes gate",
               rc == 0 and rc2 == 0 and rep["status"] == "pass",
               "errors=%s" % [e["msg"][:70] for e in rep["errors"]])
        lay = json.load(open(fx.layout, encoding="utf-8"))
        record("feedback drawn as back-arc",
               lay["edges"]["r7"]["route"] in ("curve", "channel"),
               lay["edges"]["r7"]["route"])
        record("contains has no edge element",
               "r8" not in lay["edges"] and lay["groups"],
               "edges=%d groups=%d" % (len(lay["edges"]),
                                       len(lay["groups"])))
        record("annotates dashed without marker",
               lay["edges"]["r6"]["dash"] and not
               lay["edges"]["r6"]["type"] == "sequence",
               "type=%s dash=%s" % (lay["edges"]["r6"]["type"],
                                    lay["edges"]["r6"]["dash"]))

        # ---- determinism + data-driven re-render -----------------------
        rc_a, _ = fx.build(base_spec(), name="det_a.svg")
        rc_b, _ = fx.build(base_spec(), name="det_b.svg")
        ta = open(os.path.join(fx.work, "det_a.svg"),
                  encoding="utf-8").read()
        tb = open(os.path.join(fx.work, "det_b.svg"),
                  encoding="utf-8").read()
        record("same spec renders byte-identical SVG",
               rc_a == 0 and rc_b == 0 and ta == tb,
               "len=%d/%d" % (len(ta), len(tb)))

        updated = base_spec()
        for e in updated["entities"]:
            if e["id"] == "quantification":
                # keep provenance intact: 42.0 == 42 in the corpus, but
                # the rendered string changes, so the sync is observable
                e["data"]["value"] = "42.0"
                e["unit"] = "ng"
        rc_u, _ = fx.build(updated, name="updated.svg")
        tu = open(os.path.join(fx.work, "updated.svg"),
                  encoding="utf-8").read()
        ids_old = set(re.findall(
            r'id="((?:node|edge|group|legend):[^"]+)"', ta))
        ids_new = set(re.findall(
            r'id="((?:node|edge|group|legend):[^"]+)"', tu))
        record("data change syncs into figure",
               rc_u == 0 and ">42 " in ta and ">42.0 " in tu
               and ">42 ng" not in tu,
               "rc=%d old_present=%s new_present=%s"
               % (rc_u, ">42 " in ta, ">42.0 " in tu))
        record("data change preserves element ids",
               sorted(ids_old) == sorted(ids_new),
               "before=%d after=%d" % (len(ids_old), len(ids_new)))
        rc_c, _o = fx.build(updated)
        rc_d, _o2 = fx.check()
        record("updated spec still passes gate",
               rc_c == 0 and rc_d == 0, "rc=%d/%d" % (rc_c, rc_d))

        # ---- negatives ------------------------------------------------
        def neg(name, mutate=None, tamper_svg=None, tamper_layout=None,
                expect=""):
            d = os.path.join(tmp, name.replace(" ", "_"))
            f = Fixture(d)
            spec = base_spec()
            if mutate:
                mutate(spec)
            rc, _out = f.build(spec)
            if rc != 0 and not expect:
                record(name, False, "build failed unexpectedly")
                return
            if tamper_svg and os.path.isfile(f.svg):
                s = open(f.svg, encoding="utf-8").read()
                open(f.svg, "w", encoding="utf-8").write(
                    tamper_svg(s))
            if tamper_layout and os.path.isfile(f.layout):
                lay = json.load(open(f.layout, encoding="utf-8"))
                tamper_layout(lay)
                json.dump(lay, open(f.layout, "w", encoding="utf-8"))
            rc2, out2 = f.check()
            ok = rc2 == 1 and expect in out2
            record(name, ok, "rc=%d expect='%s'" % (rc2, expect))

        neg("bad quote",
            mutate=lambda s: s["entities"][0]["evidence"].update(
                quote="this sentence is not in the source"),
            expect="quote not found")
        neg("missing evidence source",
            mutate=lambda s: s["entities"][1]["evidence"].update(
                source_file=""),
            expect="evidence.source_file missing")
        neg("invalid relation type",
            mutate=lambda s: s["relations"][0].update(type="magic"),
            expect="invalid type")
        neg("unknown endpoint",
            mutate=lambda s: s["relations"][0].update(target="ghost"),
            expect="unknown entity")
        neg("duplicate entity id",
            mutate=lambda s: s["entities"].append(dict(s["entities"][2])),
            expect="duplicate entity id")
        neg("number not in source",
            mutate=lambda s: s["entities"][3].update(
                data={"value": "987", "metric": "yield"}),
            expect="data value")
        neg("unit not in source",
            mutate=lambda s: s["entities"][3].update(unit="parsecs"),
            expect="unit")
        neg("svg node removed",
            tamper_svg=lambda s: s.replace('<g id="node:cleanup"',
                                           '<g id="nodeX:cleanup"', 1),
            expect="no node:cleanup element")
        neg("annotates given an arrow marker",
            tamper_svg=lambda s: s.replace(
                '<g id="edge:r6"', '<g id="edge:r6"', 1).replace(
                'stroke-width="1.2" stroke-dasharray="6,4"/>',
                'stroke-width="1.2" stroke-dasharray="6,4" '
                'marker-end="url(#mk-arrow)"/>', 1),
            expect="must have NO marker")
        neg("node outside its group container",
            tamper_layout=lambda lay: lay["nodes"]["signal"].update(x=5.0),
            expect="outside its group container")
        neg("contains conflicts with entity group",
            mutate=lambda s: [s["entities"][4].update(group="analysis")],
            expect="but entity group is")
        neg("legend entry removed",
            tamper_svg=lambda s: s.replace('<g id="legend:edge:cause">',
                                           '<g id="legendX:edge:cause">',
                                           1),
            expect="absent in SVG")

        # exports: synthetic failed report must be caught
        d = os.path.join(tmp, "export_failed")
        f = Fixture(d)
        f.build(base_spec())
        rep_path = os.path.join(f.work, "export_report.json")
        json.dump({"exports": {"png": {"success": False, "attempts": [
            {"tool": "cairosvg", "ok": False,
             "error": "unavailable"}]}}},
            open(rep_path, "w", encoding="utf-8"))
        rc2, out2 = f.check(extra=["--export-report", rep_path])
        record("export failure caught",
               rc2 == 1 and "export png failed" in out2, "rc=%d" % rc2)

        # low dpi must be caught for raster formats
        json.dump({"exports": {"png": {"success": True,
                                       "tool": "chromium",
                                       "path": f.svg, "dpi": 72,
                                       "pixel_inspection": {
                                           "blank": False}}}},
                  open(rep_path, "w", encoding="utf-8"))
        rc3, out3 = f.check(extra=["--export-report", rep_path,
                                   "--min-dpi", "300"])
        record("png below min dpi caught",
               rc3 == 1 and "below minimum" in out3, "rc=%d" % rc3)

        # hyphenation-tolerant quote matching (PDF line breaks)
        d = os.path.join(tmp, "hyphen_ok")
        f = Fixture(d, extra_text="\ncleanup module handles degra-\nded "
                                  "products safely.\n")
        spec = base_spec()
        spec["entities"][4]["evidence"]["quote"] = \
            "cleanup module handles degraded products safely"
        rc, _o = f.build(spec)
        rc2, _o2 = f.check()
        record("hyphenated quote passes", rc == 0 and rc2 == 0,
               "rc=%d/%d %s" % (rc, rc2, f.errors()[:1]))

        # numeric format tolerance: '42.0' matches corpus '42'
        d = os.path.join(tmp, "num_tol_ok")
        f = Fixture(d)
        spec = base_spec()
        spec["entities"][3]["data"]["value"] = "42.0"
        rc, _o = f.build(spec)
        rc2, _o2 = f.check()
        record("number format tolerance passes", rc == 0 and rc2 == 0,
               "rc=%d/%d %s" % (rc, rc2, f.errors()[:1]))

        # boundary-safe numeric match: '2.4' must NOT match corpus '42'
        d = os.path.join(tmp, "num_boundary_neg")
        f = Fixture(d)
        spec = base_spec()
        spec["entities"][3]["data"]["value"] = "2.4"
        rc, _o = f.build(spec)
        rc2, out2 = f.check()
        record("substring number false-pass caught",
               rc2 == 1 and "data value" in out2, "rc=%d" % rc2)

        # relation type aliases normalize with a warning, not an error
        d = os.path.join(tmp, "alias_ok")
        f = Fixture(d)
        spec = base_spec()
        spec["relations"][0]["type"] = "followed by"
        spec["relations"][2]["type"] = "then"
        rc, _o = f.build(spec)
        rc2, _o2 = f.check()
        record("type aliases normalized (warn not error)",
               rc == 0 and rc2 == 0 and "normalized" in f.warnings(),
               "rc=%d/%d" % (rc, rc2))

        # undeclared group: container auto-appended, warning recorded
        d = os.path.join(tmp, "group_auto_ok")
        f = Fixture(d)
        spec = base_spec()
        spec["entities"][7]["group"] = "review"
        rc, _o = f.build(spec)
        rc2, _o2 = f.check()
        record("undeclared group auto-appended",
               rc == 0 and rc2 == 0 and "undeclared group"
               in f.warnings(), "rc=%d/%d %s" % (rc, rc2,
                                                 f.errors()[:1]))

        # cause without label: warning, still passes
        d = os.path.join(tmp, "cause_label_ok")
        f = Fixture(d)
        spec = base_spec()
        spec["relations"][1]["label"] = ""
        rc, _o = f.build(spec)
        rc2, _o2 = f.check()
        record("cause without label warns but passes",
               rc == 0 and rc2 == 0 and "no explicit label"
               in f.warnings(), "rc=%d/%d" % (rc, rc2))

        # inferred entries are exempt from verbatim matching, counted
        d = os.path.join(tmp, "inferred_ok")
        f = Fixture(d)
        spec = base_spec()
        spec["relations"][5]["evidence_status"] = "inferred"
        spec["relations"][5]["evidence"]["quote"] = "not in source at all"
        rc, _o = f.build(spec)
        rc2, _o2 = f.check()
        rep = json.load(open(os.path.join(f.check_dir,
                                          "check_report.json"),
                             encoding="utf-8"))
        record("inferred relation exempt and counted",
               rc == 0 and rc2 == 0
               and rep["stats"]["n_inferred_items"] == 1,
               "inferred=%s" % rep["stats"]["n_inferred_items"])

        # heuristic draft: mined quotes must be verbatim-findable in the
        # corpus (draft is an accelerant, never a deliverable - the
        # agent curates it; here we only assert quote integrity)
        d = os.path.join(tmp, "draft_ok")
        f = Fixture(d)
        draft_path = os.path.join(d, "spec_draft.json")
        rcd, dout = run_py("draft_spec.py", "--parsed", f.parsed,
                           "--out", draft_path)
        draft = json.load(open(draft_path, encoding="utf-8")) \
            if rcd == 0 else {}
        corpus = norm(open(os.path.join(f.parsed, "fulltext_1.md"),
                           encoding="utf-8").read())
        items = (draft.get("entities") or []) + \
            (draft.get("relations") or [])
        bad = [i.get("id") for i in items
               if " ".join(((i.get("evidence") or {})
                            .get("quote") or "").split()) not in corpus]
        record("heuristic draft quotes are verbatim",
               rcd == 0 and bool(items) and not bad,
               "items=%d bad=%s %s" % (len(items), bad[:3],
                                       dout.strip()[-80:]))

        # directed cycle without a feedback flag: lanes must expand
        # (not collapse into one stack) and a warning must be recorded
        d = os.path.join(tmp, "cycle_ok")
        f = Fixture(d)
        cyc = {"title": "Cycle fixture", "mode": "generate",
               "canvas": {"width": 900, "direction": "LR",
                          "font_family": "Arial, Helvetica, sans-serif"},
               "groups": [],
               "entities": [
                   {"id": "a", "label": "Stage A", "type": "stage",
                    "evidence": ev("loop back from stage C to stage A")},
                   {"id": "b", "label": "Stage B", "type": "stage",
                    "evidence": ev("Stage A drives stage B")},
                   {"id": "c", "label": "Stage C", "type": "stage",
                    "evidence": ev("Stage B drives stage C")}],
               "relations": [
                   {"id": "k1", "source": "a", "target": "b",
                    "type": "cause", "label": "drives", "strength": "strong",
                    "evidence": ev("Stage A drives stage B")},
                   {"id": "k2", "source": "b", "target": "c",
                    "type": "cause", "label": "drives", "strength": "strong",
                    "evidence": ev("Stage B drives stage C")},
                   {"id": "k3", "source": "c", "target": "a",
                    "type": "cause", "label": "loops back",
                    "strength": "moderate",
                    "evidence": ev("loop back from stage C to stage A")}],
               "encoding": {}}
        rc, _o = f.build(cyc)
        rc2, _o2 = f.check()
        lay = json.load(open(f.layout, encoding="utf-8"))
        xs = [lay["nodes"][k]["x"] for k in ("a", "b", "c")]
        record("cycle expanded to distinct lanes with warning",
               rc == 0 and rc2 == 0 and len(set(xs)) == 3
               and any("cycle" in w for w in lay.get("warnings") or []),
               "rc=%d/%d xs=%s" % (rc, rc2, [round(v) for v in xs]))

        # ---- edit mode -------------------------------------------------
        d = os.path.join(tmp, "edit_ok")
        f = Fixture(d)
        f.build(base_spec())
        edits = [{"op": "rename-label", "match": "Purification",
                  "value": "Cleanup", "reason": "correct step name"}]
        edits_path = os.path.join(d, "edits.json")
        json.dump(edits, open(edits_path, "w", encoding="utf-8"))
        rc3, out3 = run_py("edit_svg.py", "--source", f.svg, "--edits",
                           edits_path, "--outdir", f.work)
        rec = json.load(open(os.path.join(f.work,
                                          "change_records.json"),
                             encoding="utf-8"))
        record("edit rename applied",
               rc3 == 0 and rec["ops_applied"] == 1
               and rec["structure_preserved"], "rc=%d" % rc3)

        rc4, _o4 = run_py("edit_svg.py", "--source", f.svg, "--edits",
                          os.path.join(d, "no_such_edits.json"),
                          "--outdir", f.work)
        record("edit missing file rejected", rc4 == 2, "rc=%d" % rc4)
        nomatch = os.path.join(d, "edits_nomatch.json")
        json.dump([{"op": "rename-label", "match": "NO_SUCH_LABEL",
                    "value": "X"}], open(nomatch, "w", encoding="utf-8"))
        rc5, out5 = run_py("edit_svg.py", "--source", f.svg, "--edits",
                           nomatch, "--outdir", f.work)
        record("edit unmatched op rejected",
               rc5 == 1 and "not applied" in out5, "rc=%d" % rc5)

        # ---- external SVG (svg-level basic) ---------------------------
        d = os.path.join(tmp, "basic_ok")
        f = Fixture(d)
        foreign = os.path.join(d, "foreign.svg")
        open(foreign, "w", encoding="utf-8").write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="200" '
            'height="120"><rect x="10" y="10" width="60" height="30" '
            'fill="#FFFFFF" stroke="#333333"/><text x="15" y="30">Old '
            'step</text></svg>\n')
        edits_path = os.path.join(d, "edits_foreign.json")
        json.dump([{"op": "rename-label", "match": "Old step",
                    "value": "New step", "reason": "as requested"}],
                  open(edits_path, "w", encoding="utf-8"))
        rc6, _o6 = run_py("edit_svg.py", "--source", foreign, "--edits",
                          edits_path, "--outdir", d,
                          "--out-name", "foreign_edited.svg")
        edited = os.path.join(d, "foreign_edited.svg")
        crec = os.path.join(d, "change_records.json")
        empty_spec = os.path.join(d, "empty_spec.json")
        json.dump({"title": "", "canvas": {}, "entities": [],
                   "relations": []}, open(empty_spec, "w",
                                          encoding="utf-8"))
        rc7, out7 = run_py("check_schematic.py", "--spec", empty_spec,
                           "--svg", edited, "--parsed", f.parsed,
                           "--outdir", os.path.join(d, "check"),
                           "--svg-level", "basic",
                           "--change-records", crec)
        record("foreign svg basic edit passes gate",
               rc6 == 0 and rc7 == 0, "rc=%d/%d" % (rc6, rc7))
        warns = open(os.path.join(d, "check", "check_report.json"),
                     encoding="utf-8").read()
        record("foreign svg basic mode records skipped checks",
               "skipped" in warns, "")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    n_fail = sum(1 for _n, ok, _d in results if not ok)
    print("selfcheck: %d/%d green" % (len(results) - n_fail,
                                      len(results)))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
