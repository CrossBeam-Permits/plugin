"""Read a CrossBeam site file (from the feasibility-report skill) into project.json.

The feasibility report already found the parcel, the zoning, the hazards, the
governing limits and the builder's site measurements. This import carries them
into the drawing project, so nothing is typed twice and every number keeps
where it came from (references/site-file.md):

    python3 -m permitkit site site/site.json project.json            # dry run: what would change
    python3 -m permitkit site site/site.json project.json --apply    # write it

How a site-file number lands in project.json:
  how tape, laser, scan                 MEASURED, source the site visit
  how survey, record_map, assessor      MEASURED, source the document; ASSUMED with an FV tag
                                        when the parcel match is not confirmed
  how gis, photo, estimate, paced,      ASSUMED with a new FV tag (FV-S1, FV-S2, ...) and its
      owner, other                      range when the file gives one
  lengths in ft become inches; areas stay sf.

It never overwrites a value whose source is not the site file: the owner's
taped answer outranks the report (non-negotiable 8). Those keys are listed as
conflicts. Re-running the import updates what an earlier import wrote.

It also writes: project.address / apn / jurisdiction / owner (owner only over
OWNER NAME PENDING, apn and owner only from a confirmed parcel); a `site`
block (zoning, overlays, hazards) the cover prints; the aerial as an image for
the vicinity map; one code-decision entry per rule in logs/code-decisions.md (the next
free CD numbers; a re-run finds its own entries by their heading) at the level the report reached (a limit prints only at quoted or primary-read);
a project rule for each site rule that names the value it checks; and the
report's City questions in logs/questions.md.
"""
from __future__ import annotations

import copy
import json
import os
import re

from .model import Project, _validate
from .schema import load_schema, validate

SITE_SCHEMA = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           "schemas", "site-file.schema.json")

MEASURED_HOW = {"tape": "tape", "laser": "tape", "scan": "other"}
DOCUMENT_HOW = {"survey": "survey", "record_map": "document", "assessor": "document"}
OWNER_PENDING = "OWNER NAME PENDING"
#: The source ids an import writes for values; a value with any other source is never overwritten.
SITE_SOURCES = {"SF", "SF-TAPE", "SF-SCAN", "SF-SURVEY", "SF-RECORD"}


class SiteFileError(ValueError):
    pass


def load_site(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    errors = validate(doc, load_schema(SITE_SCHEMA))
    if errors:
        raise SiteFileError("site file is not valid:\n  " + "\n  ".join(errors[:20]))
    return doc


def _from_site(entry: dict) -> bool:
    return entry.get("source") in SITE_SOURCES


def _fv_numbers(data: dict) -> list[int]:
    return [int(m.group(1)) for e in data.get("field_verify", [])
            for m in [re.fullmatch(r"FV-S(\d+)", e.get("tag", ""))] if m]


def _sources(site: dict, rel: str) -> dict:
    insp = site.get("inspection", {})
    visit = f"site visit {insp.get('date', '')}".strip()
    note = f"from the inspection report {insp['path']}" if insp.get("path") else "from the site file"
    return {
        "doc": {"id": "SF", "kind": "document", "path": rel, "date": site["written"],
                "note": "CrossBeam site file from the feasibility report"},
        "tape": {"id": "SF-TAPE", "kind": "tape", "by": insp.get("by", "site visit"), "date": insp.get("date", ""),
                 "note": f"{visit}, tape or laser; {note}"},
        "other": {"id": "SF-SCAN", "kind": "other", "by": insp.get("by", "site visit"), "date": insp.get("date", ""),
                  "note": f"{visit}, phone room scan; {note}"},
        "survey": {"id": "SF-SURVEY", "kind": "survey", "note": "survey named in the site file"},
        "document": {"id": "SF-RECORD", "kind": "document", "note": "assessor or record map named in the site file"},
    }


def _number(entry: dict):
    v, rng, unit = entry["v"], entry.get("range"), entry["unit"]
    if unit == "ft":
        return v * 12, [r * 12 for r in rng] if rng else None, None
    return v, rng, (None if unit == "in" else unit)


def _marker(rule_id: str) -> str:
    return f"(from the feasibility site file, rule {rule_id})"


def cd_ids(log_path: str, rules: list[dict]) -> dict:
    """The code-decision id for each site rule: the one an earlier import wrote, else the next free CD-nnn."""
    try:
        with open(log_path, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        text = ""
    out, used = {}, [int(n) for n in re.findall(r"^## CD-(\d+)", text, re.M)]
    nxt = max(used, default=0) + 1
    for r in rules:
        m = re.search(r"^## (CD-\d+[A-Z]?) .*" + re.escape(_marker(r["id"])), text, re.M)
        if m:
            out[r["id"]] = m.group(1)
        else:
            out[r["id"]] = f"CD-{nxt:03d}"
            nxt += 1
    return out


def plan(project_path: str, site_path: str) -> tuple[dict, dict]:
    """The new project data and a report of every change. Writes nothing."""
    return _plan(project_path, site_path, load_site(site_path))


def _plan(project_path: str, site_path: str, site: dict) -> tuple[dict, dict]:
    with open(project_path, encoding="utf-8") as fh:
        data = json.load(fh)
    new = copy.deepcopy(data)
    pdir = os.path.dirname(os.path.abspath(project_path))
    rel = os.path.relpath(os.path.abspath(site_path), pdir).replace(os.sep, "/")
    match = site.get("parcel", {}).get("match", "unsure")
    confirmed = match == "confirmed"
    rep = {"values_added": [], "values_updated": [], "conflicts": [], "fv_added": [], "rules_added": [],
           "code_decisions": [], "questions": [], "project_fields": [], "images": [], "notes": [], "errors_site": []}

    # sources
    srcs = _sources(site, rel)
    used = {"doc"}
    by_id = {s["id"]: s for s in new.get("sources", [])}

    # values
    values = new.setdefault("values", {})
    fv_list = new.setdefault("field_verify", [])
    next_fv = max(_fv_numbers(new), default=0) + 1
    for key, e in sorted(site.get("values", {}).items()):
        old = values.get(key)
        if old is not None and not _from_site(old):
            rep["conflicts"].append(f"{key}: project.json has it from {old.get('source') or 'another source'}; kept. "
                                    f"The site file says {e['v']:g} {e['unit']} ({e['how']}): compare them, and ask "
                                    "the owner when they differ")
            continue
        v, rng, unit = _number(e)
        how = e["how"]
        if how in MEASURED_HOW:
            group, status = MEASURED_HOW[how], "MEASURED"
        elif how in DOCUMENT_HOW and confirmed:
            group, status = DOCUMENT_HOW[how], "MEASURED"
        else:
            group, status = "doc", "ASSUMED"
        used.add(group)
        val = {"v": v, "status": status, "source": srcs[group]["id"]}
        if unit:
            val["unit"] = unit
        if e.get("between"):
            val["between"] = list(e["between"])
        why = f"{how} ({e.get('source') or 'site file'})"
        if how in DOCUMENT_HOW and not confirmed:
            why += f"; parcel match is {match}"
        note = "; ".join(x for x in (e.get("note"), f"site file: {why}", e.get("photo") and f"photo {e['photo']}") if x)
        val["note"] = note
        if status == "ASSUMED":
            tag = (old or {}).get("fv")
            if not tag:
                tag, next_fv = f"FV-S{next_fv}", next_fv + 1
            val["fv"] = tag
            if rng:
                val["range"] = rng
            what = " TO ".join(e["between"]).upper() if e.get("between") else key.replace("_", " ").upper()
            entry = {"tag": tag, "what": what, "why": f"estimate from the feasibility site file: {why}",
                     "rank": len(fv_list) + 1, "values": [key]}
            at = next((i for i, f in enumerate(fv_list) if f.get("tag") == tag), None)
            if at is None:
                fv_list.append(entry)
            else:  # a re-run keeps the entry's place, rank and sign-off, so nothing moves or reopens
                fv_list[at] = {**fv_list[at], **entry, "rank": fv_list[at].get("rank", entry["rank"])}
            rep["fv_added"].append(tag)
        elif old and old.get("fv"):  # an estimate the site file now has measured: its tag closes
            fv_list[:] = [f for f in fv_list if f.get("tag") != old["fv"]]
            rep["notes"].append(f"{key} is now {how} in the site file; {old['fv']} removed")
        values[key] = val
        rep["values_updated" if old else "values_added"].append(key)

    # photos and the aerial
    photo_srcs = []
    for ph in site.get("photos", []):
        if f"SF-{ph['id']}" in SITE_SOURCES:
            rep["errors_site"].append(f"photo id {ph['id']!r} is reserved for the import's own sources; rename it")
            continue
        photo_srcs.append({"id": f"SF-{ph['id']}", "kind": "photo", "path": ph["path"],
                           "orientation_note": (f"camera facing {ph['facing']}, per the site file" if ph.get("facing")
                                                else "camera direction not recorded in the site file"),
                           "note": ph["caption"]})
    aerial = site.get("aerial")
    if aerial:
        if not os.path.isfile(os.path.join(pdir, aerial["path"])):
            rep["notes"].append(f"aerial {aerial['path']} is not in the project folder; not imported")
        elif re.fullmatch(r"(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9._/ -]*\.(jpg|jpeg|png|JPG|JPEG|PNG)", aerial["path"]):
            img = {"id": "AER-SF", "path": aerial["path"], "kind": "aerial", "source": aerial["source"],
                   "north_deg": aerial["north_deg"], "caption": "AERIAL FROM THE FEASIBILITY SITE FILE"}
            if aerial.get("site_px"):
                img["site_px"] = list(aerial["site_px"])
            new["images"] = [i for i in new.get("images", []) if i.get("id") != "AER-SF"] + [img]
            rep["images"].append("AER-SF")
        else:
            rep["notes"].append(f"aerial {aerial['path']} is not a JPEG or PNG inside the project folder; not imported")

    for group in sorted(used):
        by_id[srcs[group]["id"]] = srcs[group]
    for s in photo_srcs:
        by_id[s["id"]] = s
    new["sources"] = list(by_id.values())

    # project block
    meta = new["project"]
    juris = {k: site["jurisdiction"][k] for k in ("name", "city", "county", "state", "slug", "unincorporated")
             if k in site["jurisdiction"]}
    if meta.get("jurisdiction") != juris:
        meta["jurisdiction"] = juris
        rep["project_fields"].append("jurisdiction")
    if not str(meta.get("address", "")).strip():
        meta["address"] = site["address"].upper()
        rep["project_fields"].append("address")
    parcel = site.get("parcel", {})
    if confirmed and parcel.get("apn") and meta.get("apn") != parcel["apn"]:
        meta["apn"] = parcel["apn"]
        rep["project_fields"].append("apn")
    if confirmed and parcel.get("owner_of_record") and meta.get("owner", OWNER_PENDING) == OWNER_PENDING:
        meta["owner"] = parcel["owner_of_record"].upper()
        rep["project_fields"].append("owner")
    if not confirmed:
        rep["notes"].append(f"parcel match is {match}: APN, owner and document lot values were not taken as "
                            "settled; confirm the parcel (feasibility-report 02-site.md section 2)")

    # site block for the cover and the engineer packet
    zoning = site.get("zoning", {})
    block = {"file": rel, "parcel_match": match}
    if zoning.get("zone"):
        block["zoning"] = zoning["zone"]
    if zoning.get("overlays"):
        block["overlays"] = list(zoning["overlays"])
    if site.get("hazards"):
        block["hazards"] = [{"name": h["name"], "value": h["value"], **({"source": h["source"]} if h.get("source") else {})}
                            for h in site["hazards"]]
    new["site"] = block

    # rules that name the value they check
    rules = new.setdefault("rules", [])
    site_ids = {f"SF-{r['id']}" for r in site.get("rules", [])}
    rules[:] = [x for x in rules if not (x["id"].startswith("SF-") and x["id"] not in site_ids
                                          and x.get("note", "").startswith("from the feasibility site file"))]
    have = {r["id"] for r in rules}
    notes = new.setdefault("code_notes", [])
    cds = cd_ids(os.path.join(pdir, "logs", "code-decisions.md"), site.get("rules", []))
    rep["cd_ids"] = cds
    for r in site.get("rules", []):
        cd = cds[r["id"]]
        rep["code_decisions"].append({"cd": cd, "topic": r["topic"], "level": _level(r)})
        chk = r.get("check")
        if not (chk and all(k in r for k in ("op", "limit", "unit"))):
            continue
        key = chk["value"][1:]
        rid = f"SF-{r['id']}"
        if r.get("applies_when"):
            # Whether the condition holds is a judgment for stage 1, never a check from the first draft.
            rules[:] = [x for x in rules if x["id"] != rid]
            notes[:] = [n for n in notes if n["cd"] != cd] + [{"cd": cd, "conditions": True,
                                                                 "note": f"applies when: {r['applies_when']}"}]
            rep["notes"].append(f"rule {r['id']} applies only when {r['applies_when']}: no check added. "
                                f"If stage 1 finds it applies, add it to rules (check {chk['value']} "
                                f"{r['op']} {r['limit']:g} {r['unit']}, cd {cd})")
            continue
        if key not in values:
            rep["notes"].append(f"rule {r['id']} checks {key}, which is not in values; no project rule added")
            continue
        entry = {"id": rid, "element": r["topic"], "cd": cd,
                 "check": {"value": chk["value"], "op": r["op"], "limit": r["limit"], "unit": r["unit"]},
                 "note": f"from the feasibility site file ({_level(r)})"}
        if r.get("citation"):
            entry["citation"] = r["citation"]
        rules[:] = [x for x in rules if x["id"] != rid] + [entry]
        if rid not in have:
            rep["rules_added"].append(rid)
    if not rules:
        new.pop("rules")
    if not notes:
        new.pop("code_notes")
    rep["questions"] = [f"Q-SF-{q['id']}" for q in site.get("questions", [])]

    # the schema first (what --apply would write must load), then the project's own checks
    rep["errors"] = rep.pop("errors_site") or _validate(new) or [f"{i['where']}: {i['msg']}"
                                       for i in Project(new, os.path.abspath(project_path)).errors]
    return new, rep


def _level(r: dict) -> str:
    """The level the drawing skill may use: quoted or primary-read need the quote and the citation."""
    if r["level"] in ("quoted", "primary-read") and r.get("quote") and r.get("citation"):
        return r["level"]
    return "unquoted"


def _cd_entry(r: dict, site: dict, cd: str) -> str:
    level = _level(r)
    limit = f"{r['op']} {r['limit']:g} {r.get('unit', '')}".strip() if "limit" in r and "op" in r else "none stated"
    quote = f'"{r["quote"]}"' if r.get("quote") else "no verbatim quote in the site file"
    return "\n".join([
        f"## {cd} — {r['topic']} {_marker(r['id'])}",
        f"- Date: {r.get('asked') or site['written']}",
        f"- Asked through: feasibility-report site file ({r.get('source_tool') or 'tool not recorded'}), tag {r['tag']}",
        f"- Answer: {r['requirement']}",
        f"- Jurisdiction / edition used: {site['jurisdiction']['name']} / {r.get('edition') or 'not stated'}",
        f"- Citations: {r.get('citation') or 'none'}: {quote} — level {level}",
        f"- Limit: {limit}" + (f" (applies when: {r['applies_when']})" if r.get("applies_when") else ""),
        f"- Level: {level}" + ("" if level != "unquoted" else
                               " — prints no limit until a quote or the primary text holds it (05-code-questions.md)"),
        "- Supersedes: none",
        "",
    ])


def _write_log(path: str, header: str, blocks: list[tuple[str, str]], rewrite: bool) -> list[str]:
    """Add each (marker, text) whose marker starts no line of the file yet.

    rewrite=True also replaces an entry the import wrote before (from its marker line to
    the next `## ` heading) when the site file changed it. Returns the markers written.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, encoding="utf-8") as fh:
            have = fh.read()
    except FileNotFoundError:
        have = header
    written, out = [], have
    for marker, text in blocks:
        m = re.search(r"^" + re.escape(marker) + r".*?(?=^## |\Z)", out, re.M | re.S)
        if m is None:
            out = out.rstrip("\n") + "\n\n" + text
            written.append(marker.strip("#- ("))
        elif rewrite and m.group(0).rstrip("\n") != text.rstrip("\n"):
            out = out[:m.start()] + text.rstrip("\n") + "\n\n" + out[m.end():].lstrip("\n")
            written.append(marker.strip("#- ("))
    if out != have or not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(out.rstrip("\n") + "\n")
    return written


def apply(project_path: str, site_path: str) -> dict:
    """Write the import: project.json, logs/code-decisions.md and logs/questions.md."""
    site = load_site(site_path)
    new, rep = _plan(project_path, site_path, site)
    if rep["errors"]:
        return dict(rep, ok=False, applied=False)
    with open(project_path, "w", encoding="utf-8") as fh:
        json.dump(new, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    logs = os.path.join(os.path.dirname(os.path.abspath(project_path)), "logs")
    rep["code_decisions_written"] = _write_log(
        os.path.join(logs, "code-decisions.md"), "# Code decisions\n",
        [(f"## {rep['cd_ids'][r['id']]} ", _cd_entry(r, site, rep["cd_ids"][r["id"]])) for r in site.get("rules", [])],
        rewrite=True)
    # A question's status is the agent's to change, so a re-run adds new questions and never reopens one.
    rep["questions_written"] = _write_log(
        os.path.join(logs, "questions.md"), "# Questions\n",
        [(f"- Q-SF-{q['id']} (", f"- Q-SF-{q['id']} ({q.get('to') or 'City'}, from the feasibility site file): "
                             f"{q['question']}" + (f" Blocks: {q['blocks']}." if q.get("blocks") else "") + " Status: open.")
         for q in site.get("questions", [])], rewrite=False)
    return dict(rep, ok=True, applied=True)
