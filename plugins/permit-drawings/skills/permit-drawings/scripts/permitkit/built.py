"""A wall, window or door that is new or taken out, drawn on another architect's floor plan (patch.py).

What is gone is cut out of the architect's own lines, and the walls it stood against are closed again. What is new is
drawn in the pen and hatch of a wall that is there; a new window or door is a copy of the nearest one of its kind that
stands the same way. When there is nothing to copy, or the sheet draws walls in a way this cannot follow, it says so
and the part is drawn by hand.

Everything here is in the 3D's feet, along a wall (`s`) and across it (`c`), until _Band puts it on the sheet.
"""
from __future__ import annotations

import math
from dataclasses import replace

from . import place
from .redraw import clip, grown, inside, overlap

DASH = 9                # points: the widest gap in a dashed line
TOUCH = 0.12            # feet: a wall that ends this close to another one runs into it
COPIED = "it is a copy of {0}. Look that it opens the right way and is the right type"


class _Band:
    """A straight wall's place on the sheet."""

    def __init__(self, view, wall, off):
        self.view, self.off, self.wide = view, off, place.straight(wall) == "x"
        x0, z0, x1, z1 = place.wall_box(wall)
        self.s0, self.s1, self.c0, self.c1 = (x0, x1, z0, z1) if self.wide else (z0, z1, x0, x1)
        self.level = (view.across[0] == "u") == self.wide       # it runs across the sheet

    def box(self, s0, s1, c0, c1) -> tuple:
        b = self.view.box(*((s0, c0, s1, c1) if self.wide else (c0, s0, c1, s1)))
        return tuple(v + self.off[i % 2] for i, v in enumerate(b))

    def line(self, s0, c0, s1, c1) -> list:
        put = lambda s, c: self.view.sheet(*((s, c) if self.wide else (c, s)))
        return [v + self.off[i % 2] for i, v in enumerate((*put(s0, c0), *put(s1, c1)))]


def _edges(wall, part) -> list:
    """A wall's two faces, as edges of the plan."""
    x0, z0, x1, z1 = place.wall_box(wall)
    axis, ats, lo, hi = ("v", (z0, z1), x0, x1) if place.straight(wall) == "x" else ("u", (x0, x1), z0, z1)
    return [place.Edge(axis, at, lo, hi, part, "face") for at in ats]


def _jambs(wall, o, part="") -> list:
    """The two ends of a window or door, as edges of the plan."""
    x0, z0, x1, z1 = place.wall_box(wall)
    axis, a, b = ("u", z0, z1) if place.straight(wall) == "x" else ("v", x0, x1)
    return [place.Edge(axis, s, a, b, part, "jamb") for s in place.opening_span(wall, o)]


def _off(view, walls) -> tuple:
    """How far the sheet's lines are from the 3D's place, by the faces of these walls."""
    out = {"up": [], "level": []}
    for e in (e for w in walls for e in _edges(w, w["id"])):
        d = view.on(e)
        if d is not None:
            out[view.line(e)[0]].append(d)
    mid = lambda v: sorted(v)[len(v) // 2] if v else 0.0
    return mid(out["up"]), mid(out["level"])


def _met(wall, others) -> list:
    """[(other wall, which end of `wall` runs into it: 0 | 1)] of the walls that stand across it."""
    out = []
    i = 0 if place.straight(wall) == "x" else 1
    b = place.wall_box(wall)
    for w in others:
        o = place.wall_box(w)
        if place.straight(w) == place.straight(wall) or o[1 - i] > b[3 - i] + TOUCH or o[3 - i] < b[1 - i] - TOUCH:
            continue
        out += [(w, k) for k, end in ((0, b[i]), (1, b[i + 2])) if o[i] - TOUCH <= end <= o[i + 2] + TOUCH]
    return out


def _clear(wall, met) -> tuple:
    """(from, to) along the wall, up to the faces of the walls at its ends, and which ends are free."""
    i = 0 if place.straight(wall) == "x" else 1
    b = place.wall_box(wall)
    ends = [b[i], b[i + 2]]
    for w, k in met:
        o = place.wall_box(w)
        ends[k] = max(ends[0], o[i + 2]) if k == 0 else min(ends[1], o[i])
    return *ends, [k for k in (0, 1) if k not in {k for _, k in met}]


def _runs(lo, hi, holes) -> list:
    """What is left of lo..hi without the holes."""
    out = []
    for a, b in sorted(holes):
        if min(a, hi) > lo:
            out.append((lo, min(a, hi)))
        lo = max(lo, b)
    return out + ([(lo, hi)] if hi > lo else [])


def _strokes_of(mark) -> list:
    """The mark's straight lines, and its curves in eight short ones each."""
    out, q = list(mark.lines), mark.pts
    if any(op == b"c" for op, _ in mark.path) and len(q) % 3 == 1:
        for k in range(0, len(q) - 1, 3):
            at = [tuple(sum(c * p[i] for c, p in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3), q[k:k + 4])) for i in (0, 1))
                  for t in (n / 8 for n in range(9))]
            out += [(*a, *b) for a, b in zip(at, at[1:])]
    return out


def _strip_on(plan, wall):
    """A wall at an angle, laid on the lines that draw it. None when they are not there."""
    from .angled import _Strip, _shares
    me, found, lines = _Strip(plan.view, wall), [], [ln for _, ln in plan.sp.segments]
    thick = math.hypot(*me.over)
    for c in (-me.half, me.half):
        p, q = me.at(0, c), me.at(me.long, c)
        rows: dict = {}
        for a, b, ln in _shares(lines, p, q, place.REACH):
            rows.setdefault(round((me.feet(((ln[0] + ln[2]) / 2, (ln[1] + ln[3]) / 2))[1] - c) * thick, 1), []).append((a, b))
        much = {d: 1 - sum(b - a for a, b in _runs(0.0, 1.0, r)) for d, r in rows.items()}
        best = max(much, key=lambda d: (much[d], -abs(d)), default=None)
        if best is None or much[best] < 0.3:
            return None
        found.append(best / thick)
    by = sum(found) / 2
    return _Strip(plan.view, wall, (by * me.over[0], by * me.over[1]))


def _swing_on(plan, me, region) -> list:
    """The marks of a door's leaf and swing in this part of a wall at an angle."""
    room, per = me.corners(*region), plan.view.per_ft
    near = [m for m in plan.sp.sheet.marks if m.kind == "line" and all(inside(q, room) for q in m.pts)]
    flat = [replace(m, pts=[tuple(v * per for v in me.feet(q)) for q in m.pts]) for m in near]
    s0, s1, c0, c1 = region[0], region[2], *sorted((region[1], region[3]))
    found = plan.sp._swing(tuple(v * per for v in (s0, c0, s1, c1)), tuple(v * per for v in (s0, -me.half, s1, me.half)), flat)
    return [m for m, f in zip(near, flat) if any(f is x for x in found)]


def _but(marks) -> dict:
    """`keep` for a cut, a fill or a copy: these marks are left alone."""
    return {"keep": [m.box for m in marks]} if marks else {}


def _gone(p) -> dict:
    """A printed word that is taken out."""
    return {"old": p.text.strip(), "new": "", "at": list(p.mid), "box": list(p.box), "by": [0.0, 0.0], "area": grown(p.box, 1.0)}


def left_standing(view, there, wall, after) -> bool:
    """Both faces of a wall that slid are still drawn at the old place, where the new 3D has nothing."""
    now = place.plan_edges(after, view.name)
    return all(abs((there.on(e) or 0) - (view.on(e) or 0)) < 0.5 and None not in (there.on(e), view.on(e))
               and not any(n.axis == e.axis and abs(n.at - e.at) < 0.2 and n.lo < e.hi and n.hi > e.lo for n in now) for e in _edges(wall, wall["id"]))


def corner_left(sp, view, change, edge) -> list:
    """Where the walls across this end of a wall stood, when all of them leave the corner and the wall gets shorter there."""
    old, i = change.old, 0 if place.straight(change.old) == "x" else 1
    box = place.wall_box(old)
    k = 0 if abs(edge.at - box[i]) < 1e-6 else 1
    if edge.what != "end" or abs(change.slide) > 0.01 or (change.ends[k] > 0) != (k == 0) or sp.picture:
        return []
    square = list(box)
    square[i + 2 - 2 * k] = box[i + 2 * k] + (old["thickness"] if k == 0 else -old["thickness"])
    holds = lambda w: overlap(square, grown(place.wall_box(w), TOUCH))
    now = {w["id"]: w for w in sp.after["walls"]}
    across = [w for w in place.cut_walls(sp.before, view.name) if place.straight(w) != place.straight(old) and holds(w)]
    if any(w["id"] in now and (place.straight(now[w["id"]]) is None or holds(now[w["id"]])) for w in across):
        return []
    return [place.wall_box(w) for w in across]


def cut_back(sp, view, change, edge, off, g, draft) -> bool:
    """A wall gets shorter at a corner that the wall across it leaves too: its lines are cut there, and it is closed.

    An office draws a corner as one outline, so there is no end of the wall to move. False when it is another case."""
    across = corner_left(sp, view, change, edge)
    if not across:
        return False
    old, i = change.old, 0 if place.straight(change.old) == "x" else 1
    k = 0 if abs(edge.at - place.wall_box(old)[i]) < 1e-6 else 1
    at, d = edge.at, change.ends[k]
    band, e = _Band(view, old, off), 1.2 / view.per_ft
    ends = [v for b in across for v in (b[i], b[i + 2])] + [at]
    far, end = (min(ends) - e, at + d) if k == 0 else (max(ends) + e, at + d)
    g.cuts.append({"box": band.box(far, end, band.c0 - e, band.c1 + e), "run": "level" if band.level else "up"})
    square = band.box(min(ends), max(ends), band.c0, band.c1)       # its hatch may belong to neither wall alone
    g.cuts.append({"box": grown(square, 0.6), "run": "in"})
    bands = [grown(b, 0.6) for b in (band.box(band.s0, band.s1, band.c0, band.c1), *(tuple(v + off[j % 2] for j, v in enumerate(view.box(*b))) for b in across))]
    held = lambda p: any(inside(p, b) for b in bands)
    for _, (x0, y0, x1, y1) in sp.segments:                 # and a stroke of it runs from one wall into the other
        long, tilted = math.dist((x0, y0), (x1, y1)), min(abs(x1 - x0), abs(y1 - y0)) > 1
        if tilted and held((x0, y0)) and held((x1, y1)) and clip((x0, y0, x1, y1), grown(square, -0.6)):
            nx, ny = 0.3 * (y0 - y1) / long, 0.3 * (x1 - x0) / long
            strip = (x0 + nx, y0 + ny, x1 + nx, y1 + ny, x1 - nx, y1 - ny, x0 - nx, y0 - ny)
            g.cuts.append({"box": (min(strip[::2]), min(strip[1::2]), max(strip[::2]), max(strip[1::2])), "corners": strip, "run": "level"})
    faces = [ln for f in _edges(old, "") for _, ln in sp._by_line(*view.line(f))]
    if faces:
        g.adds.append({"like": list(max(faces, key=lambda ln: math.dist(ln[:2], ln[2:]))), "lines": [band.line(end, band.c0, end, band.c1)]})
    draft.look.append(f"{change.what} ({change.part}): its corner is gone, and what ran on in the wall there (a fire line, insulation, siding) now stops "
                      "at the wall's new end. The floor, the roof, what stood in the corner and the tags and sizes that point at it are as they were: say what each needs")
    return True


class _Drawn:
    """What is new or gone on one view of a sheet. Adds to patch.py's group, or says why it cannot."""

    def __init__(self, sp, view, change, draft):
        self.sp, self.view, self.change, self.draft = sp, view, change, draft

    def by_hand(self, why) -> bool:
        self.draft.skipped.append((self.change.part, f"{self.change.what}: {why}. Draw it by hand (references/patch-sheets.md, section 4)"))
        return False

    def _out(self, words, g) -> None:
        """These printed words go."""
        words = [p for p in words if id(p) not in self.sp.carried]
        g.words += [_gone(p) for p in words]
        self.sp.carried |= {id(p) for p in words}

    def _tag_out(self, was, i, g) -> bool:
        """The tag beside the opening at `was` goes. False when there is none."""
        found = self.sp.tag_of(self.view, was, i)
        if found:
            p, around = found
            self._out([p], g)
            g.drops += [{"box": grown(b, 0.3)} for b in around]
        return bool(found)

    def _tag_too(self, frame, hole, i, g):
        """The tag beside the opening at `frame` is printed once more beside the one at `hole`. Its words, or None."""
        found = self.sp.tag_of(self.view, frame, i)
        if not found:
            return None
        p, around = found
        by = [(hole[k] + hole[k + 2] - frame[k] - frame[k + 2]) / 2 for k in (0, 1)]
        boxes = [p.box, *around]
        box = grown((*(min(b[k] for b in boxes) for k in (0, 1)), *(max(b[k] for b in boxes) for k in (2, 3))), 0.5)
        g.rows.append({"from": box, "to": tuple(v + by[k % 2] for k, v in enumerate(box)), "words": {}, "lines": True})
        return p.text.strip()

    def _ticks(self, box, way) -> list:
        """The slanted ticks, whole or in halves, on a line that comes into the box from outside, and what ends on them."""
        i = 0 if way == "level" else 1
        out = []
        for m, ln in self.sp.segments:
            if m.kind != "line" or len(m.lines) > 1 or not all(0.8 < abs(ln[k] - ln[k + 2]) < 16 for k in (0, 1)) or not inside(ln[:2], box):
                continue
            spots = (ln[:2], ln[2:], ((ln[0] + ln[2]) / 2, (ln[1] + ln[3]) / 2))
            if any(a[i] - 0.6 < q[i] < a[i + 2] + 0.6 and abs(a[1 - i] - q[1 - i]) < 0.6 and not (box[i] <= a[i] and a[i + 2] <= box[i + 2])
                   for q in spots for _, a in self.sp._by_line(way, q[1 - i], q[i] - 1, q[i] + 1)):
                out.append(m)
        spots = [((m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2) for m in out] + [q for m in out for q in m.pts]
        return out + [m for m in self.sp.sheet.marks if out and m.kind == "line" and len(m.pts) == 2 and all(inside(q, box) for q in m.pts)
                      and min(m.box[2] - m.box[0], m.box[3] - m.box[1]) < 0.1 and any(math.dist(p, q) < 0.6 for p in m.pts for q in spots)]


class Plan(_Drawn):
    """On a floor plan."""

    def __init__(self, sp, view, change, draft):
        super().__init__(sp, view, change, draft)
        self.low = [w for w in place.low_walls(sp.before, view.name) if self._found(w)]
        low = {w["id"] for w in self.low}
        self.there = place.cut_walls(sp.before, view.name) + self.low
        self.then = place.cut_walls(sp.after, view.name) + [w for w in place.low_walls(sp.after, view.name) if w["id"] in low]
        self.stay = [w for w in self.there if any(w["id"] == t["id"] for t in self.then)]

    def draw(self, g) -> bool:
        """True when it is drawn."""
        c = self.change
        wall = (c.old or c.new) if c.kind == "wall" else c.host
        mine = self.there if c.old else self.then
        if not any(w["id"] == wall["id"] for w in mine):
            return False                                    # another floor, or a wall this plan does not cut
        if self.sp.picture:
            return self.by_hand("this plan is a picture")
        if self.sp._pens(self.view):
            return self.by_hand("the house is a gray background here, and nobody drew this wall on it")
        return {("wall", True): self.wall_gone, ("wall", False): self.wall_new,
                ("opening", True): self.opening_gone, ("opening", False): self.opening_new}[c.kind, bool(c.old)](wall, g)

    # -------- walls

    def wall_gone(self, wall, g) -> bool:
        if not self._found(wall):
            return self.by_hand("it is not on this plan where the 3D has it")
        others = [w for w in self.there if w["id"] != wall["id"]]
        band = _Band(self.view, wall, _off(self.view, [wall]))
        if self._filled(band):
            return self.by_hand("this office draws its walls as filled shapes")
        met = _met(wall, others)
        s0, s1, free = _clear(wall, met)
        e = 1.2 / self.view.per_ft
        s0, s1 = s0 - e * (0 in free), s1 + e * (1 in free)
        self._cut(band, g, s0, s1, self._along(wall, band.box(s0, s1, band.c0, band.c1)))
        g.adds += self._backs(band, s0, s1)
        for w, k in met:
            if any(w["id"] == t["id"] for t in self.then):
                self._close(w, band.c0, band.c1, k, g)
        for o in self.sp.before["openings"]:
            if o["wall"] == wall["id"]:
                self._symbol_out(band, wall, o, g)
        self._leaders(band.box(s0, s1, band.c0, band.c1))
        self.draft.look.append(f"{self.change.what} ({wall['id']}): what stood against it (a counter, an outlet, a switch) and the two rooms' "
                               "names and sizes are as they were. Say what each needs. Whether it carries the roof or floor above "
                               "is for an engineer or the City: put it in ask_person")
        return True

    def wall_new(self, wall, g) -> bool:
        like = self._alike(wall)
        if like is None:
            return self.by_hand("there is no wall like it on this plan to copy the lines of")
        met = _met(wall, self.stay)
        band = _Band(self.view, wall, _off(self.view, [like, *(w for w, _ in met)]))
        if self._filled(_Band(self.view, like, band.off)):
            return self.by_hand("this office draws its walls as filled shapes")
        s0, s1, free = _clear(wall, met)
        i = 0 if band.wide else 1
        for w in self.stay:
            b = place.wall_box(w)
            if not any(w is m for m, _ in met) and b[i] < s1 - TOUCH and b[i + 2] > s0 + TOUCH and b[1 - i] < band.c1 and b[3 - i] > band.c0:
                return self.by_hand(f"it crosses {w['id']}")
        holes = [place.opening_span(wall, o) for o in self.sp.after["openings"] if o["wall"] == wall["id"]]
        lines = [band.line(a, c, b, c) for a, b in _runs(s0, s1, holes) for c in (band.c0, band.c1)]
        lines += [band.line(s, band.c0, s, band.c1) for k, s in enumerate((s0, s1)) if k in free]
        lines += [band.line(s, band.c0, s, band.c1) for h in holes for s in h if s0 < s < s1]
        g.adds.append({"like": self._face(like), "lines": lines})
        self._hatch(like, band, _runs(s0, s1, holes), g)
        if self._broken():
            for w, k in met:
                self._open(w, band.c0, band.c1, k, g)
        named = []
        for w, k in met:
            into = [o["id"] for o in self.sp.after["openings"] if o["wall"] == w["id"]
                    for a, b in (place.opening_span(w, o),) if a < band.c1 and b > band.c0]
            if into:
                named += into
                self.draft.look.append(f"{self.change.what} ({wall['id']}): it runs into {', '.join(into)}, not into wall. Put in ask_person which of the two moves")
        self._in_a_swing(wall, grown(band.box(s0, s1, band.c0, band.c1), -1), named)
        self.draft.look.append(f"{self.change.what} ({wall['id']}): it has no size, no tag and no wall type yet, and what it runs through (a "
                               "counter, an outlet, a room's name and size) is as it was. Add or move what the sheet needs")
        return True

    # -------- windows and doors

    def opening_gone(self, wall, g) -> bool:
        if not any(w["id"] == wall["id"] for w in self.then):
            return False                                    # it went with its wall
        band, o = _Band(self.view, wall, _off(self.view, [wall])), self.change.old
        lo, hi = place.opening_span(wall, o)
        e = 1.2 / self.view.per_ft
        # the wall's layers are often closed a little before the window: that goes too
        i, beside = 0 if band.wide else 1, 0.6 * (band.c1 - band.c0)
        fixed = [place.opening_span(wall, x) for x in self.sp.before["openings"] if x["wall"] == wall["id"] and x["id"] != o["id"]]
        fixed += [(b[i], b[i + 2]) for w, _ in self._against(wall) for b in (place.wall_box(w),)]
        a, b = next(((max(r[0] - e, lo - beside), min(r[1] + e, hi + beside)) for r in _runs(band.s0, band.s1, fixed) if r[0] <= lo and hi <= r[1]), (lo - e, hi + e))
        self._cut(band, g, a, b, self._along(wall, *(band.box(*r, band.c0, band.c1) for r in ((lo, hi), (a, b)))))
        g.adds.append({"like": self._face(wall), "lines": [band.line(a, c, b, c) for c in (band.c0, band.c1)]})
        self._hatch(wall, band, [(a, b)], g, band.box(lo, hi, band.c0, band.c1))
        tagged = self._symbol_out(band, wall, o, g)
        self.draft.look.append(f"{self.change.what} ({o['id']}): take its row out of the schedule when no other opening has its tag"
                               + ("" if tagged else ". Its tag was not found beside it: take that out too, if it has one"))
        return True

    def opening_new(self, wall, g) -> bool:
        o, stays = self.change.new, any(w["id"] == wall["id"] for w in self.stay)
        span = place.opening_span(wall, o)
        over = [x["id"] for x in self.sp.after["openings"] if x["wall"] == wall["id"] and x["id"] != o["id"]
                for a, b in (place.opening_span(wall, x),) if a < span[1] - TOUCH and b > span[0] + TOUCH]
        if over:
            return self.by_hand(f"it lies over {', '.join(over)}. Put in ask_person which of them they want")
        found = self._sibling(wall, o)
        if found is None:
            return self.by_hand(f"there is no {o['kind']} on this plan that stands the same way, to copy")
        its, twin = found
        band = _Band(self.view, wall, _off(self.view, [wall] if stays else [its]))
        there = _Band(self.view, its, _off(self.view, [its]))
        (lo, hi), (a, b) = place.opening_span(wall, o), place.opening_span(its, twin)
        e, k = 1.2 / self.view.per_ft, (hi - lo) / (b - a)
        hole, frame = band.box(lo, hi, band.c0, band.c1), there.box(a, b, there.c0, there.c1)
        if stays:
            others, mine = self._shared(there, frame, hole)
            self._cut(band, g, lo, hi, mine)
        else:
            others = self._along(its, frame)
        deep = (band.c1 - band.c0) / (there.c1 - there.c0)
        f = 0.3 / self.view.per_ft                          # no more than the faces: a floor pattern may lie against them
        source = there.box(a - e, b + e, there.c0 - f, there.c1 + f)
        g.copies.append({"from": source, "to": band.box(lo - e * k, hi + e * k, band.c0 - f * deep, band.c1 + f * deep),
                         **_but([*others, *self._across(there, source)])})
        # the end of the wall beside it, where that is one line with the wall's faces
        for jamb, t in zip(_jambs(its, twin), (lo, hi)):
            ends = [ln for m, ln in self.sp._by_line(*self.view.line(jamb)) if math.dist(ln[:2], ln[2:]) > 0.8 * (there.c1 - there.c0) * self.view.per_ft
                    and not all(inside(q, source) for q in m.pts) and all(inside(q, grown(source, 2)) for q in (ln[:2], ln[2:]))]
            if ends:
                g.adds.append({"like": list(ends[0]), "lines": [band.line(t, band.c0, t, band.c1)]})
        if o["kind"] == "door" and not o.get("sliding"):
            for c, d, way in ((there.c1, band.c1, 1), (there.c0, band.c0, -1)):
                side = lambda c, k: sorted((c - way * e * k, c + way * (b - a + 0.4) * k))
                box = there.box(a - e, b + e, *side(c, 1))
                swing = self.sp._swing(box, frame)
                if swing:
                    g.copies.append({"from": box, "to": band.box(lo - e * k, hi + e * k, *side(d, k)), **_but(self._not_its(box, swing))})
        i = 0 if band.wide else 1
        meet = [w["id"] for w, _ in self._against(wall) for x in (place.wall_box(w),) if x[i] < hi and x[i + 2] > lo]
        if meet:
            self.draft.look.append(f"{self.change.what} ({o['id']}): {', '.join(meet)} runs into it, not into wall. Put in ask_person which of them moves")
        # as large, so it is the same type until somebody says otherwise
        alike = abs(o["width"] - twin["width"]) < 0.01 and abs(o["height"] - twin["height"]) < 0.01
        tag = self._tag_too(frame, hole, 0 if there.level else 1, g) if alike else None
        self.draft.look.append(f"{self.change.what} ({o['id']}): " + COPIED.format(twin["id"]) + (
            f". It carries the same tag, {tag}, because it is as large" if tag else ". It has no tag yet: add one, with a schedule row"))
        return True

    def _shared(self, there, frame, hole) -> tuple:
        """What runs on through the wall at the opening to copy and at the new one alike: (its marks there, its marks here)."""
        way, i = ("level", 1) if there.level else ("up", 0)
        a, b = self._passing(frame, way), self._passing(hole, way)
        pairs = [(ms, b[h]) for (pen, at), ms in a.items() for h in b if h[0] == pen and abs((h[1] - hole[i]) - (at - frame[i])) < 0.3]
        return [m for ms, _ in pairs for m in ms], [m for _, ms in pairs for m in ms]

    # -------- is it there, once it is drawn

    def wrong(self, there) -> list:
        """What the drawn sheet lacks, or still shows. `there`: this view with the new sheet's lines."""
        c = self.change
        wall = (c.old or c.new) if c.kind == "wall" else c.host
        if c.kind == "wall":
            edges = _edges(wall, wall["id"])
        else:
            edges = _jambs(wall, c.old or c.new, c.part)
        if c.kind == "wall" and c.old:
            edges = [bare for e in edges for bare in self._bare(wall, e)]
        now = place.plan_edges(self.sp.after, self.view.name)
        close = 0.75 / 12                                   # feet, as patchset.CLOSE_IN
        out = []
        for e in edges:
            if c.old and any(n.axis == e.axis and abs(n.at - e.at) < 2 * close and n.lo < e.hi and n.hi > e.lo for n in now):
                continue                                    # another part has its edge there
            got, had = there.on(e), self.view.on(e)
            if c.new and got is None:
                out.append(f"{c.part}: its {e.what} is not where the new 3D has it")
            elif c.old and had is not None and got is not None and abs(got - had) < 0.5 and self._runs_along(there, e, had):
                out.append(f"{c.part}: its {e.what} still stands on the sheet")
        if c.new and c.kind == "opening" and self._shut(there, wall, c.new) and not any(
                self._shut(self.view, w, o) for w in self.stay for o in self.sp.before["openings"] if o["wall"] == w["id"]):
            out.append(f"{c.part}: the wall is drawn on through it")
        return out

    def _runs_along(self, there, edge, off) -> bool:
        """The sheet has a line along most of the edge, not only one that ends at it, such as a tag's leader."""
        way, at, lo, hi = there.line(edge)
        rows = [(r[1], r[2]) for r in there.lines.near(way, at + off, 0.6)]
        return (hi - lo) - sum(b - a for a, b in _runs(lo, hi, rows)) > 0.7 * (hi - lo)

    def _bare(self, wall, face) -> list:
        """The stretches of a face with no counter against them that keeps its back there."""
        band = _Band(self.view, wall, _off(self.view, [wall]))
        i, (_, at, lo, hi) = (0 if band.level else 1), self.view.line(face)
        backs = [(ln[i], ln[i + 2]) for a in self._backs(band, band.s0, band.s1) for ln in a["lines"] if abs(ln[1 - i] - at) < 3]
        feet = lambda v: face.lo + (v - lo) / (hi - lo) * (face.hi - face.lo)
        turned = self.view.line(replace(face, hi=(face.lo + face.hi) / 2))[2] > lo + 0.1       # the sheet runs the other way
        runs = [sorted(face.lo + face.hi - feet(v) if turned else feet(v) for v in r) for r in _runs(lo, hi, backs)]
        return [replace(face, lo=a, hi=b) for a, b in runs if b - a > 0.5]

    def _shut(self, view, wall, o) -> bool:
        """Both faces of the wall run on across the opening."""
        mid, half = sum(place.opening_span(wall, o)) / 2, 0.3 * o["width"]
        return all(view.on(replace(e, lo=mid - half, hi=mid + half)) is not None for e in _edges(wall, o["id"]))

    # -------- the pieces

    def _row(self, way, at, box, wide=1.0) -> dict:
        """{pen: [(from, to, mark)]} of the straight lines near `at` that run `way`, in a strip around the box."""
        i, out = (0, {}) if way == "level" else (1, {})
        for m, ln in self.sp._by_line(way, at, box[i] - 40, box[i + 2] + 40):
            if m.kind == "line" and abs((ln[1] if way == "level" else ln[0]) - at) < wide:
                out.setdefault(str(m.pen), []).append((ln[i], ln[i + 2], m))
        return out

    def _passing(self, box, way, reach=None) -> dict:
        """{(pen, place): [mark]} of what runs on through the box: a grid line, a fire line, a dash at a time."""
        i, out, far = (0 if way == "level" else 1), {}, reach or box
        for at in {round(ln[1 - i], 1) for m, ln in self.sp.segments if m.kind == "line" and len(m.lines) == 1
                   and abs(ln[1 - i] - ln[3 - i]) < 0.05 and box[1 - i] <= ln[1 - i] <= box[3 - i]
                   and min(ln[i], ln[i + 2]) < box[i + 2] and max(ln[i], ln[i + 2]) > box[i]}:
            for pen, row in self._row(way, at, box, 0.2).items():
                ends = [box[i], box[i + 2]]
                for a, b, _ in sorted(row, key=lambda r: r[0], reverse=True):       # dash by dash to the near side
                    ends[0] = min(ends[0], a) if b >= ends[0] - DASH else ends[0]
                for a, b, _ in sorted(row, key=lambda r: r[0]):
                    ends[1] = max(ends[1], b) if a <= ends[1] + DASH else ends[1]
                here = [m for a, b, m in row if a < far[i + 2] and b > far[i] and len(m.lines) == 1]
                if here and ends[0] < box[i] - 4 and ends[1] > box[i + 2] + 4:
                    out[pen, at] = here
        return out

    def _across(self, band, box) -> list:
        """What only crosses the wall there: grid lines and the ticks of dimension lines."""
        way = "up" if band.level else "level"
        return self._ticks(box, way) + [m for ms in self._passing(box, way).values() for m in ms]

    def _not_its(self, box, swing) -> list:
        """The marks in a door's box that are not its leaf or swing: what no line of the door leads to."""
        near = [m for m in self.sp.sheet.marks if m.kind in ("line", "fill") and all(inside(q, box) for q in m.pts)]
        rest, new = [m for m in near if not any(m is d for d in swing)], swing
        while new:
            ends = [q for m in new for q in (m.pts if len(m.pts) < 6 else (m.pts[0], m.pts[-1]))]
            new = [m for m in rest if m.pen[:1] == swing[0].pen[:1] and any(math.dist(p, q) < 1.5 for p in m.pts for q in ends)]
            rest = [m for m in rest if not any(m is d for d in new)]
        return rest

    def _along(self, wall, box, reach=None) -> list:
        """What runs on through the wall in the box and is not its own face, with its pieces as far as `reach`."""
        own = self._line_of(wall)
        way = "level" if _Band(self.view, wall, (0, 0)).level else "up"
        return [m for (pen, _), ms in self._passing(box, way, reach).items() if own and pen != str(own[0].pen) for m in ms]

    def _found(self, wall) -> bool:
        return all(self.view.on(e) is not None for e in _edges(wall, wall["id"]))

    def _filled(self, band) -> bool:
        """The wall is a filled shape, not two lines."""
        b = grown(band.box(band.s0, band.s1, band.c0, band.c1), 1.0)
        thick = min(b[2] - b[0], b[3] - b[1]) - 2
        return any(m.kind == "fill" and all(inside(q, b) for q in m.pts) and max(m.box[2] - m.box[0], m.box[3] - m.box[1]) > 2 * thick
                   and min(m.box[2] - m.box[0], m.box[3] - m.box[1]) > 0.6 * thick for m in self.sp.sheet.marks)

    def _face(self, wall) -> list:
        """One of the wall's own lines, to take the pen of."""
        return list((self._line_of(wall) or (None, ()))[1])

    def _line_of(self, wall):
        """(mark, line) of a wall's face: in the pen that draws it beside its windows and doors, the heaviest when it is
        drawn twice."""
        band, pens = _Band(self.view, wall, (0, 0)), {}
        spans = [place.opening_span(wall, o) for o in self.sp.before["openings"] if o["wall"] == wall["id"]]
        i = 0 if band.level else 1
        plain = [sorted((b[i], b[i + 2])) for a, c in _runs(band.s0, band.s1, spans) for b in (band.box(a, c, band.c0, band.c1),)]
        way = "level" if band.level else "up"
        for e in _edges(wall, wall["id"]):
            for m, ln in self.sp._by_line(*self.view.line(e)):
                on = sum(max(0, min(ln[i + 2], hi) - max(ln[i], lo)) for lo, hi in plain)
                pens.setdefault(str(m.pen), []).append((on, m, ln))
        through = {pen for pen, _ in self._passing(grown(band.box(band.s0, band.s1, band.c0, band.c1), 1), way)}
        rows = [r for pen, r in pens.items() if pen not in through] or list(pens.values())
        much = lambda r: min(sum(x[0] for x in r), 2 * sum(hi - lo for lo, hi in plain))
        rows = [r for r in rows if much(r) > 0.6 * max(map(much, rows))] or rows
        best = max(rows, key=lambda r: r[0][1].pen[1], default=None)
        return best and max(best, key=lambda r: r[0])[1:]

    def _alike(self, wall):
        """The wall on this plan whose lines a new one takes: as thick, inside the house or around it, and best one that
        stands the same way."""
        outer = lambda w: self._outer(w) != self._outer(wall)
        near = [w for w in self.stay if abs(w["thickness"] - wall["thickness"]) < 1 / 12 and self._found(w) and self._face(w)]
        return min(near, key=lambda w: (abs(w["thickness"] - wall["thickness"]) > 0.01, outer(w), place.straight(w) != place.straight(wall)), default=None)

    def _outer(self, wall) -> bool:
        """No other wall reaches further on one of its sides."""
        i = 1 if place.straight(wall) == "x" else 0
        b, others = place.wall_box(wall), [place.wall_box(w) for w in self.stay if w["id"] != wall["id"]]
        return all(o[i + 2] < b[i + 2] + TOUCH for o in others) or all(o[i] > b[i] - TOUCH for o in others)

    def _cut(self, band, g, s0, s1, stays=()) -> None:
        """The wall's lines are taken out between s0 and s1, but not `stays`, nor what only crosses it."""
        e = 1.2 / self.view.per_ft
        box = band.box(s0, s1, band.c0 - e, band.c1 + e)
        g.cuts.append({"box": box, "run": "level" if band.level else "up", **_but([*stays, *self._across(band, box)])})

    def _backs(self, band, s0, s1) -> list:
        """A counter or a tub against the wall keeps its back: it is often the wall's own line, and that goes."""
        i, way, out = (0, "level", []) if band.level else (1, "up", [])
        zone = band.box(s0, s1, band.c0, band.c1)
        for face in (zone[1 - i], zone[3 - i]):
            sides: dict = {}
            for m, ln in self.sp.segments:
                if m.kind != "line" or abs(ln[i] - ln[i + 2]) > 0.05 or not zone[i] - 1 < ln[i] < zone[i + 2] + 1:
                    continue
                near, far = sorted((ln[1 - i], ln[3 - i]), key=lambda v: abs(v - face))
                if abs(near - face) < 1.5 and abs(far - face) > 3 and not min(zone[1 - i], zone[3 - i]) - 0.1 < far < max(zone[1 - i], zone[3 - i]) + 0.1:
                    sides.setdefault((str(m.pen), round(far, 1)), []).append((ln[i], near, ln))
            for (_, far), ends in sides.items():
                a, b = min(ends)[0], max(ends)[0]
                front = [ln for _, ln in self.sp._by_line(way, far, a, b) if ln[i] < a + 0.6 and ln[i + 2] > b - 0.6 and abs(ln[1 - i] - far) < 0.6]
                if b - a > 3 and front:
                    at = min(ends)[1]
                    out.append({"like": list(min(ends)[2]), "lines": [[a, at, b, at] if i == 0 else [at, a, at, b]]})
        return out

    def _leaders(self, zone) -> None:
        """Name a slanted line that ends at a wall that goes: the note it comes from speaks of that wall."""
        far, near = 0.5 * self.view.per_ft, grown(zone, 3)
        tips = [grown(m.box, 1) for m in self.sp.sheet.marks if m.kind in ("line", "fill") and len(m.pts) > 2 and max(m.box[2] - m.box[0], m.box[3] - m.box[1]) < 2 * far and overlap(m.box, near)]
        at = lambda p: inside(p, near) or any(inside(p, t) for t in tips)
        ends = [p for x0, y0, x1, y1 in (ln for m, ln in self.sp.segments if m.kind == "line") if min(abs(x1 - x0), abs(y1 - y0)) > far
                for p, q in (((x0, y0), (x1, y1)), ((x1, y1), (x0, y0))) if at(p) and not at(q)]
        if ends:
            self.draft.look.append(f"{self.change.what} ({self.change.part}): a slanted line, maybe the leader of a note, ends at it at "
                                   f"{', '.join(dict.fromkeys(f'({x / self.sp.sheet.width:.3f}, {y / self.sp.sheet.height:.3f})' for x, y in ends))}. "
                                   "Take the note out too when it speaks of this wall")

    def _symbol_out(self, band, wall, o, g) -> bool:
        """A door's leaf and swing, and an opening's tag, go with it. False when no tag is beside it."""
        lo, hi = place.opening_span(wall, o)
        e, sp = 1.2 / self.view.per_ft, self.sp
        was = band.box(lo, hi, band.c0, band.c1)
        if o["kind"] == "door" and not o.get("sliding"):
            for c, way in ((band.c1, 1), (band.c0, -1)):
                box = band.box(lo - e, hi + e, *sorted((c - way * e, c + way * (hi - lo + 0.4))))
                if sp._swing(box, was):
                    g.drops.append({"box": box})
        return self._tag_out(was, 0 if band.level else 1, g)

    def _in_a_swing(self, wall, room, but) -> None:
        """Asks about each door whose leaf or swing the new wall crosses. `room`: its place on the sheet, a little inside its faces."""
        doors, seen, kept = [], {w["id"] for w in self.stay}, {w["id"] for w in self.sp.after["walls"]}
        hosts = list(self.stay) + [w for w in place.cut_walls(self.sp.before, self.view.name, angled=True)
                                   if w["id"] in kept and w["id"] not in seen]
        for w in hosts:
            e = 1.2 / self.view.per_ft
            for o in self.sp.after["openings"]:
                if o["wall"] != w["id"] or o["kind"] != "door" or o.get("sliding") or o["id"] in but:
                    continue
                if place.straight(w):
                    band = _Band(self.view, w, _off(self.view, [w]))
                    lo, hi = place.opening_span(w, o)
                    was = band.box(lo, hi, band.c0, band.c1)
                    marks = [m for box in (band.box(lo - e, hi + e, *sorted((c - way * e, c + way * (hi - lo + 0.4))))
                                           for c, way in ((band.c1, 1), (band.c0, -1))) for m in self.sp._swing(box, was)]
                else:
                    me = self._strip(w) if hasattr(self, "_strip") else _strip_on(self, w)
                    if me is None:
                        continue
                    lo, hi = me.span(o)
                    marks = [m for side in (1, -1)
                             for m in _swing_on(self, me, (lo - e, side * (me.half - e), hi + e, side * (me.half + hi - lo + 0.4)))]
                if any(clip(ln, room) for m in marks for ln in _strokes_of(m)):
                    doors.append(o["id"])
        if doors:
            self.draft.look.append(f"{self.change.what} ({wall['id']}): it stands in the swing of {', '.join(doors)}, which can no longer open all the way. "
                                   "Put in ask_person which of the two moves, or whether the door opens the other way")

    def _joint(self, host, c0, c1, k) -> tuple:
        """Where a wall stands against `host`: (host's band, its face there, from, to). `k`: the end that runs into it."""
        band = _Band(self.view, host, _off(self.view, [host]))
        return band, (band.c1 if k == 0 else band.c0), c0, c1

    def _through(self, host, c0, c1, k) -> bool:
        """The host's face is drawn on behind the wall that stands against it."""
        band, c, s0, s1 = self._joint(host, c0, c1, k)
        x0, y0, x1, y1 = band.line(s0, c, s1, c)
        way, at, lo, hi = ("level", y0, *sorted((x0, x1))) if band.level else ("up", x0, *sorted((y0, y1)))
        return any(r[1] <= lo + 0.6 and r[2] >= hi - 0.6 for r in self.view.lines.near(way, at, 1.0))

    def _close(self, host, c0, c1, k, g) -> None:
        """The host's face is drawn on where the wall stood, from line end to line end in the pens that stop there."""
        if self._through(host, c0, c1, k):
            return
        band, c, s0, s1 = self._joint(host, c0, c1, k)
        x0, y0, x1, y1 = band.line(s0, c, s1, c)
        way, at, lo, hi = ("level", y0, *sorted((x0, x1))) if band.level else ("up", x0, *sorted((y0, y1)))
        i = 0 if band.level else 1
        rows = [(str(m.pen), ln) for m, ln in self.sp._by_line(way, at, lo - 2, hi + 2) if m.kind == "line"]
        stops = {(pen, round(ln[1 - i], 1)): (ln, b[i]) for pen, ln in rows for other, b in rows if pen == other and abs(ln[1 - i] - b[1 - i]) < 0.1
                 and abs(ln[i + 2] - lo) < 1.5 and abs(b[i] - hi) < 1.5}
        g.adds += [{"like": list(ln), "lines": [[ln[2], ln[1], to, ln[1]] if band.level else [ln[0], ln[3], ln[0], to]]} for ln, to in stops.values()] \
            or [{"like": self._face(host), "lines": [[x0, y0, x1, y1]]}]

    def _open(self, host, c0, c1, k, g) -> None:
        band, c, s0, s1 = self._joint(host, c0, c1, k)
        e = 0.6 / self.view.per_ft
        g.cuts.append({"box": band.box(s0, s1, c - e, c + e), "run": "level" if band.level else "up"})

    def _broken(self) -> bool:
        """This office stops a wall's face where another wall stands against it."""
        seen = [self._through(w, *(_Band(self.view, a, (0, 0)).__dict__[c] for c in ("c0", "c1")), k)
                for a in self.stay for w, k in _met(a, [w for w in self.stay if w is not a])]
        return bool(seen) and sum(seen) * 2 < len(seen)

    def _hatch(self, like, band, runs, g, whole=None) -> None:
        """The hatch of a wall that is there, carried on over new wall. Its tiles are cut from a stretch with no opening.
        `whole`, a place in this same wall: every line in it is carried on, its layers too, but not what runs on there."""
        step = self._step(like)
        if whole is None and not step:
            return
        if whole is None:                                   # the same hatch in a wall that runs the same way
            like = next((w for w in (like, *self.stay) if place.straight(w) == ("x" if band.wide else "z") and self._found(w)
                         and abs(w["thickness"] - like["thickness"]) < 0.01 and abs((self._step(w) or 0) - step) < 0.2), like)
        its, a, tile = self._tile(like, step)
        pad, per = its.c1 - its.c0, step / self.view.per_ft if step else None
        if its.wide != band.wide or tile <= pad / 4 or abs(pad - (band.c1 - band.c0)) > 0.02:
            self.draft.look.append(f"{self.change.what}: only the two faces of the wall are drawn here. Add its hatch or layers by hand, if it has any")
            return
        source = its.box(a, a + tile, its.c0, its.c1)
        keep = []
        if whole is not None:
            way = "level" if its.level else "up"
            on = self._passing(whole, way)
            keep = [m for key, ms in self._passing(source, way).items() if key in on for m in ms] + self._across(its, source)
        for lo, hi in runs:
            s = lo
            while s < hi - 1e-6:
                n = min(tile, hi - s)
                f = a + ((s - a) % per if per and its.s0 == band.s0 else 0)     # in the same wall the hatch runs on in step
                g.fills.append({"box": band.box(s, s + n, band.c0, band.c1), "from": its.box(f, f + n, its.c0, its.c1),
                                "within": its.box(its.s0 - 2 * pad, its.s1 + 2 * pad, its.c0 - 0.05, its.c1 + 0.05), **_but(keep),
                                **({"slant": True} if whole is None else {})})
                s += n

    def _tile(self, like, step) -> tuple:
        """(its band, from, how long) of a wall's longest stretch with no opening, in whole steps of its hatch."""
        its = _Band(self.view, like, _off(self.view, [like]))
        i, pad = 0 if its.wide else 1, its.c1 - its.c0
        taken = [place.opening_span(like, o) for o in self.sp.before["openings"] if o["wall"] == like["id"]]
        taken += [(b[i], b[i + 2]) for w, _ in self._against(like) for b in (place.wall_box(w),)]
        a, b = max(_runs(its.s0, its.s1, taken), key=lambda r: r[1] - r[0], default=(0, 0))
        a, b = a + pad, b - pad                             # not where another wall stands against its end
        per = step / self.view.per_ft if step else None
        return its, a, math.floor((b - a) / per - 1) * per if per else b - a

    def _against(self, wall) -> list:
        """The walls that stand against this one somewhere along it."""
        return [(w, k) for w in self.then if w["id"] != wall["id"] and place.straight(w) for m, k in _met(w, [wall])]

    def _step(self, wall):
        band = _Band(self.view, wall, _off(self.view, [wall]))
        return self.sp._hatch_step(band.box(band.s0, band.s1, band.c0, band.c1))

    def _sibling(self, wall, new):
        """(its wall, the opening) to copy: the same kind, in a wall that stands the same way, the nearest in width, inside
        the house or around it like the new one's."""
        walls = {w["id"]: w for w in self.stay if place.straight(w) == place.straight(wall)}
        now = {o["id"] for o in self.sp.after["openings"]}
        same = [o for o in self.sp.before["openings"] if o["wall"] in walls and o["id"] in now and o["kind"] == new["kind"]
                and bool(o.get("sliding")) == bool(new.get("sliding")) and all(self.view.on(e) is not None for e in _jambs(walls[o["wall"]], o))]
        best = min(same, key=lambda o: (o["wall"] != new["wall"], self._outer(walls[o["wall"]]) != self._outer(wall),
                                       abs(o["width"] - new["width"])), default=None)
        return best and (walls[best["wall"]], best)


class Side(_Drawn):
    """On an elevation: a window or door in a wall that is seen from there."""

    def draw(self, g) -> bool:
        c = self.change
        mine = self._seen(self.sp.before if c.old else self.sp.after, c.part)
        if self._at_an_angle((c.old or c.new) if c.kind == "wall" else c.host):
            return self.by_hand("it stands at an angle, so this elevation may show it, narrower than it is")
        if not mine:
            return False                                    # not seen from this side
        if c.kind == "wall":
            return self.by_hand("this elevation shows it, and with it the roof and the ground change")
        if self.sp.picture or self.sp._pens(self.view):
            return self.by_hand("this elevation is a picture or a gray background")
        return (self.gone if c.old else self.new)(mine, g)

    def gone(self, mine, g) -> bool:
        if not self._found(mine):
            return self.by_hand("it is not on this elevation where the 3D has it")
        ring = self._ring(mine)
        foot = 0 if any(e.what == "sill" for e in mine) else 1.2
        self._clear(ring, g, foot)
        self._wall_again((*ring[:3], ring[3] - foot), g)
        if not self._tag_out(ring, 0, g):
            self.draft.look.append(f"{self.change.what} ({self.change.part}): its tag was not found beside it on this elevation: take it out, if it has one")
        for x, rows, words, ticks in self.sp.sill_notes(self.view, ring):
            g.cuts += [{"box": (x - 0.4, a - 0.6, x + 0.4, b + 0.6), "run": "up"} for a, b in rows]
            g.drops += [{"box": grown(t, 0.1)} for t in ticks]
            self._out(words, g)
        self.sp.moved_on_sides.append((self.view, self.change, ring, None))
        return True

    def new(self, mine, g) -> bool:
        o = self.change.new
        stays = {x["id"] for x in self.sp.after["openings"]}
        same = [(x, e) for x in self.sp.before["openings"] if x["id"] in stays and x["kind"] == o["kind"] and bool(x.get("sliding")) == bool(o.get("sliding"))
                for e in (self._seen(self.sp.before, x["id"]),) if e and self._found(e)]
        if not same:
            return self.by_hand(f"there is no {o['kind']} on this elevation to copy")
        apart = lambda x: abs(x["width"] - o["width"]) + abs(x["height"] - o["height"])
        twin, its = min(same, key=lambda t: apart(t[0]))
        was, off, trim = self._ring(its), self._shift(its), self.sp._trim(self.view, its, self._shift(its))
        now = self._ring(mine, off, trim)
        # only as far as the frame that is copied: a line of siding may pass close by
        frame = [m.box for m in self.sp.sheet.marks if m.kind in ("line", "fill") and all(inside(q, was) for q in m.pts)]
        k = [(now[i + 2] - now[i]) / (was[i + 2] - was[i]) for i in (0, 1)]
        self._clear(tuple(now[i % 2] + (pick(b[i] for b in frame) - was[i % 2]) * k[i % 2] + 0.1 * way for i, (pick, way) in
                          enumerate(((min, -1), (min, -1), (max, 1), (max, 1)))), g, 0 if any(e.what == "sill" for e in mine) else 0.6)
        g.copies.append({"from": was, "to": now, **_but(self._ticks(was, "up") + self._ticks(was, "level"))})
        if any(inside(p.mid, was) for p in self.sp.phrases) and apart(twin) < 0.02:
            g.rows.append({"from": was, "to": now, "words": {}})
        tag = self._tag_too(was, now, 0, g) if apart(twin) < 0.02 else None
        high = self.sp.sill_notes(self.view, was) if apart(twin) < 0.02 and abs(twin["sill"] - o["sill"]) < 0.01 else []
        by = ((now[0] + now[2] - was[0] - was[2]) / 2, 0.0)
        slid = lambda b: {"from": tuple(b), "to": tuple(v + by[n % 2] for n, v in enumerate(b))}
        for x, rows, words, ticks in high:
            g.adds += [{"like": [x, a, x, b], "lines": [[x + by[0], a, x + by[0], b]]} for a, b in rows]
            g.copies += [slid(grown(t, 0.1)) for t in ticks]
            g.rows += [{**slid(p.box), "words": {}} for p in words]
        self.draft.look.append(f"{self.change.what} ({o['id']}): " + COPIED.format(twin["id"]) + (
            f". It carries the same tag, {tag}, because it is as large" if tag else ". It has no tag here yet") + ("" if high else ". Its height is not dimensioned here"))
        return True

    def wrong(self, there) -> list:
        """What the drawn elevation lacks, or still shows."""
        c = self.change
        jambs = [e for e in self._seen(self.sp.before if c.old else self.sp.after, c.part) if e.what == "jamb"]
        if c.new:
            return [f"{c.part}: its {e.what} is not on the elevation where the new 3D has it" for e in jambs if there.on(e) is None]
        still = [e for e in jambs if self.view.on(e) is not None and there.on(e) is not None and abs(there.on(e) - self.view.on(e)) < 0.5]
        return [f"{c.part}: it still stands on the elevation"] if jambs and len(still) == len(jambs) else []

    # -------- the pieces

    def _at_an_angle(self, wall) -> bool:
        """An outside wall that is not square to the house and faces this side at least a little."""
        if place.straight(wall):
            return False
        i = 1 if place.SIDES[self.view.name][0] == "x" else 0           # the way this elevation looks
        way = 1 if self.view.name in ("south", "east") else -1
        others = [w for w in (self.sp.before if self.change.old else self.sp.after)["walls"] if w["id"] != wall["id"]]
        (ax, az), (bx, bz) = wall["a"], wall["b"]
        out = -(bz - az), bx - ax
        far = [(x - ax) * out[0] + (z - az) * out[1] for w in others for x, z in (w["a"], w["b"])]
        slack = 0.5 * math.dist(wall["a"], wall["b"])
        return (all(f < slack for f in far) and out[i] * way > 0) or (all(f > -slack for f in far) and out[i] * way < 0)

    def _seen(self, model, part) -> list:
        return [e for e in place.side_edges(model, self.view.name) if e.part == part]

    def _found(self, edges) -> bool:
        return sum(self.view.on(e) is not None for e in edges) > len(edges) / 2

    def _shift(self, edges) -> tuple:
        out = {"up": [0.0], "level": [0.0]}
        for e in edges:
            d = self.view.on(e)
            if d is not None:
                out[self.view.line(e)[0]].append(d)
        mid = lambda v: sorted(v[1:] or v)[len(v[1:] or v) // 2]
        return mid(out["up"]), mid(out["level"])

    def _ring(self, edges, off=None, trim=None) -> tuple:
        """The opening with its frame on the sheet, from its edges. A door's ends at its threshold."""
        off = off or self._shift(edges)
        trim = self.sp._trim(self.view, edges, off) if trim is None else trim
        us, jamb = sorted(e.at for e in edges if e.what == "jamb"), next(e for e in edges if e.what == "jamb")
        foot = trim if any(e.what == "sill" for e in edges) else 0.6 / self.view.per_ft
        return tuple(v + off[i % 2] for i, v in enumerate(self.view.box(us[0] - trim, jamb.lo - trim, us[-1] + trim, jamb.hi + foot)))

    def _clear(self, ring, g, foot) -> None:
        """Nothing stands in the ring any more: no line, no mark, no word. `foot`: points left at its foot, for the ground
        under a door."""
        g.drops.append({"box": ring})
        g.cuts.append({"box": (*ring[:3], ring[3] - foot)})
        self._out([p for p in self.sp.phrases if inside(p.mid, ring)], g)

    def _wall_again(self, ring, g) -> None:
        """The siding is carried on where the opening was, from the widest bare stretch of the same wall at the same height."""
        wall = place.wall_box(self.change.host)
        i, sign = (0, 2) if place.SIDES[self.view.name][0] == "x" else (1, 3), place.SIDES[self.view.name][1]
        across = sorted(self.view.box(*(sign * wall[k] if n % 2 == 0 else 0 for n, k in enumerate((i[0], 0, i[1], 0))))[::2])
        taken = [ring] + [self._ring(e) for o in self.sp.before["openings"] for e in (self._seen(self.sp.before, o["id"]),) if e and self._found(e)]
        lo, hi = max(_runs(across[0] + 3, across[1] - 3, [(b[0], b[2]) for b in taken if b[1] < ring[3] and b[3] > ring[1]]),
                     key=lambda r: r[1] - r[0], default=(0, 0))
        if hi - lo < 6:
            self.draft.look.append(f"{self.change.what} ({self.change.part}): the wall where it was is bare. Draw the siding on, if this elevation has any")
            return
        source = (lo, ring[1], hi, ring[3])
        words = [b for p in self.sp.phrases if inside(p.mid, source) for b in self.sp._bubble(p)]
        keep = [m for m in self.sp.sheet.marks if m.kind == "line" and any(all(inside(q, grown(b, 0.5)) for q in m.pts) for b in words)]
        x = ring[0]
        while x < ring[2] - 0.01:
            w = min(hi - lo, ring[2] - x)
            g.fills.append({"box": (x, ring[1], x + w, source[3]), "from": (lo, ring[1], lo + w, source[3]), **_but(keep)})
            x += w
