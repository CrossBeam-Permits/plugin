"""The printed sizes around a wall, window or door that is new or gone, on another architect's floor plan.

A dimension line is read as a string: its ticks, and a number between each two. Where a part goes, its tick and witness
line go and the numbers on both sides of it become one. Where a window or door is new, the string of its wall gets a tick
at each of its sides. A size that ended nowhere else than at the part goes as a whole.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from . import built, patch, place
from .redraw import grown, overlap

ROOM = 1.5              # points kept free on both sides of a number


@dataclass
class _Size:
    a: float            # its two ticks, along the string
    b: float
    twins: list         # [(phrase, Printed)]: a metric sheet may print it twice


@dataclass
class _String:
    axis: str           # across | down
    line: float         # where the dimension line is
    sizes: list

    @property
    def stops(self) -> list:
        return [self.sizes[0].a, *(s.b for s in self.sizes)]

    def spot(self, at, line=None) -> tuple:
        line = self.line if line is None else line
        return (at, line) if self.axis == "across" else (line, at)

    def box(self, a, b, c, d) -> tuple:
        return (a, c, b, d) if self.axis == "across" else (c, a, d, b)


def _strings(sp, view) -> list:
    """The dimension strings of this view: sizes with ticks, end to end on one line."""
    found = []
    for twins in sp._twins():
        hit = sp.ends(view, *twins[0])
        if hit and hit[-1]:
            found.append((hit[0], round(hit[3], 1), hit[1], hit[2], twins))
    out = []
    for axis, line, a, b, twins in sorted(found, key=lambda f: f[:4]):
        last = next((s for s in reversed(out) if s.axis == axis and abs(s.line - line) < 0.6 and abs(s.sizes[-1].b - a) < 0.8), None)
        if last:
            last.sizes.append(_Size(last.sizes[-1].b, b, twins))
        else:
            out.append(_String(axis, line, [_Size(a, b, twins)]))
    return out


def draw(sp, view, changes, draft) -> None:
    """Set the strings right for these parts, each new or gone and drawn on this view. No string measures a wall at an angle."""
    changes = [c for c in changes if place.straight((c.old or c.new) if c.kind == "wall" else c.host)]
    strings = _strings(sp, view)
    denom = patch._denom([n for _, n in sp.lengths])
    size = lambda s: s.sizes[0].twins[0][0].size
    gone: list = [{} for _ in strings]
    new: list = [{} for _ in strings]
    for c in (c for c in changes if c.old):
        edges = built._edges(c.old, c.part) if c.kind == "wall" else built._jambs(c.host, c.old, c.part)
        for s, its in zip(strings, gone):
            for at in s.stops:
                by, part = sp._end_shift(view, [(c, [(e, 1.0) for e in edges])], s.axis, at, s.line, size(s))
                if by == "either":
                    draft.look.append(f"{c.what} ({c.part}): a size ends at {patch._spot(sp.sheet, s.spot(at))}, in line with it and with "
                                      "a part that stays. Say which it measures, and join the two sizes there when it measured this one")
                elif by:
                    its[at] = c.part
        for spot in _loose(sp, view, edges, strings):
            near = min((p for p, _ in sp.lengths), key=lambda p: math.dist(p.mid, spot), default=None)
            its = f", by the size {near.text.strip()}" if near and math.dist(near.mid, spot) < 3 * view.per_ft else ""
            draft.look.append(f"{c.what} ({c.part}): a tick at {patch._spot(sp.sheet, spot)}{its}, still marks where it was. Take that size out, "
                              "or set it again by hand")
    for c in (c for c in changes if c.new and c.kind == "opening"):
        off, edges = built._off(view, [c.host]), built._jambs(c.host, c.new, c.part)
        ats = sorted(view.line(e)[1] + off[view.line(e)[0] == "level"] for e in edges)
        k = _of_wall(sp, view, c, strings, ats, size)
        if k is None:
            draft.look.append(f"{c.what} ({c.part}): its place has no size yet. Add one (references/patch-sheets.md, section 4)")
            continue
        new[k[0]].update({at: (c.part, k[1]) for at in ats if all(abs(at - t) > 0.8 for t in strings[k[0]].stops)})
    for s, out, add in zip(strings, gone, new):
        on = [t for t, way in ((s.stops[0], -1), (s.stops[-1], 1)) if t in out and _runs_on(sp, s, t, way)]
        if on:
            draft.look.append(f"the sizes {_said(s.sizes)} end at {', '.join(dict.fromkeys(out.values()))}, and their line runs on at "
                              f"{patch._spot(sp.sheet, s.spot(on[0]))} to a number that was not read: set them again by hand")
        elif out or add:
            _again(sp, view, s, out, add, strings, denom, draft)


def _loose(sp, view, edges, strings) -> list:
    """The ticks in line with these edges and near them that are on no string: their number is not between them."""
    sp._small_marks()
    out = []
    for e in edges:
        way, at, lo, hi = view.line(e)
        axis, far = ("across" if way == "up" else "down"), patch.GAP_FT * view.per_ft
        for rows in sp._spots[axis].values():
            for x, line, worse in rows:
                if abs(x - at) < 0.8 and not worse and lo - far < line < hi + far and not lo - 1 < line < hi + 1 \
                        and not any(s.axis == axis and abs(s.line - line) < 1 and any(abs(t - x) < 1 for t in s.stops) for s in strings) \
                        and any(r[1] - 1 <= x <= r[2] + 1 for r in sp.lines.near("level" if way == "up" else "up", line, 0.6)):
                    out.append((x, line) if axis == "across" else (line, x))
    return [p for n, p in enumerate(out) if all(math.dist(p, q) > 2 for q in out[:n])]


def _of_wall(sp, view, c, strings, ats, size):
    """(the string that measures this wall's windows and doors, one of its ticks at such an opening), the nearest one."""
    stay = {o["id"] for o in sp.after["openings"]}
    twins = [e for o in sp.before["openings"] if o["wall"] == c.host["id"] and o["id"] in stay for e in built._jambs(c.host, o, o["id"])]
    way, _, lo, hi = view.line(built._jambs(c.host, c.new)[0])
    best = []
    for k, s in enumerate(strings):
        if (s.axis == "across") != (way == "up") or not s.stops[0] - 0.8 < ats[0] < ats[1] < s.stops[-1] + 0.8:
            continue
        like = [at for at in s.stops if sp._end_shift(view, [(replace(c, part="its"), [(e, 1.0) for e in twins])], s.axis, at, s.line, size(s))[0]]
        if like:
            best.append((max(lo - s.line, s.line - hi, 0), k, min(like, key=lambda t: abs(t - ats[0]))))
    return min(best)[1:] if best else None


def _again(sp, view, s, out, add, strings, denom, draft) -> None:
    """Draw the string once more from tick to tick wherever one of its ticks goes or comes."""
    parts = list(dict.fromkeys([*out.values(), *(p for p, _ in add.values())]))
    g = patch.Group("dimensions", parts)
    stops = s.stops
    stay = [t for t in stops if t not in out]
    said = []
    for t in out:
        _tick_out(sp, view, s, t, strings, g)
    for t, (_, like) in add.items():
        _tick_in(sp, view, s, like, t, g)
    lo, hi = (stay[0], stay[-1]) if len(stay) > 1 else (stops[-1], stops[0])
    for a, b in [(stops[0], lo), (hi, stops[-1])] if len(stay) > 1 else [(stops[0], stops[-1])]:     # nothing left to measure to
        lost = [z for z in s.sizes if z.a > a - 0.1 and z.b < b + 0.1]
        if lost:
            _line_out(sp, s, a, b, g)
            g.words += [patch._word(p, "", (0.0, 0.0)) for z in lost for p, _ in z.twins]
            said.append(f"{_said(lost)} taken out")
    for a, b in zip(stay, stay[1:]):
        olds = [z for z in s.sizes if z.a > a - 0.1 and z.b < b + 0.1]
        cuts = [a, *sorted(t for t in add if a < t < b), b]
        if len(olds) > 1 or len(cuts) > 2:
            said.append(_between(sp, view, s, olds, cuts, denom, g, draft))
    draft.groups.append(g)
    draft.look.append(f"sizes set again for {', '.join(parts)}: {'; '.join(said)}. Look that each still says what the sheet needs")


def _runs_on(sp, s, at, way) -> bool:
    """The dimension line goes on past its last tick, so another size follows there."""
    past = at + way * 2 * patch.TICK
    return any(abs(r[0] - s.line) < 1.5 and r[1] <= past <= r[2] for r in getattr(sp.lines, "level" if s.axis == "across" else "up"))


def _said(sizes) -> str:
    return ", ".join(z.twins[0][0].text.strip() for z in sizes)


def _between(sp, view, s, olds, cuts, denom, g, draft) -> str:
    """The sizes from one tick that stays to the next are printed again."""
    spans = list(zip(cuts, cuts[1:]))
    wide = max(range(len(spans)), key=lambda k: spans[k][1] - spans[k][0])
    twins = [[z.twins[n] for z in olds] for n in range(min(len(z.twins) for z in olds))]
    # two units side by side say the same length: millimeters add up, and each one is turned into feet by itself
    rule = next((row for row in twins if all(m.metric for _, m in row)), twins[0])
    step = 304.8 if rule[0][1].metric else 12 * denom
    long = [round((b - a) / view.per_ft * step) / step for a, b in spans]
    # the widest one takes what the others leave, so that they still add up to what the sheet printed
    long[wide] = sum(m.ft for _, m in rule) - sum(v for k, v in enumerate(long) if k != wide)
    said, gaps = [], {}
    for n, row in enumerate(twins):
        free = list(row)
        for k, (a, b) in enumerate(spans):
            i = 0 if s.axis == "across" else 1
            p, m = min(free or row, key=lambda t: abs(t[0].mid[i] - (a + b) / 2))
            text = m.write(long[k], denom)
            its = next(z for z in olds if any(q is p for q, _ in z.twins))
            near = _gap(sp, s, p, its)
            half = (p.box[i + 2] - p.box[i]) * len(text) / len(p.text.strip()) / 2
            to = [p.mid[0], p.mid[1]]
            to[i] = (a + b) / 2 + (p.mid[i] - (its.a + its.b) / 2 if abs(p.mid[i] - (its.a + its.b) / 2) < 3 else 0)
            if near is not None and 2 * (half + ROOM) < b - a:
                gaps[k] = max(gaps.get(k, 0), half + near), to[i]
            elif 2 * half > b - a - 1:                  # no room between its ticks: beside them, away from the house
                to[1 - i] += _away(sp, view, s) * (1.3 if near is not None else 1.1) * p.size
            else:
                to[i] = _clear_of_lines(sp, s, to, half, a, b)
            by = (to[0] - p.mid[0], to[1] - p.mid[1])
            word = patch._word(p, text, by)
            box = tuple(v + by[j % 2] for j, v in enumerate(p.box))
            mine = [q for z in olds for q, _ in z.twins]
            hit = [q.text.strip() for q in sp.phrases if not any(q is x for x in mine) and overlap(q.box, grown(box, -0.5))]
            if hit:
                draft.look.append(f"the size {text} at {patch._spot(sp.sheet, to)} is printed over {', '.join(hit)}: move one of them")
            if free:
                free = [t for t in free if t[0] is not p]
                g.words.append(word)
            else:
                g.rows.append({"from": grown(p.box, 0.2), "to": grown(box, 0.2), "words": {p.text.strip(): text}})
            if n == 0:
                said.append(text)
        g.words += [patch._word(p, "", (0.0, 0.0)) for p, _ in free]
    if any(_gap(sp, s, z.twins[0][0], z) is not None for z in olds):
        like = _line_out(sp, s, cuts[0], cuts[-1], g)
        lines = []
        for k, (a, b) in enumerate(spans):
            half, mid = gaps.get(k, (0, 0))
            lines += [(a, mid - half), (mid + half, b)] if half else [(a, b)]
        g.adds.append({"like": like, "lines": [[*s.spot(a), *s.spot(b)] for a, b in lines if b - a > 0.3]})
    return f"{_said(olds)} is now {', '.join(said)}"


def _clear_of_lines(sp, s, to, half, a, b) -> float:
    """Where the middle of a number goes between its two ticks: a little aside when another string's witness line runs
    through it."""
    i = 0 if s.axis == "across" else 1
    over = [r[0] for r in getattr(sp.lines, "up" if i == 0 else "level") if a + 0.8 < r[0] < b - 0.8 and r[1] < to[1 - i] < r[2]]
    if not any(abs(at - to[i]) < half for at in over):
        return to[i]
    stops = [a, *sorted(over), b]
    room = [(lo + half + 0.5, hi - half - 0.5) for lo, hi in zip(stops, stops[1:]) if hi - lo > 2 * half + 1]
    best = min((min(max(to[i], lo), hi) for lo, hi in room), key=lambda at: abs(at - to[i]), default=to[i])
    return best if abs(best - to[i]) < 0.6 * half else to[i]


def _gap(sp, s, p, size):
    """How far the dimension line stops from the number, or None when it runs on beside it."""
    i = 0 if s.axis == "across" else 1
    rows = [r for r in getattr(sp.lines, "level" if i == 0 else "up") if abs(r[0] - s.line) < 0.6 and r[2] > size.a + 0.5 and r[1] < size.b - 0.5]
    if not rows or any(r[1] < p.box[i] + 1 and r[2] > p.box[i + 2] - 1 for r in rows):
        return None
    left = max((r[2] for r in rows if r[2] < p.mid[i]), default=p.box[i] - ROOM)
    right = min((r[1] for r in rows if r[1] > p.mid[i]), default=p.box[i + 2] + ROOM)
    return max(ROOM, min(p.box[i] - left, right - p.box[i + 2]))


def _away(sp, view, s) -> int:
    """The side of the string that lies away from the house: -1 | 1."""
    mid = (view.bounds[1] + view.bounds[3]) / 2 if s.axis == "across" else (view.bounds[0] + view.bounds[2]) / 2
    return 1 if s.line > mid else -1


def _line_out(sp, s, a, b, g) -> list:
    """The dimension line goes between two ticks. Returns one of its own pieces, for its pen."""
    way = "level" if s.axis == "across" else "up"
    g.cuts.append({"box": s.box(a, b, s.line - 0.4, s.line + 0.4), "run": way})
    i = 0 if way == "level" else 1
    rows = [ln for _, ln in sp._by_line(way, s.line, a, b) if abs(ln[1 - i] - s.line) < 0.6 and ln[i + 2] > a and ln[i] < b]
    return list(max(rows, key=lambda ln: ln[i + 2] - ln[i]))


def _witness(sp, view, s, at) -> list:
    """[(where, from, to)] of the lines that lead to a tick, with the short end some offices draw past it."""
    way, i, out = ("up", 1, []) if s.axis == "across" else ("level", 0, [])
    for r in sp.lines.near(way, at, 0.4):
        if r[1] - 1.5 * patch.TICK <= s.line <= r[2] + 1.5 * patch.TICK and r[2] - r[1] > 4 and not sp._is_part(view, way, r):
            ends = [ln for _, ln in sp._by_line(way, r[0], r[1] - 0.6, r[2] + 0.6) if abs(ln[1 - i] - r[0]) < 0.1 and ln[i + 2] - ln[i] < 1.5 * patch.TICK]
            out.append((r[0], min([r[1], *(ln[i] for ln in ends)]), max([r[2], *(ln[i + 2] for ln in ends)])))
    return out


def _tick_out(sp, view, s, at, strings, g) -> None:
    g.drops += [{"box": grown(b, 0.1)} for b in sp._ticks(s.spot(at))]
    for r in _witness(sp, view, s, at):
        # a line that also ends another string stays for that one
        if not any(o is not s and o.axis == s.axis and r[1] - 1 <= o.line <= r[2] + 1 and any(abs(t - at) < 0.8 for t in o.stops) for o in strings):
            g.cuts.append({"box": s.box(r[0] - 0.4, r[0] + 0.4, r[1] - 0.6, r[2] + 0.6), "run": "up" if s.axis == "across" else "level"})


def _tick_in(sp, view, s, like, at, g) -> None:
    by = s.spot(at - like, 0.0)
    g.copies += [{k: tuple(v) for k, v in patch._slid(grown(b, 0.1), by).items()} for b in sp._ticks(s.spot(like))]
    for r in _witness(sp, view, s, like):
        g.adds.append({"like": [*s.spot(r[0], r[1]), *s.spot(r[0], r[2])], "lines": [[*s.spot(at, r[1]), *s.spot(at, r[2])]]})
