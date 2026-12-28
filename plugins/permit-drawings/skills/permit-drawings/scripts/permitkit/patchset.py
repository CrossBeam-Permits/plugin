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
from dataclasses import fields, replace

from . import angled, beside, built, patch, pixels, place, strayed
from .answers import BY_HAND, PICTURED, READ, STAMP, STANDARD, question
from .display import Page
from .pdf import write_pdf
from .pdfmarks import Sheet
from .pdfpage import PageError, count_pages, load
from .redraw import PICTURE, grown, inside, merged, overlap, redraw

SCHEMA = "permitkit-revise/1"
_BOXES = ("from", "to", "box", "within")
_BUILT = {"plan": angled.on_plan, "elevation": built.Side}
_LISTS = ("wipes", "pieces", "cuts", "fills", "adds", "drops", "copies", "words", "rows")

class PatchError(ValueError):
    """The two 3Ds or the plan set cannot be used as they are."""


# ------------------------------------------------------------------ 0-1 fractions and sheet points

def scaled(redraw: dict, w: float, h: float) -> dict:
    """The redraw's boxes and movements times (w, h): fractions to points, or back with 1/w and 1/h."""
    at = lambda v: [x * (w if i % 2 == 0 else h) for i, x in enumerate(v)]
    one = lambda d: {k: [at(b) for b in v] if k in ("keep", "lines") and isinstance(v, list) else at(v) if v is not None and k in (*_BOXES, "by", "at", "like", "corners", "from_corners", "trim") else v for k, v in d.items()}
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
    area = sheet.width * sheet.height
    return [b for b in merged(boxes, 1.0) if (b[2] - b[0]) * (b[3] - b[1]) > 0.02 * area]


def scanned(sheet, tilt=None, paper=True):
    """The pictures on a page, read (pixels.Scan). None when it has none, or cannot be rendered here."""
    boxes = _pictures(sheet)
    if not boxes:
        return None
    page = Page("sheet", sheet.width, sheet.height)
    page.image(sheet.vp, (0, 0, sheet.width, sheet.height), fit="fill", layer="back")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "page.pdf")
        write_pdf([page], path)
        return pixels.read(path, 1, boxes, tilt=tilt, paper=paper)


def _in_picture(sheet, before, after, scan, find=True):
    return patch.SheetPatch("", sheet, before, after, lines=place.Lines(scan.lines), tilt=scan.tilt, find=find, picture=True, scan=scan)


def _seen(sheet, before, after, find=True, tilt=None, paper=True) -> tuple:
    """How the 3D lies on a sheet: (read from its lines, read from its pictures or None, why not)."""
    sp = patch.SheetPatch("", sheet, before, after, find=find)
    if not _pictures(sheet):
        return sp, None, ""
    got = scanned(sheet, tilt, paper)
    if got is None:
        return sp, None, "part of this page is a picture and pdftoppm is not installed, so it could not be read"
    return sp, _in_picture(sheet, before, after, got, find), ""


def _moved_on(views, sp, model) -> list:
    """The views of a sheet, found before it was redrawn, on what is drawn there now."""
    edges = {"plan": place.plan_edges, "elevation": place.side_edges}
    return [replace(v, lines=sp.lines, edges=edges[v.kind](model, v.name) if v.kind in edges else v.edges) for v in views]


def _in_steps(sheet, before, after, first) -> list:
    """[(the draft of a step, its groups joined)] from the sheet's lines: each step on the sheet the last one left."""
    out, sp = [], first
    for a, b in patch.steps(before, after):
        if out:
            sp = patch.SheetPatch("", sheet, a, b, find=False)
        else:
            sp.before, sp.after = a, b
        sp.views = _moved_on(first.views, sp, a) if out else sp.views
        d = sp.draft(patch.changes(a, b))
        groups = _joined(d.groups)
        out.append((d, groups))
        if groups:
            plan = {"boxes": [g.box for g in groups]}
            for g in groups:
                for k, v in _body(g).items():
                    plan.setdefault(k, []).extend(v)
            sheet = Sheet(redraw(sheet, plan)[0])
    return out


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
    drafts = [(d, groups, None) for d, groups in (_in_steps(sheet, before, after, sp) if sp.views else ())]
    if pic and pic.views:
        d = pic.draft(found)
        drafts.append((d, _joined(d.groups, pic.scan.straight.around), pic.scan))
    changes, against = [], []
    at = lambda b: [v / (h if k % 2 else w) for k, v in enumerate(b)]
    for n, (d, groups, scan) in enumerate(drafts):
        for g in groups:
            body = _body(g)
            box = grown(g.box, 1.0)
            if scan and scan.paper:
                for x in body.get("wipes", []) + body["words"]:
                    x["paper"] = scan.paper
            if scan and scan.tilt:
                st = scan.straight
                body = {k: [{n: turned(v, st) if n in _BOXES and v else v for n, v in x.items()} for x in items]
                        for k, items in body.items()}
                body["tilt"], box = st.tilt, st.around(box)
            box = max(box[0], 0), max(box[1], 0), min(box[2], w), min(box[3], h)
            changes.append({"id": f"c{len(changes) + 1}", "what": g.what, "parts": g.parts, **({"step": n + 1} if n and not scan else {}),
                            "box": [box[0] / w, box[1] / h, box[2] / w, box[3] / h],
                            "redraw": scaled({k: v for k, v in body.items() if v}, 1 / w, 1 / h)})
            against += [{**{k: t[k] for k in ("wall", "what", "side", "house", "mark", "runs_into")}, "change": changes[-1]["id"],
                         "from": at(t["box"]), "to": at([v + t["by"][k % 2] for k, v in enumerate(t["box"])]),
                         "words": [{"old": p.text.strip(), "at": at(p.mid)} for p in t["words"]],
                         **{k: [at(b) for b in t[k]] for k in ("keep", "touches")}, "can": t["can"], "end": _end(t["end"], at),
                         "sizes": [{k: {**scaled(_body(s), 1 / w, 1 / h), "box": at(s.box)} for k, s in size.items() if s} for size in t["sizes"]]}
                        for t in g.against]
    skipped = list(dict.fromkeys(x for d, _, _ in drafts for x in d.skipped))
    look = [x for d, _, _ in drafts for x in d.look] + ([PICTURED] if any(scan and groups for _, groups, scan in drafts) else [])
    return _short({"page": number, "views": [v.report() for s in (sp, pic) if s for v in s.views], "changes": changes,
                   "unsure": [*sp.unsure, *(pic.unsure if pic else ())],
                   "skipped": [f"{', '.join(p for p, y in skipped if y == why)}: {why}" for why in dict.fromkeys(y for _, y in skipped)],
                   "look": list(dict.fromkeys(look)), "near": _once(x for d, _, _ in drafts for x in d.near.items()),
                   "beside": against, "pictures": bool(pic or blind), "blind": blind, "title": _title(sp.phrases, w, h)})


def _body(g) -> dict:
    """A group as the `redraw` of a change."""
    body = {k: v for k in ("wipes", "pieces", "cuts", "fills", "adds", "drops", "copies", "rows") for v in [getattr(g, k)] if v}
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


def turned(b, st) -> tuple:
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
                                     **{f.name: getattr(a, f.name) + getattr(b, f.name) for f in fields(a) if f.name not in ("what", "parts")})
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
    drawn = {p for s in sheets for c in s["changes"] for p in c["parts"]}
    for c in found:
        if c.built and c.draws and c.part not in drawn and not (c.host and c.host["id"] in drawn and c.old):
            c.draws, c.why = False, "no page shows it in a way the kit can draw on"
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

def check(before: dict, after: dict, was: Sheet, now: Sheet, changes: list, views=None) -> tuple:
    """(what was measured, what is wrong, the views of the sheet) on a sheet whose redraw changes are drawn. `views`: as
    an earlier step found them, so that a later one measures at the same place.

    Each moved line is looked for where the new 3D has it, and every printed size that measured true before must
    still measure true between its two ends."""
    olds = _seen(was, before, after, find=views is None, paper=False)
    if views is not None:
        olds[0].views = _moved_on(views, olds[0], before)
    news = _seen(now, before, after, find=False, tilt=olds[1].scan.tilt if olds[1] else None, paper=False)
    wrong, off = [], []
    for old, new, st in ((olds[0], news[0], None), (olds[1], news[1], olds[1] and olds[1].scan.straight)):
        if old is not None and new is not None:
            _measure(old, new, st, changes, wrong, off)
    return {"lines_measured": len(off), "worst_off_in": round(max(off, default=0.0), 2)}, list(dict.fromkeys(wrong)), olds[0].views


def by_hand(models, sheets: list, now: Sheet, boxes: list, views=None) -> list:
    """[(what, box)] of the walls and openings that the hand's own drawing in the boxes took from where the 3D has them
    (strayed.py). sheets: as they were before a hand came to them, the original first. views: as `check` found them."""
    first = sheets[0]
    if views is None:
        views = patch.SheetPatch("", first, *models).views
    out = []
    if edges := strayed.touched(*models, views, boxes):
        out += strayed.away(edges, [strayed.lines(s, edges) for s in sheets], strayed.lines(now, edges), boxes)
    if any(overlap(p, b) for p in _pictures(first) for b in boxes) and (was := scanned(first, paper=False)):
        back = was.straight.back
        if edges := strayed.touched(*models, _in_picture(first, *models, was).views, boxes, back):
            rest = [scanned(s, was.tilt, paper=False).lines for s in (*sheets[1:], now)]
            out += strayed.away(edges, [was.lines, *rest[:-1]], rest[-1], boxes, back)
    return out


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
                if miss is None or miss > place.CLOSE_IN:
                    wrong.append(f"{c.part}: its {e.what} is not where the new 3D has it")
                else:
                    off.append(miss)
        if old.picture:
            continue
        for c in (c for c in patch.changes(old.before, old.after) if c.kind == "wall" and view.kind == "plan" and c.part in parts and abs(c.slide) > patch.EPS_FT):
            faces = built.left_standing(view, there, c.old, old.after)
            wrong += [f"{c.part}: it still stands where it was as well"] * faces
        for c in (c for c in patch.changes(old.before, old.after) if c.built and c.draws and c.part in parts and view.kind in _BUILT):
            wrong += _BUILT[view.kind](old, view, c, out).wrong(there)
        true = lambda sp: {i for i, (p, n) in enumerate(sp.lengths) if (sp.ends(view, p, n) or (0,))[-1] is True}
        t0, t1 = true(old), true(new)
        for i, (p, n) in enumerate(new.lengths):
            if i in t1 or not any(inside(p.mid, b) for b in boxes):
                continue
            # the same size on the sheet before: the nearest one
            j = min(range(len(old.lengths)), key=lambda k: math.dist(old.lengths[k][0].mid, p.mid), default=None)
            if j in t0:
                wrong.append(f"the size {p.text.strip()} does not measure what it says between its two ends")
