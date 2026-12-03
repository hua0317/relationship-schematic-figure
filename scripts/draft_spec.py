#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Heuristic schematic-spec drafter (editable_relationship_schematic).

Mines the parsed corpus for a FIRST-DRAFT schematic_spec.json:
  - entities: ALL-CAPS tokens, "Title Case" multiword phrases, and
    quoted terms near role words (step/stage/phase/process/module);
  - relations: sentences containing exactly two known entities plus a
    trigger (sequence: then/followed by/after/next; cause: leads to/
    results in/causes/drives/produces; contains: consists of/includes/
    comprises); negated sentences are skipped;
  - every quote is copied verbatim from the corpus so the verification
    gate applies to drafts exactly as to curated specs.

The draft accelerates review and serves as budget fallback; it is NOT a
deliverable - the agent must curate every entity and relation.

Usage:
  python draft_spec.py --parsed /app/work/parsed --out /app/work/spec_draft.json
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, norm_text, read_json, read_text, write_json

CAPS_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,7}\b")
PHRASE_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[a-z][a-z\-]+){1,3})\b")
STOP_TOKENS = {"THE", "AND", "FOR", "WITH", "THIS", "THAT", "FROM",
               "INTO", "ARE", "WAS", "WERE", "HAS", "HAVE", "HAD",
               "NOT", "BUT", "ITS", "VIA", "FIG", "ET", "AL", "IN",
               "ON", "OF", "TO", "BY", "AT", "AS", "IS", "IT", "OR",
               "AN", "A", "WE"}
STOP_PHRASES = {"the", "this", "that", "these", "those", "figure",
                "table", "note", "however", "therefore", "in addition"}
NEG_RE = re.compile(r"\b(not|no|never|without|fail\w*|lack\w*|neither|"
                    r"unable|doesn'?t|don'?t|didn'?t|cannot|can'?t)\b",
                    re.IGNORECASE)
SEQ_RE = re.compile(r"\b(then|followed\s+by|afterwards?|next|"
                    r"subsequent\w*|finally)\b", re.IGNORECASE)
CAUSE_RE = re.compile(r"\b(leads?\s+to|results?\s+in|causes?|drives?|"
                      r"produces?|induces?|triggers?|enables?)\b",
                      re.IGNORECASE)
CONTAINS_RE = re.compile(r"\b(consists?\s+of|includes?|comprises?|"
                         r"composed\s+of|contains?)\b", re.IGNORECASE)
GROUP_RE = re.compile(r"\b(stage|phase|step|part|module|section)\s+"
                      r"(\d+|[IVX]+)\b", re.IGNORECASE)


def sentences(text):
    for s in re.split(r"(?<=[.!?。！？])\s+", text):
        s = s.strip()
        if 20 <= len(s) <= 600:
            yield s


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-entities", type=int, default=25)
    ap.add_argument("--max-edges", type=int, default=30)
    args = ap.parse_args(argv)

    mats = read_json(os.path.join(args.parsed, "materials.json"),
                     default=[]) or []
    sources = []
    for m in mats:
        p = m.get("extracted_to")
        if p and os.path.isfile(p) and m.get("role") in (
                "schematic_source_pdf", "schematic_source_text",
                "case", "workorder"):
            sources.append((os.path.basename(m.get("path") or p),
                            read_text(p, default="")))
    if not sources:
        eprint("[draft] no extracted sources found in %s" % args.parsed)
        return 2

    entities = {}
    edges = []
    groups = {}
    for base, text in sources:
        for sent in sentences(norm_text(text)):
            toks = [t for t in CAPS_RE.findall(sent)
                    if t not in STOP_TOKENS]
            for pm in PHRASE_RE.finditer(sent):
                ph = pm.group(1)
                if ph.lower().split()[0] not in STOP_PHRASES \
                        and len(ph) >= 8:
                    toks.append(ph)
            gm = GROUP_RE.search(sent)
            gid = None
            if gm:
                gname = "%s %s" % (gm.group(1).capitalize(),
                                   gm.group(2))
                gid = re.sub(r"[^a-z0-9]+", "-",
                             gname.lower()).strip("-")
                if gid not in groups:
                    groups[gid] = {"id": gid, "label": gname,
                                   "kind": "phase"}
            seen_here = []
            for t in toks:
                if t not in entities \
                        and len(entities) < args.max_entities:
                    eid = re.sub(r"[^a-z0-9]+", "-",
                                 t.lower()).strip("-")
                    if not eid or eid in {e["id"] for e
                                          in entities.values()}:
                        continue
                    entities[t] = {
                        "id": eid, "label": t,
                        "type": ("stage" if gid else "step"),
                        "group": gid,
                        "evidence": {"source_file": base,
                                     "locator": "draft:auto",
                                     "quote": sent[:240]},
                        "evidence_status": "material",
                        "_draft": True}
                if t in entities and t not in seen_here:
                    seen_here.append(t)
            if len(seen_here) == 2 and len(edges) < args.max_edges:
                if NEG_RE.search(sent):
                    continue
                if CAUSE_RE.search(sent):
                    typ = "cause"
                elif CONTAINS_RE.search(sent):
                    typ = "cause"
                elif SEQ_RE.search(sent):
                    typ = "sequence"
                else:
                    continue
                src, tgt = seen_here[0], seen_here[1]
                edges.append({
                    "id": "e%d" % (len(edges) + 1),
                    "source": entities[src]["id"],
                    "target": entities[tgt]["id"],
                    "type": typ,
                    "strength": "moderate",
                    "evidence": {"source_file": base,
                                 "locator": "draft:auto",
                                 "quote": sent[:240]},
                    "_draft": True})

    spec = {
        "title": "DRAFT schematic (agent review required)",
        "canvas": {"width": 1080, "direction": "LR",
                   "font_family": "Arial, Helvetica, sans-serif"},
        "groups": list(groups.values()),
        "entities": list(entities.values()),
        "relations": edges,
        "encoding": {},
        "notes": "AUTO-DRAFT from heuristic mining; agent MUST review/"
                 "correct every entity and relation before delivery; "
                 "negated sentences skipped conservatively",
    }
    write_json(args.out, spec)
    eprint("[draft] entities=%d relations=%d groups=%d -> %s"
           % (len(entities), len(edges), len(groups), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
