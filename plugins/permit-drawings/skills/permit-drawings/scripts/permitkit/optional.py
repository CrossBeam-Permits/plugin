"""Optional kit modules: energy, structural, 3D and patch.

The CrossBeam plugin and the connector's copy of the skill include every
module; an older folder copy can lack one. `modules.json` beside this file
lists each module's files; the MCP server's bundler reads the same file. A
project block that needs a missing module fails and names the copies that
include it.
"""
from __future__ import annotations

import functools
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(os.path.dirname(HERE))


class ModuleMissing(ImportError):
    """An optional module this work needs is not installed."""


@functools.lru_cache(maxsize=1)
def manifest() -> dict:
    with open(os.path.join(HERE, "modules.json"), encoding="utf-8") as fh:
        return json.load(fh)["modules"]


def missing_files(name: str) -> list[str]:
    return [f for f in manifest()[name]["files"] if not os.path.isfile(os.path.join(SKILL_ROOT, f))]


def installed(name: str) -> bool:
    return not missing_files(name)


def where_hint(name: str) -> str:
    return (f"The CrossBeam permit-drawings plugin and the CrossBeam connector's copy of the skill include the {name} "
            "module; this copy does not (references/00-connect.md section 3).")


def message(name: str, why: str = "") -> str:
    """What to tell the agent when the module is missing: what it is and which copies include it."""
    need = f" for {why}" if why else ""
    return f"The optional {name} module ({manifest()[name]['title']}) is not installed{need}. {where_hint(name)}"


def require(name: str, why: str = "") -> None:
    """Raise ModuleMissing, naming the copies that include the module, when it is not installed."""
    if not installed(name):
        raise ModuleMissing(message(name, why))


def _block(data: dict, path: str):
    """A project.json block by its manifest name: "energy", or "model3d.cameras" for a part of one."""
    for part in path.split("."):
        data = data.get(part) if isinstance(data, dict) else None
    return data


def for_blocks(data: dict) -> None:
    """Require every module whose project.json block is present and non-empty."""
    for name, m in manifest().items():
        present = [b for b in m["blocks"] if _block(data, b)]
        if present:
            require(name, "the " + " and ".join(present) + " block in project.json")


def report() -> dict:
    """What `permitkit modules` prints."""
    out = {}
    for name, m in manifest().items():
        miss = missing_files(name)
        out[name] = {"installed": not miss, "title": m["title"], "when": m["when"], "reference": m["reference"]}
        if miss:
            out[name]["where"] = where_hint(name)
    return out
