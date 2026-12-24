"""Move parts of a sheet someone else drew: the `redraw` change of `permitkit revise`.

A redraw is a list of plain moves in sheet points, top left origin (revise.json gives 0-1 fractions):

    wipes    [{"box": box, "paper": [r, g, b]}]   in a picture: `box` becomes bare paper, 0-1 colors (white when left out)
    pieces   [{"from": box, "to": box}]    what is inside `from` lands on `to`, moved or stretched. `keep`: the boxes of marks in it that stay.
             `slant`: a line that ends in it follows with that end, also one that then points another way: the cross in a shower
    cuts     [{"box": box, "within": box}] lines are cut away inside `box` (only marks that lie in `within`)
    fills    [{"box": box, "from": box, "within": box}]   `box` is filled with a copy of the lines at `from`
    words    [{"box": box, "old": "4'-6\\"", "new": "5'-0\\"", "by": [dx, dy]}]
    rows     [{"from": box, "to": box, "words": {"B": "E"}}]   a schedule row, drawn again with other words

Lines are moved by their ends: an end inside a piece moves, an end outside stays, so a wall slides and the walls
that meet it follow, in the architect's own pens. A picture (a scan, a rendered elevation) is cut and slid
instead. A word is set again in the sheet's own font, so the old number is gone from the file.

`redraw(sheet, plan)` answers the changed page and what it did: marks moved, words changed, words its font has
no letters for (revise prints those itself), and every mark that would change outside the boxes given.
"""
from __future__ import annotations

import math
from collections import Counter

from .pdfmarks import Sheet, paper_bytes, path_bytes, segment_bytes, show_bytes, tile_bytes

EPS = 0.02
#: A picture this many points wide and tall is a drawing, not a logo or a texture swatch.
PICTURE = 60.0
_CURVES = (b"c", b"v", b"y")


def inside(p, b) -> bool:
    return b[0] - EPS <= p[0] <= b[2] + EPS and b[1] - EPS <= p[1] <= b[3] + EPS


def grown(b, by) -> tuple:
    return b[0] - by, b[1] - by, b[2] + by, b[3] + by


def overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def clip(line, b):
    """The part of (x0, y0, x1, y1) inside the box as (start, end) shares of the line, or None."""
    x0, y0, x1, y1 = line
    a, z = 0.0, 1.0
    for d, lo, hi, v in ((x1 - x0, b[0], b[2], x0), (y1 - y0, b[1], b[3], y0)):
        if abs(d) < 1e-9:
            if not lo <= v <= hi:
                return None
        else:
            s, e = sorted(((lo - v) / d, (hi - v) / d))
            a, z = max(a, s), min(z, e)
    return (a, z) if z - a > 1e-6 else None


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
        least = 0.3 / max(math.dist(ln[:2], ln[2:]), 1e-9)      # a shorter rest prints as a dot
        if c[0] > least:
            out.append((*ln[:2], *_at(ln, c[0])))
        if c[1] < 1 - least:
            out.append((*_at(ln, c[1]), *ln[2:]))
    return out


class _Piece:
    def __init__(self, d):
        self.a, self.b = tuple(d["from"]), tuple(d["to"])
        a, b = self.a, self.b
        self.sx, self.sy = (b[2] - b[0]) / (a[2] - a[0]), (b[3] - b[1]) / (a[3] - a[1])
        self.pens = [tuple(c) for c in d["pens"]] if d.get("pens") else None
        self.whole = bool(d.get("whole"))                   # takes only what lies wholly inside: a tick, a tag's bubble
        self.keep = [tuple(b) for b in d.get("keep") or ()]  # marks in it, by their boxes, that belong to something else
        self.slant = bool(d.get("slant"))
        self.even = abs(self.sx - self.sy) < 1e-6           # grows both ways alike, so an arc stays an arc

    def takes(self, mark) -> bool:
        return (self.pens is None or any(_near_color(mark.pen[0], c) for c in self.pens)) and \
            not any(all(abs(p - q) < 0.1 for p, q in zip(mark.box, b)) for b in self.keep)

    def put(self, p):
        return self.b[0] + (p[0] - self.a[0]) * self.sx, self.b[1] + (p[1] - self.a[1]) * self.sy

    def shift(self, p):
        q = self.put(p)
        return q[0] - p[0], q[1] - p[1]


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
    done = {"moved": 0, "cut": 0, "filled": 0, "words": [], "typed": [], "rows": 0, "pictures": 0, "missing": [], "outside": []}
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
    for mark in sheet.marks:
        if mark.kind in ("line", "fill"):
            pts = drawn[id(mark)]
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
                    if c.get("within") is None or all(inside(q, grown(c["within"], 0.3)) for q in mark.pts):
                        kept = outside(kept, c["box"])
                if kept != lines:
                    data = segment_bytes(mark, kept)
                    done["cut"] += 1
            extra = []
            if straight:
                for f in fills:
                    if f.get("within") is None or all(inside(q, grown(f["within"], 0.3)) for q in mark.pts):
                        dx, dy = f["box"][0] - f["from"][0], f["box"][1] - f["from"][1]
                        for ln in mark.lines:
                            c = clip(ln, f["from"])
                            if c:
                                (x0, y0), (x1, y1) = _at(ln, c[0]), _at(ln, c[1])
                                extra.append((x0 + dx, y0 + dy, x1 + dx, y1 + dy))
            if extra:
                data = (data if data is not None else path_bytes(mark, mark.pts)) + b"\n" + segment_bytes(mark, extra)
                done["filled"] += len(extra)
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
        copies = edits.get(("copy", where), [])
        if changes and copies:
            done["missing"].append({"old": "a word that is both changed and copied", "found": 1})
        out.append((where, show_bytes(show, copies, copy=True) if copies else show_bytes(show, changes)))
    done["outside"] = done["outside"][:20]
    return sheet.edited(out), done


def _redraw_pictures(sheet, plan, edits, done) -> None:
    """Cut and slide the pictures. Every piece is drawn after the last picture it touches, so a picture kept as many
    blocks (how CAD programs print one) shows no old block over a new one."""
    pictures = [m for m in sheet.marks if m.kind == "picture" and m.text and min(m.box[2] - m.box[0], m.box[3] - m.box[1]) >= PICTURE]
    bare = lambda items: [(None, tuple(w["box"]), w.get("paper") or (1, 1, 1)) for w in items]
    jobs = bare(plan.get("wipes", ()))
    jobs += [(tuple(f["from"]), tuple(f["box"]), None) for f in plan.get("fills", ())]
    jobs += [(tuple(p["from"]), tuple(p["to"]), None) for p in plan.get("pieces", ())]
    jobs += bare(w for w in plan.get("words", ()) if w.get("size") and w.get("paper"))
    tilt = plan.get("tilt") or 0.0
    streams: dict = {}
    for m in pictures:
        if any(overlap(b, m.box) for j in jobs for b in j[:2] if b):
            streams.setdefault(m.where[0], []).append(m)
    for mine in streams.values():
        here = max(mine, key=lambda m: m.where[1])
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
