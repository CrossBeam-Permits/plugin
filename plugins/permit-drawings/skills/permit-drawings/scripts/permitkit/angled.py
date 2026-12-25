"""A new or removed wall that does not stand square to the house, or that meets one that does not, and what is in it.

built.py works along the sheet's two directions. Here everything is worked out along the wall itself: `s` runs from
its start to its end and `c` across it, both in feet, and _Strip puts them on the sheet. Its corners are mitred with
a wall that ends where it ends, and stop at the face of a wall it runs into.
"""
from __future__ import annotations

import math
from dataclasses import replace

from . import place
from .built import COPIED, TOUCH, Plan, _Band, _but, _off, _runs
from .redraw import clip, grown, inside

NEAR = 0.7              # points: a line this close to a face, all along it, is that face


class _Strip:
    """A wall's place on the sheet, at any angle."""

    def __init__(self, view, wall, by=(0.0, 0.0)):
        (ax, az), (bx, bz) = wall["a"], wall["b"]
        self.wall, self.long, self.half = wall, math.dist(wall["a"], wall["b"]), wall["thickness"] / 2
        dx, dz = ((bx - ax) / self.long, (bz - az) / self.long) if self.long else (1.0, 0.0)
        x, y = view.sheet(ax, az)
        self.start, self.along, self.over = (x + by[0], y + by[1]), view.by(dx, dz), view.by(-dz, dx)

    def at(self, s, c) -> tuple:
        return tuple(self.start[k] + s * self.along[k] + c * self.over[k] for k in (0, 1))

    def line(self, s0, c0, s1, c1) -> list:
        return [*self.at(s0, c0), *self.at(s1, c1)]

    def corners(self, s0, c0, s1, c1) -> tuple:
        return *self.line(s0, c0, s1, c0), *self.line(s1, c1, s0, c1)

    def feet(self, p) -> tuple:
        """(s, c) of a point on the sheet."""
        d = p[0] - self.start[0], p[1] - self.start[1]
        return tuple((d[0] * v[0] + d[1] * v[1]) / (v[0] ** 2 + v[1] ** 2) for v in (self.along, self.over))

    def cross(self, c, other, k):
        """Where this wall's line at `c` meets the other wall's line at `k`: s, or None when they run alike."""
        (s0, c0), (s1, c1) = (self.feet(other.at(s, k)) for s in (0, 1))
        return None if abs(c1 - c0) < 0.1 else s0 + (c - c0) * (s1 - s0) / (c1 - c0)

    def span(self, o) -> tuple:
        return o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2


def on_plan(sp, view, change, draft):
    """What draws this change on a floor plan."""
    wall = (change.old or change.new) if change.kind == "wall" else change.host
    if place.straight(wall) is None:
        return Angled(sp, view, change, draft)
    slanted = place.cut_walls(sp.before if change.old else sp.after, view.name, angled=True) if change.kind == "wall" else ()
    for w in slanted:
        strip = _Strip(view, w)
        for end in ("a", "b"):
            s, c = strip.feet(view.sheet(*wall[end]))
            if -TOUCH < s < strip.long + TOUCH and abs(c) < strip.half + wall["thickness"] / 2 + TOUCH:
                return Angled(sp, view, change, draft)
    plan = Plan(sp, view, change, draft)
    if change.kind == "opening" and change.new and not change.old and place.straight(wall) and plan._sibling(wall, change.new) is None:
        return Angled(sp, view, change, draft)              # its copy has to be turned
    return plan


def _box(points) -> tuple:
    return min(points[::2]), min(points[1::2]), max(points[::2]), max(points[1::2])


def _shares(lines, p, q, near=NEAR) -> list:
    """[(from, to, line)] in shares of p-q of the lines that lie on it."""
    long, out = math.dist(p, q), []
    if long < 0.01:
        return out
    u = (q[0] - p[0]) / long, (q[1] - p[1]) / long
    b = grown(_box((*p, *q)), near)
    for ln in lines:
        if max(ln[0], ln[2]) < b[0] or min(ln[0], ln[2]) > b[2] or max(ln[1], ln[3]) < b[1] or min(ln[1], ln[3]) > b[3]:
            continue
        ends = [((x - p[0]) * u[0] + (y - p[1]) * u[1], (y - p[1]) * u[0] - (x - p[0]) * u[1]) for x, y in (ln[:2], ln[2:])]
        if max(abs(ends[0][1]), abs(ends[1][1])) > near and not _follows(ends, near):
            continue
        a, z = sorted((ends[0][0] / long, ends[1][0] / long))
        if min(z, 1) - max(a, 0) > 1e-6:
            out.append((max(a, 0.0), min(z, 1.0), ln))
    return out


def _follows(ends, near) -> bool:
    """A long line that runs along the short stretch asked about, and drifts off it only further on."""
    (a, c), (b, d) = ends
    return abs(b - a) > 1 and abs((d - c) / (b - a)) < 0.01 and abs(c - a * (d - c) / (b - a)) < near


def _covered(lines, p, q) -> float:
    return 1 - sum(b - a for a, b in _runs(0.0, 1.0, [r[:2] for r in _shares(lines, p, q)]))


class Angled(Plan):
    """On a floor plan, at any angle."""

    def __init__(self, sp, view, change, draft):
        super().__init__(sp, view, change, draft)
        before, after = (place.cut_walls(m, view.name, angled=True) for m in (sp.before, sp.after))
        ids = {w["id"] for w in after}
        self.there, self.then, self.standing = self.there + before, self.then + after, self.stay + [w for w in before if w["id"] in ids]
        self.lines = [ln for _, ln in sp.segments]

    # -------- walls

    def wall_gone(self, wall, g) -> bool:
        me = self._strip(wall)
        if me is None:
            return self.by_hand("it is not on this plan where the 3D has it")
        if self._solid(me):
            return self.by_hand("this office draws its walls as filled shapes")
        ends, joints = self._ends(me, [w for w in self.there if w["id"] != wall["id"]])
        e, met = 1.2 / self.view.per_ft, {k for _, k, *_ in joints}
        self._cut_strip(me, {c: (a - e * (0 not in met), b + e * (1 not in met)) for c, (a, b) in ends.items()}, g)
        kept = {w["id"] for w in self.then}
        for host, k, corner, spots in joints:
            if host.wall["id"] not in kept or spots is None:
                continue
            like = self._pen(host)
            if corner is None:
                face, (s0, s1) = spots
                for a, b in _runs(s0 - e, s1 + e, [host.span(o) for m in (self.sp.before, self.sp.after) for o in m["openings"] if o["wall"] == host.wall["id"]]):
                    self._draw_on(host.at(a, face), host.at(b, face), like, g)
            elif not any(self._touches(host, corner, w) for w in self.then if w["id"] not in (host.wall["id"], wall["id"])):
                for face, s in spots:
                    self._face_to(host, face, s, corner, like, g)
                self._draw_on(host.at(corner, -host.half), host.at(corner, host.half), like, g)
        for w in self.standing:
            host = self._strip(w) if w["id"] in kept else None
            stop = host and self._stops_in(host, me)
            if stop:                                        # it stopped at this one's face: it goes on to its own end
                for c, s in stop[1].items():
                    self._draw_on(host.at(s, c), host.at(stop[0], c), self._pen(host), g)
                self._draw_on(host.at(stop[0], -host.half), host.at(stop[0], host.half), self._pen(host), g)
        for o in self.sp.before["openings"]:
            if o["wall"] == wall["id"]:
                self._symbol_gone(me, o, g)
        pieces = self._pieces(wall)
        if pieces[0] != wall["id"]:
            return True
        self.draft.look.append(f"{self.change.what} ({', '.join(pieces)}): what stood against it (a counter, an outlet, a note that points at it) and the "
                               "two rooms' names and sizes are as they were. Say what each needs. Whether it carries the roof or floor above "
                               "is for an engineer or the City: put it in ask_person")
        return True

    def wall_new(self, wall, g) -> bool:
        like = self._alike(wall)
        if like is None:
            return self.by_hand("there is no wall like it on this plan to copy the lines of")
        if self._filled(_Band(self.view, like, _off(self.view, [like]))):
            return self.by_hand("this office draws its walls as filled shapes")
        me = _Strip(self.view, wall, _off(self.view, [like]))
        stays = {w["id"] for w in self.standing}
        ends, joints = self._ends(me, [w for w in self.then if w["id"] != wall["id"]], {w["id"]: _Strip(self.view, w, _off(self.view, [like])) for w in self.then if w["id"] not in stays})
        for w in self.standing:
            host = self._strip(w)
            if host and not any(host.wall is h.wall for h, *_ in joints) and self._crosses(me, host, ends):
                return self.by_hand(f"it crosses {w['id']}")
            stop = host and self._stops_in(host, me)
            if stop:                                        # it ends inside this one: it stops at the face
                e, (s, at) = 0.6 / self.view.per_ft, stop
                out = e if s else -e
                g.cuts.append(self._place((*host.at(at[-host.half], -host.half - e), *host.at(s + out, -host.half - e),
                                           *host.at(s + out, host.half + e), *host.at(at[host.half], host.half + e))))
            elif host and self._ends_partly_in(host, me):
                return self.by_hand(f"{w['id']} ends partly inside it. Put in ask_person where {w['id']} is meant to stop")
        if any(s1 - s0 < TOUCH for s0, s1 in ends.values()):
            return self.by_hand("it lies inside the walls it meets")
        pen = self._face(like)
        holes = [me.span(o) for o in self.sp.after["openings"] if o["wall"] == wall["id"]]
        lines = [me.line(a, c, b, c) for c, (s0, s1) in ends.items() for a, b in _runs(s0, s1, holes)]
        met = {k for _, k, *_ in joints}
        lines += [me.line(s, -me.half, s, me.half) for k, s in ((0, 0.0), (1, me.long)) if k not in met]
        lines += [me.line(s, -me.half, s, me.half) for h in holes for s in h if 0 < s < me.long]
        g.adds.append({"like": pen, "lines": lines})
        (a0, a1), (b0, b1) = ends[-me.half], ends[me.half]
        self._hatch_on(like, me, _runs(min(a0, b0), max(a1, b1), holes), g, (*me.line(a0, -me.half, a1, -me.half), *me.line(b1, me.half, b0, me.half)))
        pieces = self._pieces(wall)
        names, layers = ", ".join(pieces), self._layers(like) if pieces[0] == wall["id"] else 0
        if layers:
            self.draft.look.append(f"{self.change.what} ({names}): the wall it takes its lines from ({like['id']}) shows {layers} more line(s) between its two faces, "
                                   "its layers. Draw them in this one by hand, or say that it is a plainer wall")
        opens, named = self._broken(), []
        for host, _, corner, spots in joints:
            if spots is None or host.wall["id"] not in stays:       # a new one draws its own end
                continue
            if corner is None:
                face, (s0, s1) = spots
                if opens:
                    self._cut_line(host, s0, s1, face, g)
                into = [o["id"] for o in self.sp.after["openings"] if o["wall"] == host.wall["id"] for a, b in (host.span(o),) if a < s1 and b > s0]
                if into:
                    named += into
                    self.draft.look.append(f"{self.change.what} ({wall['id']}): it runs into {', '.join(into)}, not into wall. Put in ask_person which of the two moves")
                continue
            e = 0.6 / self.view.per_ft
            g.cuts.append(self._place(host.corners(corner - e, -host.half + e / 3, corner + e, host.half - e / 3)))
            at, end = dict(spots), max(corner, *(s for _, s in spots)) + e if corner else min(corner, *(s for _, s in spots)) - e
            low, high = -host.half + e / 3, host.half - e / 3      # what lies between its faces stops where the two walls meet
            g.cuts.append(self._place((*host.at(at[-host.half], low), *host.at(end, low), *host.at(end, high), *host.at(at[host.half], high))))
            if self._layers(host.wall):
                self.draft.look.append(f"{self.change.what} ({wall['id']}): the lines inside {host.wall['id']}, its layers, stop short of the slanted line where "
                                       "the two walls meet. Run them on to it by hand")
            for face, s in spots:
                self._face_to(host, face, corner, s, self._pen(host), g)
        e = 1 / self.view.per_ft
        self._in_a_swing(wall, me.corners(max(a0, b0) + e, e - me.half, min(a1, b1) - e, me.half - e), named)
        if pieces[0] == wall["id"]:
            self.draft.look.append(f"{self.change.what} ({names}): it has no size, no tag and no wall type yet, and what it runs through (a "
                                   "counter, an outlet, a room's name and size) is as it was. Add or move what the sheet needs, and its angle where "
                                   "the sheet gives sizes" + (". When these pieces stand for a curved wall, it is drawn in the pieces the 3D has: give "
                                                              "its radius" if len(pieces) > 2 else ""))
        return True

    # -------- windows and doors

    def opening_gone(self, wall, g) -> bool:
        if not any(w["id"] == wall["id"] for w in self.then):
            return False                                    # it went with its wall
        me, o, e = self._strip(wall), self.change.old, 1.2 / self.view.per_ft
        if me is None:
            return self.by_hand("its wall is not on this plan where the 3D has it")
        lo, hi = me.span(o)
        self._cut_strip(me, dict.fromkeys((-me.half, me.half), (lo - e, hi + e)), g)
        g.adds.append({"like": self._pen(me), "lines": [me.line(lo - e, c, hi + e, c) for c in (-me.half, me.half)]})
        like = self._alike(wall)
        if like:
            self._hatch_on(like, me, [(lo - e, hi + e)], g)
        tagged = self._symbol_gone(me, o, g)
        self.draft.look.append(f"{self.change.what} ({o['id']}): take its row out of the schedule when no other opening has its tag"
                               + ("" if tagged else ". Its tag was not found beside it: take that out too, if it has one"))
        return True

    def opening_new(self, wall, g) -> bool:
        o, stays = self.change.new, any(w["id"] == wall["id"] for w in self.standing)
        like = self._alike(wall)
        me = self._strip(wall) if stays else like and _Strip(self.view, wall, _off(self.view, [like]))
        if me is None:
            return self.by_hand("its wall is not on this plan where the 3D has it")
        lo, hi = me.span(o)
        over = [x["id"] for x in self.sp.after["openings"] if x["wall"] == wall["id"] and x["id"] != o["id"]
                for a, b in (me.span(x),) if a < hi - TOUCH and b > lo + TOUCH]
        if over:
            return self.by_hand(f"it lies over {', '.join(over)}. Put in ask_person which of them they want")
        found = self._twin(wall, o)
        if found is None:
            return self.by_hand(f"there is no {o['kind']} on this plan to copy")
        its, twin = found
        a, b = its.span(twin)
        e, f, k, deep = 1.2 / self.view.per_ft, 0.3 / self.view.per_ft, (hi - lo) / (b - a), me.half / its.half
        way = 1 if self._inward(its) == self._inward(me) else -1
        # the same place in this wall, turned half around when the house lies on the wall's other side
        put = lambda s, c, far=1.0: ((lo + hi) / 2 + way * (s - (a + b) / 2) * k, way * c * far)
        to = lambda s0, c0, s1, c1, far: tuple(v for p in ((s0, c0), (s1, c0), (s1, c1), (s0, c1)) for v in me.at(*put(*p, far)))
        if stays:
            self._cut_strip(me, dict.fromkeys((-me.half, me.half), (lo, hi)), g)
        region = a - e, -its.half - f, b + e, its.half + f
        source = its.corners(*region)
        g.copies.append(self._again(source, to(*region, deep), self._not_the_openings(its, twin, source)))
        inner = [ln for m, ln in self.sp.segments if all(inside(q, source) for q in m.pts)]
        for s in (a, b):                                    # the end of the wall beside it, where that is one line with the wall's faces
            jamb = its.at(s, -its.half), its.at(s, its.half)
            if _covered(inner, *jamb) < 0.5:
                ends = _shares(self.lines, *jamb)
                if ends:
                    t = put(s, 0)[0]
                    g.adds.append({"like": list(ends[0][2]), "lines": [me.line(t, -me.half, t, me.half)]})
        if o["kind"] == "door" and not o.get("sliding"):
            for side in (1, -1):
                region = a - e, side * (its.half - e), b + e, side * (its.half + b - a + 0.4)
                box = its.corners(*region)
                swing = self._swing_in(its, region)
                if swing:
                    shift = me.half * k ** -1 - its.half      # from face to face, in the copy's own size
                    there = tuple(v for s, c in ((region[0], region[1]), (region[2], region[1]), (region[2], region[3]), (region[0], region[3]))
                                  for v in me.at(*put(s, (c + side * shift) * k)))
                    g.copies.append(self._again(box, there, self._not_its(box, swing)))
        alike = abs(o["width"] - twin["width"]) < 0.01 and abs(o["height"] - twin["height"]) < 0.01
        tag = self._tag_there(its, (a + b) / 2, lambda s, c: me.at(*put(s, c + math.copysign(me.half - its.half, c))), g) if alike else None
        self.draft.look.append(f"{self.change.what} ({o['id']}): " + COPIED.format(twin["id"]) + (
            f". It carries the same tag, {tag}, because it is as large" if tag else ". It has no tag yet: add one, with a schedule row")
            + ". Its place along the wall has no size yet")
        return True

    # -------- is it there, once it is drawn

    def wrong(self, there) -> list:
        c = self.change
        wall = (c.old or c.new) if c.kind == "wall" else c.host
        now = there.lines.all
        like = self._alike(wall)
        me = self._strip(wall) or _Strip(self.view, wall, _off(self.view, [like] if like else []))
        if c.kind == "wall":
            mine = {w["id"] for w in self.standing}
            ends, _ = self._ends(me, [w for w in (self.there if c.old else self.then) if w["id"] != wall["id"]],
                                 {} if c.old else {w["id"]: _Strip(self.view, w, _off(self.view, [like] if like else [])) for w in self.then if w["id"] not in mine})
            model = self.sp.before if c.old else self.sp.after
            holes = [me.span(o) for o in model["openings"] if o["wall"] == wall["id"]]
            much = [_covered(now, me.at(a, at), me.at(b, at)) for at, (s0, s1) in ends.items() for a, b in _runs(s0, s1, holes) if b - a > 0.3]
            if c.new:
                return [f"{c.part}: its face is not where the new 3D has it"] * any(v < 0.8 for v in much) + self._against_the_walls(now, me, holes, like)
            return [f"{c.part}: it still stands on the sheet"] * any(v > 0.5 for v in much)
        lo, hi = me.span(c.old or c.new)
        jambs = [_covered(now, me.at(s, -me.half), me.at(s, me.half)) > 0.5 for s in (lo, hi)]
        if c.old:
            return [f"{c.part}: it still stands on the sheet"] * all(jambs)
        # some offices draw a window's frame along the wall's faces: then the ones that are there look shut as well
        shut = self._closed(now, me, c.new) and not any(self._closed(self.lines, its, o) for w in self.standing for its in (self._strip(w),) if its
                                                        for o in self.sp.before["openings"] if o["wall"] == w["id"])
        return [f"{c.part}: its jamb is not where the new 3D has it"] * (not all(jambs)) + [f"{c.part}: the wall is drawn on through it"] * shut

    def _against_the_walls(self, now, me, holes, like) -> list:
        """A new wall's faces against where all the walls stand, not against how they were worked out for drawing: they
        are there wherever no other wall is, and not inside one. Nor does a wall go on inside this one."""
        out, by, e = [], _off(self.view, [like] if like else []), 0.1
        hosts = [self._strip(w) or _Strip(self.view, w, by) for w in self.then if w["id"] != me.wall["id"]]
        for c in (-me.half, me.half):
            line = me.line(0, c, me.long, c)
            taken = lambda walls, more, ends: [(a * me.long, z * me.long) for h in walls for a, z in
                                               (clip(line, h.corners(-ends, -h.half - more, h.long + ends, h.half + more)) or (0, 0),) if z > a]
            bare = [_covered(now, me.at(a, c), me.at(b, c)) for a, b in _runs(0.0, me.long, holes + [(a - e, b + e) for a, b in taken(hosts, e, 0.5)])
                    if b - a > 0.3]
            into = [_covered(now, me.at(a, c), me.at(b, c)) for a, b in taken([h for h in hosts if not self._stops_in(h, me)], -e / 2, -e / 2) if b - a > 0.2]
            out += [f"{me.wall['id']}: part of its face is missing"] * any(v < 0.95 for v in bare)
            out += [f"{me.wall['id']}: its face runs on into another wall"] * any(v > 0.5 for v in into)
        for h in hosts:
            stop = self._stops_in(h, me)
            if stop and any(_covered(now, h.at(s, c), h.at(stop[0], c)) > 0.5 for c, s in stop[1].items() if abs(stop[0] - s) > 0.1):
                out.append(f"{h.wall['id']}: it runs on into {me.wall['id']}")
        return list(dict.fromkeys(out))

    @staticmethod
    def _closed(lines, me, o) -> bool:
        """Both faces of the wall run on across the opening."""
        (lo, hi), quarter = me.span(o), o["width"] / 4
        return all(_covered(lines, me.at(lo + quarter, at), me.at(hi - quarter, at)) > 0.8 for at in (-me.half, me.half))

    def _pieces(self, wall) -> list:
        """The walls at an angle that come or go with this one, end to end: a curved wall is many in the 3D."""
        old, new = ({w["id"]: w for w in m["walls"]} for m in (self.sp.before, self.sp.after))
        mine, other = (old, new) if self.change.old else (new, old)
        left = {i: w for i, w in mine.items() if i not in other and place.straight(w) is None}
        run = {wall["id"]: wall}
        while True:
            more = {i: w for i, w in left.items() if i not in run and any(math.dist(w[a], r[b]) < TOUCH for r in run.values() for a in "ab" for b in "ab")}
            if not more:
                return sorted(run, key=lambda i: (i in left, list(mine).index(i)))
            run.update(more)

    # -------- where it stands

    def _strip(self, wall):
        """The wall on the sheet, laid on the lines that draw it. None when they are not there."""
        if place.straight(wall):
            return _Strip(self.view, wall, _off(self.view, [wall])) if self._found(wall) else None
        me, found = _Strip(self.view, wall), []
        thick = math.hypot(*me.over)
        for c in (-me.half, me.half):
            p, q = me.at(0, c), me.at(me.long, c)
            rows: dict = {}
            for a, b, ln in _shares(self.lines, p, q, place.REACH):
                rows.setdefault(round((me.feet(((ln[0] + ln[2]) / 2, (ln[1] + ln[3]) / 2))[1] - c) * thick, 1), []).append((a, b))
            much = {d: 1 - sum(b - a for a, b in _runs(0.0, 1.0, r)) for d, r in rows.items()}
            best = max(much, key=lambda d: (much[d], -abs(d)), default=None)
            if best is None or much[best] < 0.3:
                return None
            found.append(best / thick)
        by = sum(found) / 2
        return _Strip(self.view, wall, (by * me.over[0], by * me.over[1]))

    def _ends(self, me, others, new=None) -> tuple:
        """({face: (from, to)}, [(the wall it meets, at which end, where that wall ends or None, spots or None)]).

        spots: for a wall it runs into, (that wall's face, (from, to) along it); for a wall that ends there too,
        [(face, where the two faces meet)]; None at a corner of other walls, which stays as it is. `new`: {id: place} of
        walls that are not on the sheet yet."""
        ends, joints = {-me.half: [0.0, me.long], me.half: [0.0, me.long]}, []
        hosts = [(w, h) for w in others for h in ((new or {}).get(w["id"]) or self._strip(w),) if h]
        for w, host in hosts:
            for k, s in ((0, 0.0), (1, me.long)):
                if any(h is not host and self._between(me, k, h, host) for _, h in hosts):
                    continue
                hs, hc = host.feet(me.at(s, 0))
                if not -me.half - TOUCH < hs < host.long + me.half + TOUCH or abs(hc) > host.half + me.half + TOUCH:
                    continue
                corner = next((x for x in (0.0, host.long) if abs(hs - x) < 1.2 * max(me.half, host.half)), None)
                also = [o for o in others if o is not w and self._touches(host, corner, o)] if corner is not None else ()
                if also:                                    # a corner of two other walls: it stops where it comes out of them
                    over = [host.feet(at.at(s, c))[0] for o in also for at in (_Strip(self.view, o),) for s in (0, at.long) for c in (-at.half, at.half)]
                    reach = sorted((corner, max((x for x in over if abs(x - corner) < 1.0), key=lambda x: x if corner else -x, default=corner)))
                    room = host.corners(min(0.0, reach[0]), -host.half, max(host.long, reach[1]), host.half)
                    for c in ends:
                        out = clip(me.line(-9, c, me.long + 9, c), room)
                        if out:
                            x = out[1 - k] * (me.long + 18) - 9
                            ends[c][k] = max(ends[c][k], x) if k == 0 else min(ends[c][k], x)
                    joints.append((host, k, corner, None))
                    continue
                if corner is None or me.cross(0, host, 0) is None:
                    near = math.copysign(host.half, host.feet(me.at(me.long - s, 0))[1])
                    meets = {c: me.cross(c, host, near) for c in ends}
                    if None in meets.values():
                        continue
                    for c, x in meets.items():
                        ends[c][k] = x
                    joints.append((host, k, None, (near, tuple(sorted(host.feet(me.at(x, c))[0] for c, x in meets.items())))))
                    continue
                spots, way = [], (1 if k == 0 else -1) * (1 if corner == 0 else -1)
                for c in ends:                              # the face on the left of one wall goes on as the right of the other
                    face = -way * math.copysign(host.half, c)
                    ends[c][k] = me.cross(c, host, face)
                    spots.append((face, host.feet(me.at(ends[c][k], c))[0]))
                joints.append((host, k, corner, spots))
        return {c: tuple(v) for c, v in ends.items()}, joints

    @staticmethod
    def _between(me, k, mid, other) -> bool:
        """This wall runs into `mid` at its end k, and the other wall lies on the far side of it."""
        s, c = mid.feet(me.at(k * me.long, 0))
        if not 1.2 * max(me.half, mid.half) < s < mid.long - 1.2 * max(me.half, mid.half) or abs(c) > mid.half + me.half + TOUCH:
            return False
        side = math.copysign(1, mid.feet(me.at((1 - k) * me.long, 0))[1])
        return all(side * mid.feet(other.at(s, 0))[1] < mid.half + TOUCH for s in (0, other.long))

    @staticmethod
    def _stops_in(host, me):
        """(at which end, {face: where it meets this wall}) for a wall whose whole end lies inside this one, away from this one's ends."""
        for s in (0.0, host.long):
            at = [me.feet(host.at(s, c)) for c in (-host.half, host.half)]
            if all(me.half < a < me.long - me.half and abs(c) < me.half + 0.02 for a, c in at):
                near = math.copysign(me.half, me.feet(host.at(host.long - s, 0))[1])
                meets = {c: host.cross(c, me, near) for c in (-host.half, host.half)}
                if None not in meets.values():
                    return s, meets
        return None

    @staticmethod
    def _ends_partly_in(host, me) -> bool:
        """One corner of the wall's end lies inside this one, away from its ends, and the other does not."""
        for s in (0.0, host.long):
            at = [me.feet(host.at(s, c)) for c in (-host.half, host.half)]
            if all(me.half < a < me.long - me.half for a, _ in at) and sum(abs(c) < me.half - 0.02 for _, c in at) == 1:
                return True
        return False

    def _touches(self, host, s, wall) -> bool:
        """The other wall reaches the host's end at s."""
        a, c = _Strip(self.view, wall).feet(host.at(s, 0))
        return -host.half - TOUCH < a < math.dist(wall["a"], wall["b"]) + host.half + TOUCH and abs(c) < wall["thickness"] / 2 + host.half + TOUCH

    def _crosses(self, me, host, ends) -> bool:
        """The other wall runs through both faces of this one."""
        def through(c):
            s = me.cross(c, host, 0)
            return s is not None and ends[c][0] + TOUCH < s < ends[c][1] - TOUCH and TOUCH < host.feet(me.at(s, c))[0] < host.long - TOUCH
        return all(map(through, ends))

    def _inward(self, me) -> bool:
        """Most of the house lies on the wall's `+c` side."""
        mids = [me.feet(self.view.sheet(*((w["a"][k] + w["b"][k]) / 2 for k in (0, 1))))[1] for w in self.sp.after["walls"]]
        return sum(mids) > 0

    def _outer(self, wall) -> bool:
        if place.straight(wall):
            return super()._outer(wall)
        me = _Strip(self.view, wall)
        far = [me.feet(self.view.sheet(*w[end]))[1] for w in self.standing if w["id"] != wall["id"] for end in ("a", "b")]
        return all(c < me.half + TOUCH for c in far) or all(c > -me.half - TOUCH for c in far)

    def _solid(self, me) -> bool:
        """The wall is a filled shape."""
        room = me.corners(-me.half, -me.half - TOUCH, me.long + me.half, me.half + TOUCH)
        for m in self.sp.sheet.marks:
            if m.kind == "fill" and all(inside(q, room) for q in m.pts):
                at = [me.feet(q) for q in m.pts]
                if max(s for s, _ in at) - min(s for s, _ in at) > 4 * me.half and max(c for _, c in at) - min(c for _, c in at) > 1.2 * me.half:
                    return True
        return False

    # -------- the pieces

    @staticmethod
    def _place(corners) -> dict:
        return {"box": _box(corners), "corners": corners}

    def _again(self, source, to, keep) -> dict:
        return {"from": _box(source), "to": _box(to), "from_corners": source, "corners": to, **_but(keep)}

    def _pen(self, me) -> list:
        """A line of the wall's own, to take the pen of."""
        if place.straight(me.wall):
            return self._face(me.wall)
        rows = [r for c in (-me.half, me.half) for r in _shares(self.lines, me.at(0, c), me.at(me.long, c))]
        return list(max(rows, key=lambda r: r[1] - r[0])[2])

    def _layers(self, wall) -> int:
        """How many lines run all along between a wall's two faces."""
        its, a, tile = self._tile(wall, None)
        me = self._strip(wall)
        s0, s1 = sorted(me.feet(its.line(s, its.c0, s, its.c0)[:2])[0] for s in (a, a + max(tile, 0.1)))
        room = me.corners(s0, 0.1 - me.half, s1, me.half - 0.1)
        ats = {round(me.feet(ln[:2])[1], 1) for ln in self.lines for c in (clip(ln, room),) if c and (c[1] - c[0]) * math.dist(ln[:2], ln[2:]) > 0.9 * (s1 - s0) * self.view.per_ft}
        return len(ats)

    def _cut_strip(self, me, ends, g) -> None:
        """The wall's lines are taken out between its ends, but not what only crosses it."""
        e = 1.2 / self.view.per_ft
        (a0, a1), (b0, b1) = ends[-me.half], ends[me.half]
        slope = lambda a, b: (b - a) / (2 * me.half) * e
        room = (*me.at(a0 - slope(a0, b0), -me.half - e), *me.at(a1 - slope(a1, b1), -me.half - e),
                *me.at(b1 + slope(a1, b1), me.half + e), *me.at(b0 + slope(a0, b0), me.half + e))
        g.cuts.append({**self._place(room), "run": "level"})

    def _cut_line(self, me, s0, s1, c, g) -> None:
        """One line of a wall is taken out from s0 to s1."""
        e = 0.6 / self.view.per_ft
        s0, s1 = sorted((s0, s1))
        g.cuts.append({**self._place(me.corners(s0, c - e, s1, c + e)), "run": "level"})

    def _draw_on(self, p, q, like, g) -> None:
        """The line from p to q, where the sheet has none yet."""
        long = math.dist(p, q)
        at = lambda t: (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
        lines = [[*at(a), *at(b)] for a, b in _runs(0.0, 1.0, [r[:2] for r in _shares(self.lines, p, q)]) if (b - a) * long > 0.3]
        if lines:
            g.adds.append({"like": like, "lines": lines})

    def _face_to(self, host, face, s, to, like, g) -> None:
        """A wall's face that ends at s ends at `to`."""
        out = 1 if max(s, to) > host.long / 2 else -1
        if (to - s) * out > 0:
            self._draw_on(host.at(s, face), host.at(to, face), like, g)
        elif abs(to - s) * self.view.per_ft > 0.3:
            self._cut_line(host, to, s, face, g)

    def _hatch_on(self, like, me, runs, g, trim=None) -> None:
        step = self._step(like)
        if not step:
            return
        its, a, tile = self._tile(like, step)
        if tile <= (its.c1 - its.c0) / 4 or abs(its.c1 - its.c0 - 2 * me.half) > 0.02:
            self.draft.look.append(f"{self.change.what}: only the two faces of the wall are drawn here. Add its hatch by hand")
            return
        within = its.box(its.s0 - 2, its.s1 + 2, its.c0 - 0.05, its.c1 + 0.05)
        for s, end in runs:
            while s < end - 1e-6:
                n = min(tile, end - s)
                source = (*its.line(a, its.c0, a + n, its.c0), *its.line(a + n, its.c1, a, its.c1))
                to = me.corners(s, -me.half, s + n, me.half)
                g.fills.append({"box": _box(to), "corners": to, "from": _box(source), "from_corners": source, "within": within, "slant": True, **({"trim": trim} if trim else {})})
                s += n

    def _twin(self, wall, new):
        """(its wall's place, the opening) to copy: the same kind, best in this wall, then inside the house or around it
        like the new one's, then the nearest in width."""
        now, out = {o["id"] for o in self.sp.after["openings"]}, []
        for w in self.standing:
            its = self._strip(w)
            for o in self.sp.before["openings"] if its else ():
                if o["wall"] == w["id"] and o["id"] in now and o["kind"] == new["kind"] and bool(o.get("sliding")) == bool(new.get("sliding")) \
                        and all(_covered(self.lines, its.at(s, -its.half), its.at(s, its.half)) > 0.5 for s in its.span(o)):
                    out.append(((w["id"] != wall["id"], self._outer(w) != self._outer(wall), abs(o["width"] - new["width"])), len(out), its, o))
        return min(out)[2:] if out else None

    def _not_the_openings(self, its, twin, source) -> list:
        """What only runs through the opening to copy: a grid line, a fire line, a dimension's tick."""
        if not place.straight(its.wall):
            return []
        band = _Band(self.view, its.wall, _off(self.view, [its.wall]))
        return [*self._along(its.wall, band.box(*place.opening_span(its.wall, twin), band.c0, band.c1)), *self._across(band, _box(source))]

    def _swing_in(self, me, region) -> list:
        """The marks of a door's leaf and swing in this part of the sheet, (from, face, to, far) along the wall."""
        room, per = me.corners(*region), self.view.per_ft
        near = [m for m in self.sp.sheet.marks if m.kind == "line" and all(inside(q, room) for q in m.pts)]
        flat = [replace(m, pts=[tuple(v * per for v in me.feet(q)) for q in m.pts]) for m in near]
        s0, s1, c0, c1 = region[0], region[2], *sorted((region[1], region[3]))
        found = self.sp._swing(tuple(v * per for v in (s0, c0, s1, c1)), tuple(v * per for v in (s0, -me.half, s1, me.half)), flat)
        return [m for m, f in zip(near, flat) if any(f is x for x in found)]

    def _symbol_gone(self, me, o, g) -> bool:
        """A door's leaf and swing, and an opening's tag, go with it. False when no tag is beside it."""
        (lo, hi), e = me.span(o), 1.2 / self.view.per_ft
        if o["kind"] == "door" and not o.get("sliding"):
            for side in (1, -1):
                region = lo - e, side * (me.half - e), hi + e, side * (me.half + hi - lo + 0.4)
                if self._swing_in(me, region):
                    g.drops.append(self._place(me.corners(*region)))
        found = self._tag_by(me, (lo + hi) / 2)
        if found:
            self._out([found[0]], g)
            g.drops += [{"box": grown(b, 0.3)} for b in found[1]]
        return bool(found)

    def _tag_by(self, me, mid):
        """(the tag on the middle line of an opening, the boxes of its bubble), or None."""
        lengths, found = {id(p) for p, _ in self.sp.lengths}, []
        for p in self.sp.phrases:
            s, c = me.feet(p.mid)
            if id(p) not in lengths and abs(s - mid) < 0.35 and abs(c) - me.half < 4:
                around = self.sp._bubble(p)
                if around:
                    found.append((abs(c), len(found), p, around))
        return min(found)[2:] if found else None

    def _tag_there(self, its, mid, put, g):
        """The tag of the opening at `mid`, upright beside the new one as well. Its words, or None."""
        found = self._tag_by(its, mid)
        if not found:
            return None
        p, around = found
        to = put(*its.feet(p.mid))
        by, box = (to[0] - p.mid[0], to[1] - p.mid[1]), grown(_box([v for b in (p.box, *around) for v in b]), 0.5)
        g.rows.append({"from": box, "to": tuple(v + by[k % 2] for k, v in enumerate(box)), "words": {}, "lines": True})
        return p.text.strip()
