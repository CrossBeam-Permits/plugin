"""Layout options: two to four ways to lay out the same scope, side by side on one page.

When the scope says what to build but not how (a garage conversion, an
addition, a new unit), the owner picks a layout before the set is drawn
(references/layout-options.md). Each option is an entry in project.json
`options` and a script in the project's `options/` folder:

    "options": [
      {"id": "A1", "title": "ONE BEDROOM", "script": "options/a1.py",
       "summary": "Bedroom across the back, bath between bedroom and living room.",
       "values": {"bed_s": {"v": 132, "status": "PROPOSED"}},
       "show": [{"label": "BEDROOM", "text": "{bed_area:sf}"}],
       "pros": ["Separate bedroom"], "cons": ["Smaller living room"]}
    ]

    # options/a1.py
    def extents(kit):           # (x0, y0, x1, y1) real inches the plan needs
        ...
    def draw(kit, v):           # draw the option's plan in view v, as a sheet script would
        ...

An option's `values` are added to (or replace) the project's values for that
option only; `walls`, `openings`, `rooms`, `fixtures`, `stairs` and `guards`
given in an option replace those lists for that option. Each option is checked
against the project's `rules` with its own values, so the page shows what
each layout passes, fails or still has to verify.

    python3 -m permitkit options project.json             # build/options/options.pdf (+ png, json)
    python3 -m permitkit options project.json --pick A1   # write A1 into project.json

The page is for the owner's choice. It prints LAYOUT OPTIONS - NOT FOR PERMIT
OR CONSTRUCTION, never goes into the permit set, and the build never reads it.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import shutil
import subprocess

from . import layout
from .build import Kit, _load_script, _sheet_imports
from .model import Project, ProjectError, SourceFloat, _validate, inside_dir
from .notes import fill
from .pdf import write_pdf
from .qa import rules_report

SHEET_ID = "OPT-1"
STATUS = "LAYOUT OPTIONS FOR OWNER SELECTION - NOT FOR PERMIT OR CONSTRUCTION"
LIST_BLOCKS = ("walls", "openings", "rooms", "fixtures", "stairs", "guards")


class OptionError(ValueError):
    pass


def variant_data(data: dict, opt: dict) -> dict:
    """The project data with one option applied: its values merged, its lists in place."""
    out = copy.deepcopy(data)
    out.setdefault("values", {}).update(copy.deepcopy(opt.get("values", {})))
    for blk in LIST_BLOCKS:
        if blk in opt:
            out[blk] = copy.deepcopy(opt[blk])
    return out


def unpicked(data: dict) -> dict:
    """The project data as it was before the last --pick: the chosen option's `replaced`
    record restored, so a page or a second pick starts from the layout before the pick."""
    out = copy.deepcopy(data)
    for opt in out.get("options", []):
        before = opt.pop("replaced", None)
        if not (opt.get("chosen") and before):
            continue
        values = out.setdefault("values", {})
        for key, val in before.get("values", {}).items():
            if val is None:
                values.pop(key, None)
            else:
                values[key] = val
        for blk in LIST_BLOCKS:
            if blk in before:
                if before[blk] is None:
                    out.pop(blk, None)
                else:
                    out[blk] = before[blk]
    return out


def _options(project) -> list[dict]:
    opts = project.data.get("options") or []
    if not opts:
        raise OptionError("project.json has no options. Add two to four entries to `options` "
                          "(references/layout-options.md)")
    return opts


def _load(path: str):
    try:
        return _load_script(path, required=("extents", "draw"))
    except AttributeError as exc:
        raise OptionError(f"{exc} (references/layout-options.md)") from None


def _rule_lines(rows: list[dict]) -> tuple[str, list[list[str]]]:
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("pass", "warn", "fail")}
    head = f"{counts['pass']} PASS, {counts['warn']} WARN, {counts['fail']} FAIL" if rows else "NO RULES RECORDED YET"
    lines = []
    for r in rows:
        if r["status"] == "pass":
            continue
        need = {">=": "MIN.", "<=": "MAX.", "==": ""}[r["op"]]
        drawn = r.get("drawn_text") or "NOT DRAWN"
        lines.append([r["status"].upper(), f"{r['element'].upper()}: {drawn} ({need} {r['limit']:g} {r['unit']})"])
    return head, lines


def build_options(project_path: str, out_dir: str | None = None, png: bool = True) -> dict:
    """Draw the one-page comparison. Returns a report with the files written and each option's checks."""
    base = Project.load(project_path)
    if base.errors:
        raise ProjectError([f"{i['where']}: {i['code']}: {i['msg']}" for i in base.errors])
    opts = _options(base)
    out_dir = out_dir or os.path.join(base.dir, "build", "options")
    if not inside_dir(out_dir, base.dir):
        raise OptionError(f"{out_dir} is outside the project folder")

    # Build every Project from the file as written: base.data already holds the derived
    # STRUCT-* rules, and loading it again would add them twice.
    with open(base.path, encoding="utf-8") as fh:
        raw = json.load(fh, parse_float=SourceFloat)
    raw = unpicked(raw)
    page_data = copy.deepcopy(raw)
    page_data["sheets"] = [{"id": SHEET_ID, "title": "LAYOUT OPTIONS"}]
    page_data["project"]["status_label"] = STATUS
    page_data["revisions"] = []
    kit = Kit(Project(page_data, base.path))
    sh = kit.sheet(SHEET_ID)
    dw, dh = sh.drawing_area_in

    variants, mods = [], []
    folders = {os.path.dirname(base.resolve_path(o["script"])) for o in opts}
    folders |= {os.path.dirname(base.resolve_path(e["script"])) for e in base.sheets if e.get("script")}
    report = {"options": [], "files": {}}
    with contextlib.ExitStack() as stack:
        for folder in sorted(folders):
            stack.enter_context(_sheet_imports(folder))
        for opt in opts:
            var = Project(variant_data(raw, opt), base.path)
            if var.errors:
                raise OptionError(f"option {opt['id']}: " + "; ".join(f"{i['where']}: {i['msg']}" for i in var.errors))
            path = base.resolve_path(opt["script"])
            if not os.path.isfile(path):
                raise OptionError(f"option {opt['id']}: script {opt['script']} does not exist")
            variants.append(var)
            mods.append(_load(path))

        n = len(opts)
        plans_h = dh * 0.58
        cols = layout.split((0.0, 0.0, dw, dh), [1] * n, "x", 0.4)
        cells = [(c[0], dh - plans_h, c[2], plans_h) for c in cols]
        exts = [tuple(m.extents(Kit(v))) for m, v in zip(mods, variants)]
        # one scale for every option, so the owner compares like with like
        labels = [sh.largest_scale(e, (c[0], c[1], c[2], c[3] - 0.8)) for e, c in zip(exts, cells)]
        from .units import scale as get_scale
        common = min(labels, key=lambda lab: get_scale(lab).ratio)
        for opt, var, mod, ext, cell in zip(opts, variants, mods, exts, cells):
            v = sh.view(f"OPTION {opt['id']}: {opt['title']}",
                        common, ext, cell=cell)
            v.project = var
            mod.draw(Kit(var), v)

        for opt, var, col in zip(opts, variants, cols):
            rows = rules_report(var)
            head, lines = _rule_lines(rows)
            panel = sh.panel((col[0], 0.0, col[2], dh - plans_h - 0.4))
            if opt.get("summary"):
                panel.para(str(opt["summary"]).upper(), size=8.5)
                panel.space(6)
            facts = [[str(r["label"]).upper(), fill(var, str(r["text"])) if "{" in str(r["text"]) else str(r["text"])]
                     for r in opt.get("show", [])]
            facts.append(["CODE CHECKS", head])
            panel.grid_table([("ITEM", 1.6), ("THIS OPTION", None, "wrap")], facts, size=8.0)
            if lines:
                panel.space(6)
                panel.grid_table([("CHECK", 0.7), ("TO RESOLVE", None, "wrap")], lines, size=7.5)
            for label, items in (("PROS", opt.get("pros", [])), ("CONS", opt.get("cons", []))):
                if items:
                    panel.space(8)
                    panel.heading(label, size=8.5)
                    panel.numbered([str(x).upper() for x in items], size=8.0)
            report["options"].append({"id": opt["id"], "title": opt["title"], "checks": head,
                                      "rules": [{k: r.get(k) for k in ("id", "element", "status", "message")}
                                                for r in rows]})
        sh.notes([
            "EACH OPTION IS DRAWN TO SCALE FROM PROJECT.JSON ON THE SAME EXISTING CONDITIONS.",
            "CODE CHECKS COMPARE EACH OPTION'S DRAWN VALUES WITH THE RULES RECORDED FOR THIS PROJECT. "
            "A WARN NEEDS A MEASUREMENT OR A CODE ANSWER; A FAIL NEEDS A DESIGN CHANGE OR CITY RELIEF.",
            "PICK ONE OPTION, OR ASK FOR A MIX. THE PERMIT SET IS DRAWN FROM THE CHOSEN OPTION.",
            "NOT FOR PERMIT OR CONSTRUCTION.",
        ], title="ABOUT THESE OPTIONS")
        page = sh.finish()

    os.makedirs(out_dir, exist_ok=True)
    pdf = os.path.join(out_dir, "options.pdf")
    write_pdf([page], pdf, title="LAYOUT OPTIONS")
    report["files"]["pdf"] = os.path.relpath(pdf, base.dir)
    if png and shutil.which("pdftoppm"):
        stem = os.path.join(out_dir, "options")
        subprocess.run(["pdftoppm", "-png", "-r", "60", "-singlefile", pdf, stem], check=True)
        report["files"]["png"] = os.path.relpath(stem + ".png", base.dir)
    side = os.path.join(out_dir, "options.json")
    with open(side, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    report["files"]["json"] = os.path.relpath(side, base.dir)
    report["scale"] = common
    return report


def pick(project_path: str, option_id: str) -> dict:
    """Write the chosen option into project.json: its values and lists become the project's.

    The other options stay in `options` (with chosen: false) as the record of
    what the owner saw. Returns what changed. The sheet scripts still draw the
    plan: point the proposed plan at the chosen option's draw() (or copy it).
    """
    with open(project_path, encoding="utf-8") as fh:
        data = json.load(fh)
    opts = data.get("options") or []
    chosen = next((o for o in opts if o.get("id") == option_id), None)
    if chosen is None:
        raise OptionError(f"no option {option_id!r}; options are {', '.join(o.get('id', '?') for o in opts) or 'none'}")
    base = unpicked(data)
    new = variant_data(base, chosen)
    for o in new.get("options", []):
        o["chosen"] = o.get("id") == option_id
        if o["chosen"]:  # what the pick replaced, so a later pick or page can undo it
            o["replaced"] = {"values": {k: base.get("values", {}).get(k) for k in chosen.get("values", {})}}
            o["replaced"].update({b: base.get(b) for b in LIST_BLOCKS if b in chosen})
    errors = _validate(new) or [f"{i['where']}: {i['msg']}" for i in Project(new, os.path.abspath(project_path)).errors]
    if errors:
        raise OptionError("the chosen option leaves project.json invalid: " + "; ".join(errors))
    with open(project_path, "w", encoding="utf-8") as fh:
        json.dump(new, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return {"ok": True, "chosen": option_id, "values": sorted(chosen.get("values", {})),
            "lists": [b for b in LIST_BLOCKS if b in chosen], "script": chosen["script"]}
