"""What Claude has to answer in a revise.json that `permitkit patch` proposed, before `revise` draws it.

This part is in every copy of the kit, so that `revise` refuses an unanswered file also where the `patch` module is missing.
"""
from __future__ import annotations

READ = ("Look at this sheet around each change, and read the notes and names printed there (`near`). Does a tag, a "
        "schedule row or a note no longer fit? Could the change break a rule the sheet names (accessible, egress, fire "
        "rating, a clearance)? Write what you found. When the person has to decide, put the question to them in ask_person and what "
        "the sheets show until they answer in drawn_as. person_said is for their own words, copied, that answer this very question: "
        "a general go-ahead answers none, so it stays empty.")
NAMED = "Did the person say they changed this? yes or no. Every no comes before the table in your answer."
PICTURED = ("This view is a picture, so the kit cannot read its sizes, tags and notes, and what stood against a moved wall "
            "stays where it is. Zoom in around each change. For every printed size, tag or note in the picture that no "
            "longer fits, add it to the change (references/patch-sheets.md, section 5), and say which you added.")
EDGE = 0.0005               # of the sheet: the room a change needs around what it moves
BY_HAND = ("The kit does not draw this. Say on which sheets you drew it (references/patch-sheets.md, section 4), who draws it, or why "
           "no sheet shows it.")
STANDARD = ("Look at the cover and the title blocks: is this a standard or pre-approved plan (a City or State plan number)? A change can "
            "end that approval, and the City decides whether it still counts. Write the plan's name and number, and say it first in your "
            "answer; or none.")
STAMP = "Whose stamp or seal is on this sheet? Write who must adopt the change, or none."


def question(ask: str, **also) -> dict:
    """One thing to look at. ask_person stays empty when the person has nothing to decide."""
    return {"ask": ask, **also, "answer": "", "ask_person": "", "drawn_as": "", "person_said": ""}


WITH, STAYS = "with the wall", "stays"
SHORTER, LONGER = "shorter", "longer"       # its end at the wall moves, its other end stays


def _going(spec: dict) -> tuple:
    """Everything beside a moved wall that has its answer: ([(change, by, on, wall, item)] to move, [(change, on)] that stay, [what is wrong],
    [(change, a printed size as it is with that answer)])."""
    sheets = {s.get("page"): s for s in spec.get("sheets") or [] if isinstance(s, dict)}
    left = {o.get("page") for o in spec.get("other_sheets") or []}      # that sheet is somebody else's
    go: dict = {}
    stay, wrong, sizes = [], [], []
    for b in spec.get("beside_walls") or []:
        for t, o in ((t, o) for t in b["items"] if t.get("goes") in _ways(t) for o in t["on"]):
            says = f"beside_walls, {b['wall']}: {t.get('about')} {', '.join(t.get('words') or ())} on {o['sheet']}"
            sheet = sheets.get(o["page"])
            if sheet is None and o["page"] in left:
                continue
            change = next((c for c in (sheet or {}).get("changes") or [] if c.get("id") == o["change"]), None)
            if change is None or not isinstance(change.get("redraw"), dict):
                if t["goes"] != STAYS:
                    wrong.append(f"{says} cannot {'go along' if t['goes'] == WITH else 'get ' + t['goes']}: that page has no change "
                                 f"{o['change']} with a redraw any more. Move it by hand and write {STAYS!r}, or put the change back")
                continue
            sizes += [(change, size[k]) for size in o.get("sizes") or [] for k in ["along" if t["goes"] == WITH else "again"] if k in size]
            if t["goes"] == STAYS:
                stay.append((change, o))
                continue
            by = [o["to"][k] - o["from"][k] for k in (0, 1)]
            had = go.setdefault((o["page"], o["mark"]), (change, [0.0, 0.0], o, b["wall"], t))
            if had[2] is not o and (had[4]["goes"], t["goes"]) != (WITH, WITH):
                wrong.append(f"{says} stands against {had[3]} and {b['wall']}: the kit cannot draw it {had[4]['goes']} for one and {t['goes']} for the "
                             f"other. Move it by hand and write {STAYS!r} for both")
                continue
            for k in (0, 1):            # in a corner of two walls it goes along with both
                if abs(by[k]) > 1e-6 and abs(had[1][k]) > 1e-6:
                    wrong.append(f"{says} stands between {had[3]} and {b['wall']}, which move differently. "
                                 f"It goes {WITH} for one of them and {STAYS!r} for the other")
                had[1][k] = had[1][k] or by[k]
    return list(go.values()), stay, wrong, sizes


def _ways(item) -> list:
    """What `goes` may say. A draft of kit 0.19.0 has no `can`."""
    return item.get("can") or [WITH, STAYS]


def _room(change, *boxes) -> None:
    """The change's box, grown around these."""
    edges = ((min, -EDGE), (min, -EDGE), (max, EDGE), (max, EDGE))
    change["box"] = [f(change["box"][k], *(b[k] + e for b in boxes)) for k, (f, e) in enumerate(edges)]


def beside(spec: dict) -> None:
    """What goes along with a wall that slid is moved on every sheet that draws it, as part of that wall's change."""
    go, stay, _, sizes = _going(spec)
    for c, by, o, _, item in go:
        draw, a = c["redraw"], o["from"]
        b = [v + by[k % 2] for k, v in enumerate(a)]
        part = {**o, "to": b, "whole": True} if item["goes"] == WITH else {**o["end"], "slant": True}
        draw.setdefault("pieces", []).append({k: part[k] for k in ("from", "to", "whole", "keep", "slant") if part.get(k)})
        words = part.get("words") or []
        if item["goes"] != WITH:            # a size in its name says what is drawn now, whether the name moves over or not
            moves, reads = {tuple(w["at"]): w["by"] for w in words}, item.get("reads") or {}
            words = [{**w, "by": moves.get(tuple(w["at"])) or [0.0, 0.0], "new": reads.get(w["old"]) or w["old"]} for w in o.get("words") or []]
            words = [w for w in words if any(w["by"]) or w["new"] != w["old"]]
        draw.setdefault("words", []).extend({"old": w["old"], "new": w.get("new", w["old"]), "at": w["at"], "by": w.get("by") or by} for w in words)
        if part.get("cuts"):
            draw.setdefault("cuts", []).extend(part["cuts"])
        _room(c, a, b)
    for c, size in sizes:
        for k in ("pieces", "words"):
            c["redraw"].setdefault(k, []).extend(size[k])
        _room(c, size["box"])
    for c, o in stay:                   # a tank drawn right on the wall's face is not stretched with it
        for p in (p for p in c["redraw"].get("pieces") or [] if not p.get("whole")):
            p["keep"] = (p.get("keep") or []) + (o.get("touches") or [])


def _in_3d(spec: dict) -> list:
    """Every change in the 3D, drawn by the kit or by hand."""
    return (spec.get("changed_in_3d") or []) + (spec.get("by_hand") or [])


def open_answers(spec: dict) -> list:
    """What still has to be answered in a spec that `draft` wrote, one line each."""
    out = []
    blank = lambda v: not (isinstance(v, str) and v.strip())
    resub = spec.get("mode") == "resubmittal"
    if resub and "revision" in spec:
        rev = spec["revision"] or {}
        out += [f"revision.{k} is empty" for k in ("n", "date", "description") if not rev.get(k)]
    if "standard_plan" in spec and blank((spec["standard_plan"] or {}).get("answer")):
        out.append(f"standard_plan: {STANDARD}")
    out += [f"{c.get('part') or ', '.join(c['parts'])} ({c['what']}): person_named_it is empty. {NAMED}" for c in _in_3d(spec)
            if c.get("person_named_it", "no") not in ("yes", "no")]
    out += [f"by_hand {', '.join(x.get('parts') or ())} ({x.get('what')}): {BY_HAND}" for x in spec.get("by_hand") or []
            if blank(x.get("answer"))]
    for b in spec.get("beside_walls") or []:
        where = f"beside_walls, {b.get('wall')}, {b.get('what')}"
        out += [f"{where}: {t.get('side')}, {t.get('about')} {', '.join(t.get('words') or ())}: goes is {' or '.join(map(repr, _ways(t)))}"
                for t in b["items"] if t.get("goes") not in _ways(t)]
        out += [f"{where}: {t.get('about')}: reads, what {old!r} says when it is {t['goes']}" for t in b["items"] if t.get("goes") in (SHORTER, LONGER)
                for old, new in (t.get("reads") or {}).items() if blank(new)]
        out += [f"{where}: {t.get('about')} is {t['goes']} now and its label still reads {old!r}. Write in reads what it says now, or in "
                "reads_same why it still fits, such as a depth that did not change" for t in b["items"]
                if t.get("goes") in (SHORTER, LONGER) and not _told(t.get("reads_same"))
                for old, new in (t.get("reads") or {}).items() if _told(new) and new.split() == old.split()]
        out += [f"{where}: {t.get('about')} {', '.join(t.get('words') or ())}: {LONGER!r} only when the person said so: copy their words into the "
                f"person_said of this item. Until then it {STAYS!r}, and ask_person asks" for t in b["items"]
                if t.get("goes") == LONGER and not _told(t.get("person_said"))]
        out += _open(where, b)
    out += _going(spec)[2]
    for s in spec.get("sheets") or []:
        where = f"sheet {s.get('sheet_id')}"
        if resub and "stamp" in s:
            if not (s.get("revision_entry") or {}).get("box"):
                out.append(f"{where}: revision_entry.box, the first empty row of this sheet's own revision block")
            out += [f"{where} change {c.get('id')}: comment, the city comment it answers, or who asked for this change"
                    for c in s.get("changes") or [] if blank(c.get("comment"))]
        if "stamp" in s and blank((s["stamp"] or {}).get("answer")):
            out.append(f"{where}: {STAMP}")
        out += [x for q in s.get("questions") or [] for x in _open(where, q)]
    for o in spec.get("other_sheets") or []:
        if blank(o.get("needs")) or o["needs"].strip().lower() != "none" and blank(o.get("who")):
            out.append(f"page {o.get('page')} ({o.get('code_says')}): look at it and write in needs what the change asks of it, "
                       "and in who decides that; needs is none when it does not show the change")
    return out


def _open(where, q) -> list:
    """What is missing in one question: its answer, or what is drawn while the person has not decided."""
    out = [] if _told(q.get("answer")) else [f"{where}: {q.get('ask')}"]
    if "drawn_as" in q and _told(q.get("ask_person")) and not _told(q.get("person_said")) and not _told(q["drawn_as"]):
        out.append(f"{where}: drawn_as, what the sheets show until the person answers {q['ask_person']!r}")
    return out


def leave(spec: dict) -> None:
    """A sheet with `leave` {needs, who} is not drawn: it goes on the list of what somebody else decides."""
    sheets = [s for s in spec.get("sheets") or [] if isinstance(s, dict)]
    for s in (s for s in sheets if s.get("leave")):
        spec["sheets"].remove(s)
        spec.setdefault("other_sheets", []).append({"page": s.get("page"), "sheet": s.get("sheet_id"), "title": s.get("title", ""),
                                                    "code_says": "; ".join(c.get("what", "") for c in s.get("changes") or []),
                                                    "needs": s["leave"].get("needs", ""), "who": s["leave"].get("who", ""),
                                                    "questions": s.get("questions") or []})


def _told(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def _asked(spec: dict) -> list:
    name = {s.get("page"): s.get("sheet_id") for s in spec["sheets"]}
    walls = [(", ".join(dict.fromkeys(name.get(o["page"]) or o["sheet"] for t in b["items"] for o in t["on"])), b)
             for b in spec.get("beside_walls") or [] if _told(b.get("ask_person"))]
    return walls + [(s.get("sheet_id") or s.get("sheet") or f"page {s.get('page')}", q) for s in [*spec["sheets"], *(spec.get("other_sheets") or [])]
            for q in s.get("questions") or [] if _told(q.get("ask_person"))]


def still_open(spec: dict) -> list:
    """Each question the person has not answered, and what the sheets show until they do."""
    return [{"sheet": s, "question": q["ask_person"], **({"drawn_as": q["drawn_as"]} if _told(q.get("drawn_as")) else {})}
            for s, q in _asked(spec) if not _told(q.get("person_said"))]


def _names(spec, wall, goes) -> list:
    """The things with this answer that a drawn sheet shows."""
    drawn = {s.get("page") for s in spec["sheets"]}
    return [", ".join(t["words"]) or f"{t['about']}, {t['side']}" for t in wall["items"]
            if t["goes"] == goes and any(o["page"] in drawn for o in t["on"])]


def _told_of(spec, wall) -> dict:
    """What happened to each thing beside this wall."""
    drawn = {k: _names(spec, wall, way) for k, way in (("went_along", WITH), ("stayed", STAYS), ("now_shorter", SHORTER), ("now_longer", LONGER))}
    return {k: v for k, v in drawn.items() if v or k in ("went_along", "stayed")}


def left_over(spec: dict) -> dict:
    """What the person has to hear beside the drawn sheets. What nobody has answered yet comes first."""
    plan = (spec.get("standard_plan") or {}).get("answer", "none")
    also = [{k: o[k] for k in ("page", "sheet", "needs", "who") if o.get(k)} for o in spec.get("other_sheets") or []
            if o["needs"].strip().lower() != "none"]
    stamped = [{"sheet": s["sheet_id"], "who": s["stamp"]["answer"]} for s in spec["sheets"]
               if "stamp" in s and s["stamp"]["answer"].strip().lower() != "none"]
    said: dict = {}
    for s, q in _asked(spec):
        if _told(q.get("person_said")):      # by their words, so that one sentence set against many questions shows
            said.setdefault(q["person_said"].strip(), []).append({"sheet": s, "question": q["ask_person"]})
    for b, t in ((b, t) for b in spec.get("beside_walls") or [] for t in b["items"] if t.get("goes") == LONGER):
        for name in _names(spec, {"items": [t]}, LONGER):
            said.setdefault(t["person_said"].strip(), []).append({"sheet": ", ".join(o["sheet"] for o in t["on"]), "question": f"{name}: {LONGER}"})
    return {"still_to_ask_the_person": still_open(spec),
            "changed_in_3d_but_not_named": [c["what"] for c in _in_3d(spec) if c.get("person_named_it") == "no"],
            **({"changes_a_pre_approved_plan": plan} if plan.strip().lower() != "none" else {}),
            "may_also_need_a_change": also,
            **({"beside_a_moved_wall": [{"wall": b["what"], **_told_of(spec, b), "answer": b["answer"]} for b in spec["beside_walls"]]}
               if spec.get("beside_walls") else {}),
            "drawn_by_hand_or_not_at_all": [{k: x[k] for k in ("parts", "what", "answer")} for x in spec.get("by_hand") or []],
            "stamped_sheets_someone_must_adopt": stamped,
            "the_person_decided": [{"said": words, "answers": to} for words, to in said.items()],
            "read_and_found": [{"sheet": s["sheet_id"], "answers": [q["answer"] for q in s.get("questions") or []]}
                               for s in spec["sheets"] if s.get("questions")]}
