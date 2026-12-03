#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Final stage - assemble /app/output/result.json per the task contract.

The agent writes its answers into an answers file, then runs this script
to merge answers with the case's output_contract so that:

* case_id is always copied from /input/case.json;
* every field named by output_contract exists in the result (missing
  ones become null AND are listed under uncertainties - never dropped,
  never fabricated);
* status / evidence / sources / uncertainties / change_log are present.

answers.json schema (all keys optional except "result"):
{
  "status": "success" | "partial" | "failed" | "refused",
  "result": { "<contract field>": <value>, ... },
  "evidence": [
    {"claim": "...", "source_file": "paper.pdf", "page": 3,
     "locator": "Figure 2 legend", "quote": "verbatim snippet"}
  ],
  "uncertainties": ["what could not be determined and why", ...],
  "sources": ["file or artifact the deliverable relies on", ...],
  "human_confirm": ["items a human must confirm", ...],
  "notes": "free-text run notes",
  "change_log": [...]
}

Long deliverables must NOT be pasted into answers.json by hand (JSON
escaping of long text is the top truncation/corruption risk under tight
token budgets). Instead put a file reference as the field value and let
this script inline the real content:

  {"result": {"schematic_spec": "@file:/app/work/schematic_spec.json"}}

--include copies artifacts (SVG source, PNG/PDF exports, reports) next
to result.json so the output is self-contained and independently
reviewable. Binary artifacts are copied as-is.

Usage:
  python build_result.py --case /input/case.json \
      --answers /app/work/answers.json --outdir /app/output \
      [--include file ...]
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, read_text, write_json


def contract_fields(case):
    oc = case.get("output_contract") or case.get("output-contract") or {}
    if isinstance(oc, dict):
        return list(oc.keys())
    if isinstance(oc, list):
        fields = []
        for item in oc:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                fields.append(item.get("name") or item.get("field")
                              or item.get("key") or str(item))
        return [f for f in fields if f]
    if isinstance(oc, str):
        return [oc]
    return []


def inline_file_refs(result_fields, notes):
    for key, val in list(result_fields.items()):
        path = None
        if isinstance(val, str) and val.startswith("@file:"):
            path = val[len("@file:"):].strip()
        elif isinstance(val, dict) and "@file" in val:
            path = str(val["@file"]).strip()
        if not path:
            continue
        content = read_text(path, default="")
        if content:
            result_fields[key] = content
            notes.append("field '%s' inlined from %s (%d chars)"
                         % (key, path, len(content)))
        else:
            result_fields[key] = None
            notes.append("field '%s': @file target unreadable (%s) -> "
                         "null" % (key, path))
    return result_fields


def build(case_path, answers_path, outdir, includes=None):
    case = read_json(case_path, default={}) or {}
    answers = read_json(answers_path, default={}) or {}
    case_id = (case.get("case_id") or case.get("id")
               or case.get("caseId") or "unknown_case")
    fields = contract_fields(case)
    notes = []
    result_fields = inline_file_refs(dict(answers.get("result") or {}),
                                     notes)
    # case_id / status are top-level by design; mirror them into result{}
    result_fields.setdefault("case_id", case_id)
    missing = []
    for f in fields:
        if f in ("case_id", "status"):
            continue
        if f not in result_fields:
            result_fields[f] = None
            missing.append(f)
    uncertainties = list(answers.get("uncertainties") or [])
    if missing:
        uncertainties.append(
            "output_contract fields not provided by the agent and set to "
            "null: %s" % ", ".join(missing))
    status = answers.get("status") or ("partial" if missing else
                                       "success")
    evidence = answers.get("evidence") or []
    for ev in evidence:
        if isinstance(ev, dict) and not (
                ev.get("page") or ev.get("locator")
                or ev.get("source_file")):
            uncertainties.append(
                "evidence item without source locator: %s"
                % str(ev.get("claim", ev))[:120])
    os.makedirs(outdir, exist_ok=True)
    copied = []
    for src in includes or []:
        if os.path.isfile(src):
            dst = os.path.join(outdir, os.path.basename(src))
            shutil.copyfile(src, dst)
            copied.append(os.path.basename(src))
        else:
            notes.append("--include target missing, not copied: %s" % src)
    uncertainties.extend(n for n in notes if "->" in n or "missing" in n)
    final = {
        "case_id": case_id,
        "status": status,
        "result": result_fields,
        "evidence": evidence,
        "sources": answers.get("sources") or [],
        "uncertainties": uncertainties,
        "human_confirm": answers.get("human_confirm") or [],
        "notes": answers.get("notes") or "",
        "change_log": list(answers.get("change_log") or []) + [{
            "ts": now_iso(),
            "event": "result assembled by build_result.py",
            "answers_file": os.path.abspath(answers_path)
                            if answers_path else None,
            "inlined": [n for n in notes if n.startswith("field")],
            "copied_artifacts": copied,
        }],
    }
    # Hoist output_contract fields to the top level as well, so the
    # contract keys (e.g. editable_source, export_artifact, content_map,
    # compliance_checks, exceptions) are directly present in result.json;
    # result{} keeps the same values for structured review.
    result_fields.setdefault("status", status)
    for f in fields:
        if f in ("case_id", "status"):
            continue
        final.setdefault(f, result_fields.get(f))
    out_path = os.path.join(outdir, "result.json")
    write_json(out_path, final)
    return final, out_path


def main(argv):
    case = answers = outdir = None
    includes = []
    for i, a in enumerate(argv):
        if a == "--case" and i + 1 < len(argv):
            case = argv[i + 1]
        elif a == "--answers" and i + 1 < len(argv):
            answers = argv[i + 1]
        elif a == "--outdir" and i + 1 < len(argv):
            outdir = argv[i + 1]
        elif a == "--include" and i + 1 < len(argv):
            includes.append(argv[i + 1])
    if not (case and answers and outdir):
        eprint("usage: python build_result.py --case case.json "
               "--answers answers.json --outdir /app/output "
               "[--include file ...]")
        return 2
    final, out_path = build(case, answers, outdir, includes=includes)
    eprint("[result] case_id=%s status=%s fields=%d uncertainties=%d "
           "-> %s" % (final["case_id"], final["status"],
                      len(final["result"]), len(final["uncertainties"]),
                      out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
