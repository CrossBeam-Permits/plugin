"""What a redrawn page lost: the finished page beside the original, line by line.

    look_again(old, new)      # two pdfmarks.Sheet of the same page, before and after
    compare(old, new)         # two PDFs of the same plan set

A redraw takes lines away and draws others. When a box reaches too far, a wall stays without its fill, a
dimension loses an end, a line stops in the open. Nobody sees that in a list of moves, so the finished page is
read again, whoever drew it, and each such spot is named with its place:

    a wall that stands and has lost its fill
    a dimension's end mark whose line is gone
    a line that ran up to something and now stops in the open
    a short piece or a speck left of a line that was cut
    a white patch that cuts lines off
    a new number or note printed on a line, or on other words

It names what looks damaged. It does not know what was meant: Claude fixes each spot or says why it is right.
"""
from __future__ import annotations

import math
from statistics import median

from . import patch
from .angled import _box as _bounds
from .built import _runs, _strokes_of
from .patch import _around
from .pdfmarks import Sheet
from .pdfpage import PageError, count_pages, load
from .redraw import _at, clip, gray, grown, inside, merged, outside, overlap

#: Two places are the same place within this many points.
SAME = 0.6
#: What a line ends at may stand this far off, in points.
TOUCH = 1.0
#: A shorter rest of a cut line is a speck.
SPECK = 2.0
#: A line that goes on in dashes does so within this many points.
DASH = 20.0
#: Walls on a sheet are not thicker than this, in points.
THICK = 60.0
_CELL = 24.0


class _Page:
    """The lines a page shows, to be asked by place."""

    def __init__(self, sheet, covers=()):
        self.sheet, self.lines, self.straight = sheet, [], []
        self.order = order = {id(m): i for i, m in enumerate(sheet.marks)}
        self.covers = [(order[id(m)], m.box) for m in covers]
        for i, m in enumerate(sheet.marks):
            if m.kind != "line":
                continue
            whole = set(m.lines)
            for ln in dict.fromkeys(_strokes_of(m)):
                left = [ln]
                for at, box in self.covers:
                    left = outside(left, box) if at > i else left
                for part in left:
                    if math.dist(part[:2], part[2:]) > 0.05:
                        self.lines.append(part)
                        self.straight.append(ln in whole)
        self.fills = [(i, m.box) for i, m in enumerate(sheet.marks) if m.kind == "fill" and gray(m.pen[0]) != 1]
        self.solid = [box for _, box in self.fills]
        self.words = [p for p in sheet.phrases() if p.text.strip() and not any(
            inside(p.mid, box) and at > order[id(p.words[0])] for at, box in self.covers)]
        self.grid = _Grid([(ln, i) for i, ln in enumerate(self.lines)])
        self.keys = {_key(ln) for ln in self.lines}
        self.solids = _Grid([(b, i) for i, b in enumerate(self.solid)], boxes=True)

    def patched(self) -> list:
        """Where a new white patch takes a part of a line away and leaves the rest in the open."""
        out = []
        for at, box in self.covers:
            under = [m for m in self.sheet.marks[:at] if m.kind == "line" and overlap(m.box, box)]
            if any(self._cut_open(m, box) for m in under):
                out.append(box)
        for p in self.sheet.phrases():
            letters = _letters(p)
            for at, box in self.covers:
                if at > self.order[id(p.words[0])] and _meet(letters, box) and not all(inside(q, box) for q in _corners(letters)):
                    out.append(box)                         # a part of a word is gone and the rest is there
        return merged(out)

    def _cut_open(self, m, box) -> bool:
        """The patch takes a part of this mark and leaves an end of it in the open."""
        straight, strokes = set(m.lines), _strokes_of(m)
        curve = {_key(ln) for ln in strokes if ln not in straight}
        for ln in strokes:
            c, long = clip(ln, box), math.dist(ln[:2], ln[2:])
            if not c or (ln in straight and (c[1] - c[0]) * long < 1.0):
                continue
            way = (ln[2] - ln[0]) / long, (ln[3] - ln[1]) / long
            if any(0.02 < t < 0.98 and not self.ends_at(_at(ln, t), (sign * way[0], sign * way[1]), ln, box, curve)
                   for t, sign in ((c[0], 1), (c[1], -1))):
                return True
        return False

    def near(self, box) -> list:
        return [i for i in self.grid.at(box) if clip(self.lines[i], box)]

    def on(self, ln) -> list:
        """[(from, to)] in points along the line: where this page draws it, in however many parts."""
        long = math.dist(ln[:2], ln[2:])
        u = (ln[2] - ln[0]) / long, (ln[3] - ln[1]) / long
        out = []
        for i in self.grid.along(ln):
            a = [((x - ln[0]) * u[0] + (y - ln[1]) * u[1], abs((y - ln[1]) * u[0] - (x - ln[0]) * u[1]))
                 for x, y in (self.lines[i][:2], self.lines[i][2:])]
            if max(a[0][1], a[1][1]) < SAME:
                lo, hi = sorted((a[0][0], a[1][0]))
                if hi > 0 and lo < long:
                    out.append((max(lo, 0.0) - 0.05, min(hi, long) + 0.05))
        return out

    def ends_at(self, p, way, own, but=(), curve=()) -> bool:
        """Something stands where a line ends: another line, a solid mark such as an arrowhead, or a word it makes room for.
        curve: the keys of the short strokes of the curve the line is a part of."""
        room = grown((*p, *p), TOUCH)
        for i in self.near(room):
            if not _in_line(self.lines[i], own) and _key(self.lines[i]) not in curve:
                return True
        if any(overlap(self.solid[i], room) for i in self.solids.at(room)):
            return True
        for w in self.words:
            b = grown(w.box, 0.3 * w.size)
            if but and inside(w.mid, but):                  # the word on the patch that did the cutting
                continue
            if inside(p, b) or clip((*p, p[0] + way[0] * w.size, p[1] + way[1] * w.size), b):
                return True
        return False


class _Grid:
    def __init__(self, items, boxes=False):
        self.cells: dict = {}
        for ln, i in items:
            for c in self._box(ln) if boxes else self._cells(ln):
                self.cells.setdefault(c, []).append(i)

    @staticmethod
    def _box(b):
        return [(x, y) for x in range(int(b[0] // _CELL), int(b[2] // _CELL) + 1) for y in range(int(b[1] // _CELL), int(b[3] // _CELL) + 1)]

    @staticmethod
    def _cells(ln):
        n = max(1, math.ceil(2 * math.dist(ln[:2], ln[2:]) / _CELL))
        return dict.fromkeys((int((ln[0] + k / n * (ln[2] - ln[0])) // _CELL), int((ln[1] + k / n * (ln[3] - ln[1])) // _CELL)) for k in range(n + 1))

    def at(self, box) -> list:
        return list(dict.fromkeys(i for c in self._box(grown(box, _CELL / 2)) for i in self.cells.get(c, ())))

    def along(self, ln) -> list:
        return list(dict.fromkeys(i for x, y in self._cells(ln) for c in ((x + a, y + b) for a in (-1, 0, 1) for b in (-1, 0, 1)) for i in self.cells.get(c, ())))


def _key(ln):
    a, b = sorted(((round(ln[0], 1), round(ln[1], 1)), (round(ln[2], 1), round(ln[3], 1))))
    return a + b


def _in_line(a, b) -> bool:
    """Line a lies on the line b runs along."""
    long = max(math.dist(b[:2], b[2:]), 1e-9)
    ux, uy = (b[2] - b[0]) / long, (b[3] - b[1]) / long
    return all(abs((y - b[1]) * ux - (x - b[0]) * uy) < 0.3 for x, y in (a[:2], a[2:]))


def _joined(rows, by=0.0) -> list:
    out: list = []
    for a, b in sorted(rows):
        if out and a <= out[-1][1] + by:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _lost(a: _Page, b: _Page) -> list:
    """[(index of a's line, its length, [(from, to)] that b does not draw)]"""
    out = []
    for i, ln in enumerate(a.lines):
        if _key(ln) in b.keys:
            continue
        long = math.dist(ln[:2], ln[2:])
        gone = [r for r in _runs(0.0, long, b.on(ln)) if r[1] - r[0] > 0.4]
        if gone:
            out.append((i, long, gone))
    return out


def _part(ln, a, b) -> tuple:
    """The part of a line from a to b, both 0-1 of its length."""
    return *_at(ln, a), *_at(ln, b)


# ------------------------------------------------------------------ walls and their fill

class _Band:
    """Two parallel lines with strokes between them: a wall, or a part of one."""

    def __init__(self, ln, other):
        long = math.dist(ln[:2], ln[2:])
        self.p, self.u = ln[:2], ((ln[2] - ln[0]) / long, (ln[3] - ln[1]) / long)
        self.wide = self.to(other[:2])[1]
        self.old, self.new = [], []

    def to(self, p) -> tuple:
        x, y = p[0] - self.p[0], p[1] - self.p[1]
        return x * self.u[0] + y * self.u[1], y * self.u[0] - x * self.u[1]

    def at(self, s, c) -> tuple:
        return self.p[0] + s * self.u[0] - c * self.u[1], self.p[1] + s * self.u[1] + c * self.u[0]

    def is_of(self, a, b) -> bool:
        cs = [self.to(p)[1] for p in (a[:2], a[2:], b[:2], b[2:])]
        flat = lambda i, c: all(abs(v - c) < SAME for v in cs[i:i + 2])
        return flat(0, 0) and flat(2, self.wide) or flat(0, self.wide) and flat(2, 0)

    def span(self, ln) -> tuple:
        return tuple(sorted((self.to(ln[:2])[0], self.to(ln[2:])[0])))


def _faces(page, ln) -> tuple | None:
    """The two parallel lines a stroke of a wall's fill runs between."""
    long = math.dist(ln[:2], ln[2:])
    ends = []
    for p in (ln[:2], ln[2:]):
        ends.append([page.lines[i] for i in page.near(grown((*p, *p), SAME)) if page.straight[i] and not _in_line(page.lines[i], ln)
                     and math.dist(page.lines[i][:2], page.lines[i][2:]) > 1.2 * long])
    for a in ends[0]:
        for b in ends[1]:
            la, lb = math.dist(a[:2], a[2:]), math.dist(b[:2], b[2:])
            if abs((a[2] - a[0]) * (b[3] - b[1]) - (a[3] - a[1]) * (b[2] - b[0])) < 0.02 * la * lb and not _in_line(b, a):
                return (a, b) if la >= lb else (b, a)
    return None


def _bands(old, new, touched) -> list:
    out: list = []
    for page in (old, new):
        for i, ln in enumerate(page.lines):
            if not page.straight[i] or not 2 < math.dist(ln[:2], ln[2:]) < 1.6 * THICK or not touched(ln):
                continue
            pair = _faces(page, ln)
            if not pair:
                continue
            band = next((b for b in out if b.is_of(*pair)), None)
            if band is None:
                band = _Band(*pair)
                if not 2 < abs(band.wide) < THICK:
                    continue
                out.append(band)
            s = band.span(ln)
            if s[1] - s[0] > 0.2 * abs(band.wide):          # a line straight across is a jamb, no fill
                (band.old if page is old else band.new).append(s)
    return [b for b in out if len(b.old) + len(b.new) > 2]


def _bare(old, new, lost, touched) -> list:
    """The parts of a wall that still stand between two lines and have nothing in them, where the original had something."""
    out = []
    for band in _bands(old, new, touched):
        wide = abs(band.wide)
        strokes = sorted(set(round(a + b, 1) / 2 for a, b in (band.old if len(band.old) > 2 else band.new)))
        steps = [b - a for a, b in zip(strokes, strokes[1:]) if 0.5 < b - a < 4 * wide]
        apart = median(steps) if steps else wide
        ends = [v for s in band.old + band.new for v in s]
        lo, hi = min(ends) - 40 * wide, max(ends) + 40 * wide
        stands = []
        for c in (0.0, band.wide):
            face = (*band.at(lo, c), *band.at(hi, c))
            stands.append(_joined(((a + lo, b + lo) for a, b in new.on(face)), 0.3))
        both = [(max(a, c), min(b, d)) for a, b in stands[0] for c, d in stands[1] if min(b, d) > max(a, c)]
        room = lambda a, b, i=0.12: sum((band.at(s, c * band.wide) for s, c in ((a, i), (b, i), (b, 1 - i), (a, 1 - i))), ())
        for a, b in both:
            place = room(a, b)
            full = []
            for i in new.grid.at(_bounds(place)):
                c = clip(new.lines[i], place)
                if c:
                    s = band.span(_part(new.lines[i], *c))
                    full.append((s[0] - 0.8 * apart, s[1] + 0.8 * apart))
            full += [band.span(bx) for bx in new.solid if overlap(bx, _bounds(place)) and bx[2] - bx[0] > wide / 2]
            for s0, s1 in _runs(a, b, full):
                if s1 - s0 < max(wide, apart):
                    continue
                spot = room(s0, s1)
                if any(clip(old.lines[i], spot) and any(clip(_part(old.lines[i], g[0] / long, g[1] / long), spot) for g in gone)
                       for i, long, gone in lost):
                    out.append(_bounds(room(s0, s1, 0)))
    return out


def _emptied(old, new) -> list:
    """The parts of a wall filled solid that still stand between two lines and are not filled any more."""
    out = []
    for box in dict.fromkeys(old.solid):
        i = 0 if box[2] - box[0] > box[3] - box[1] else 1       # the axis the wall runs along
        lo, hi, near, far = box[i], box[i + 2], box[1 - i], box[3 - i]
        wide = far - near
        across = lambda b: min(b[3 - i], far) - max(b[1 - i], near) > wide / 2 and b[i] < hi and b[i + 2] > lo
        if not 2 < wide < THICK or hi - lo < 2 * wide:
            continue
        filled = [(k, (b[i], b[i + 2])) for k, b in new.fills if across(b)]
        gone = _runs(lo, hi, [span for _, span in filled])
        for at, b in new.covers:                            # a patch on the fill, where nothing was filled again on top
            if across(b):
                gone += _runs(max(b[i], lo), min(b[i + 2], hi), [span for k, span in filled if k > at])
        if not gone:
            continue
        faces = [_joined(new.on((lo, at, hi, at) if i == 0 else (at, lo, at, hi)), 0.3) for at in (near, far)]
        for a, b in gone:
            for s0, s1 in ((max(a, c + lo, e + lo), min(b, d + lo, f + lo)) for c, d in faces[0] for e, f in faces[1]):
                if s1 - s0 > wide:
                    out.append((s0, near, s1, far) if i == 0 else (near, s0, far, s1))
    return out


# ------------------------------------------------------------------ dimensions

class _Ticks(patch.SheetPatch):
    """The end marks of the dimensions, as `patch` finds them, on a page with no 3D beside it."""

    def __init__(self, page):
        self.sheet, self.page = page.sheet, page
        self._small_marks()

    def spots(self) -> list:
        return [(x, y) for rows in self._spots["across"].values() for x, y, worse in rows if not worse
                and not any(inside((x, y), b) for _, b in self.page.covers)]

    def _alike(self, spot, other) -> bool:
        """The marks on both spots are as large: the two ends of one dimension."""
        size = lambda s: [(b[2] - b[0], b[3] - b[1]) for b in self._ticks(s)]
        return any(abs(w - v) < 1.2 and abs(h - g) < 1.2 for w, h in size(spot) for v, g in size(other))

    def runs(self, spot, axes) -> set:
        """The ones of these axes along which a drawn line leads from this end mark to another one like it."""
        out = set()
        for i, axis in ((0, "across"), (1, "down")):
            if axis not in axes:
                continue
            at, line = spot[i], spot[1 - i]
            for way in (-1, 1):
                if not self._ticks_on(axis, line, *sorted((at + way * 4, way * math.inf))):
                    continue                                # no other mark that way: spares the long search below
                far = at + way * 900
                ln = (at, line, far, line) if i == 0 else (line, at, line, far)
                rows = self.page.on(ln)
                for w in self.page.words:
                    c = clip(ln, w.box)
                    if c:
                        rows.append((c[0] * 900 - 2 * w.size, c[1] * 900 + 2 * w.size))
                reach = next((b for a, b in _joined(rows, TOUCH) if a < 1.5), 0.0)
                if reach < 6:
                    continue
                lo, hi = sorted((at + way * 4, at + way * (reach + TOUCH)))
                room = sorted((at, at + way * (reach + 30)))
                sized = any(any(ch.isdigit() for ch in w.text) and abs(w.mid[1 - i] - line) < 1.6 * w.size and room[0] < w.mid[i] < room[1] for w in self.page.words)
                if sized and any(self._alike(spot, (v, line) if i == 0 else (line, v)) for v, _ in self._ticks_on(axis, line, lo, hi)):
                    out.add(axis)
        return out


def _ends_alone(old, new, lost) -> list:
    was, now, out = _Ticks(old), _Ticks(new), []
    before = was.spots()
    level: dict = {}
    for i, long, gone in lost:
        ln = old.lines[i]
        for k in (0, 1):
            if abs(ln[k] - ln[k + 2]) < SAME and long > 3:
                level.setdefault((k, round(ln[k])), []).append(ln[k])
            elif long < 3 * patch.TICK:                     # a small mark that went: perhaps the other end
                mid = (ln[k] + ln[k + 2]) / 2
                level.setdefault((k, round(mid)), []).append(mid)
    cut = lambda k, v: any(abs(at - v) < SAME for d in (-1, 0, 1) for at in level.get((k, round(v) + d), ()))
    for x, y in now.spots():
        ways = [axis for axis, k, v in (("across", 1, y), ("down", 0, x)) if cut(k, v)]
        if not ways:
            continue
        same = next((s for s in before if abs(s[0] - x) < SAME and abs(s[1] - y) < SAME), None)
        if same is None or not (had := was.runs(same, ways)):
            continue
        if had - now.runs((x, y), ways):
            out.append((x - 8, y - 8, x + 8, y + 8))
    return out


# ------------------------------------------------------------------ what is left of a line

def _loose_ends(a, b, lost, fresh, bare) -> tuple:
    """(open ends, short pieces, specks) of the lines that lost a part. fresh: the new page's own lines, by place."""
    open_, stubs, specks = [], [], []
    for i, long, gone in lost:
        ln = a.lines[i]
        if not a.straight[i] or long < SPECK:
            continue
        fill = long < 1.6 * THICK and _faces(a, ln)
        left = _runs(0.0, long, gone)
        if _dashed(left, long):
            continue
        for s0, s1 in left:
            if s1 - s0 < 0.2:
                continue
            rest = _part(ln, s0 / long, s1 / long)
            cut = [(s, sign, end) for s, sign, end in ((s0, -1, 0.0), (s1, 1, long)) if abs(s - end) > 0.3]
            held = any(clip(b.lines[k], grown((*p, *p), TOUCH)) for p in [_at(ln, s / long) for s, _, _ in cut] for k in fresh.at((*p, *p)))
            if not fill and s1 - s0 < min(12.0, 0.3 * long) and not held:
                longer = lambda k: _in_line(b.lines[k], rest) and math.dist(b.lines[k][:2], b.lines[k][2:]) > s1 - s0 + 1
                if not any(longer(k) for k in b.near(grown(_around(rest), 0.1))):      # no longer line runs through here
                    stubs.append(grown(_around(rest), 3.0))
                continue
            for s, sign, end in cut:
                p, to = _at(ln, s / long), (sign * (ln[2] - ln[0]) / long, sign * (ln[3] - ln[1]) / long)
                unseen = any(-0.3 < sign * (q - s) < 3 for piece in left for q in piece if q != s)      # a gap too small to see
                if unseen or _goes_on(b, ln, p, to, fresh) or b.ends_at(p, to, ln):
                    continue
                if s1 - s0 < SPECK:
                    specks.append(grown((*p, *p), 3.0))
                elif not fill and a.ends_at(_at(ln, end / long), to, ln) and not any(overlap(grown((*p, *p), 2.0), x) for x in bare):
                    open_.append(grown((*p, *p), 6.0))
    return open_, stubs, specks


def _dashed(left, long) -> bool:
    """A solid line that became a dashed one: pieces as long as each other, close together."""
    pieces = sorted(t - s for s, t in left if s > 0.3 and t < long - 0.3)
    return any(v - u < 0.5 for u, v in zip(pieces, pieces[1:])) and all(t - s < DASH for (_, s), (t, _) in zip(left, left[1:]))


def _goes_on(b, ln, p, to, fresh) -> bool:
    """The line goes on past p in dashes, or in a new piece."""
    gap = (*p, p[0] + to[0] * DASH, p[1] + to[1] * DASH)
    return any(_in_line(b.lines[k], ln) and clip(b.lines[k], grown(_around(gap), 0.5)) for k in fresh.along(gap))


# ------------------------------------------------------------------ all of it

def look_again(old, new) -> list:
    """[{"what", "box"}] every spot of the finished page that looks damaged, boxes 0-1 of the page."""
    white = lambda s: [m for m in s.marks if m.kind == "fill" and gray(m.pen[0]) == 1]
    known = [m.box for m in white(old)]
    masks = _Grid([(box, i) for i, box in enumerate(known)], boxes=True)
    a, b = _Page(old), _Page(new, [m for m in white(new) if not any(_close(known[i], m.box) for i in masks.at(m.box))])
    lost, came = _lost(a, b), _lost(b, a)
    reach = [grown(_around(_part(p.lines[i], g[0] / long, g[1] / long)), 1.0 + THICK)
             for p, rows in ((a, lost), (b, came)) for i, long, gone in rows for g in gone]
    zones = _Grid([(c, i) for i, c in enumerate(reach)], boxes=True)
    touched = lambda ln: any(overlap(reach[i], _around(ln)) for i in zones.at(_around(ln)))
    bare = _bare(a, b, lost, touched) + _emptied(a, b)
    open_, stubs, specks = _loose_ends(a, b, lost, _Grid([(b.lines[i], i) for i, _, _ in came]), [grown(box, 2.0) for box in bare])
    out = [(what, box) for what, boxes in (
        ("the wall stands here and has lost its fill", bare),
        ("this end mark of a dimension has lost its line, or the mark at the other end", merged(_ends_alone(a, b, lost))),
        ("a line that ran on here now stops in the open", merged(open_)),
        ("a short piece is left of a line that was taken away", merged(stubs)),
        ("a white patch cuts lines off here", b.patched()),
        ("a speck is left of a line that was cut", merged(specks, 12.0))) for box in boxes]
    size = lambda box: [round(min(max(v / (old.width, old.height)[k % 2], 0.0), 1.0), 4) for k, v in enumerate(box)]
    return [{"what": what, "box": size(box)} for what, box in out + _on_top(a, b)]


def in_short(spots) -> list:
    """The spots as a report prints them: each kind of damage once, with every place it was found."""
    rows: dict = {}
    for spot in spots:
        rows.setdefault(spot["what"], []).append(",".join(f"{v:.4f}" for v in spot["box"]))
    return [{"what": what, "at": at} for what, at in rows.items()]


def compare(old_path, new_path, pages=None) -> dict:
    """Two PDFs of one plan set, page by page: which pages changed, and what looks damaged on them."""
    total, now = count_pages(old_path), count_pages(new_path)
    if not pages and now != total:
        raise PageError(f"the original has {total} pages and the new set has {now}: name the pages that are in both at the same number with --pages")
    if wrong := [n for n in pages or () if not 1 <= n <= min(total, now)]:
        raise PageError(f"no page {', '.join(map(str, wrong))} in both sets: the original has {total} pages, the new set has {now}")
    changed, look, unread = [], [], []
    for n in pages or range(1, total + 1):
        try:
            a, b = Sheet(load(old_path, n)), Sheet(load(new_path, n))
        except PageError:
            unread.append(n)
            continue
        if not _same(a, b):
            changed.append(n)
            look += [{"page": n, **row} for row in in_short(look_again(a, b))]
    return {"look_again": look, "changed_pages": changed, **({"could_not_read": unread} if unread else {})}


def _close(p, q) -> bool:
    """The same numbers, but for what a PDF loses when it is written anew."""
    return len(p) == len(q) and all(abs(v - w) < 0.1 for v, w in zip(p, q))


def _same(a, b) -> bool:
    """Both pages draw the same marks in the same order, every point in its place."""
    flat = lambda m: [v for p in m.pts for v in p]
    return len(a.marks) == len(b.marks) and all(
        (m.kind, m.text, m.pen[:1], [op for op, _ in m.path]) == (n.kind, n.text, n.pen[:1], [op for op, _ in n.path]) and _close(flat(m), flat(n))
        for m, n in zip(a.marks, b.marks))


def _on_top(a, b) -> list:
    """New words that stand on a line or on other words."""
    spot = lambda w: (w.text.strip(), round(w.mid[0]), round(w.mid[1]))
    known = {(t, x + i, y + j) for t, x, y in map(spot, a.words) for i in (-1, 0, 1) for j in (-1, 0, 1)}
    crossed = lambda page, w: any(clip(page.lines[i], _letters(w)) for i in page.grid.at(w.box))
    out = []
    for w in b.words:
        if spot(w) in known:
            continue
        if crossed(b, w) and not any(crossed(a, o) for o in a.words if o.text.strip() == w.text.strip() and math.dist(o.mid, w.mid) < 120):
            out.append((f"{w.text.strip()!r} is printed on a line", w.box))
        elif any(o is not w and overlap(o.box, w.box) and _meet(_letters(o), _letters(w)) for o in b.words):
            out.append((f"{w.text.strip()!r} is printed on other words", w.box))
    return out


def _letters(w) -> tuple:
    """Where the letters themselves are: a box, or four corners when the word reads at an angle."""
    b, by, (tx, ty) = w.box, 0.2 * w.size, w.turn
    if min(abs(tx), abs(ty)) < 0.01:
        return b[0] + by, b[1] + by, b[2] - by, b[3] - by
    (x0, y0), (x1, y1) = w.pts
    x0, y0, x1, y1, up = x0 + by * tx, y0 + by * ty, x1 - by * tx, y1 - by * ty, 0.55 * w.size
    return x0, y0, x1, y1, x1 + ty * up, y1 - tx * up, x0 + ty * up, y0 - tx * up


def _corners(place) -> list:
    if len(place) == 4:
        place = (place[0], place[1], place[2], place[1], place[2], place[3], place[0], place[3])
    return list(zip(place[::2], place[1::2]))


def _meet(p, q) -> bool:
    """Two places, each a box or four corners, have a part in common."""
    if len(p) == len(q) == 4:
        return overlap(p, q)
    c = _corners(p)
    return inside(c[0], q) or inside(_corners(q)[0], p) or any(clip((*a, *b), q) for a, b in zip(c, c[1:] + c[:1]))
