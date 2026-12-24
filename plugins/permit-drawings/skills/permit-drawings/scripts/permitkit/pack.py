"""One file that holds what the last saved version is drawn from, so any later session can go on from it.

  python3 -m permitkit history pack project.json [--out FILE.zip]
  python3 -m permitkit history unpack FILE.zip --out DIR

The zip holds the version's source (project.json, sheet scripts, attached PDFs, the images its
sheets print), the record with every note, and the version's build.json. It does not hold the set
PDF, a 3D, or the files of earlier versions. A photo no sheet prints is left out, and one that is
printed goes in as the kit prints it, with no place, camera or date in it (raster.clean). From the
sheet script folders only scripts, tables, text and fonts go in. An attached PDF goes in as it is.

pack draws the set from its own zip, out of reach of the project folder, before it writes it.
unpack runs nothing: the sheets are Python, so read them before you build.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib

from . import __version__, history
from .history import DIR, FILES, RECORD, HistoryError
from .model import Project, ProjectError, inside_dir
from .raster import JPEG_SIG, PNG_SIG, clean

#: What a sheet script folder may hand on. Anything else there can carry a place, a name or a whole other set.
SOURCE_TYPES = (".py", ".json", ".csv", ".tsv", ".txt", ".md", ".yaml", ".yml", ".toml", ".ttf", ".otf")
MAX_BYTES, MAX_FILES = 200_000_000, 2000    # what unpack will write, so a bad zip cannot fill the disk
NOT_OURS = "this is not a zip that `permitkit history pack` wrote"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dumps(value) -> bytes:
    return (json.dumps(value, indent=1, ensure_ascii=False) + "\n").encode()


def _source(project_dir: str, version: dict) -> tuple[dict, dict, list[str]]:
    """{path: bytes} of the version's source as it is packed, its build.json, and the files left out."""
    files, left_out, cleaned = {}, [], {}
    with open(history._folder(project_dir, f"v{version['n']}", "build.json"), "rb") as fh:
        build = json.load(fh)
    images = [im for sheet in build["sheets"] for im in sheet["images"]]
    printed = {im["sha256"] for im in images}
    project = json.loads(history._saved(project_dir, version, version["project_file"]))
    attached = {_rel(e["attach"]) for e in project["sheets"] if e.get("attach")}
    for rel, sha in version["inputs"].items():
        data = history._saved(project_dir, version, rel)
        if sha in printed and data.startswith((JPEG_SIG, PNG_SIG)):
            data = clean(data, rel, turn=True)
            cleaned[sha] = _sha(data)
        elif rel not in attached and not rel.lower().endswith(SOURCE_TYPES):
            left_out.append(rel)
            continue
        files[rel] = data
    if left_out:
        files[version["project_file"]] = _without_images(files[version["project_file"]], left_out)
    for im in images:                                       # build.json names each image by its file
        im["sha256"] = cleaned.get(im["sha256"], im["sha256"])
    # It says nothing about the files left out, or about the folder it was built in.
    build["inputs_sha256"] = {rel: _sha(data) for rel, data in files.items() if rel != version["project_file"]}
    for key in ("paths", "model_issues", "sidecar_core_sha256", "determinism"):
        build.pop(key, None)
    return files, build, left_out


def _rel(path: str) -> str:
    return os.path.normpath(path).replace(os.sep, "/")


def _without_images(project_file: bytes, left_out: list[str]) -> bytes:
    """project.json without the entries of the images that are not in the zip: it does not load with a file missing."""
    data = json.loads(project_file)
    gone = {im["id"] for im in data.get("images", []) if _rel(im["path"]) in left_out}
    if not gone:
        return project_file
    data["images"] = [im for im in data["images"] if im["id"] not in gone]
    for finish in data.get("finishes", []):
        if finish.get("image") in gone:
            del finish["image"]
    return _dumps(data)


def _record(rec: dict, version: dict, files: dict, build: bytes) -> dict:
    """The record as the zip carries it: this version's hashes are of the packed files, no 3D file comes along,
    and an earlier version does not name files that are not here."""
    packed = {**version, "inputs": {rel: _sha(data) for rel, data in files.items()}, "build_sha256": _sha(build)}
    return {**rec, "packed": version["n"], "versions": [*({**v, "inputs": {}} for v in rec["versions"][:-1]), packed],
            "models": [{k: v for k, v in m.items() if k not in ("file", "file_sha256")} for m in rec["models"]]}


def _zip(files: dict) -> bytes:
    """The same files always make the same zip."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(files):
            info = zipfile.ZipInfo(rel, (1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            z.writestr(info, files[rel], zipfile.ZIP_DEFLATED)
    return out.getvalue()


def _zip_path(project_dir: str, out: str) -> str:
    """Where the zip goes. It replaces an earlier pack, never another file."""
    out = os.path.abspath(out)
    if not out.lower().endswith(".zip"):
        raise HistoryError(f"--out {out} does not end in .zip")
    if not os.path.isdir(os.path.dirname(out)):
        raise HistoryError(f"no folder {os.path.dirname(out)}")
    if inside_dir(out, history._folder(project_dir)):
        raise HistoryError(f"--out {out} is inside history/, which holds only what the kit saves")
    if os.path.lexists(out):
        try:
            with zipfile.ZipFile(out) as z:
                z.getinfo(f"{DIR}/{RECORD}")
        except (OSError, KeyError, zipfile.BadZipFile):
            raise HistoryError(f"{out} exists and is not a drawing source zip. Give another --out") from None
    return out


def pack(project_path: str, out: str | None = None) -> dict:
    """Write the last saved version's source to one zip."""
    project_dir = os.path.dirname(os.path.abspath(project_path))
    rec = history.load(project_dir)
    if not rec["versions"]:
        raise HistoryError("save the set as a version first")
    version = rec["versions"][-1]
    n, same_kit = version["n"], version["kit"] == __version__
    # The name carries the kit version, so whoever stores the zip can say it without opening it.
    out = _zip_path(project_dir, out or os.path.join(project_dir, f"drawing-source-v{n}-kit-{version['kit']}.zip"))
    source, build, left_out = _source(project_dir, version)
    record = _dumps(build)
    data = _zip({**source, f"{DIR}/{RECORD}": _dumps(_record(rec, version, source, record)), f"{DIR}/v{n}/build.json": record})
    _proves_redraw(data, build["file_sha256"] if same_kit else {}, left_out, project_dir)
    tmp = f"{out}.{os.getpid()}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, out)
    attached = sorted(rel for rel in source if rel.lower().endswith(".pdf"))
    return {"version": n, "file": out, "bytes": len(data), "sha256": _sha(data), "drawn_with_kit": version["kit"],
            "source": sorted(source), "left_out": left_out, "same_set_checked": same_kit,
            **({} if same_kit else {"warning": f"version {n} was drawn with kit {version['kit']} and this is kit {__version__}: "
                                               "the zip draws, but its PDFs could not be compared with the saved ones"}),
            **({"attached_as_is": attached} if attached else {}),
            "holds": "the sheet source, and every note in the owner's words. Send it only to people who may change the set"}


#: Draws a set in a process of its own that cannot open a file of the folder it was packed from.
_DRAW = """
import json, os, sys
project, out, kept_out = sys.argv[1:]
from permitkit.build import build_set
import permitkit
own = [os.path.realpath(p) for p in (os.path.dirname(permitkit.__file__), sys.prefix, sys.base_prefix)]
under = lambda path, folder: path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)
def watch(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = os.path.realpath(os.fsdecode(args[0]))
        if under(path, kept_out) and not any(under(path, folder) for folder in own):
            raise PermissionError(f"a sheet script opens {path}, which is not in the zip")
sys.addaudithook(watch)
try:
    result = {"files": build_set(project, out)["file_sha256"]}
except BaseException as exc:
    result = {"why": f"{type(exc).__name__}: {exc}"}
with open(os.path.join(os.path.dirname(out), "result.json"), "w") as fh:
    json.dump(result, fh)
"""


def _proves_redraw(data: bytes, want: dict, left_out: list[str], project_dir: str) -> None:
    """The zip alone draws the set. want: the hash of each PDF, or none when another kit drew the version."""
    tmp = tempfile.mkdtemp(prefix="permitkit-pack-")
    try:
        work = os.path.join(tmp, "set")
        os.makedirs(work)
        path = _write_out(data, work)[0]
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": os.pathsep.join(
            os.path.abspath(p or ".") for p in [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), *sys.path])}
        ran = subprocess.run([sys.executable, "-c", _DRAW, path, os.path.join(tmp, "build"), os.path.realpath(project_dir)],
                             cwd=tmp, env=env, capture_output=True, text=True)
        try:
            with open(os.path.join(tmp, "result.json")) as fh:
                result = json.load(fh)
        except (OSError, ValueError):       # a script can end the process
            result = {"why": f"the build stopped (exit {ran.returncode}) {ran.stderr.strip()[-300:]}"}
        why, got = result.get("why"), result.get("files", {})
        bad = [] if why else sorted(f for f in want if got.get(f) != want[f])
        if bad:
            why = f"{', '.join(bad)} comes out different"
        if why:
            raise HistoryError(f"the set does not draw from the zip: {why}. Nothing was written. A sheet script may only "
                               "read files that are packed, by a path from its own file" + (
                f". Left out: {', '.join(left_out)}. A script that needs one without printing it needs its numbers in "
                "project.json or a table instead" if left_out else ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _read(data: bytes) -> dict:
    """{name: bytes} of the zip. It counts what comes out, never the sizes the zip states about itself."""
    files, room = {}, MAX_BYTES // 2        # the source is written twice: to work on, and in history/files
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        if len(infos) > MAX_FILES:
            raise HistoryError("the zip is too large to be a drawing source")
        for info in infos:
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or info.filename in files:
                raise HistoryError(NOT_OURS)
            with z.open(info) as fh:
                body = fh.read(room + 1)
            room -= len(body)
            if room < 0:
                raise HistoryError("the zip is too large to be a drawing source")
            files[info.filename] = body
    return files


def _write_out(data: bytes, out: str) -> tuple[str, dict]:
    """Write a packed version into the empty folder `out`. Returns its project file and record. Runs nothing."""
    try:
        files = _read(data)
        rec = json.loads(files.pop(f"{DIR}/{RECORD}"))
        version = rec["versions"][rec["packed"] - 1]
        want = {**version["inputs"], f"{DIR}/v{version['n']}/build.json": version["build_sha256"]}
        project_file = version["project_file"]
        if rec.get("schema") != history.SCHEMA:
            raise HistoryError("a newer kit wrote this zip. Update the kit first")
        if {rel: _sha(body) for rel, body in files.items()} != want or project_file not in files:
            raise HistoryError("the zip is damaged or was changed after it was packed: its files are not the ones its record names")
        for rel in files:
            if not inside_dir(os.path.join(out, *rel.split("/")), out):
                raise HistoryError(f"the zip names {rel!r}, outside the folder")
        for rel, body in files.items():
            paths = [os.path.join(out, *rel.split("/"))]
            if rel in version["inputs"]:
                paths.append(history._folder(out, FILES, want[rel]))
            for path in paths:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as fh:
                    fh.write(body)
        path = os.path.join(out, *project_file.split("/"))
        history._store(out, rec, Project.load(path).meta["title"])
        history._open(rec)
    except ProjectError:
        raise
    # What a file that is no zip, a damaged or locked one, or a record of another shape can raise.
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, LookupError, TypeError, ValueError, AttributeError,
            FileExistsError, IsADirectoryError, NotADirectoryError) as exc:
        raise HistoryError(f"{NOT_OURS} ({type(exc).__name__}: {exc})") from None
    return path, rec


def unpack(file: str, out: str) -> dict:
    """Write a packed version into a new folder, with a history that goes on from it."""
    out = os.path.abspath(out)
    if os.path.lexists(out) and (not os.path.isdir(out) or os.listdir(out)):
        raise HistoryError(f"{out} already has files; unpack never overwrites. Give another --out")
    if not os.path.isfile(file):
        raise HistoryError(f"no file {file}")
    if os.path.getsize(file) > MAX_BYTES:
        raise HistoryError("the zip is too large to be a drawing source")
    with open(file, "rb") as fh:
        data = fh.read()
    os.makedirs(out, exist_ok=True)
    # Written to a folder inside it first, so a zip that is refused halfway leaves nothing behind.
    tmp = tempfile.mkdtemp(prefix=".permitkit-unpack-", dir=out)
    try:
        path, rec = _write_out(data, tmp)
        for name in os.listdir(tmp):
            os.replace(os.path.join(tmp, name), os.path.join(out, name))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    version = rec["versions"][-1]
    return {"version": version["n"], "project": os.path.join(out, os.path.relpath(path, tmp)),
            "drawn_with_kit": version["kit"], "same_kit": version["kit"] == __version__,
            "source": sorted(version["inputs"]), "open_notes": history._open(rec),
            "next": "Nothing was run. The sheets are Python: read them before you build, and build only a set from "
                    "someone you trust"}
