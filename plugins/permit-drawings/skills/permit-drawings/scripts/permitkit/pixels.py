"""The long straight lines of a picture on a sheet: a scan, or an elevation a program saved as an image.

`read(pdf, page, boxes)` renders the page with pdftoppm and looks for long dark runs along the rows and the columns
of pixels, inside the boxes given (the pictures on the page). A scanned sheet usually lies a little crooked, so the
runs also say by how much, and the lines are answered as if the sheet lay straight (`Straight`).

It finds lines, not numbers: what a picture prints has to be read by eye.
"""
from __future__ import annotations

import math
import re
import shutil
import subprocess
from dataclasses import dataclass

DPI = 150
#: Darker than this (0 black, 255 white) is ink.
DARK = 190
#: The shortest line looked for, in points, and the widest gap (pixels) a scanned line may have.
SHORTEST = 9.0
GAP = 2
#: A straight dark band this many pixels thick is an area with two sides, not a line.
PEN = 5
#: The most a sheet may lie crooked, in radians (1.5 degrees).
MOST = 0.026


class Straight:
    """Sheet points on a crooked scan, and the same points were the sheet turned straight about its middle."""

    def __init__(self, tilt: float, w: float, h: float):
        self.tilt, self.mid = tilt, (w / 2, h / 2)
        self.c, self.s = math.cos(tilt), math.sin(tilt)

    def to(self, p) -> tuple:
        x, y = p[0] - self.mid[0], p[1] - self.mid[1]
        return self.mid[0] + x * self.c + y * self.s, self.mid[1] - x * self.s + y * self.c

    def back(self, p) -> tuple:
        x, y = p[0] - self.mid[0], p[1] - self.mid[1]
        return self.mid[0] + x * self.c - y * self.s, self.mid[1] + x * self.s + y * self.c

    def around(self, b) -> tuple:
        """The upright box, on the crooked sheet, around a box of the straight one."""
        ps = [self.back(p) for p in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]))]
        return min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps)


def around_mid(turn, b) -> tuple:
    """The box moved with its middle, its size kept."""
    x, y = turn(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
    hw, hh = (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
    return x - hw, y - hh, x + hw, y + hh


@dataclass
class Scan:
    """A page's pictures, read: `lines` as if the sheet lay straight, `paper` the color of its bare paper."""
    lines: list
    straight: Straight
    paper: tuple | None
    dark: bytes
    w: int
    h: int
    k: float

    @property
    def tilt(self) -> float:
        return self.straight.tilt

    def ink(self, box, along: str, pad: float = 2.2, most: float = 40.0):
        """The box around the letters at `box`, followed past its sides (not past its ends `along` the line) for as
        long as the next ink is within `pad`. None when nothing is printed there."""
        got = self.dark_in(box)
        while got:
            i = 1 if along == "across" else 0
            wide = [v - pad if n < 2 else v + pad for n, v in enumerate(got)]
            wide[1 - i], wide[3 - i] = box[1 - i], box[3 - i]
            more = self.dark_in(wide)
            if more == got:
                return got
            got = more
            if got[i + 2] - got[i] > most:
                return None
        return None

    def tick(self, at) -> bool:
        """A slash, a dot or an arrowhead where two lines cross: ink in two opposite corners of the crossing."""
        x, y = at
        near, far = 1.3, 3.2
        side = lambda v, i: (v + near, v + far) if i > 0 else (v - far, v - near)

        def dark(i, j):
            (x0, x1), (y0, y1) = side(x, i), side(y, j)
            return self.dark_in((x0, y0, x1, y1))
        return bool(dark(1, 1) and dark(-1, -1) or dark(1, -1) and dark(-1, 1))

    def dark_in(self, box):
        """The box around the ink inside `box`, or None when that is bare paper."""
        x0, y0, x1, y1 = (int(round(v / self.k)) for v in around_mid(self.straight.back, box))
        rows = [(y, self.dark[y * self.w + x0:y * self.w + x1]) for y in range(max(y0, 0), min(y1, self.h))]
        rows = [(y, r) for y, r in rows if b"\x01" in r]
        if not rows:
            return None
        a, b = min(r.index(b"\x01") for _, r in rows), max(r.rindex(b"\x01") for _, r in rows) + 1
        return around_mid(self.straight.to, tuple(v * self.k for v in (x0 + a, rows[0][0], x0 + b, rows[-1][0] + 1)))


    def letters(self, box, most: float):
        """The box around the ink in `box` that is no higher than `most`: the letters of a tag, not the bubble around
        them. Ink hangs together when its pixels touch; a speck of the scanner does not count."""
        x0, y0, x1, y1 = (int(round(v / self.k)) for v in around_mid(self.straight.back, box))
        left = {(x, y) for y in range(max(y0, 0), min(y1, self.h)) for x in range(max(x0, 0), min(x1, self.w)) if self.dark[y * self.w + x]}
        found = []
        while left:
            blot, edge = [], [left.pop()]
            while edge:
                x, y = edge.pop()
                blot.append((x, y))
                near = {(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)} & left
                left -= near
                edge += near
            ys = [y for _, y in blot]
            if len(blot) > 2 and (max(ys) + 1 - min(ys)) * self.k <= most:
                found += blot
        if not found:
            return None
        xs, ys = zip(*found)
        return around_mid(self.straight.to, tuple(v * self.k for v in (min(xs), min(ys), max(xs) + 1, max(ys) + 1)))


def gray(pdf_path: str, page: int, dpi: int = DPI):
    """(width, height, bytes) of the page in gray, or None when it cannot be rendered here."""
    if not shutil.which("pdftoppm"):
        return None
    run = subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(page), "-l", str(page), "-gray", "-singlefile", pdf_path],
                         capture_output=True)
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\s", run.stdout)
    if run.returncode or not m:
        return None
    return int(m[1]), int(m[2]), run.stdout[m.end():]


def read(pdf_path: str, page: int, boxes, tilt=None, dpi: int = DPI, paper=True):
    """What a page's pictures show (`Scan`), or None when the page cannot be rendered here. paper: its color is wanted
    too, which renders the page once more."""
    got = gray(pdf_path, page, dpi)
    if got is None:
        return None
    w, h, px = got
    k = 72 / dpi
    ink = px.translate(bytes(1 if v < DARK else 0 for v in range(256)))
    turned = b"".join(ink[x::w] for x in range(w))
    level, up = [], []
    for x0, y0, x1, y1 in boxes:
        x0, y0, x1, y1 = (max(0, int(x0 / k)), max(0, int(y0 / k)), min(w, int(x1 / k) + 1), min(h, int(y1 / k) + 1))
        level += _runs(ink, w, y0, y1, x0, x1, SHORTEST / k)
        up += _runs(turned, h, x0, x1, y0, y1, SHORTEST / k)
    tilt = _fitted(level, up, _tilt(level, up)) if tilt is None else tilt
    straight = Straight(tilt, w * k, h * k)
    out = []
    for rows, flat in ((level, True), (up, False)):
        for a, b, at in _strokes(rows, tilt if flat else -tilt):
            ends = [((a + 0.0) * k, at * k), (b * k, (at + (b - a) * math.tan(tilt if flat else -tilt)) * k)]
            (p, q) = (straight.to(e if flat else e[::-1]) for e in ends)
            mid = (p[1] + q[1]) / 2 if flat else (p[0] + q[0]) / 2
            out.append((p[0], mid, q[0], mid) if flat else (mid, p[1], mid, q[1]))
    return Scan(out, straight, _paper(pdf_path, page, dpi, ink, w, h, boxes, k) if paper else None, ink, w, h, k)


def _paper(pdf_path, page, dpi, ink: bytes, w: int, h: int, boxes, k: float, side: float = 16.0) -> tuple:
    """The color (r, g, b), 0-1, of a square with nothing on it near the middle of the largest picture."""
    n = int(side / k)
    for x0, y0, x1, y1 in sorted(boxes, key=lambda b: (b[0] - b[2]) * (b[3] - b[1])):
        cx, cy = (x0 + x1) / 2 / k, (y0 + y1) / 2 / k
        spots = [(x, y) for y in range(int(y0 / k) + n, min(h, int(y1 / k)) - 2 * n, n)
                 for x in range(int(x0 / k) + n, min(w, int(x1 / k)) - 2 * n, n)]
        for x, y in sorted(spots, key=lambda s: abs(s[0] - cx) + abs(s[1] - cy)):
            if not any(b"\x01" in ink[r * w + x:r * w + x + n] for r in range(y, y + n, 2)):
                run = subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(page), "-l", str(page), "-singlefile", "-x", str(x),
                                      "-y", str(y), "-W", str(n), "-H", str(n), pdf_path], capture_output=True)
                rgb = run.stdout[-3 * n * n:]
                return tuple(round(sum(rgb[c::3]) / (n * n) / 255, 3) for c in range(3))
    return 1.0, 1.0, 1.0


def _runs(ink: bytes, w: int, r0: int, r1: int, c0: int, c1: int, least: float) -> list:
    """[(row, from, to)] for the dark runs along each row, small gaps bridged."""
    long = re.compile(rb"\x01(?:\x01|\x00{1,%d}\x01){%d,}" % (GAP, int(least * 0.8)))
    out = []
    for r in range(r0, r1):
        row = ink[r * w + c0:r * w + c1]
        if row.count(b"\x01") >= least * 0.8:
            out += [(r, c0 + m.start(), c0 + m.end()) for m in long.finditer(row) if m.end() - m.start() >= least]
    return out


def _tilt(level, up) -> float:
    """How far the sheet is turned: the slope along which the runs of the long lines pile up on the fewest rows."""
    runs = sorted([(b - a, r, (a + b) / 2) for r, a, b in level] + [(b - a, r, -(a + b) / 2) for r, a, b in up], reverse=True)[:4000]
    if not runs:
        return 0.0

    def piled(slope):
        rows: dict = {}
        for n, r, mid in runs:
            k = round(r - slope * mid)
            rows[k] = rows.get(k, 0) + n
        return sum(v * v for v in rows.values())

    best, step = 0.0, MOST / 26
    for _ in range(3):
        best = max((best + i * step for i in range(-26, 27)), key=piled)
        step /= 13
    # a straight sheet is left alone: its own rows pile up as well as any other
    return math.atan(best) if abs(best) > 0.0004 and piled(best) > 1.05 * piled(0.0) else 0.0


def _fitted(level, up, tilt) -> float:
    """The tilt, measured along the lines long enough to climb a few rows: `_tilt` leans a little when lines are thick."""
    found = []
    for rows, sign in ((level, 1), (up, -1)) if tilt else ():
        for ln in _pen_lines(rows, math.tan(sign * tilt)):
            climb = (ln["hi"] - ln["lo"]) * abs(tilt)
            if climb > 4 and ln["row"] - ln["r0"] + 1 >= 0.8 * climb:
                n, x, y = ln["n"], ln["x"] / ln["n"], ln["y"] / ln["n"]
                found.append(sign * (ln["xy"] / n - x * y) / (ln["xx"] / n - x * x))
    return math.atan(sorted(found)[len(found) // 2]) if found else tilt


def _strokes(rows, tilt) -> list:
    """Runs that touch, one pen line: [(from, to, where it is at `from`)]. On a straight sheet a dark band wider than a
    pen (a window's surround, a filled wall) counts as its two sides."""
    slope = math.tan(tilt)
    out = []
    for ln in _pen_lines(rows, slope):
        if not slope and ln["row"] - ln["r0"] >= PEN:
            out += [(ln["lo"], ln["hi"], ln["r0"]), (ln["lo"], ln["hi"], ln["row"] + 1)]
        else:       # where it sits once the slope is taken out
            out.append((ln["lo"], ln["hi"], (ln["y"] - slope * ln["x"]) / ln["n"] + 0.5 + slope * ln["lo"]))
    return out


def _pen_lines(rows, slope) -> list:
    """Runs that touch, taken together, with the sums over their pixels that a line is fitted from."""
    lines: list = []
    open_: list = []
    for r, a, b in sorted(rows):
        open_ = [ln for ln in open_ if ln["row"] >= r - 1]
        hit = next((ln for ln in open_ if ln["row"] < r and _goes_on(ln, r, a, b, slope)), None)
        if hit is None:
            hit = {"r0": r, "m0": (a + b) / 2, "lo": a, "hi": b, "n": 0, "x": 0.0, "y": 0.0, "xx": 0.0, "xy": 0.0}
            lines.append(hit)
            open_.append(hit)
        hit.update(row=r, a=a, b=b, lo=min(hit["lo"], a), hi=max(hit["hi"], b))
        n, m = b - a, (a + b) / 2
        for k, v in (("n", n), ("x", n * m), ("y", n * r), ("xx", n * (m * m + (n * n - 1) / 12)), ("xy", n * m * r)):
            hit[k] += v
    return lines


def _goes_on(ln, r, a, b, slope) -> bool:
    """The run is more of the same line: right under it, and on a straight sheet about as long."""
    if slope:
        return a <= ln["b"] + 2 and b >= ln["a"] - 2 and abs((r - ln["r0"]) - slope * ((a + b) / 2 - ln["m0"])) < 9
    return min(b, ln["b"]) - max(a, ln["a"]) > 0.8 * (max(b, ln["b"]) - min(a, ln["a"]))
