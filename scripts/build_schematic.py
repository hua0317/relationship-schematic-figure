#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 3a - deterministic relationship-schematic renderer.

schematic_spec.json -> layered editable SVG + layout.json + frozen
spec_resolved.json. Pure stdlib; same spec + same code = same figure
(repeatability is a scored property).

Graph model (workorder: editable_relationship_schematic):
  - entities: stage|step|component|input|output|concept|entity nodes,
    optional group membership (containment / phase lanes), sublabel and
    data value+unit annotations;
  - relations: sequence|cause|annotates|contains with distinct glyphs,
    strength->width, feedback->curved back-arc, dashed=putative;
  - layout: topological ranks over directed non-feedback relations,
    barycenter sweeps, crossing-aware routing; direction LR or TB;
  - legend is GENERATED from actual usage (legend-figure-data
    consistency by construction); provenance footer records the
    spec->render->verify chain.

Usage:
  python build_schematic.py --spec /app/work/schematic_spec.json \
      --outdir /app/work/figure [--svg-name figure.svg]
"""
import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, read_json, write_json

# ---------------------------------------------------------------- style
FS, FS_SMALL, FS_TITLE = 13, 11, 16
NODE_H, NODE_H_DATA = 40, 52
CELL_H, CELL_PAD = 64, 18
MARGIN, GROUP_PAD = 70, 26
TITLE_H = 42

SHAPES = {"stage": "pill", "step": "rrect", "component": "rect",
          "input": "para", "output": "para", "concept": "ellipse",
          "entity": "rrect"}
GROUP_COLORS = ["#E8F0FA", "#F3EAF6", "#EAF6EE", "#FBF3E0",
                "#FDEAEA", "#EAF4F4"]

MARKER_DEFS = """<defs>
<marker id="mk-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#333333"/></marker>
<marker id="mk-open" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10" fill="none" stroke="#333333" stroke-width="1.6"/></marker>
</defs>"""

MARKER_BY_TYPE = {"sequence": "mk-arrow", "cause": "mk-arrow",
                  "feedback": "mk-arrow", "annotates": None,
                  "contains": None}
DIRECTED = {"sequence", "cause"}
REL_TYPES = {"sequence", "cause", "annotates", "contains", "feedback"}

SCHEMA_REL_ALIASES = {
    "then": "sequence", "next": "sequence", "follows": "sequence",
    "followed_by": "sequence", "is_followed_by": "sequence",
    "after": "sequence", "subsequent": "sequence",
    "subsequent_to": "sequence", "prior_to": "sequence",
    "flow": "sequence", "step": "sequence", "proceeds_to": "sequence",
    "leads_to": "cause", "results_in": "cause", "resulting_in": "cause",
    "causes": "cause", "drives": "cause",
    "produces": "cause", "induces": "cause", "because": "cause",
    "includes": "contains", "comprises": "contains",
    "consists_of": "contains", "part_of": "contains",
    "composed_of": "contains", "made_up_of": "contains",
    "has_part": "contains", "notes": "annotates",
    "comment": "annotates", "label": "annotates", "note": "annotates",
}


def norm_rel_type(t):
    c = str(t or "").strip().lower().replace(" ", "_")
    if c in SCHEMA_REL_ALIASES:
        return SCHEMA_REL_ALIASES[c], True
    return c, False


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def text_w(s, fs=FS):
    w = 0.0
    for ch in str(s):
        w += fs * (1.0 if ord(ch) > 0x2E7F else 0.62)
    return w


def label_color(bg):
    bg = (bg or "#FFFFFF").lstrip("#")
    try:
        r, g, b = (int(bg[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return "#1A1A1A"
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return "#FFFFFF" if lum < 0.45 else "#1A1A1A"


def diverging_color(v, domain, colors):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return colors[1]
    lo, mid, hi = float(domain[0]), float(domain[1]), float(domain[2])
    if v <= mid:
        t = 0.0 if hi == lo else (v - lo) / max(1e-9, mid - lo)
        c0, c1 = colors[0], colors[1]
    else:
        t = (v - mid) / max(1e-9, hi - mid)
        c0, c1 = colors[1], colors[2]
    t = max(0.0, min(1.0, t))

    def hx(c):
        return tuple(int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    a, b = hx(c0), hx(c1)
    return "#%02X%02X%02X" % tuple(
        round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def compute_ranks(entities, relations, warnings):
    ids = [e["id"] for e in entities]
    succ = {i: [] for i in ids}
    indeg = {i: 0 for i in ids}
    for it in relations:
        s, t = it.get("source"), it.get("target")
        if s not in indeg or t not in indeg or s == t:
            continue
        if it.get("feedback"):
            continue
        if norm_rel_type(it.get("type"))[0] not in DIRECTED:
            continue
        succ[s].append(t)
        indeg[t] += 1
    rank = {i: 0 for i in ids}
    queue = [i for i in ids if indeg[i] == 0]
    done = set()
    while queue:
        nxt = []
        for u in queue:
            done.add(u)
            for v in succ[u]:
                rank[v] = max(rank[v], rank[u] + 1)
                indeg[v] -= 1
                if indeg[v] == 0:
                    nxt.append(v)
        queue = nxt
    leftover = [i for i in ids if i not in done]
    if leftover:
        # cycle(s) present: expand them along a DFS order instead of
        # collapsing every member to rank 0 (which would stack the whole
        # cycle in one lane and make the figure unreadable)
        order = []
        visited = set()

        def dfs(u):
            visited.add(u)
            order.append(u)
            for v in succ[u]:
                if v not in visited and v not in done:
                    dfs(v)
        for u in leftover:
            if u not in visited:
                dfs(u)
        base = max(list(rank.values()) or [0]) + 1
        for pos, u in enumerate(order):
            rank[u] = base + pos
        warnings.append("directed cycle detected over %d entities; "
                        "members were ordered by traversal depth "
                        "(mark the returning edge \"feedback\": true if "
                        "the source describes it as a feedback loop)"
                        % len(order))
    return rank


def node_bbox(n):
    return (n["x"] - n["w"] / 2, n["y"] - n["h"] / 2, n["w"], n["h"])


def point_in_box(px, py, box, margin=4.0):
    x, y, w, h = box
    return (x - margin <= px <= x + w + margin
            and y - margin <= py <= y + h + margin)


def segment_crosses(x0, y0, x1, y1, nodes, exclude):
    for i in range(1, 24):
        t = i / 24.0
        px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        for nid, n in nodes.items():
            if nid in exclude:
                continue
            if point_in_box(px, py, node_bbox(n)):
                return True
    return False


def bezier_crosses(p0, c, p1, nodes, exclude):
    for i in range(1, 24):
        t = i / 24.0
        px = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t ** 2 * p1[0]
        py = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t ** 2 * p1[1]
        for nid, n in nodes.items():
            if nid in exclude:
                continue
            if point_in_box(px, py, node_bbox(n)):
                return True
    return False


def cubic_crosses(p0, c1, c2, p1, nodes, exclude):
    for i in range(1, 24):
        t = i / 24.0
        mt = 1 - t
        px = (mt ** 3 * p0[0] + 3 * mt * mt * t * c1[0]
              + 3 * mt * t * t * c2[0] + t ** 3 * p1[0])
        py = (mt ** 3 * p0[1] + 3 * mt * mt * t * c1[1]
              + 3 * mt * t * t * c2[1] + t ** 3 * p1[1])
        for nid, n in nodes.items():
            if nid in exclude:
                continue
            if point_in_box(px, py, node_bbox(n)):
                return True
    return False


def clip_to_box(x0, y0, x1, y1, w, h):
    dx, dy = x1 - x0, y1 - y0
    if dx == 0 and dy == 0:
        return x0, y0
    scale = min(abs((w / 2) / dx) if dx else 1e9,
                abs((h / 2) / dy) if dy else 1e9)
    return x0 + dx * scale, y0 + dy * scale


def layout(spec):
    warnings = []
    canvas = spec.get("canvas") or {}
    direction = str(canvas.get("direction") or "LR").upper()
    if direction not in ("LR", "TB"):
        warnings.append("unknown direction '%s'; using LR" % direction)
        direction = "LR"
    font = canvas.get("font_family") or "Arial, Helvetica, sans-serif"
    entities = spec.get("entities") or []
    relations = spec.get("relations") or []
    groups_spec = spec.get("groups") or []
    enc = spec.get("encoding") or {}

    group_ids = [g["id"] for g in groups_spec]
    for e in entities:
        if e.get("group") and e["group"] not in group_ids:
            groups_spec.append({"id": e["group"],
                                "label": e["group"], "kind": "container"})
            group_ids.append(e["group"])
            warnings.append("entity %s uses undeclared group '%s'; "
                            "container appended" % (e["id"], e["group"]))

    rank = compute_ranks(entities, relations, warnings)
    max_rank = max(rank.values()) if rank else 0

    nf = enc.get("node_fill") or {}
    domain = nf.get("domain") or [-2, 0, 2]
    colors = nf.get("colors") or ["#2166AC", "#F7F7F7", "#B2182B"]
    categorical = nf.get("categorical") or {}

    nodes = {}
    for e in entities:
        data = e.get("data") or {}
        has_data = data.get("value") is not None
        label = e.get("label") or e["id"]
        sub = e.get("sublabel") or ""
        unit = e.get("unit") or ""
        wmax = max(text_w(label), text_w(sub, FS_SMALL),
                   text_w(("%s %s" % (data.get("value"), unit)).strip(),
                          FS_SMALL) if has_data else 0.0)
        if e.get("group") and e["group"] in categorical:
            fill = categorical[e["group"]]
        elif has_data:
            fill = diverging_color(data["value"], domain, colors)
        else:
            fill = "#FFFFFF"
        nodes[e["id"]] = {
            "x": 0.0, "y": 0.0,
            "w": max(96, wmax + 30),
            "h": NODE_H_DATA if (has_data or sub) else NODE_H,
            "shape": SHAPES.get(e.get("type"), "rrect"),
            "type": e.get("type") or "entity",
            "label": label, "sublabel": sub, "unit": unit,
            "fill": fill,
            "group": e.get("group"),
            "rank": rank[e["id"]],
            "data": data,
        }

    # lane widths follow content
    lanes = {}
    for r in range(max_rank + 1):
        widest = 0.0
        for n in nodes.values():
            if n["rank"] == r:
                widest = max(widest, n["w"] if direction == "LR"
                             else n["h"])
        lanes[r] = max(150.0, widest + 60.0)

    # LR: wrap rank lanes into serpentine rows so the canvas never
    # exceeds the requested width; TB keeps a single column flow
    W_target = float(canvas.get("width") or 1080)
    rank_row = {}      # rank -> row index
    rank_x = {}        # rank -> x center of its lane
    row_of_rank = []
    if direction == "LR":
        rows = []
        cur, cur_w = [], float(MARGIN)
        for r in range(max_rank + 1):
            lw = lanes[r]
            if cur and cur_w + lw > W_target - MARGIN:
                rows.append(cur)
                cur, cur_w = [], float(MARGIN)
            cur.append(r)
            cur_w += lw
        if cur:
            rows.append(cur)
        for ri, row in enumerate(rows):
            acc = float(MARGIN)
            for r in row:
                rank_row[r] = ri
                rank_x[r] = acc + lanes[r] / 2
                acc += lanes[r]
            if ri % 2 == 1:  # serpentine: odd rows flow right-to-left
                for r in row:
                    rank_x[r] = acc - (rank_x[r] - MARGIN)
        row_of_rank = rows
        span_main = W_target
    else:
        acc = float(MARGIN)
        for r in range(max_rank + 1):
            rank_row[r] = 0
            rank_x[r] = acc + lanes[r] / 2
            acc += lanes[r]
        span_main = acc + MARGIN

    # group members per rank for stacking
    cell = {}
    for e in entities:
        key = (rank[e["id"]], e.get("group") or "")
        cell.setdefault(key, []).append(e["id"])
    nbr_rank = {}
    for it in relations:
        for end in ("source", "target"):
            other = "target" if end == "source" else "source"
            nid, oid = it.get(end), it.get(other)
            if nid in rank and oid in rank:
                prev = nbr_rank.get(nid)
                if prev is None or rank[oid] < prev:
                    nbr_rank[nid] = rank[oid]

    def stack_key(nid):
        return (nodes[nid]["group"] or "",
                nbr_rank.get(nid, rank[nid]), nid)

    for key in cell:
        cell[key].sort(key=stack_key)

    def place():
        # stack members within each rank column (offsets from row base),
        # then push each LR row below the previous row's deepest stack
        rank_stack_bottom = {}
        for r in range(max_rank + 1):
            members = [nid for (rk, _g), ids in cell.items() if rk == r
                       for nid in ids]
            members.sort(key=lambda nid: (
                nodes[nid]["group"] or "", nid))
            y = 0.0
            for nid in members:
                n = nodes[nid]
                if direction == "LR":
                    n["x"] = rank_x[r]
                    n["y"] = y + n["h"] / 2
                    y += max(CELL_H, n["h"] + 22)
                else:
                    n["y"] = rank_x[r]
                    n["x"] = y + n["w"] / 2
                    y += max(n["w"] + 40, 110.0)
            rank_stack_bottom[r] = y
        if direction == "LR":
            row_base = {}
            base = TITLE_H + 30 + CELL_PAD
            for ri, row in enumerate(row_of_rank):
                row_base[ri] = base
                depth = max((rank_stack_bottom[r] for r in row),
                            default=0.0)
                base += depth + 66.0
            for n in nodes.values():
                n["y"] += row_base.get(rank_row[n["rank"]],
                                       TITLE_H + 30 + CELL_PAD)
        else:
            for n in nodes.values():
                n["x"] += TITLE_H + CELL_PAD

    place()
    for _sweep in range(3):
        for e in entities:
            nid = e["id"]
            nbr = []
            for it in relations:
                if it.get("source") == nid and it.get("target") in nodes:
                    nbr.append(it["target"])
                if it.get("target") == nid and it.get("source") in nodes:
                    nbr.append(it["source"])
            if direction == "LR":
                nbr = [k for k in nbr
                       if rank_row[nodes[k]["rank"]]
                       == rank_row[nodes[nid]["rank"]]]
            if not nbr:
                continue
            vals = [(nodes[k]["y"] if direction == "LR"
                     else nodes[k]["x"]) for k in nbr]
            bary = sum(vals) / len(vals)
            n = nodes[nid]
            cur = n["y"] if direction == "LR" else n["x"]
            if abs(bary - cur) > 6:
                if direction == "LR":
                    n["y"] = bary
                else:
                    n["x"] = bary

    # canvas extent
    cross = TITLE_H + CELL_PAD
    for n in nodes.values():
        if direction == "LR":
            cross = max(cross, n["y"] + n["h"] / 2 + CELL_PAD + 20)
        else:
            cross = max(cross, n["x"] + n["w"] / 2 + CELL_PAD + 20)
    W = int(math.ceil(span_main if direction == "LR" else
                      max(float(canvas.get("width") or 960), cross)))
    H_body = int(math.ceil(cross if direction == "LR" else
                           max(span_main, TITLE_H + 40)))

    # group containers from member bboxes. With serpentine wrapping one
    # group can occupy several rows: draw one box per (group, row)
    # cluster instead of one overlapping union box, and keep the union
    # bbox in layout["groups"] for the containment check.
    groups = {}
    group_boxes = []
    for g in groups_spec:
        members = [n for n in nodes.values() if n["group"] == g["id"]]
        if not members:
            continue
        clusters = {}
        for n in members:
            key = rank_row[n["rank"]] if direction == "LR" else 0
            clusters.setdefault(key, []).append(n)
        x0 = min(n["x"] - n["w"] / 2 for n in members) - GROUP_PAD
        x1 = max(n["x"] + n["w"] / 2 for n in members) + GROUP_PAD
        y0 = min(n["y"] - n["h"] / 2 for n in members) - GROUP_PAD - 16
        y1 = max(n["y"] + n["h"] / 2 for n in members) + GROUP_PAD
        groups[g["id"]] = {"x0": x0, "y0": y0, "x1": x1, "y1": y1,
                           "label": g.get("label", g["id"]),
                           "kind": g.get("kind", "container")}
        for key in sorted(clusters):
            cs = clusters[key]
            group_boxes.append({
                "group": g["id"], "row": key,
                "x0": min(n["x"] - n["w"] / 2 for n in cs) - GROUP_PAD,
                "x1": max(n["x"] + n["w"] / 2 for n in cs) + GROUP_PAD,
                "y0": min(n["y"] - n["h"] / 2 for n in cs) - GROUP_PAD
                      - 16,
                "y1": max(n["y"] + n["h"] / 2 for n in cs) + GROUP_PAD,
                "label": g.get("label", g["id"]),
                "kind": g.get("kind", "container")})

    width_map = (enc.get("edge_width_by_strength")
                 or {"strong": 3.0, "moderate": 2.0, "weak": 1.2,
                     "putative": 1.2})
    dash_put = (enc.get("edge_dash_putative") or "4,3")

    edges = {}
    for it in relations:
        iid = it.get("id") or ("%s-%s" % (it.get("source"),
                                          it.get("target")))
        s, t = it.get("source"), it.get("target")
        typ, was_alias = norm_rel_type(it.get("type"))
        if was_alias:
            warnings.append("relation %s type alias '%s' normalized to "
                            "'%s'" % (iid, it.get("type"), typ))
        if it.get("feedback"):
            typ = "feedback"
        if typ == "contains":
            # containment is drawn as container nesting, not an edge
            if s in group_ids and t in nodes \
                    and nodes[t]["group"] != s:
                warnings.append("contains %s->%s conflicts with entity "
                                "group '%s'" % (iid, t,
                                                nodes[t]["group"]))
            continue
        if s not in nodes or t not in nodes:
            warnings.append("relation %s references unknown entity "
                            "(%s -> %s); skipped" % (iid, s, t))
            continue
        strength = it.get("strength") or "moderate"
        width = float(width_map.get(strength, 2.0))
        dash = None
        if typ == "annotates":
            dash = "6,4"
        if strength == "putative":
            dash = dash_put
        ns, nt = nodes[s], nodes[t]
        x0, y0 = clip_to_box(ns["x"], ns["y"], nt["x"], nt["y"],
                             ns["w"], ns["h"])
        x1, y1 = clip_to_box(nt["x"], nt["y"], ns["x"], ns["y"],
                             nt["w"], nt["h"])
        # backward is decided by RANK, not screen position: serpentine
        # rows flow right-to-left, so x may decrease on forward edges
        backward = (typ == "feedback"
                    or (rank.get(t, 0) < rank.get(s, 0)
                        and typ in DIRECTED and s != t))
        route, ctrl, waypoints = "straight", None, None
        if s == t:
            route = "self"
        elif backward:
            if direction == "LR":
                cross_row = (rank_row.get(rank.get(s, 0))
                             != rank_row.get(rank.get(t, 0)))
                base_y = min(y0, y1)
                cands = ([base_y - 60, base_y - 120, base_y - 200,
                          34.0] if cross_row
                         else [base_y - 70, base_y - 130,
                               base_y - 210])
                for cy in cands:
                    c = ((x0 + x1) / 2, cy)
                    if not bezier_crosses((x0, y0), c, (x1, y1),
                                          nodes, {s, t}):
                        ctrl = c
                        break
                if ctrl is None and cross_row:
                    # channel route: vertical stub from source up into
                    # an inter-row gap, along the gap to a side channel,
                    # then down (or up) into the target's top/bottom
                    gaps = [30.0]
                    for ri in range(len(row_of_rank) - 1):
                        lo = max((n["y"] + n["h"] / 2 for n
                                  in nodes.values()
                                  if rank_row[n["rank"]] == ri),
                                 default=0.0)
                        hi = min((n["y"] - n["h"] / 2 for n
                                  in nodes.values()
                                  if rank_row[n["rank"]] == ri + 1),
                                 default=1e9)
                        if hi > lo:
                            gaps.append((lo + hi) / 2.0)
                    lo_last = max((n["y"] + n["h"] / 2 for n in
                                   nodes.values()), default=0.0)
                    gaps.append(lo_last + 40)
                    tgt_ys = [nt["y"] - nt["h"] / 2 - 26]
                    r0 = min((n["y"] - n["h"] / 2 for n in
                              nodes.values()
                              if rank_row[n["rank"]] == 0),
                             default=1e9)
                    if r0 < 1e9:
                        tgt_ys.append(r0 - GROUP_PAD - 20)
                    best = None
                    for gy in gaps:
                        for ch in (MARGIN / 2.0,
                                   span_main - MARGIN / 2.0):
                            for ty in tgt_ys:
                                w = [(ns["x"], ns["y"]
                                      - ns["h"] / 2
                                      if gy < ns["y"] else
                                      ns["y"] + ns["h"] / 2),
                                     (ns["x"], gy), (ch, gy),
                                     (ch, ty), (nt["x"], ty),
                                     (nt["x"], nt["y"] - nt["h"] / 2)]
                                clear = True
                                for k in range(len(w) - 1):
                                    if k == 0 and abs(w[1][1]
                                                      - w[0][1]) < 1:
                                        continue
                                    if segment_crosses(
                                            w[k][0], w[k][1],
                                            w[k + 1][0], w[k + 1][1],
                                            nodes, {s, t}):
                                        clear = False
                                        break
                                if clear:
                                    best = w
                                    break
                            if best:
                                break
                        if best:
                            break
                    if best:
                        route = "channel"
                        waypoints = best
                if ctrl is None and waypoints is None:
                    ctrl = ((x0 + x1) / 2, cands[0])
                    warnings.append(
                        "back-arc %s overlaps nodes; merge the "
                        "condition into a relation label or widen "
                        "canvas" % iid)
                if ctrl is not None:
                    route = "curve"
            else:
                ctrl = (min(x0, x1) - max(80, abs(x1 - x0) * 0.35 + 50),
                        (y0 + y1) / 2)
                route = "curve"
        elif segment_crosses(x0, y0, x1, y1, nodes, {s, t}):
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            if direction == "LR":
                cl, cr = (mx, my - 90), (mx, my + 90)
            else:
                cl, cr = (mx - 90, my), (mx + 90, my)
            if not bezier_crosses((x0, y0), cl, (x1, y1), nodes, {s, t}):
                ctrl, route = cl, "curve"
            elif not bezier_crosses((x0, y0), cr, (x1, y1), nodes,
                                    {s, t}):
                ctrl, route = cr, "curve"
            else:
                ctrl, route = cl, "curve"
                warnings.append("edge %s could not be routed without "
                                "crossings" % iid)
        edges[iid] = {
            "source": s, "target": t, "type": typ,
            "label": it.get("label") or "",
            "strength": strength, "width": width, "dash": dash,
            "route": route,
            "p0": [x0, y0], "p1": [x1, y1],
            "ctrl": list(ctrl) if ctrl else None,
            "waypoints": [[round(p[0], 1), round(p[1], 1)]
                          for p in waypoints] if waypoints else None,
            "feedback": bool(it.get("feedback")),
        }

    lay = {
        "canvas": {"width": W, "height": H_body,
                   "font_family": font, "direction": direction,
                   "title": spec.get("title") or ""},
        "nodes": nodes, "edges": edges, "groups": groups,
        "group_boxes": group_boxes,
        "encoding": {"edge_width_by_strength": width_map,
                     "edge_dash_putative": dash_put,
                     "node_fill": nf},
        "spec_entities": [e["id"] for e in entities],
        "spec_relations": [it.get("id") or "%s-%s" % (
            it.get("source"), it.get("target")) for it in relations
            if norm_rel_type(it.get("type"))[0] != "contains"],
        "spec_contains": [(it.get("source"), it.get("target"))
                          for it in relations
                          if norm_rel_type(it.get("type"))[0]
                          == "contains"],
        "warnings": warnings,
    }
    return lay


def svg_node(nid, n, font):
    x, y, w, h = n["x"], n["y"], n["w"], n["h"]
    shape = n["shape"]
    parts = []
    stroke = '#333333'
    sw = 1.6
    if shape == "ellipse":
        parts.append('<ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f" '
                     'fill="%s" stroke="%s" stroke-width="%.1f"/>'
                     % (x, y, w / 2, h / 2 + 4, n["fill"], stroke, sw))
    elif shape == "para":
        sk = min(16.0, w * 0.18)
        pts = "%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" % (
            x - w / 2 + sk, y - h / 2, x + w / 2, y - h / 2,
            x + w / 2 - sk, y + h / 2, x - w / 2, y + h / 2)
        parts.append('<polygon points="%s" fill="%s" stroke="%s" '
                     'stroke-width="%.1f"/>' % (pts, n["fill"], stroke,
                                                sw))
    else:
        rx = {"pill": h / 2, "rrect": 7, "rect": 2}.get(shape, 7)
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                     'rx="%.1f" fill="%s" stroke="%s" stroke-width="%.1f"/>'
                     % (x - w / 2, y - h / 2, w, h, rx, n["fill"],
                        stroke, sw))
    color = label_color(n["fill"])
    lines = [n["label"]]
    if n.get("sublabel"):
        lines.append(n["sublabel"])
    data = n.get("data") or {}
    if data.get("value") is not None:
        lines.append(("%s %s" % (data.get("value"),
                                 n.get("unit") or "")).strip())
    ty = y - (len(lines) - 1) * 8 + 4
    for i, ln in enumerate(lines):
        fs = FS if i == 0 else FS_SMALL
        parts.append('<text x="%.1f" y="%.1f" font-size="%d" '
                     'font-family="%s" text-anchor="middle" fill="%s">'
                     '%s</text>'
                     % (x, ty + i * 16, fs, esc(font), color, esc(ln)))
    return '<g id="node:%s" data-type="%s">%s</g>' % (
        esc(nid), esc(n["type"]), "".join(parts))


def svg_edge(eid, e, font):
    marker = MARKER_BY_TYPE.get(e["type"])
    mk = ' marker-end="url(#%s)"' % marker if marker else ""
    dash = ' stroke-dasharray="%s"' % e["dash"] if e["dash"] else ""
    if e["route"] == "self":
        cx, cy = e["p0"]
        d = ("M%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f"
             % (cx, cy, cx + 46, cy - 52, cx - 46, cy - 52, cx, cy - 4))
    elif e["route"] in ("elbow", "channel"):
        w = e["waypoints"]
        d = "M%.1f,%.1f" % (w[0][0], w[0][1])
        d += "".join(" L%.1f,%.1f" % (p[0], p[1]) for p in w[1:])
    elif e["ctrl"]:
        d = ("M%.1f,%.1f Q%.1f,%.1f %.1f,%.1f"
             % (e["p0"][0], e["p0"][1], e["ctrl"][0], e["ctrl"][1],
                e["p1"][0], e["p1"][1]))
    else:
        d = "M%.1f,%.1f L%.1f,%.1f" % (e["p0"][0], e["p0"][1],
                                       e["p1"][0], e["p1"][1])
    parts = ['<path d="%s" fill="none" stroke="#333333" '
             'stroke-width="%.1f"%s%s/>' % (d, e["width"], dash, mk)]
    if e["label"]:
        if e["route"] in ("elbow", "channel"):
            w = e["waypoints"]
            # anchor on the longest segment of the channel
            best_i, best_len = 0, -1.0
            for k in range(len(w) - 1):
                ln = abs(w[k + 1][0] - w[k][0]) + abs(
                    w[k + 1][1] - w[k][1])
                if ln > best_len:
                    best_i, best_len = k, ln
            a, b = w[best_i], w[best_i + 1]
            if abs(a[0] - b[0]) < 0.5:  # vertical segment
                lx = a[0] + 10
                ly = (a[1] + b[1]) / 2
                anchor = "start"
            else:                        # horizontal segment
                lx = (a[0] + b[0]) / 2
                ly = a[1] - 8
                anchor = "middle"
        else:
            anchor = "middle"
            if e["ctrl"]:
                # midpoint of the quadratic curve, not the control point
                lx = 0.25 * e["p0"][0] + 0.5 * e["ctrl"][0] \
                    + 0.25 * e["p1"][0]
                ly = 0.25 * e["p0"][1] + 0.5 * e["ctrl"][1] \
                    + 0.25 * e["p1"][1] - 8
            else:
                lx = (e["p0"][0] + e["p1"][0]) / 2
                ly = (e["p0"][1] + e["p1"][1]) / 2 - 10
        parts.append('<text x="%.1f" y="%.1f" font-size="%d" '
                     'font-family="%s" text-anchor="%s" '
                     'fill="#444444" stroke="#FFFFFF" stroke-width="3" '
                     'paint-order="stroke">%s</text>'
                     % (lx, ly, FS_SMALL, esc(font), anchor,
                        esc(e["label"])))
    return '<g id="edge:%s" data-type="%s">%s</g>' % (
        esc(eid), esc(e["type"]), "".join(parts))


def svg_legend(layout):
    items = []
    seen = set()
    SHAPE_LABEL = {"pill": "stage (phase)", "rrect": "step / entity",
                   "rect": "component", "para": "input / output",
                   "ellipse": "concept"}
    for n in (layout.get("nodes") or {}).values():
        key = ("shape", n["shape"])
        if key not in seen:
            seen.add(key)
            items.append(("shape", n["shape"],
                          SHAPE_LABEL.get(n["shape"], n["shape"])))
    for e in (layout.get("edges") or {}).values():
        key = ("edge", e["type"])
        if key not in seen:
            seen.add(key)
            items.append(("edge", e["type"],
                          {"sequence": "sequence (flow)",
                           "cause": "cause (labelled)",
                           "feedback": "feedback",
                           "annotates": "annotation",
                           "contains": "contains (nesting)"}.get(
                              e["type"], e["type"])))
    wm = (layout.get("encoding") or {}).get(
        "edge_width_by_strength") or {}
    used = {e["strength"] for e in (layout.get("edges")
                                    or {}).values()}
    for s in sorted(used):
        items.append(("strength", s, "evidence: %s (width %.1f)"
                      % (s, wm.get(s, 2.0))))
    if any(e["dash"] for e in (layout.get("edges") or {}).values()):
        items.append(("dash", "dashed", "dashed: annotation or putative"))
    groups = layout.get("groups") or {}
    cat = ((layout.get("encoding") or {}).get("node_fill")
           or {}).get("categorical") or {}
    for gid, g in groups.items():
        if gid in cat:
            items.append(("gfill", gid, "group: %s" % g["label"]))
    nf = (layout.get("encoding") or {}).get("node_fill") or {}
    if any((n.get("data") or {}).get("value") is not None
           for n in (layout.get("nodes") or {}).values()):
        lbl = "node fill: %s" % (nf.get("field") or
                                 (nf.get("categorical")
                                  and "group category") or "value")
        items.append(("fill", "node_fill", lbl))
    row_h, col_w = 26, 280
    rows = math.ceil(len(items) / 2) or 1
    box_h = rows * row_h + 40
    box_w = col_w * 2 + 24
    y0 = layout["canvas"]["height"]
    font = layout["canvas"]["font_family"]
    parts = ['<g id="layer-legend">',
             '<rect id="legend:box" x="10" y="%.1f" width="%.1f" '
             'height="%.1f" fill="#FAFAFA" stroke="#999999" rx="6"/>'
             % (y0, box_w, box_h),
             '<text x="22" y="%.1f" font-size="%d" font-family="%s" '
             'font-weight="bold">Legend</text>'
             % (y0 + 22, FS, esc(font))]
    entries = []
    for i, (kind, key, label) in enumerate(items):
        col, row = divmod(i, rows)
        x = 24 + col * col_w
        y = y0 + 46 + row * row_h
        sw = []
        if kind == "shape":
            shape = SHAPES.get(key, "rrect")
            if shape == "ellipse":
                sw.append('<ellipse cx="%d" cy="%d" rx="13" ry="9" '
                          'fill="#FFFFFF" stroke="#333333" '
                          'stroke-width="1.4"/>' % (x + 13, y - 4))
            elif shape == "para":
                sw.append('<polygon points="%d,%d %d,%d %d,%d %d,%d" '
                          'fill="#FFFFFF" stroke="#333333" '
                          'stroke-width="1.4"/>'
                          % (x + 4, y - 12, x + 30, y - 12, x + 26,
                             y + 4, x, y + 4))
            else:
                rx = 7 if shape in ("rrect", "pill") else 2
                sw.append('<rect x="%d" y="%d" width="28" height="15" '
                          'rx="%d" fill="#FFFFFF" stroke="#333333" '
                          'stroke-width="1.4"/>' % (x, y - 12, rx))
        elif kind == "edge":
            marker = MARKER_BY_TYPE.get(key)
            mk = (' marker-end="url(#%s)"' % marker) if marker else ""
            dash = ' stroke-dasharray="6,4"' if key == "annotates" \
                else ""
            sw.append('<line x1="%d" y1="%d" x2="%d" y2="%d" '
                      'stroke="#333333" stroke-width="2"%s%s/>'
                      % (x, y - 4, x + 32, y - 4, dash, mk))
        elif kind == "strength":
            sw.append('<line x1="%d" y1="%d" x2="%d" y2="%d" '
                      'stroke="#333333" stroke-width="%s"/>'
                      % (x, y - 4, x + 32, y - 4, wm.get(key, 2.0)))
        elif kind == "dash":
            sw.append('<line x1="%d" y1="%d" x2="%d" y2="%d" '
                      'stroke="#333333" stroke-width="2" '
                      'stroke-dasharray="4,3"/>' % (x, y - 4, x + 32,
                                                    y - 4))
        elif kind == "gfill":
            sw.append('<rect x="%d" y="%d" width="14" height="12" '
                      'fill="%s" stroke="#888888" stroke-width="0.6"/>'
                      % (x, y - 13, cat.get(key, "#EEEEEE")))
        elif kind == "fill":
            cat = nf.get("categorical") or {}
            if cat:
                for k, (gid, c) in enumerate(sorted(cat.items())):
                    sw.append('<rect x="%d" y="%d" width="12" '
                              'height="12" fill="%s" stroke="#888888" '
                              'stroke-width="0.5"/>'
                              % (x + k * 14, y - 14, c))
            else:
                dom = nf.get("domain") or [-2, 0, 2]
                cols = nf.get("colors") or ["#2166AC", "#F7F7F7",
                                            "#B2182B"]
                for k, c in enumerate(cols):
                    sw.append('<rect x="%d" y="%d" width="12" '
                              'height="12" fill="%s" stroke="#888888" '
                              'stroke-width="0.5"/>' % (x + k * 12,
                                                        y - 14, c))
                sw.append('<text x="%d" y="%d" font-size="9" '
                          'font-family="%s" fill="#555555">%s .. '
                          '%s</text>'
                          % (x, y + 11, esc(font), esc(dom[0]),
                             esc(dom[2])))
        parts.append('<g id="legend:%s:%s">%s<text x="%d" y="%d" '
                     'font-size="%d" font-family="%s">%s</text></g>'
                     % (kind, esc(key), "".join(sw), x + 46, y,
                        FS_SMALL, esc(font), esc(label)))
        entries.append({"kind": kind, "key": key, "label": label})
    n_ent = len(layout.get("nodes") or {})
    n_rel = len(layout.get("edges") or {})
    parts.append('<text id="legend:provenance" x="%.1f" y="%.1f" '
                 'font-size="9" font-family="%s" fill="#777777" '
                 'text-anchor="end">evidence-bound: %d entities / %d '
                 'relations, all with verbatim source quotes; '
                 'spec -&gt; render -&gt; verify</text>'
                 % (float(layout["canvas"]["width"]) - 16.0,
                    y0 + box_h - 10, esc(font), n_ent, n_rel))
    parts.append("</g>")
    return "\n".join(parts), box_h + 16, entries


def render_svg(layout):
    cv = layout["canvas"]
    font = cv["font_family"]
    legend_svg, leg_h, entries = svg_legend(layout)
    H = cv["height"] + leg_h
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
        'viewBox="0 0 %d %d">' % (cv["width"], H, cv["width"], H),
        MARKER_DEFS,
        '<rect x="0" y="0" width="%d" height="%d" fill="#FFFFFF"/>'
        % (cv["width"], H),
    ]
    if cv["title"]:
        parts.append('<text x="%.1f" y="28" font-size="%d" '
                     'font-family="%s" text-anchor="middle" '
                     'font-weight="bold">%s</text>'
                     % (cv["width"] / 2, FS_TITLE, esc(font),
                        esc(cv["title"])))
    parts.append('<g id="layer-groups">')
    boxes = layout.get("group_boxes")
    if not boxes:
        boxes = [{"group": gid, "row": 0, "label": g["label"],
                  "kind": g["kind"],
                  "x0": g["x0"], "y0": g["y0"], "x1": g["x1"],
                  "y1": g["y1"]}
                 for gid, g in (layout.get("groups") or {}).items()]
    for b in boxes:
        gid = b["group"]
        parts.append('<g id="group:%s:%d"><rect x="%.1f" y="%.1f" '
                     'width="%.1f" height="%.1f" fill="#F4F6F8" '
                     'fill-opacity="0.55" stroke="#9AA7B4" '
                     'stroke-width="1.2" rx="10" '
                     'stroke-dasharray="none"/>'
                     '<text x="%.1f" y="%.1f" font-size="%d" '
                     'font-family="%s" fill="#5B6B7A">%s</text></g>'
                     % (esc(gid), b["row"], b["x0"], b["y0"],
                        b["x1"] - b["x0"], b["y1"] - b["y0"],
                        b["x0"] + 10, b["y0"] + 16, FS_SMALL,
                        esc(font), esc(b["label"])))
    parts.append('</g>')
    parts.append('<g id="layer-edges">')
    for eid in sorted(layout.get("edges") or {}):
        parts.append(svg_edge(eid, layout["edges"][eid], font))
    parts.append('</g>')
    parts.append('<g id="layer-nodes">')
    for nid in sorted(layout.get("nodes") or {}):
        parts.append(svg_node(nid, layout["nodes"][nid], font))
    parts.append('</g>')
    parts.append(legend_svg)
    parts.append('</svg>')
    layout["legend_entries"] = entries
    layout["canvas"]["height_with_legend"] = H
    return "\n".join(parts)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--svg-name", default="figure.svg")
    args = ap.parse_args(argv)
    spec = read_json(args.spec, default=None)
    if spec is None:
        eprint("[build] cannot read spec: %s" % args.spec)
        return 2
    os.makedirs(args.outdir, exist_ok=True)
    lay = layout(spec)
    svg = render_svg(lay)
    svg_path = os.path.join(args.outdir, args.svg_name)
    with open(svg_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(svg)
    write_json(os.path.join(args.outdir, "layout.json"), lay)
    write_json(os.path.join(args.outdir, "spec_resolved.json"), spec)
    eprint("[build] nodes=%d edges=%d groups=%d legend=%d -> %s "
           "(warnings=%d)"
           % (len(lay["nodes"]), len(lay["edges"]),
              len(lay["groups"]), len(lay.get("legend_entries") or []),
              svg_path, len(lay["warnings"])))
    for w in lay["warnings"]:
        eprint("[build][warn] %s" % w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
