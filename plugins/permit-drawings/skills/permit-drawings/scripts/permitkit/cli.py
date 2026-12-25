"""Command line.

  python3 -m permitkit validate project.json
  python3 -m permitkit build project.json [--out DIR] [--no-determinism] [--svg]
  python3 -m permitkit qa BUILD_DIR [--project project.json] [--out qa.json]
  python3 -m permitkit preview BUILD_DIR [--dpi 50] [--out DIR] [--sheet ID] [--prefix P]
  python3 -m permitkit new-sheet A-3.1 [--title TITLE] [--dir sheets]
  python3 -m permitkit rules project.json        check drawn values against `rules`, no build
  python3 -m permitkit measure project.json [--build build] [--out FILE]   the "measure these" list
  python3 -m permitkit energy --zip 92651         climate zone for a ZIP, as a Value to paste
  python3 -m permitkit energy project.json [--write-rules]   Title 24 checks from the energy block
  python3 -m permitkit green project.json         CALGreen measure decisions from the green block
  python3 -m permitkit struct project.json [--calc-md FILE]   structural checks and preliminary calcs
  python3 -m permitkit options project.json [--pick ID]   the layout-options page; write the chosen option
  python3 -m permitkit site site/site.json project.json [--apply]   import the feasibility site file
  python3 -m permitkit engineer project.json [--out DIR]   the engineer packet
  python3 -m permitkit revise revise.json [--out DIR]   fixes drawn over a sheet the kit did not draw
  python3 -m permitkit patch --before a.json --after b.json --set plans.pdf   a 3D change on someone else's sheets
  python3 -m permitkit retag patch/revise.json --part ID --old W1 --new W3 --row 4 --set "3'-0\"=4'-0\""
  python3 -m permitkit compare plans.pdf new.pdf [--pages 1-12]   what a redrawn set lost beside the original
  python3 -m permitkit history save|note|model|status|compare|restore|check|pack|unpack project.json   versions of the set
  python3 -m permitkit model3d export|import|update|match project.json ...   plans and the CrossBeam 3D in step
  python3 -m permitkit api [module ...]       every drawing call, with its signature
  python3 -m permitkit modules                which optional modules are installed (optional.py)

Run with PYTHONPATH set to the skill's scripts folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

from . import optional

TEMPLATE = '''"""{sid} - {title}.

One script per sheet. Read every number from project.json through the kit.
Do not type a shared number here. Rebuild the whole set after any change:
    python3 -m permitkit build project.json && python3 -m permitkit qa build
"""
from permitkit import annot, arch  # also: fixtures, symbols, hatch, site, section. `python3 -m permitkit api` lists every call.


def build(kit):
    p = kit.project
    sh = kit.sheet("{sid}")

    # 1. Place each drawing at a true scale. extents = (x0, y0, x1, y1) real
    #    inches, including room for dimensions and labels. cell = (x, y, w, h)
    #    paper inches from the drawing-area lower-left. A view that does not fit
    #    raises ScaleError; change the scale or the cell, never shrink. cell=None
    #    uses the whole drawing area. Pass "fit" as the scale to take the largest
    #    standard scale that fits the cell.
    v = sh.view("DRAWING TITLE", '1/2" = 1\\'-0"', extents=(-24, -24, 240, 180), cell=None)

    # 2. Geometry first, in real inches (x east, y north on plans).
    # shell = arch.Shell(v, 0, 0, p.v("room_w"), p.v("room_d"),
    #                    t={{"N": p["t_ext"], "S": p["t_int"], "E": p["t_int"], "W": p["t_int"]}})
    # shell.N.window(p.v("w1_offset"), p["w1_width"])

    # 3. Dimensions and labels last. Dimension text comes from Values only.
    # annot.dim_chain(v, [p["seg_a"], p["seg_b"]], start=0, at=p.v("room_d") + 30,
    #                 axis="x", ext_from=p.v("room_d"))

    # 4. Notes. kit.text() prints values with their FV tags; kit.claim() refuses
    #    a compliance note that rests on an ASSUMED value.
    sh.notes([
        kit.text("EXAMPLE NOTE."),
    ])
    return sh
'''


def _issues(project):
    return {"ok": not project.errors, "errors": project.errors,
            "warnings": [i for i in project.issues if i["severity"] == "warning"],
            "chains": project.chain_report()}


def cmd_validate(a) -> int:
    from .model import Project, ProjectError
    try:
        p = Project.load(a.project)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    print(json.dumps(_issues(p), indent=1))
    return 0 if not p.errors else 1


def cmd_build(a) -> int:
    from .build import main_build
    return main_build(a.project, a.out, check_determinism=not a.no_determinism, svg=a.svg)


def cmd_qa(a) -> int:
    from . import qa
    rep = qa.run(a.build_dir, a.project)
    text = json.dumps(rep, indent=1, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        short = {"pass": rep["pass"], "summary": rep["summary"], "counts": rep["counts"],
                 "failed": {k: rep["checks"][k]["detail"] for k in rep["failed_checks"]}}
        if "rules" in short["failed"]:          # the rules list below carries the warnings
            short["failed"]["rules"] = [r["message"] for r in rep["checks"]["rules"]["rules"]
                                        if r["status"] == "fail"]
        if rep["checks"]["rules"]["status"] != "n/a":
            short["rules"] = [f"{r['status'].upper()}  {r['message']}" for r in rep["checks"]["rules"]["rules"]]
        fill = rep["advisory"]["sheet_fill"]
        if fill["low"]:                         # advisory: listed so the short report shows it
            short["sheet_fill_low"] = [f"{r['sheet']}: {r['used']:.0%} of the drawing area in use; an empty band "
                                       f"{r['empty_band_in']:g} in. tall" for r in fill["sheets"]
                                       if r["sheet"] in fill["low"]]
        short["report"] = a.out
        print(json.dumps(short, indent=1, ensure_ascii=False))
    else:
        print(text)
    return 0 if rep["pass"] else 1


def cmd_rules(a) -> int:
    """The QA `rules` report on project.json alone, without a build (a self-check)."""
    from .model import Project, ProjectError
    from .qa import rule_counts, rules_report
    try:
        p = Project.load(a.project)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    rows = rules_report(p)
    order = {"fail": 0, "warn": 1, "pass": 2}
    counts = rule_counts(rows)
    print(json.dumps({"ok": not p.errors and not counts["fail"], "counts": counts,
                      "errors": p.errors,
                      "lines": [f"{r['status'].upper()}  {r['message']}"
                                for r in sorted(rows, key=lambda r: order[r["status"]])],
                      "rules": rows}, indent=1, ensure_ascii=False))
    return 0 if not p.errors and not counts["fail"] else 1


def cmd_measure(a) -> int:
    """The "measure these" list (measure.py): open field-verify tags, ranked by what rests on them."""
    from .measure import markdown, measure_list
    from .model import Project, ProjectError
    try:
        p = Project.load(a.project)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    build = a.build or os.path.join(p.dir, "build")
    rep = measure_list(p, build)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(markdown(rep))
    print(json.dumps(dict(rep, open=len(rep["items"]) + len(rep["untagged"]), report=a.out),
                     indent=1, ensure_ascii=False))
    return 0


# ---- struct (struct.py): structural checks and the preliminary calc package
def cmd_struct(a) -> int:
    """The structure block: prescriptive table checks, triggers and preliminary calcs."""
    if not optional.installed("structural"):
        return _missing("structural")
    from .model import Project, ProjectError
    from .struct import calc_markdown, report
    try:
        p = Project.load(a.project)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    rep = report(p)
    rep["errors"] = p.errors
    if a.calc_md:
        target = os.path.abspath(a.calc_md)
        from .model import inside_dir
        if not inside_dir(os.path.dirname(target) or ".", p.dir):
            return _fail(f"--calc-md {a.calc_md} is outside the project folder")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(calc_markdown(p))
        rep["calc_md"] = os.path.relpath(target, p.dir)
    if not a.full:
        rep = {k: rep[k] for k in ("ok", "edition", "counts", "lines", "issues", "members", "errors", "banner")
               if k in rep} | ({"calc_md": rep["calc_md"]} if "calc_md" in rep else {})
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    return 0 if rep["ok"] and not p.errors else 1


# ---- options (options.py), site (sitefile.py), engineer (engineer.py)
def cmd_options(a) -> int:
    """The layout-options page, or --pick to write the owner's choice into project.json."""
    from .display import LayoutError
    from .model import PrintRefused, ProjectError
    from .options import OptionError, build_options, pick
    try:
        out = pick(a.project, a.pick) if a.pick else build_options(a.project, a.out)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    except (OptionError, LayoutError, PrintRefused, KeyError) as exc:
        return _fail(f"{type(exc).__name__}: {exc}")
    print(json.dumps(dict({"ok": True}, **out), indent=1, ensure_ascii=False))
    return 0


def cmd_site(a) -> int:
    """Import a feasibility site file: a dry run unless --apply."""
    from . import sitefile
    try:
        if a.apply:
            rep = sitefile.apply(a.project, a.site)
        else:
            rep = sitefile.plan(a.project, a.site)[1]
            rep.update(ok=not rep["errors"], applied=False)
    except (OSError, ValueError) as exc:  # SiteFileError is a ValueError
        return _fail(str(exc))
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    return 0 if rep["ok"] else 1


def cmd_engineer(a) -> int:
    """The engineer packet: print it, or --out to write it with the built sheet PDFs."""
    from . import engineer
    from .model import Project, ProjectError, inside_dir
    try:
        p = Project.load(a.project)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    build = a.build or os.path.join(p.dir, "build")
    if not a.out:
        print(engineer.packet(p, build))
        return 0
    if not inside_dir(a.out, p.dir):
        return _fail(f"--out {a.out} is outside the project folder")
    print(json.dumps(dict({"ok": True, "out": a.out}, **engineer.write(p, a.out, build)), indent=1))
    return 0


def cmd_revise(a) -> int:
    """Fixes drawn over the original page images of a set the kit did not draw (revise.py)."""
    from . import revise
    from .model import PrintRefused
    try:
        rep = revise.revise(a.spec, a.out)
    except (revise.ReviseError, PrintRefused, OSError) as exc:
        return _fail(str(exc))
    print(json.dumps(dict({"ok": True}, **rep), indent=1))
    return 0


def cmd_patch(a) -> int:
    """Propose how a 3D change is drawn on a plan set the kit did not draw (patchset.py)."""
    if not optional.installed("patch"):
        return _missing("patch")
    from . import patchset
    try:
        pages = _page_list(a.pages) if a.pages else None
        got = patchset.draft(a.before, a.after, a.set, a.out, mode=a.mode or "", name=a.name or "", pages=pages,
                             say=lambda s: print(s, file=sys.stderr))
    except (patchset.PatchError, OSError, ValueError) as exc:
        return _fail(str(exc))
    print(json.dumps(dict({"ok": True}, **got), indent=1, ensure_ascii=False))
    return 0


def cmd_compare(a) -> int:
    """What a finished plan set lost beside the original, whoever drew it (lost.py)."""
    if not optional.installed("patch"):
        return _missing("patch")
    from . import lost
    try:
        got = lost.compare(a.old, a.new, _page_list(a.pages) if a.pages else None)
    except (lost.PageError, OSError, ValueError) as exc:
        return _fail(str(exc))
    print(json.dumps({"ok": True, **got}, indent=1, ensure_ascii=False))
    return 0


def cmd_retag(a) -> int:
    """Give a changed opening its own tag and schedule row in revise.json (retag.py)."""
    if not optional.installed("patch"):
        return _missing("patch")
    from . import patchset, retag
    try:
        words = dict(w.split("=", 1) for w in a.set or ())
        got = retag.retag(a.spec, a.part, a.old, a.new or "", a.row, words, _fractions(a.row_box) if a.row_box else None,
                          [c.strip() for c in a.cells.split("|")] if a.cells else None)
    except (patchset.PatchError, OSError, ValueError) as exc:
        return _fail(str(exc))
    print(json.dumps({"ok": True, **got}, indent=1, ensure_ascii=False))
    return 0


def _fractions(text: str) -> list:
    """0.1,0.2,0.3,0.4 as a box."""
    out = [float(v) for v in text.split(",")]
    if len(out) != 4 or not (0 <= out[0] < out[2] <= 1 and 0 <= out[1] < out[3] <= 1):
        raise ValueError(f"{text} is not a box: left, top, right, bottom, each from 0 to 1")
    return out


def _page_list(text: str) -> list:
    """1-3,7 as [1, 2, 3, 7]."""
    out = []
    for part in text.split(","):
        lo, _, hi = part.partition("-")
        out += range(int(lo), int(hi or lo) + 1)
    return sorted(set(out))


def cmd_history(a) -> int:
    """Versions of the set, the notes behind them and the 3D built from them (history.py)."""
    from . import history
    from .model import ProjectError
    try:
        rep = a.run(history, a)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **rep}, indent=1, ensure_ascii=False))
    return 0 if rep.get("ok", True) else 1


# ---- model3d (link3d.py): plans and the CrossBeam 3D model in step
def cmd_model3d(a) -> int:
    """The 3D from project.json, a changed 3D back into project.json, or new plans under an edited 3D."""
    from . import link3d
    from .model import ProjectError
    try:
        rep = a.run(link3d, a)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1, ensure_ascii=False))
        return 1
    except (link3d.LinkError, OSError, ValueError, KeyError) as exc:
        return _fail(str(exc))
    print(json.dumps({"ok": True, **rep}, indent=1, ensure_ascii=False))
    return 0


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")


def _model3d_export(link3d, a) -> dict:
    from .model import Project
    p = Project.load(a.project)
    if p.errors:
        raise link3d.LinkError("; ".join(e["msg"] for e in p.errors))
    model, left_out = link3d.export(p)
    out = a.out or os.path.join(p.dir, "model3d.json")
    _write_json(out, model)
    return {"out": out, "parts": {k: len(model[k]) for k in link3d.KINDS if model[k]}, "no_3d_part": left_out}


def _stamp(model) -> str:
    return hashlib.sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()


def _model3d_out(link3d, a, model, edits, match, lining=()) -> dict:
    """The edits in the 3D's own ids, saved where asked, with what they had to leave alone. `lining`: those that line a
    3D up with the plans and are not saved in it yet. They come first."""
    from . import match3d
    edits, left = match3d.outward(edits, match, model)
    if a.out:
        _write_json(a.out, link3d.apply_edits(model, edits))
    edits = [*lining, *edits]
    if a.edits:
        _write_json(a.edits, edits)
    return {**({"lined_up": len(lining)} if lining else {}), **({"no_pair_in_3d": left} if left else {}), **({"out": a.out} if a.out else {}), "edits": a.edits or edits}


def _model3d_match(link3d, a) -> dict:
    from . import match3d
    data, model = _read_json(a.project), _read_json(a.model)
    match, edits, rep = match3d.find(_model3d_of(link3d, a.project), model, a.plans, [x.split("=", 1) for x in a.pair],
                                      _read_json(a.first) if a.first else None)
    out = _model3d_out(link3d, a, model, edits, None)
    if a.apply:
        data["model3d"]["match"] = match
        data["model3d"].pop("read", None)
        _write_json(a.project, data)
    return {"applied": a.apply, **rep, **out}


def _model3d_import(link3d, a) -> dict:
    from . import match3d
    from .model import Project
    Project.load(a.project)                      # a project.json that does not load says so here
    before, model = _read_json(a.project), _read_json(a.model)
    stamp, match = _stamp(model), match3d.fitting((before.get("model3d") or {}).get("match"), model)
    if (before.get("model3d") or {}).get("read") == stamp:
        raise link3d.LinkError("project.json already has the changes of this 3D, and this 3D does not have the edits that "
                               "came back. Save those edits to the 3D and use the new 3D, or go back to the project.json "
                               "from before that import")
    old = _model3d_of(link3d, a.old) if a.old else None
    model, lining = match3d.line_up(model, match)
    changed = match3d.inward(model, match, old or _model3d_of(link3d, a.project))
    data, edits, rep = link3d.read_back(before, changed, a.on_plans, a.guesses, old)
    rep["put_back"] = match3d.outward(rep["put_back"], match, model)[0]
    rep["by_hand"] += match3d.by_hand(model, match)
    out = _model3d_out(link3d, a, model, edits, match, lining)      # before project.json: it can refuse
    if rep.get("kept_as_existing"):
        rep["sheets_to_point"] = link3d.old_names(data, os.path.dirname(os.path.abspath(a.project)), rep["kept_as_existing"])
    if a.apply:
        data["model3d"].pop("read", None)
        if edits:                                # until these are saved, reading the same 3D again would undo them
            data["model3d"]["read"] = stamp
        if match:                                # told once: from here on, a change is one made after this import
            data["model3d"]["match"]["seen"] = match3d.seen(model, match)
        _write_json(a.project, data)
    return {"applied": a.apply, **rep, **out}


def _model3d_of(link3d, path) -> dict:
    """The 3D of a project.json, or a model file as it is."""
    from .model import Project
    data = _read_json(path)
    return link3d.export(Project.load(path))[0] if "values" in data else data


def _model3d_update(link3d, a) -> dict:
    from . import match3d
    model, old = _read_json(a.model), _model3d_of(link3d, a.old)
    match = match3d.fitting((_read_json(a.project).get("model3d") or {}).get("match"), model)
    model, lining = match3d.line_up(model, match)
    edited = match3d.inward(model, match, old)
    edits, rep = link3d.merge(old, _model3d_of(link3d, a.project), edited)
    return {**rep, "in_a_wall": link3d.in_the_way(link3d.apply_edits(edited, edits), edited),
            **_model3d_out(link3d, a, model, edits, match, lining)}


def _model3d_parser(sub) -> None:
    m = sub.add_parser("model3d", help="keep the plans and the CrossBeam 3D in step (references/plans-and-3d.md)")
    acts = m.add_subparsers(dest="action", required=True)

    def act(name, text, run):
        p = acts.add_parser(name, help=text)
        p.add_argument("project")
        p.set_defaults(fn=cmd_model3d, run=run)
        return p

    p = act("export", "write the CrossBeam model of project.json", _model3d_export)
    p.add_argument("--out", help="the model file (default model3d.json beside project.json)")
    p = act("import", "bring a changed 3D into project.json (dry run unless --apply)", _model3d_import)
    p.add_argument("model", help="the 3D model now, as JSON")
    p.add_argument("--guesses", choices=["house", "build"],
                   help="the owner's answer about ASSUMED sizes: how the house is, or something to build")
    p.add_argument("--on-plans", nargs="+", default=[], metavar="ID", help="new boxes that belong on the plans")
    p.add_argument("--old", metavar="FILE", help="when the plans changed too: the project.json that the 3D last matched")
    p.add_argument("--apply", action="store_true", help="write project.json")
    p.add_argument("--edits", metavar="FILE", help="write the edits for the 3D to this file")
    p.add_argument("--out", metavar="FILE", help="write the whole 3D with those edits to this file, to send with the new plans")
    p = act("match", "pair a 3D that has ids of its own, once (dry run unless --apply)", _model3d_match)
    p.add_argument("model", help="the 3D model now, as JSON")
    p.add_argument("--first", metavar="FILE", help="the 3D as CrossBeam first read it (version original): only changes made since are asked")
    p.add_argument("--plans", nargs="+", default=[], metavar="ID", help="parts in ask where the plans are right and the 3D is not, or all")
    p.add_argument("--pair", nargs="+", default=[], metavar="ID=3D-ID", help="parts in unsure or not_in_3d: which part of the 3D it is")
    p.add_argument("--apply", action="store_true", help="keep the pairs in project.json")
    p.add_argument("--edits", metavar="FILE", help="write the edits that line the 3D up with the plans to this file")
    p.add_argument("--out", metavar="FILE", help="write the whole 3D with those edits to this file")
    p = act("update", "edits that bring a changed 3D onto new plans", _model3d_update)
    p.add_argument("model", help="the 3D model now, as JSON")
    p.add_argument("--old", required=True, metavar="FILE",
                   help="the project.json (or the exported model) that the 3D was last in step with")
    p.add_argument("--out", metavar="FILE", help="write the whole 3D on the new plans to this file, to send with them")
    p.add_argument("--edits", metavar="FILE", help="write the edits for the 3D to this file")


def _history_parser(sub) -> None:
    h = sub.add_parser("history", help="versions of the set, the notes behind them, the 3D built from them")
    acts = h.add_subparsers(dest="action", required=True)

    def act(name, text, run, takes="project", what=None):
        p = acts.add_parser(name, help=text)
        p.add_argument("project", metavar=takes, help=what)
        p.set_defaults(fn=cmd_history, run=run)
        return p

    def note_numbers(p, text):
        p.add_argument("--notes", nargs="+", default=[], metavar="N", help=text)

    def dated(p):
        p.add_argument("--date", help="YYYY-MM-DD (default today)")

    p = act("note", "add a note, or change one with --id", lambda m, a: m.note(
        a.project, a.text, a.by, a.sheets, a.about, a.seen_on, a.id, a.close, a.date))
    p.add_argument("--text", help="the note, in the words of the person who gave it")
    p.add_argument("--by", help="who gave it (default OWNER)")
    p.add_argument("--sheets", nargs="+", metavar="A-2", help="the sheets it touches, or title-block")
    p.add_argument("--about", choices=["plans", "3d"], help="3d: only the 3D is wrong, the plans are right")
    p.add_argument("--seen-on", type=int, metavar="N", help="the 3D it was seen on")
    p.add_argument("--id", type=int, metavar="N", help="change this note instead of adding one")
    p.add_argument("--close", metavar="WHY", help="with --id: close it without a drawing change")
    dated(p)
    p = act("save", "save the current build as the next version", lambda m, a: m.save(
        a.project, a.summary, _numbers(a.notes, every=True), a.build, a.date))
    p.add_argument("--summary", required=True, help="one line the owner will recognize")
    note_numbers(p, "the notes this version answers, or all")
    p.add_argument("--build", help="build folder (default ./build beside project.json)")
    dated(p)
    p = act("model", "record a 3D model and the version it was built from", lambda m, a: m.model(
        a.project, a.version, a.file, a.project_id, a.job, _numbers(a.notes), a.date))
    p.add_argument("--version", type=int, help="the version it was built from (default the last)")
    p.add_argument("--file", help="the model file, to keep a copy")
    p.add_argument("--project-id", help="the CrossBeam project that holds it")
    p.add_argument("--job", help="the CrossBeam build job")
    note_numbers(p, "the 3D-only notes it fixes")
    dated(p)
    p = act("status", "what changed since the last version, open notes, stale 3D",
            lambda m, a: m.status(a.project, a.build))
    p.add_argument("--build", help="build folder (default ./build beside project.json)")
    p = act("compare", "the sheets and words that changed between two versions",
            lambda m, a: m.compare(a.project, a.older, a.newer))
    p.add_argument("older", type=int)
    p.add_argument("newer", type=int, nargs="?", help="default the last version")
    p = act("restore", "copy an old version's source and set into a new folder",
            lambda m, a: m.restore(a.project, a.version, a.out))
    p.add_argument("version", type=int)
    p.add_argument("--out", help="a new folder inside the project folder (default restored-v<N>)")
    act("check", "every saved file is still what was saved", lambda m, a: m.check(a.project))
    p = act("pack", "write the last version's source to one zip", lambda _, a: _pack().pack(a.project, a.out))
    p.add_argument("--out", help="the zip to write (default drawing-source-v<N>-kit-<version>.zip beside project.json)")
    p = act("unpack", "write a packed version into a new folder, to go on from it",
            lambda _, a: _pack().unpack(a.project, a.out), takes="file", what="the zip `history pack` wrote")
    p.add_argument("--out", required=True, help="a new folder")


def _pack():
    from . import pack
    return pack


def _numbers(words, every: bool = False):
    """--notes 3 4, or --notes all."""
    if every and words == ["all"]:
        return "all"
    from .history import HistoryError
    if not all(w.isdigit() for w in words):
        raise HistoryError(f"--notes takes note numbers{' or all' if every else ''}, not {' '.join(words)}")
    return [int(w) for w in words]


def _fail(msg: str) -> int:
    print(json.dumps({"ok": False, "msg": msg}))
    return 1


def _missing(name: str) -> int:
    return _fail(optional.message(name))


def cmd_modules(a) -> int:
    """Which optional modules (energy, structural, 3D, patch) this copy has, and which copies include the rest."""
    print(json.dumps(optional.report(), indent=1))
    return 0


def cmd_present(a) -> int:
    """The presentation model: presentation.html (and stills) from model3d plus presentation.json."""
    if not optional.installed("3d"):
        return _missing("3d")
    from . import presentation as pres
    from .model import Project, ProjectError, inside_dir
    try:
        p = Project.load(a.project)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    out = os.path.abspath(a.out or os.path.join(p.dir, "build", "presentation"))
    if not inside_dir(out, p.dir):
        return _fail(f"--out {a.out} is outside the project folder")
    try:
        rep = pres.write(p, out)
    except pres.PresentationError as exc:
        return _fail(str(exc))
    html = rep["html"]
    rep = {"ok": True, **rep, "html": os.path.relpath(html, p.dir)}
    if a.still:
        try:
            w, h = (int(n) for n in a.size.lower().split("x"))
        except ValueError:
            return _fail("--size must look like 1920x1080")
    stills = []
    for cam in a.still or []:
        name = f"still-{cam}-{a.time or 'day'}{'-clay' if a.clay else ''}.png"
        try:
            stills.append(os.path.relpath(pres.still(html, os.path.join(out, name),
                                                     cam if cam != "orbit" else None, a.time, (w, h), a.clay), p.dir))
        except (pres.PresentationError, OSError, subprocess.SubprocessError) as exc:
            return _fail(f"still {cam}: {exc}")
    if stills:
        rep["stills"] = stills
    print(json.dumps(rep, indent=1))
    return 0


def cmd_preview(a) -> int:
    from .model import inside_dir
    with open(os.path.join(a.build_dir, "build.json"), encoding="utf-8") as fh:
        sc = json.load(fh)
    if os.sep in a.prefix or (os.altsep and os.altsep in a.prefix) or ".." in a.prefix:
        return _fail(f"--prefix {a.prefix!r} must be a plain file name prefix, with no path separator or '..'")
    # The project folder is the folder of project.json, which build.json records.
    project_dir = os.path.dirname(os.path.normpath(os.path.join(a.build_dir, sc["paths"]["project"])))
    build_png = os.path.join(a.build_dir, "png")
    out = a.out or build_png
    if a.out and not inside_dir(a.out, project_dir):
        return _fail(f"--out {out!r} is outside the project folder {os.path.realpath(project_dir)!r}; "
                     "preview writes only inside the project folder")
    os.makedirs(out, exist_ok=True)
    engine = a.engine
    if engine == "auto":
        # poppler on macOS loads the regular face of Helvetica.ttc for Helvetica-Bold,
        # so bold text previews as regular. Apple's renderer (sips) does not.
        engine = "sips" if sys.platform == "darwin" and shutil.which("sips") else "pdftoppm"
    tool = shutil.which(engine)
    if not tool:
        return _fail(f"{engine} not found; rebuild with --svg and open the SVGs")
    width_in = {s["id"]: s["size_in"][0] for s in sc["sheets"]}
    wanted = a.sheet or list(sc["sheet_pdfs"])
    unknown = [sid for sid in wanted if sid not in sc["sheet_pdfs"]]
    if unknown:
        return _fail(f"no drawn sheet {', '.join(unknown)} in this build")
    targets = [(sid, os.path.join(out, f"{a.prefix}{sid}.png")) for sid in wanted]
    # The build clears build/png on every build, so a file there may be
    # replaced. Any other folder (such as permit-work/questions/ for pictures
    # sent to the owner) is never cleared, so preview never overwrites a file
    # there. The test is per file, by its real path.
    build_png_real = os.path.realpath(build_png)
    taken = [png for _, png in targets
             if os.path.exists(png) and os.path.dirname(os.path.realpath(png)) != build_png_real]
    if taken:
        return _fail("these files exist and preview never overwrites a file "
                     f"outside build/png: {', '.join(taken)}. Use a new --prefix")
    made = []
    for sid, png in targets:
        src = os.path.join(a.build_dir, sc["sheet_pdfs"][sid])
        if engine == "sips":
            subprocess.run([tool, "-s", "format", "png", src, "--out", png, "-Z",
                            str(int(width_in[sid] * a.dpi))], check=True, capture_output=True)
        else:
            subprocess.run([tool, "-r", str(a.dpi), "-png", "-singlefile", src, png[:-4]], check=True)
        made.append(png)
    print(json.dumps({"ok": True, "engine": engine, "png": made}, indent=1))
    return 0


def cmd_new_sheet(a) -> int:
    os.makedirs(a.dir, exist_ok=True)
    name = a.sid.lower().replace("-", "").replace(".", "_") + ".py"
    path = os.path.join(a.dir, name)
    if os.path.exists(path):
        print(f"{path} exists; not overwritten", file=sys.stderr)
        return 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(TEMPLATE.format(sid=a.sid, title=a.title))
    entry = {"id": a.sid, "title": a.title, "script": os.path.relpath(path, a.project_dir)}
    print(json.dumps({"wrote": path, "add_to_project_sheets": entry}, indent=1))
    return 0


# ---- energy and green (energy.py, greensheets.py; references/energy-and-green.md)

def cmd_energy(a) -> int:
    """Climate zone for a ZIP; or the Title 24 plan of project.json, optionally written into `rules`."""
    if not optional.installed("energy"):
        return _missing("energy")
    from . import energy
    from .model import Project, ProjectError
    if a.zip:
        try:
            print(json.dumps(energy.zone_entry(a.zip), indent=1))
        except energy.EnergyError as exc:
            return _fail(str(exc))
        return 0
    if not a.project:
        return _fail("give project.json or --zip")
    written = None
    if a.write_rules:
        try:
            written = energy.write_rules(a.project)
        except (energy.EnergyError, ProjectError) as exc:
            return _fail(str(exc))
    try:
        p = Project.load(a.project)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    pl = energy.plan(p)
    if pl is None:
        return _fail("project.json has no energy block")
    out = {"ok": not p.errors, "errors": [e for e in p.errors if e["code"].startswith("energy")],
           **pl.summary(), "rules_in_project": energy.rules_in_sync(p)}
    if written is not None:
        out["rules_written"] = written
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0 if out["ok"] and not out["checks"]["fail"] and not out["requirements_failed"] else 1


def cmd_green(a) -> int:
    if not optional.installed("energy"):
        return _missing("energy")
    from . import greensheets
    from .model import Project, ProjectError, PrintRefused
    try:
        p = Project.load(a.project)
        rep = greensheets.report(p)
    except ProjectError as exc:
        print(json.dumps({"ok": False, "errors": exc.errors}, indent=1))
        return 1
    except PrintRefused as exc:
        return _fail(str(exc))
    print(json.dumps({"ok": not rep["undecided"], **rep}, indent=1, ensure_ascii=False))
    return 0 if not rep["undecided"] else 1


#: What `permitkit api` lists, in reading order: (title, object, members or None for every public one).
API_SECTIONS = (
    ("kit (the `kit` passed to build)", "build:Kit", ("sheet", "value", "v", "text", "claim")),
    ("Sheet (kit.sheet)", "sheet:Sheet", ("view", "largest_scale", "panel", "notes", "sheet_index", "side_panel",
                                          "key_plan", "slot", "connection", "place_image", "drawing_area_in")),
    ("Panel (sh.panel)", "sheet:Panel", ("heading", "banner", "para", "numbered", "table", "legend", "grid_table",
                                          "opening_schedule", "fv_schedule", "columns", "fit", "space")),
    ("View (sh.view): geometry in real inches", "display:View",
     ("line", "polyline", "polygon", "rect", "circle", "arc", "path", "hatch", "text", "reserve", "P")),
    ("Project (kit.project)", "model:Project", ("value", "lookup", "v", "pt", "field", "item", "items", "fmt")),
    ("arch: walls, openings, stairs, elevation symbols, electrical", "arch", None),
    ("arch.Wall openings", "arch:Wall", ("door", "window", "slider", "bypass", "bifold", "cased", "infill",
                                         "overhead", "cut", "pt")),
    ("model3d: plans and elevations drawn from model3d in project.json", "model3d",
     ("walls", "wall_dims", "elevation", "box", "wall_openings", "elements", "num")),
    ("fixtures: plumbing, kitchen, appliances", "fixtures", None),
    ("annot: dimensions, leaders, keynotes, bubbles, clouds", "annot", None),
    ("symbols: opening, room, elevation, grid and level symbols", "symbols", None),
    ("hatch: material patterns for sections, details and site plans", "hatch", None),
    ("site: site-plan symbols", "site", None),
    ("section: elevations and sections", "section", None),
    ("layout: pick scales and cells for several views", "layout", None),
    ("tables: zoning table and rule limits", "tables", None),
    ("cover: the title sheet from project.json", "cover", None),
    ("pens: named line weights and text sizes", "pens", None),
)

STYLE_NOTE = """Style keywords on every View geometry call: stroke (colour, e.g. "#111111"), width (points),
fill (colour or None), dash (tuple of points, e.g. (4, 2)), status ("ASSUMED" draws grey dashed),
layer. Layers: "back" (textures, never collides), "geom" (building linework, the default; QA fails
text that sits on it), "annot" (dimension lines, leaders, setback lines; text may cross it).
Colours: permitkit.display INK, INK2, GREY, LIGHT, DIM, POCHE_E, POCHE_N, WHITE.
Project fields: kit.project.meta["title" | "address" | "owner" | "date" ...]."""


def _first_para(doc) -> str:
    import inspect
    doc = inspect.cleandoc(doc or "")
    return doc.split("\n\n")[0].replace("\n", " ").strip()


def _indent(text: str, pad: str) -> str:
    return "\n".join(pad + line if line else line for line in text.splitlines())


def _api_names(mod, obj, cls_name, members):
    import inspect
    if members is not None:
        return [n for n in members if hasattr(obj, n)]
    aliases = getattr(obj, "ALIASES", {}) if not cls_name else {}
    return [n for n, m in vars(obj).items() if not n.startswith("_")
            and (inspect.isfunction(m) or inspect.isclass(m))
            and (getattr(m, "__module__", "") == mod.__name__ or n in aliases)]


def _api_entry(mod, obj, mod_name, cls_name, n, full: bool) -> list:
    """One call: its signature, then its first docstring paragraph (full=True: the whole docstring)."""
    import inspect
    m = getattr(obj, n)
    if isinstance(m, property):
        return [f"  {n}  (property) {_first_para(m.__doc__)}"]
    try:
        sig = str(inspect.signature(m)).replace("(self, ", "(").replace("(self)", "()")
        sig = re.sub(r"(: |-> )\"?'([^']*)'\"?", r"\1\2", sig)    # string annotations, unquoted
    except (TypeError, ValueError):
        sig = ""
    out = [f"  {mod_name + '.' if not cls_name else ''}{n}{sig}"]
    doc = _indent(inspect.cleandoc(m.__doc__ or ""), "      ").strip() if full else _first_para(m.__doc__)
    aliases = getattr(obj, "ALIASES", {}) if not cls_name else {}
    if n in aliases and getattr(m, "__module__", "") != mod.__name__:
        doc = f"Alias of {aliases[n]}. {doc}"
    return out + ([f"      {doc}"] if doc else [])


def api_text(module_filter=None) -> str:
    """The kit's API from the code itself, in three depths.

    No filter: an index of every call by name. Module names (arch, fixtures):
    each call's signature and first docstring paragraph. module.call (or
    Panel.fit, Sheet.view): that call's whole docstring, with the module notes.
    """
    import importlib
    import inspect
    version = __import__("permitkit").__version__
    wanted = list(module_filter or [])
    calls = {w.lower() for w in wanted if "." in w}
    mods = {w.lower() for w in wanted if "." not in w}
    known = {t.partition(":")[0] for _, t, _ in API_SECTIONS} | {t.partition(":")[2].lower() for _, t, _ in API_SECTIONS}
    unknown = sorted(m for m in mods | {c.split(".", 1)[0] for c in calls} if m not in known)
    if not wanted:
        out = [f"permitkit {version} API. Positions are real inches on a view; text and symbol sizes are "
               "points.", "", STYLE_NOTE, "",
               "Index of every call. `api arch fixtures` gives signatures and one line each; "
               "`api tables.zoning_table` gives one call's full docs.", ""]
    else:
        out = [f"permitkit {version}. Real inches on a view, points for text. Plain `api` lists every call "
               "and the style keywords.", ""]
    for title, target, members in API_SECTIONS:
        mod_name, _, cls_name = target.partition(":")
        heads = {mod_name, cls_name.lower()} - {""}
        names_here = None
        if wanted:
            hit = [w.split(".", 1)[1] for w in calls if w.split(".", 1)[0] in heads]
            if not (heads & mods) and not hit:
                continue
            names_here = hit
        mod = importlib.import_module(f"permitkit.{mod_name}")
        obj = getattr(mod, cls_name) if cls_name else mod
        names = _api_names(mod, obj, cls_name, members)
        out.append(f"## {title}")
        if not wanted:
            out += ["  " + ", ".join(names), ""]
            continue
        if names_here:
            # One call in full, with the module notes it may point to (row formats, cell names).
            if not cls_name and mod.__doc__:
                out.extend([_indent(inspect.cleandoc(mod.__doc__), "  "), ""])
            lower = {n.lower(): n for n in names}
            for n in names_here:
                if n in lower:
                    out += _api_entry(mod, obj, mod_name, cls_name, lower[n], full=True)
                else:
                    out.append(f"  no call {n!r} here; calls: {', '.join(names)}")
        else:
            if not cls_name and mod.__doc__:
                out.append("  " + _first_para(mod.__doc__))
            for n in names:
                out += _api_entry(mod, obj, mod_name, cls_name, n, full=False)
        out.append("")
    if wanted and unknown:
        out.append(f"No module or class named {', '.join(unknown)}. Names: {', '.join(sorted(known - {''}))}.")
    return "\n".join(out)


def cmd_api(a) -> int:
    print(api_text(a.module or None))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="permitkit", description="Permit drawing kit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check project.json")
    v.add_argument("project")
    v.set_defaults(fn=cmd_validate)
    b = sub.add_parser("build", help="build every sheet into a set")
    b.add_argument("project")
    b.add_argument("--out")
    b.add_argument("--no-determinism", action="store_true", help="skip the two extra rebuilds")
    b.add_argument("--svg", action="store_true", help="also write SVG previews")
    b.set_defaults(fn=cmd_build)
    q = sub.add_parser("qa", help="run the QA gate on a build folder")
    q.add_argument("build_dir")
    q.add_argument("--project")
    q.add_argument("--out")
    q.set_defaults(fn=cmd_qa)
    p = sub.add_parser("preview", help="render PNG previews (sips on macOS, else pdftoppm)")
    p.add_argument("build_dir")
    p.add_argument("--dpi", type=int, default=50)
    p.add_argument("--engine", choices=["auto", "pdftoppm", "sips"], default="auto")
    p.add_argument("--out", help="folder for the PNGs, inside the project folder (default BUILD_DIR/png, "
                                 "which every build clears). Use permit-work/questions for pictures you "
                                 "send to the owner")
    p.add_argument("--sheet", action="append", help="render only this sheet id; repeat for more")
    p.add_argument("--prefix", default="", help="file name prefix, for example Q-012- gives Q-012-A-1.png; "
                                                "no path separator or '..'")
    p.set_defaults(fn=cmd_preview)
    r = sub.add_parser("rules", help="check drawn values in project.json against its rules, without a build")
    r.add_argument("project")
    r.set_defaults(fn=cmd_rules)
    m = sub.add_parser("measure", help="the 'measure these' list: open field-verify tags, ranked")
    m.add_argument("project")
    m.add_argument("--build", help="build folder to read where each tag prints (default ./build beside project.json)")
    m.add_argument("--out", help="also write the list as markdown for the owner")
    m.set_defaults(fn=cmd_measure)
    st = sub.add_parser("struct", help="structural checks (CRC tables) and preliminary calcs, without a build")
    st.add_argument("project")
    st.add_argument("--calc-md", help="write the preliminary calc package (markdown) to this file")
    st.add_argument("--full", action="store_true", help="print every row and calc in full")
    st.set_defaults(fn=cmd_struct)
    n = sub.add_parser("new-sheet", help="write a sheet script template")
    n.add_argument("sid")
    n.add_argument("--title", default="SHEET TITLE")
    n.add_argument("--dir", default="sheets")
    n.add_argument("--project-dir", default=".")
    n.set_defaults(fn=cmd_new_sheet)
    e = sub.add_parser("energy", help="Title 24 Part 6 checks from the energy block, or --zip for a climate zone")
    e.add_argument("project", nargs="?")
    e.add_argument("--zip", help="print the climate zone of this ZIP as a Value and source entry")
    e.add_argument("--write-rules", action="store_true",
                   help="replace the T24- rules in project.json with the generated checks")
    e.set_defaults(fn=cmd_energy)
    g = sub.add_parser("green", help="CALGreen measure decisions from the green block")
    g.add_argument("project")
    g.set_defaults(fn=cmd_green)
    op = sub.add_parser("options", help="draw the layout options on one page for the owner; --pick writes the choice")
    op.add_argument("project")
    op.add_argument("--out", help="folder for options.pdf (default build/options beside project.json)")
    op.add_argument("--pick", help="write this option's values and lists into project.json")
    op.set_defaults(fn=cmd_options)
    si = sub.add_parser("site", help="import a feasibility site file into project.json (dry run unless --apply)")
    si.add_argument("site")
    si.add_argument("project")
    si.add_argument("--apply", action="store_true", help="write project.json and the logs")
    si.set_defaults(fn=cmd_site)
    en = sub.add_parser("engineer", help="the engineer packet: what to design and stamp, with what it needs")
    en.add_argument("project")
    en.add_argument("--out", help="write packet.md and copy the built sheet PDFs into this folder")
    en.add_argument("--build", help="build folder with the sheet PDFs (default ./build beside project.json)")
    en.set_defaults(fn=cmd_engineer)
    rv = sub.add_parser("revise", help="draw fixes over the original sheet images of a set the kit did not draw")
    rv.add_argument("spec", help="revise.json (references/revise-sheets.md)")
    rv.add_argument("--out", help="output folder inside the revise.json folder (default revised/)")
    rv.set_defaults(fn=cmd_revise)
    pt = sub.add_parser("patch", help="propose how a 3D change is drawn on a plan set the kit did not draw")
    pt.add_argument("--before", required=True, help="the 3D the plans show now (JSON)")
    pt.add_argument("--after", required=True, help="the changed 3D (JSON)")
    pt.add_argument("--set", required=True, help="the person's plan set PDF; it is only read")
    pt.add_argument("--out", default="patch", help="folder for revise.json (default patch/)")
    pt.add_argument("--mode", choices=("first_submittal", "resubmittal"), help="which round this is (ask the person)")
    pt.add_argument("--name", help="short file-safe name for the new set")
    pt.add_argument("--pages", help="only these pages, such as 1-12,30")
    pt.set_defaults(fn=cmd_patch)
    cp = sub.add_parser("compare", help="the finished plan set beside the original: what was taken away and not put back")
    cp.add_argument("old", help="the untouched plan set PDF")
    cp.add_argument("new", help="the finished one, with the same pages")
    cp.add_argument("--pages", help="only these pages, such as 1-12,30")
    cp.set_defaults(fn=cmd_compare)
    tg = sub.add_parser("retag", help="in patch's revise.json, give a changed window or door its own tag and schedule row")
    tg.add_argument("spec", help="the revise.json that patch wrote")
    tg.add_argument("--part", required=True, help="the opening's id in the 3D")
    tg.add_argument("--old", required=True, help="the tag as the sheets print it")
    tg.add_argument("--new", help="its new tag; leave out to change the old tag's own schedule row")
    tg.add_argument("--row", type=int, help="the page with the schedule")
    tg.add_argument("--set", action="append", metavar="OLD=NEW", help="a word that differs in the schedule row; repeat for more")
    tg.add_argument("--row-box", metavar="X0,Y0,X1,Y1", help="a box around the old tag's row, for a table without side lines (0-1 fractions)")
    tg.add_argument("--cells", help="for a table in a scan: what the old tag's row prints, cell by cell, with | between")
    tg.set_defaults(fn=cmd_retag)
    _history_parser(sub)
    _model3d_parser(sub)
    api = sub.add_parser("api", help="print every drawing call with its signature, from the code")
    api.add_argument("module", nargs="*", help="limit to these modules, e.g. fixtures site section")
    api.set_defaults(fn=cmd_api)
    pr = sub.add_parser("present", help="presentation model: a textured, furnished 3D page from model3d "
                                        "(references/presentation.md)")
    pr.add_argument("project")
    pr.add_argument("--out", help="folder inside the project folder (default build/presentation)")
    pr.add_argument("--still", action="append", help="also save a PNG from this camera id ('orbit' for the "
                                                     "default view); repeat for more")
    pr.add_argument("--time", choices=["day", "golden", "dusk", "night"])
    pr.add_argument("--size", default="1920x1080", help="still size in pixels, WxH")
    pr.add_argument("--clay", action="store_true", help="stills in plain white clay (massing)")
    pr.set_defaults(fn=cmd_present)
    mo = sub.add_parser("modules", help="which optional modules are installed, and which copies include the rest")
    mo.set_defaults(fn=cmd_modules)
    a = ap.parse_args(argv)
    return a.fn(a)
