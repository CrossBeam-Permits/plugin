"""Draw a 3D change on the sheets another office drew: `permitkit patch` proposes, Claude confirms.

    python3 -m permitkit patch before.json after.json --set plans.pdf --out patch/

`before.json` and `after.json` are the same CrossBeam 3D before and after the change. For every page of the set this
finds the views the 3D is on (place.py), and for each changed part proposes the exact moves on the architect's own
sheet: which lines slide, which are cut, which printed sizes change and to what. The answer is `patch/revise.json`,
a draft for `permitkit revise`, and a report that says what it could not do and why.

It proposes, it does not decide. The draft cannot be drawn until Claude has looked at every page and filled in what
only reading can answer (references/patch-sheets.md): what each other sheet needs and who decides it, which notes
and room names the moved parts touch, whether a sheet carries a stamp, and which window or door mark changed.
revise.py refuses a draft with any of these open.

Arithmetic and geometry only. Reading a printed length is parsing a known format, never a judgment about the plans.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction

from . import angled, beside, built, place, sizes
from .pdfmarks import Sheet
from .redraw import _near_point, _strokes, clip, gray, grown, inside, overlap

EPS_FT = 1 / 64 / 12        # a part this close to where it was has not moved
EDGE = 1.2                  # points around an edge that belong to it
TICK = 5.0                  # points: about the size of a dimension's tick mark
RESIZED = ("tag: {} is another size now ({}). Its tag names a type: give this one its own tag and schedule row (permitkit retag), "
           "or change the type and every opening with that tag. Say which")
BAND = 6.0                  # points beside a pictured dimension line that go with it: its ticks and its number
GAP_FT = 6.0                # how far a witness line may stop short of the part it measures


# ------------------------------------------------------------------ what changed in the 3D

@dataclass
class Change:
    part: str
    kind: str                   # wall | opening | other
    what: str                   # in words
    old: dict | None
    new: dict | None
    moves: list = field(default_factory=list)       # plan: [(Edge, how far in feet)]
    slide: float = 0.0          # how far the wall, or the wall an opening is in, moved sideways
    ends: tuple = (0.0, 0.0)    # a wall: how far its low and high end moved along it
    draws: bool = True          # the kit can move this on a sheet
    why: str = ""
    built: bool = False         # it is new, or gone (built.py)
    host: dict | None = None    # the wall a new or gone opening is in


def feet_in(ft: float) -> str:
    """A length in words, to the nearest 1/8 inch."""
    n = Fraction(round(abs(ft) * 96), 8)
    feet, inches = divmod(n, 12)
    whole, part = divmod(inches, 1)
    return f"{feet}'-{whole}{f' {part}' if part else ''}\""


def _string_of(rows, ticks) -> list:
    """The pieces of one dimension line, broken only where its numbers stand, that the ticks sit on."""
    out: list = []
    for r in rows:
        if out and r[0] - out[-1][-1][1] < 60:
            out[-1].append(r)
        else:
            out.append([r])
    return next((run for run in out if any(run[0][0] - 2 <= t <= run[-1][1] + 2 for t in ticks)), [])


def inches(ft: float) -> str:
    """A measured length to the nearest half inch, the way a plan prints it."""
    feet, half = divmod(round(ft * 24), 24)
    return f"{feet}'-{half // 2}{' 1/2' if half % 2 else ''}\""


def _toward(axis: str, d: float) -> str:
    return {"x": ("west", "east"), "z": ("north", "south")}[axis][d > 0]


def changes(before: dict, after: dict) -> list:
    """Every part that differs between the two 3Ds, with where its edges go."""
    out = []
    old_walls, new_walls = ({w["id"]: w for w in m["walls"]} for m in (before, after))
    for wid in [*old_walls, *(k for k in new_walls if k not in old_walls)]:
        a, b = old_walls.get(wid), new_walls.get(wid)
        if a is None or b is None:
            out.append(Change(wid, "wall", "new wall" if a is None else "wall taken out", a, b, built=True))
            continue
        out += _wall_change(wid, a, b)
    old_open, new_open = ({o["id"]: o for o in m["openings"]} for m in (before, after))
    for oid in [*old_open, *(k for k in new_open if k not in old_open)]:
        a, b = old_open.get(oid), new_open.get(oid)
        word = (a or b)["kind"]
        if a is None or b is None:
            host = (new_walls if a is None else old_walls).get((a or b)["wall"])
            out.append(Change(oid, "opening", f"new {word}" if a is None else f"{word} taken out", a, b, draws=bool(host), built=True, host=host,
                              why="" if host else "the 3D has no wall for it"))
            continue
        out += _opening_change(oid, a, b, old_walls.get(a["wall"]), new_walls.get(b["wall"]))
    for kind in ("levels", "rooms", "slabs", "roofs", "boxes"):
        olds, news = ({p["id"]: p for p in m.get(kind) or []} for m in (before, after))
        for pid in [*olds, *(k for k in news if k not in olds)]:
            a, b = olds.get(pid), news.get(pid)
            shape = lambda p: {k: v for k, v in (p or {}).items() if k in place_fields[kind]}
            if shape(a) != shape(b) or (a is None) != (b is None):
                out.append(Change(pid, "other", f"{kind[:-1]} {'new' if a is None else 'taken out' if b is None else 'changed'}",
                                  a, b, draws=False, why=f"the kit does not move a {kind[:-1]} on another office's sheet; "
                                                         "look at it and draw it by hand where it shows"))
    return out


def steps(before: dict, after: dict) -> list:
    """The change in up to four steps, [(3D before, 3D after)]: walls at an angle go, what moves, what else goes, what is new.

    Each step is drawn on the sheet the one before it left. So a door taken out of a wall that slides is taken out
    where the wall is by then, and a new door cuts the wall that was closed where a window stood. A wall at an angle
    does not move: it goes, before the walls it is mitred with move, and comes again. So does a door that changed in one."""
    old, new = ({k: {p["id"]: p for p in m[k]} for k in ("walls", "openings")} for m in (before, after))
    again = {c.part for c in changes(before, after) if c.built and c.old and c.new}
    kept = [w for i, w in new["walls"].items() if i in old["walls"] and i not in again]
    first = {i for i, w in old["walls"].items() if (i not in new["walls"] or i in again) and place.straight(w) is None}
    left = {**before, "walls": [w for i, w in old["walls"].items() if i not in first],
            "openings": [o for o in before["openings"] if o["wall"] not in first and (o["id"] in new["openings"] or _still_fits(o, old["walls"], new["walls"]))]}
    old = {**old, "openings": {o["id"]: o for o in left["openings"]}}
    going = [_follows(w, old["walls"], new["walls"]) for i, w in old["walls"].items() if (i not in new["walls"] or i in again) and i not in first]
    doors = []
    for i, o in old["openings"].items():
        now = new["openings"].get(i)
        if i in again or o["wall"] in again:
            doors.append(o)
        elif now and now["wall"] in old["walls"]:
            doors.append(now)
        elif not now and o["wall"] in new["walls"]:                 # it keeps its place on a wall that got longer at its start
            a, b = old["walls"][o["wall"]], new["walls"][o["wall"]]
            k = 0 if place.straight(a) == "x" else 1
            doors.append({**o, "offset": o["offset"] + (a["a"][k] - b["a"][k] if place.straight(a) == place.straight(b) else 0)})
        else:
            doors.append(o)
    moved = {**after, "walls": kept + going, "openings": doors}
    gone = {**after, "walls": kept, "openings": [o for o in doors if o["id"] in new["openings"] and o["id"] not in again and o["wall"] in {w["id"] for w in kept}]}
    stages = [before, left, moved, gone, after]
    return [(a, b) for a, b in zip(stages, stages[1:]) if changes(a, b)]


def _still_fits(o, old, new) -> bool:
    """The wall gets no shorter over this opening."""
    a, b = old[o["wall"]], new.get(o["wall"])
    if b is None or place.straight(a) is None or place.straight(b) != place.straight(a):
        return True
    i, (lo, hi), box = 0 if place.straight(a) == "x" else 1, place.opening_span(a, o), place.wall_box(b)
    return box[i] <= lo and hi <= box[i + 2]


def _follows(wall, old, new) -> dict:
    """A wall that will go, with its ends still against the walls it ran into when those move."""
    way = place.straight(wall)
    if way is None:
        return wall
    k = 0 if way == "x" else 1
    out = {**wall, "a": list(wall["a"]), "b": list(wall["b"])}
    mine = place.wall_box(wall)
    for i, w in old.items():
        now = new.get(i)
        if now is None or place.straight(w) in (None, way) or place.straight(now) != place.straight(w):
            continue
        box = place.wall_box(w)
        if box[1 - k] > mine[3 - k] or box[3 - k] < mine[1 - k]:
            continue
        for end in ("a", "b"):
            if box[k] - 0.12 <= wall[end][k] <= box[k + 2] + 0.12:
                out[end][k] += now["a"][k] - w["a"][k]
    return out


place_fields = {"levels": ("y",), "rooms": ("polygon",), "slabs": ("polygon", "y", "thickness"),
                "roofs": ("points", "thickness"), "boxes": ("center", "size", "rotation", "outline")}


def _wall_change(wid, a, b) -> list:
    if a == b or all(a.get(k) == b.get(k) for k in ("a", "b", "bottom", "top", "endTop", "thickness", "level")):
        return []
    axis = place.straight(a)
    if axis is None or place.straight(b) != axis:
        flat = all(abs((a.get(k) or 0) - (b.get(k) or 0)) < EPS_FT for k in ("bottom", "top", "endTop"))
        return [Change(wid, "wall", "wall at an angle changed", a, b, built=True, draws=flat,
                       why="" if flat else "a new wall height changes sections, elevations and heights on several sheets: draw it by hand")]
    p, q = place.wall_box(a), place.wall_box(b)
    i = 0 if axis == "x" else 1
    slide = (q[1 - i] + q[3 - i] - p[1 - i] - p[3 - i]) / 2
    ends = (q[i] - p[i], q[i + 2] - p[i + 2])
    out, words = [], []
    cross = "z" if axis == "x" else "x"
    if abs(slide) > EPS_FT:
        words.append(f"moved {feet_in(slide)} {_toward(cross, slide)}")
    for d, name in zip(ends, (_toward(axis, -1), _toward(axis, 1))):
        if abs(d) > EPS_FT:
            words.append(f"its {name} end moved {feet_in(d)} {_toward(axis, d)}")
    if words:
        out.append(Change(wid, "wall", "wall " + ", ".join(words), a, b, slide=slide, ends=ends,
                          moves=_wall_moves(wid, axis, p, slide, ends)))
    if abs(a["thickness"] - b["thickness"]) > EPS_FT:
        out.append(Change(wid, "wall", f"wall thickness {feet_in(a['thickness'])} to {feet_in(b['thickness'])}", a, b,
                          draws=False, why="a new wall thickness is a new wall type: change it by hand, with its tag and schedule"))
    if any(abs((a.get(k) or 0) - (b.get(k) or 0)) > EPS_FT for k in ("bottom", "top", "endTop")):
        out.append(Change(wid, "wall", "wall height changed", a, b, draws=False,
                          why="a new wall height changes sections, elevations and heights on several sheets: draw it by hand"))
    return out


def _wall_moves(wid, axis, p, slide, ends) -> list:
    E = place.Edge
    along, cross = ("u", "v") if axis == "x" else ("v", "u")
    lo, hi, c0, c1 = (p[0], p[2], p[1], p[3]) if axis == "x" else (p[1], p[3], p[0], p[2])
    out = []
    if abs(slide) > EPS_FT:
        out += [(E(cross, c0, lo, hi, wid, "face"), slide), (E(cross, c1, lo, hi, wid, "face"), slide)]
    for at, d in ((lo, ends[0]), (hi, ends[1])):
        if abs(d) > EPS_FT:
            out.append((E(along, at, c0, c1, wid, "end"), d))
    return out


def _opening_change(oid, a, b, wall, new_wall) -> list:
    keys = ("wall", "offset", "width", "sill", "height", "kind", "sliding")
    if wall is None or new_wall is None or (all(a.get(k) == b.get(k) for k in keys) and wall == new_wall):
        return []
    word = a["kind"]
    if a["wall"] != b["wall"] or a["kind"] != b["kind"]:
        return [Change(oid, "opening", f"{word} is on another wall or is now a {b['kind']}", a, b, draws=False,
                       why="take it out and draw the new one by hand")]
    if place.straight(wall) is None or place.straight(new_wall) != place.straight(wall):
        return [Change(oid, "opening", f"{word} changed in a wall at an angle", a, b, built=True, host=new_wall)] if a != b else []
    axis = place.straight(wall)
    (lo, hi), (lo2, hi2) = place.opening_span(wall, a), place.opening_span(new_wall, b)
    x0, z0, x1, z1 = place.wall_box(wall)
    along, c0, c1 = ("u", z0, z1) if axis == "x" else ("v", x0, x1)
    other = []
    if bool(a.get("sliding")) != bool(b.get("sliding")):
        other = [Change(oid, "opening", f"{word} {'now slides' if b.get('sliding') else 'no longer slides'}", a, b, draws=False,
                        why="another type of door is another symbol: draw it by hand, with its tag and schedule row")]
    y = [(w["bottom"] + o["sill"], w["bottom"] + o["sill"] + o["height"]) for w, o in ((wall, a), (new_wall, b))]
    d = [lo2 - lo, hi2 - hi, y[1][0] - y[0][0], y[1][1] - y[0][1]]
    if max(map(abs, d)) < EPS_FT:
        return other
    words = []
    if abs(d[1] - d[0]) > EPS_FT:
        words.append(f"{feet_in(hi - lo)} wide to {feet_in(hi2 - lo2)}")
    if abs(d[0] + d[1]) / 2 > EPS_FT:
        words.append(f"center moved {feet_in((d[0] + d[1]) / 2)} {_toward(axis, d[0] + d[1])}")
    if abs(d[3] - d[2]) > EPS_FT:
        words.append(f"{feet_in(y[0][1] - y[0][0])} high to {feet_in(y[1][1] - y[1][0])}")
    if abs(d[2]) > EPS_FT:
        words.append(f"sill {'up' if d[2] > 0 else 'down'} {feet_in(d[2])}")
    c = Change(oid, "opening", f"{word} " + ", ".join(words), a, b, ends=(d[0], d[1]),
               moves=[(place.Edge(along, at, c0, c1, oid, "jamb"), m) for at, m in ((lo, d[0]), (hi, d[1])) if abs(m) > EPS_FT])
    c.span, c.heights, c.axis, c.wall_box, c.wall = (lo, hi, lo2, hi2), (y[0], y[1]), axis, (x0, z0, x1, z1), wall["id"]
    p, q, i = place.wall_box(wall), place.wall_box(new_wall), 1 if axis == "x" else 0
    c.slide = (q[i] + q[i + 2] - p[i] - p[i + 2]) / 2
    return [c, *other]


# ------------------------------------------------------------------ printed lengths

_FTIN = re.compile(r"""(?P<ft>\d+)\s*'(?P<sep>\s*-?\s*)(?:(?P<in>\d+)?(?P<gap>\s*-?\s*)(?P<fr>\d+/\d+)?\s*")?$""")
_QUOTES = {0x2019: "'", 0x2032: "'", 0x201D: '"', 0x2033: '"'}


@dataclass(frozen=True)
class Printed:
    """A length as a sheet prints it, and how it writes one."""
    ft: float
    metric: bool
    text: str
    sep: str = "-"
    gap: str = " "

    def write(self, ft: float, denom: int) -> str:
        if self.metric:
            return str(round(ft * 304.8))
        n = Fraction(round(ft * 12 * denom), denom)
        feet, inches = divmod(n, 12)
        whole, part = divmod(inches, 1)
        curly = "\u2019" in self.text or "\u2032" in self.text
        s = f"{feet}'{self.sep}{whole}{self.gap + str(part) if part else ''}\""
        return s.replace("'", self.text[self.text.index(next(c for c in self.text if c in "\u2019\u2032"))]).replace(
            '"', "\u201d") if curly else s


def printed(text: str, metric: bool) -> Printed | None:
    """The length a phrase prints, when it is only a length. A bare number counts only on a metric sheet."""
    t = text.strip().translate(_QUOTES).replace("''", '"')
    m = _FTIN.fullmatch(t)
    if m:
        inches = int(m["in"] or 0) + float(Fraction(m["fr"] or 0))
        return Printed(int(m["ft"]) + inches / 12, False, text.strip(), m["sep"] or "", m["gap"] or " ") if inches < 12 else None
    if metric and re.fullmatch(r"\d{2,5}", t):
        return Printed(int(t) / 304.8, True, text.strip())
    return None


def _denom(lengths) -> int:
    """The finest fraction the sheet prints."""
    best = 1
    for p in lengths:
        if not p.metric:
            f = Fraction(round(p.ft * 12 * 32), 32)
            best = max(best, f.denominator)
    return best


# ------------------------------------------------------------------ one sheet

@dataclass
class Draft:
    """What is proposed for one sheet: groups of moves that belong together, and what is left to a person."""
    sheet_id: str
    views: list
    groups: list = field(default_factory=list)
    skipped: list = field(default_factory=list)     # [(part, why)]
    look: list = field(default_factory=list)        # things Claude reads before confirming
    near: dict = field(default_factory=dict)        # part -> words printed around it
    moved: list = field(default_factory=list)       # on the view in hand: [(Change, [(edge, feet)])]
    built: list = field(default_factory=list)       # and the new and removed parts that are drawn on it


@dataclass
class Group:
    what: str
    parts: list
    pieces: list = field(default_factory=list)
    cuts: list = field(default_factory=list)
    fills: list = field(default_factory=list)
    words: list = field(default_factory=list)
    wipes: list = field(default_factory=list)       # in a picture: made bare paper first
    adds: list = field(default_factory=list)        # new lines, in the pen of one that is there
    drops: list = field(default_factory=list)       # marks taken out whole: a door's swing, a tag's bubble
    copies: list = field(default_factory=list)      # a window or door drawn once more somewhere else
    rows: list = field(default_factory=list)        # and its tag
    against: list = field(default_factory=list)     # what stands against a wall that slid, and may go along (beside.py)

    @property
    def reach(self):
        """The box, with room for all that may go along."""
        bs = [self.box] + [b for t in self.against for b in (t["box"], _slid(t["box"], t["by"])["to"])]
        bs += [g.box for t in self.against for size in t["sizes"] for g in size.values() if g]
        return min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)

    @property
    def box(self):
        bs = [b for p in self.pieces for b in (p["from"], p["to"])] + [c["box"] for c in self.cuts]
        bs += [_around(ln) for a in self.adds for ln in a["lines"]] + [d["box"] for d in self.drops] + [c["to"] for c in self.copies + self.rows]
        bs += [f["box"] for f in self.fills] + [w["area"] for w in self.words] + [w["box"] for w in self.wipes]
        return min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)


class SheetPatch:
    """Everything known about one sheet while its moves are worked out."""

    def __init__(self, sheet_id: str, sheet: Sheet, before: dict, after: dict, lines=None, tilt=0.0, find=True, picture=False, scan=None):
        self.id, self.sheet, self.before, self.after = sheet_id, sheet, before, after
        self.scan = scan                # that picture, read (pixels.Scan)
        self.picture = picture          # the views are in a picture: its pieces are cut and slid, its words are not read
        self.phrases = sheet.phrases()
        texts = [p.text for p in self.phrases]
        self.scales = place.printed_scales(texts)
        self.carried: set = set()      # words already on their way with a part
        self._against: dict = {}        # wall that slid -> what beside.find says stands against it, on the view in hand
        self._named: set = set()        # words of those things: they go when the thing goes
        self.moved_on_sides: list = []  # openings on an elevation that moved or went, to look around once everything has
        self.segments = [(m, ln) for m in sheet.marks if m.kind in ("line", "fill") for ln in m.lines]
        self.lines = lines or place.Lines([ln for _, ln in self.segments])
        self.views, self.unsure = place.find(before, self.lines, self.scales, tilt) if find else ([], [])
        self.metric = any(k.startswith("1:") for k in self.scales)
        self.lengths = [(p, n) for p in self.phrases for n in (printed(p.text, self.metric),) if n]

    # -------- plans

    def plan(self, view, change: Change, draft: Draft) -> None:
        if change.built:
            self._built(angled.on_plan(self, view, change, draft))
            return
        lines = [e for e, _ in change.moves if change.kind != "wall" or not built.corner_left(self, view, change, e)]
        lines += built._edges(change.old, change.part) if len(lines) < len(change.moves) else []
        missing = [e for e in lines if view.on(e) is None and (e.hi - e.lo) * view.per_ft > 3]
        if len(missing) > len(lines) / 2:
            draft.skipped.append((change.part, "not on this plan where the 3D has it, so this plan shows another "
                                               "layout or an older design"))
            return
        g = Group(change.what, [change.part])
        box = lambda u0, v0, u1, v1: view.box(u0, v0, u1, v1)
        off = self._off(view, change)
        e = EDGE / view.per_ft
        shift = lambda axis, d: view.by(d, 0) if axis == "u" else view.by(0, d)
        pens = self._pens(view)
        if pens:                        # a door drawn on it in a pale colour belongs to the background too
            pale = {m.pen[0] for e, _ in change.moves for m, _ in self._by_line(*view.line(e)) if m.pen and min(m.pen[0]) > 0.5}
            pens = pens + [list(c) for c in pale if gray(c) is None and len(c) == 3]
        if change.kind == "wall":
            for edge, d in change.moves:
                if edge.what == "end" and not built.cut_back(self, view, change, edge, off, g, draft):
                    a = (edge.at - e, edge.lo - e, edge.at + e, edge.hi + e)
                    b = a if edge.axis == "u" else (a[1], a[0], a[3], a[2])
                    self._slide(g, _nudge(box(*b), off), shift(edge.axis, d), tip=True)
            if abs(change.slide) > EPS_FT:
                band, by = self._band(view, change)
                self._hosted(view, change, g, off, by, draft)
                self._slide(g, band, by, self._meeting(view, change, off) if self.picture else None)
                g.against, ask = self._against.get(change.part, ([], []))
                draft.look += ask
                self._in_the_way(view, change, band, by, g, draft)
                self._beside(view, change, band, draft)
        else:
            if abs(change.slide) > EPS_FT and (self.picture or self._hatched(view, change.wall_box, off)):
                draft.skipped.append((change.part, "changed size or place while its wall moved too. The wall is moved here with the "
                                                   "opening as it was: draw the opening's own change by hand"))
                return
            self._plan_opening(view, change, g, off, draft, tag=not pens)     # on a gray background the tags are the sheet author's
            if not pens and abs(change.span[3] - change.span[2] - change.span[1] + change.span[0]) > EPS_FT:
                draft.look.append(RESIZED.format(change.part, change.what))
        for p in g.pieces:
            if pens:
                p["pens"] = pens
        if pens:
            draft.look.append("the house is a gray background here, so only its gray lines move. What the sheet's own author "
                              "drew (black) at those spots stays: say whether it must follow")
        if not self.picture:
            self._room_sizes(view, change, g, draft)
        draft.groups.append(g)
        draft.moved.append((change, change.moves))
        draft.near.setdefault(change.part, self._near(view, change))

    def _built(self, part) -> None:
        g = Group(part.change.what, [part.change.part])
        if part.draw(g):
            part.draft.groups.append(g)
            part.draft.built.append(part.change)

    def _band(self, view, change) -> tuple:
        """(a wall's box on the sheet with a little room around it, how far it slides there)."""
        x0, z0, x1, z1 = place.wall_box(change.old)
        e = EDGE / view.per_ft
        by = view.by(change.slide, 0) if place.straight(change.old) == "z" else view.by(0, change.slide)
        return _nudge(view.box(x0 - e, z0 - e, x1 + e, z1 + e), self._off(view, change)), by

    def _slide(self, g, box, by, spans=None, tip=False) -> None:
        """A wall, or its end, moves by this much. In a picture the strip it leaves becomes bare paper, and the walls
        that meet it there (`spans`, across the movement) are drawn on into it. A wall's own end is all span."""
        if self.picture:
            i = 0 if abs(by[0]) > abs(by[1]) else 1
            d, lo, hi = by[i], box[i], box[i + 2]
            strip, left = ((lo - 0.7, lo - 0.1), (lo, lo + d)) if d > 0 else ((hi + 0.1, hi + 0.7), (hi + d, hi))
            put = lambda r, s: (r[0], s[0], r[1], s[1]) if i == 0 else (s[0], r[0], s[1], r[1])
            whole = (box[1 - i], box[3 - i])
            if spans is not None:
                g.wipes.append({"box": put(left, whole)})
            if spans is not None:       # as much of the wall beside it, so its hatch goes on
                strip = (lo - d, lo) if d > 0 else (hi, hi - d)
            for s in [whole] if spans is None else spans:
                g.pieces.append({"from": put(strip, s), "to": put(left, s), "picture": True, "order": spans is not None})
        # the bare floor a wall's end leaves may lie where another wall lands: that wall is drawn after it
        g.pieces.append({**_slid(box, by), "order": int(not self.picture or spans is not None), **({"tip": True} if tip else {})})

    def _meeting(self, view, change, off) -> list:
        """Where other walls run into this one's side, as (from, to) along it on the sheet."""
        i = 0 if place.straight(change.old) == "x" else 1
        mine, e = place.wall_box(change.old), EDGE / view.per_ft
        out = []
        for w in place.cut_walls(self.before, view.name):
            b = place.wall_box(w)
            if place.straight(w) != place.straight(change.old) and b[i] < mine[i + 2] + 0.1 and b[i + 2] > mine[i] - 0.1 \
                    and b[1 - i] < mine[3 - i] + 0.1 and b[3 - i] > mine[1 - i] - 0.1:
                r = _nudge(view.box(b[0] - e, b[1] - e, b[2] + e, b[3] + e), off)
                j = 1 if (view.across[0] == "u") == (i == 1) else 0
                out.append((r[j], r[j + 2]))
        return out

    def _off(self, view, change) -> tuple:
        """How far the sheet's own lines are from the 3D's place for this part, so the boxes sit on the sheet's."""
        out = {"up": [], "level": []}
        for e, _ in change.moves:
            d = view.on(e)
            if d is not None:
                out[view.line(e)[0]].append(d)
        mid = lambda v: min(sorted(v)[(len(v) - 1) // 2:len(v) // 2 + 1], key=abs) if v else 0.0
        return mid(out["up"]), mid(out["level"])

    def _pens(self, view):
        """The gray the house is drawn in when an engineer's sheet uses it as a background, or None."""
        tally: dict = {}
        for e in view.edges:
            if e.what not in ("face", "end"):
                continue
            way, at, lo, hi = view.line(e)
            for m, (x0, y0, x1, y1) in self._by_line(way, at, lo, hi):
                g = gray(m.pen[0]) if m.pen else None
                key = round(g, 2) if g is not None else m.pen[0]
                tally[key] = tally.get(key, 0) + abs(x1 - x0) + abs(y1 - y0)
        total = sum(tally.values())
        top = max(tally, key=tally.get) if tally else None
        if isinstance(top, float) and top > 0.3 and tally[top] > 0.6 * total:
            return [[k] for k, n in tally.items() if isinstance(k, float) and 0.3 < k < 0.97 and n > 0.02 * total]
        return None

    def _by_line(self, way, at, lo, hi):
        if not hasattr(self, "_index"):
            self._index = {}
            for m, (x0, y0, x1, y1) in self.segments:
                if abs(x0 - x1) < 0.05:
                    self._index.setdefault(("up", round(x0)), []).append((m, (x0, min(y0, y1), x1, max(y0, y1))))
                elif abs(y0 - y1) < 0.05:
                    self._index.setdefault(("level", round(y0)), []).append((m, (min(x0, x1), y0, max(x0, x1), y1)))
        out = []
        for k in (round(at) - 1, round(at), round(at) + 1):
            for m, ln in self._index.get((way, k), ()):
                c, a, b = (ln[0], ln[1], ln[3]) if way == "up" else (ln[1], ln[0], ln[2])
                if abs(c - at) < 1.0 and a < hi and b > lo:
                    out.append((m, ln))
        return out

    def _hosted(self, view, change, g, off, by, draft):
        """The doors and tags of a wall that slides: a leaf and its swing stand outside the wall, a tag beside it."""
        now = {o["id"]: o for o in self.after["openings"]}
        for o in self.before["openings"]:
            if o["wall"] != change.part or (now.get(o["id"]) or {}).get("wall") != change.part:
                continue
            lo, hi = place.opening_span(change.old, o)
            x0, z0, x1, z1 = place.wall_box(change.old)
            wide = place.straight(change.old) == "x"
            at = lambda a, b, p, q: _nudge(view.box(*((a, p, b, q) if wide else (p, a, q, b))), off)
            c0, c1 = (z0, z1) if wide else (x0, x1)
            own = max(abs(a - b) for a, b in zip((lo, hi), place.opening_span(change.new, now[o["id"]]))) > EPS_FT
            if own and not self.picture and not self._hatched(view, (x0, z0, x1, z1), off):
                continue                # its own change takes them along
            if o["kind"] == "door" and not o.get("sliding"):
                self._door(view, at, (lo, hi, lo, hi), c0, c1, change.slide, g, o["id"], draft)
            if not self.picture:
                was = at(lo, hi, c0, c1)
                self._tag(view, was, _slid(was, by)["to"], 0 if (view.across[0] == "u") == wide else 1, g)

    def _door(self, view, at, span, c0, c1, slide, g, part, draft):
        """A door's leaf and swing go with it, on the side of the wall that shows them, and grow with its width."""
        if self.picture:
            draft.look.append(f"door {part}: its leaf and swing are in the picture and stay as they were. Move them with pieces and wipes")
            return
        lo, hi, lo2, hi2 = span
        w, k, e, found = hi - lo, (hi2 - lo2) / (hi - lo), EDGE / view.per_ft, False
        for face, way in ((c1, 1), (c0, -1)):
            side = lambda k, s: sorted((face + s - way * e * k, face + s + way * (w + 0.4) * k))
            box = at(lo - e, hi + e, *side(1, 0))
            if self._swing(box, at(lo, hi, c0, c1)):
                g.pieces.append({"from": box, "to": at(lo2 - e * k, hi2 + e * k, *side(k, slide)), "whole": True, "order": 0})
                found = True
        if not found:
            draft.look.append(f"door {part}: no leaf or swing was recognised beside it. Look, and move it by hand if there is one")

    def _swing(self, box, wall, marks=None) -> list:
        """The marks of an arc about as wide as the door, in the box and beside the wall: joined curves or short slanted
        lines. Empty when there is none."""
        width = max(min(box[2] - box[0], box[3] - box[1]), 1.0)
        near, chains = grown(wall, 1), []       # a chain: [its ends, its box, how many strokes, its marks]
        for m in self.sheet.marks if marks is None else marks:
            if m.kind != "line" or not all(inside(q, box) for q in m.pts) or all(inside(q, near) for q in m.pts):
                continue
            for run, curved in _slants(m):
                # insulation and other hatches are many slanted strokes too, but never one chain of a door's size
                ends, size, n = {_near_point(run[0]), _near_point(run[-1])}, [v for q in run for v in q], 3 if curved else 1
                rest, marks = [], [m]
                for c in chains:
                    if c[0] & ends:
                        ends, size, n, marks = ends | c[0], size + c[1], n + c[2], marks + c[3]
                    else:
                        rest.append(c)
                chains = [*rest, (ends, size, n, marks)]
        return [m for _, size, n, marks in chains if n >= 3 and all(0.35 * width < max(size[k::2]) - min(size[k::2]) for k in (0, 1)) for m in marks]

    def _plan_opening(self, view, change, g, off, draft, tag=True):
        lo, hi, lo2, hi2 = change.span
        x0, z0, x1, z1 = change.wall_box
        e = EDGE / view.per_ft
        trim = e if self.picture else 4 / 12        # in a picture the tag beside the wall would be cut
        wide = change.axis == "x"
        c0, c1 = (z0, z1) if wide else (x0, x1)
        at = lambda a, b, p, q: _nudge(view.box(*((a, p, b, q) if wide else (p, a, q, b))), off)
        s = change.slide                # its wall went sideways too: the opening's own pieces come before the wall's
        first = {"order": 0} if abs(s) > EPS_FT else {}
        for a, b, a2, b2 in _zones(lo, hi, lo2, hi2, e):
            g.pieces.append({"from": at(a, b, c0 - trim, c1 + trim), "to": at(a2, b2, c0 - trim + s, c1 + trim + s), **first})
        wall = at(*( (x0, x1) if wide else (z0, z1)), c0 - e / 2, c1 + e / 2)
        for start, stop, grow in ((lo2, lo, lo2 < lo), (hi, hi2, hi2 > hi)):
            if abs(stop - start) < EPS_FT:
                continue
            if grow:                    # the opening now takes this bit of wall
                g.cuts.append({"box": at(start, stop, c0, c1), "within": wall})
            else:                       # wall again, where the opening was: hatch carried on from beside it
                a, b = min(start, stop), max(start, stop)
                step = (b - a) * view.per_ft if self.picture else self._hatch_step(wall)
                if step:
                    away = -1 if b <= (lo + hi) / 2 or stop == lo else 1
                    n = math.ceil((b - a) * view.per_ft / step) * step / view.per_ft
                    g.fills.append({"box": at(a, b, c0, c1), "from": at(a + away * n, b + away * n, c0, c1), "within": wall})
        if tag:                         # before the door, so that the tag's bubble keeps its size
            self._tag(view, at(lo, hi, c0, c1), at(lo2, hi2, c0 + s, c1 + s), 0 if (view.across[0] == "u") == wide else 1, g)
        if change.old["kind"] == "door":
            self._door(view, at, (lo, hi, lo2, hi2), c0, c1, s, g, change.part, draft)

    def _hatched(self, view, wall_box, off) -> bool:
        return self._hatch_step(_nudge(view.box(*wall_box), off)) is not None

    def _hatch_step(self, wall):
        """How far apart the wall's slanted hatch lines repeat along it, in points. None for a wall with no hatch."""
        where, room = {}, grown(wall, 0.5)                  # it ends on the wall's faces, or a hair past them
        for m, (x0, y0, x1, y1) in self.segments:
            if abs(x0 - x1) > 0.5 and abs(y0 - y1) > 0.5 and inside((x0, y0), room) and inside((x1, y1), room):
                slope = round((y1 - y0) / (x1 - x0), 1)
                mid = (wall[1] + wall[3]) / 2 if wall[2] - wall[0] > wall[3] - wall[1] else (wall[0] + wall[2]) / 2
                along = x0 + (mid - y0) / ((y1 - y0) / (x1 - x0)) if wall[2] - wall[0] > wall[3] - wall[1] else \
                    y0 + (mid - x0) * ((y1 - y0) / (x1 - x0))
                where.setdefault(slope, []).append(along)
        steps = []
        for v in where.values():
            v.sort()
            gaps = sorted(b - a for a, b in zip(v, v[1:]) if b - a > 0.8)
            if len(gaps) >= 3:
                steps.append((len(v), gaps[len(gaps) // 2]))
        return max(steps)[1] if steps else None             # the slope most lines have: a few others are an arrow or gravel

    # -------- dimensions

    def _dimensions(self, view, moved, draft):
        """Move the dimension ends that measure to a part that moved, and set the numbers between them again.

        moved: every change on this view, as [(Change, its (edge, feet) pairs)]. One group per dimension, so two
        walls that both move the same dimension move it once."""
        denom = _denom([n for _, n in self.lengths])
        for twins in self._twins():
            p, n = twins[0]
            hit = self.ends(view, p, n)
            if hit is None:
                continue
            axis, a, b, across, ticked = hit
            shifts, parts = [], []
            for at in (a, b):
                s, part = self._end_shift(view, moved, axis, at, across, p.size)
                if s == "either":
                    draft.look.append(f"one end of {p.text.strip()} at {_spot(self.sheet, p.mid)} lines up with {part} and "
                                      "with a part that did not move: say which it measures")
                    s = 0.0
                shifts.append(s)
                parts += [part] if s else []
            # one end is where a thing beside the wall ends: whether it moves depends on the answer about that thing
            far = [(k, t) for k, at in enumerate((a, b)) if not shifts[k] for t in self._ending(view, axis, at, across, draft)]
            if not any(shifts) and not far:
                continue
            if not ticked:
                if any(shifts):
                    draft.look.append(f"{p.text.strip()} at {_spot(self.sheet, p.mid)} is printed beside {parts[0]}, with no ticks: "
                                      "say what it measures and whether it changes")
                continue
            draw = lambda by, to: self._resized(view, axis, (a, b), across, by, twins, to, denom) if any(by) else None
            g = draw(shifts, parts)
            if len(far) == 1:
                (k, t), = far
                along = [t["by"][axis == "down"] if n == k else s for n, s in enumerate(shifts)]
                t["sizes"].append({"along": draw(along, parts + [t["wall"]]), "again": g})
                continue
            if far:
                draft.look.append(f"{p.text.strip()} at {_spot(self.sheet, p.mid)} ends at more than one thing beside a wall that moved: "
                                  "look at it after the answers in beside_walls, and set it by hand when it no longer fits")
            if g:
                draft.groups.append(g)

    def _ending(self, view, axis, at, line, draft) -> list:
        """The things that may go along with their wall and end, on their far side, where this dimension does."""
        i, way = (0, "up") if axis == "across" else (1, "level")
        away = lambda lo, hi: max(lo - line, line - hi, 0.0)
        # a part of the 3D that ends there too, and is no farther from the number, is what it measures
        part = min((away(lo, hi) for w, u, lo, hi in map(view.line, view.edges) if w == way and abs(u - at) <= 1.3), default=1e9)
        ends = [t for g in draft.groups for t in g.against if t["by"][i] and t["far"] is not None and abs(t["far"] - at) <= 1.0
                and away(t["box"][1 - i], t["box"][3 - i]) < min(part, GAP_FT * view.per_ft)]
        return list({t["mark"]: t for t in reversed(ends)}.values())        # against two walls in one line it is asked with the first

    def _resized(self, view, axis, ends, across, shifts, twins, parts, denom) -> Group:
        """One dimension with its ends moved and its number set again."""
        d = (shifts[1] - shifts[0]) / view.per_ft
        by = (sum(shifts) / 2, 0.0) if axis == "across" else (0.0, sum(shifts) / 2)
        g, n = Group("dimensions", list(dict.fromkeys(parts))), twins[0][1]
        for q, m in twins:
            g.words.append(_word(q, m.write((n.ft if n.metric else m.ft) + d, denom) if abs(d) > EPS_FT else q.text.strip(), by))
        for at, s in zip(ends, shifts):
            if s:
                self._move_end(view, g, axis, at, s, across)
        self._move_gap(g, axis, ends, across, by)
        return g

    def _strings(self, view, moved, draft):
        """Dimension lines in a picture: where a line that measures to a moved part meets its dimension line, and what
        the numbers beside it must say, worked out from the drawing's own size."""
        for way, other, axis in (("up", "level", "across"), ("level", "up", "down")):
            found: dict = {}
            for c, moves in moved:
                sides = [view.line(e)[1] for e, _ in moves if e.what == "face" and view.line(e)[0] == way]
                for e, d in moves:
                    w, at, lo, hi = view.line(e)
                    if w != way:
                        continue
                    # a wall is measured to its face, its stud or its middle: anywhere in its thickness goes with it
                    first, last = (min(sides), max(sides)) if e.what == "face" and len(sides) == 2 else (at, at)
                    by = view.by(d, d)[axis == "down"]
                    for r in self.lines.near(way, (first + last) / 2, (last - first) / 2 + 1.6):
                        if r[1] < hi + 1 and r[2] > lo - 1 or not 6 < r[2] - r[1] < 20 * view.per_ft \
                                or min(abs(r[1] - hi), abs(r[2] - lo)) > GAP_FT * view.per_ft:
                            continue
                        far = r[2] if r[1] > hi else r[1]
                        for ln in getattr(self.lines, other):
                            if abs(ln[0] - far) < 2 * TICK and ln[1] - 2 <= r[0] <= ln[2] + 2 and ln[2] - ln[1] > 6:
                                near = next((k for k in found if abs(k - ln[0]) < 1.5), ln[0])
                                found.setdefault(near, {})[round(r[0], 1)] = (r, by, c)
            for line, ticks in found.items():
                self._string(view, way, other, axis, line, ticks, draft)

    def _string(self, view, way, other, axis, line, ticks, draft):
        put = lambda u, v: (u, v) if axis == "across" else (v, u)
        rows = _string_of(sorted((r[1], r[2]) for r in getattr(self.lines, other) if abs(r[0] - line) < 1.5 and r[2] - r[1] > 4), ticks)
        if not rows or rows[-1][1] - rows[0][0] < 3 * BAND:
            return
        on = lambda at: any(a - 2 <= at <= b + 2 for a, b in rows)
        stops = sorted({round(r[0], 1) for r in getattr(self.lines, way) if r[1] - 2 * TICK < line < r[2] + 2 * TICK
                        and r[2] - r[1] > 6 and on(r[0]) and self.scan.tick(put(r[0], line))})
        stops = [t for i, t in enumerate(stops) if i == 0 or t - stops[i - 1] > 2]
        goes = {min(stops, key=lambda t: abs(t - at)): v for at, v in ticks.items() if stops and min(abs(t - at) for t in stops) < 2}
        done: set = set()
        for i, t in enumerate(stops):
            if t not in goes or t in done:
                continue
            j = i
            while j + 1 < len(stops) and stops[j + 1] in goes:
                j += 1
            done |= set(stops[i:j + 1])
            if i == 0 or j + 1 == len(stops):
                draft.look.append(f"a dimension line at {_spot(self.sheet, (t, line) if axis == 'across' else (line, t))} ends at a "
                                  "part that moved: change it by hand")
                continue
            self._restring(view, axis, line, rows, stops[i - 1:j + 2], goes, draft)

    def _restring(self, view, axis, line, rows, run, goes, draft):
        """Draw the stretch of a pictured dimension line between two ticks that stay: ticks and witness lines slide,
        the line between them grows or shrinks, and each number that changes is covered and typed."""
        put = lambda a, b, c, d: (a, c, b, d) if axis == "across" else (c, a, d, b)
        shift = lambda at: goes[at][1] if at in goes else 0.0
        g = Group("dimensions", list(dict.fromkeys(goes[k][2].part for k in run if k in goes)))
        half, edge = 1.2, BAND - 1
        for a, b in zip(run, run[1:]):
            a2, b2 = a + shift(a), b + shift(b)
            ends = [(x, y) for x, y in rows if x < b - 3 and y > a + 3]
            gap = max(((x1, y0) for (_, x1), (y0, _) in zip(ends, ends[1:])), key=lambda g: g[1] - g[0], default=None)
            ink = self.scan.ink(put(gap[0] + 0.7, gap[1] - 0.7, line - 3, line + 3), axis) if gap and gap[1] - gap[0] > 6 else None
            spot = _spot(self.sheet, put((a + b) / 2, 0, line, 0)[:2])
            if ink is None:
                draft.look.append(f"the size at {spot} changes by {inches(abs(b2 - a2 - b + a) / view.per_ft)} and its number "
                                  "was not found on its dimension line: change that size by hand")
                return
            i = 0 if axis == "across" else 1
            lo, hi, by = ink[i] - 1, ink[i + 2] + 1, (a2 + b2 - a - b) / 2
            if a2 + edge > lo + by or b2 - edge < hi + by:
                draft.look.append(f"the size at {spot} has no room for its number any more: change it by hand")
                return
            g.wipes += [{"box": put(a + edge, b - edge, line - half - 0.5, line + half + 0.5)}, {"box": grown(ink, 1.2)}]
            for u0, u1, v0, v1 in ((a + edge, lo, a2 + edge, lo + by), (hi, b - edge, hi + by, b2 - edge)):
                if u1 - u0 > 0.5:
                    g.pieces.append({"from": put(u0, u1, line - half, line + half), "to": put(v0, v1, line - half, line + half)})
            old, new = inches((b - a) / view.per_ft), inches((b2 - a2) / view.per_ft)
            if old == new:
                g.pieces.append(_slid(grown(ink, 0.7), put(by, 0, 0, 0)[:2]))
                continue
            w, h = ink[2] - ink[0], ink[3] - ink[1]
            slid = _slid(ink, put(by, 0, 0, 0)[:2])["to"]
            g.words.append({"old": old, "new": new, "box": slid, "size": round(min(w, h) / 0.72, 1), "area": grown(slid, 3.0),
                            **({"upright": True} if h > w else {})})
        for k in run[1:-1]:
            (_, lo, hi), by, _ = goes[k]
            by = put(by, 0, 0, 0)[:2]
            for box in (put(k - edge, k + edge, line - edge, line + edge), put(k - half, k + half, min(lo, line), max(hi, line))):
                g.wipes.append({"box": grown(box, 0.5)})
                g.pieces.append(_slid(box, by))
        draft.groups.append(g)
        draft.look.append("numbers typed in the picture: " + ", ".join(f"{w['old']} to {w['new']}" for w in g.words)
                          + ". The old ones are measured, not read: zoom in and say whether each is what the sheet printed")

    def _twins(self) -> list:
        """Each printed size once: a sheet that prints millimetres with feet and inches beside them prints it twice."""
        out, used = [], set()
        for i, (p, n) in sorted(enumerate(self.lengths), key=lambda t: not t[1][1].metric):
            if i in used:
                continue
            used.add(i)
            twin = [j for j, (q, m) in enumerate(self.lengths) if j not in used and m.metric != n.metric
                    and abs(m.ft - n.ft) < 0.06 and math.dist(q.mid, p.mid) < 3 * p.size and q.turn == p.turn]
            pick = min(twin, key=lambda j: math.dist(self.lengths[j][0].mid, p.mid)) if n.metric and twin else None
            used |= {pick} if pick is not None else set()
            out.append([(p, n)] + ([self.lengths[pick]] if pick is not None else []))
        return out

    def ends(self, view, p, n):
        """The two places a printed size runs between: (across | down, from, to, the line it is on, ticked), or None.

        Its number says how far apart they are. The pair is looked for on the lines beside or through the number,
        both ways, first where both ends carry a tick; a number with no ticks is only read along its own way."""
        level = abs(p.turn[0]) > 0.99
        if not level and abs(p.turn[1]) < 0.99:
            return None
        want = n.ft * view.per_ft
        if not inside(p.mid, grown(view.bounds, 220)) or want < 2:
            return None
        slack = 0.6 + (0 if n.metric else view.per_ft / 24 if self.metric else 0.25)
        reach = want / 2 + 5 * p.size
        lean = max(1.5 * p.size, want / 2 + 2.5 * p.size if want < 6 * p.size else 0)
        best = None
        for axis in ("across", "down"):
            along = (axis == "across") == level
            middle, line = p.mid if axis == "across" else p.mid[::-1]
            way, other = ("up", "level") if axis == "across" else ("level", "up")
            beside = 1.9 * p.size if along else max(abs(p.box[2] - p.box[0]), abs(p.box[3] - p.box[1])) / 2 + 1
            fits = lambda rows: [(i, j) for k, i in enumerate(rows) for j in rows[k + 1:]
                                 if abs(j[0] - i[0] - want) <= slack and abs((i[0] + j[0]) / 2 - middle) <= lean]
            for v in {round(r[0], 1) for r in getattr(self.lines, other)
                      if abs(r[0] - line) <= beside and r[1] <= middle + reach and r[2] >= middle - reach}:
                for (a, m), (b, n2) in fits(self._ticks_on(axis, v, middle - reach, middle + reach)):
                    best = min(best or (9,), (0, m + n2 + abs((a + b) / 2 - middle) + abs(v - line) / 9, axis, a, b, v))
            if along:
                for (a, _), (b, _) in fits([(r[0], 0) for r in self._stations(way, middle, reach, line, 1.9 * p.size)]):
                    best = min(best or (9,), (1, abs((a + b) / 2 - middle), axis, a, b, line))
        return (*best[2:], best[0] == 0) if best else None

    def _stations(self, way, middle, reach, line, size):
        rows = getattr(self.lines, way)
        out: dict = {}
        for at, lo, hi in rows:
            if abs(at - middle) <= reach and lo - 1 <= line + size and hi + 1 >= line - size:
                out[round(at, 1)] = (at, lo, hi)
        return sorted(out.values())

    def _end_shift(self, view, moved, axis, at, line, size) -> tuple:
        """(how far in points a dimension end moves, which part takes it along). 0.0 when it stays, "either" when a
        part that did not move is just as near."""
        way = "up" if axis == "across" else "level"
        wit = [r for r in self.lines.near(way, at, 0.4) if r[1] <= line + 2 * size and r[2] >= line - 2 * size]
        lo, hi = min([r[1] for r in wit] or [line]), max([r[2] for r in wit] or [line])
        # from the end of the witness line (or the number's own line) to the part, along the witness line
        reach = lambda a, b: 0.0 if a - 1 <= line <= b + 1 else max(0.0, a - hi) if a > line else max(0.0, lo - b)
        goes, stays = [], []
        mine = {(e.part, e.axis, e.at) for _, moves in moved for e, _ in moves}
        for c, moves in moved:
            faces = []
            for e, d in moves:
                w, u, a, b = view.line(e)
                if w == way and abs(u - at) <= 1.8:
                    goes.append((reach(a, b), d, c.part))
                if w == way and e.what == "face":
                    faces.append((u, a, b, d))
            # a wall is measured to its face, its stud or its middle: anywhere in its thickness goes with it
            if len(faces) == 2 and min(f[0] for f in faces) - 1 <= at <= max(f[0] for f in faces) + 1:
                goes.append((reach(*faces[0][1:3]), faces[0][3], c.part))
        if not goes:
            return 0.0, None
        for e in (e for e in view.edges if (e.part, e.axis, e.at) not in mine):
            w, u, a, b = view.line(e)
            if w == way and abs(u - at) <= 1.3:
                stays.append(reach(a, b))
        far, d, part = min(goes, key=lambda t: t[0])
        near = min(stays, default=1e9)
        if far > GAP_FT * view.per_ft or near + 1 < far:
            return 0.0, None
        if near <= far + 1 and far > 1:
            return "either", part
        return view.by(d, d)[axis == "down"], part

    def _move_end(self, view, g, axis, at, s, line):
        """The tick, the witness line and the line ends at one end of a dimension."""
        way = "up" if axis == "across" else "level"
        by = (s, 0.0) if axis == "across" else (0.0, s)
        box = lambda a, b, c, d: (a, c, b, d) if axis == "across" else (c, a, d, b)
        # which side the dimension's own line is: near its number, where lines run the other way
        other = "level" if way == "up" else "up"
        rows = [r for r in getattr(self.lines, other) if abs(r[0] - line) < 14 and r[1] - 3 <= at <= r[2] + 3
                and not self._is_part(view, other, r)]
        spot = lambda v: (at, v) if axis == "across" else (v, at)
        rows.sort(key=lambda r: (not self._ticks(spot(r[0])), abs(r[0] - line)))
        dim = rows[0][0] if rows else line
        g.pieces.append(_slid(box(at - 0.6, at + 0.6, dim - 2 * TICK, dim + 2 * TICK), by))
        g.pieces += [dict(_slid(grown(b, 0.1), by), whole=True) for b in self._ticks(spot(dim))]
        for r in self.lines.near(way, at, 0.4):         # some offices stop the witness line just short of the tick
            if r[1] - 1.5 * TICK <= dim <= r[2] + 1.5 * TICK and r[2] - r[1] > 4 and not self._is_part(view, way, r):
                g.pieces.append(_slid(box(r[0] - 0.6, r[0] + 0.6, r[1] - 0.6, r[2] + 0.6), by))

    def _move_gap(self, g, axis, ends, line, by):
        """A dimension line that stops on both sides of its number: the gap goes along with the number, and widens
        for a longer one."""
        i = 0 if axis == "across" else 1
        lo, hi = min(w["box"][i] for w in g.words), max(w["box"][i + 2] for w in g.words)
        size = min(w["box"][3 - i] - w["box"][1 - i] for w in g.words)
        more = max(0.0, *((len(w["new"]) / len(w["old"]) - 1) * (w["box"][i + 2] - w["box"][i]) for w in g.words))
        if hi - lo < 1.5 * size:
            more = 0.0                  # the number is printed across its line
        for r in getattr(self.lines, "level" if i == 0 else "up"):
            if abs(r[0] - line) > 0.6:
                continue
            for at in r[1:3]:
                if (lo - 1.5 * size < at < lo + 1 or hi - 1 < at < hi + 1.5 * size) and min(abs(at - e) for e in ends) > 1.5:
                    b = (at - 0.6, r[0] - 0.6, at + 0.6, r[0] + 0.6)
                    way = more / 2 * (1 if at > (lo + hi) / 2 else -1)
                    g.pieces.append(_slid(b if i == 0 else (b[1], b[0], b[3], b[2]),
                                          (by[0] + way, by[1]) if i == 0 else (by[0], by[1] + way)))

    def _small_marks(self):
        """Every mark small enough for a dimension's end, and the spots each could mark.

        A slash or a dot marks its middle; an arrowhead the middle of a side, its tip. Some programs draw a slash in
        two halves that meet on the spot."""
        if hasattr(self, "_small"):
            return
        self._small, spots, halves = [], [], {}
        for m in self.sheet.marks:
            if m.kind not in ("line", "fill"):
                continue
            x0, y0, x1, y1 = b = m.box
            if max(x1 - x0, y1 - y0) > 3 * TICK or min(x1 - x0, y1 - y0) <= 0.5:
                continue
            slash = m.kind == "line" and len(m.pts) == 2
            self._small.append((b, slash))
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            spots.append((cx, cy, 0))
            if not slash:               # the tip of an arrowhead; a middle is preferred, so a dot stays a dot
                spots += [(x0, cy, 100), (x1, cy, 100), (cx, y0, 100), (cx, y1, 100)]
            elif max(x1 - x0, y1 - y0) <= TICK:
                for x, y in m.pts:
                    halves.setdefault((round(x), round(y)), []).append((x, y, cx, cy))
        for near in halves.values():
            for i, (x, y, cx, cy) in enumerate(near):
                spots += [(x, y, 0) for _, _, dx, dy in near[i + 1:] if abs(cx + dx - 2 * x) < 0.8 and abs(cy + dy - 2 * y) < 0.8]
        self._spots = {"across": {}, "down": {}}
        for x, y, worse in spots:
            self._spots["across"].setdefault(int(y) // 4, []).append((x, y, worse))
            self._spots["down"].setdefault(int(x) // 4, []).append((y, x, worse))

    def _ticks_on(self, axis, line, lo, hi) -> list:
        """[(where along the line, how doubtful)] for the ticks drawn on a dimension line."""
        self._small_marks()
        k = int(line) // 4
        out: dict = {}
        for i in (k - 1, k, k + 1):
            for at, v, worse in self._spots[axis].get(i, ()):
                if abs(v - line) < 0.8 and lo <= at <= hi:
                    out[round(at, 1)] = min(out.get(round(at, 1), (at, 999)), (at, worse), key=lambda t: t[1])
        return sorted(out.values())

    def _ticks(self, spot) -> list:
        """The boxes of the small marks that make the tick at a dimension's end."""
        self._small_marks()
        x, y = spot
        near = lambda px, py, by: abs(px - x) < by and abs(py - y) < by
        out = []
        for b, slash in self._small:
            if not inside(spot, grown(b, 1.2)):
                continue
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            corner = max(b[2] - b[0], b[3] - b[1]) <= TICK and any(near(px, py, 1.2) for px in b[::2] for py in b[1::2])
            tip = not slash and any(near(*t, 0.8) for t in ((b[0], cy), (b[2], cy), (cx, b[1]), (cx, b[3])))
            if near(cx, cy, 0.8) or corner or tip:
                out.append(b)
        return out

    def _in_the_way(self, view, change, box, by, g, draft):
        """Words the moved wall would run into, a door tag beside it for one, go along with it, bubble and all."""
        to = _slid(box, by)["to"]
        sweep = grown((min(box[0], to[0]), min(box[1], to[1]), max(box[2], to[2]), max(box[3], to[3])), 1.0)
        lengths = {id(p) for p, _ in self.lengths}
        for p in self.phrases:
            b = p.box
            if id(p) in lengths | self._named or not overlap(b, sweep):
                continue
            if _holds(grown(box, 2), b):                # printed on the wall itself
                self._carry(g, p, [], by)
                continue
            if inside(p.mid, box):
                continue
            around = self._bubble(p)
            moved = grown(_slid(max(around, key=lambda a: a[2] - a[0], default=b), by)["to"], -0.5)
            hits = [q.text.strip() for q in self.phrases if q is not p and overlap(q.box, moved) and not overlap(q.box, b)]
            if hits:
                draft.look.append(f"{change.what}: the word {p.text.strip()!r} at {_spot(self.sheet, p.mid)} is in its way and "
                                  f"has no room to move along ({hits[0]!r} is there). Say where it goes")
                continue
            self._carry(g, p, around, by)

    def _carry(self, g, p, around, by):
        if id(p) in self.carried | self._named:    # a tag that went with its opening does not go with the wall again
            return
        self.carried.add(id(p))
        g.words.append(_word(p, p.text.strip(), by))
        g.pieces += [dict(_slid(grown(a, 0.1), by), whole=True) for a in around]

    def _beside(self, view, change, box, draft):
        """Name what is printed beside a wall that slid and does not come along."""
        reach = 2.5 * view.per_ft
        size = lambda p: abs(p.box[2] - p.box[0]) + abs(p.box[3] - p.box[1])
        wide = grown(box, reach)
        lengths = {id(p) for p, _ in self.lengths}
        names = [p.text.strip() for p in self.phrases if id(p) not in lengths | self.carried | self._named and inside(p.mid, wide) and size(p) < 2 * reach
                 and any(c.isalpha() for c in p.text)]
        if names:
            draft.look.append(f"{change.what}: also printed beside this wall, and not moved ({', '.join(dict.fromkeys(names))}). "
                              "Look at the sheet and say what must follow it or no longer fits. Move it (references/patch-sheets.md, "
                              "section 4), or put in ask_person what now stands in the wall or away from it")

    def _tag(self, view, was, now, i, g):
        """The opening's own tag, in its bubble on the opening's middle line, goes along when the middle moves.

        was, now: the opening's box before and after. i: 0 when its middle moves across the sheet, 1 up or down."""
        by = [(now[k] + now[k + 2] - was[k] - was[k + 2]) / 2 for k in (0, 1)]
        if max(map(abs, by)) < 0.1:
            return
        found = self.tag_of(view, was, i)
        if found:
            p, around = found
            self._carry(g, p, around, tuple(by))
            foot = p                    # and the lines of words set under it, a sill height for one
            for q in sorted(self.phrases, key=lambda q: q.mid[1]):
                if 0 < q.mid[1] - foot.mid[1] < 2.6 * q.size and abs(q.mid[0] - p.mid[0]) < 1.5 and q.turn == p.turn:
                    self._carry(g, q, [], tuple(by))
                    foot = q

    def tag_of(self, view, was, i):
        """(the tag of the opening that stands at `was`, the boxes of its bubble), or None."""
        mid = (was[i] + was[i + 2]) / 2
        lengths = {id(p) for p, _ in self.lengths}
        found = []
        for p in self.phrases:
            far = max(was[1 - i] - p.mid[1 - i], p.mid[1 - i] - was[3 - i])
            if id(p) not in lengths and abs(p.mid[i] - mid) < 0.35 * view.per_ft and far < 4 * view.per_ft:
                around = self._bubble(p)
                if around:
                    found.append((far, p, around))
        return min(found, key=lambda t: max(t[0], 0))[1:] if found else None

    def sill_notes(self, view, was) -> list:
        """[(x, [(from, to)], words, ticks)] of the heights measured down from the sill of an opening: its line in one
        piece or in two, the words on it and the ticks at its ends. was: the opening with its frame."""
        out, (foot, per) = [], (was[3], view.per_ft)
        for x, top, end in [r for r in self.lines.up if was[0] < r[0] < was[2]]:
            if not (foot - 0.6 * per < top < foot + 1 and end > foot + 0.25 * per and self._ticks((x, top))):
                continue
            rows, words = [(top, end)], []
            for r in sorted(self.lines.near("up", x, 0.6), key=lambda r: r[1]):     # the line goes on under its number
                on = [p for p in self.phrases if abs(p.mid[0] - x) < 0.3 * p.size and rows[-1][1] - 1 < p.mid[1] < r[1] + 1]
                if on and r[1] - rows[-1][1] < 6 * on[0].size:
                    rows.append(r[1:])
                    words += on
            low = rows[-1][1]
            for p in sorted(self.phrases, key=lambda p: p.mid[1]):                  # or the words are set under it
                if abs(p.mid[0] - x) < 0.3 * p.size and 0 < p.mid[1] - low < 1.7 * p.size:
                    words.append(p)
                    low = p.mid[1]
            words += [p for p in self.phrases if abs(p.turn[1]) > 0.99 and 0.3 * p.size <= abs(p.mid[0] - x) < 1.5 * p.size
                      and top < p.mid[1] < rows[-1][1]]                             # or they run along it
            ends = {rows[0][0], rows[-1][1]}
            pens = {str(m.pen) for at, _ in rows for m, _ in self._by_line("up", x, at, at + 2)}
            stubs = [tuple(ln) for at in ends for m, ln in self._by_line("level", at, x - 1, x + 1)      # the short line a tick sits on
                     if abs(ln[1] - at) < 1 and 1 < ln[2] - ln[0] < 3 * TICK and str(m.pen) in pens]
            out.append((x, rows, words, [t for at in ends for t in self._ticks((x, at))] + stubs))
        return out

    def _sill_note(self, view, change, was, now, g, draft):
        """A height measured from the sill goes along with its opening. It stands somewhere along the sill, so it keeps
        its place there. was, now: the opening with its frame."""
        by = (now[0] + now[2] - was[0] - was[2]) / 2
        for x, rows, words, ticks in self.sill_notes(view, was):
            spot = _spot(self.sheet, (x, rows[0][0]))
            says = ", ".join(p.text.strip() for p in words) or "no words"
            if abs(now[3] - was[3]) > 0.1:
                draft.look.append(f"{change.what}: its sill is at another height now, and the height measured from it at {spot} ({says}) "
                                  "stayed as it was. Change it by hand")
            elif not now[0] + 1 < x + by < now[2] - 1:
                draft.look.append(f"{change.what}: the height measured from its sill at {spot} ({says}) no longer ends on it. Move it by hand")
            elif abs(by) > 0.1:
                g.pieces += [dict(_slid((x - 0.6, a - 0.6, x + 0.6, b + 0.6), (by, 0.0)), whole=True) for a, b in rows]
                g.pieces += [dict(_slid(grown(t, 0.1), (by, 0.0)), whole=True) for t in ticks]
                for p in words:
                    self._carry(g, p, [], (by, 0.0))
                if not words:
                    draft.look.append(f"{change.what}: the height measured from its sill at {spot} went along, but no number was found on "
                                      "its line. Is one printed beside it? Move it too")

    def _left_behind(self, view, change, was, now, draft):
        """Name what is printed at an opening that moved or went (now: None) and did not come along: words, and a leader
        that ends at it."""
        ft, stay = view.per_ft, []
        if now is None or abs(now[0] + now[2] - was[0] - was[2]) > 0.2 or abs(now[3] - was[3]) > 0.1:      # else what stands around its middle still fits
            zone = was[0] - ft / 2, was[1] - 1.5 * ft, was[2] + ft / 2, was[3] + 2.5 * ft
            stay = [f"{p.text.strip()!r} at {_spot(self.sheet, p.mid)}" for p in self.phrases
                    if id(p) not in self.carried and any(c.isalnum() for c in p.text) and inside(p.mid, zone)]
        for _, (x0, y0, x1, y1) in self.segments:
            ends = [(x0, y0), (x1, y1)]
            hit = [e for e in ends if inside(e, was)]
            if len(hit) == 1 and not (now and inside(hit[0], now)) and min(abs(x1 - x0), abs(y1 - y0)) > 1 and math.dist(*ends) > ft:
                stay.append(f"a slanted line, maybe a leader, that ends at {_spot(self.sheet, hit[0])}")
        if stay:
            draft.look.append(f"{change.what}: left where it was beside this opening: {'; '.join(dict.fromkeys(stay))}. For each, "
                              f"{'move it' if now else 'take it out'} (references/patch-sheets.md, section 4) or say why it still fits")

    def _bubble(self, p) -> list:
        """The boxes of the shape drawn around a tag's letters: one mark, or a ring of short lines."""
        b = p.box
        size = lambda a: (a[2] - a[0]) * (a[3] - a[1])
        one = [m.box for m in self.sheet.marks if m.kind in ("line", "fill") and _holds(m.box, b) and size(m.box) < 8 * size(b)]
        return one or self._ring(b, 8 * size(b))

    def _ring(self, b, most) -> list:
        """The lines, drawn one by one, that close around a tag's letters: an octagon some programs write as eight marks.

        Four sides are not enough: a sink or a dishwasher with its name in it is a box of four lines too."""
        near = grown(b, 0.8 * max(b[2] - b[0], b[3] - b[1]))
        rows = [(m.box, m.pts[0], m.pts[-1]) for m in self.sheet.marks if m.kind == "line" and all(inside(q, near) for q in m.pts)
                and math.dist(m.pts[0], m.pts[-1]) > 0.5]
        if len(rows) > 40:                  # a hatch, not a tag on blank paper
            return []
        meets = lambda p, q: math.dist(p, q) < 0.8

        def close(path, corners):
            """Go on from the last corner until the first one is reached: a leader or a divider that touches is a way that fails."""
            if len(path) > 4 and meets(corners[0], corners[-1]):
                x, y = zip(*corners)
                around = min(x), min(y), max(x), max(y)
                return path if _holds(around, b) and (around[2] - around[0]) * (around[3] - around[1]) < most else []
            if len(path) == 12:
                return []
            for row in rows:
                for here, on in ((row[1], row[2]), (row[2], row[1])):
                    if row not in path and meets(corners[-1], here) and not any(meets(on, c) for c in corners[1:]):
                        if found := close([*path, row], [*corners, on]):
                            return found
            return []

        for row in rows:
            if found := close([row], [row[1], row[2]]):
                return [f[0] for f in found]
        return []

    def _is_part(self, view, way, row) -> bool:
        """The line is a wall face or an opening's edge itself, not a witness line."""
        return any(w == way and abs(u - row[0]) < 1 and a - 2 <= row[1] and row[2] <= b + 2
                   for e in view.edges for w, u, a, b in (view.line(e),))

    # -------- room sizes, words near a part

    def _room_sizes(self, view, change, g, draft):
        """A room name's printed size, such as (10'-0" x 13'-6"), when a wall of that room moved."""
        if change.kind != "wall" or abs(change.slide) < EPS_FT:
            return
        for p in self.phrases:
            m = re.fullmatch(r"(\(?\s*)(\d.*?[\"”])(\s*[xX×]\s*)(\d.*?[\"”])(\s*\)?)", p.text.strip())
            if not m or not inside(p.mid, view.bounds):
                continue
            a, b = printed(m[2], False), printed(m[4], False)
            if not a or not b:
                continue
            old, new = (self._room_at(view, model, p.mid) for model in (self.before, self.after))
            if not old or not new or old == new:
                continue
            # which of the two is the width: the way round that fits the 3D better. A room is often printed rounded.
            i, j = min(((0, 1), (1, 0)), key=lambda ij: min(abs(old[ij[0]] - a.ft), 3) + min(abs(old[ij[1]] - b.ft), 3))
            off = max([abs(old[k] - n.ft) for k, n in ((i, a), (j, b)) if abs(old[k] - new[k]) > EPS_FT])
            if off > 0.75:
                draft.look.append(f"the room size {p.text.strip()} at {_spot(self.sheet, p.mid)}: the 3D has {feet_in(old[i])} x "
                                  f"{feet_in(old[j])} there before and {feet_in(new[i])} x {feet_in(new[j])} after. Say what it must read")
                continue
            d = max(_denom([a, b]), 1)
            text = f"{m[1]}{a.write(a.ft + new[i] - old[i], d)}{m[3]}{b.write(b.ft + new[j] - old[j], d)}{m[5]}"
            if text != p.text.strip():
                g.words.append(_word(p, text, (0.0, 0.0)))
                if off > 0.12:
                    draft.look.append(f"the room size {p.text.strip()} becomes {text.strip()}: it is printed {feet_in(off)} off "
                                      "what the 3D measures, so check it")

    def _room_at(self, view, model, spot):
        """The clear width and depth (feet) between the walls around a spot of the plan."""
        per = {s[0]: (spot[i] - s[3]) / (s[1] * s[2]) for i, s in ((0, view.across), (1, view.down))}
        u, v = per["u"], per["v"]
        left, right, up, down = [], [], [], []
        for w in place.cut_walls(model, view.name):
            x0, z0, x1, z1 = place.wall_box(w)
            if z0 <= v <= z1:
                (left if x1 <= u else right).append(x1 if x1 <= u else x0)
            if x0 <= u <= x1:
                (up if z1 <= v else down).append(z1 if z1 <= v else z0)
        if not (left and right and up and down):
            return None
        return min(right) - max(left), min(down) - max(up)

    def _near(self, view, change) -> list:
        """[words, x, y] printed around a part, nearest first: its mark, its room and its notes. Not the sizes."""
        spots = [view.line(e) for e, _ in change.moves]
        if not spots:
            return []
        x = [s[1] for s in spots if s[0] == "up"] or [(s[2] + s[3]) / 2 for s in spots]
        y = [s[1] for s in spots if s[0] == "level"] or [(s[2] + s[3]) / 2 for s in spots]
        mid = (sum(x) / len(x), sum(y) / len(y))
        lengths = {id(p) for p, _ in self.lengths}
        found = sorted((math.dist(p.mid, mid), i) for i, p in enumerate(self.phrases) if id(p) not in lengths)
        w, h = self.sheet.width, self.sheet.height
        return [[p.text.strip(), round(p.mid[0] / w, 4), round(p.mid[1] / h, 4)]
                for p in (self.phrases[i] for d, i in found if d < 12 * view.per_ft)][:16]

    # -------- elevations and sections

    def elevation(self, view, change, draft):
        if change.built:
            self._built(built.Side(self, view, change, draft))
            return
        if change.kind != "opening":
            return
        mine = [e for e in view.edges if e.part == change.part]
        if not mine:
            return
        lost = [e for e in mine if view.on(e) is None]
        if len(lost) > len(mine) / 2:
            draft.skipped.append((change.part, "not on this elevation where the 3D has it: the elevation and the plan "
                                               "do not agree there"))
            return
        sign = place.SIDES[view.name][1]
        lo, hi, lo2, hi2 = change.span
        (y0, y1), (n0, n1) = change.heights
        u, u2 = sorted((sign * lo, sign * hi)), sorted((sign * lo2, sign * hi2))
        offs = {"up": [], "level": []}
        for e in mine:
            d = view.on(e)
            if d is not None:
                offs[view.line(e)[0]].append(d)
        off = tuple(sorted(v)[len(v) // 2] if v else 0.0 for v in (offs["up"], offs["level"]))
        trim = self._trim(view, mine, off)
        g = Group(change.what, [change.part])
        part = 0.12 if self.picture else 0.3        # in a picture only the frame keeps its size
        across, down = _zones(*u, *u2, trim, part), _zones(-y1, -y0, -n1, -n0, trim, part)
        for a, b, a2, b2 in across:
            for c, d, c2, d2 in down:
                if (a, b, c, d) != (a2, b2, c2, d2):
                    g.pieces.append({"from": _nudge(view.box(a, c, b, d), off), "to": _nudge(view.box(a2, c2, b2, d2), off)})
        # the wall's own lines (siding, stucco dots) under the new size go; where the opening was, they carry on
        ring = lambda v, w: _nudge(view.box(v[0] - trim, -w[1] - trim, v[1] + trim, -w[0] + trim), off)
        old, new = ring(u, (y0, y1)), ring(u2, (n0, n1))
        g.cuts += [{"box": b} for b in _minus(new, old)]
        for b in _minus(old, new):
            w = b[2] - b[0], b[3] - b[1]
            tall = w[1] > w[0]
            step = (w[0] if b[0] >= new[2] - 0.1 else -w[0], 0) if tall else (0, w[1] if b[1] >= new[3] - 0.1 else -w[1])
            g.fills.append({"box": b, "from": _slid(b, step)["to"]})
        self._tag(view, old, (new[0], old[1], new[2], old[3]), 0, g)
        if not self.picture:
            self._sill_note(view, change, old, new, g, draft)
            self.moved_on_sides.append((view, change, old, new))
        if g.pieces:
            draft.groups.append(g)
            draft.near.setdefault(change.part, self._near(view, replace(change, moves=[(e, 0.0) for e in mine])))
            d = {"u": {at: b - a for at, a, b in zip(u, u, u2)}, "v": {-y1: y1 - n1, -y0: y0 - n0}}
            draft.moved.append((change, [(e, d[e.axis][e.at]) for e in mine if abs(d[e.axis].get(e.at, 0)) > EPS_FT]))

    def _trim(self, view, edges, off) -> float:
        """How far the frame is drawn outside the opening, in feet: the outermost line that runs beside a jamb."""
        far = 0.0
        jambs = sorted(view.line(e)[1] + off[0] for e in edges if e.what == "jamb")
        _, _, lo, hi = view.line(next(e for e in edges if e.what == "jamb"))
        for at, a, b in self.lines.up:
            for side, j in ((-1, jambs[0]), (1, jambs[-1])):
                d = side * (at - j)
                if -EDGE < d < 0.45 * view.per_ft and a > lo - 0.45 * view.per_ft and b < hi + 0.45 * view.per_ft and b - a > 0.8 * (hi - lo):
                    far = max(far, d, lo - a, b - hi)
        return (max(far, EDGE / 2) + EDGE / 2) / view.per_ft

    def section(self, view, change, draft):
        if change.built:
            draft.look.append(f"{change.what} ({change.part}): say whether this section cuts it or shows it behind the cut")
            return
        if change.kind != "wall" or abs(change.slide) < EPS_FT:
            if change.kind == "opening" and any(e.part == change.wall for e in view.edges + view.also):
                draft.look.append(f"a section goes through the wall of {change.part}: check whether the cut shows it")
            return
        if self.picture:
            draft.skipped.append((change.part, "is cut by a section that is a picture: draw that by hand"))
            return
        along = view.name[0]
        if place.straight(change.old) == along:
            return
        flip = -1 if "behind" in view.name else 1
        mine = [e for e in view.edges + view.also if e.part == change.part and e.axis == "u"]
        if len(mine) < 2 or any(view.on(e) is None for e in mine[:2]):
            draft.skipped.append((change.part, "not cut by this section, or not where the 3D has it"))
            return
        off = (sum(view.on(e) for e in mine[:2]) / 2, 0.0)
        w, e = change.old, EDGE / view.per_ft
        us = sorted(m.at for m in mine[:2])
        d = flip * change.slide
        rise = self._roof_rise(along, sum(us) / 2 * flip, change.slide)
        top = -max(w["top"], w.get("endTop") or 0)
        lines = [r for m in mine[:2] for r in self.lines.near("up", view.line(m)[1] + off[0], 0.5)]
        x = [view.line(m)[1] + off[0] for m in mine[:2]]
        head = min((r[1] for r in lines if r[2] - r[1] > 20), default=view.sheet(0, top)[1])
        foot = max((r[2] for r in lines if r[2] - r[1] > 20), default=view.sheet(0, -w["bottom"])[1])
        by = view.by(d, 0)[0]
        up = view.by(0, -rise)[1]
        slope = abs(up / by) if by else 0
        band = (min(x) - EDGE, max(x) + EDGE)
        tip = head + slope * (max(x) - min(x)) + 1.5
        g = Group(change.what, [change.part])
        g.pieces.append(_slid((band[0], head - 1.5, band[1], tip), (by, up)))
        g.pieces.append(_slid((band[0], tip, band[1], foot + 1), (by, 0.0)))
        draft.groups.append(g)
        draft.moved.append((change, [(replace(m, what="face"), d) for m in mine[:2]]))

    def _roof_rise(self, along, at, d) -> float:
        """How much higher the roof is over the wall's new place, from the 3D's roof planes."""
        i = 0 if along == "x" else 2
        for r in self.before.get("roofs") or []:
            pts = r["points"]
            lo, hi = min(p[i] for p in pts), max(p[i] for p in pts)
            if lo <= at <= hi and hi > lo:
                a = [p[1] for p in pts if abs(p[i] - lo) < 0.05]
                b = [p[1] for p in pts if abs(p[i] - hi) < 0.05]
                if a and b:
                    return (sum(b) / len(b) - sum(a) / len(a)) / (hi - lo) * d
        return 0.0

    # -------- all of it

    def moves_on(self, view, out, found=None) -> None:
        """What each change of the 3D moves on this view, added to `out`."""
        out.moved, out.built = [], []
        found = sorted((c for c in (found or changes(self.before, self.after)) if c.draws), key=lambda c: c.kind != "opening")
        # before anything is carried along: a word in a counter is the counter's, whichever wall runs over it
        slid = [c for c in found if c.kind == "wall" and abs(c.slide) > EPS_FT] if view.kind == "plan" and not self.picture else []
        self._against = {c.part: beside.find(self, view, c, *self._band(view, c)) for c in slid}
        self._named |= {id(p) for things, _ in self._against.values() for t in things for p in t["words"]}
        for c in found:
            {"plan": self.plan, "elevation": self.elevation, "section": self.section}[view.kind](view, c, out)

    def draft(self, found) -> Draft:
        out = Draft(self.id, self.views)
        self.carried.clear()
        self._named.clear()
        self.moved_on_sides.clear()
        for view in self.views:
            self.moves_on(view, out, found)
            if out.moved and view.kind == "plan":
                (self._strings if self.picture else self._dimensions)(view, out.moved, out)
            if out.built and view.kind == "plan":
                sizes.draw(self, view, out.built, out)
        for moved in self.moved_on_sides:
            self._left_behind(*moved, out)
        return out


def _zones(lo, hi, lo2, hi2, e, part=0.3) -> list:
    """An opening cut in three along one side: each jamb with its frame moves whole, the middle takes up the change."""
    if abs(lo - lo2) < EPS_FT and abs(hi - hi2) < EPS_FT:
        return [(lo - e, hi + e, lo - e, hi + e)]
    if abs((hi2 - lo2) - (hi - lo)) < EPS_FT:
        return [(lo - e, hi + e, lo2 - e, hi2 + e)]
    z = part * min(hi - lo, hi2 - lo2)
    return [(lo - e, lo + z, lo2 - e, lo2 + z), (lo + z, hi - z, lo2 + z, hi2 - z), (hi - z, hi + e, hi2 - z, hi2 + e)]


def _minus(a, b) -> list:
    """The parts of box a that box b does not cover."""
    out = []
    x0, x1 = max(a[0], b[0]), min(a[2], b[2])
    if b[0] - a[0] > 0.05:
        out.append((a[0], a[1], b[0], a[3]))
    if a[2] - b[2] > 0.05:
        out.append((b[2], a[1], a[2], a[3]))
    if b[1] - a[1] > 0.05:
        out.append((x0, a[1], x1, b[1]))
    if a[3] - b[3] > 0.05:
        out.append((x0, b[3], x1, a[3]))
    return out


def _holds(a, b) -> bool:
    return a[0] <= b[0] + 0.5 and a[1] <= b[1] + 0.5 and a[2] >= b[2] - 0.5 and a[3] >= b[3] - 0.5


def _slants(mark):
    """(points, curved) of every curve in the mark, and of every straight step that is neither level nor plumb."""
    for a, b, curved in _strokes(mark):
        run = mark.pts[a:b]
        if curved:
            yield run, True
            continue
        for p, q in zip(run, run[1:]):
            if abs(p[0] - q[0]) > 0.3 and abs(p[1] - q[1]) > 0.3:
                yield [p, q], False


def _around(line) -> tuple:
    return min(line[0], line[2]), min(line[1], line[3]), max(line[0], line[2]), max(line[1], line[3])


def _slid(box, by) -> dict:
    return {"from": tuple(box), "to": (box[0] + by[0], box[1] + by[1], box[2] + by[0], box[3] + by[1])}


def _nudge(box, off) -> tuple:
    return box[0] + off[0], box[1] + off[1], box[2] + off[0], box[3] + off[1]


def _word(p, new, by) -> dict:
    b = p.box
    to = (b[0] + by[0], b[1] + by[1], b[2] + by[0], b[3] + by[1])
    return {"box": b, "old": p.text.strip(), "new": new, "by": by,
            "area": grown((min(b[0], to[0]), min(b[1], to[1]), max(b[2], to[2]), max(b[3], to[3])), 0.5 * p.size)}


def _spot(sheet, p) -> str:
    return f"({p[0] / sheet.width:.3f}, {p[1] / sheet.height:.3f})"
