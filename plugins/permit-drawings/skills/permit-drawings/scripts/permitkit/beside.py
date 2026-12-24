"""What stands against a wall that slides: a toilet, a counter, an outlet. `permitkit patch` finds it on every sheet.

The 3D says that the wall moved, never that the toilet on it goes along: that is for a person to say, once for the
whole set. So each thing found is one item of `beside_walls` in revise.json, with every sheet it is drawn on, and
nothing is moved until its `goes` is answered (answers.py).

Geometry only: marks whose ends touch are one thing, and what lies wholly in it belongs to it.
"""
from __future__ import annotations

import math

from . import place
from .answers import LONGER, SHORTER, STAYS, WITH, question
from .redraw import _strokes, clip, grown, inside, overlap

TOUCH = 0.8         # points between two line ends that meet
GAP = 0.35          # feet: how far from the wall's face a thing on it may be drawn. Counters often stand an inch off
DEEP, LONG = 5.0, 12.0      # feet, away from the wall and along it: more than this is a room, not a thing in it
SMALL, THIN = 0.2, 0.1      # feet: less than this is a tick, a bit of hatch or a lone line
REACH = 3.0         # points: how far from a thing its wire may stop
FEW = 12            # parts of an outlet, a switch, a light
DASH = 40.0         # points: a longer line is no dash
RUNS = 3.0          # feet: a thing longer than this, end on to the wall, can be drawn shorter or longer
SAME = 0.4          # feet: a thing this close to where another sheet has one is the same thing

ASK = ("These stand against the wall that moved, and the 3D does not say whether they go along. For each item look at the sheets it "
       "is on and write in goes one of the ways in can. shorter or longer: its end at the wall moves and its other end stays, right for a "
       "counter that would run over the stove (runs_into), so draw that and ask. longer only when the person says so, with their words in the item's person_said. Then "
       "write in reads what each size in its name says now. A door's leaf, a dimension or a note is no fixture: it stays. The person decides about real fixtures: "
       "draw what fits best, put the question in ask_person and what the sheets show in drawn_as. In answer, say what now stands in "
       "the wall, away from it, or closer to something else than the code allows.")


def _wholly(a, b) -> bool:
    return inside(a[:2], b) and inside(a[2:], b)


def _around(boxes) -> tuple:
    return tuple(f(b[k] for b in boxes) for f, k in ((min, 0), (min, 1), (max, 2), (max, 3)))


def _stops_at(p, bubble) -> bool:
    """A leader ends at a note's bubble or just before it. A pipe that ends in a sink with a name in it is no leader."""
    return inside(p, grown(bubble, 2 * REACH)) and not inside(p, grown(bubble, -TOUCH))


def _far(p, a, b) -> float:
    """How far a point is from the line a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    long = dx * dx + dy * dy
    k = min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / long, 0), 1) if long else 0
    return math.hypot(p[0] - a[0] - k * dx, p[1] - a[1] - k * dy)


def _meet(a, b) -> bool:
    """A line of one mark ends on the other. Lines that only cross, a leader over a counter, are two things."""
    return overlap(grown(a[0], TOUCH), b[0]) and any(_lands(p, y) for x, y in ((a, b), (b, a)) for run in x[1] for p in (run[0], run[-1]))


def _lands(p, one) -> bool:
    """The point lies on a line of this mark."""
    return any(_far(p, q, r) < TOUCH for run in one[1] for q, r in zip(run, run[1:]))


def _dashes(a, b) -> bool:
    """Two dashes of one line, straight or curved: each points at the other over a gap no longer than themselves."""
    if len(a[1]) != 1 or len(b[1]) != 1:
        return False
    (p,), (q,) = a[1], b[1]
    long = [math.dist(r[0], r[-1]) for r in (p, q)]
    if not min(long) > 0.5 or max(long) > DASH or not overlap(grown(a[0], min(long)), b[0]):
        return False
    for r in (p, p[::-1]):
        for t in (q, q[::-1]):
            gap = math.dist(r[-1], t[0])
            if 0 < gap <= min(long) and all(_ahead(u, v, w) for u, v, w in ((r[-2], r[-1], t[0]), (t[1], t[0], r[-1]))):
                return True
    return False


def _ahead(a, b, c) -> bool:
    """c lies straight on from a-b, within about 20 degrees."""
    u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
    return u[0] * v[0] + u[1] * v[1] > 0.94 * math.hypot(*u) * math.hypot(*v)


class _Thing:
    """Marks that are drawn together."""

    def __init__(self, ones):
        self.ones = list(ones)                      # [(box, its lines, the mark)]
        self.box = _around([o[0] for o in self.ones])

    @property
    def marks(self) -> list:
        return [o[2] for o in self.ones]

    def shape(self, ft) -> bool:
        """Not a tick, a bit of hatch or one straight line."""
        return max(_size(self.box)) > SMALL * ft and min(_size(self.box)) > THIN * ft and (len(self.ones) > 1 or len(self.marks[0].pts) > 2)

    def by_pen(self) -> list:
        """Its parts that are drawn with one pen: a toilet on a tiled floor touches the tiles."""
        pens: dict = {}
        for o in self.ones:
            pens.setdefault(o[2].pen, []).append(o)
        return [self] if len(pens) < 2 else [_Thing(g) for own in pens.values() for g in _joined(own, _meet)]

    def take(self, other) -> None:
        self.__init__(self.ones + other.ones)

    def meets(self, other) -> bool:
        return overlap(grown(self.box, TOUCH), other.box) and any(_meet(a, b) for a in self.ones for b in other.ones)

    def on_wire(self, wire) -> bool:
        """It ends on a dashed line, or the line ends on it. A dash that happens to stop at its edge says nothing."""
        return overlap(grown(self.box, TOUCH), wire.box) and (any(_lands(p, o) for p in self.ends(True) for o in wire.ones)
                                                              or any(_lands(p, o) for p in wire.ends() for o in self.ones))

    def ends(self, every=False) -> list:
        """The ends of its lines; of a dashed line, the ones farthest out."""
        ends = [q for o in self.ones for run in o[1] for q in (run[0], run[-1])]
        return ends if every else [f(ends, key=lambda q: (q[k], q[1 - k])) for f in (min, max) for k in (0, 1)]


def _near(boxes, room) -> list:
    """Pairs (i, j) of boxes that are no farther apart than either has room, `room(box)`. A sweep across the sheet: a tiled
    floor is thousands of lines."""
    out, live, rooms = [], [], [room(b) for b in boxes]
    for i in sorted(range(len(boxes)), key=lambda i: boxes[i][0]):
        x0, y0, _, y1 = boxes[i]
        live = [j for j in live if boxes[j][2] + rooms[j] >= x0]
        for j in live:
            by = min(rooms[i], rooms[j])
            if boxes[j][2] + by >= x0 and boxes[j][1] - by <= y1 and boxes[j][3] + by >= y0:
                out.append((j, i))
        live.append(i)
    return out


def _joined(ones, meet, room=lambda b: TOUCH) -> list:
    """The ones that meet, directly or through others, together."""
    root = list(range(len(ones)))

    def top(i):
        while root[i] != i:
            root[i] = i = root[root[i]]
        return i

    for i, j in _near([o[0] for o in ones], room):
        a, b = top(i), top(j)
        if a != b and meet(ones[i], ones[j]):
            root[a] = b
    groups: dict = {}
    for i, one in enumerate(ones):
        groups.setdefault(top(i), []).append(one)
    return list(groups.values())


def _things(marks, in_wall, ft) -> tuple:
    """(what is drawn together, the dashed lines).

    A dashed line is its own thing: the wire from a light to its switch ends on a toilet it has nothing to do with."""
    # a filled or closed shape has one more side than its path says: a leader ends in the middle of its arrowhead's back
    shut = lambda m: m.paint != b"S" or m.path[-1][0] == b"h"
    ones = [(m.box, [m.pts[a:b] + m.pts[a:a + shut(m)] for a, b, _ in _strokes(m) if b - a > 1], m) for m in marks]
    dashed = [g for g in _joined([o for o in ones if max(_size(o[0])) < DASH], _dashes, lambda b: sum(_size(b))) if len(g) > 2]
    dashed = [g for g in dashed if not all(in_wall(o[2]) for o in g)]
    taken = {id(o) for g in dashed for o in g}
    things = [_Thing(g) for g in _joined([o for o in ones if id(o) not in taken and not in_wall(o[2])], _meet)]
    return _specks(things, ft), [_Thing(g) for g in dashed]


def _specks(things, ft) -> list:
    """An outlet's circle and its stem do not quite touch, but are one thing: small parts side by side, no more than a foot
    together. More than a few of them are the texture of a floor, and no thing."""
    small = [t for t in things if max(_size(t.box)) < ft]
    out, gone, parts = [t for t in things if max(_size(t.box)) >= ft], {}, {id(t): 1 for t in small}
    for i, j in _near([t.box for t in small], lambda b: 2 * TOUCH):
        a, b = small[i], small[j]
        while id(a) in gone:
            a = gone[id(a)]
        while id(b) in gone:
            b = gone[id(b)]
        if a is not b and max(_size(_around([a.box, b.box]))) < ft:
            a.take(b)
            gone[id(b)] = a
            parts[id(a)] += parts[id(b)]
    return out + [t for t in small if id(t) not in gone and parts[id(t)] <= FEW]


def find(patch, view, change, wall, by) -> tuple:
    """What stands against `wall`, a box on this sheet that moves by `by`: ([one dict for each thing], [what to ask instead]).

    A thing: wall, what, side; house (its box in the 3D's feet); mark (which one on this page); box, by, words;
    keep (marks in its box that are not its own); touches (marks of it that end on the wall); runs_into (where it lands on something);
    can (what the kit can do with it); end (what moves when only its end at the wall does, `_end`); far (where it ends away from the
    wall, when it can go along); sizes (printed sizes that run to there, filled by patch._dimensions)."""
    ft, off = view.per_ft, patch._off(view, change)
    on_sheet = lambda b: (lambda r: (r[0] + off[0], r[1] + off[1], r[2] + off[0], r[3] + off[1]))(view.box(*b))
    i = 0 if abs(by[0]) > abs(by[1]) else 1                 # the way the wall moves
    walls = place.cut_walls(patch.before, view.name)
    solid = [grown(on_sheet(place.wall_box(w)), 1.0) for w in walls]
    doors = [grown(on_sheet(_opening(w, o)), 1.0) for w in walls for o in patch.before["openings"]
             if o["wall"] == w["id"] and o["kind"] == "door"]      # a leaf and its swing move with their door
    reach = grown(wall, (DEEP + 1) * ft)
    tags = [t for t in _tags(patch) if overlap(t[0], reach)]
    near = [m for m in patch.sheet.marks if m.kind in ("line", "fill") and overlap(m.box, reach)]
    things, dashed = _things([m for m in near if not _in_tag(m, tags)], lambda m: any(_wholly(m.box, w) for w in solid), ft)

    low = lambda b: b[i] + b[i + 2] < wall[i] + wall[i + 2]
    fits = lambda b: _size(b)[i] < DEEP * ft and _size(b)[1 - i] < LONG * ft
    things = [part for t in things for part in ([t] if fits(t.box) else t.by_pen())]

    def stands(b) -> bool:
        gap = wall[i] - b[i + 2] if low(b) else b[i] - wall[i + 2]
        return -0.1 < gap / ft < GAP and b[3 - i] > wall[1 - i] and b[1 - i] < wall[3 - i]

    at = lambda b: f"({(b[0] + b[2]) / 2 / patch.sheet.width:.3f}, {(b[1] + b[3]) / 2 / patch.sheet.height:.3f})"
    kept = _outermost([t for t in things if stands(t.box) and fits(t.box) and t.shape(ft) and not any(overlap(t.box, d) for d in doors)])
    # a block the page draws twice cannot be changed in one place
    ask = [f"{change.what}: what stands against it at {at(t.box)} is a block this page draws more than once, so the kit cannot move it "
           "by itself. Cover it and draw it again (references/patch-sheets.md, section 4), or say why it stays"
           for t in kept if any(patch.sheet.used.get(m.where[0], 0) > 1 for m in t.marks)]
    kept = [t for t in kept if not any(patch.sheet.used.get(m.where[0], 0) > 1 for m in t.marks)]
    number = {id(m): n for n, m in enumerate(patch.sheet.marks)}
    first = {id(k): number[id(k.marks[0])] for k in kept}
    _wire(kept, dashed)
    lengths = {id(p) for p, _ in patch.lengths}
    goes = {id(m) for k in kept for m in k.marks}
    out = []
    for k in kept:
        box = grown(k.box, 0.3)
        others = [t for t in things + dashed if id(t.marks[0]) not in goes and overlap(t.box, k.box)]
        rest, signs = _within(box, others, dashed, tags)
        own = {id(m) for t in [k, *rest] for m in t.marks}
        goes |= own
        not_its = {id(p) for g in tags if g not in signs for p in g[1]} | lengths
        out.append({"wall": change.part, "what": change.what, "side": _side(view, i, low(k.box)), "house": _house(view, k.box),
                    "mark": first[id(k)], "box": box, "by": by, "runs_into": [], "sizes": [],
                    "touches": [m.box for m in k.marks if any(inside(q, wall) for q in m.pts)],
                    "words": [p for p in patch.phrases if id(p) not in not_its and inside(p.mid, k.box)],
                    "keep": [m.box for m in near if _wholly(m.box, box) and id(m) not in own and not _in_tag(m, signs)]})
        end = _end(k, low(k.box), near, dashed, patch.phrases, out[-1]["words"], by, i, ft)
        out[-1].update(end=end or {}, can=[WITH, *([end["way"]] if end else []), STAYS], far=k.box[i if low(k.box) else i + 2])
    now = {w["id"]: w for w in patch.after["walls"]}
    still = [_Box(on_sheet(place.wall_box(w))) for w in walls if w["id"] in now and place.wall_box(now[w["id"]]) == place.wall_box(w)]
    for t in out:
        met = _lands_on(t["box"], by[i], i, [m for s in things for m in s.marks if id(m) not in goes] + still)
        t["runs_into"] = [at(met)] if met else []
    # a shower from this wall to the next one, an L of counters: too large to go along
    large = []
    for t in _outermost([t for t in things if stands(t.box) and not fits(t.box) and _along(t, wall, i, ft)]):
        claimed = {id(p) for o in out for p in o["words"]}      # a dishwasher's name goes with the dishwasher
        inner = [p for p in patch.phrases if id(p) not in claimed and inside(p.mid, t.box)]
        names = [p for p in inner if id(p) not in lengths]
        twice = any(patch.sheet.used.get(m.where[0], 0) > 1 for m in t.marks)
        end = None if twice else _end(t, low(t.box), near, dashed, inner, names, by, i, ft, goes)
        if end is None:
            large.append(t)
            continue
        out.append({"wall": change.part, "what": change.what, "side": _side(view, i, low(t.box)), "house": _house(view, t.box),
                    "mark": number[id(t.marks[0])], "box": grown(t.box, 0.3), "by": by, "runs_into": [], "keep": [], "words": names,
                    "touches": [m.box for m in t.marks if any(inside(q, wall) for q in m.pts)],
                    "end": end, "can": [end["way"], STAYS], "far": None, "sizes": []})
    if not large:
        return out, ask
    shapes = [m.box for t in large for m in t.marks if min(_size(m.box)) > ft and fits(grown(m.box, -2 * ft))]
    names = [p.text.strip() for p in patch.phrases if id(p) not in lengths and any(inside(p.mid, b) for b in shapes) and any(c.isalpha() for c in p.text)]
    said = f" ({', '.join(dict.fromkeys(names))})" if names else ""
    return out, ask + [f"{change.what}: what is drawn at {' and '.join(at(t.box) for t in large)}{said} stands against this wall and reaches far "
                       "from it, maybe to another wall, so it was not moved. Stretch it by hand (references/patch-sheets.md, section 4), or say "
                       "why it may stay as it is"]


class _Box:
    """A box, to land on."""

    def __init__(self, b):
        self.box, self.pts = b, [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]), (b[0], b[1])]


def _end(thing, low, near, dashed, phrases, names, by, i, ft, others=frozenset()) -> "dict | None":
    """The thing with its end at the wall moved and its other end where it is: a counter that got shorter, a shower that got longer.

    way (shorter | longer); from, to (the strip its end lies in); keep (marks that end there and are not its own); cuts (where
    dashes in it end sooner); words (its name, when it has to move over). others: marks of things in it that have their own answer.
    None when the kit cannot draw that: it does not run out from the wall, it is round there, or something stands in the part that goes, or so near
    the end of a longer one that it may be a second outline: a curb, a pan."""
    b, d, k = thing.box, by[i], 1 - i
    long = b[i + 2] - b[i]
    way = SHORTER if (d < 0) == low else LONGER
    left = long + (-abs(d) if way == SHORTER else abs(d))
    if long < RUNS * ft or long < b[k + 2] - b[k] or left < ft / 2:
        return None
    was = b[i + 2] if low else b[i]
    strip, gone = _across(b, i, was - TOUCH, was + TOUCH, TOUCH), _across(b, i, min(was, was + d), max(was, was + d), 0.0)
    clear = grown(gone, 1.0) if way == SHORTER else _across(b, i, was - ft * low, was + ft * (not low), 0.0)
    mine = ({id(m) for m in thing.marks} | {id(m) for m in near if _wholly(m.box, grown(b, 0.3))}) - others
    dashes = {id(m) for t in dashed for m in t.marks} & mine
    cut = False
    for m in (m for m in near if id(m) in mine):
        if id(m) in dashes:
            if overlap(grown(m.box, 0.1), strip) and way == LONGER:
                return None
            cut = cut or way == SHORTER and overlap(grown(m.box, 0.1), gone)
            continue
        for first, last, curved in _strokes(m):
            run = m.pts[first:last]
            if not any(inside(q, strip) for q in run):
                continue
            if curved or any(TOUCH < abs(q[i] - was) < long / 2 for q in run):
                return None                 # round there, or an L with a leg along this wall
        if any(inside(q, clear) and not inside(q, strip) for q in m.pts):
            return None
    ahead = list(b)
    ahead[i + 2 if low else i] += d
    words = []
    for p in (p for p in phrases if inside(p.mid, b) and not _wholly(p.box, ahead)):
        half = (d / 2, 0.0) if i == 0 else (0.0, d / 2)
        there = tuple(v + half[n % 2] for n, v in enumerate(p.box))
        if p not in names or not _wholly(there, ahead) or any(clip(ln, there) for m in near if id(m) in mine for ln in m.lines):
            return None
        words.append((p, half))
    return {"way": way, "from": strip, "to": tuple(v + by[n % 2] for n, v in enumerate(strip)), "words": words,
            "keep": [m.box for m in near if (id(m) not in mine or id(m) in dashes) and any(inside(q, strip) for q in m.pts)],
            "cuts": [{"box": gone, "within": grown(b, 0.5)}] if cut else []}


def _across(b, i, lo, hi, more) -> tuple:
    """The stretch lo to hi of a box, over its whole width and `more`."""
    return (lo, b[1] - more, hi, b[3] + more) if i == 0 else (b[0] - more, lo, b[2] + more, hi)


def _along(thing, wall, i, ft) -> bool:
    """It has an edge of a foot or more that runs along the wall's face."""
    k = 1 - i
    for run in (r for o in thing.ones for r in o[1]):
        for p, q in zip(run, run[1:]):
            gap = max(wall[i] - max(p[i], q[i]), min(p[i], q[i]) - wall[i + 2])
            if abs(p[i] - q[i]) < TOUCH and -0.1 < gap / ft < GAP and min(max(p[k], q[k]), wall[k + 2]) - max(min(p[k], q[k]), wall[k]) > ft:
                return True
    return False


def _outermost(things) -> list:
    """What lies in a bigger thing is part of it: a bowl in its counter."""
    kept: list = []
    for t in sorted(things, key=lambda t: -_size(t.box)[0] * _size(t.box)[1]):
        if not any(_wholly(t.box, grown(k.box, 0.5)) for k in kept):
            kept.append(t)
    return kept


def _wire(kept, dashed) -> None:
    """A wire between two things that go is part of the first. One that goes on to something else stays."""
    on = [(line, [next((k for k in kept if inside(q, grown(k.box, REACH))), None) for q in line.ends()]) for line in dashed]
    leave = [line for line, held in on if None in held]
    for line, held in on:
        if None not in held and not any(line.meets(o) for o in leave):
            held[0].take(line)


def _within(box, others, dashed, tags) -> tuple:
    """What lies in a thing's box and goes along: (things, tags). A note on something that stays, its leader and its bubble, stays with it."""
    stay = [t for t in others if not _wholly(t.box, box) or t in dashed]
    rest, signs = [t for t in others if t not in stay], [g for g in tags if _wholly(g[0], box)]
    while True:
        more = [t for t in rest if any(t.on_wire(s) if s in dashed else t.meets(s) for s in stay)]
        left = [g for g in signs if any(_stops_at(q, g[0]) for s in stay + more for q in s.ends(every=s not in dashed))]
        if not more and not left:
            return rest, signs
        rest, signs = [t for t in rest if t not in more], [g for g in signs if g not in left]
        stay += more


def _lands_on(b, d, i, marks) -> "tuple | None":
    """The box of the marks a thing slides onto, when it goes `d` along its axis `i`."""
    ahead = list(b)
    ahead[i], ahead[i + 2] = (b[i] + d, b[i]) if d < 0 else (b[i + 2], b[i + 2] + d)
    ahead = grown(ahead, -1.0)
    met = [m.box for m in marks if any(clip((*p, *q), ahead) for p, q in zip(m.pts, m.pts[1:]))]
    return _around(met) if met else None


def _in_tag(mark, tags) -> bool:
    return any(_wholly(mark.box, grown(b, 0.5)) for b, _ in tags)


def _tags(patch) -> list:
    """[(box, words)]: the bubbles of the sheet's tags, two side by side taken as one."""
    out: list = []
    for p in patch.phrases:
        around = patch._bubble(p)
        if around:
            b, words = _around(around), [p]
            while (hit := next((t for t in out if overlap(grown(b, REACH), t[0])), None)) is not None:
                out.remove(hit)
                b, words = _around([b, hit[0]]), words + hit[1]
            out.append((b, words))
    return out


def _size(b) -> tuple:
    return b[2] - b[0], b[3] - b[1]


def _opening(wall, o) -> tuple:
    lo, hi = place.opening_span(wall, o)
    x0, z0, x1, z1 = place.wall_box(wall)
    return (lo, z0, hi, z1) if place.straight(wall) == "x" else (x0, lo, x1, hi)


def _house(view, b) -> tuple:
    """A box on the sheet, in the 3D's feet."""
    at = {s[0]: sorted((b[k] - s[3]) / (s[1] * s[2]) for k in (i, i + 2)) for i, s in ((0, view.across), (1, view.down))}
    return at["u"][0], at["v"][0], at["u"][1], at["v"][1]


def _side(view, i, low) -> str:
    """Which side of the wall, by the 3D's compass: z runs south."""
    axis, sign = (view.across, view.down)[i][:2]
    return {"u": ("east", "west"), "v": ("south", "north")}[axis][(sign > 0) == low]


def once(found) -> list:
    """`beside_walls` of revise.json: the same thing on several sheets is one item.

    found: what `find` gave on every sheet, as plain data with its sheet, page and change, and from and to in place of box and by."""
    walls: dict = {}
    for f in found:
        moves = [(t, o) for w in walls.values() for t in w["items"] for o in t["on"] if (o["page"], o["mark"]) == (f["page"], f["mark"])]
        same = [t for t, o in moves if max(abs(p - q) for p, q in zip(o["to"], f["to"])) < 1e-4]
        if same:                        # it stands between two walls that go the same way: one question, and no end of it stays
            same[0]["can"] = [WITH, STAYS]
            continue
        wall = walls.setdefault(f["wall"], {"wall": f["wall"], "what": f["what"], "items": [], **question(ASK)})
        item = next((t for t in wall["items"] if t["side"] == f["side"] and all(abs(p - q) < SAME for p, q in zip(t["house"], f["house"]))), None)
        if item is None:
            u0, v0, u1, v1 = f["house"]
            item = {"side": f["side"], "about": f"{u1 - u0:.1f} x {v1 - v0:.1f} ft", "house": f["house"], "words": [], "on": [], "can": f["can"], "goes": ""}
            wall["items"].append(item)
        item["words"] += [w["old"] for w in f["words"] if w["old"] not in item["words"] and any(map(str.isalnum, w["old"]))]
        item["can"] = [way for way in item["can"] if way in f["can"]]       # on every sheet, or not at all
        item["on"].append({k: f[k] for k in ("sheet", "page", "change", "mark", "from", "to", "words", "keep", "touches", "runs_into", "end", "sizes") if f[k]})
    for wall in walls.values():
        for item in wall["items"]:
            del item["house"]
            sizes = [w for w in item["words"] if any(map(str.isdigit, w))]
            if sizes and {SHORTER, LONGER} & set(item["can"]):
                item["reads"] = dict.fromkeys(sizes, "")
            if LONGER in item["can"]:
                item["person_said"] = ""
    return list(walls.values())
