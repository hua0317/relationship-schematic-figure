#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 1 - inspect the case and extract relationship-schematic
materials (workorder: editable_relationship_schematic).

Reads the *actual* input files (never labels), locates the description
sources (protocol / methods / paper text), source data files, and any
existing editable figure sources, and writes into --outdir:

  summary.json     run status, backend used, material inventory, warnings
  case_info.json   case_id + output_contract fields (for later stages)
  materials.json   every input file with its role guess
  fulltext_<n>.md  text of each description source with <!-- pN --> marks
  datafiles.json   CSV/TSV/JSON data files: columns + sample rows
  sources.json     existing editable figure sources (SVG/drawio/XML)

Also writes an honest stub result.json into --output, an answers skeleton
to --answers, and a schematic-spec skeleton to --spec.

Backend order for PDF text: pdftotext (poppler) -> PyMuPDF (fitz) -> pypdf.
Missing backends are recorded, never hidden.

Usage:
  python extract_case.py --case /input/case.json --input /input \
      --outdir /app/work/parsed --output /app/output \
      --answers /app/work/answers.json --spec /app/work/schematic_spec.json
"""
import argparse
import csv
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (eprint, now_iso, read_json, read_text, write_json,
                    write_text)

TEXT_EXT = (".md", ".txt", ".tex")
DATA_EXT = (".csv", ".tsv")
EDIT_EXT = (".svg", ".drawio", ".xml")


def find_files(root):
    out = []
    for base, _dirs, files in os.walk(root):
        for name in sorted(files):
            out.append(os.path.join(base, name))
    return sorted(out)


def file_sha256(path):
    """Content hash = the file's version identity for provenance."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_pdf_backends():
    backends = {}
    try:
        r = subprocess.run(["pdftotext", "-v"], capture_output=True,
                           timeout=20)
        backends["pdftotext"] = (r.returncode == 0
                                 or b"pdftotext" in (r.stderr or b""))
    except Exception as exc:
        backends["pdftotext"] = "unavailable: %s" % exc
    for mod, key in (("fitz", "pymupdf"), ("pypdf", "pypdf")):
        try:
            __import__(mod)
            backends[key] = True
        except Exception as exc:
            backends[key] = "unavailable: %s" % exc
    return backends


def extract_pdf_text(path, backends):
    """Return {'text': str, 'backend': str|None, 'pages': int}."""
    if backends.get("pdftotext") is True:
        try:
            r = subprocess.run(["pdftotext", "-layout", path, "-"],
                               capture_output=True, timeout=120)
            if r.returncode == 0 and r.stdout.strip():
                raw = r.stdout.decode("utf-8", "replace")
                parts = raw.split("\f")
                marked = []
                for i, part in enumerate(parts, start=1):
                    marked.append("<!-- p%d -->\n%s" % (i, part))
                return {"text": "\n".join(marked), "backend": "pdftotext",
                        "pages": len(parts)}
        except Exception as exc:
            eprint("[extract] pdftotext failed on %s: %s" % (path, exc))
    if backends.get("pymupdf") is True:
        try:
            import fitz
            doc = fitz.open(path)
            parts = []
            for i, page in enumerate(doc, start=1):
                parts.append("<!-- p%d -->\n%s" % (i, page.get_text()))
            doc.close()
            return {"text": "\n".join(parts), "backend": "pymupdf",
                    "pages": len(parts)}
        except Exception as exc:
            eprint("[extract] pymupdf failed on %s: %s" % (path, exc))
    if backends.get("pypdf") is True:
        try:
            from pypdf import PdfReader
            reader = PdfReader(path)
            parts = []
            for i, page in enumerate(reader.pages, start=1):
                parts.append("<!-- p%d -->\n%s"
                             % (i, page.extract_text() or ""))
            return {"text": "\n".join(parts), "backend": "pypdf",
                    "pages": len(parts)}
        except Exception as exc:
            eprint("[extract] pypdf failed on %s: %s" % (path, exc))
    return {"text": "", "backend": None, "pages": 0}


def guess_roles(paths, case):
    """Classify input files; return (materials, warnings)."""
    warnings = []
    materials = []
    for p in paths:
        low = p.lower()
        base = os.path.basename(p)
        role = "other"
        if base == "case.json":
            role = "case"
        elif base == "task.md":
            role = "task"
        elif "workorder" in base.lower() and low.endswith(".json"):
            role = "workorder"
        elif low.endswith(".pdf"):
            role = "schematic_source_pdf"
        elif low.endswith(EDIT_EXT):
            role = "editable_figure_source"
        elif low.endswith(DATA_EXT) or low.endswith(".xlsx") or (
                low.endswith(".json") and base != "case.json"
                and "workorder" not in base.lower()):
            role = "source_data"
        elif low.endswith(TEXT_EXT):
            role = "schematic_source_text"
        elif low.endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff")):
            role = "bitmap_figure"
        materials.append({"path": p, "role": role,
                          "size_bytes": os.path.getsize(p),
                          "sha256": file_sha256(p)})
    n_src = sum(1 for m in materials
                if m["role"] in ("schematic_source_pdf",
                                 "schematic_source_text"))
    if n_src == 0:
        warnings.append(
            "no description source (PDF/text) detected; if case.json "
            "embeds the process/structure text it is dumped under "
            "case_fields/ - check it.")
    return materials, warnings


def dump_case_fields(case, outdir):
    """Long strings embedded in case.json may BE the process/structure
    description. Persist them so the agent reads real content instead of
    guessing."""
    records = []
    items = []

    def walk(prefix, obj, depth):
        if depth > 3:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk("%s.%s" % (prefix, k) if prefix else str(k), v,
                     depth + 1)
        elif isinstance(obj, list):
            for i, v in enumerate(obj[:80]):
                walk("%s[%d]" % (prefix, i), v, depth + 1)
        elif isinstance(obj, str) and len(obj) >= 300:
            items.append((prefix, obj))

    walk("", case, 0)
    field_dir = os.path.join(outdir, "case_fields")
    for key, text in items:
        safe = re.sub(r"[^A-Za-z0-9_.\-\[\]]+", "_", key)[:80] or "field"
        path = os.path.join(field_dir, safe + ".md")
        write_text(path, text)
        records.append({"path": path, "role": "case_embedded_text",
                        "case_key": key, "size_bytes": len(text)})
    return records


def sniff_xlsx(path):
    """Minimal xlsx reader (stdlib zipfile + XML): first sheet's header
    and sample rows."""
    import zipfile
    import xml.etree.ElementTree as ET
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rec = {"kind": "xlsx", "columns": [], "n_rows": None,
           "sample_rows": []}
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.iter(ns + "si"):
                shared.append("".join(t.text or ""
                                      for t in si.iter(ns + "t")))
        sheets = sorted(n for n in z.namelist()
                        if n.startswith("xl/worksheets/sheet"))
        if not sheets:
            rec["error"] = "no worksheet found"
            return rec
        root = ET.fromstring(z.read(sheets[0]))
        rows = []
        for row in root.iter(ns + "row"):
            vals = []
            for c in row.iter(ns + "c"):
                v = c.find(ns + "v")
                text = v.text if v is not None else ""
                if c.get("t") == "s" and text:
                    try:
                        text = shared[int(text)]
                    except (ValueError, IndexError):
                        pass
                elif c.get("t") == "inlineStr":
                    text = "".join(t.text or ""
                                   for t in c.iter(ns + "t"))
                vals.append(text)
            rows.append(vals)
            if len(rows) > 5000:
                break
    if rows:
        rec["columns"] = rows[0]
        rec["n_rows"] = max(0, len(rows) - 1)
        rec["sample_rows"] = rows[1:6]
    return rec


def sniff_datafile(path):
    """Read header + first rows of a CSV/TSV/JSON/XLSX data file."""
    rec = {"path": path, "kind": None, "columns": [], "n_rows": None,
           "sample_rows": [], "error": None}
    low = path.lower()
    try:
        if low.endswith((".csv", ".tsv")):
            delim = "\t" if low.endswith(".tsv") else ","
            rows = []
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                for i, row in enumerate(csv.reader(f, delimiter=delim)):
                    rows.append(row)
                    if i > 5000:
                        break
            rec["kind"] = "table"
            if rows:
                rec["columns"] = rows[0]
                rec["n_rows"] = max(0, len(rows) - 1)
                rec["sample_rows"] = rows[1:6]
        elif low.endswith(".xlsx"):
            rec.update(sniff_xlsx(path))
        elif low.endswith(".json"):
            obj = read_json(path, default=None)
            rec["kind"] = "json"
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                rec["columns"] = sorted(obj[0].keys())
                rec["n_rows"] = len(obj)
                rec["sample_rows"] = obj[:5]
            elif isinstance(obj, dict):
                rec["columns"] = list(obj.keys())[:50]
                rec["sample_rows"] = [str(obj)[:500]]
    except Exception as exc:
        rec["error"] = str(exc)
    return rec


ANSWERS_SKELETON = {
    "status": "partial",
    "result": {},
    "evidence": [],
    "sources": [],
    "uncertainties": ["run started; figure not built yet"],
    "human_confirm": [],
    "notes": "",
    "change_log": [],
}

SPEC_SKELETON = {
    "_doc": "Relationship-schematic spec. Fill entities/relations ONLY "
            "from case materials; every entry needs evidence "
            "{source_file, locator, quote} with a VERBATIM quote. See "
            "docs/drawing_spec.md for the full vocabulary.",
    "title": "",
    "mode": "generate",
    "canvas": {"width": 1080, "direction": "LR",
               "font_family": "Arial, Helvetica, sans-serif",
               "language": "en"},
    "groups": [
        {"id": "example-group", "label": "Example phase",
         "kind": "phase"}
    ],
    "entities": [
        {"id": "example-entity", "label": "EXAMPLE", "type": "step",
         "group": "example-group", "sublabel": "", "unit": "",
         "data": {"value": None, "metric": ""},
         "evidence": {"source_file": "", "locator": "p0 / Section",
                      "quote": "verbatim snippet from the source"},
         "evidence_status": "material"}
    ],
    "relations": [
        {"id": "example-relation", "source": "example-entity",
         "target": "example-entity", "type": "sequence",
         "label": "", "strength": "strong", "feedback": False,
         "evidence": {"source_file": "", "locator": "",
                      "quote": "verbatim snippet"},
         "evidence_status": "material"}
    ],
    "encoding": {
        "node_fill": {"categorical": {}, "field": "",
                      "colors": ["#2166AC", "#F7F7F7", "#B2182B"],
                      "domain": [-2, 0, 2]},
        "edge_width_by_strength": {"strong": 3.0, "moderate": 2.0,
                                   "weak": 1.2, "putative": 1.2},
        "edge_dash_putative": "4,3"
    },
    "panels": [],
    "notes": ""
}


def stub_result(case, outdir):
    oc = case.get("output_contract") or case.get("output-contract") or {}
    if isinstance(oc, dict):
        fields = list(oc.keys())
    elif isinstance(oc, list):
        fields = [(i.get("name") if isinstance(i, dict) else i)
                  for i in oc]
        fields = [f for f in fields if f]
    else:
        fields = []
    case_id = (case.get("case_id") or case.get("id")
               or case.get("caseId") or "unknown_case")
    stub = {
        "case_id": case_id,
        "status": "partial",
        "result": {f: None for f in fields},
        "evidence": [],
        "sources": [],
        "uncertainties": ["stub written by extract_case.py; pipeline not "
                          "completed yet"],
        "human_confirm": [],
        "notes": "",
        "change_log": [{"ts": now_iso(),
                        "event": "honest stub result.json written"}],
    }
    write_json(os.path.join(outdir, "result.json"), stub)
    return case_id, fields


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--output", default=None)
    ap.add_argument("--answers", default=None)
    ap.add_argument("--spec", default=None)
    args = ap.parse_args(argv)

    case = read_json(args.case, default={}) or {}
    paths = find_files(args.input)
    materials, warnings = guess_roles(paths, case)
    materials.extend(dump_case_fields(case, args.outdir))

    backends = probe_pdf_backends()
    fulltexts = []
    datafiles = []
    editables = []
    bitmaps = []
    workorders = []
    idx = 0
    for m in materials:
        role, p = m["role"], m["path"]
        if role == "workorder":
            wo = read_json(p, default=None)
            out = os.path.join(args.outdir, "workorder_%d.json"
                               % (len(workorders) + 1))
            write_json(out, wo if wo is not None else
                       {"raw": read_text(p, default="")})
            m["extracted_to"] = out
            workorders.append(out)
        elif role == "schematic_source_pdf":
            idx += 1
            r = extract_pdf_text(p, backends)
            out = os.path.join(args.outdir, "fulltext_%d.md" % idx)
            if r["text"]:
                write_text(out, r["text"])
                m["extracted_to"] = out
                m["backend"] = r["backend"]
                m["pages"] = r["pages"]
                fulltexts.append(out)
            else:
                warnings.append("PDF text extraction failed for %s "
                                "(all backends)" % p)
                m["extracted_to"] = None
        elif role == "schematic_source_text":
            idx += 1
            out = os.path.join(args.outdir, "fulltext_%d.md" % idx)
            write_text(out, read_text(p, default=""))
            m["extracted_to"] = out
            m["backend"] = "direct-text"
            fulltexts.append(out)
        elif role == "case_embedded_text":
            fulltexts.append(p)
        elif role == "source_data":
            rec = sniff_datafile(p)
            if rec.get("kind") == "xlsx" and rec.get("columns"):
                # persist full (capped) rows as TSV so downstream number
                # verification can search the real data, not the binary
                rows_all = [rec["columns"]] + rec.get("sample_rows", [])
                full = sniff_xlsx(p)
                all_rows = [full.get("columns") or []]
                n = full.get("n_rows") or 0
                # re-read rows for the dump (sniff already capped)
                try:
                    import zipfile
                    import xml.etree.ElementTree as ET
                    ns = ("{http://schemas.openxmlformats.org/"
                          "spreadsheetml/2006/main}")
                    with zipfile.ZipFile(p) as z:
                        shared = []
                        if "xl/sharedStrings.xml" in z.namelist():
                            rroot = ET.fromstring(
                                z.read("xl/sharedStrings.xml"))
                            for si in rroot.iter(ns + "si"):
                                shared.append("".join(
                                    t.text or ""
                                    for t in si.iter(ns + "t")))
                        sheets = sorted(
                            x for x in z.namelist()
                            if x.startswith("xl/worksheets/sheet"))
                        rroot = ET.fromstring(z.read(sheets[0]))
                        all_rows = []
                        for row in rroot.iter(ns + "row"):
                            vals = []
                            for c in row.iter(ns + "c"):
                                v = c.find(ns + "v")
                                text = v.text if v is not None else ""
                                if c.get("t") == "s" and text:
                                    try:
                                        text = shared[int(text)]
                                    except (ValueError, IndexError):
                                        pass
                                elif c.get("t") == "inlineStr":
                                    text = "".join(
                                        t.text or ""
                                        for t in c.iter(ns + "t"))
                                vals.append(text)
                            all_rows.append(vals)
                            if len(all_rows) > 5000:
                                break
                except Exception as exc:
                    eprint("[extract] xlsx dump failed for %s: %s"
                           % (p, exc))
                    all_rows = rows_all
                out = os.path.join(
                    args.outdir, "datafile_%d.tsv" % (len(datafiles) + 1))
                write_text(out, "\n".join(
                    "\t".join(str(v) for v in row) for row in all_rows))
                rec["extracted_to"] = out
                rec["n_rows"] = max(n, len(all_rows) - 1)
            datafiles.append(rec)
        elif role == "editable_figure_source":
            editables.append(p)
        elif role == "bitmap_figure":
            bitmaps.append(p)

    task_md = read_text(os.path.join(args.input, "task.md"), default="")
    mode = "edit" if editables else "generate"
    if re.search(r"编辑|修改|改图|edit|modify|revise", task_md, re.I):
        if editables:
            mode = "edit"
        elif bitmaps:
            warnings.append(
                "task asks for editing but only bitmap figure(s) found; "
                "redraw as editable SVG and record the limitation.")
    if re.search(r"绘制|生成|画|generate|draw|create", task_md, re.I) \
            and not editables:
        mode = "generate"

    case_id, fields = ("unknown_case", [])
    if args.output:
        case_id, fields = stub_result(case, args.output)
    if not args.output:
        oc = case.get("output_contract") or {}
        if isinstance(oc, dict):
            fields = list(oc.keys())
        elif isinstance(oc, list):
            fields = [(i.get("name") if isinstance(i, dict) else i)
                      for i in oc]
            fields = [f for f in fields if f]
    write_json(os.path.join(args.outdir, "case_info.json"), {
        "case_id": case_id, "output_contract_fields": fields,
        "mode": mode})
    write_json(os.path.join(args.outdir, "materials.json"), materials)
    write_json(os.path.join(args.outdir, "datafiles.json"), datafiles)
    write_json(os.path.join(args.outdir, "sources.json"), {
        "editable_sources": editables, "bitmap_figures": bitmaps})
    if args.answers:
        skel = dict(ANSWERS_SKELETON)
        skel["result"] = {f: None for f in fields
                          if f not in ("case_id", "status")}
        write_json(args.answers, skel)
    if args.spec:
        skel = dict(SPEC_SKELETON)
        skel["mode"] = mode
        write_json(args.spec, skel)

    summary = {
        "ts": now_iso(), "case_id": case_id, "mode": mode,
        "output_contract_fields": fields,
        "pdf_backends": backends,
        "n_materials": len(materials),
        "n_fulltexts": len(fulltexts), "fulltexts": fulltexts,
        "n_datafiles": len(datafiles),
        "n_editable_sources": len(editables),
        "n_bitmap_figures": len(bitmaps),
        "n_workorders": len(workorders), "workorders": workorders,
        "task_md_chars": len(task_md),
        "warnings": warnings,
    }
    write_json(os.path.join(args.outdir, "summary.json"), summary)
    eprint("[extract] case=%s mode=%s materials=%d fulltexts=%d data=%d "
           "editable=%d workorders=%d warnings=%d"
           % (case_id, mode, len(materials), len(fulltexts),
              len(datafiles), len(editables), len(workorders),
              len(warnings)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
