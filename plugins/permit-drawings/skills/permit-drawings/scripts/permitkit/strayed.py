"""What was drawn on a sheet by hand, beside the kit's own lines, against the 3D.

    edges = touched(before, after, views, boxes)
    away(edges, sheets, now, boxes)

A wall's face or end, a jamb, a sill, a head or an outside corner that a sheet drew where the new 3D has it must still be
there on the finished sheet, one that the 3D moved must have come along, and one that is new in the 3D must have been
drawn. It looks only where a hand drew. It says what is not there and does not refuse: the person can have a reason for
it, and has to hear about it.
"""
from __future__ import annotations

import math
from typing import NamedTuple

from . import place
from .angled import _box, _shares, _Strip
from .built import TOUCH, _runs
from .redraw import _at, gray, grown, overlap, uncovered

DRAWN, KEPT = 0.6, 0.5  # shares of a line: a sheet draws it from here on, and it is gone when less than this is left
GAP = 1.5               # feet: a face that is open for less lets something through, or stops at a wall the 3D runs it into


class Due(NamedTuple):
    """An edge of the new 3D that lies where a hand drew."""
    per_ft: float
    part: str
    what: str
    line: tuple             # (from, to, the shares of it that no opening takes), on the sheet
    was: tuple | None       # the same edge of the old 3D
    new: bool               # its part is new, and the office draws such edges; not the end of a wall, which can stay open


def touched(before, after, views, boxes, back=lambda p: p) -> list:
    """[Due]. back: from where the views lie to the sheet, for a scan that was laid straight."""
    out, known = [], {p["id"] for k in ("walls", "openings") for p in before[k]}
    for view in (v for v in views if v.kind in _EDGES):
        old, new = (_EDGES[view.kind](view, m) for m in (before, after))
        seen = {part for part, _, _ in old}
        for (part, what, k), line in new.items():
            if part in known and part not in seen:          # a wall that went lets a side view look in on it: no office draws it there
                continue
            if what == "end" and part in known and (part, what, k) not in old:      # it ran into a wall that was there
                continue
            if math.dist(line[0], line[1]) > 0.5 and _in_one(_box((*back(line[0]), *back(line[1]))), boxes):
                out.append(Due(view.per_ft, part, what, line, old.get((part, what, k)), part not in known and what != "end" and _usual(view, what)))
    return out


def _usual(view, what) -> bool:
    """The office draws this kind of edge."""
    found = [view.on(e) is not None for e in view.edges if e.what == what]
    return sum(found) >= DRAWN * len(found)


def lines(sheet, edges) -> list:
    """The lines a page shows along these edges, now and before: not white ones, and not what lies under a white patch."""
    near = [grown(_box((*r[0], *r[1])), place.REACH + 1) for e in edges for r in (e.line, e.was) if r]
    here = [(i, m) for i, m in enumerate(sheet.marks) if m.kind in ("line", "fill") and _in_one(m.box, near)]
    white = [(i, m.box) for i, m in here if m.kind == "fill" and gray(m.pen[0]) == 1]
    return [ln for i, m in here if gray(m.pen[0]) != 1 for ln in uncovered([ln for ln in m.lines if _in_one(_box(ln), near)], i, white)]


def _in_one(box, boxes) -> bool:
    return any(overlap(grown(box, 0.1), b) for b in boxes)


def away(edges, sheets, now, boxes, back=lambda p: p) -> list:
    """[(what, box)] of the edges that the finished sheet does not have. sheets: the lines of each sheet as it was before a
    hand came to it, the original first; now: those of the finished one."""
    parts: dict = {}
    for e in edges:
        by, drawn = _expected(e, sheets)
        if not drawn:
            continue
        (p, q, open_), near = e.line, place.CLOSE_IN / 12 * e.per_ft
        # where the office has it, a hair beside the 3D as its other lines, or right where the 3D has it
        there, (p, q) = max(((_drawn(now, *at, open_, near, slack=False)[1], at) for at in (_aside(p, q, by), (p, q))), key=lambda r: _long(r[0]))
        feet, at = math.dist(p, q) / e.per_ft, lambda t: back(_at((*p, *q), t))
        gone = [(a, z) for lo, hi in drawn for a, z in _runs(lo, hi, there) if (z - a) * feet > 0.1 and _in_one(_box((*at(a), *at(z))), boxes)]
        wide = max((z - a for a, z in gone), default=0.0) * feet
        if gone and (_long(there) < KEPT * _long(drawn) or e.what == "face" and wide >= GAP):
            parts.setdefault((e.part, e.what), []).extend(v for r in gone for t in r for v in at(t))
    return [(f"{part}: its {what} is not drawn where the new 3D has it", _box(spots)) for (part, what), spots in parts.items()
            if what != "end" or (part, "face") not in parts]


def _expected(e: Due, sheets) -> tuple:
    """(how many points beside the 3D's place the office draws it, the shares of it that have to be there: none when no
    sheet speaks for it)."""
    (p, q, open_), first = e.line, sheets[0]
    if e.was and max(math.dist(e.was[0], p), math.dist(e.was[1], q)) >= 0.5:       # the 3D moved it. The line at its old place can
        by, drawn = _drawn(first, *e.was, place.REACH)                             # lie near the new one, and does not speak for it
        if _long(drawn) >= DRAWN * _long(e.was[2]):
            kit = max((_drawn(s, *_aside(p, q, by), open_, place.CLOSE_IN / 12 * e.per_ft, slack=False)[1] for s in sheets[1:]), key=_long, default=[])
            return by, kit if _long(kit) >= DRAWN * _long(open_) else open_
        sheets = sheets[1:]
    by, drawn = max((_drawn(s, p, q, open_, place.REACH) for s in sheets), key=lambda r: _long(r[1]), default=(0.0, []))
    if _long(drawn) >= DRAWN * _long(open_):
        return by, drawn
    return 0.0, open_ if e.new else []


def _long(runs) -> float:
    return sum(b - a for a, b in runs)


def _aside(p, q, by) -> tuple:
    """The line p-q, `by` points to its side."""
    long = math.dist(p, q)
    side = -(q[1] - p[1]) / long * by, (q[0] - p[0]) / long * by
    return tuple((x + side[0], y + side[1]) for x, y in (p, q))


def _drawn(rows, p, q, open_, near, slack=True) -> tuple:
    """(how many points to the side of p-q its line runs, the shares of p-q it covers). slack: at the best place within
    `near`, as an office draws a wall a hair beside its size; else whatever runs there."""
    long, found = math.dist(p, q), {}
    if long < 0.5:
        return 0.0, []
    for a, z, ln in _shares(rows, p, q, near):
        x, y = (ln[0] + ln[2]) / 2 - p[0], (ln[1] + ln[3]) / 2 - p[1]
        by = round((y * (q[0] - p[0]) - x * (q[1] - p[1])) / long, 1) if slack else 0.0
        found.setdefault(by, []).append((a, z))
    runs = {by: [r for lo, hi in open_ for r in _runs(lo, hi, _runs(lo, hi, rs))] for by, rs in found.items()}
    return max(runs.items(), key=lambda r: (round(_long(r[1]), 2), -abs(r[0])), default=(0.0, []))


def _plan(view, model) -> dict:
    """{(part, what, which one): (from, to, the shares of it that no opening takes)} on the sheet, of the walls a plan
    shows, at any angle, and of what is in them."""
    out = {}
    walls = place.cut_walls(model, view.name) + place.cut_walls(model, view.name, angled=True) + place.low_walls(model, view.name)
    for me in (strips := [me for me in (_Strip(view, w) for w in walls) if me.long]):
        w = me.wall
        spans = [(o["id"], me.span(o)) for o in model["openings"] if o["wall"] == w["id"]]
        open_ = _runs(0.0, 1.0, [(a / me.long, b / me.long) for _, (a, b) in spans])
        for k, c in enumerate((-me.half, me.half)):
            out[w["id"], "face", k] = me.at(0, c), me.at(me.long, c), open_
        for k, s in enumerate((0, me.long)):
            meets = (o.feet(me.at(s, 0)) + (o,) for o in strips if o is not me)
            if any(-TOUCH < a < o.long + TOUCH and abs(c) < o.half + TOUCH for a, c, o in meets):
                continue                                    # it runs into another wall there
            out[w["id"], "end", k] = me.at(s, -me.half), me.at(s, me.half), [(0.0, 1.0)]
        for name, span in spans:
            for k, s in enumerate(span):
                out[name, "jamb", k] = me.at(s, -me.half), me.at(s, me.half), [(0.0, 1.0)]
    return out


def _elevation(view, model) -> dict:
    out, seen = {}, {}
    for e in place.side_edges(model, view.name):
        k = seen[e.part, e.what] = seen.get((e.part, e.what), -1) + 1
        ends = [(e.at, t) if e.axis == "u" else (t, e.at) for t in (e.lo, e.hi)]
        out[e.part, e.what, k] = *(view.sheet(*p) for p in ends), [(0.0, 1.0)]
    return out


_EDGES = {"plan": _plan, "elevation": _elevation}
