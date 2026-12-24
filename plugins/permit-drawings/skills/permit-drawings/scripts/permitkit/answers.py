"""What Claude has to answer in a revise.json that `permitkit patch` proposed, before `revise` draws it.

This part is in every copy of the kit, so that `revise` refuses an unanswered file also where the `patch` module is missing.
"""
from __future__ import annotations

READ = ("Look at this sheet around each change, and read the notes and names printed there (`near`). Does a tag, a "
        "schedule row or a note no longer fit? Could the change break a rule the sheet names (accessible, egress, fire "
        "rating, a clearance)? Write what you found. When the person has to decide, put the question to them in ask_person, and "
        "what they said in person_said.")
PICTURED = ("This view is a picture, so the kit cannot read its sizes, tags and notes, and what stood against a moved wall "
            "stays where it is. Zoom in around each change. For every printed size, tag or note in the picture that no "
            "longer fits, add it to the change (references/patch-sheets.md, section 5), and say which you added.")
BY_HAND = ("The kit does not draw this. Say on which sheets you drew it (references/patch-sheets.md, section 4), who draws it, or why "
           "no sheet shows it.")
STANDARD = ("Look at the cover and the title blocks: is this a standard or pre-approved plan (a City or State plan number)? A change can "
            "end that approval, and the City decides whether it still counts. Write the plan's name and number, and tell the person "
            "before you draw; or none.")
STAMP = "Whose stamp or seal is on this sheet? Write who must adopt the change, or none."


def question(ask: str, **also) -> dict:
    """One thing to look at. ask_person stays empty when the person has nothing to decide."""
    return {"ask": ask, **also, "answer": "", "ask_person": "", "person_said": ""}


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
    out += [f"by_hand {', '.join(x.get('parts') or ())} ({x.get('what')}): {BY_HAND}" for x in spec.get("by_hand") or []
            if blank(x.get("answer"))]
    for s in spec.get("sheets") or []:
        where = f"sheet {s.get('sheet_id')}"
        if resub and "stamp" in s:
            if not (s.get("revision_entry") or {}).get("box"):
                out.append(f"{where}: revision_entry.box, the first empty row of this sheet's own revision block")
            out += [f"{where} change {c.get('id')}: comment, the city comment it answers, or who asked for this change"
                    for c in s.get("changes") or [] if blank(c.get("comment"))]
        if "stamp" in s and blank((s["stamp"] or {}).get("answer")):
            out.append(f"{where}: {STAMP}")
        out += [f"{where}: {q.get('ask')}" for q in s.get("questions") or [] if blank(q.get("answer"))]
    for o in spec.get("other_sheets") or []:
        if blank(o.get("needs")) or o["needs"].strip().lower() != "none" and blank(o.get("who")):
            out.append(f"page {o.get('page')} ({o.get('code_says')}): look at it and write in needs what the change asks of it, "
                       "and in who decides that; needs is none when it does not show the change")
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


def left_over(spec: dict) -> dict:
    """What the person has to hear beside the drawn sheets. What nobody has answered yet comes first."""
    told = lambda v: isinstance(v, str) and v.strip() != ""
    asked = [(s.get("sheet_id") or s.get("sheet") or f"page {s.get('page')}", q) for s in [*spec["sheets"], *(spec.get("other_sheets") or [])]
             for q in s.get("questions") or [] if told(q.get("ask_person"))]
    plan = (spec.get("standard_plan") or {}).get("answer", "none")
    also = [{k: o[k] for k in ("page", "sheet", "needs", "who") if o.get(k)} for o in spec.get("other_sheets") or []
            if o["needs"].strip().lower() != "none"]
    stamped = [{"sheet": s["sheet_id"], "who": s["stamp"]["answer"]} for s in spec["sheets"]
               if "stamp" in s and s["stamp"]["answer"].strip().lower() != "none"]
    return {"still_to_ask_the_person": [{"sheet": s, "question": q["ask_person"]} for s, q in asked if not told(q.get("person_said"))],
            **({"changes_a_pre_approved_plan": plan} if plan.strip().lower() != "none" else {}),
            "drawn_by_hand_or_not_at_all": [{k: x[k] for k in ("parts", "what", "answer")} for x in spec.get("by_hand") or []],
            "may_also_need_a_change": also, "stamped_sheets_someone_must_adopt": stamped,
            "the_person_decided": [{"sheet": s, "question": q["ask_person"], "said": q["person_said"]} for s, q in asked if told(q.get("person_said"))],
            "read_and_found": [{"sheet": s["sheet_id"], "answers": [q["answer"] for q in s.get("questions") or []]}
                               for s in spec["sheets"] if s.get("questions")]}
