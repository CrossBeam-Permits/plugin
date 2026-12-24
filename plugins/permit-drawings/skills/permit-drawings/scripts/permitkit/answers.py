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


def _going(spec: dict) -> tuple:
    """Everything beside a moved wall that has its answer: ([(change, [from, by, on])] to move, [(change, on)] that stay, [what is wrong])."""
    sheets = {s.get("page"): s for s in spec.get("sheets") or [] if isinstance(s, dict)}
    left = {o.get("page") for o in spec.get("other_sheets") or []}      # that sheet is somebody else's
    go: dict = {}
    stay, wrong = [], []
    for b in spec.get("beside_walls") or []:
        for t, o in ((t, o) for t in b["items"] if t.get("goes") in (WITH, STAYS) for o in t["on"]):
            says = f"beside_walls, {b['wall']}: {t.get('about')} {', '.join(t.get('words') or ())} on {o['sheet']}"
            sheet = sheets.get(o["page"])
            if sheet is None and o["page"] in left:
                continue
            change = next((c for c in (sheet or {}).get("changes") or [] if c.get("id") == o["change"]), None)
            if change is None or not isinstance(change.get("redraw"), dict):
                if t["goes"] == WITH:
                    wrong.append(f"{says} cannot go along: that page has no change {o['change']} with a redraw any more. Move it by hand and "
                                 f"write {STAYS!r}, or put the change back")
                continue
            if t["goes"] == STAYS:
                stay.append((change, o))
                continue
            by = [o["to"][k] - o["from"][k] for k in (0, 1)]
            had = go.setdefault((o["page"], o["mark"]), (change, [0.0, 0.0], o, b["wall"]))
            for k in (0, 1):            # in a corner of two walls it goes along with both
                if abs(by[k]) > 1e-6 and abs(had[1][k]) > 1e-6:
                    wrong.append(f"{says} stands between {had[3]} and {b['wall']}, which move differently. "
                                 f"It goes {WITH} for one of them and {STAYS!r} for the other")
                had[1][k] = had[1][k] or by[k]
    return list(go.values()), stay, wrong


def beside(spec: dict) -> None:
    """What goes along with a wall that slid is moved on every sheet that draws it, as part of that wall's change."""
    go, stay, _ = _going(spec)
    for c, by, o, _ in go:
        a = o["from"]
        b = [v + by[k % 2] for k, v in enumerate(a)]
        c["redraw"].setdefault("pieces", []).append({"from": a, "to": b, "whole": True, **({"keep": o["keep"]} if o.get("keep") else {})})
        c["redraw"].setdefault("words", []).extend({"old": w["old"], "new": w["old"], "at": w["at"], "by": by} for w in o.get("words") or [])
        c["box"] = [f(c["box"][k], a[k] + e, b[k] + e) for k, (f, e) in enumerate(((min, -EDGE), (min, -EDGE), (max, EDGE), (max, EDGE)))]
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
        out += [f"{where}: {t.get('side')}, {t.get('about')} {', '.join(t.get('words') or ())}: goes is {WITH!r} or {STAYS!r}"
                for t in b["items"] if t.get("goes") not in (WITH, STAYS)]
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
    return {"still_to_ask_the_person": still_open(spec),
            "changed_in_3d_but_not_named": [c["what"] for c in _in_3d(spec) if c.get("person_named_it") == "no"],
            **({"changes_a_pre_approved_plan": plan} if plan.strip().lower() != "none" else {}),
            "may_also_need_a_change": also,
            **({"beside_a_moved_wall": [{"wall": b["what"], "went_along": _names(spec, b, WITH), "stayed": _names(spec, b, STAYS), "answer": b["answer"]}
                                       for b in spec["beside_walls"]]} if spec.get("beside_walls") else {}),
            "drawn_by_hand_or_not_at_all": [{k: x[k] for k in ("parts", "what", "answer")} for x in spec.get("by_hand") or []],
            "stamped_sheets_someone_must_adopt": stamped,
            "the_person_decided": [{"said": words, "answers": to} for words, to in said.items()],
            "read_and_found": [{"sheet": s["sheet_id"], "answers": [q["answer"] for q in s.get("questions") or []]}
                               for s in spec["sheets"] if s.get("questions")]}
