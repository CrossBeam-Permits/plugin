"""Move parts of a sheet someone else drew: the `redraw` change of `permitkit revise`.

A redraw is a list of plain moves in sheet points, top left origin (revise.json gives 0-1 fractions):

    wipes    [{"box": box, "paper": [r, g, b]}]   in a picture: `box` becomes bare paper, 0-1 colors (white when left out)
    pieces   [{"from": box, "to": box}]    what is inside `from` lands on `to`, moved or stretched. `tip`: it is the end of a wall.
             `keep`: the boxes of marks in it that stay,
             also in cuts, fills and copies: a grid line or a fire line that runs on through a wall
             `slant`: a line that ends in it follows with that end, also one that then points another way: the cross in a shower
    cuts     [{"box": box, "within": box}] lines are cut away inside `box` (only marks that lie in `within`).
             `run`: "level" or "up", the way a wall runs: only lines between its two sides, so what crosses the wall stays.
             "in": only lines that lie wholly inside
    fills    [{"box": box, "from": box, "within": box}]   `box` is filled with a copy of the lines at `from`
             `slant`: only its slanted lines, the hatch
    adds     [{"lines": [line], "like": line}]   new lines [x0, y0, x1, y1], in the pen of the sheet's own line at `like`
    drops    [{"box": box}]                what lies wholly inside is taken out: a door's swing, a tag's bubble
    copies   [{"from": box, "to": box}]    what lies wholly inside `from` is drawn once more at `to`, stretched when that is wider
    words    [{"box": box, "old": "4'-6\\"", "new": "5'-0\\"", "by": [dx, dy]}]
    rows     [{"from": box, "to": box, "words": {"B": "E"}}]   a schedule row, drawn again with other words

Lines are moved by their ends: an end inside a piece moves, an end outside stays, so a wall slides and the walls
that meet it follow, in the architect's own pens. A picture (a scan, a rendered elevation) is cut and slid
instead. A word is set again in the sheet's own font, so the old number is gone from the file.

A place in cuts, fills, drops and copies can stand at an angle: `corners` [x0, y0, x1, y1, x2, y2, x3, y3], and
`from_corners` for what is copied from. `trim`: a fill stops at the sides of these corners. The first side runs along the wall. `box`, `from` and `to` are then around them.

`redraw(sheet, plan)` answers the changed page and what it did: marks moved, words changed, words its font has
no letters for (revise prints those itself), and every mark that would change outside the boxes given.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace

from .pdfmarks import Sheet, paper_bytes, path_bytes, segment_bytes, show_bytes, tile_bytes

EPS = 0.02
#: A picture this many points wide and tall is a drawing, not a logo or a texture swatch.
PICTURE = 60.0
_CURVES = (b"c", b"v", b"y")


def inside(p, b) -> bool:
    if len(b) == 8:
        return all(d >= -EPS for d in _depths(p, b))
    return b[0] - EPS <= p[0] <= b[2] + EPS and b[1] - EPS <= p[1] <= b[3] + EPS


def _depths(p, b) -> list:
    """How far a point lies inside each side of a place given by its four corners."""
    q = list(zip(b[::2], b[1::2]))
    turn = 1 if sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1])) > 0 else -1
    return [turn * ((x1 - x0) * (p[1] - y0) - (y1 - y0) * (p[0] - x0)) / max(math.dist((x0, y0), (x1, y1)), 1e-9)
            for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1])]


def corners(d, name="corners"):
    """A cut's, a fill's or a copy's place at an angle, as the box's own corners when it has none."""
    b = d.get(name) or d[{"corners": "to" if "to" in d else "box", "from_corners": "from"}[name]]
    return tuple(b) if len(b) == 8 else (b[0], b[1], b[2], b[1], b[2], b[3], b[0], b[3])


def turned_to(p, a, b) -> tuple:
    """The point that lies in the corners b as p lies in the corners a."""
    ux, uy, vx, vy = a[2] - a[0], a[3] - a[1], a[6] - a[0], a[7] - a[1]
    x, y, area = p[0] - a[0], p[1] - a[1], ux * vy - uy * vx
    u, v = (x * vy - y * vx) / area, (ux * y - uy * x) / area
    return tuple(b[k] + u * (b[2 + k] - b[k]) + v * (b[6 + k] - b[k]) for k in (0, 1))


def grown(b, by) -> tuple:
    return b[0] - by, b[1] - by, b[2] + by, b[3] + by


def overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def clip(line, b):
    """The part of (x0, y0, x1, y1) inside the box as (start, end) shares of the line, or None."""
    x0, y0, x1, y1 = line
    a, z = 0.0, 1.0
    if len(b) == 8:
        for d0, d1 in zip(_depths((x0, y0), b), _depths((x1, y1), b)):
            if d0 < 0 and d1 < 0:
                return None
            if (d0 < 0) != (d1 < 0):
                a, z = (max(a, d0 / (d0 - d1)), z) if d0 < 0 else (a, min(z, d0 / (d0 - d1)))
        return (a, z) if z - a > 1e-6 else None
    for d, lo, hi, v in ((x1 - x0, b[0], b[2], x0), (y1 - y0, b[1], b[3], y0)):
        if abs(d) < 1e-9:
            if not lo <= v <= hi:
                return None
        else:
            s, e = sorted(((lo - v) / d, (hi - v) / d))
            a, z = max(a, s), min(z, e)
    return (a, z) if z - a > 1e-6 else None


def merged(boxes, by=0.0) -> list:
    """The boxes, with those that touch within `by` taken together."""
    out: list = []
    for b in boxes:
        while (hit := next((o for o in out if overlap(grown(o, by), b)), None)):
            out.remove(hit)
            b = min(b[0], hit[0]), min(b[1], hit[1]), max(b[2], hit[2]), max(b[3], hit[3])
        out.append(b)
    return out


def _at(line, t):
    return line[0] + t * (line[2] - line[0]), line[1] + t * (line[3] - line[1])


def outside(lines, b) -> list:
    """The lines with what is inside the box cut away."""
    out = []
    for ln in lines:
        c = clip(ln, b)
        if c is None:
            out.append(ln)
            continue
        least = 1.0 / max(math.dist(ln[:2], ln[2:]), 1e-9)      # a shorter rest prints as a dot
        if c[0] > least:
            out.append((*ln[:2], *_at(ln, c[0])))
        if c[1] < 1 - least:
            out.append((*_at(ln, c[1]), *ln[2:]))
    return out


def uncovered(lines, i, covers) -> list:
    """What is left of the lines of mark number i under the covers [(mark number, box)] that are drawn later."""
    for at, box in covers:
        lines = outside(lines, box) if at > i else lines
    return lines


class _Piece:
    def __init__(self, d):
        self.a, self.b = tuple(d["from"]), tuple(d["to"])
        a, b = self.a, self.b
        self.sx, self.sy = (b[2] - b[0]) / (a[2] - a[0]), (b[3] - b[1]) / (a[3] - a[1])
        self.pens = [tuple(c) for c in d["pens"]] if d.get("pens") else None
        self.whole = bool(d.get("whole"))                   # takes only what lies wholly inside: a tick, a tag's bubble
        self.keep = [tuple(b) for b in d.get("keep") or ()]  # marks in it, by their boxes, that belong to something else
        self.slant = bool(d.get("slant"))
        self.tip = bool(d.get("tip"))                       # the end of a wall: another wall's end may lie on the same corner
        self.even = abs(self.sx - self.sy) < 1e-6           # grows both ways alike, so an arc stays an arc
        self.turn = (corners(d, "from_corners"), corners(d)) if d.get("corners") else None

    def takes(self, mark) -> bool:
        return (self.pens is None or any(_near_color(mark.pen[0], c) for c in self.pens)) and \
            not _one_of(mark, self.keep)

    def put(self, p):
        return self.b[0] + (p[0] - self.a[0]) * self.sx, self.b[1] + (p[1] - self.a[1]) * self.sy

    def shift(self, p):
        q = self.put(p)
        return q[0] - p[0], q[1] - p[1]


def _one_of(mark, boxes) -> bool:
    return any(all(abs(p - q) < 0.1 for p, q in zip(mark.box, b)) for b in boxes or ())


def _in(mark, part) -> bool:
    """A cut or a fill reaches this mark: it lies in `within` and is none of `keep`."""
    return not _one_of(mark, part.get("keep")) and (part.get("within") is None or all(inside(q, grown(part["within"], 0.3)) for q in mark.pts))


def gray(color) -> float | None:
    """How light a gray is, 0 black to 1 white; None for a color."""
    if len(color) == 1:
        return color[0]
    if len(color) == 3 and max(color) - min(color) < 0.02:
        return color[0]
    if len(color) == 4 and max(color[:3]) < 0.02:
        return 1 - color[3]
    return None


def _near_color(a, b) -> bool:
    ga, gb = gray(a), gray(b)
    if ga is not None and gb is not None:
        return abs(ga - gb) < 0.02
    return len(a) == len(b) and all(abs(x - y) < 0.02 for x, y in zip(a, b))


def _strokes(mark) -> list:
    """The mark's path in parts that are drawn without lifting the pen: [(first point, after the last, curved)]."""
    out, i, start, curved = [], 0, 0, False
    for op, nums in mark.path:
        if op in (b"m", b"re") and i > start:
            out.append((start, i, curved))
            start, curved = i, False
        curved = curved or op in _CURVES
        i += 2 if op == b"re" else len(nums) // 2
    if i > start:
        out.append((start, i, curved))
    return out


def _moved(mark, pieces, stays=None) -> list:
    """The mark's points after the pieces. `stays` gathers the lines that only end in a piece and stay."""
    pts = list(mark.pts)
    mine = sorted((p for p in pieces if p.takes(mark)), key=lambda p: not p.whole)
    for a, b, curved in _strokes(mark):
        run = mark.pts[a:b]
        slant = next((p for p in mine if p.slant and any(inside(q, p.a) for q in run)), None)
        if slant and not curved:
            pts[a:b] = [slant.put(q) if inside(q, slant.a) else q for q in run]
            continue
        # the first piece that has any of it says: a line that ends in two jambs is theirs, not their wall's
        first = next((p for p in mine if (all if p.whole else any)(inside(q, p.a) for q in run)), None)
        if first and first.tip:         # at a corner where two walls get shorter, each takes its own end line
            first = next((p for p in mine if p.tip and all(inside(q, p.a) for q in run)), first)
        whole = first if first and all(inside(q, first.a) for q in run) else None
        if whole is not None:
            if whole.even:
                pts[a:b] = [whole.put(q) for q in run]
            else:                       # inside a stretched piece: a mullion keeps its size and moves along
                xs, ys = [q[0] for q in run], [q[1] for q in run]
                dx, dy = whole.shift(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
                sx = whole.sx if max(xs) - min(xs) > 0.8 * (whole.a[2] - whole.a[0]) else None
                sy = whole.sy if max(ys) - min(ys) > 0.8 * (whole.a[3] - whole.a[1]) else None
                pts[a:b] = [(whole.put(q)[0] if sx else q[0] + dx, whole.put(q)[1] if sy else q[1] + dy) for q in run]
            continue
        if curved or len(run) > 4 and not all(_level(p, q) for p, q in zip(run, run[1:])):
            continue                    # a bubble or an arc half in the box is not part of what moves
        for i in range(a, b):
            piece = next((p for p in mine if not p.whole and inside(mark.pts[i], p.a)), None)
            if piece is not None and piece.tip and len(run) == 2:       # and each wall's face goes along itself
                other = run[1 - (i - a)]
                piece = next((p for p in mine if p.tip and inside(mark.pts[i], p.a) and not _bent((mark.pts[i], other), (p.put(mark.pts[i]), other))), piece)
            if piece is not None:
                pts[i] = piece.put(mark.pts[i])
        if any(_bent(run[i:i + 2], pts[a + i:a + i + 2]) for i in range(len(run) - 1)):
            if stays is not None and len(run) == 2:     # a line that only ends here and runs another way
                stays.append((*run[0], *run[1]))
            pts[a:b] = run
    return pts


def _bent(before, after) -> bool:
    """The line would point another way: a stretch along itself or a slide keeps its direction."""
    (x0, y0), (x1, y1) = before
    (x2, y2), (x3, y3) = after
    long = math.dist(*before) * math.dist(*after)
    return long > 0 and abs((x1 - x0) * (y3 - y2) - (y1 - y0) * (x3 - x2)) > 0.02 * long


def _level(p, q) -> bool:
    return abs(p[0] - q[0]) < 0.05 or abs(p[1] - q[1]) < 0.05


def _near_point(p) -> tuple:
    return round(p[0]), round(p[1])


def _tick_at(mark, lines) -> bool:
    """A small slanted mark drawn across a line that stays."""
    b = mark.box
    w, h = b[2] - b[0], b[3] - b[1]
    x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    spot = (x - 0.6, y - 0.6, x + 0.6, y + 0.6)
    return 1 < min(w, h) and max(w, h) < 16 and any(clip(ln, spot) for ln in lines)


def _phrase_edits(p, w, notes):
    """[(mark, change for show_bytes)] that print w["new"] where phrase p stands."""
    new = w.get("new", w["old"])
    dx, dy = w.get("by") or (0.0, 0.0)
    first = p.words[0]
    lacks = first.show.font.lacks(new) if first.show.font.readable else new
    if new != w["old"] and lacks:
        mid = p.mid
        notes["typed"].append({"text": new, "at": (mid[0] + dx, mid[1] + dy), "size": p.size, "turn": p.turn,
                               "bold": "bold" in first.show.font.name.lower(), "why": f"the sheet's font has no {lacks!r}"})
        new = ""
    if new == w["old"]:
        return [(m, (m.span, None, (dx, dy), False)) for m in p.words]
    # the first word prints the whole new text, centered on the old phrase
    length = lambda a, b: ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
    lead = (length(*p.pts) - length(*first.pts)) / 2
    out = [(first, (first.span, new, (dx + lead * p.turn[0], dy + lead * p.turn[1]), True))]
    return out + [(m, (m.span, "", (0.0, 0.0), False)) for m in p.words[1:]]


def redraw(sheet: Sheet, plan: dict) -> tuple:
    """(the changed page, what was done). `plan` holds pieces, cuts, fills, words, rows and the `boxes` they may touch."""
    pieces = [_Piece(d) for d in plan.get("pieces", ()) if not d.get("picture")]
    cuts, fills, rows = plan.get("cuts", ()), plan.get("fills", ()), plan.get("rows", ())
    adds, drops, copies = plan.get("adds", ()), plan.get("drops", ()), [_Piece(d) for d in plan.get("copies", ())]
    done = {"moved": 0, "cut": 0, "filled": 0, "words": [], "typed": [], "rows": 0, "added": 0, "dropped": 0, "pictures": 0, "hidden": 0, "missing": [], "outside": []}
    edits: dict = {}
    words: dict = {}
    phrases = sheet.phrases()
    allowed = [grown(b, 1.0) for b in plan["boxes"]]

    def check(mark, before, after):
        for a, b in zip(before, after):
            if a != b and not (any(inside(a, x) for x in allowed) and any(inside(b, x) for x in allowed)):
                done["outside"].append([round(v, 1) for v in (*a, *b)])

    followed = []                       # white boxes under words that move with them
    for w in plan.get("words", ()):
        if w.get("size"):               # printed in a picture: covered, and set again by the kit's own font
            b, (dx, dy) = w["box"], w.get("by") or (0.0, 0.0)
            turn = (0.0, -1.0) if w.get("upright") else (1.0, 0.0)
            done["typed"].append({"text": w.get("new", w["old"]), "at": ((b[0] + b[2]) / 2 + dx, (b[1] + b[3]) / 2 + dy),
                                  "size": w["size"], "turn": turn, "bold": bool(w.get("bold")), "cover": None if w.get("paper") else b, "why": "printed in a picture"})
            done["words"].append([w["old"], w.get("new", w["old"])])
            continue
        same = (p for p in phrases if p.text.strip() == w["old"].strip())
        if w.get("box"):
            hit = [p for p in same if inside(p.mid, grown(w["box"], 1.0))]
        else:
            hit = [p for p in same if inside(w["at"], grown(p.box, 4.0))]
        if len(hit) != 1:
            done["missing"].append({"old": w["old"], "found": len(hit)})
            continue
        for mark, change in _phrase_edits(hit[0], dict(w, old=w["old"].strip()), done):
            words.setdefault(mark.where, (mark.show, []))[1].append(change)
        if any(w.get("by") or ()):
            followed.append((grown(hit[0].box, 0.4 * hit[0].size), tuple(w["by"])))
        done["words"].append([w["old"], w.get("new", w["old"])])

    # A dimension that ends here and does not move keeps its tick.
    stays: list = []
    drawn = {id(m): _moved(m, pieces, stays) for m in sheet.marks if m.kind in ("line", "fill")}
    # What closes a curve that stays (the back of a toilet's tank against the wall) stays with it too.
    held = {_near_point(q) for m in sheet.marks if m.kind == "line" for a, b, curved in _strokes(m)
            if curved and drawn[id(m)][a:b] == m.pts[a:b] for q in (m.pts[a], m.pts[b - 1])}
    new_lines = _in_pens(sheet, adds, done)
    for mark in sheet.marks:
        if mark.kind in ("line", "fill"):
            pts = drawn[id(mark)]
            again = b"\n".join(_copied(mark, copies))
            if any(all(inside(q, d.get("corners") or d["box"]) for q in mark.pts) for d in drops):
                edits[mark.where] = again or b"n"
                done["dropped"] += 1
                continue
            if pts != mark.pts and _tick_at(mark, stays) and not any(p.whole and p.takes(mark) and all(inside(q, p.a) for q in mark.pts) for p in pieces):
                pts = mark.pts
            if pts != mark.pts and len(pts) == 2 and all(_near_point(q) in held for q in mark.pts):
                pts = mark.pts
            if mark.kind == "fill" and pts == mark.pts:
                by = next((by for b, by in followed if all(inside(q, b) for q in mark.pts)), None)
                if by:
                    pts = [(x + by[0], y + by[1]) for x, y in mark.pts]
            data = None
            straight = mark.paint == b"S" and all(op in (b"m", b"l") for op, _ in mark.path)
            if pts != mark.pts:
                check(mark, mark.pts, pts)
                data = path_bytes(mark, pts)
                done["moved"] += 1
            elif straight and cuts:
                kept = lines = mark.lines
                for c in cuts:
                    if _in(mark, c):
                        kept = [ln for old in kept for ln in (outside([old], c.get("corners") or c["box"]) if _cuts(c, old) else [old])]
                if kept != lines:
                    data = segment_bytes(mark, kept)
                    done["cut"] += 1
            extra = list(new_lines.get(id(mark), ()))
            done["added"] += len(extra)
            if straight:
                for f in fills:
                    if _in(mark, f):
                        a, b = corners(f, "from_corners"), corners(f)
                        for ln in mark.lines:
                            c = clip(ln, f["from"]) if not (f.get("slant") and _level(ln[:2], ln[2:])) else None
                            if c:
                                put = (*turned_to(_at(ln, c[0]), a, b), *turned_to(_at(ln, c[1]), a, b))
                                c = clip(put, f["trim"]) if f.get("trim") else (0.0, 1.0)
                                if c:
                                    extra.append((*_at(put, c[0]), *_at(put, c[1])))
            if extra:
                data = (data if data is not None else path_bytes(mark, mark.pts)) + b"\n" + segment_bytes(mark, extra)
                done["filled"] += len(extra) - len(new_lines.get(id(mark), ()))
            if again:
                data = (data if data is not None else path_bytes(mark, mark.pts)) + b"\n" + again
                done["added"] += 1
            for r in rows:
                if r.get("lines") and all(inside(q, r["from"]) for q in mark.pts):
                    dx, dy = r["to"][0] - r["from"][0], r["to"][1] - r["from"][1]
                    data = (data if data is not None else path_bytes(mark, mark.pts)) + b"\n" + path_bytes(mark, [(x + dx, y + dy) for x, y in mark.pts])
            if data is not None:
                edits[mark.where] = data

    _redraw_pictures(sheet, plan, edits, done)
    for r in rows:
        dx, dy = r["to"][0] - r["from"][0], r["to"][1] - r["from"][1]
        swap = {k.strip(): v for k, v in (r.get("words") or {}).items()}
        used = set()
        for p in phrases:
            if not inside(p.mid, r["from"]):
                continue
            old = p.text.strip()
            used.add(old)
            for mark, change in _phrase_edits(p, {"old": old, "new": swap.get(old, old), "by": (dx, dy)}, done):
                words.setdefault(mark.where, (mark.show, []))
                edits.setdefault(("copy", mark.where), []).append(change)
        done["rows"] += 1
        done["missing"] += [{"old": k, "found": 0} for k in swap if k not in used]

    out = [(k, v) for k, v in edits.items() if k[0] != "copy"]
    for where, (show, changes) in words.items():
        out.append((where, show_bytes(show, changes, edits.get(("copy", where), []))))
    done["outside"] = done["outside"][:20]
    return sheet.edited(out), done


def _cuts(cut, line) -> bool:
    """The cut takes this line: always, or with `run` only when it lies between the wall's two sides, faces and hatch."""
    if not cut.get("run"):
        return True
    if cut["run"] == "in":
        return inside(line[:2], cut["box"]) and inside(line[2:], cut["box"])
    if cut.get("corners"):                                  # its first and third sides are the wall's faces
        return all(d > -0.6 for q in (line[:2], line[2:]) for d in _depths(q, cut["corners"])[::2])
    i = 1 if cut["run"] == "level" else 0
    return all(cut["box"][i] - 0.6 <= line[k] <= cut["box"][i + 2] + 0.6 for k in (i, i + 2))


def _in_pens(sheet, adds, done) -> dict:
    """{id of a mark: the new lines it draws}: each list goes to the line that lies on its `like`."""
    out: dict = {}
    for a in adds:
        x0, y0, x1, y1 = a["like"]
        mid = (x0 + x1) / 2, (y0 + y1) / 2
        apart = lambda p, q: math.dist(p, (x0, y0)) + math.dist(q, (x1, y1))
        near = [(min(apart(ln[:2], ln[2:]), apart(ln[2:], ln[:2])), i) for i, m in enumerate(sheet.marks)
                if m.kind == "line" and m.paint == b"S" and all(op in (b"m", b"l") for op, _ in m.path)
                for ln in m.lines for c in (clip(ln, grown((*mid, *mid), 1.0)),) if c]
        if not near:
            done["missing"].append({"old": "a line to take the pen of", "found": 0})
            continue
        out.setdefault(id(sheet.marks[min(near)[1]]), []).extend(tuple(ln) for ln in a["lines"])
    return out


def _copied(mark, copies) -> list:
    """The mark drawn once more by each copy that has all of it. A speck is a floor's pattern, no part of a window or door."""
    if max(mark.box[2] - mark.box[0], mark.box[3] - mark.box[1]) < 0.8:
        return []
    out = []
    for c in (c for c in copies if c.takes(mark) and all(inside(q, c.turn[0] if c.turn else c.a) for q in mark.pts)):
        if c.turn:
            one = _without_boxes(mark)
            out.append(path_bytes(one, [turned_to(q, *c.turn) for q in one.pts]))
        else:
            out.append(path_bytes(mark, _moved(mark, [c])))
    return out


def _without_boxes(mark):
    """The mark with each rectangle drawn as four lines, so that it can stand at an angle."""
    path, pts, i = [], [], 0
    for op, nums in mark.path:
        n = 2 if op == b"re" else len(nums) // 2
        own, i = mark.pts[i:i + n], i + n
        if op == b"re":
            (x0, y0), (x1, y1) = own
            own = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            path += [(b"m", [0, 0]), (b"l", [0, 0]), (b"l", [0, 0]), (b"l", [0, 0]), (b"h", [])]
        else:
            path.append((op, nums))
        pts += own
    return replace(mark, path=path, pts=pts)


def _redraw_pictures(sheet, plan, edits, done) -> None:
    """Cut and slide the pictures. Every piece is drawn after the last picture it touches, so a picture kept as many
    blocks (how CAD programs print one) shows no old block over a new one."""
    pictures = [m for m in sheet.marks if m.kind == "picture" and m.text and min(m.box[2] - m.box[0], m.box[3] - m.box[1]) >= PICTURE]
    bare = lambda items: [(None, tuple(w["box"]), w.get("paper") or (1, 1, 1)) for w in items]
    jobs = bare(plan.get("wipes", ()))
    jobs += [(tuple(f["from"]), tuple(f["box"]), None) for f in plan.get("fills", ()) if not f.get("corners")]
    jobs += [(tuple(p["from"]), tuple(p["to"]), None) for p in plan.get("pieces", ())]
    jobs += bare(w for w in plan.get("words", ()) if w.get("size") and w.get("paper"))
    tilt = plan.get("tilt") or 0.0
    streams: dict = {}
    for m in pictures:
        if any(overlap(b, m.box) for j in jobs for b in j[:2] if b):
            streams.setdefault(m.where[0], []).append(m)
    for mine in streams.values():
        here = max(mine, key=lambda m: m.where[1])
        done["hidden"] += _is_tile(sheet, here)
        out = [b"/" + here.text.encode("latin-1") + b" Do", b""]
        for a, t, paper in jobs:
            if a is None:
                out.append(paper_bytes(here, t, tilt, paper))
                continue
            for m in mine:
                if overlap(a, m.box):
                    out.append(tile_bytes(m, [_cut_to(a, t, m.box)], here, tilt))
                    done["pictures"] += 1
        edits[here.where] = b"\n".join(out) + b"\n"


def _is_tile(sheet, picture) -> bool:
    """A redraw put this picture there (pdfmarks.tile_bytes): paper, the same shape as a clip, and the picture in it. What
    is drawn after it, in its place, shows only inside that clip."""
    i = next(i for i, m in enumerate(sheet.marks) if m is picture)
    before = sheet.marks[max(i - 2, 0):i]
    return [m.kind for m in before] == ["fill", "clip"] and before[0].box == before[1].box


def _cut_to(a, t, b):
    """A piece cut to the picture it takes from: (from, to), both ways alike."""
    sx, sy = (t[2] - t[0]) / (a[2] - a[0]), (t[3] - t[1]) / (a[3] - a[1])
    c = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return c, (t[0] + (c[0] - a[0]) * sx, t[1] + (c[1] - a[1]) * sy, t[0] + (c[2] - a[0]) * sx, t[1] + (c[3] - a[1]) * sy)


def summary(done) -> dict:
    """What a report keeps of redraw's answer."""
    out = {k: v for k, v in done.items() if v and k != "words"}
    if done["words"]:
        out["words"] = [f"{a} -> {b}" for (a, b), _ in Counter(map(tuple, done["words"])).items() if a != b]
    return out
