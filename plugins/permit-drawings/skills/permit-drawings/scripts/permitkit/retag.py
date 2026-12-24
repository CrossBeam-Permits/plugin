"""Give a changed window or door its own tag on somebody else's sheets, with its own schedule row.

    python3 -m permitkit retag patch/revise.json --part opening-12 --old WB01 --new WB03 --row 4 \\
        --set "800=1000" --set "2'-7 1/2\\"=3'-3 3/8\\""

A tag names a type. When one window of a type changes size, either every window with that tag changes, or this one
gets a tag of its own. Which of the two is a decision, so `permitkit patch` only asks. This writes the answer into
revise.json: the tag beside the part on every sheet that draws the change, and a copy of the type's schedule row in
the table's first empty row, or at its foot, with the words that differ. Leave --new out to change the words in the
type's own row instead.
"""
from __future__ import annotations

import json
import math
import os

from . import place
from .answers import READ, STAMP, question
from .patchset import PatchError, _short, _title, scaled
from .pdfmarks import Sheet
from .pdfpage import PageError, load
from .redraw import grown, inside, overlap

#: The tag stands within this many points of the change's box.
NEAR = 40.0


def retag(spec_path: str, part: str, old: str, new: str = "", row: int | None = None, words: dict | None = None) -> dict:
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
        _row(spec, sheet(row), row, old, new, words or {})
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

def _row(spec, sheet, page, old, new, words) -> None:
    w, h = sheet.width, sheet.height
    used = [[v * (w, h)[i % 2] for i, v in enumerate(c["box"])] for s in spec["sheets"] if s["page"] == page for c in s["changes"]]
    mine, table = _find_row(sheet, old, page, used)
    printed = [p for p in sheet.phrases() if inside(p.mid, mine)]
    texts = [p.text.strip() for p in printed]
    for k in words:
        if texts.count(k) != 1:
            raise PatchError(f"page {page}: {k!r} is printed {texts.count(k)} times in the row of {old}, which prints: {' | '.join(texts)}")
    if new:
        redraw, box = _new_row(sheet, mine, table, {old: new, **words}, page)
        what = f"schedule row {new} added"
    else:
        box = grown(mine, 1.0)
        redraw = {"words": [{"old": p.text.strip(), "new": words[p.text.strip()], "at": list(p.mid)} for p in printed if p.text.strip() in words]}
        what = f"schedule row {old} changed"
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
            beside["redraw"].setdefault(k, []).extend(_short(items))
        return
    s = {"sheet_id": f"page-{page}", "title": _title(sheet.phrases(), w, h), "page_pdf": "original.pdf", "page": page,
         "stamp": {"ask": STAMP, "answer": ""}, "questions": [question(READ, near={old: texts})], "changes": [change]}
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
        raise PatchError(f"page {page}: {tag} stands in {len(found)} ruled table rows, so its schedule row cannot be told. Write the "
                         "change by hand (references/patch-sheets.md)")
    _, top, foot = found[0]
    last = foot
    for r in sorted(r for r in level if r[0] > foot[0] and _same(r, top)):
        if r[0] - last[0] > 4 * (foot[0] - top[0]):
            break
        last = r
    # an empty row under it, as high as this one, takes the new tag before the table grows
    rows = sorted({round(r[0], 1): r for r in level if foot[0] - 0.5 <= r[0] <= last[0] + 0.5 and _same(r, top)}.values())
    printed = [p.mid for p in sheet.phrases()]
    empty = next((a[0] for a, b in zip(rows, rows[1:]) if abs(b[0] - a[0] - foot[0] + top[0]) < 1.5
                  and not any(inside(q, (top[1], a[0], top[2], b[0])) for q in printed)
                  and not any(overlap(u, (top[1], a[0] + 3, top[2], b[0] - 3)) for u in used)), None)
    if empty is None and any(overlap(u, (top[1], last[0] - 2, top[2], last[0] + 2)) for u in used):
        raise PatchError(f"page {page}: a change already adds a row at the foot of this table. Write this one by hand (references/patch-sheets.md)")
    return (top[1], top[0], top[2], foot[0]), (top[1], top[2], last[0], empty)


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
