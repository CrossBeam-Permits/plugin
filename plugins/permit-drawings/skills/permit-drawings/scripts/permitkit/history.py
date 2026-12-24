"""The history of a plan set: numbered versions, the notes behind each, and the 3D built from it.

  python3 -m permitkit history note project.json --text "..." [--by WHO] [--sheets A-2 A-4] [--about 3d] [--seen-on N]
  python3 -m permitkit history note project.json --id 4 [--sheets A-2] [--close "why"]      change a note
  python3 -m permitkit history save project.json --summary "..." [--notes 3 4 | --notes all]
  python3 -m permitkit history model project.json [--version N] [--file model.json] [--project-id ID] [--job ID]
  python3 -m permitkit history status project.json       what changed since the last version, open notes, stale 3D
  python3 -m permitkit history compare project.json 4 [6]   the sheets and words that changed between two versions
  python3 -m permitkit history restore project.json 3 [--out DIR]   the source and set of an old version
  python3 -m permitkit history check project.json        every saved file is still what was saved
  python3 -m permitkit history pack | unpack             the last version's source as one zip (pack.py)

A version is a set the owner saw. A sheet takes the number of the version in
which its drawing last changed and prints it in its title block; a sheet that
did not change carries over. "Its drawing" is what the sheet draws outside the
title block, plus its own title, scale and key plan. The rest of the title
block (date, release label, revisions) is shared by every sheet, so it is compared
once for the set. No tolerance: the same source always draws the same page.

Plain files, no git. history/ holds versions.json (the record), CHANGES.md
(written from it, for the owner), v<N>/ (the set PDF and build.json) and
files/<sha256> (every input, stored once however many versions use it).
"""
from __future__ import annotations

import collections
import contextlib
import datetime
import functools
import hashlib
import json
import os
import shutil
import tempfile

from . import __version__
from .display import Page
from .model import Project, ProjectError, inside_dir
from .pdf import content_stream

SCHEMA = "permitkit-history/1"
DIR, RECORD, CHANGES, FILES = "history", "versions.json", "CHANGES.md", "files"
TITLE_BLOCK = "title-block"     # what a note names when it is about the shared title block
#: Title-block fields every sheet shares, and the words CHANGES.md uses for them.
SHARED_FIELDS = {"project": "project title", "address": "address", "owner": "owner", "contractor": "contractor",
                 "apn": "parcel number", "permit_no": "permit number", "preparer": "preparer",
                 "preparer_info": "preparer details", "date": "date", "status": "release label",
                 "statement": "preparer statement", "revision": "revision list", "stamp": "stamp box label"}
MISSING = "missing"             # stands in for the hash of an attached PDF that is not on disk
KEEP_WORDS = 60                 # changed text lines kept per sheet in versions.json
SHOW_WORDS = 6                  # and shown per sheet in CHANGES.md


class HistoryError(ProjectError):
    """The history cannot do what was asked. Nothing was written."""

    def __init__(self, msg: str):
        super().__init__([f"history: {msg}"])
        self.args = (msg,)


# ------------------------------------------------------------------ files


def _sha(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _write(path: str, text: str) -> None:
    """Replace a file in one step, so a crash never leaves half a record."""
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _read_json(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _folder(project_dir: str, *parts: str) -> str:
    return os.path.join(project_dir, DIR, *parts)


@contextlib.contextmanager
def _locked(project_dir: str):
    """One command at a time writes the record, so two notes given at once are both kept.
    The system drops the lock when the process ends, however it ends."""
    os.makedirs(_folder(project_dir), exist_ok=True)
    with open(_folder(project_dir, ".lock"), "a+b") as fh:
        try:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX)
        except (ImportError, OSError):      # Windows, or a disk without locks: works, one command at a time
            pass
        yield


def load(project_dir: str) -> dict:
    """The record, or an empty one when the project has no history yet."""
    path = _folder(project_dir, RECORD)
    if not os.path.exists(path):
        if os.path.isdir(_folder(project_dir, FILES)):       # save writes the record before the first file
            raise HistoryError(f"{path} is gone but the saved versions are still there. Restore it from a copy")
        return {"schema": SCHEMA, "versions": [], "notes": [], "models": []}
    try:
        rec = _read_json(path)
    except ValueError as exc:
        raise HistoryError(f"{path} is not valid JSON ({exc}). Restore it from a copy; do not delete it") from None
    if not isinstance(rec, dict) or rec.get("schema") != SCHEMA:
        raise HistoryError(f"{path} is not a {SCHEMA} record; a newer kit may have written it")
    return rec


def _store(project_dir: str, rec: dict, title: str) -> None:
    os.makedirs(_folder(project_dir), exist_ok=True)
    _write(_folder(project_dir, RECORD), json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    _write(_folder(project_dir, CHANGES), changes_md(rec, title))


def input_files(project: Project) -> dict:
    """{path relative to the project: SHA-256} of every file a redraw needs: project.json, everything
    in the sheet script folders (a sheet can import common.py or read a table), attached PDFs and images."""
    root = os.path.realpath(project.dir)
    scripts = [e["script"] for e in project.sheets + (project.data.get("options") or []) if e.get("script")]
    paths = {os.path.join(root, rel) for rel in
             [os.path.basename(project.path), *[e["attach"] for e in project.sheets if e.get("attach")],
              *[i["path"] for i in project.data.get("images", [])]]}
    for folder in {os.path.dirname(os.path.join(root, s)) for s in scripts}:
        for here, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if d != "__pycache__" and not d.startswith(".")]
            paths |= {os.path.join(here, n) for n in names if not n.startswith(".")}
    return {os.path.relpath(p, root).replace(os.sep, "/"): _sha(p) for p in sorted(paths) if os.path.isfile(p)}


# ------------------------------------------------------------------ what a sheet draws


def _drawn(ops, width: float, height: float, sheet_id: str) -> str:
    """The PDF operators of these ops, with each image named by its picture, so a photo's clean copy draws the same."""
    page = Page(sheet_id, width, height)
    page.ops = list(ops)
    return content_stream(page, {op["raster"].sha256: op["raster"].picture_sha256 for op in ops if op["k"] == "image"}
                          ).decode("latin-1")


def digests(sheet) -> dict:
    """Two hashes of a finished sheet: all it draws, and its linework without the words."""
    page, key = sheet.page, sheet.key_plan_page()
    parts = [[op for op in page.ops if op.get("region") != "tb"], key.ops if key else []]

    def sha(words, keep=lambda op: True) -> str:
        drawn = [_drawn([op for op in ops if keep(op)], page.width, page.height, sheet.id) for ops in parts]
        return hashlib.sha256("\n".join([f"{page.width} {page.height}", *drawn, *words]).encode()).hexdigest()
    return {"drawing_sha256": sha([sheet.title, sheet.subtitle or "", sheet.scale_text]),
            "linework_sha256": sha([], lambda op: op["k"] != "text")}


def sheet_words(record: dict) -> collections.Counter:
    """The text a sheet prints outside the title block, wrapped lines joined."""
    groups: dict = {}
    for i, t in enumerate(record["texts"]):
        if t["region"] != "tb":
            groups.setdefault((t["region"], (t.get("meta") or {}).get("group") or i), []).append(t["s"])
    return collections.Counter(" ".join(v) for v in groups.values())


# ------------------------------------------------------------------ comparing with the last version


def current_sheets(project: Project, drawn: dict) -> list[dict]:
    """The project's sheets in bound order. drawn: {sheet id: digests()}. An attached PDF counts by its bytes."""
    out = []
    for e in project.sheets:
        row = {"id": e["id"], "title": e["title"], "source": e.get("script") or e["attach"]}
        if e.get("attach"):
            path = project.resolve_path(e["attach"])
            row["drawing_sha256"] = row["linework_sha256"] = _sha(path) if os.path.isfile(path) else MISSING
        else:
            row.update({k: drawn[e["id"]][k] for k in ("drawing_sha256", "linework_sha256")})
        out.append(row)
    return out


def _match(before: list[dict], now: list[dict], keys=("drawing_sha256", "title", "source", "id")) -> dict:
    """{sheet id now: its row in the last version}. A sheet keeps its identity when its
    number, title or script changes: the same drawing first, then title, script, number."""
    pairs, left, right = {}, list(before), list(now)
    for key in keys:
        a, b = collections.Counter(r[key] for r in left), collections.Counter(r[key] for r in right)
        for r in list(right):
            if a[r[key]] == 1 and b[r[key]] == 1:
                old = next(o for o in left if o[key] == r[key])
                pairs[r["id"]] = old
                left.remove(old)
                right.remove(r)
    return pairs


@functools.lru_cache(maxsize=4)
def _redrawn(project_dir: str, n: int, set_sha256: str) -> dict:
    """{sheet id: digests()} of version n drawn again by this copy of the kit."""
    from .build import draw
    tmp = tempfile.mkdtemp(prefix="permitkit-history-")
    try:
        path = _unpack(project_dir, _version(load(project_dir), n), tmp)
        return {sh.id: digests(sh) for sh in draw(Project.load(path))[0]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _last_sheets(project_dir: str, rec: dict) -> tuple[list[dict], str | None]:
    """The last version's sheets, and a warning. After a kit update the old source is
    drawn again first, so a change in how the kit draws does not read as a change to the plans."""
    if not rec["versions"]:
        return [], None
    last = rec["versions"][-1]
    if last["kit"] == __version__:
        return last["sheets"], None
    try:
        now = _redrawn(project_dir, last["n"], last["set_sha256"])
    except Exception as exc:  # the old source can fail in any way a sheet script can
        return last["sheets"], (f"version {last['n']} was drawn with kit {last['kit']} and kit {__version__} cannot "
                                f"redraw it ({type(exc).__name__}: {exc}), so sheets can read as changed only "
                                "because the kit draws them differently")
    return [{**s, **now.get(s["id"], {})} for s in last["sheets"]], None


def compare_build(project: Project, sheets: list[dict]) -> dict:
    """Compare sheets (current_sheets) with the last version.

    Returns next (the number a save would take), versions {sheet id: the version it
    last changed in}, changed, carried, renumbered, removed and warning."""
    rec = load(project.dir)
    before, warning = _last_sheets(project.dir, rec)
    pairs, n = _match(before, sheets), len(rec["versions"]) + 1
    kept = {s["uid"] for s in before}
    gone = {s["uid"]: s for v in rec["versions"] for s in v["sheets"] if s["uid"] not in kept}
    back = _match(list(gone.values()), [s for s in sheets if s["id"] not in pairs], ("drawing_sha256", "title"))
    uid = max((int(s["uid"][1:]) for v in rec["versions"] for s in v["sheets"]), default=0)
    out = {"next": n, "versions": {}, "sheets": [], "changed": [], "carried": [], "renumbered": [],
           "removed": [{k: s[k] for k in ("uid", "id", "title")} for s in before
                       if s["uid"] not in {p["uid"] for p in pairs.values()}],
           "warning": warning}
    for s in sheets:
        old = pairs.get(s["id"])
        same = old and old["drawing_sha256"] == s["drawing_sha256"]
        known = old or back.get(s["id"])
        if not known:
            uid += 1
        row = {"uid": known["uid"] if known else f"s{uid}", **s, "version": old["version"] if same else n}
        out["sheets"].append(row)
        out["versions"][s["id"]] = row["version"]
        if old and old["id"] != s["id"]:
            out["renumbered"].append({"uid": row["uid"], "from": old["id"], "to": s["id"]})
        if same:
            out["carried"].append(row["uid"])
        else:
            out["changed"].append({"uid": row["uid"], "id": s["id"], "title": s["title"],
                                   "how": "changed" if old else "back" if known else "new",
                                   **({"was": old["id"], "lines": old["linework_sha256"] != s["linework_sha256"]}
                                      if old else {})})
    return out


def _word_changes(before: collections.Counter, now: collections.Counter) -> dict:
    added, removed = sorted((now - before).elements()), sorted((before - now).elements())
    return {"added": added[:KEEP_WORDS], "removed": removed[:KEEP_WORDS],
            "more_words": max(0, len(added) - KEEP_WORDS) + max(0, len(removed) - KEEP_WORDS)}


def _shared(sidecar: dict) -> dict:
    tb = sidecar["sheets"][0]["title_block"] if sidecar["sheets"] else {}
    return {f: tb.get(f, "") for f in SHARED_FIELDS}


def _records(sidecar: dict) -> dict:
    return {r["id"]: r for r in sidecar["sheets"]}


# ------------------------------------------------------------------ reading a build


def _fresh_build(project: Project, build_dir: str) -> dict:
    """build.json of a build that matches the project as it is now, or HistoryError."""
    from .build import inputs_sha256
    path = os.path.join(build_dir, "build.json")
    if not os.path.isfile(path):
        raise HistoryError(f"no build in {build_dir}. Run `python3 -m permitkit build` first")
    sc = _read_json(path)
    if (sc.get("project_sha256"), sc.get("inputs_sha256"), sc.get("kit_version")) != \
            (project.sha256, inputs_sha256(project), __version__):
        raise HistoryError("the build is older than project.json, a sheet script or the kit. Build again first")
    changed = [f for f, sha in sc["file_sha256"].items()
               if not os.path.isfile(os.path.join(build_dir, f)) or _sha(os.path.join(build_dir, f)) != sha]
    if changed:
        raise HistoryError(f"{', '.join(changed)} is not the file the build wrote. Build again first")
    return sc


def _set_file(sidecar: dict) -> str:
    """The PDF that is the whole set: with the attached PDFs when the build merged them."""
    return next((a["merged_into"] for a in sidecar["attachments"] if a.get("merged_into")), sidecar["set_pdf"])


def _load_project(path: str) -> Project:
    project = Project.load(path)
    if project.errors:
        raise ProjectError([f"{i['where']}: {i['code']}: {i['msg']}" for i in project.errors])
    return project


def _build_dir(project: Project, build: str | None) -> str:
    return build or os.path.join(project.dir, "build")


# ------------------------------------------------------------------ versions


def _version(rec: dict, n: int) -> dict:
    if not 1 <= n <= len(rec["versions"]):
        raise HistoryError(f"there is no version {n}; saved versions: {len(rec['versions']) or 'none'}")
    return rec["versions"][n - 1]


def _held(rec: dict, n: int) -> dict:
    """Version n, when its files are here. A folder written from a pack starts at the packed version."""
    version = _version(rec, n)
    if n < rec.get("packed", 1):
        raise HistoryError(f"version {n} is listed, but its files are not here: this folder was unpacked from "
                           f"version {rec['packed']}. Unpack version {n}'s own zip into another folder")
    return version


def _saved(project_dir: str, version: dict, rel: str) -> bytes:
    """The saved copy of one source file of a version."""
    path = _folder(project_dir, FILES, version["inputs"][rel])
    if not os.path.isfile(path) or _sha(path) != version["inputs"][rel]:
        raise HistoryError(f"version {version['n']}: the saved copy of {rel} is missing or damaged")
    with open(path, "rb") as fh:
        return fh.read()


def _unpack(project_dir: str, version: dict, out: str) -> str:
    """Write a version's source into the folder `out`. Returns the path of its project file."""
    for rel in version["inputs"]:
        dst = os.path.join(out, *rel.split("/"))
        if not inside_dir(dst, out):
            raise HistoryError(f"version {version['n']} names {rel!r}, outside the project folder")
        data = _saved(project_dir, version, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as fh:
            fh.write(data)
    return os.path.join(out, *version["project_file"].split("/"))


def _copy_out(project_dir: str, rec: dict, n: int, out: str) -> str:
    """Version n's source plus the record up to it, so a rebuild prints the same sheet versions."""
    path = _unpack(project_dir, _version(rec, n), out)
    _store(out, {**rec, "versions": rec["versions"][:n], "notes": [], "models": []}, Project.load(path).meta["title"])
    return path


def _copy_versions(project_dir: str, versions: list[dict], out: str) -> None:
    """The saved files behind these versions, so the copy is a history that can go on by itself.
    A file lost from an older version does not stop this one coming back; `check` names it."""
    os.makedirs(_folder(out, FILES), exist_ok=True)
    for sha in {sha for v in versions for sha in v["inputs"].values()}:
        if os.path.isfile(_folder(project_dir, FILES, sha)):
            shutil.copyfile(_folder(project_dir, FILES, sha), _folder(out, FILES, sha))
    for v in versions:
        if os.path.isdir(_folder(project_dir, f"v{v['n']}")):
            shutil.copytree(_folder(project_dir, f"v{v['n']}"), _folder(out, f"v{v['n']}"))


def _proves_redraw(project_dir: str, rec: dict, n: int, want: dict) -> None:
    """Rebuild version n from its saved copy and compare every PDF. A sheet that reads a
    file the copy does not hold fails here, while the original is still at hand."""
    from .build import build_set
    tmp = tempfile.mkdtemp(prefix="permitkit-history-")
    try:
        try:
            got = build_set(_copy_out(project_dir, rec, n, tmp), os.path.join(tmp, "build"))["file_sha256"]
        except Exception as exc:  # any failure of a sheet script means the copy is not enough
            raise HistoryError(f"the saved copy does not draw: {type(exc).__name__}: {exc}. A sheet script may read "
                               "a file that is not in project.json; list it there (images, attach)") from None
        bad = sorted(f for f in want if got.get(f) != want[f])
        if bad:
            raise HistoryError(f"the saved copy draws {', '.join(bad)} differently from the build. Build again; if it "
                               "repeats, a sheet script reads something outside project.json, such as the date, or "
                               "the build ran with pypdf and this command without it")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def save(project_path: str, summary: str, notes=(), build: str | None = None, date: str | None = None) -> dict:
    """Save the current build as the next version. notes: the numbers this version answers, or "all"."""
    project = _load_project(project_path)
    with _locked(project.dir):
        return _save(project, summary, notes, _build_dir(project, build), date)


def _save(project: Project, summary: str, notes, build_dir: str, date: str | None) -> dict:
    sc, rec = _fresh_build(project, build_dir), load(project.dir)
    diff = compare_build(project, current_sheets(project, _records(sc)))
    n, set_file = diff["next"], _set_file(sc)
    _refuse_save(project, rec, diff, sc, set_file)
    done = _answered(rec, notes, "plans")
    title_block = _describe_changes(project.dir, rec, diff, sc)

    if not rec["versions"]:
        _store(project.dir, rec, project.meta["title"])     # so files/ without a record always means it was lost
    inputs = input_files(project)
    os.makedirs(_folder(project.dir, FILES), exist_ok=True)
    for rel, sha in inputs.items():
        dst = _folder(project.dir, FILES, sha)
        if not os.path.isfile(dst) or _sha(dst) != sha:
            shutil.copyfile(os.path.join(project.dir, *rel.split("/")), dst)
    keep = _folder(project.dir, f"v{n}")
    half = keep + ".tmp"
    shutil.rmtree(half, ignore_errors=True)       # left by a save that never finished
    os.makedirs(half)
    for f in (set_file, "build.json"):
        shutil.copyfile(os.path.join(build_dir, f), os.path.join(half, f))

    version = {"n": n, "date": date or datetime.date.today().isoformat(), "summary": " ".join(summary.split()),
               "kit": __version__, "set": f"v{n}/{set_file}", "set_sha256": sc["file_sha256"][set_file],
               "build_sha256": _sha(os.path.join(half, "build.json")),
               "project_file": os.path.basename(project.path), "inputs": inputs, "sheets": diff["sheets"],
               "changed": diff["changed"], "carried": diff["carried"], "renumbered": diff["renumbered"],
               "removed": diff["removed"], "title_block": title_block}
    rec["versions"].append(version)
    try:
        _proves_redraw(project.dir, rec, n, sc["file_sha256"])
    except HistoryError:
        shutil.rmtree(half, ignore_errors=True)
        raise
    ids = {s["id"]: s["uid"] for s in diff["sheets"]}
    for note in rec["notes"]:
        note["sheets"] = [ids.get(s, s) for s in note["sheets"]]
        if note["n"] in done:
            note["version"] = n
    os.replace(half, keep)
    _store(project.dir, rec, project.meta["title"])
    return {"version": n, "set": f"{DIR}/{version['set']}", **_report(rec, version), "open_notes": _open(rec),
            "warning": diff["warning"], "changes": f"{DIR}/{CHANGES}"}


def _refuse_save(project: Project, rec: dict, diff: dict, sc: dict, set_file: str) -> None:
    lost = [s["source"] for s in diff["sheets"] if s["drawing_sha256"] == MISSING]
    if lost:
        raise HistoryError(f"{', '.join(lost)} is listed in project.json but is not in the project folder")
    if {r["id"]: r["version"] for r in sc["sheets"]} != {r["id"]: diff["versions"][r["id"]] for r in sc["sheets"]}:
        raise HistoryError("the sheet versions printed in this build are out of date. Build again first")
    if os.path.exists(_folder(project.dir, f"v{diff['next']}")):
        raise HistoryError(f"{DIR}/v{diff['next']} already exists and the record does not know it. "
                           "Look at what it holds and move it to another name first")
    if not rec["versions"]:
        return
    last = rec["versions"][-1]
    named = [[(s["id"], s["title"]) for s in rows] for rows in (last["sheets"], diff["sheets"])]
    if last["set_sha256"] == sc["file_sha256"][set_file] and not diff["changed"] and named[0] == named[1]:
        raise HistoryError(f"nothing changed since version {last['n']}")


def _describe_changes(project_dir: str, rec: dict, diff: dict, sc: dict) -> list[str]:
    """Add the words that came and went to each changed sheet. Returns the shared title-block fields that changed."""
    if not rec["versions"]:
        return []
    before = _read_json(_folder(project_dir, f"v{len(rec['versions'])}", "build.json"))
    old_words, now_words = _records(before), _records(sc)
    for c in diff["changed"]:
        if c["how"] == "changed" and c["was"] in old_words and c["id"] in now_words:
            c.update(_word_changes(sheet_words(old_words[c["was"]]), sheet_words(now_words[c["id"]])))
    was, now = _shared(before), _shared(sc)
    return [f for f in SHARED_FIELDS if was[f] != now[f]]


def _answered(rec: dict, notes, about: str) -> set:
    """The numbers in `notes` ("all" for every open one), refusing any that is not an open note about that."""
    waiting = [x["n"] for x in rec["notes"] if x["about"] == about and _is_open(x)]
    if notes == "all":
        return set(waiting)
    bad = [k for k in notes if k not in waiting]
    if bad:
        raise HistoryError(f"note {', '.join(map(str, bad))} is not an open note about the {about}; open: "
                           f"{', '.join(map(str, waiting)) or 'none'}")
    return set(notes)


def _numbers(version: dict) -> dict:
    """{uid: sheet number} in one version, removed sheets included."""
    return {s["uid"]: s["id"] for s in version["removed"] + version["sheets"]}


def _mismatches(rec: dict, version: dict) -> tuple[list, list]:
    """(note number, sheet) for a note whose sheet did not change, and the changed sheets no note names."""
    notes = [x for x in rec["notes"] if x["version"] == version["n"]]
    num = _numbers(version)
    moved = {c["uid"] for c in version["changed"]} | {r["uid"] for r in version["removed"]}
    if version["title_block"]:
        moved.add(TITLE_BLOCK)
    named = {s for x in notes for s in x["sheets"]}
    untouched = [(x["n"], num.get(s, s)) for x in notes for s in x["sheets"] if s not in moved]
    unasked = [num[c["uid"]] for c in version["changed"] if c["uid"] not in named] if version["n"] > 1 else []
    return untouched, unasked


def _report(rec: dict, version: dict) -> dict:
    num = _numbers(version)
    untouched, unasked = _mismatches(rec, version)
    return {"changed": [c["id"] for c in version["changed"] if c["how"] == "changed"],
            "new": [c["id"] for c in version["changed"] if c["how"] == "new"],
            "back": [c["id"] for c in version["changed"] if c["how"] == "back"],
            "removed": [r["id"] for r in version["removed"]], "carried": [num[u] for u in version["carried"]],
            "renumbered": [f"{r['from']} is now {r['to']}" for r in version["renumbered"]],
            "title_block": [SHARED_FIELDS[f] for f in version["title_block"]],
            "note_but_no_change": [f"note {n} names {s}, which did not change" for n, s in untouched],
            "change_but_no_note": unasked}


# ------------------------------------------------------------------ notes and 3D models


def _is_open(note: dict) -> bool:
    return not (note["version"] or note["model"] or note["closed"])


def _open(rec: dict) -> list[dict]:
    return [{"n": x["n"], "about": x["about"], "text": x["text"]} for x in rec["notes"] if _is_open(x)]


def _model(rec: dict, n: int) -> dict:
    if not 1 <= n <= len(rec["models"]):
        raise HistoryError(f"there is no 3D {n}; recorded: {len(rec['models']) or 'none'}")
    return rec["models"][n - 1]


def _note_sheets(project: Project, rec: dict, names) -> list[str]:
    """Sheet numbers as uids. A number the last version does not have must be a sheet in
    project.json now; it takes its uid when the version that first draws it is saved."""
    known = {s["id"]: s["uid"] for s in rec["versions"][-1]["sheets"]} if rec["versions"] else {}
    listed = {s["id"] for s in project.sheets}
    bad = [s for s in names if s not in known and s not in listed and s != TITLE_BLOCK]
    if bad:
        raise HistoryError(f"no sheet {', '.join(bad)} in this set. For a sheet that does not exist yet, leave "
                           f"--sheets out and add it later with --id; for the title block use {TITLE_BLOCK}")
    return [known.get(s, s) for s in names]


def _named_sheets(project: Project, rec: dict, uids: list[str]) -> dict:
    """The sheets a note is on, with titles, and a warning where project.json now gives that number to another."""
    if not rec["versions"]:
        return {}
    was, now = {s["uid"]: s for s in rec["versions"][-1]["sheets"]}, {s["id"]: s["title"] for s in project.sheets}
    on = [was[u] for u in uids if u in was]
    moved = [f"{s['id']} is {s['title']} in version {len(rec['versions'])} and {now[s['id']]} in project.json now. The "
             f"note is on {s['title']}" for s in on if now.get(s["id"], s["title"]) != s["title"]]
    return {"sheets": [f"{s['id']} {s['title']}" for s in on],
            **({"warning": ". ".join(moved) + ". For the other one, save the version, then add its number with --id"}
               if moved else {})}


def note(project_path: str, text: str | None = None, by: str | None = None, sheets=None, about: str | None = None,
         seen_on: int | None = None, number: int | None = None, close: str | None = None,
         date: str | None = None) -> dict:
    """Add a note, or change note `number`."""
    project = Project.load(project_path)
    with _locked(project.dir):
        return _note(project, text, by, sheets, about, seen_on, number, close, date)


def _note(project, text, by, sheets, about, seen_on, number, close, date) -> dict:
    rec = load(project.dir)
    if number is None:
        if not (text or "").strip():
            raise HistoryError("a new note needs --text")
        row = {"n": len(rec["notes"]) + 1, "date": datetime.date.today().isoformat(), "by": "OWNER", "text": "",
               "about": "plans", "sheets": [], "seen_on": None, "version": None, "model": None, "closed": None}
        rec["notes"].append(row)
    elif 1 <= number <= len(rec["notes"]):
        row = rec["notes"][number - 1]
    else:
        raise HistoryError(f"there is no note {number}")
    if not _is_open(row) and (close is not None or about not in (None, row["about"])):
        raise HistoryError(f"note {row['n']} is already answered; add a new note instead")
    if close is not None and not close.strip():
        raise HistoryError("--close needs the reason")
    if seen_on is not None:
        _model(rec, seen_on)
    given = {"text": " ".join((text or "").split()) or None, "by": by, "about": about, "seen_on": seen_on, "date": date,
             "closed": close and " ".join(close.split()),
             "sheets": None if sheets is None else _note_sheets(project, rec, sheets)}
    row.update({k: v for k, v in given.items() if v is not None})
    _store(project.dir, rec, project.meta["title"])
    return {"note": row["n"], **_named_sheets(project, rec, row["sheets"]), "open_notes": _open(rec)}


def model(project_path: str, version: int | None = None, file: str | None = None, project_id: str | None = None,
          job: str | None = None, notes=(), date: str | None = None) -> dict:
    """Record a 3D model and the version it was built from. notes: the 3D-only notes it fixes."""
    project = Project.load(project_path)
    with _locked(project.dir):
        return _record_model(project, version, file, project_id, job, notes, date)


def _record_model(project, version, file, project_id, job, notes, date) -> dict:
    rec = load(project.dir)
    if not rec["versions"]:
        raise HistoryError("save the set as a version first, so the 3D has a version to belong to")
    v = _version(rec, len(rec["versions"]) if version is None else version)
    done = _answered(rec, notes, "3d")
    row = {"n": len(rec["models"]) + 1, "version": v["n"], "date": date or datetime.date.today().isoformat(),
           "set_sha256": v["set_sha256"], "project_id": project_id, "job": job}
    if file:
        if not os.path.isfile(file):
            raise HistoryError(f"no file {file}")
        row.update(file=os.path.basename(file), file_sha256=_sha(file))
        os.makedirs(_folder(project.dir, FILES), exist_ok=True)
        shutil.copyfile(file, _folder(project.dir, FILES, row["file_sha256"]))
    rec["models"].append(row)
    for x in rec["notes"]:
        if x["n"] in done:
            x["model"] = row["n"]
    _store(project.dir, rec, project.meta["title"])
    return {"model": row["n"], "built_from_version": v["n"], "since_then": _since(rec, v["n"]),
            "open_notes": _open(rec)}


# ------------------------------------------------------------------ questions


def _unchanged(old: dict, new: dict, sheet: dict) -> bool:
    """A sheet of version `new` draws what it drew in version `old`. A sheet changed and changed back is unchanged."""
    was = next((s for s in old["sheets"] if s["uid"] == sheet["uid"]), None)
    return bool(was) and (sheet["version"] <= old["n"] or
                          old["kit"] == new["kit"] and was["drawing_sha256"] == sheet["drawing_sha256"])


def _since(rec: dict, a: int) -> list[str]:
    """The sheets of the last version that are not as they were in version a, and those taken out since."""
    old, new = rec["versions"][a - 1], rec["versions"][-1]
    now = {s["uid"] for s in new["sheets"]}
    return [s["id"] for s in new["sheets"] if not _unchanged(old, new, s)] + \
           [f"{s['id']} (removed)" for s in old["sheets"] if s["uid"] not in now]


def _unsaved(project_path: str, build: str | None) -> dict:
    """How the build differs from the last version, or why nobody can say."""
    try:
        project = _load_project(project_path)
    except ProjectError:
        return {"build": "project.json has errors. Run `python3 -m permitkit validate project.json`"}
    try:
        sc = _fresh_build(project, _build_dir(project, build))
    except HistoryError as exc:
        return {"build": str(exc)}
    diff = compare_build(project, current_sheets(project, _records(sc)))
    return {"next_version": diff["next"], "changed": [c["id"] for c in diff["changed"]],
            "removed": [r["id"] for r in diff["removed"]],
            "renumbered": [f"{r['from']} is now {r['to']}" for r in diff["renumbered"]],
            **({"warning": diff["warning"]} if diff["warning"] else {})}


def status(project_path: str, build: str | None = None) -> dict:
    """Where the set stands. The notes show even while project.json has errors."""
    rec = load(os.path.dirname(os.path.abspath(project_path)))
    out = {"last_version": len(rec["versions"]), "since_last_version": _unsaved(project_path, build),
           "open_notes": _open(rec), "latest_3d": None}
    if rec["versions"]:
        out["set"] = f"{DIR}/{rec['versions'][-1]['set']}"
    if rec["models"]:
        m = rec["models"][-1]
        out["latest_3d"] = {"model": m["n"], "built_from_version": m["version"],
                            "sheets_changed_since": _since(rec, m["version"])}
    return out


def after_build(project_path: str, sidecar: dict) -> dict:
    """The line `permitkit build` prints: what this build changes against the last version."""
    project = Project.load(project_path)
    diff = compare_build(project, current_sheets(project, _records(sidecar)))
    last = diff["next"] - 1
    if not last:
        return {"last_version": 0, "next": "Save version 1 when the owner has seen this set: "
                                           "`python3 -m permitkit history save project.json --summary \"...\"`"}
    return {"last_version": last, "changed_since": [c["id"] for c in diff["changed"]],
            "removed_since": [r["id"] for r in diff["removed"]],
            **({"warning": diff["warning"]} if diff["warning"] else {})}


def compare(project_path: str, a: int, b: int | None = None) -> dict:
    """What changed between two saved versions, sheet by sheet, with the notes that asked for it."""
    project = Project.load(project_path)
    rec = load(project.dir)
    old, new = _held(rec, a), _held(rec, b or len(rec["versions"]))
    if old["n"] >= new["n"]:
        raise HistoryError("give the older version first")
    a, b = old["n"], new["n"]
    words = [_records(_read_json(_folder(project.dir, f"v{n}", "build.json"))) for n in (a, b)]
    was, rows, same, renumbered = {s["uid"]: s for s in old["sheets"]}, [], [], []
    for s in new["sheets"]:
        o = was.get(s["uid"])
        if o and o["id"] != s["id"]:
            renumbered.append(f"{o['id']} is now {s['id']}")
        if _unchanged(old, new, s):
            if o["id"] == s["id"]:
                same.append(s["id"])
            continue
        row = {"sheet": s["id"], "title": s["title"], "how": "changed" if o else "new",
               "changed_in": [v["n"] for v in rec["versions"][a:b] if s["uid"] in {c["uid"] for c in v["changed"]}]}
        if o and o["id"] != s["id"]:
            row["was"] = o["id"]
        if o and o["id"] in words[0] and s["id"] in words[1]:
            row.update(_word_changes(sheet_words(words[0][o["id"]]), sheet_words(words[1][s["id"]])))
        rows.append(row)
    now = {s["uid"] for s in new["sheets"]}
    return {"from": a, "to": b, "sheets": rows,
            "removed": [s["id"] for s in old["sheets"] if s["uid"] not in now],
            "renumbered": renumbered, "same": same,
            "notes": [{k: x[k] for k in ("n", "by", "text")} for x in rec["notes"]
                      if x["version"] and a < x["version"] <= b]}


def restore(project_path: str, n: int, out: str | None = None) -> dict:
    """Copy version n's source and set into a new folder inside the project folder."""
    project = Project.load(project_path)
    rec = load(project.dir)
    version = _held(rec, n)
    if n == rec.get("packed"):
        raise HistoryError(f"this folder was unpacked from version {n}, which came without its PDF. Unpack its zip again "
                           "into another folder, and take the PDF from the CrossBeam project")
    out = os.path.abspath(out or os.path.join(project.dir, f"restored-v{n}"))
    if not inside_dir(out, project.dir):
        raise HistoryError(f"--out {out} is outside the project folder")
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        raise HistoryError(f"{out} already has files; restore never overwrites. Give another --out")
    src = _folder(project.dir, *version["set"].split("/"))
    if not os.path.isfile(src) or _sha(src) != version["set_sha256"]:
        raise HistoryError(f"the saved set of version {n} is missing or damaged; run `history check`")
    os.makedirs(out, exist_ok=True)
    path = _copy_out(project.dir, rec, n, out)
    _copy_versions(project.dir, rec["versions"][:n], out)
    shutil.copyfile(src, os.path.join(out, os.path.basename(src)))
    return {"version": n, "out": out, "project": path, "set": os.path.join(out, os.path.basename(src)),
            "source": sorted(version["inputs"]),
            "drawn_with_kit": version["kit"], "same_kit": version["kit"] == __version__}


def check(project_path: str) -> dict:
    """Every saved file still has the hash it was saved with."""
    folder = os.path.dirname(os.path.abspath(project_path))
    rec, bad = load(folder), []
    packed = rec.get("packed", 0)       # the versions before it are not here, and it came without its PDF

    def same(rel, sha, what):
        path = _folder(folder, *rel.split("/"))
        if not os.path.isfile(path) or _sha(path) != sha:
            bad.append(f"{what}: {DIR}/{rel} is missing or changed")
    for v in rec["versions"][max(packed - 1, 0):]:
        if v["n"] != packed:
            same(v["set"], v["set_sha256"], f"version {v['n']}")
        same(f"v{v['n']}/build.json", v["build_sha256"], f"version {v['n']}")
        for rel, sha in v["inputs"].items():
            same(f"{FILES}/{sha}", sha, f"version {v['n']}, {rel}")
    for m in rec["models"]:
        if m.get("file_sha256"):
            same(f"{FILES}/{m['file_sha256']}", m["file_sha256"], f"3D {m['n']}")
    return {"ok": not bad, "versions": len(rec["versions"]), "models": len(rec["models"]), "problems": bad}


# ------------------------------------------------------------------ CHANGES.md


def _cell(text) -> str:
    return str(text).replace("\\", "\\\\").replace("|", "\\|")


def _join(items) -> str:
    items = list(items)
    return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else "".join(items)


def _quoted(words: list) -> str:
    more = f" and {len(words) - SHOW_WORDS} more" if len(words) > SHOW_WORDS else ""
    return "; ".join(f"\"{w}\"" for w in words[:SHOW_WORDS]) + more


def _sheet_line(c: dict) -> str:
    name = f"**{c['id']}** {c['title']}"
    if c["how"] == "new":
        return f"- {name}: new sheet"
    if c["how"] == "back":
        return f"- {name}: back in the set"
    said, added, removed = [], c.get("added") or [], c.get("removed") or []
    if len(added) == len(removed) == 1:
        said.append(f"\"{removed[0]}\" is now \"{added[0]}\"")
        added = removed = []
    if added:
        said.append(f"now says {_quoted(added)}")
    if removed:
        said.append(f"no longer says {_quoted(removed)}")
    if c["lines"]:
        said.append("the drawing itself changed" if not said else "the drawing changed too")
    return f"- {name}: " + (". ".join(s[0].upper() + s[1:] for s in said) or "Text, an image or the key plan changed place or size")


def _version_md(rec: dict, v: dict) -> list[str]:
    num = _numbers(v)
    out = [f"### Version {v['n']}, {v['date']}", "", v["summary"], ""]
    asked = [x for x in rec["notes"] if x["version"] == v["n"]]
    if asked:
        out += ["Asked for:", ""] + [f"- {x['text']} ({x['by']}, note {x['n']})" for x in asked] + [""]
    if v["n"] == 1:
        out += ["First saved version: " + _join(s["id"] for s in v["sheets"]) + "."]
    else:
        lines = [_sheet_line(c) for c in v["changed"]]
        lines += [f"- **{r['id']}** {r['title']}: taken out" for r in v["removed"]]
        lines += [f"- {r['from']} is now numbered {r['to']}" for r in v["renumbered"]]
        if v["title_block"]:
            lines.append("- Title block on every sheet: " + _join(SHARED_FIELDS[f] for f in v["title_block"]))
        out += ["What changed:", ""] + (lines or ["- Nothing on the sheets"])
        if v["carried"]:
            out += ["", "Same as before: " + _join(num[u] for u in v["carried"]) + "."]
    untouched, unasked = _mismatches(rec, v)
    look = [f"- Note {n} names {'the title block' if s == TITLE_BLOCK else s}, which did not change." for n, s in untouched]
    look += [f"- {s} changed, and no note asked for it." for s in unasked]
    if look:
        out += ["", "Worth a look:", ""] + look
    built = [m["n"] for m in rec["models"] if m["version"] == v["n"]]
    if built:
        out += ["", "3D built from it: " + _join(str(n) for n in built) + "."]
    return out + [""]


def _note_state(rec: dict, x: dict) -> str:
    if x["closed"]:
        return f"closed: {x['closed']}"
    if x["model"]:
        return f"fixed in 3D {x['model']}"
    if not x["version"]:
        return "open"
    built = next((m["n"] for m in rec["models"] if m["version"] >= x["version"]), None)
    waits = "" if built or x["seen_on"] is None else ", not in a 3D yet"
    return f"in version {x['version']}" + (f" and 3D {built}" if built else waits)


def changes_md(rec: dict, title: str) -> str:
    """The whole history in plain words, for the owner."""
    versions, out = rec["versions"], [f"# {title}: what changed", "",
                                      "Written by the drawing kit. Do not edit it by hand.", ""]
    if versions:
        last = versions[-1]
        out += [f"- **Current set:** version {last['n']}, {last['date']} (`{DIR}/{last['set']}`)"]
        if rec["models"]:
            m = rec["models"][-1]
            since = _since(rec, m["version"])
            out.append(f"- **3D:** number {m['n']}, built from version {m['version']}. " +
                       (f"Since then {_join(since)} changed, so it is behind the plans." if since
                        else "It matches the current plans."))
    out += [f"- **Open notes:** {len(_open(rec)) or 'none'}", ""]
    if versions:
        out += ["## Versions", ""]
        for v in reversed(versions):
            out += _version_md(rec, v)
        out += ["## Sheets", "", "| Sheet | Title | Last changed in |", "|---|---|---|"]
        out += [f"| {s['id']} | {_cell(s['title'])} | version {s['version']} |" for s in versions[-1]["sheets"]] + [""]
    if rec["notes"]:
        num = {s["uid"]: s["id"] for v in versions for s in v["sheets"]}
        out += ["## Notes", "", "| # | From | Note | Sheets | Where it stands |", "|---|---|---|---|---|"]
        for x in rec["notes"]:
            sheets = _join("title block" if s == TITLE_BLOCK else num.get(s, s) for s in x["sheets"])
            about = " (3D only)" if x["about"] == "3d" else ""
            out.append(f"| {x['n']} | {_cell(x['by'])} | {_cell(x['text'])}{about} | {sheets} | "
                       f"{_cell(_note_state(rec, x))} |")
        out.append("")
    return "\n".join(out)
