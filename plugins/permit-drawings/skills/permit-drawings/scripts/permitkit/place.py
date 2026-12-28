"""Find a CrossBeam 3D's plan, elevation and section views on sheets another office drew.

    views = place.find(model, lines, width, height)       # [View]: which view, scale, turn, place, how exact

Nobody tells it where a view is. The 3D's wall faces (or an elevation's window and door edges) are laid over
the sheet's long straight lines at every printed scale and turn, and the place where most of them land on a
line wins. Then the middle of the leftover distances settles the last fraction of a point, and those distances
are the view's measured error.

A view is only used when enough edges land, they land closely, and no second place fits as well. Otherwise it is
left out and `why_not` says so in words for the person. A part of the 3D that is not on the sheet where the rest
of the view says it should be (another layout option, an old design) is reported part by part: see `View.on`.

3D axes: feet, x east, y up, z south. Sheet: points from the top left. Geometry only: it reads no words.
"""
from __future__ import annotations

import collections
import copy
import statistics
import re
from dataclasses import dataclass, field

from .units import ScaleError, parse_scale_label

PT_PER_FT = 864.0
#: One foot printed at 1:n is PT_PER_FT / n points. US scales by n, then the metric ones.
SCALES = {'1/16" = 1\'-0"': 192, '3/32" = 1\'-0"': 128, '1/8" = 1\'-0"': 96, '3/16" = 1\'-0"': 64,
          '1/4" = 1\'-0"': 48, '3/8" = 1\'-0"': 32, '1/2" = 1\'-0"': 24, '3/4" = 1\'-0"': 16, '1" = 1\'-0"': 12,
          "1:200": 200, "1:100": 100, "1:75": 75, "1:50": 50, "1:25": 25, "1:20": 20}
CUT = 4.0                   # feet above the floor: where a plan is cut
ORIGIN = 4000               # points: how far off the sheet a view's own zero may lie
BIAS = 40000                # room to shift both ways
REACH = 2.2                 # points: a line this close to an edge can be that edge
CLOSE = 1.6                 # points: the most the settled edges may be off, nine times in ten
CLOSE_FT = 1.2 / 12         # and the same in the house's own size, so a tiny scale cannot hide a bad fit
CLOSE_IN = 0.75             # inches of the house: a line that was drawn must sit this close to where the new 3D has it
MIDDLE = 0.5                # points: the most the middle edge may be off; edges near lines by chance are about 1 off
CHANCE = 0.55               # the least a fit must beat what the same edges land on when slid about at random
SMALLEST, LARGEST = 8.0, 80.0       # points per foot: the sizes a view is looked for at
#: The least share of a view's edges that must be on the sheet.
NEED = {"plan": 0.6, "elevation": 0.65, "section": 0.75}
SIDES = {"south": ("x", 1), "north": ("x", -1), "west": ("z", 1), "east": ("z", -1)}


@dataclass(frozen=True)
class Edge:
    """A straight edge of a part: at `at` on its own axis, running from `lo` to `hi` on the other (feet)."""
    axis: str               # "u" is across the view, "v" is down it
    at: float
    lo: float
    hi: float
    part: str
    what: str               # face | end | jamb | sill | head | corner


def printed_scales(texts) -> dict:
    """The scales a sheet prints, such as 3/8" = 1'-0" or 1:50, as {label: n}. Empty when it prints none."""
    out = {}
    for t in texts:
        t = t.translate({0x2019: "'", 0x2032: "'", 0x201D: '"', 0x2033: '"'}).replace("''", '"')
        for m in re.finditer(r"""(\d+(?:[- ]\d+)?(?:/\d+)?)\s*"\s*=\s*1\s*'\s*(?:-?\s*0\s*")?""", t):
            label = f"{m.group(1).replace(' ', '-')}\" = 1'-0\""
            try:
                out[label] = 1 / parse_scale_label(label)
            except (ScaleError, ZeroDivisionError):
                pass
        for m in re.finditer(r"(?<![\d:.])1\s*:\s*(\d{2,3})(?![\d:.])", t):
            out[f"1:{int(m.group(1))}"] = float(m.group(1))
    return {k: n for k, n in out.items() if 6 <= n <= 240}


# ------------------------------------------------------------------ the 3D's edges

def straight(wall) -> str | None:
    """The axis a wall runs along, or None for one at an angle."""
    (ax, az), (bx, bz) = wall["a"], wall["b"]
    return "z" if abs(ax - bx) < 0.01 else "x" if abs(az - bz) < 0.01 else None


def wall_box(wall) -> tuple:
    """(x0, z0, x1, z1) of a straight wall."""
    (ax, az), (bx, bz), t = wall["a"], wall["b"], wall["thickness"] / 2
    if straight(wall) == "z":
        return min(ax, bx) - t, min(az, bz), max(ax, bx) + t, max(az, bz)
    return min(ax, bx), min(az, bz) - t, max(ax, bx), max(az, bz) + t


def opening_span(wall, opening) -> tuple:
    """Where an opening starts and ends along its straight wall, in the 3D's own feet."""
    i = 0 if straight(wall) == "x" else 1
    way = 1 if wall["b"][i] >= wall["a"][i] else -1
    mid = wall["a"][i] + way * opening["offset"]
    return mid - opening["width"] / 2, mid + opening["width"] / 2


def opening_heights(opening) -> tuple:
    """The heights of an opening's sill and head. In the 3D a sill is a height in the house, not above its wall's foot."""
    return opening["sill"], opening["sill"] + opening["height"]


def cut_walls(model, level, angled=False) -> list:
    """The straight walls a plan of this level cuts through, or with `angled` the ones that stand at an angle."""
    y = next((lv["y"] for lv in model["levels"] if lv["id"] == level), 0) + CUT
    return [w for w in model["walls"] if (straight(w) is None) == angled and w["bottom"] <= y < max(w["top"], w.get("endTop") or w["top"])]


def low_walls(model, level) -> list:
    """The straight walls that stand on this level's floor and end under the plan's cut, such as a bar's."""
    y = next((lv["y"] for lv in model["levels"] if lv["id"] == level), 0)
    return [w for w in model["walls"] if straight(w) and w["bottom"] <= y + 0.5 and y + 0.5 < max(w["top"], w.get("endTop") or w["top"]) <= y + CUT]


def plan_edges(model, level) -> list:
    """Wall faces and ends, and door and window jambs, with x across and z down."""
    out = []
    walls = {w["id"]: w for w in cut_walls(model, level)}
    for w in walls.values():
        x0, z0, x1, z1 = wall_box(w)
        long = "face" if straight(w) == "z" else "end"
        out += [Edge("u", x0, z0, z1, w["id"], long), Edge("u", x1, z0, z1, w["id"], long)]
        long = "face" if straight(w) == "x" else "end"
        out += [Edge("v", z0, x0, x1, w["id"], long), Edge("v", z1, x0, x1, w["id"], long)]
    for o in model["openings"]:
        w = walls.get(o["wall"])
        if w is None:
            continue
        x0, z0, x1, z1 = wall_box(w)
        for at in opening_span(w, o):
            out.append(Edge("u", at, z0, z1, o["id"], "jamb") if straight(w) == "x" else
                       Edge("v", at, x0, x1, o["id"], "jamb"))
    return out


def seen_from(model, side) -> list:
    """The walls nothing stands in front of, looking at the house from this side: [(wall, box)]."""
    along, sign = SIDES[side]
    i = 0 if along == "x" else 1
    outward = 1 if side in ("south", "east") else -1
    walls = [(w, wall_box(w)) for w in model["walls"] if straight(w)]
    out = []
    for w, b in walls:
        if straight(w) != along:
            continue
        out.append((w, b, [(c[i], c[i + 2], c[3 - i] if outward > 0 else -c[1 - i], o["bottom"], o["top"])
                           for o, c in walls if o is not w
                           and (c[1 - i] > b[3 - i] - 0.05 if outward > 0 else c[3 - i] < b[1 - i] + 0.05)]))
    return out


def side_edges(model, side) -> list:
    """An elevation's edges: jambs, sills and heads of what is seen from this side, and the outside corners.

    u is across the view left to right, v is height, down (so v = -y)."""
    along, sign = SIDES[side]
    out = []
    seen = {}
    for w, b, front in seen_from(model, side):
        i = 0 if along == "x" else 1
        seen[w["id"]] = (w, b, front)
        for o in (o for o in model["openings"] if o["wall"] == w["id"]):
            lo, hi = opening_span(w, o)
            y0, y1 = opening_heights(o)
            if any(a < (lo + hi) / 2 < c and lowest < (y0 + y1) / 2 < top for a, c, _, lowest, top in front):
                continue
            u0, u1 = sorted((sign * lo, sign * hi))
            out += [Edge("u", u0, -y1, -y0, o["id"], "jamb"), Edge("u", u1, -y1, -y0, o["id"], "jamb"),
                    Edge("v", -y1, u0, u1, o["id"], "head")]
            if y0 - w["bottom"] > 0.3:
                out.append(Edge("v", -y0, u0, u1, o["id"], "sill"))
    i = 0 if along == "x" else 1
    for w, b, front in seen.values():
        for at in (b[i], b[i + 2]):             # an outside corner: nothing in front of it, and no wall carries on
            hidden = any(a - 0.05 < at < c + 0.05 and top > w["top"] - 1 for a, c, _, _, top in front)
            goes_on = any(o is not w and abs(c[1 - i] - b[1 - i]) < 0.05 and c[i] - 0.05 <= at <= c[i + 2] + 0.05
                          for o, c, _ in seen.values())
            if not hidden and not goes_on:
                out.append(Edge("u", sign * at, -w["top"], -w["bottom"], w["id"], "corner"))
    return out


def section_edges(model, along, at) -> list:
    """The walls a straight cut goes through: along "x" at z = at, or along "z" at x = at. u is not turned."""
    i = 0 if along == "x" else 1
    out = []
    for w in model["walls"]:
        if straight(w) and straight(w) != along:
            b = wall_box(w)
            if b[1 - i] < at < b[3 - i] and w["top"] - w["bottom"] > 3:
                out += [Edge("u", b[i], -w["top"], -w["bottom"], w["id"], "face"),
                        Edge("u", b[i + 2], -w["top"], -w["bottom"], w["id"], "face")]
    out += [Edge("v", -s["y"], min(p[i] for p in s["polygon"]), max(p[i] for p in s["polygon"]), s["id"], "top")
            for s in model.get("slabs", []) if min(p[1 - i] for p in s["polygon"]) < at < max(p[1 - i] for p in s["polygon"])]
    return out


# ------------------------------------------------------------------ the sheet's lines

class Lines:
    """The sheet's upright and level lines, long enough to be an edge of the house."""

    def __init__(self, segments, slack=0.05):
        self.all = segments
        up, level = [], []
        for x0, y0, x1, y1 in segments:
            if abs(x0 - x1) < slack and abs(y0 - y1) > 3:
                up.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
            elif abs(y0 - y1) < slack and abs(x0 - x1) > 3:
                level.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
        self.up, self.level = _joined(up), _joined(level)
        self.bins = {}
        for name, rows in (("up", self.up), ("level", self.level)):
            b = collections.defaultdict(list)
            for r in rows:
                b[int(r[0] // 4)].append(r)
            self.bins[name] = b

        self._bits: dict = {}

    def bits(self, way, need) -> int:
        """A bit per half point across the sheet: 1 where a line at least `need` points long runs (or one beside it)."""
        need = min(24, int(need) // 3)
        if (way, need) not in self._bits:
            run: dict = {}
            for at, lo, hi in getattr(self, way):
                run[round(at * 2)] = run.get(round(at * 2), 0) + hi - lo
            n = 0
            for at, length in run.items():
                if length >= need * 3 and at >= 0:
                    n |= 7 << at
            self._bits[way, need] = n >> 1
        return self._bits[way, need]

    def near(self, way, at, reach):
        b = self.bins[way]
        return [r for i in range(int((at - reach) // 4), int((at + reach) // 4) + 1) for r in b.get(i, ())
                if abs(r[0] - at) <= reach]


def _joined(rows) -> list:
    """Pieces of one line, end to end, as one line."""
    out = []
    for at, lo, hi in sorted((round(a, 2), lo, hi) for a, lo, hi in rows):
        if out and out[-1][0] == at and lo <= out[-1][2] + 0.6:
            out[-1][2] = max(out[-1][2], hi)
        else:
            out.append([at, lo, hi])
    return [tuple(r) for r in out]


# ------------------------------------------------------------------ views

@dataclass
class View:
    """A view of the 3D found on a sheet. across/down: (which edge axis, sign, points per foot, offset)."""
    kind: str                           # plan | elevation | section
    name: str                           # the level, the side, or the cut
    scale: str
    across: tuple
    down: tuple
    edges: list
    hits: int = 0
    feet: int = 0                       # upright edges whose line also stops where the edge does
    off_pt: float = 0.0                 # the middle distance between the 3D's edges and the sheet's lines
    worst_pt: float = 0.0               # nine in ten are closer than this
    lines: Lines | None = None
    tilt: float = 0.0                   # radians a scanned sheet is turned
    also: list = field(default_factory=list)    # edges of other cuts that land on the same section

    @property
    def per_ft(self):
        return self.across[2]

    def sheet(self, u, v) -> tuple:
        """Sheet point for a place in the view, in feet."""
        p = {"u": u, "v": v}
        return tuple(s * k * p[axis] + o for axis, s, k, o in (self.across, self.down))

    def box(self, u0, v0, u1, v1) -> tuple:
        (a, b), (c, d) = self.sheet(u0, v0), self.sheet(u1, v1)
        return min(a, c), min(b, d), max(a, c), max(b, d)

    def by(self, du, dv) -> tuple:
        """A movement in feet as a movement on the sheet."""
        p = {"u": du, "v": dv}
        return tuple(s * k * p[axis] for axis, s, k, _ in (self.across, self.down))

    def line(self, edge) -> tuple:
        """(which way it runs on the sheet, where, from, to) for an edge."""
        run, cross = (self.across, self.down) if self.across[0] == edge.axis else (self.down, self.across)
        at = run[1] * run[2] * edge.at + run[3]
        lo, hi = sorted(cross[1] * cross[2] * t + cross[3] for t in (edge.lo, edge.hi))
        return ("up" if run is self.across else "level"), at, lo, hi

    def on(self, edge, reach=REACH):
        """How far (points, signed) the sheet's own line is from this edge, or None when no line is there."""
        way, at, lo, hi = self.line(edge)
        return _hit(self.lines, way, at, lo, hi, reach)

    @property
    def score(self) -> float:
        """How much of the sheet speaks for this place: edges found, more when they are most of the view's edges."""
        return (self.hits + 0.5 * self.feet) * self.hits / len(self.edges)

    def count(self):
        self.hits = sum(self.on(e) is not None for e in self.edges)
        self.feet = 0
        for e in (e for e in self.edges if e.axis == "u" and self.kind != "plan"):
            way, at, _, hi = self.line(e)
            self.feet += any(abs(r[2] - hi) < REACH for r in self.lines.near(way, at, REACH))
        return self

    @property
    def bounds(self):
        us = [t for e in self.edges for t in ((e.at,) if e.axis == "u" else (e.lo, e.hi))]
        vs = [t for e in self.edges for t in ((e.at,) if e.axis == "v" else (e.lo, e.hi))]
        return self.box(min(us), min(vs), max(us), max(vs))

    def report(self) -> dict:
        ft = 12 / self.per_ft
        return {"view": self.kind, "of": self.name, "scale": self.scale, "edges_found": f"{self.hits} of {len(self.edges)}",
                "off_in": round(self.off_pt * ft, 2), "nine_in_ten_within_in": round(self.worst_pt * ft, 2)}


def _hit(lines, way, at, lo, hi, reach):
    near = [r for r in lines.near(way, at, reach) if r[1] < hi - 0.5 and r[2] > lo + 0.5]
    if not near:
        return None
    # the line that covers most of the edge, then the closest
    share = {}
    for r in near:
        share[r[0]] = share.get(r[0], 0) + min(r[2], hi) - max(r[1], lo)
    good = [a for a, s in share.items() if s >= 0.4 * (hi - lo)]
    return min((a - at for a in good), key=abs) if good else None


def _votes(edges, lines, way, sign, k, most=8) -> list:
    """Offsets that put the most edges on a line of the sheet: [(offset, votes)], the best first.

    Each edge says, for every offset at once, whether it would land on a line: one long number with a bit per half
    point. Adding those numbers bit column by bit column counts the votes for all offsets in a few steps."""
    planes: list = []
    for at, length in edges:
        # a line this far from the edge's own place, shifted so bit 0 is offset -ORIGIN
        carry = lines.bits(way, 0.4 * length * k) << BIAS >> (BIAS + round(sign * k * at * 2) - ORIGIN * 2)
        for i, p in enumerate(planes):
            planes[i], carry = p ^ carry, p & carry
        if carry:
            planes.append(carry)
    out, left = [], -1
    while len(out) < most and planes:
        # walk down from the top column: what stays is the set of offsets with the most votes
        top, votes = left, 0
        for i in range(len(planes) - 1, -1, -1):
            if top & planes[i]:
                top &= planes[i]
                votes += 1 << i
        if top <= 0 or votes < 2:
            break
        while top and len(out) < most:
            low = top & -top
            bit = low.bit_length() - 1
            out.append((bit / 2 - ORIGIN, votes))
            near = ((1 << 7) - 1) << max(0, bit - 3)       # one place, not each half point around it
            top &= ~near
            left &= ~near
    return out


def _end_votes(edges, lines, sign, k, ox):
    """Down offsets that put the feet of upright edges at the feet of the sheet's lines. A section has few level
    edges of its own, so where its walls stand settles its height."""
    count = collections.Counter()
    for e in (e for e in edges if e.axis == "u"):
        for b in {round(r[2] - k * e.hi) for r in lines.near("up", sign * k * e.at + ox, REACH)}:
            count[b] += 1
    return [o for o, _ in count.most_common(6)]


def _turns(kind):
    """How the view's u and v can lie on the sheet: [(across, down)], each (axis, sign). Never mirrored."""
    if kind == "plan":
        return [(("u", 1), ("v", 1)), (("v", -1), ("u", 1)), (("u", -1), ("v", -1)), (("v", 1), ("u", -1))]
    return [(("u", 1), ("v", 1))]


def _fit(kind, name, edges, lines, per_ft, tilt=0.0) -> list:
    """The best places for one view at one scale."""
    out = []
    faces = {a: list({(round(e.at, 3), round(e.hi - e.lo, 2)) for e in edges if e.axis == a}) for a in "uv"}
    for (a, sa), (d, sd) in _turns(kind):
        downs = [o for o, _ in _votes(faces[d], lines, "level", sd, per_ft)]
        for ox, _ in _votes(faces[a], lines, "up", sa, per_ft):
            ends = [] if kind == "plan" else _end_votes(edges, lines, sa, per_ft, ox)
            for oy in dict.fromkeys(downs + ends):
                v = View(kind, name, "", (a, sa, per_ft, ox), (d, sd, per_ft, oy), edges, lines=lines, tilt=tilt)
                out.append(v.count())
    out.sort(key=lambda v: -v.score)
    return out[:3]


def _settle(v: View) -> View:
    """Move the view the last fraction of a point onto the sheet's lines, and measure what is left. Its size moves
    too when that brings the edges clearly closer: a true plot scale is not bent to fit a slightly wrong 3D."""
    kept, sized = (_settled(copy.copy(v), size) for size in (False, True))
    k = [slot[2] for slot in (sized.across, sized.down)]
    even = abs(k[0] / k[1] - 1) < (0.012 if v.tilt else 0.004)
    return sized if even and sized.hits >= 0.95 * kept.hits and sized.worst_pt < 0.7 * kept.worst_pt else kept


def _settled(v: View, size: bool) -> View:
    for reach in (3.0, 2.0, 1.5, 1.5):
        for slot in ("across", "down"):
            axis, s, k, o = getattr(v, slot)
            rows = [(e.at, d) for e in v.edges if e.axis == axis for d in (v.on(e, reach),) if d is not None]
            if not rows:
                continue
            if size and len({round(a, 1) for a, _ in rows}) >= 4:
                xs, ds = [a for a, _ in rows], [d for _, d in rows]
                mx, md = sum(xs) / len(xs), sum(ds) / len(ds)
                slope = sum((x - mx) * (d - md) for x, d in rows) / sum((x - mx) ** 2 for x in xs)
                k += s * slope
                o += md - slope * mx
            else:
                if size and slot == "down":         # too few level edges to size it alone: the same as across
                    old, k = k, v.across[2]
                    rows = [(a, d - s * (k - old) * a) for a, d in rows]
                o += statistics.median(d for _, d in rows)
            setattr(v, slot, (axis, s, k, o))
    left = sorted(abs(d) for e in v.edges for d in (v.on(e, 3.0),) if d is not None)
    v.count()
    v.off_pt = left[len(left) // 2] if left else 99.0
    v.worst_pt = left[min(len(left) - 1, int(0.9 * len(left)))] if left else 99.0
    return v


def _beats_chance(v: View) -> float:
    """1.0 when only this place fits, 0 when the same edges find as many lines slid anywhere near it."""
    shifts = [(a, b) for a in (-61, -37, -23, 23, 41, 67) for b in (-53, -31, 29, 59)]
    total = 0
    for dx, dy in shifts:
        w = copy.copy(v)
        w.across, w.down = (*v.across[:3], v.across[3] + dx), (*v.down[:3], v.down[3] + dy)
        total += sum(w.on(e) is not None for e in v.edges)
    chance = total / len(shifts) / len(v.edges)
    return (v.hits / len(v.edges) - chance) / (1 - chance) if chance < 1 else 0.0


def _label(per_ft, scales) -> str:
    """The printed scale this size is, or how far it is from the nearest one the sheet prints."""
    name, n = min((scales or SCALES).items(), key=lambda kv: abs(kv[1] * per_ft / PT_PER_FT - 1))
    off = n * per_ft / PT_PER_FT - 1
    return name if abs(off) < 0.0025 else f"{name}, drawn {abs(off):.1%} {'larger' if off > 0 else 'smaller'}"


def _apart(a: View, b: View) -> bool:
    p, q = a.bounds, b.bounds
    w = min(p[2], q[2]) - max(p[0], q[0])
    h = min(p[3], q[3]) - max(p[1], q[1])
    return w <= 0 or h <= 0 or w * h < 0.2 * min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1]))


def _same_place(a: View, b: View) -> bool:
    """The same drawing: the same turn and scale, on the same spot (another cut of one section, or a point over)."""
    return (abs(a.per_ft / b.per_ft - 1) < 0.006 and a.across[:2] == b.across[:2] and a.down[:2] == b.down[:2]
            and abs(a.across[3] - b.across[3]) < 5 and abs(a.down[3] - b.down[3]) < 5
            and (a.kind == b.kind == "section" or a.name == b.name))


def _cuts(model) -> list:
    """Straight cuts worth trying: one between each pair of places where the walls it goes through change."""
    out = []
    for along, i in (("x", 1), ("z", 0)):
        stops = sorted({round(t, 2) for w in model["walls"] if straight(w) and straight(w) != along
                        for t in (wall_box(w)[i], wall_box(w)[i + 2])})
        out += [(along, (a + b) / 2) for a, b in zip(stops, stops[1:]) if b - a > 0.5]
    return out


def find(model, lines: Lines, scales=None, tilt=0.0, kinds=("plan", "elevation", "section")) -> tuple:
    """(views found, reasons for what was not).

    Each view is tried at the scales the sheet prints and at every other size, because a sheet is often plotted a
    little off its scale ("fit to page"), a scan always is, and some views are not at the scale printed under
    them. The sheet's own lines settle the true size."""
    wanted = []
    if "plan" in kinds:
        wanted += [("plan", lv["id"], plan_edges(model, lv["id"])) for lv in model["levels"]]
    if "elevation" in kinds:
        wanted += [("elevation", side, side_edges(model, side)) for side in SIDES]
    if "section" in kinds:
        for along, at in _cuts(model):
            cut = section_edges(model, along, at)
            name = f"{along} at {'z' if along == 'x' else 'x'} {at:.1f} ft"
            wanted.append(("section", name, cut))
            wanted.append(("section", name + ", seen from behind",
                           [Edge(e.axis, -e.at, e.lo, e.hi, e.part, e.what) if e.axis == "u" else
                            Edge(e.axis, e.at, -e.hi, -e.lo, e.part, e.what) for e in cut]))
    printed = {PT_PER_FT / n for n in (scales or SCALES).values()}
    tried = []
    for kind, name, edges in wanted:
        if len([e for e in edges if e.axis == "u"]) < 2 or len(edges) < 6 or not any(e.axis == "v" for e in edges):
            continue
        # A side view has few edges, so at every size there is some place where they land by luck. Where the sheet
        # prints its scales, a side view is looked for near those only.
        # With no scale to read, only a view with many edges is believed, and only at a usual scale.
        if kind != "plan" and not scales and len(edges) < 12:
            continue
        near = printed if kind != "plan" else ()
        tried += [v for k in [*printed, *_sizes(edges, lines, kind, near)] for v in _fit(kind, name, edges, lines, k, tilt)]
    tried = [_settle(v) for v in tried if v.hits >= max(6, (NEED[v.kind] - 0.1) * len(v.edges))]
    tried.sort(key=lambda v: -v.score * max(0.0, 1 - v.off_pt))
    return _choose(tried, scales, 2 if tilt else 1)


def _choose(tried, scales, loose) -> tuple:
    views, unsure = [], []
    for v in tried:
        if v.hits < max(6, NEED[v.kind] * len(v.edges)):
            continue
        same = next((w for w in views if _same_place(v, w)), None)
        if same is not None:        # another cut that lands on the same drawing: a wall it goes through may be there too
            if v.kind == same.kind == "section":
                same.also += [e for e in v.edges if e not in same.edges and e not in same.also]
            continue
        if v.kind != "plan" and not scales and v.hits < 12:
            continue
        if not all(_apart(v, w) for w in views) or _beats_chance(v) < (0.4 if v.kind == "plan" else CHANCE):
            continue
        # Edges scattered around lines, not on them, are a chance fit. At a large scale a wall drawn a quarter inch
        # thinner than the 3D has it is still that wall.
        if v.off_pt > max(MIDDLE, 0.025 * v.per_ft) * loose:
            continue
        if v.worst_pt > min(CLOSE, CLOSE_FT * v.per_ft) * loose:
            unsure.append((v, f"looks like the 3D's {v.name}, but its edges are up to {v.worst_pt * 12 / v.per_ft:.1f} in off"))
            continue
        rival = next((w for w in tried if w.kind == v.kind and not _apart(v, w) and not _same_place(v, w)
                      and w.score > 0.9 * v.score and w.off_pt < 2 * v.off_pt + 0.15), None)
        if rival is not None:
            unsure.append((v, f"fits the 3D in two places or ways ({v.name}, and {rival.name})"))
            continue
        v = min((w for w in tried if w.name == v.name and _same_place(v, w) and w.score >= 0.95 * v.score), key=lambda w: w.off_pt)
        v.scale = _label(v.per_ft, scales)
        views.append(v)
    why = [f"a drawing at {[round(t) for t in v.bounds]} {text}" for v, text in unsure if all(_apart(v, w) for w in views)]
    return views, list(dict.fromkeys(why))[:4]


def _sizes(edges, lines, kind, near=()) -> list:
    """The sizes (points per foot) at which the most edges can land on lines, both ways counted: every size, or
    those within 3 percent of the ones in `near`."""
    faces = {a: list({(round(e.at, 3), round(e.hi - e.lo, 2)) for e in edges if e.axis == a}) for a in "uv"}
    ranges = [(k * 0.97, k * 1.03) for k in near] or [(SMALLEST, LARGEST)]
    best = []
    for (a, sa), (d, sd) in _turns(kind):
        for k, stop in ranges:
            while k < stop:
                across, down = _votes(faces[a], lines, "up", sa, k, 1), _votes(faces[d], lines, "level", sd, k, 1)
                if across:
                    best.append((across[0][1] + (down[0][1] if down else 0), k))
                k *= 1.0012
    best.sort(reverse=True)
    out: list = []
    for _, k in best[:400]:
        if all(abs(k / other - 1) > 0.004 for other in out):
            out.append(k)
        if len(out) >= 5:
            break
    return out
