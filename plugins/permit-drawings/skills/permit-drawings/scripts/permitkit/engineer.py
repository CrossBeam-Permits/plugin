"""The engineer packet: what the engineer must calculate and stamp, with what they need to do it.

A permit set an owner or a builder prepares can still need a licensed engineer
for part of the work: a beam or header past the tables, a foundation, lateral
bracing, a connection that carries a load. The engineer works faster, and
quotes lower, when the request says exactly what to design and arrives with
the drawings, the loads, the site hazards and the open field measurements.
This writes that request from project.json (references/engineer-packet.md):

    python3 -m permitkit engineer project.json                       # print the packet
    python3 -m permitkit engineer project.json --out build/engineer  # write it with the sheet PDFs

What it lists for the engineer to design and stamp:
  - every `engineering.items` entry (the agent writes them from the stage 2 answer on what
    needs a licensed professional, and from stage 5 code decisions);
  - with the structural module: every member past the tables, sized only by the kit's
    preliminary calc, or marked design "engineer" and not yet stamped, and every table
    check that fails;
  - every `connections` entry whose basis is still open.
Then the design criteria and loads (structure.criteria, engineering.loads), the site
(zoning, hazards, jurisdiction, codes), the drawings enclosed, the values not yet
field-verified, and the questions for the engineer.

It is a request, not a design. It prints no member as adequate and no load the
project has not recorded with its source.
"""
from __future__ import annotations

import os
import shutil

from . import optional
from .cover import jurisdiction_name
from .model import Project

BANNER = ("REQUEST FOR ENGINEERING. Prepared from the permit drawing project for the engineer of record. "
          "Nothing here is a structural design: the engineer decides every member, connection and load path, "
          "and stamps what they design.")


def _cell(x) -> str:
    return str(x).replace("|", "/").replace("\n", " ") if x not in (None, "") else "-"


def _table(head: list[str], rows: list[list]) -> list[str]:
    if not rows:
        return []
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out + [""]


def _criterion(p: Project, key: str, raw) -> str:
    """One design criterion with its status: a text Value prints its text, a number its unit.

    A plain string (structure.criteria.note) is text, not a value key. Looking it up
    prints "not in project.json" for words the project did record.
    """
    if isinstance(raw, dict) and "text" in raw:
        tag = f" {raw['fv']}" if raw.get("fv") else ""
        return f"{raw['text']} ({raw.get('status', 'no status')}{tag})"
    if isinstance(raw, str) and not raw.startswith("$"):
        return raw
    return _value(p, raw if isinstance(raw, str) else f"structure.criteria.{key}")


def _value(p: Project, key: str) -> str:
    """A value as the engineer needs it: the number, its unit and its status (with FV tags)."""
    try:
        val = p.lookup(key)
    except KeyError:
        return "not in project.json"
    if isinstance(val.v, (list, tuple)):
        return f"point {list(val.v)} ({val.status})"
    tags = f" {' '.join(val.fv_tags)}" if val.fv_tags else ""
    return f"{float(val):g} {val.unit} ({val.status}{tags})"


def items(p: Project) -> list[dict]:
    """Everything the engineer is asked to design and stamp, in order."""
    eng = p.data.get("engineering", {})
    out = [{"id": i["id"], "what": i["what"], "why": i["why"], "sheets": ", ".join(i.get("sheets", [])),
            "needs": "; ".join(f"{k} = {_value(p, k)}" for k in i.get("values", [])),
            "status": i.get("status", "open"), "from": "engineering"} for i in eng.get("items", [])]
    struct = p.data.get("structure")
    if struct and optional.installed("structural"):
        from .struct import report
        rep = report(p)
        for m in struct.get("members", []):
            design = m.get("design", "table")
            stamped = (m.get("engineer") or {}).get("stamped")
            if design in ("prelim", "engineer") and not stamped:
                why = ("sized only by the kit's preliminary calc" if design == "prelim"
                       else "marked by engineer; stamped design not recorded")
                out.append({"id": m["id"], "what": f"{m.get('type', 'member')} {m.get('size', '')}".strip(),
                            "why": why, "sheets": "", "status": "open", "from": "structure"})
        listed = {i["id"] for i in out}
        for r in rep["rows"]:
            if r["status"] == "engineer" and r.get("member") in listed:
                continue  # an engineer-designed member already listed above
            if r["status"] in ("fail", "engineer"):
                out.append({"id": r["id"], "what": r["element"],
                            "why": ("outside prescriptive limits" if r["status"] == "engineer" else "fails its table check")
                            + f" ({r['citation']})", "sheets": "", "status": "open", "from": "structure"})
    for c in p.data.get("connections", []):
        if c["basis"] == "open":  # a settled basis without evidence is a validation error
            out.append({"id": c["id"], "what": c["what"],
                        "why": f"load-carrying connection; design load: {c['load']}" if c.get("load")
                        else "load-carrying connection; design load not recorded",
                        "sheets": "", "status": "open", "from": "connections"})
    return out


def _photos(p: Project) -> list[tuple[dict, str | None]]:
    """Each photo source with its file in the project folder, or None when it is not there."""
    out = []
    for s in p.data.get("sources", []):
        if s.get("kind") != "photo":
            continue
        try:
            src = p.resolve_path(s["path"]) if s.get("path") else None
        except ValueError:
            src = None
        out.append((s, src if src and os.path.isfile(src) else None))
    return out


def packet(p: Project, build_dir: str | None = None) -> str:
    """The packet as markdown."""
    meta, eng, site = p.meta, p.data.get("engineering", {}), p.data.get("site", {})
    juris = jurisdiction_name(meta)
    lines = [f"# Engineer packet: {meta['title']}", "",
             f"{meta['address']}" + (f" · APN {meta['apn']}" if meta.get("apn") else "") + (f" · {juris}" if juris else ""),
             f"Prepared {meta['date']} by {meta['preparer']['name']}" +
             (f" ({meta['preparer']['role']})" if meta["preparer"].get("role") else "") + f" for {meta['owner']}.", "",
             f"**{BANNER}**", ""]
    if eng.get("engineer"):
        e = eng["engineer"]
        lines += [f"Engineer: {' / '.join(x for x in (e.get('name'), e.get('firm')) if x)}" +
                  (f", license {e['license']}" if e.get("license") else ""), ""]

    todo = items(p)
    lines += ["## 1. What to design and stamp", ""]
    lines += _table(["ID", "Item", "Why it needs an engineer", "Sheets", "Values it needs", "Status"],
                    [[i["id"], i["what"], i["why"], i["sheets"], i.get("needs", ""), i["status"]] for i in todo]) or [
        "No item is recorded as needing an engineer. Add `engineering.items` from the stage 2 answer on who "
        "may prepare which parts before you send this.", ""]

    lines += ["## 2. Scope", ""]
    lines += [f"{n}. {s}" for n, s in enumerate(meta.get("scope", []), 1)] or ["Scope not yet recorded in project.json."]
    lines += [""]
    data_rows = [[r["label"], r["text"]] for r in meta.get("data", []) if "{" not in r["text"]]
    lines += _table(["Project data", "Value"], data_rows)

    lines += ["## 3. Codes, site and hazards", ""]
    lines += [f"- {c}" for c in meta.get("codes", [])] or ["- Code basis not yet recorded."]
    if site.get("zoning"):
        lines += [f"- Zoning: {site['zoning']}" + (f" ({', '.join(site['overlays'])})" if site.get("overlays") else "")]
    lines += [""]
    lines += _table(["Hazard or overlay", "Value", "Source"],
                    [[h["name"], h["value"], h.get("source", "")] for h in site.get("hazards", [])])

    crit = (p.data.get("structure") or {}).get("criteria", {})
    loads = [[k.replace("_", " "), _criterion(p, k, v), ""] for k, v in crit.items()]
    loads += [[x["what"], x["text"], x.get("cd", "")] for x in eng.get("loads", [])]
    lines += ["## 4. Design criteria and loads", ""]
    lines += _table(["Criterion or load", "Value (status)", "Code decision"], loads) or [
        "No design criteria or loads recorded yet. The engineer sets them; record each one with its source.", ""]

    lines += ["## 5. Drawings and files enclosed", ""]
    sheets = []
    for s in p.sheets:
        pdf = os.path.join(build_dir, "sheets", f"{s['id']}.pdf") if build_dir else None
        sheets.append([s["id"], s["title"], f"sheets/{s['id']}.pdf" if pdf and os.path.isfile(pdf) else "not built"])
    lines += _table(["Sheet", "Title", "File"], sheets)
    photos = _photos(p)
    if photos:
        lines += _table(["Photo", "File", "What it shows"],
                        [[s["id"], f"photos/{os.path.basename(src)}" if src else "file not found", s.get("note", "")]
                         for s, src in photos])

    open_fv = [f for f in p.data.get("field_verify", []) if not f.get("signed_off")]
    lines += ["## 6. Values not yet verified in the field", ""]
    lines += _table(["Tag", "What", "Why", "Values"],
                    [[f["tag"], f["what"], f["why"], ", ".join(f.get("values", []))]
                     for f in sorted(open_fv, key=lambda f: f.get("rank", 99))]) or ["None open.", ""]

    lines += ["## 7. Questions for the engineer", ""]
    lines += [f"{n}. {q}" for n, q in enumerate(eng.get("questions", []), 1)] or ["None recorded."]
    lines += ["", "## 8. What comes back", "",
              "- Stamped calculations and details for every item in section 1, with the calc reference for each.",
              "- Any change to member sizes, connections or notes on the enclosed sheets, marked on the PDFs.",
              "- The engineer's title block and stamp on the sheets they prepare.", ""]
    return "\n".join(lines)


def write(p: Project, out_dir: str, build_dir: str) -> dict:
    """Write packet.md and copy the built sheet PDFs, the photos (and the calc package, when there is one)."""
    os.makedirs(os.path.join(out_dir, "sheets"), exist_ok=True)
    copied = []
    for s in p.sheets:
        src = os.path.join(build_dir, "sheets", f"{s['id']}.pdf")
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(out_dir, "sheets", f"{s['id']}.pdf"))
            copied.append(f"sheets/{s['id']}.pdf")
    for _, src in _photos(p):
        if src:
            os.makedirs(os.path.join(out_dir, "photos"), exist_ok=True)
            shutil.copyfile(src, os.path.join(out_dir, "photos", os.path.basename(src)))
            copied.append(f"photos/{os.path.basename(src)}")
    extra = []
    if p.data.get("structure") and optional.installed("structural"):
        from .struct import calc_markdown
        with open(os.path.join(out_dir, "struct-calcs.md"), "w", encoding="utf-8") as fh:
            fh.write(calc_markdown(p))
        extra.append("struct-calcs.md")
    with open(os.path.join(out_dir, "packet.md"), "w", encoding="utf-8") as fh:
        fh.write(packet(p, build_dir))
    return {"packet": "packet.md", "sheets": copied, "extra": extra, "items": len(items(p))}
