"""Give a changed window or door its own tag on somebody else's sheets, with its own schedule row.

    python3 -m permitkit retag patch/revise.json --part opening-12 --old WB01 --new WB03 --row 4 \\
        --set "800=1000" --set "2'-7 1/2\\"=3'-3 3/8\\""

A tag names a type. When one window of a type changes size, either every window with that tag changes, or this one
gets a tag of its own. Which of the two is a decision, so `permitkit patch` only asks. This writes the answer into
revise.json: the tag beside the part on every sheet that draws the change, and a copy of the type's schedule row in
the table's first empty row, or at its foot, with the words that differ. Leave --new out to change the words in the
type's own row instead.

A table is told by its ruled lines and its two sides. For one without them, or a tag that stands in more than one
table, look at the sheet and give a box around the old tag's row, as 0-1 fractions: --row-box 0.61,0.32,0.93,0.34.
In a scan the words cannot be read here, so say also what that row prints, cell by cell: --cells "B | 3'-0\" | EGRESS".
"""
from __future__ import annotations

import json
import math
import os

from . import place
from .answers import READ, STAMP, question
from .patchset import PatchError, _short, _title, scaled, scanned, turned
from .pdfmarks import Sheet
from .pdfpage import PageError, load
from .pixels import around_mid
from .redraw import grown, inside, overlap
from .textmetrics import text_width

#: The tag stands within this many points of the change's box.
NEAR = 40.0


def retag(spec_path: str, part: str, old: str, new: str = "", row: int | None = None, words: dict | None = None,
          row_box=None, cells=None) -> dict:
    with open(spec_path, encoding="utf-8") as fh:
        spec = json.load(fh)
    pdf = os.path.join(os.path.dirname(os.path.abspath(spec_path)), "original.pdf")
    sheet = lambda n: _sheet(pdf, n)
    done, by_hand = [], []
    if new:
        for s in spec["sheets"]:
            c = next((c for c in s["changes"] if part in c.get("parts", ()) and c.get("redraw") is not None), None)
            if c is not None:
                (done if _tag(sheet(s["page"]), c, part, old, new, s) else by_hand).append(s["page"])
        if not done and not by_hand:
            raise PatchError(f"no sheet of {spec_path} draws a change of {part}")
    if row is not None:
        _row(spec, sheet(row), row, old, new, words or {}, row_box, cells)
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, indent=1, ensure_ascii=False)
    out = {"tag": f"{old} -> {new}" if new else old, "changed_on_pages": done}
    if by_hand:
        out["change_by_hand"] = {"pages": by_hand, "why": f"{old} is not printed as text beside the part there. Look: it may be "
                                 "in a picture, or this sheet has no tags"}
    if row is not None:
        out["schedule"] = {"page": row, "row": f"a new row {new}" if new else f"{old}'s own row", "words": words or {}}
    return out


def _sheet(pdf, n) -> Sheet:
    try:
        return Sheet(load(pdf, n))
    except PageError as exc:
        raise PatchError(f"page {n}: {exc}") from None


def _tag(sheet, change, part, old, new, spec_sheet) -> bool:
    """Put the new tag where the old one stands beside this part. False when it is not printed there."""
    w, h = sheet.width, sheet.height
    mine = [d for d in change["redraw"].get("words", ()) if d["old"] == old]
    if len(mine) == 1:
        mine[0]["new"] = new
        return True
    near = next((q["near"].get(part) for q in spec_sheet.get("questions", ()) if q.get("near")), None) or []
    spots = [(x * w, y * h) for text, x, y in near if text == old]
    box = [v * (w, h)[i % 2] for i, v in enumerate(change["box"])]
    gap = lambda p: math.hypot(max(box[0] - p[0], p[0] - box[2], 0), max(box[1] - p[1], p[1] - box[3], 0))
    spots = [p for p in spots if gap(p) < NEAR] or [p.mid for p in sheet.phrases() if p.text.strip() == old and gap(p.mid) < NEAR]
    if not spots:
        return False
    spot = min(spots, key=gap) if len(mine) < 2 else spots[0]
    if len(mine) > 1:                       # several windows of this type moved together: the one nearest this part
        entry = min(mine, key=lambda d: math.dist(_mid(d["box"], w, h), spot))
        entry["new"] = new
        return True
    p = next(p for p in sheet.phrases() if p.text.strip() == old and math.dist(p.mid, spot) < 2)
    change["redraw"].setdefault("words", []).append(_short({"old": old, "new": new, "at": [p.mid[0] / w, p.mid[1] / h]}))
    b = grown(p.box, 0.6 * p.size)
    change["box"] = _short([min(change["box"][0], b[0] / w), min(change["box"][1], b[1] / h),
                            max(change["box"][2], b[2] / w), max(change["box"][3], b[3] / h)])
    return True


def _mid(b, w, h) -> tuple:
    return (b[0] + b[2]) / 2 * w, (b[1] + b[3]) / 2 * h


# ------------------------------------------------------------------ the schedule

def _row(spec, sheet, page, old, new, words, row_box=None, cells=None) -> None:
    w, h = sheet.width, sheet.height
    used = [[v * (w, h)[i % 2] for i, v in enumerate(c["box"])] for s in spec["sheets"] if s["page"] == page for c in s["changes"]]
    around = row_box and [v * (w, h)[i % 2] for i, v in enumerate(row_box)]
    if cells:
        tilts = (c["redraw"].get("tilt") for s in spec["sheets"] if s["page"] == page for c in s["changes"] if c.get("redraw"))
        redraw, box, texts = _scanned_row(sheet, old, new, words, page, around, cells, used, next(filter(None, tilts), None))
    else:
        redraw, box, texts = _printed_row(sheet, old, new, words, page, around, used)
    what = f"schedule row {new} added" if new else f"schedule row {old} changed"
    _keep(spec, sheet, page, what, redraw, box, {old: texts})


def _once(words, texts, old, page) -> None:
    for k in words:
        if texts.count(k) != 1:
            raise PatchError(f"page {page}: {k!r} is printed {texts.count(k)} times in the row of {old}, which prints: {' | '.join(texts)}")


def _printed_row(sheet, old, new, words, page, around, used) -> tuple:
    """(the redraw, its box, what the old row prints) for a table whose words are text."""
    if around:
        mine, table = _boxed_row(sheet, old, page, around, used)
    else:
        mine, table = _find_row(sheet, old, page, used)
    printed = [p for p in sheet.phrases() if inside(p.mid, mine)]
    texts = [p.text.strip() for p in printed]
    _once(words, texts, old, page)
    if new:
        return *_new_row(sheet, mine, table, {old: new, **words}, page), texts
    return {"words": [{"old": p.text.strip(), "new": words[p.text.strip()], "at": list(p.mid)} for p in printed if p.text.strip() in words]}, grown(mine, 1.0), texts


def _scanned_row(sheet, old, new, words, page, around, cells, used, tilt) -> tuple:
    """The same for a table in a picture: `cells` is what somebody read in the old row. The row is copied as a picture and
    the cells that differ are typed again, as large as they were."""
    if not around:
        raise PatchError("--cells goes with --row-box, the box around that row")
    scan = scanned(sheet, tilt)
    if scan is None:
        raise PatchError(f"page {page}: this table is no picture, or pdftoppm is not installed, so it cannot be read here")
    if cells.count(old) != 1:
        raise PatchError(f"--cells has {old} {cells.count(old)} times. It is what the row of {old} prints, cell by cell, with | between: {' | '.join(cells)}")
    _once(words, cells, old, page)
    st = scan.straight
    box = around_mid(st.to, around)
    used = [around_mid(st.to, u) for u in used]
    lines = place.Lines(scan.lines)
    mid = (box[1] + box[3]) / 2
    level, top, foot = _ruled(lines, box, mid)
    if not top or not foot:
        raise PatchError(f"page {page}: no line above and under that row was found in the picture. Copy the row by hand (references/patch-sheets.md, section 5)")
    left, right, high = top[1], top[2], foot[0] - top[0]
    sides = [left]
    for x in sorted(r[0] for r in lines.up if r[1] < mid < r[2] and left + 3 < r[0] < right - 3 and r[2] - r[1] > 0.8 * high):
        if x - sides[-1] > 3:
            sides.append(x)
    sides.append(right)
    if len(sides) - 1 != len(cells):
        raise PatchError(f"page {page}: that row has {len(sides) - 1} cells between its lines, and --cells gives {len(cells)}. Give one for each, empty ones too")
    typed = [_typed(scan, (a, top[0], b, foot[0]), text, new if text == old and new else words[text], text == old, page)
             for a, b, text in zip(sides, sides[1:], cells) if text in words or (new and text == old)]
    row, down = (left - 1.5, top[0] - 1.5, right + 1.5, foot[0] + 1.5), 0.0
    if new:
        down = _room(scan, level, sides, top, foot, used, page) - top[0]
    to = (row[0], row[1] + down, row[2], row[3] + down)
    lay = lambda b: list(turned(b, st))
    redraw = {"words": [{**x, "box": lay((x["box"][0], x["box"][1] + down, x["box"][2], x["box"][3] + down)), "paper": list(scan.paper)} for x in typed]}
    if new:
        redraw["pieces"] = [{"from": lay(row), "to": lay(to)}]
    if st.tilt:
        redraw["tilt"] = st.tilt
    return redraw, grown(st.around(to), 1.0), cells


def _room(scan, level, sides, top, foot, used, page) -> float:
    """Where the new row starts: the first empty row under this one, or the foot of the table."""
    left, right, high = top[1], top[2], foot[0] - top[0]
    # cell by cell: a crooked row leans, so a box as wide as the table would meet its lines
    bare = lambda a, b: not any(scan.dark_in((x0 + 2, a + 2, x1 - 2, b)) for x0, x1 in zip(sides, sides[1:]))
    free = lambda a: not any(u[0] < right and left < u[2] and min(u[3], a + high) - max(u[1], a) > high / 2 for u in used)
    at = foot[0]
    for r in sorted(r for r in level if r[0] > foot[0] + 0.5 and _same(r, top)):
        if r[0] - at > 4 * high:
            break
        if abs(r[0] - at - high) < 1.5 and free(at) and bare(at, r[0] - 2):
            return at
        at = r[0]
    if at + high + 2 > scan.h * scan.k or not free(at) or not bare(at, at + high + 4):
        raise PatchError(f"page {page}: there is no room for one more row under the table. Move what stands under it, or say so in other_sheets")
    return at


#: The height of capitals and figures, and of a word with letters that hang or brackets, as a share of the text size.
CAPS, FULL = 0.72, 0.93


def _typed(scan, cell, old, new, is_tag, page) -> dict:
    """One cell's word, set again where it stands: as large, and from the same side."""
    inner = grown(cell, -2.0)
    ink = scan.letters(inner, 0.7 * (cell[3] - cell[1]))
    if not ink:
        raise PatchError(f"page {page}: {old!r} could not be told from the rest of its cell. Set that word by hand (references/patch-sheets.md, section 5)")
    size = (ink[3] - ink[1] - scan.k) / (FULL if any(c in "()[]{}/,;gjpqyQ" for c in old) else CAPS)     # a scan's edges are a pixel wide
    by_width = (ink[2] - ink[0]) / max(text_width(old, 1.0), 1e-6)
    if len(old) > 3 and abs(by_width - size) < 0.2 * size:                     # a longer word says it better
        size = by_width
    size = min(size, size * (inner[2] - inner[0]) / max(text_width(new, size), 1e-6))
    wide, mid = text_width(new, size) / 2, (ink[0] + ink[2]) / 2
    if abs((ink[0] - cell[0]) - (cell[2] - ink[2])) > 3 and not is_tag:        # not in the middle: it starts where the old one did
        mid = ink[0] + wide
    mid = min(max(mid, inner[0] + wide), inner[2] - wide)
    return {"old": old, "new": new, "box": list(grown(ink, 0.7)), "by": [mid - (ink[0] + ink[2]) / 2, 0.0], "size": round(size, 2)}


def _keep(spec, sheet, page, what, redraw, box, near) -> None:
    """Put a table's change into revise.json."""
    w, h = sheet.width, sheet.height
    spec["other_sheets"] = [o for o in spec["other_sheets"] if o["page"] != page]
    s = next((s for s in spec["sheets"] if s["page"] == page), None)
    taken = {c["id"] for c in s["changes"]} if s else set()
    change = {"id": next(f"c{n}" for n in range(1, 1000) if f"c{n}" not in taken), "what": what, "parts": [], "box": [v / (w, h)[i % 2] for i, v in enumerate(box)],
              "redraw": scaled(redraw, 1 / w, 1 / h), **({"comment": ""} if spec["mode"] == "resubmittal" else {})}
    if s:
        beside = next((c for c in s["changes"] if c.get("redraw") and overlap(c["box"], change["box"])), None)
        if beside is None:
            s["changes"].append(_short(change))
            return
        b, c = beside["box"], change["box"]             # the row above it was added too: one spot, one change
        beside["what"] += f"; {what}"
        beside["box"] = _short([min(b[0], c[0]), min(b[1], c[1]), max(b[2], c[2]), max(b[3], c[3])])
        for k, items in change["redraw"].items():
            if k == "tilt":
                beside["redraw"][k] = _short(items)
            else:
                beside["redraw"].setdefault(k, []).extend(_short(items))
        return
    s = {"sheet_id": f"page-{page}", "title": _title(sheet.phrases(), w, h), "page_pdf": "original.pdf", "page": page,
         "stamp": {"ask": STAMP, "answer": ""}, "questions": [question(READ, near=near)], "changes": [change]}
    if spec["mode"] == "resubmittal":
        s["revision_entry"] = {"box": None, "text": None}
    spec["sheets"].append(_short(s))
    spec["sheets"].sort(key=lambda s: s["page"])


def _find_row(sheet, tag, page, used=()) -> tuple:
    """(the row's box, the table's (left, right, foot, top of its first empty row or None)) for the tag's row, from the table's own level lines."""
    lines = place.Lines([ln for m in sheet.marks if m.kind in ("line", "fill") for ln in m.lines])
    level = _across(lines.level)
    found = []
    for p in (p for p in sheet.phrases() if p.text.strip() == tag):
        over = [r for r in level if r[1] < p.box[0] and p.box[2] < r[2]]
        top = max((r for r in over if r[0] < p.mid[1]), default=None)
        foot = min((r for r in over if r[0] > p.mid[1] and top and _same(r, top)), default=None)
        # a table has an upright at both ends; two dimension lines over a plan have not
        if top and _same(top, foot) and foot[0] - top[0] < 12 * p.size and all(
                any(r[1] < p.mid[1] < r[2] for r in lines.near("up", x, 3)) for x in top[1:]):
            found.append((p, top, foot))
    if len(found) != 1:
        raise PatchError(f"page {page}: {tag} stands in {len(found)} ruled table rows, so its schedule row cannot be told. Look at "
                         "the sheet, and give a box around that row with --row-box X0,Y0,X1,Y1 (0-1 fractions)")
    _, top, foot = found[0]
    last = foot
    for r in sorted(r for r in level if r[0] > foot[0] and _same(r, top)):
        if r[0] - last[0] > 4 * (foot[0] - top[0]):
            break
        last = r
    mine = (top[1], top[0], top[2], foot[0])
    return mine, _below(sheet, mine, [r[0] for r in level if foot[0] - 0.5 <= r[0] <= last[0] + 0.5 and _same(r, top)], page, used)


def _below(sheet, mine, rules, page, used) -> tuple:
    """The table under this row: (left, right, its foot, the top of its first empty row or None). An empty row as high
    as this one takes the new tag before the table grows."""
    left, top, right, foot = mine
    rules = sorted({round(y, 1): y for y in rules}.values())
    printed = [p.mid for p in sheet.phrases()]
    empty = next((a for a, b in zip(rules, rules[1:]) if abs(b - a - foot + top) < 1.5
                  and not any(inside(q, (left, a, right, b)) for q in printed)
                  and not any(overlap(u, (left, a + 3, right, b - 3)) for u in used)), None)
    if empty is None and any(overlap(u, (left, rules[-1] - 2, right, rules[-1] + 2)) for u in used):
        raise PatchError(f"page {page}: a change already adds a row at the foot of this table. Write this one by hand (references/patch-sheets.md)")
    return left, right, rules[-1], empty


def _boxed_row(sheet, tag, page, box, used) -> tuple:
    """As _find_row, for a row somebody looked up and drew a box around: a table without sides, or without any lines."""
    tags = [p for p in sheet.phrases() if p.text.strip() == tag and inside(p.mid, box)]
    if len(tags) != 1:
        raise PatchError(f"page {page}: {tag} is printed {len(tags)} times in --row-box. The box goes around the row of {tag}, and that row alone")
    lines = place.Lines([ln for m in sheet.marks if m.kind in ("line", "fill") for ln in m.lines])
    across, top, foot = _ruled(lines, box, tags[0].mid[1])
    if top and foot and _same(top, foot):
        mine = (top[1], top[0], top[2], foot[0])
        rules = [r[0] for r in across if _same(r, top)]
    else:                                                       # no lines between the rows: the rows are where the words are
        mine, rules = _worded(sheet, tags[0], box)
    foot_at = last = mine[3]
    under = [foot_at]
    for at in sorted(rules):
        if at > last + 0.5:
            if at - last > 4 * (foot_at - mine[1]):
                break
            under.append(at)
            last = at
    return mine, _below(sheet, mine, under, page, used)


def _ruled(lines, box, mid) -> tuple:
    """(the level lines over the box, the one above the row, the one under it): None for a line that is not there."""
    level = [r for r in _across(lines.level) if min(r[2], box[2]) - max(r[1], box[0]) > 0.8 * (box[2] - box[0])]
    slack = 0.6 * (box[3] - box[1])
    return (level, max((r for r in level if r[0] < mid and abs(r[0] - box[1]) < slack), default=None),
            min((r for r in level if r[0] > mid and abs(r[0] - box[3]) < slack), default=None))


def _worded(sheet, tag, box) -> tuple:
    """(the row, the borders of the rows under it) from the words alone: rows as far apart as the tags in this column."""
    column = sorted((p for p in sheet.phrases() if min(abs(p.mid[0] - tag.mid[0]), abs(p.box[0] - tag.box[0])) < 2 and abs(p.size - tag.size) < 0.5),
                    key=lambda p: p.mid[1])
    at = column.index(tag)
    gaps = [abs(q.mid[1] - tag.mid[1]) for q in column[max(at - 1, 0):at + 2] if q is not tag]
    high = min(gaps, default=0)
    if not high or not 0.6 < high / (box[3] - box[1]) < 1.7:
        high = box[3] - box[1]
    row = (box[0], tag.mid[1] - high / 2, box[2], tag.mid[1] + high / 2)
    borders, y = [], tag.mid[1]
    for q in column[at + 1:]:
        if q.mid[1] - y > 1.5 * high:
            break
        y = q.mid[1]
        borders.append(y + high / 2)
    return row, borders


def _across(rows) -> list:
    """Level lines whose pieces (one per cell, often) touch, as one line; a hair of difference in height is the same."""
    out: list = []
    for at, lo, hi in sorted(rows, key=lambda r: (round(r[0]), r[1])):
        if out and abs(out[-1][0] - at) < 0.8 and abs(lo - out[-1][2]) < 1.5:
            out[-1][2] = hi
        else:
            out.append([at, lo, hi])
    return [tuple(r) for r in out]


def _same(a, b) -> bool:
    return bool(a and b) and abs(a[1] - b[1]) < 3 and abs(a[2] - b[2]) < 3


def _new_row(sheet, mine, table, swap, page) -> tuple:
    left, right, foot, empty = table
    high = mine[3] - mine[1]
    e = 1.0
    row = (left - e, mine[1] - 0.6, right + e, mine[3] + 0.6)
    if empty is not None:
        down = empty - mine[1]
        to = [row[0], row[1] + down, row[2], row[3] + down]
        return {"rows": [{"from": list(row), "to": to, "words": swap, "lines": True}]}, grown(to, 2.0)
    room = (left + 2, foot + 1.5, right - 2, foot + high + 1.5)
    taken = [m.box for m in sheet.marks if m.kind in ("line", "text") and overlap(m.box, room)
             and not (m.box[0] < left and m.box[2] > right and m.box[1] < foot and m.box[3] > room[3])]
    if taken or room[3] > sheet.height:
        raise PatchError(f"page {page}: there is no room for one more row under the table. Move what stands under it, or say so in other_sheets")
    down = foot - mine[1]
    return ({"pieces": [{"from": [left - e, foot - e, right + e, foot + e], "to": [left - e, foot - e + high, right + e, foot + e + high]}],
             "rows": [{"from": list(row), "to": [row[0], row[1] + down, row[2], row[3] + down], "words": swap, "lines": True}]},
            (left - 3, foot - 3, right + 3, foot + high + 3))
