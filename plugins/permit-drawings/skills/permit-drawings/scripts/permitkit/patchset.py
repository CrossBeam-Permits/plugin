"""Draw a 3D change on a plan set someone else drew.

    python3 -m permitkit patch --before old.json --after new.json --set plans.pdf --out patch

`draft` reads every page of the person's own PDF, finds the views of the 3D on it by itself (place.py), works out
what each change of the 3D moves there (patch.py) and writes `patch/revise.json`: one `redraw` change per spot. It
draws nothing yet. The file also holds what code cannot decide, as empty answers: what every other sheet needs and
who decides, what the notes and names around each moved part say, and whose stamp a sheet carries. `permitkit
revise` refuses the file until each one is answered (`open_answers`), then draws, and `check` measures the new
sheets against the new 3D before anything is saved.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from . import beside, patch, pixels, place
from .answers import BY_HAND, PICTURED, READ, STAMP, STANDARD, question
from .display import Page
from .pdf import write_pdf
from .pdfmarks import Sheet
from .pdfpage import PageError, count_pages, load
from .redraw import PICTURE, grown, inside, overlap

SCHEMA = "permitkit-revise/1"
#: A moved line must sit this close to where the new 3D has it, in inches of the house.
CLOSE_IN = 0.75
_BOXES = ("from", "to", "box", "within")
_LISTS = ("wipes", "pieces", "cuts", "fills", "words", "rows")

class PatchError(ValueError):
    """The two 3Ds or the plan set cannot be used as they are."""


# ------------------------------------------------------------------ 0-1 fractions and sheet points

def scaled(redraw: dict, w: float, h: float) -> dict:
    """The redraw's boxes and movements times (w, h): fractions to points, or back with 1/w and 1/h."""
    at = lambda v: [x * (w if i % 2 == 0 else h) for i, x in enumerate(v)]
    one = lambda d: {k: [at(b) for b in v] if k == "keep" else at(v) if v is not None and k in (*_BOXES, "by", "at") else v for k, v in d.items()}
    return {k: [one(d) for d in v] if k in _LISTS else v for k, v in redraw.items()}


def _short(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (list, tuple)):
        return [_short(v) for v in value]
    if isinstance(value, dict):
        return {k: _short(v) for k, v in value.items()}
    return value


# ------------------------------------------------------------------ the draft

def _pictures(sheet) -> list:
    """The boxes of the drawings on a page that are pictures, blocks that touch taken together."""
    boxes = [m.box for m in sheet.marks if m.kind == "picture" and min(m.box[2] - m.box[0], m.box[3] - m.box[1]) >= PICTURE]
    out: list = []
    for b in boxes:
        while (hit := next((c for c in out if overlap(grown(b, 1.0), c)), None)) is not None:
            out.remove(hit)
            b = min(b[0], hit[0]), min(b[1], hit[1]), max(b[2], hit[2]), max(b[3], hit[3])
        out.append(b)
    area = sheet.width * sheet.height
    return [b for b in out if (b[2] - b[0]) * (b[3] - b[1]) > 0.02 * area]


def _seen(sheet, before, after, find=True, tilt=None) -> tuple:
    """How the 3D lies on a sheet: (read from its lines, read from its pictures or None, why not)."""
    sp = patch.SheetPatch("", sheet, before, after, find=find)
    boxes = _pictures(sheet)
    if not boxes:
        return sp, None, ""
    page = Page("sheet", sheet.width, sheet.height)
    page.image(sheet.vp, (0, 0, sheet.width, sheet.height), fit="fill", layer="back")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "page.pdf")
        write_pdf([page], path)
        got = pixels.read(path, 1, boxes, tilt=tilt)
    if got is None:
        return sp, None, "part of this page is a picture and pdftoppm is not installed, so it could not be read"
    pic = patch.SheetPatch("", sheet, before, after, lines=place.Lines(got.lines), tilt=got.tilt, find=find, picture=True, scan=got)
    return sp, pic, ""


def _page(job):
    """One page's draft, as plain data. Runs in a worker process."""
    path, number, before, after = job
    try:
        sheet = Sheet(load(path, number))
    except PageError as exc:
        return {"page": number, "error": str(exc)}
    w, h = sheet.width, sheet.height
    found = patch.changes(before, after)
    sp, pic, blind = _seen(sheet, before, after)
    drafts = [(sp.draft(found), None)]
    if pic and pic.views:
        drafts.append((pic.draft(found), pic.scan))
    changes, against = [], []
    at = lambda b: [v / (h if k % 2 else w) for k, v in enumerate(b)]
    for d, scan in drafts:
        seen = scan.straight.around if scan else (lambda b: b)
        for g in _joined(d.groups, seen):
            body = _body(g)
            box = grown(g.box, 1.0)
            if scan and scan.paper:
                for x in body.get("wipes", []) + body["words"]:
                    x["paper"] = scan.paper
            if scan and scan.tilt:
                st = scan.straight
                body = {k: [{n: _turned(v, st) if n in _BOXES and v else v for n, v in x.items()} for x in items]
                        for k, items in body.items()}
                body["tilt"], box = st.tilt, st.around(box)
            box = max(box[0], 0), max(box[1], 0), min(box[2], w), min(box[3], h)
            changes.append({"id": f"c{len(changes) + 1}", "what": g.what, "parts": g.parts,
                            "box": [box[0] / w, box[1] / h, box[2] / w, box[3] / h],
                            "redraw": scaled({k: v for k, v in body.items() if v}, 1 / w, 1 / h)})
            against += [{**{k: t[k] for k in ("wall", "what", "side", "house", "mark", "runs_into")}, "change": changes[-1]["id"],
                         "from": at(t["box"]), "to": at([v + t["by"][k % 2] for k, v in enumerate(t["box"])]),
                         "words": [{"old": p.text.strip(), "at": at(p.mid)} for p in t["words"]],
                         **{k: [at(b) for b in t[k]] for k in ("keep", "touches")}, "can": t["can"], "end": _end(t["end"], at),
                         "sizes": [{k: {**scaled(_body(s), 1 / w, 1 / h), "box": at(s.box)} for k, s in size.items() if s} for size in t["sizes"]]}
                        for t in g.against]
    skipped = list(dict.fromkeys(x for d, _ in drafts for x in d.skipped))
    look = [x for d, _ in drafts for x in d.look] + ([PICTURED] if len(drafts) > 1 and drafts[1][0].groups else [])
    return _short({"page": number, "views": [v.report() for d, _ in drafts for v in d.views], "changes": changes,
                   "unsure": [*sp.unsure, *(pic.unsure if pic else ())],
                   "skipped": [f"{', '.join(p for p, y in skipped if y == why)}: {why}" for why in dict.fromkeys(y for _, y in skipped)],
                   "look": list(dict.fromkeys(look)), "near": _once(x for d, _ in drafts for x in d.near.items()),
                   "beside": against, "pictures": bool(pic or blind), "blind": blind, "title": _title(sp.phrases, w, h)})


def _body(g) -> dict:
    """A group as the `redraw` of a change."""
    body = {k: v for k in ("wipes", "pieces", "cuts", "fills") for v in [getattr(g, k)] if v}
    body["pieces"] = [{k: v for k, v in p.items() if k != "order"} for p in sorted(g.pieces, key=lambda p: p.get("order", 1))]
    body["words"] = [{k: v for k, v in x.items() if k != "area"} for x in g.words]
    return body


def _end(end, at) -> dict:
    """beside.find's `end` in shares of the sheet."""
    if not end:
        return {}
    return {"from": at(end["from"]), "to": at(end["to"]), "words": [{"old": p.text.strip(), "at": at(p.mid), "by": at(by)} for p, by in end["words"]],
            "keep": [at(b) for b in end["keep"]], "cuts": [{k: at(b) for k, b in c.items()} for c in end["cuts"]]}


def _once(near) -> dict:
    """Words around each part, each word only under the first part it stands near."""
    seen, out = set(), {}
    for part, words in near:
        out[part] = [w for w in words if tuple(w) not in seen]
        seen.update(map(tuple, words))
    return {k: v for k, v in out.items() if v}


def _turned(b, st) -> tuple:
    """A box of the straightened sheet, on the crooked one: the same size, around the same spot."""
    x, y = st.back(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
    hw, hh = (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
    return x - hw, y - hh, x + hw, y + hh


def _title(phrases, w, h) -> str:
    """The biggest words in the sheet's bottom right corner, so a page is easy to recognise. Not a sheet number."""
    corner = [p for p in phrases if p.mid[0] > 0.8 * w and p.mid[1] > 0.6 * h]
    return " | ".join(p.text.strip() for p in sorted(corner, key=lambda p: -p.size)[:3])


def _joined(groups, seen=lambda b: b) -> list:
    """Groups whose boxes touch become one change: one spot, one change. seen: a box as it lies on the sheet."""
    out = list(groups)
    again = True
    while again:
        again = False
        for i, a in enumerate(out):
            j = next((j for j in range(i + 1, len(out)) if overlap(grown(seen(a.reach), 2.0), seen(out[j].reach))), None)
            if j is not None:
                b = out.pop(j)
                names = [x for x in dict.fromkeys(a.what.split("; ") + b.what.split("; ")) if x != "dimensions"]
                out[i] = patch.Group("; ".join(names) or "dimensions", list(dict.fromkeys(a.parts + b.parts)),
                                     a.pieces + b.pieces, a.cuts + b.cuts, a.fills + b.fills, a.words + b.words, a.wipes + b.wipes, a.against + b.against)
                again = True
                break
    return out


def draft(before_path, after_path, set_path, out_dir, mode="", name="", pages=None, say=lambda s: None) -> dict:
    """Write out_dir/revise.json and answer what was found. pages: page numbers, or None for every page."""
    before, after = (model(p) for p in (before_path, after_path))
    found = patch.changes(before, after)
    if not found:
        raise PatchError("the two 3Ds have every wall, opening, floor and roof in the same place: there is nothing to draw")
    try:
        total = count_pages(set_path)
    except PageError as exc:
        raise PatchError(f"{set_path}: {exc}") from None
    wanted = [n for n in (pages or range(1, total + 1))]
    if any(not 1 <= n <= total for n in wanted):
        raise PatchError(f"the set has {total} pages")
    path = os.path.join(out_dir, "revise.json")
    if os.path.exists(path):
        raise PatchError(f"{path} is there already, with the answers and changes made in it. Give another --out folder for a new start")
    os.makedirs(out_dir, exist_ok=True)
    file = {}
    for key, src in (("set", set_path), ("before", before_path), ("after", after_path)):
        file[key] = {"set": "original.pdf", "before": "3d-before.json", "after": "3d-after.json"}[key]
        dst = os.path.join(out_dir, file[key])
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)
    results = []
    jobs = [(os.path.join(out_dir, file["set"]), n, before, after) for n in wanted]
    for r in _run(jobs):
        results.append(r)
        say(f"page {r['page']}: " + (r.get("error") or f"{len(r['views'])} view(s) found, {len(r['changes'])} spot(s) to change"))

    resub = mode == "resubmittal"
    sheets, others, asked = [], [], set()
    for r in sorted(results, key=lambda r: r["page"]):
        # which tag a resized opening gets is one decision for the set: asked on the first sheet that shows it
        r["look"] = [q for q in r.get("look", ()) if q not in asked]
        asked.update(q for q in r["look"] if q.startswith("tag: "))
        if r.get("changes"):
            sheet = {"sheet_id": f"page-{r['page']}", "title": r["title"], "page_pdf": file["set"], "page": r["page"],
                     "found": r["views"], "stamp": {"ask": STAMP, "answer": ""},
                     "questions": [question(READ, near=r["near"])] + [question(q) for q in r["look"] + r["skipped"]],
                     "changes": [dict(c, comment="") for c in r["changes"]] if resub else r["changes"]}
            if resub:
                sheet["revision_entry"] = {"box": None, "text": None}
            sheets.append(sheet)
        else:
            others.append({"page": r["page"], "sheet": "", "title": r.get("title", ""), "code_says": _why(r), "needs": "", "who": ""})
    for n in sorted(set(range(1, total + 1)) - set(wanted)):
        others.append({"page": n, "sheet": "", "title": "", "code_says": "not read: left out with --pages", "needs": "", "who": ""})
    spec = {"schema": SCHEMA, "mode": mode, "set_name": name or "revised-plans", "three_d": {"before": file["before"], "after": file["after"]},
            "changed_in_3d": [{"part": c.part, "what": c.what, "person_named_it": ""} for c in found if c.draws],
            "standard_plan": {"ask": STANDARD, "answer": ""},
            "by_hand": _by_hand(found),
            "beside_walls": beside.once({"sheet": f"page-{r['page']}", "page": r["page"], **f} for r in sorted(results, key=lambda r: r["page"]) for f in r.get("beside", ())),
            "sheets": sheets, "other_sheets": others}
    if resub:
        spec["revision"] = {"n": None, "date": "", "description": ""}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, indent=1, ensure_ascii=False)
    return {"spec": path, "changed_in_3d": spec["changed_in_3d"],
            "draw_by_hand": [{k: x[k] for k in ("parts", "what", "why")} for x in spec["by_hand"]],
            "sheets": [{"page": s["page"], "views": [f"{v['view']} {v['of']} at {v['scale']}" for v in s["found"]],
                        "changes": [f"{c['id']}: {c['what']}" + _new_words(c) for c in s["changes"]],
                        "questions": len(s["questions"])} for s in sheets],
            "beside_walls": [{"wall": b["what"], "items": [f"{t['side']}, {t['about']}{': ' if t['words'] else ''}{', '.join(t['words'])} "
                                                           f"({', '.join(o['sheet'] for o in t['on'])})" for t in b["items"]]} for b in spec["beside_walls"]],
            "cannot_patch": [{"page": o["page"], "why": o["code_says"]} for o in others],
            "next": "Look at every page, answer every empty field in revise.json (references/patch-sheets.md), then run "
                    "permitkit revise. It refuses to draw while an answer is missing."}


def _by_hand(found) -> list:
    """What changed in the 3D that the kit cannot draw here, the same thing about many parts once."""
    out: dict = {}
    for c in found:
        if not c.draws:
            key = c.what if c.kind == "other" else f"{c.part}: {c.what}"
            out.setdefault(key, {"parts": [], "what": c.what, "why": c.why, "person_named_it": "", "ask": BY_HAND, "answer": ""})["parts"].append(c.part)
    return list(out.values())


def _new_words(c) -> str:
    new = [f"{w['old']} -> {w['new']}" for w in c["redraw"].get("words", ()) if w["old"] != w["new"]]
    return f" ({', '.join(new)})" if new else ""


def _why(r) -> str:
    """Why this page has no patch, in words."""
    if r.get("error"):
        return f"cannot read this page: {r['error']}"
    if r["skipped"]:
        return "; ".join(r["skipped"])
    if r["views"]:
        return "nothing the kit can move shows in the views found here" + (
            f"; and it cannot place the 3D for certain on another drawing: {r['unsure'][0]}" if r["unsure"] else "")
    if r["unsure"]:
        return f"cannot place the 3D on this page for certain: {r['unsure'][0]}"
    if r["blind"]:
        return r["blind"]
    if r["pictures"]:
        return "no view of the 3D found; part of this page is a picture, so look whether a view is in it"
    return "no plan, elevation or section of the 3D found here"


def _run(jobs):
    """Every page's draft, several at a time where the machine allows it."""
    n = min(len(jobs), os.cpu_count() or 1)
    if n > 1:
        try:
            with ProcessPoolExecutor(n) as pool:
                yield from pool.map(_page, jobs)
            return
        except (OSError, ImportError, NotImplementedError) as exc:      # no shared memory in some sandboxes
            print(f"reading pages one at a time ({exc})", file=sys.stderr)
    yield from map(_page, jobs)


def model(path) -> dict:
    with open(path, encoding="utf-8") as fh:
        m = json.load(fh)
    m = m.get("model", m) if isinstance(m, dict) else m
    if not isinstance(m, dict) or not isinstance(m.get("walls"), list) or not isinstance(m.get("openings"), list):
        raise PatchError(f"{path} is not a CrossBeam 3D (it has no walls and openings): use the file crossbeam_export_model gives")
    return m


# ------------------------------------------------------------------ after drawing

def check(before: dict, after: dict, was: Sheet, now: Sheet, changes: list) -> tuple:
    """(what was measured, what is wrong) on a sheet whose redraw changes are drawn.

    Each moved line is looked for where the new 3D has it, and every printed size that measured true before must
    still measure true between its two ends."""
    olds = _seen(was, before, after)
    news = _seen(now, before, after, find=False, tilt=olds[1].scan.tilt if olds[1] else None)
    wrong, off = [], []
    for old, new, st in ((olds[0], news[0], None), (olds[1], news[1], olds[1] and olds[1].scan.straight)):
        if old is not None and new is not None:
            _measure(old, new, st, changes, wrong, off)
    return {"lines_measured": len(off), "worst_off_in": round(max(off, default=0.0), 2)}, list(dict.fromkeys(wrong))


def _measure(old, new, st, changes, wrong, off) -> None:
    boxes = [grown(c["points"], 2.0) for c in changes]
    parts = {p for c in changes for p in c.get("parts") or ()}
    for view in old.views:
        out = patch.Draft("", [view])
        old.moves_on(view, out)
        there = replace(view, lines=new.lines)
        for c, moves in out.moved:
            for e, d in moves:
                over = c.slide if e.what in ("jamb", "end") else 0.0         # its wall went sideways too
                goal = replace(e, at=e.at + d, lo=e.lo + over, hi=e.hi + over)
                way, at, lo, hi = view.line(goal)
                mid = (at, (lo + hi) / 2) if way == "up" else ((lo + hi) / 2, at)
                mid = st.back(mid) if st else mid
                if c.part not in parts or not any(inside(mid, b) for b in boxes):
                    continue
                start = view.on(e)
                got = there.on(goal)
                if start is None:
                    continue
                miss = None if got is None else abs(got - start) / view.per_ft * 12
                if miss is None or miss > CLOSE_IN:
                    wrong.append(f"{c.part}: its {e.what} is not where the new 3D has it")
                else:
                    off.append(miss)
        if old.picture:
            continue
        true = lambda sp: {i for i, (p, n) in enumerate(sp.lengths) if (sp.ends(view, p, n) or (0,))[-1] is True}
        t0, t1 = true(old), true(new)
        for i, (p, n) in enumerate(new.lengths):
            if i in t1 or not any(inside(p.mid, b) for b in boxes):
                continue
            # the same size on the sheet before: the nearest one
            j = min(range(len(old.lengths)), key=lambda k: math.dist(old.lengths[k][0].mid, p.mid), default=None)
            if j in t0:
                wrong.append(f"the size {p.text.strip()} does not measure what it says between its two ends")
