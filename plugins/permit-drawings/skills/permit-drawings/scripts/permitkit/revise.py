"""Revise sheets the kit did not draw: fixes drawn over the original sheet.

    python3 -m permitkit revise revise.json [--out DIR]

A plan set from someone else (a designer's PDF, the set a CrossBeam review read)
has no project.json and no sheet scripts, so it cannot be regenerated. This
module draws each fix over the original sheet instead: the original fills the
page at its print size, and each change paints its area white and draws the new
note, table or detail there. Everything outside the change boxes is the
original, untouched. The original file is only read, never written, so it stays
the prior version.

The original is the sheet's own PDF page (`page_pdf`, the one-page PDF
crossbeam_get_sheet_image download: true hands out: the city's vector page,
upright, in colour, sharp at any zoom), or a page image (`image`) when no PDF
page is available. Either way it is a proxy workflow: Claude looks at light
sheet views and zooms with region to read fine print, places every change as a
0-1 box of the sheet, and the boxes land on the same spots of the full-size
original here.

Two modes, chosen by the person (references/revise-sheets.md):

- `first_submittal`: fixes before the set goes to the city. The changed area is
  redrawn clean: no clouds, no delta tags, no revision entry.
- `resubmittal`: the city reviewed the set and checks what changed. Every change
  gets a revision cloud and a delta tag, each sheet prints a revision entry in
  its revision block, and `response.md` lists every change by the comment it
  answers.

Boxes are 0-1 fractions of the whole sheet, x from the left edge and y from the
top: the frame crossbeam_get_sheet_image answers in, so a printed word's box can
be copied straight into a change.

Outputs, in --out (default `revised/` beside revise.json): one PDF per sheet,
the set PDF, `revise-report.json` (mode, each original's SHA-256, each change
with the comment it answers) and, for a resubmittal, `response.md`. It also
writes a `build.json`, so `python3 -m permitkit preview DIR` renders PNGs to
look at. Nothing is shrunk to fit: a note that does not fit its box is an error
that says by how much.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import importlib.util
import json
import math
import os
import re

from . import textmetrics as tm
from .annot import cloud_box, delta
from .display import INK, WHITE, Page, View, poly_segments, rect_segments
from .model import inside_dir
from .pdf import write_pdf
from .pdfpage import PageError, VectorPage, load as load_page
from .raster import load as load_raster
from .units import ScaleError, scale as parse_scale

SCHEMA = "permitkit-revise/1"
MODES = ("first_submittal", "resubmittal")
KINDS = ("text", "table", "detail", "remove")
PT = 72.0
#: The smallest change box, as a fraction of the sheet side: smaller is a typo.
MIN_SIDE = 0.004
#: Space between a change box and its cloud, in points.
CLOUD_PAD = 4.0


class ReviseError(ValueError):
    """revise.json asks for something the kit cannot draw as written."""


# ------------------------------------------------------------------ spec checks

def _need(cond, msg):
    if not cond:
        raise ReviseError(msg)


def _box(value, where: str) -> tuple:
    _need(isinstance(value, (list, tuple)) and len(value) == 4
          and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value),
          f"{where}: box must be [x0, y0, x1, y1], 0-1 fractions of the whole sheet (top-left origin)")
    x0, y0, x1, y1 = (float(v) for v in value)
    _need(0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0,
          f"{where}: box {list(value)} must have 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
    _need(x1 - x0 >= MIN_SIDE and y1 - y0 >= MIN_SIDE, f"{where}: box {list(value)} is too small to draw in")
    return x0, y0, x1, y1


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def load_spec(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        try:
            spec = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ReviseError(f"{path} is not valid JSON: {exc}") from None
    check_spec(spec)
    return spec


def check_spec(spec: dict) -> None:
    """Refuse a spec that would draw something other than what it says. Raises ReviseError."""
    _need(isinstance(spec, dict), "revise.json must be one JSON object")
    _need(spec.get("schema") == SCHEMA, f'schema must be "{SCHEMA}"')
    mode = spec.get("mode")
    _need(mode in MODES, f"mode must be one of {', '.join(MODES)}: ask the person which round this is "
                         "(references/revise-sheets.md section 1)")
    _need(isinstance(spec.get("set_name"), str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,60}", spec["set_name"]),
          "set_name must be a short file-name-safe name, such as cliff-dr-fixes")
    sheets = spec.get("sheets")
    _need(isinstance(sheets, list) and sheets, "sheets must list at least one sheet to revise")
    if mode == "resubmittal":
        rev = spec.get("revision")
        _need(isinstance(rev, dict), "a resubmittal needs revision: {n, date, description}")
        _need(isinstance(rev.get("n"), int) and not isinstance(rev.get("n"), bool) and rev["n"] >= 1,
              "revision.n must be the revision number, 1 or more (the delta tag prints it)")
        _need(isinstance(rev.get("date"), str) and _is_date(rev["date"]), "revision.date must be YYYY-MM-DD")
        _need(isinstance(rev.get("description"), str) and rev["description"].strip(),
              'revision.description says what the revision is, e.g. "RESPONSE TO PLAN CHECK COMMENTS"')
    else:
        _need("revision" not in spec, "a first submittal has no revision entry: remove revision "
                                      "(the city has not seen the set, so nothing is clouded)")
    seen_ids, seen_files = set(), {}
    for i, sh in enumerate(sheets):
        where = f"sheets[{i}]"
        _need(isinstance(sh, dict), f"{where} must be an object")
        _need(isinstance(sh.get("sheet_id"), str) and sh["sheet_id"].strip(), f"{where}: sheet_id is required")
        _need(sh["sheet_id"] not in seen_ids, f"{where}: sheet {sh['sheet_id']} is listed twice")
        seen_ids.add(sh["sheet_id"])
        safe = _safe(sh["sheet_id"])
        _need(safe not in seen_files, f"{where}: sheets {seen_files.get(safe)} and {sh['sheet_id']} would both be "
                                      f"written as {safe}.pdf; give them distinct sheet ids")
        seen_files[safe] = sh["sheet_id"]
        where = f"sheet {sh['sheet_id']}"
        dpi, paper = sh.get("dpi"), sh.get("paper_in")
        _need((sh.get("page_pdf") is None) != (sh.get("image") is None),
              f"{where}: give exactly one original: page_pdf (the sheet's one-page PDF from crossbeam_get_sheet_image "
              "download.vector_page) or image (the page image, only when there is no PDF page)")
        if sh.get("page_pdf") is not None:
            _need(isinstance(sh["page_pdf"], str) and sh["page_pdf"].endswith(".pdf"),
                  f"{where}: page_pdf is the path of the sheet's one-page PDF")
            _need(dpi is None and paper is None,
                  f"{where}: a page_pdf prints at its own sheet size; remove dpi and paper_in")
        else:
            _need(isinstance(sh["image"], str) and sh["image"], f"{where}: image is the original page image's path")
            _need((dpi is None) != (paper is None),
                  f"{where}: give exactly one of dpi (the page image's render dpi, from crossbeam_get_sheet_image "
                  "download) or paper_in [width, height] (the printed sheet size in inches)")
            if dpi is not None:
                _need(isinstance(dpi, (int, float)) and not isinstance(dpi, bool) and 50 <= dpi <= 1200,
                      f"{where}: dpi {dpi!r} must be a number from 50 to 1200")
            else:
                _need(isinstance(paper, list) and len(paper) == 2
                      and all(isinstance(v, (int, float)) and 4 <= v <= 120 for v in paper),
                      f"{where}: paper_in must be [width, height] in inches")
        if mode == "resubmittal":
            entry = sh.get("revision_entry")
            _need(isinstance(entry, dict), f"{where}: a resubmittal sheet needs revision_entry: {{box}}, an empty "
                                           "row of the sheet's own revision block")
            _box(entry.get("box"), f"{where} revision_entry")
            _need(entry.get("text") is None or (isinstance(entry["text"], str) and entry["text"].strip()),
                  f"{where}: revision_entry.text is what prints beside the delta, such as the date in the "
                  "sheet's own format")
        else:
            _need("revision_entry" not in sh, f"{where}: a first submittal has no revision entry")
        changes = sh.get("changes")
        _need(isinstance(changes, list) and changes, f"{where}: changes must list at least one change")
        boxes = []
        ids = set()
        for j, ch in enumerate(changes):
            cw = f"{where} changes[{j}]"
            _need(isinstance(ch, dict), f"{cw} must be an object")
            cid = ch.get("id")
            _need(isinstance(cid, str) and cid.strip(), f"{cw}: id is required (a short name, such as c1)")
            _need(cid not in ids, f"{cw}: id {cid} is used twice on this sheet")
            ids.add(cid)
            cw = f"{where} change {cid}"
            _need(isinstance(ch.get("what"), str) and ch["what"].strip(),
                  f"{cw}: what says in one line what changed (it goes in the report and the response list)")
            if mode == "resubmittal":
                _need(isinstance(ch.get("comment"), str) and ch["comment"].strip(),
                      f"{cw}: comment names the city comment or finding this change answers (every clouded "
                      "change answers one)")
            else:
                _need("cloud" not in ch, f"{cw}: a first submittal draws no clouds; remove cloud")
            kinds = [k for k in KINDS if k in ch]
            _need(len(kinds) == 1, f"{cw}: give exactly one of {', '.join(KINDS)}")
            box = _box(ch.get("box"), cw)
            if "cloud" in ch:
                cloud = _box(ch["cloud"], f"{cw} cloud")
                _need(cloud[0] <= box[0] and cloud[1] <= box[1] and cloud[2] >= box[2] and cloud[3] >= box[3],
                      f"{cw}: cloud must enclose box")
            for other_id, other in boxes:
                _need(not _overlap(box, other), f"{cw}: box overlaps change {other_id}; one spot, one change")
            if mode == "resubmittal":
                rb = _box(sh["revision_entry"]["box"], f"{where} revision_entry")
                _need(not _overlap(box, rb), f"{cw}: box overlaps the revision entry")
            if "leader_to" in ch:
                pt = ch["leader_to"]
                _need(kinds[0] in ("text", "table") and isinstance(pt, list) and len(pt) == 2
                      and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in pt),
                      f"{cw}: leader_to is [x, y], 0-1 of the sheet, the spot a note or table points at")
                _need(not (box[0] <= pt[0] <= box[2] and box[1] <= pt[1] <= box[3]),
                      f"{cw}: leader_to must point outside the change's box")
            boxes.append((cid, box))
            _check_kind(kinds[0], ch[kinds[0]], cw)


def _is_date(s: str) -> bool:
    try:
        _dt.date.fromisoformat(s)
        return True
    except ValueError:
        return False


def _check_kind(kind: str, body, cw: str) -> None:
    if kind == "remove":
        _need(body is True, f"{cw}: remove must be true (it paints the box white and draws nothing in it)")
        return
    _need(isinstance(body, dict), f"{cw}: {kind} must be an object")
    if kind == "text":
        lines = body.get("lines")
        _need(isinstance(lines, list) and lines and all(isinstance(s, str) for s in lines),
              f"{cw}: text.lines is the list of lines to print (a long line wraps to the box)")
        _size_ok(body, cw)
        for key in ("pad", "lead", "hang"):
            v = body.get(key)
            _need(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 72),
                  f"{cw}: text.{key} must be a number of points (lead: a multiple of the size)")
    elif kind == "table":
        rows = body.get("rows")
        _need(isinstance(rows, list) and rows and all(isinstance(r, list) and r for r in rows),
              f"{cw}: table.rows is a list of rows, each a list of cell strings")
        n = len(rows[0])
        _need(all(len(r) == n for r in rows), f"{cw}: every table row needs {n} cells")
        widths = body.get("widths")
        if widths is not None:
            _need(isinstance(widths, list) and len(widths) == n and all(isinstance(w, (int, float)) and w > 0
                                                                        for w in widths),
                  f"{cw}: table.widths gives one positive share per column")
        _size_ok(body, cw)
    elif kind == "detail":
        _need(isinstance(body.get("script"), str) and body["script"].endswith(".py"),
              f"{cw}: detail.script is the .py file whose draw(v) draws the detail")
        try:
            sc = parse_scale(str(body.get("scale", "")))
        except ScaleError as exc:
            raise ReviseError(f"{cw}: detail.scale: {exc}") from None
        _need(sc.is_true, f"{cw}: a detail is drawn at a true scale, not N.T.S.")
        ext = body.get("extents")
        _need(isinstance(ext, list) and len(ext) == 4 and ext[2] > ext[0] and ext[3] > ext[1],
              f"{cw}: detail.extents is [x0, y0, x1, y1] in real inches, with room for dimensions and labels")


def _size_ok(body: dict, cw: str) -> None:
    # Points, chosen by eye against the printed notes beside the box (references/revise-sheets.md).
    # A text layer's boxes cannot give it: their height per point differs from one PDF maker to
    # the next (0.86 to 1.22 em on the same R25-2199 set).
    size = body.get("size")
    _need(isinstance(size, (int, float)) and not isinstance(size, bool) and 3 <= size <= 40,
          f"{cw}: size is the text height in points, 3 to 40 (most plan notes print at 6 to 9)")


# ------------------------------------------------------------------ drawing

class _Frame:
    """Sheet fractions (top-left origin) to page points (bottom-left origin)."""

    def __init__(self, w_pt: float, h_pt: float):
        self.w, self.h = w_pt, h_pt

    def box(self, b) -> tuple:
        x0, y0, x1, y1 = b
        return (x0 * self.w, (1.0 - y1) * self.h, x1 * self.w, (1.0 - y0) * self.h)

    def frac(self, pt_box) -> list:
        x0, y0, x1, y1 = pt_box
        return [round(x0 / self.w, 4), round(1.0 - y1 / self.h, 4), round(x1 / self.w, 4), round(1.0 - y0 / self.h, 4)]


def _clean(s: str, cw: str) -> str:
    """The kit's printable text, or a ReviseError naming the change (the kit fonts lack the character)."""
    try:
        return tm.clean(s)
    except ValueError as exc:
        raise ReviseError(f"{cw}: {exc}") from None


def _cover(page: Page, b) -> None:
    page.path(rect_segments(*b), stroke=None, fill=WHITE, layer="back", region="revise")


def _text(page: Page, b, body: dict, frame: _Frame, cw: str) -> tuple:
    """Print the lines from the box's top left. Returns the box the lines fill."""
    size = float(body["size"])
    pad = float(body.get("pad", 0.25 * size))
    lead = float(body.get("lead", 1.25))
    bold_first = bool(body.get("bold_first", False))
    width = b[2] - b[0] - 2 * pad
    # (text, bold, x offset). Leading spaces indent a line, as on the sheet; a wrapped
    # line continues `hang` points further in (default two spaces), as a numbered note does.
    out: list[tuple[str, bool, float]] = []
    for i, line in enumerate(body["lines"]):
        bold = bold_first and i == 0
        clean = _clean(line, cw)
        if not clean.strip():
            out.append(("", bold, 0.0))
            continue
        indent = tm.text_width(clean[:len(clean) - len(clean.lstrip(" "))], size, bold)
        hang = float(body["hang"]) if body.get("hang") is not None else tm.text_width("  ", size, bold)
        first, *rest = tm.wrap(clean, width - indent, size, bold)
        rest = " ".join(p.strip() for p in rest)
        parts = [(first, 0.0)] + [(p, hang) for p in (tm.wrap(rest, width - indent - hang, size, bold) if rest else [])]
        for part, dx in parts:
            if tm.text_width(part, size, bold) > width - indent - dx:
                raise ReviseError(f"{cw}: the word '{part}' is wider than the box at {size} pt; widen the box")
            out.append((part, bold, indent + dx))
    need = size * tm.ASCENT + (len(out) - 1) * size * lead + size * tm.DESCENT + 2 * pad
    have = b[3] - b[1]
    if need > have + 0.01:
        raise ReviseError(f"{cw}: {len(out)} lines at {size} pt need {need / frame.h:.4f} of the sheet height; the box "
                          f"has {have / frame.h:.4f}. Make the box taller (or the text smaller). Nothing is shrunk to fit.")
    y = b[3] - pad - size * tm.ASCENT
    for s, bold, dx in out:
        if s:
            page.text(b[0] + pad + dx, y, s, size=size, bold=bold, region="revise", role="revise", collide=False)
        y -= size * lead
    right = max(dx + tm.text_width(s, size, bold) for s, bold, dx in out)
    return (b[0], b[3] - need, min(b[2], b[0] + 2 * pad + right), b[3])


def _table(page: Page, b, body: dict, frame: _Frame, cw: str) -> tuple:
    """Rows from the box's top, as wide as the box. Returns the box the table fills."""
    size = float(body["size"])
    rows = body["rows"]
    n = len(rows[0])
    shares = body.get("widths") or [1] * n
    total = float(sum(shares))
    xs = [b[0]]
    for s in shares:
        xs.append(xs[-1] + (b[2] - b[0]) * s / total)
    pad = 0.3 * size
    lead = 1.2
    header = bool(body.get("header", True))
    wrapped = []
    for r, row in enumerate(rows):
        bold = header and r == 0
        cells = []
        for c, cell in enumerate(row):
            try:
                clean = tm.clean(str(cell))
            except ValueError as exc:
                raise ReviseError(f"{cw}: {exc}") from None
            lines = tm.wrap(clean, xs[c + 1] - xs[c] - 2 * pad, size, bold) if clean.strip() else [""]
            for ln in lines:
                if tm.text_width(ln, size, bold) > xs[c + 1] - xs[c] - 2 * pad:
                    raise ReviseError(f"{cw}: '{ln}' is wider than column {c + 1} at {size} pt; widen the column")
            cells.append(lines)
        wrapped.append((cells, bold, max(len(ls) for ls in cells)))
    heights = [size * tm.ASCENT + (k - 1) * size * lead + size * tm.DESCENT + 2 * pad for _, _, k in wrapped]
    need = sum(heights)
    have = b[3] - b[1]
    if need > have + 0.01:
        raise ReviseError(f"{cw}: the table needs {need / frame.h:.4f} of the sheet height; the box has "
                          f"{have / frame.h:.4f}. Make the box taller (or the text smaller).")
    y_top = b[3]
    lines = [("M", b[0], b[3]), ("L", b[2], b[3])]
    for (cells, bold, _), h in zip(wrapped, heights):
        for c, cell in enumerate(cells):
            y = y_top - pad - size * tm.ASCENT
            for ln in cell:
                if ln:
                    page.text(xs[c] + pad, y, ln, size=size, bold=bold, region="revise", role="revise", collide=False)
                y -= size * lead
        y_top -= h
        lines += [("M", b[0], y_top), ("L", b[2], y_top)]
    for x in xs:
        lines += [("M", x, b[3]), ("L", x, y_top)]
    page.path(lines, stroke=INK, width=0.7, layer="geom", region="revise")
    return (b[0], y_top, b[2], b[3])


def _detail(page: Page, b, body: dict, base_dir: str, cw: str) -> tuple:
    path = os.path.join(base_dir, body["script"])
    _need(inside_dir(path, base_dir), f"{cw}: detail.script must be inside the revise.json folder")
    _need(os.path.isfile(path), f"{cw}: no detail script at {path}")
    sc = parse_scale(str(body["scale"]))
    x0, y0, x1, y1 = (float(v) for v in body["extents"])
    title = str(body.get("title") or "").strip()
    title_h = 14.0 if title else 0.0
    w_pt, h_pt = (x1 - x0) * sc.pt_per_in, (y1 - y0) * sc.pt_per_in
    cell_w, cell_h = b[2] - b[0], b[3] - b[1] - title_h
    if w_pt > cell_w + 0.01 or h_pt > cell_h + 0.01:
        raise ReviseError(f"{cw}: at {sc.label} the detail needs {w_pt / PT:.2f} x {(h_pt + title_h) / PT:.2f} in; "
                          f"the box is {cell_w / PT:.2f} x {(cell_h + title_h) / PT:.2f} in. Use a larger box or a "
                          "smaller scale; never shrink the drawing.")
    origin = (b[0] + (cell_w - w_pt) / 2, b[1] + (cell_h - h_pt) / 2)
    v = View(page, f"revise-{body['script']}", title, sc, (x0, y0, x1, y1), origin, (b[0], b[1], b[2], b[3] - title_h))
    spec = importlib.util.spec_from_file_location("permitkit_revise_" + hashlib.sha1(path.encode()).hexdigest()[:10],
                                                  path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _need(hasattr(mod, "draw"), f"{cw}: {body['script']} has no draw(v) function")
    mod.draw(v)
    drawn = (origin[0], origin[1], origin[0] + w_pt, origin[1] + h_pt)
    if title:
        scale_x = b[0] + 3 + tm.text_width(_clean(title, cw), 9.0, True) + 8
        label = f"SCALE: {sc.label}"
        page.text(b[0] + 3, b[3] - 10, title, size=9.0, bold=True, region="revise", role="revise", collide=False)
        page.text(scale_x, b[3] - 10, label, size=7.0, region="revise", role="revise", collide=False)
        drawn = (b[0], drawn[1], min(b[2], max(drawn[2], scale_x + tm.text_width(label, 7.0))), b[3])
    return drawn


def _leader(page: Page, b, target) -> None:
    """A thin line from the change's box to the spot it names, with an arrowhead there."""
    tx, ty = target
    sx, sy = min(max(tx, b[0]), b[2]), min(max(ty, b[1]), b[3])
    page.path([("M", sx, sy), ("L", tx, ty)], stroke=INK, width=0.5, layer="annot", region="revise")
    ang = math.atan2(sy - ty, sx - tx)
    head = [(tx, ty), (tx + 6 * math.cos(ang + 0.3), ty + 6 * math.sin(ang + 0.3)),
            (tx + 6 * math.cos(ang - 0.3), ty + 6 * math.sin(ang - 0.3))]
    page.path(poly_segments(head, closed=True), stroke=None, fill=INK, layer="annot", region="revise")


def _revision_entry(page: Page, b, rev: dict, text, sid: str) -> None:
    _cover(page, b)
    h = b[3] - b[1]
    size = min(12.0, h * 0.42)
    tri = min(24.0, h * 0.75)
    cy = (b[1] + b[3]) / 2
    # The triangle spans 0.42 below to 0.62 above its centre: centre its height on the row.
    delta(page, b[0] + tri * 0.8, cy - tri * 0.10, rev["n"], size=tri, region="revise")
    # A narrow block (delta and date only, as the sheet's own rows) passes its own text.
    s = _clean(text.strip() if text else f"{rev['date']}  {rev['description'].strip().upper()}",
               f"sheet {sid} revision_entry")
    x = b[0] + tri * 1.8
    if x + tm.text_width(s, size) > b[2] + 0.01:
        raise ReviseError(f"sheet {sid} revision_entry: '{s}' does not fit the box at {size:.1f} pt; widen the box "
                          "or shorten revision.description")
    page.text(x, cy - size * 0.35, s, size=size, region="revise", role="revise", collide=False)


def _original(sh: dict, base_dir: str):
    """The sheet's original (a pdfpage.VectorPage or a raster.Raster), its file name and sheet size in inches."""
    sid = sh["sheet_id"]
    key = "page_pdf" if sh.get("page_pdf") is not None else "image"
    path = os.path.join(base_dir, sh[key])
    _need(inside_dir(path, base_dir), f"sheet {sid}: {key} must be inside the revise.json folder")
    _need(os.path.isfile(path), f"sheet {sid}: no {key} at {path}")
    if key == "page_pdf":
        try:
            vp = load_page(path)
        except PageError as exc:
            raise ReviseError(f"sheet {sid}: page_pdf {sh[key]}: {exc}") from None
        return vp, sh[key], vp.width / PT, vp.height / PT
    r = load_raster(path)
    px_w, px_h = r.display_size
    if sh.get("dpi") is not None:
        return r, sh[key], px_w / float(sh["dpi"]), px_h / float(sh["dpi"])
    w_in, h_in = (float(v) for v in sh["paper_in"])
    if abs((w_in / h_in) - (px_w / px_h)) > 0.02 * (px_w / px_h):
        raise ReviseError(f"sheet {sid}: paper_in {w_in} x {h_in} in does not match the image's shape "
                          f"({px_w} x {px_h} px)")
    return r, sh[key], w_in, h_in


def build_page(sh: dict, spec: dict, base_dir: str) -> tuple[Page, dict]:
    sid = sh["sheet_id"]
    original, file_name, w_in, h_in = _original(sh, base_dir)
    frame = _Frame(w_in * PT, h_in * PT)
    page = Page(sid, frame.w, frame.h)
    page.title = str(sh.get("title") or "")
    page.image(original, (0, 0, frame.w, frame.h), fit="fill", layer="back",
               record={"id": "original", "kind": "original_sheet", "path": file_name})
    resub = spec["mode"] == "resubmittal"
    report = {"sheet_id": sid, "paper_in": [round(w_in, 3), round(h_in, 3)], "changes": []}
    if isinstance(original, VectorPage):
        report.update({"page_pdf": file_name, "page_pdf_sha256": original.sha256})
    else:
        px_w, px_h = original.display_size
        report.update({"image": file_name, "image_sha256": original.sha256, "px": [px_w, px_h],
                       "dpi": round(px_w / w_in, 1)})
    for ch in sh["changes"]:
        cw = f"sheet {sid} change {ch['id']}"
        b = frame.box(_box(ch["box"], cw))
        kind = next(k for k in KINDS if k in ch)
        covered = bool(ch.get("cover", True) or kind == "remove")
        if covered:
            _cover(page, b)
        used = b
        if kind == "text":
            used = _text(page, b, ch["text"], frame, cw)
        elif kind == "table":
            used = _table(page, b, ch["table"], frame, cw)
        elif kind == "detail":
            used = _detail(page, b, ch["detail"], base_dir, cw)
        if covered:
            used = b  # everything painted over changed, so the cloud takes in the whole box
        if ch.get("leader_to"):
            x, y = ch["leader_to"]
            _leader(page, b, (x * frame.w, (1.0 - y) * frame.h))
        row = {"id": ch["id"], "kind": kind, "what": ch["what"].strip(), "box": list(ch["box"]),
               "cover": covered}
        if ch.get("comment"):
            row["comment"] = ch["comment"].strip()
        if ch.get("leader_to"):
            row["leader_to"] = list(ch["leader_to"])
        if resub:
            # The cloud hugs what changed: the drawn content, or the whole box where it was painted over.
            cloud = frame.box(_box(ch["cloud"], cw)) if ch.get("cloud") else used
            # Smaller scallops on a small change, so a cloud around one note in a dense list
            # stays in the gaps between its neighbours as far as it can.
            r = min(6.0, max(1.5, min(cloud[2] - cloud[0], cloud[3] - cloud[1]) / 10))
            pad = min(CLOUD_PAD, r / 3)
            cloud = (cloud[0] - pad, cloud[1] - pad, cloud[2] + pad, cloud[3] + pad)
            corner = ch.get("delta_corner", "tr")
            _need(corner in ("tr", "tl", "br", "bl"), f"{cw}: delta_corner must be tr, tl, br or bl")
            # cloud_box centres the 11 pt delta r + 8 pt outside the cloud's corner.
            dx = cloud[2] + r + 8 + 7 if "r" in corner else cloud[0] - r - 8 - 7
            dy = cloud[3] + 7 if "t" in corner else cloud[1] - 5
            _need(cloud[0] >= 0 and cloud[1] >= 0 and cloud[2] <= frame.w and cloud[3] <= frame.h
                  and 0 <= dx <= frame.w and 0 <= dy <= frame.h,
                  f"{cw}: the cloud or its delta tag would run off the sheet; move the box in from the edge or pick "
                  "another delta_corner")
            cloud_box(page, cloud, spec["revision"]["n"], r=r, corner=corner, region="revise")
            row["delta"] = spec["revision"]["n"]
            row["cloud"] = frame.frac(cloud)
        report["changes"].append(row)
    if resub:
        _revision_entry(page, frame.box(_box(sh["revision_entry"]["box"], f"sheet {sid}")), spec["revision"],
                        sh["revision_entry"].get("text"), sid)
    if "dpi" in report:
        report["warning"] = (f"drawn over a picture of the sheet ({report['dpi']} dpi), not the sheet's own PDF page: "
                             "use download.vector_page from crossbeam_get_sheet_image download: true as page_pdf "
                             "when it is there")
    return page, report


def _response_md(spec: dict, reports: list) -> str:
    rev = spec["revision"]
    lines = [f"# Revision {rev['n']} ({rev['date']}): {rev['description'].strip()}", "",
             "Every clouded change, by the comment it answers. Write the response sheet from this list "
             "(templates/response-sheet.md); a comment with no change here needs a written answer instead.", "",
             "| Comment | Sheet | Delta | Change |", "|---|---|---|---|"]
    rows = sorted(((c["comment"], r["sheet_id"], c["what"]) for r in reports for c in r["changes"]),
                  key=lambda t: (_natural(t[0]), _natural(t[1])))
    for comment, sid, what in rows:
        lines.append(f"| {_cell(comment)} | {_cell(sid)} | {rev['n']} | {_cell(what)} |")
    return "\n".join(lines) + "\n"


def _cell(s: str) -> str:
    return s.replace("|", "/").replace("\n", " ")


def _natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def revise(spec_path: str, out_dir: str | None = None) -> dict:
    """Draw every revised sheet in spec_path. Returns the report (also written to out_dir)."""
    spec = load_spec(spec_path)
    base = os.path.dirname(os.path.abspath(spec_path))
    out = os.path.abspath(out_dir or os.path.join(base, "revised"))
    _need(inside_dir(out, base), f"--out {out} must be inside the revise.json folder {base}")
    pages, reports = [], []
    for sh in spec["sheets"]:
        page, report = build_page(sh, spec, base)
        pages.append(page)
        reports.append(report)
    os.makedirs(out, exist_ok=True)
    name = spec["set_name"]
    sheet_pdfs = {}
    for page in pages:
        fn = f"{name}-{_safe(page.sheet_id)}.pdf"
        write_pdf([page], os.path.join(out, fn), title=f"{name} {page.sheet_id}")
        sheet_pdfs[page.sheet_id] = fn
    set_pdf = f"{name}.pdf"
    write_pdf(pages, os.path.join(out, set_pdf), title=name)
    report = {"schema": SCHEMA, "mode": spec["mode"], "set_name": name, "source": spec.get("source"),
              "revision": spec.get("revision"), "set_pdf": set_pdf, "sheet_pdfs": sheet_pdfs, "sheets": reports}
    if spec["mode"] == "resubmittal":
        with open(os.path.join(out, "response.md"), "w", encoding="utf-8") as fh:
            fh.write(_response_md(spec, reports))
        report["response"] = "response.md"
    with open(os.path.join(out, "revise-report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    # The sidecar `permitkit preview` reads, so the revised sheets render to PNG like a build.
    # File-safe ids: preview names its PNGs after them.
    sidecar = {"kind": "revise", "sheet_pdfs": {_safe(sid): fn for sid, fn in sheet_pdfs.items()},
               "sheets": [{"id": _safe(r["sheet_id"]), "size_in": r["paper_in"]} for r in reports],
               "paths": {"project": os.path.relpath(os.path.abspath(spec_path), out)}}
    with open(os.path.join(out, "build.json"), "w", encoding="utf-8") as fh:
        json.dump(sidecar, fh, indent=1)
    return report


def _safe(sid: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", sid).strip("_") or "sheet"
