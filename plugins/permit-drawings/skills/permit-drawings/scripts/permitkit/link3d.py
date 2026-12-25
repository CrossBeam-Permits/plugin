"""Keep project.json and its CrossBeam 3D model in step (references/plans-and-3d.md).

One rule: a part has one id. A wall, slab or box is its `model3d` element id, a door or
window is its `openings` id, a room is its `rooms` id. A gable roof is two planes,
`<roof id>.w` and `.e` (or `.s` and `.n`). CrossBeam's model format allows no extra
fields, so the id is the whole link.

    export     project.json to the 3D
    read_back  a changed 3D into project.json, and what the plans moved along back into the 3D
    merge      new plans under a 3D that has changes of its own

The plans decide where a part is and how big it is. The 3D decides color, finish and furniture.
A 3D change becomes a change to named values, the 3D is made again from the changed plans, and
the two are compared. Whatever does not match, or needs a person, is listed.

Kit axes: inches, x east, y north, z up. 3D axes: feet, x east, y up, z south.
"""
from __future__ import annotations

import copy
import itertools
import math
import os
import re

from .model import _EXPR_KEY, Project, rule_refs
from .model3d import num, wall_openings

TOL = 1 / 32 / 12          # feet: two places are the same within 1/32 inch
STEP = 1 / 16              # inches: a size from the 3D is written to the nearest 1/16
MAX_VALUES = 4             # the most plan values one change may move
MAX_TRIES = 60000          # value sets to try for one change before it becomes a question
GABLE_T = 4.0              # inches: thickness of a gable end in the 3D; prints nowhere
KINDS = ("levels", "rooms", "walls", "openings", "slabs", "roofs", "boxes")
FOLLOWS = ("levels", "rooms")      # these name a place the parts make, so they hold nothing back
LOOK = ("design", "materials", "equipment")
OPENING = {"window": "window", "slider": "door", "overhead": "garage"}      # every other type is a door
#: What the plans decide about a part. Color and finish stay with the 3D.
PLAN_FIELDS = {
    "levels": ("y",), "rooms": ("polygon", "level", "name"), "walls": ("a", "b", "bottom", "top", "endTop", "thickness", "level"),
    "openings": ("wall", "kind", "sliding", "offset", "width", "sill", "height", "level"),
    "slabs": ("polygon", "y", "thickness", "level"), "roofs": ("points", "thickness", "level"),
    "boxes": ("center", "size", "level", "rotation", "outline"),
}
GUESS_QUESTION = "Is this how the house is, or something you want to build?"


class LinkError(ValueError):
    pass


# ------------------------------------------------------------------ plans to 3D


def _ft(x):
    return round(x / 12, 6) + 0.0


def _pt(x, y):
    return [_ft(x), _ft(-y)]


def export(project: Project) -> tuple[dict, list[dict]]:
    """The CrossBeam model for a project with a model3d block, and the elements it has no part for."""
    data = project.data
    parts = (data.get("model3d") or {}).get("elements")
    if not parts:
        raise LinkError("project.json has no model3d elements (references/plans-and-3d.md section 2)")
    out, left_out = {k: [] for k in KINDS if k != "levels"}, []
    levels = [{"id": x["id"], "name": x.get("name", x["id"]), "y": _ft(float(num(project, x["z"])))}
              for x in data.get("levels", []) if "z" in x] or [{"id": "main", "name": "Main", "y": 0}]

    def level(z):
        under = [x for x in levels if x["y"] <= _ft(z) + TOL]
        return max(under or levels[:1], key=lambda x: x["y"])["id"]

    def basis(used):
        """What the sizes of a part rest on: the set, a photo, or a guess. One guess among photos is a guess."""
        open_ = [project.values.get(key, v) for v in used for key in v.unverified_inputs]
        if not open_:
            return "printed"
        seen = all(project.sources.get(v.source, {}).get("kind") == "photo" for v in open_)
        return "photo" if seen else "guessed"

    def row(ident, element, z, used, **fields):
        return {"id": ident, "level": level(z), "source": "project.json " + element, "basis": basis(used), **fields}

    for e in parts:
        if e.get("action") == "demo":
            continue
        kind, i, used = e["kind"], e["id"], []

        def g(field, default=None):
            if e.get(field) is None and default is not None:
                return default
            v = num(project, e[field])
            used.append(v)
            return float(v)

        if kind == "wall":
            x0, y0, x1, y1, t, z, h = (g(f) for f in ("x0", "y0", "x1", "y1", "t", "z", "h"))
            length = math.hypot(x1 - x0, y1 - y0)
            if not length:
                raise LinkError(f"wall {i} has no length")
            u = ((x1 - x0) / length, (y1 - y0) / length)
            n = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0), "left": (-u[1], u[0]),
                 "right": (u[1], -u[0])}[e.get("body", "left")]
            cx, cy = n[0] * t / 2, n[1] * t / 2
            out["walls"].append(row(i, i, z, used, a=_pt(x0 + cx, y0 + cy), b=_pt(x1 + cx, y1 + cy),
                                    bottom=_ft(z), top=_ft(z + h), thickness=_ft(t)))
            for o in wall_openings(project, e):
                item = o["item"]
                if o["height"] is None:
                    raise LinkError(f"opening {item['id']} needs a height")
                seen = [o[f] for f in ("offset", "width", "height", "sill") if o[f] is not None]
                off, w, hh, sill = (0.0 if o[f] is None else float(o[f]) for f in ("offset", "width", "height", "sill"))
                typ = {"glass_door": "slider"}.get(item["type"], item["type"])
                out["openings"].append(row(item["id"], i, z, seen, wall=i, kind=OPENING.get(typ, "door"),
                                           **({"sliding": True} if typ == "slider" else {}),
                                           offset=_ft(off + w / 2), width=_ft(w), sill=_ft(z + sill), height=_ft(hh)))
        elif kind == "slab":
            x0, y0, x1, y1, z, t = (g(f) for f in ("x0", "y0", "x1", "y1", "z", "t"))
            out["slabs"].append(row(i, i, z, used, polygon=[_pt(x0, y0), _pt(x1, y0), _pt(x1, y1), _pt(x0, y1)],
                                    y=_ft(z), thickness=_ft(t), covered=False))
        elif kind == "box":
            x, y, z, w, d, h = (g(f) for f in "xyzwdh")
            out["boxes"].append(row(i, i, z, used, center=[_ft(x + w / 2), _ft(z + h / 2), _ft(-(y + d / 2))],
                                    size=[_ft(w), _ft(h), _ft(d)]))
        elif kind == "roof" and e.get("form", "gable") in ("gable", "flat"):
            _roof(e, g, lambda ident, z, **f: row(ident, i, z, used, **f), out)
        else:
            left_out.append({"id": i, "why": f"a {e['form']} roof has no 3D part yet" if kind == "roof"
                             else f"a {kind} has no 3D part yet"})
    # A slab under a roof is a floor.
    for s in out["slabs"]:
        cx, cz = (sum(p[k] for p in s["polygon"]) / 4 for k in (0, 1))
        s["covered"] = any(min(p[0] for p in r["points"]) <= cx <= max(p[0] for p in r["points"]) and
                           min(p[2] for p in r["points"]) <= cz <= max(p[2] for p in r["points"]) for r in out["roofs"])
    for r in data.get("rooms", []):
        if all(f in r for f in ("x0", "y0", "x1", "y1")):
            x0, y0, x1, y1 = (float(num(project, r[f])) for f in ("x0", "y0", "x1", "y1"))
            z = float(num(project, r["z"])) if "z" in r else 0.0
            out["rooms"].append({"id": r["id"], "level": level(z), "source": "project.json rooms",
                                 "name": r.get("name", r["id"]), "basis": "labeled",
                                 "polygon": [_pt(x0, y0), _pt(x1, y0), _pt(x1, y1), _pt(x0, y1)]})
    ids = [p["id"] for rows in out.values() for p in rows]
    twice = sorted({i for i in ids if ids.count(i) > 1})
    if twice:
        raise LinkError("one id names two parts: " + ", ".join(twice))
    return {"version": 1, "title": project.meta.get("title", "Project"), "levels": levels, **out, **_north(project)}, left_out


def _north(project) -> dict:
    """The 3D stands on its real lot only when it knows true north. An angle nobody gave is not guessed."""
    angle = project.true_north
    if angle is None or angle.status == "PLACEHOLDER":
        return {}
    turn = math.radians(float(angle))
    source = "project.json axes.true_north_deg" + (" (ASSUMED)" if angle.unverified else "")
    return {"design": {"outlook": None, "reason": "Nothing chosen yet.",
                       "north": {"vector": [round(math.sin(turn), 6) + 0.0, round(-math.cos(turn), 6) + 0.0], "source": source}}}


def _roof(e, g, row, out):
    x0, y0, x1, y1, z, p, o = (g(f) for f in ("x0", "y0", "x1", "y1", "z", "pitch", "overhang"))
    r, th, p = g("rake", o), g("thick", 6.0), p / 12

    def plane(side, *pts):
        out["roofs"].append(row(f"{e['id']}.{side}", z, points=[[_ft(x), _ft(zz + th), _ft(-y)] for x, y, zz in pts],
                                thickness=_ft(th)))

    if e.get("form") == "flat":
        return plane("top", (x0 - o, y0 - o, z), (x1 + o, y0 - o, z), (x1 + o, y1 + o, z), (x0 - o, y1 + o, z))
    low, half = z - o * p, GABLE_T / 2
    if e.get("ridge", "x") == "y":
        m, top = (x0 + x1) / 2, z + (x1 - x0) / 2 * p
        plane("w", (x0 - o, y0 - r, low), (m, y0 - r, top), (m, y1 + r, top), (x0 - o, y1 + r, low))
        plane("e", (m, y0 - r, top), (x1 + o, y0 - r, low), (x1 + o, y1 + r, low), (m, y1 + r, top))
        ends = [("s", *((x, y0 + half) for x in (x0, m, x1))), ("n", *((x, y1 - half) for x in (x0, m, x1)))]
    else:
        m, top = (y0 + y1) / 2, z + (y1 - y0) / 2 * p
        plane("s", (x0 - r, y0 - o, low), (x1 + r, y0 - o, low), (x1 + r, m, top), (x0 - r, m, top))
        plane("n", (x0 - r, m, top), (x1 + r, m, top), (x1 + r, y1 + o, low), (x0 - r, y1 + o, low))
        ends = [("w", *((x0 + half, y) for y in (y0, m, y1))), ("e", *((x1 - half, y) for y in (y0, m, y1)))]
    for side, a, mid, b in ends:
        for k, q in (("1", a), ("2", b)):
            out["walls"].append(row(f"{e['id']}.end-{side}{k}", z, a=_pt(*q), b=_pt(*mid), bottom=_ft(z), top=_ft(z),
                                    endTop=_ft(top), thickness=_ft(GABLE_T)))


# ------------------------------------------------------------------ compare


def _flat(v, at=""):
    if isinstance(v, (list, tuple)):
        for i, x in enumerate(v):
            yield from _flat(x, f"{at}.{i}")
    else:
        yield at, v


def same(a, b, tol=TOL) -> bool:
    """Two field values are the same: numbers within tol, anything else equal. A field left out, null, false or 0 is one thing."""
    if not a and not b:
        return True
    x, y = list(_flat(a)), list(_flat(b))
    number = (int, float)
    return len(x) == len(y) and all(
        p == q and (abs(u - v) <= tol if isinstance(u, number) and isinstance(v, number) else u == v)
        for (p, u), (q, v) in zip(x, y))


def index(model) -> dict:
    return {(k, r["id"]): r for k in KINDS for r in model.get(k) or []}


def numbers(model) -> dict:
    """Every number the plans decide, in feet, by (kind, id, field path)."""
    return {(k, i, f + at): v for (k, i), r in index(model).items() for f in PLAN_FIELDS[k] if r.get(f) is not None
            for at, v in _flat(r[f]) if isinstance(v, (int, float))}


def _differs(kind, a, b) -> list[str]:
    return [f for f in PLAN_FIELDS[kind] if not same(a.get(f), b.get(f))]


def compare(before, after) -> dict:
    """Parts added, removed and changed between two models, by what the plans decide."""
    a, b = index(before), index(after)
    return {"added": [k for k in b if k not in a], "removed": [k for k in a if k not in b],
            "changed": [k for k in b if k in a and _differs(k[0], a[k], b[k])]}


# ------------------------------------------------------------------ which plan values make a change


def _load(data) -> Project:
    p = Project(copy.deepcopy(data))
    if p.errors:
        raise LinkError("; ".join(f"{e['where']}: {e['msg']}" for e in p.errors))
    return p


def _model(data) -> dict:
    return export(_load(data))[0]


def _tidy(x):
    x = round(x / STEP) * STEP
    return int(x) if x == int(x) else x


def _refs(node):
    """Value keys that a block names, in a "$key" reference or an expression."""
    if isinstance(node, str) and node.startswith("$"):
        yield node[1:]
    elif isinstance(node, dict):
        if "expr" in node:
            yield from re.findall(_EXPR_KEY, node["expr"])
        else:
            for v in node.values():
                yield from _refs(v)
    elif isinstance(node, list):
        for v in node:
            yield from _refs(v)


def _leaves(data, keys) -> set[str]:
    """The typed values that these keys rest on."""
    out, todo, done = set(), list(keys), set()
    while todo:
        k = todo.pop()
        v = data["values"].get(k)
        if k in done or v is None:
            continue
        done.add(k)
        if "expr" in v:
            todo += re.findall(_EXPR_KEY, v["expr"])
        elif isinstance(v.get("v"), (int, float)):
            out.add(k)
    return out


def _effects(data):
    """Every number of the 3D, and how far each moves, in feet, for one more inch in each plan value."""
    base, eff = numbers(_model(data)), {}
    blocks = [data.get(k, []) for k in ("levels", "openings", "rooms")] + [data["model3d"]["elements"]]
    for k in sorted(_leaves(data, _refs(blocks))):
        d = dict(data, values={**data["values"], k: {**data["values"][k], "v": data["values"][k]["v"] + 1}})
        d["values"][k].pop("range", None)
        try:
            now = numbers(_model(d))
        except (LinkError, ZeroDivisionError):
            continue
        moved = {n: now[n] - base[n] for n in base if n in now and abs(now[n] - base[n]) > 1e-7}
        if moved:
            eff[k] = moved
    return base, eff


def _solve(rows, cols):
    """Least squares by the normal equations. None when two columns say the same thing."""
    n = len(cols)
    m = [[sum(p * q for p, q in zip(cols[i], cols[j])) for j in range(n)] + [sum(p * q for p, q in zip(cols[i], rows))]
         for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        if abs(m[p][i]) < 1e-9:
            return None
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def _fit(base, eff, want, allowed):
    """The fewest plan values that give the wanted numbers and move the fewest other parts.

    ({value: inches to add}, parts that move along), or None.
    """
    if any(v is None or base.get(n) is None for n, v in want.items()):       # a flat top that slopes now: no value holds that
        return None
    delta = {n: v - base[n] for n, v in want.items()}
    first = [k for k in allowed if any(n in eff[k] for n in delta)]
    parts = {n[:2] for n in delta}
    beside = {n for k in first for n in eff[k]} - set(delta)
    # Values that can hold another part where it is while `first` moves this one.
    more = [k for k in allowed if k not in first and any(n in eff[k] for n in beside)]
    best, tries = None, 0
    for size in range(1, MAX_VALUES + 1):
        for keys in itertools.combinations(first + more, size):
            if not any(k in first for k in keys):
                continue
            tries += 1
            if tries > MAX_TRIES:
                return best and best[1:]
            hold = [n for k in keys if k in more for n in eff[k] if n not in delta and n[0] not in FOLLOWS]
            at = [*delta, *dict.fromkeys(hold)]
            x = _solve([delta.get(n, 0) for n in at], [[eff[k].get(n, 0) for n in at] for k in keys])
            if x is None or any(abs(v) < STEP / 2 for v in x):
                continue
            if any(abs(sum(eff[k].get(n, 0) * v for k, v in zip(keys, x)) - delta.get(n, 0)) > TOL for n in at):
                continue
            along = {n[:2] for k in keys for n in eff[k] if n[:2] not in parts and n[0] not in FOLLOWS and
                     abs(sum(eff[j].get(n, 0) * v for j, v in zip(keys, x))) > TOL}
            score = (len(along), size)
            if best is None or score < best[0]:
                best = (score, dict(zip(keys, x)), along)
        if best and best[0][0] == 0:
            break
    return best and best[1:]


# ------------------------------------------------------------------ 3D to plans


def _key(data, ident, field):
    """A free value key for a part's own size."""
    k = re.sub(r"\W", "_", ident).lower() + "_" + field
    k = k if re.match(r"[a-z_]", k) else "p_" + k
    return next(x for x in itertools.chain([k], (f"{k}_{n}" for n in itertools.count(2))) if x not in data["values"])


def _element(data, ident, kind=None):
    return next((e for e in data["model3d"]["elements"] if e["id"] == ident and kind in (None, e["kind"])), None)


def _opening(data, ident):
    """The element that holds an opening, its entry there, and its item in `openings`."""
    for e in data["model3d"]["elements"]:
        for o in e.get("openings", []):
            if (o.get("ref") or o.get("id")) == ident:
                return e, o, next((x for x in data.get("openings", []) if x["id"] == ident), None)
    raise LinkError(f"no opening {ident}")


def _wall_face(r):
    """The kit fields of a 3D wall, in inches: its right face from a to b, with the body to the left."""
    (ax, az), (bx, bz), t = r["a"], r["b"], r["thickness"] * 12
    length = math.hypot(bx - ax, bz - az)
    dx, dy = -(bz - az) / length * t / 2, -(bx - ax) / length * t / 2
    return {"x0": ax * 12 + dx, "y0": -az * 12 + dy, "x1": bx * 12 + dx, "y1": -bz * 12 + dy, "t": t,
            "z": r["bottom"] * 12, "h": (r["top"] - r["bottom"]) * 12}


def _box_fields(r):
    (cx, cy, cz), (w, h, d) = r["center"], r["size"]
    return {f: v * 12 for f, v in (("x", cx - w / 2), ("y", -cz - d / 2), ("z", cy - h / 2), ("w", w), ("d", d), ("h", h))}


def _same_ids(plans, model):
    """Refuse a 3D whose parts have ids of their own, such as one built from a PDF: every part would read as new or gone."""
    ours, theirs = index(plans), index(model)
    if sum(k in theirs for k in ours) * 2 < len(ours):
        raise LinkError("this 3D does not use the part ids in project.json. Pair the two once: `permitkit model3d match`")


class _ReadBack:
    """One 3D change on its way into project.json."""

    def __init__(self, data, changed, on_plans, guesses):
        if guesses not in (None, "house", "build"):
            raise LinkError("guesses is 'house' (how the house is) or 'build' (something to build)")
        self.data = copy.deepcopy(data)
        self.changed, self.on_plans, self.guesses = changed, set(on_plans), guesses
        self.before = _model(self.data)
        _same_ids(self.before, changed)
        self.a, self.b = index(self.before), index(changed)
        self.new_keys = set()                       # copies made for an answer of "something to build"
        self.guess_values = {}
        self.report = {k: [] for k in ("values", "added", "removed", "own_size", "moved_along", "questions",
                                       "only_3d", "by_hand")}

    def ask(self, ident, why, **more):
        self.report["questions"].append({"id": ident, "why": why, **more})

    def by_hand(self, ident, why):
        self.report["by_hand"].append({"id": ident, "why": why})

    def put(self, ident, field, inches):
        """A new PROPOSED value for a part's own size. Returns the reference to it."""
        k = _key(self.data, ident, field)
        self.data["values"][k] = {"v": _tidy(inches), "status": "PROPOSED", "note": "from the 3D"}
        return "$" + k

    # ---- parts that came or went

    def take_out(self, removed):
        # Openings before the walls they sit in.
        for kind, i in sorted(removed, key=lambda k: k[0] != "openings"):
            if kind == "openings":
                e, o, item = _opening(self.data, i)
                part = item or e
            else:
                part = _element(self.data, i) if kind in ("walls", "slabs", "boxes") else None
            if part is None:
                if kind in FOLLOWS:
                    self.by_hand(i, f"the {kind[:-1]} is gone from the 3D: take it out of {kind} if the plans should lose it")
                else:
                    self.by_hand(i, f"part of a roof or a {kind[:-1]} that project.json does not hold on its own")
                continue
            if part.get("action", "existing") != "new":
                self.ask(i, "it is there today, so taking it out is demolition")
                continue
            if kind == "openings":
                e["openings"].remove(o)
                if item:
                    self.data["openings"].remove(item)
            elif part.get("openings"):
                self.ask(i, "it still holds " + ", ".join(o.get("ref") or o["id"] for o in part["openings"]))
                continue
            else:
                self.data["model3d"]["elements"].remove(part)
                self.data["walls"] = [w for w in self.data.get("walls", []) if w["id"] != i]
            self.report["removed"].append(i)

    def put_in(self, added):
        for kind, i in sorted(added, key=lambda k: KINDS.index(k[0])):
            r = self.b[kind, i]
            if kind in FOLLOWS:
                self.by_hand(i, f"a new {kind[:-1]}: add it to {kind}, with its name")
            elif kind == "boxes" and i not in self.on_plans:
                self.report["only_3d"].append(i)
            elif not re.fullmatch(r"[A-Za-z0-9_-]+", i):
                self.by_hand(i, "its id has a character project.json cannot hold; give it an id such as W-4")
            elif kind == "openings":
                self.new_opening(i, r)
            elif kind == "walls" and min(abs(r["a"][k] - r["b"][k]) for k in (0, 1)) > TOL:
                self.by_hand(i, "it does not run N, S, E or W. Draw it square in the 3D, or draw it in the sheet script")
            elif kind == "walls" and r.get("endTop") in (None, r["top"]):
                e = {"id": i, "kind": "wall", "action": "new", "material": "drywall", "body": "left", "openings": [],
                     **{f: self.put(i, f, v) for f, v in _wall_face(r).items()}}
                self.data["model3d"]["elements"].append(e)
                self.data.setdefault("walls", []).append({"id": i, "action": "new", "t": e["t"]})
                self.report["added"].append(i)
            elif kind == "boxes" and not r.get("rotation"):
                self.data["model3d"]["elements"].append(
                    {"id": i, "kind": "box", "action": "new", **{f: self.put(i, f, v) for f, v in _box_fields(r).items()}})
                self.report["added"].append(i)
            else:
                self.by_hand(i, "a turned box, a sloped wall, a slab or a roof is added in project.json by hand")

    def new_opening(self, i, r):
        e = _element(self.data, r["wall"], "wall")
        if e is None:
            return self.by_hand(i, f"its wall {r['wall']} is not on the plans")
        base = self.b.get(("walls", r["wall"]), self.a.get(("walls", r["wall"])))["bottom"]
        typ = {"window": "window", "garage": "overhead"}.get(r["kind"]) or ("slider" if r.get("sliding") else "door")
        item = {"id": i, "mark": i, "type": typ, "action": "new", "wall": r["wall"],
                "offset": self.put(i, "offset", (r["offset"] - r["width"] / 2) * 12),
                "width": self.put(i, "width", r["width"] * 12), "height": self.put(i, "height", r["height"] * 12)}
        if r["sill"] - base > TOL:
            item["sill"] = self.put(i, "sill", (r["sill"] - base) * 12)
        self.data.setdefault("openings", []).append(item)
        e.setdefault("openings", []).append({"ref": i, "offset": item["offset"]})
        self.report["added"].append(i)

    # ---- parts that changed

    def may_change(self) -> set:
        """The statuses a 3D change may move: proposals, and guesses once the owner has answered about them."""
        return {"PROPOSED", "ASSUMED"} if self.guesses else {"PROPOSED"}

    def free(self, statuses):
        return [k for k in self.eff if self.data["values"][k]["status"] in statuses]

    def sharing(self, field, ref):
        """The openings whose width, height or sill is this value."""
        items = {x["id"]: x for x in self.data.get("openings", [])}
        for e in self.data["model3d"]["elements"]:
            for o in e.get("openings", []):
                i = o.get("ref") or o.get("id")
                if (o.get(field) or items.get(i, {}).get(field)) == ref:
                    yield i

    def own_sizes(self, want, base):
        """An opening that shares its size with others gets a size of its own when only it changed."""
        for i in sorted({n[1] for n in want if n[0] == "openings"}):
            _, o, item = _opening(self.data, i)
            for f in ("width", "height", "sill"):
                n = ("openings", i, f)
                ref = o.get(f) or (item or {}).get(f)
                if n not in want or abs(want[n] - base[n]) <= TOL or not (isinstance(ref, str) and ref.startswith("$")):
                    continue
                key = ref[1:]
                rest_on = {self.data["values"][k]["status"] for k in _leaves(self.data, [key])}
                if not rest_on <= self.may_change():
                    continue                                    # a measured size, or a guess nobody was asked about
                others = [j for j in self.sharing(f, ref) if j != i and not (
                    ("openings", j, f) in want and abs(want["openings", j, f] - want[n]) <= TOL)]
                if not others:
                    continue
                old = self.data["values"][key]
                new = _key(self.data, i, f)
                guess = self.guesses == "house" and old["status"] == "ASSUMED"
                self.data["values"][new] = {"v": _tidy(base[n] * 12), "status": "ASSUMED" if guess else "PROPOSED",
                                            **({"fv": old["fv"]} if guess and old.get("fv") else {}),
                                            "note": f"own {f}, was {key}"}
                if guess:
                    for row in self.data.get("field_verify", []):
                        if row["tag"] == old.get("fv") and key in row.get("values", []):
                            row["values"].append(new)
                for src in (o, item):
                    if src is not None and src.get(f) == ref:
                        src[f] = "$" + new
                rules = [x["id"] for x in self.data.get("rules", []) if ref in rule_refs(x["check"])]
                self.report["own_size"].append({"id": i, "field": f, "value": new, "was_shared_with": others,
                                                **({"rules_on_the_shared_size": rules} if rules else {})})

    def settle(self, want):
        """Turn the wanted numbers into plan values, a few leaning parts at a time."""
        todo, self.base = {n[:2] for n in want}, None
        while todo:
            if self.base is None:
                self.base, self.eff = _effects(self.data)
            todo -= {k for k in todo if all(abs(v - self.base[n]) <= TOL for n, v in want.items() if n[:2] == k)}
            if not todo:
                break
            free = self.free(self.may_change())
            # Parts that lean on the same plan value are settled together.
            group = {sorted(todo)[0]}
            while True:
                touch = {k for k in free for n in self.eff[k] if n[:2] in group and abs(want.get(n, self.base[n]) - self.base[n]) > TOL}
                wider = group | {n[:2] for k in touch for n in self.eff[k] if n[:2] in todo}
                if wider == group:
                    break
                group = wider

            def goal(parts):
                return {n: v for n, v in want.items() if n[:2] in parts}

            fit = _fit(self.base, self.eff, goal(group), free)
            if fit is None and len(group) > 1:           # settle what can be settled, part by part
                for k in sorted(group):
                    fit = _fit(self.base, self.eff, goal({k}), free)
                    if fit:
                        group = {k}
                        break
            todo -= group
            if fit is None:
                for kind, i in sorted(group):
                    self.cannot(kind, i, goal({(kind, i)}))
                continue
            self.change(*fit, sorted(i for _, i in group))

    def change(self, inches, along, parts):
        guessed = [k for k in inches if self.data["values"][k]["status"] == "ASSUMED"]
        names = self.keep_old(guessed) if self.guesses == "build" and guessed else {}
        for k, x in inches.items():
            old = self.data["values"][k]
            v = self.data["values"][names.get(k, k)]
            was = old["v"]
            v["v"] = _tidy(was + x)
            self.report["values"].append({"value": names.get(k, k), "status": v["status"], "from": was, "to": v["v"],
                                          "for": parts, "note": old.get("note")})
            if v["status"] == "ASSUMED":
                v["note"] = "; ".join(filter(None, (v.get("note"), "corrected from the 3D")))
                if "range" in v and not v["range"][0] <= v["v"] <= v["range"][1]:
                    del v["range"]
        self.report["moved_along"] += sorted(i for _, i in along)
        self.base = None

    def cannot(self, kind, i, goal):
        """No proposed value makes this change: a guess to ask about, a measured size, or a part to place itself."""
        if kind == "boxes" and _element(self.data, i).get("action") in ("new", "relocate") and self.own_place(i, self.b[kind, i]):
            return

        def words(change):
            for k, x in change.items():
                v = self.data["values"][k]
                yield {"value": k, **{f: v[f] for f in ("status", "source", "fv", "note", "between") if v.get(f)},
                       "from": v["v"], "to": _tidy(v["v"] + x)}

        fit = _fit(self.base, self.eff, goal, self.free(("PROPOSED", "ASSUMED")))
        if fit:
            for w in words(fit[0]):
                self.guess_values.setdefault(w["value"], {**w, "for": []})["for"].append(i)
            return
        fit = _fit(self.base, self.eff, goal, list(self.eff))
        fixed = [w for w in words(fit[0]) if w["status"] != "PROPOSED"] if fit else []
        if fixed:
            self.ask(i, "it changes a size that is " + " and ".join(sorted({w["status"] for w in fixed})) + ". The plans keep it",
                     needs=fixed)
        else:
            self.ask(i, "nothing in `values` moves this part that way. A size typed inside the part has to move to `values` first")

    def own_place(self, i, r) -> bool:
        """A cabinet or fixture that left the place the plans worked out gets a place of its own.

        False when its size changed and rests on a size that is not a proposal, such as a maker's: that is a question.
        """
        e, p = _element(self.data, i), _load(self.data)
        was = {f: float(num(p, v)) for f, v in _element(p.data, i).items() if f in "xyzwdh"}
        moved = {f: v for f, v in _box_fields(r).items() if abs(was[f] - v) > TOL * 12}
        size = [e[f] for f in "wdh" if f in moved]
        if any(self.data["values"][k]["status"] not in self.may_change() for k in _leaves(self.data, _refs(size))):
            return False
        for f, v in moved.items():
            e[f] = self.put(i, f, v)
            self.report["values"].append({"value": e[f][1:], "status": "PROPOSED", "from": _tidy(was[f]), "to": _tidy(v),
                                          "for": [i], "note": "its own place"})
        self.base = None
        return True

    def keep_old(self, keys) -> dict:
        """The guessed size stays as what is there today; the new one is a PROPOSED copy.

        Every size worked out from it gets a copy too, and the parts of the building and
        the rules point at the copies. Existing-conditions sheets keep the old names, so they keep the old size.
        """
        values = self.data["values"]
        names = {}
        for k in keys:
            names[k] = _key(self.data, k, "new")
            values[names[k]] = {"v": values[k]["v"], "status": "PROPOSED", "note": f"to build; {k} is what is there today"}
        self.new_keys |= set(names.values())
        copied = self.report.setdefault("kept_as_existing", {})        # an earlier copy follows this change too
        grew = True
        while grew:
            grew = False
            for k, v in list(values.items()):
                if "expr" not in v or k in names or k in copied or k in self.new_keys:
                    continue
                if set(re.findall(_EXPR_KEY, v["expr"])) & set(names):
                    names[k] = _key(self.data, k, "new")
                    values[names[k]] = dict(v)
                    self.new_keys.add(names[k])
                    grew = True

        def point(expr):
            return re.sub(_EXPR_KEY, lambda m: names.get(m[0], m[0]), expr)

        for k in self.new_keys:
            if "expr" in values[k]:
                values[k]["expr"] = point(values[k]["expr"])

        def walk(node):
            if isinstance(node, dict):
                return {k: point(v) if k == "expr" else walk(v) for k, v in node.items()}
            if isinstance(node, list):
                return [walk(v) for v in node]
            return "$" + names.get(node[1:], node[1:]) if isinstance(node, str) and node.startswith("$") else node

        for home, block in ((self.data, "openings"), (self.data, "walls"), (self.data, "rooms"), (self.data, "rules"),
                            (self.data["model3d"], "elements")):
            if home.get(block):
                home[block] = [x if x.get("action") == "demo" else walk(x) for x in home[block]]
        copied.update(names)
        return names

    # ---- all of it

    def waiting(self) -> set:
        """Parts that wait for the owner."""
        return {q["id"] for q in self.report["questions"]} | {i for v in self.guess_values.values() for i in v["for"]}

    def run(self):
        report, diff = self.report, compare(self.before, self.changed)
        self.take_out(diff["removed"])
        self.put_in(diff["added"])
        moved = [k for k in diff["changed"] if k[0] not in FOLLOWS]
        for k in [k for k in moved if k[0] == "openings"]:
            if any(self.a[k].get(f) != self.b[k].get(f) for f in ("wall", "kind")):
                self.by_hand(k[1], "it changed wall or kind; take it out and add it with a new id")
                moved.remove(k)
        # All of a part's numbers count, so what stayed must stay.
        start = numbers(_model(self.data))
        want = {n: v for n, v in numbers(self.changed).items() if n[:2] in moved and n in start}
        self.settle({n: v for n, v in want.items() if n[0] != "openings"})
        # An opening is placed from the end of its wall, so it waits when its wall waits.
        doors = {n: v for n, v in want.items() if n[0] == "openings"}
        stuck = self.waiting()
        for k in sorted({n[:2] for n in doors}):
            wall = self.b[k]["wall"]
            if wall in stuck:
                doors = {n: v for n, v in doors.items() if n[:2] != k}
                guess = [v for v in self.guess_values.values() if wall in v["for"]]
                for v in guess:
                    v["for"].append(k[1])
                if not guess:
                    self.ask(k[1], f"it is placed from the end of wall {wall}, which is a question")
        self.own_sizes(doors, numbers(_model(self.data)))
        self.settle(doors)

        after = _model(self.data)
        edits, rest = merge(self.before, after, self.changed, snap=1.5 * STEP / 12)
        if self.guess_values:
            report["guesses"] = {
                "question": GUESS_QUESTION, "values": list(self.guess_values.values()),
                "answers": {"house": "corrects the guess; it keeps its field-verify tag",
                            "build": "keeps the guess as what is there today and records the new size as PROPOSED"}}
        report["choices"] = rest["choices"]
        waiting = self.waiting()
        report["put_back"] = _put_back(after, self.changed, waiting)
        now = apply_edits(self.changed, edits)
        a, b = index(after), index(now)
        for k in sorted(set(a) & set(b)):
            if k[1] in waiting | {x["id"] for x in report["by_hand"] + rest["choices"]}:
                continue
            # The numbers were settled above. A room, a turn, a new shape or a door's type was not.
            odd = [f for f in _differs(k[0], a[k], b[k])
                   if k[0] in FOLLOWS or f in ("sliding", "level", "rotation", "outline", "polygon", "endTop")]
            if odd:
                self.by_hand(k[1], f"its {' and '.join(odd)} changed in the 3D. The plans keep theirs until project.json says so")
        known = waiting | set(report["only_3d"]) | {q["id"] for q in report["by_hand"]} | {c["id"] for c in rest["choices"]}
        report["in_a_wall"] = in_the_way(now, self.before)
        left = compare(after, now)
        report["not_in_step"] = sorted({i for v in left.values() for _, i in v} - known)
        # A note can hold a typed size ("3'-0\" x 6'-8\""). The agent reads the note of every opening that changed.
        touched = {i for v in report["values"] for i in v["for"]} | set(report["added"]) | set(report["moved_along"])
        report["read_notes"] = [{"id": o["id"], "note": o["note"]} for o in self.data.get("openings", [])
                                if o["id"] in touched and o.get("note")]
        return self.data, edits, report


def read_back(data: dict, changed: dict, on_plans=(), guesses: str | None = None, old: dict | None = None):
    """A changed 3D into project.json, in one step for both sides.

    data      project.json now
    changed   the 3D model now
    on_plans  ids of new boxes that belong on the plans (an island). Other new boxes stay in the 3D.
    guesses   the owner's answer about ASSUMED sizes: 'house' or 'build'. None asks.
    old       the 3D of the plans that the 3D last matched, when the plans have changed since.
    Returns (project.json with the changes, edits that bring the 3D along, report).
    """
    if old is None:
        return _ReadBack(data, changed, on_plans, guesses).run()
    # Bring the 3D onto the new plans first. What both sides changed is left as the plans have it, and listed.
    plans = _model(data)
    first, rest = merge(old, plans, changed)
    held = index(plans)
    current = apply_edits(changed, first)
    for c in rest["choices"]:
        if c["kind"] == "design":
            continue
        rows = current.setdefault(c["kind"], [])
        rows[:] = [r for r in rows if r["id"] != c["id"]]
        if (c["kind"], c["id"]) in held:
            rows.append(copy.deepcopy(held[c["kind"], c["id"]]))
    data, then, report = _ReadBack(data, current, on_plans, guesses).run()
    chosen = {c["id"] for c in rest["choices"]}
    report["choices"] = rest["choices"] + report["choices"]
    return data, first + [x for x in then if x["id"] not in chosen], report


def _put_back(plans, changed, ids) -> list[dict]:
    """Edits that return these parts to what the plans say, for an owner who keeps the plans."""
    p, m, out = index(plans), index(changed), []
    for (kind, i), r in p.items():
        if i not in ids:
            continue
        now = m.get((kind, i))
        if now is None:
            out.append(_edit("add", kind, r))
        elif _differs(kind, r, now):
            out.append(_edit("update", kind, r, _differs(kind, r, now)))
    return _in_order(out)


def old_names(data: dict, folder: str, names) -> list[dict]:
    """The sheet scripts, option scripts and other blocks of project.json that name these values, so the
    agent can point the proposed ones at the copies."""
    out = []
    for block, node in data.items():
        hit = sorted(set(_refs(node)) & set(names)) if block not in ("values", "openings", "walls", "rooms", "rules", "model3d") else []
        if hit:
            out.append({"block": block, "names": hit})
    for sub in ("sheets", "options"):
        path = os.path.join(folder, sub)
        for f in sorted(os.listdir(path)) if os.path.isdir(path) else ():
            if f.endswith(".py"):
                with open(os.path.join(path, f), encoding="utf-8") as fh:
                    text = fh.read()
                hit = [n for n in names if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)]
                if hit:
                    out.append({"sheet": f"{sub}/{f}", "names": hit})
    return out


# ------------------------------------------------------------------ new plans under a 3D with changes


def _edit(op, kind, r, fields=None):
    """One edit for crossbeam_save_model."""
    if op == "add":
        value = {k: v for k, v in r.items() if k != "id"}
    elif op == "update":
        value = {f: r.get(f) for f in fields}
        if "basis" in r and kind != "rooms":
            value["basis"] = r["basis"]          # an update without it would drop where the size came from
    return {"op": op, "kind": kind, "id": r["id"], **({} if op == "remove" else {"value": value})}


def _in_order(edits):
    """A level before its parts and a wall before its openings; the other way round when they go."""
    return sorted(edits, key=lambda x: (x["op"] == "remove", KINDS.index(x["kind"]) * (-1 if x["op"] == "remove" else 1)))


def _merge_north(old, new, edited):
    """True north, by the same rule as a field of a part: the edit that brings it, and what to choose."""
    was, plans, now = ((m.get("design") or {}).get("north") for m in (old, new, edited))
    if not plans or now and same(plans["vector"], now["vector"], .001):
        return [], []
    if not now or was and same(was["vector"], now["vector"], .001):
        look = {} if edited.get("design") else {k: v for k, v in new["design"].items() if k != "north"}
        return [{"op": "update", "kind": "design", "id": "north", "value": {**look, "north": plans}}], []
    if was and same(was["vector"], plans["vector"], .001):
        return [], []
    return [], [{"kind": "design", "id": "north", "field": "north", "plans": plans["vector"], "3d": now["vector"]}]


def merge(old, new, edited, snap=TOL):
    """Edits that bring an edited 3D onto new plans, and what a person has to choose.

    old     the 3D of the plans that the edited 3D started from
    new     the 3D of the plans now
    A field that only the plans changed follows the plans. A field that only the 3D changed
    stays. A field that both changed in different ways is a choice, and stays as the 3D has it.
    snap    feet: two changes this close are one change that the plans rounded, and the 3D follows.
    """
    _same_ids(old, edited)
    o, n, e = index(old), index(new), index(edited)
    edits, choices, kept = [], [], []
    for key in dict.fromkeys([*o, *n, *e]):
        kind, i = key
        was, plans, now = o.get(key), n.get(key), e.get(key)
        if was is None and plans is None:
            kept.append(i)                                              # only in the 3D: furniture, planting
        elif was is None and now is None:
            edits.append(_edit("add", kind, plans))
        elif was is None:
            apart = _differs(kind, plans, now)
            far = [f for f in apart if not same(plans.get(f), now.get(f), snap)]
            choices += [{"kind": kind, "id": i, "field": f, "plans": plans.get(f), "3d": now.get(f)} for f in far]
            if apart and not far:
                edits.append(_edit("update", kind, plans, apart))
        elif plans is None and now is not None:
            if _differs(kind, was, now):
                choices.append({"kind": kind, "id": i, "field": "the part", "plans": "taken out", "3d": "changed"})
            else:
                edits.append(_edit("remove", kind, now))
        elif now is None and plans is not None:
            if _differs(kind, was, plans):
                choices.append({"kind": kind, "id": i, "field": "the part", "plans": "changed", "3d": "taken out"})
        elif plans is not None:
            follow = []
            for f in _differs(kind, was, plans):
                if same(plans.get(f), now.get(f)):
                    continue
                if same(was.get(f), now.get(f)) or same(plans.get(f), now.get(f), snap):
                    follow.append(f)
                else:
                    choices.append({"kind": kind, "id": i, "field": f, "was": was.get(f), "plans": plans.get(f), "3d": now.get(f)})
            if follow:
                edits.append(_edit("update", kind, plans, follow))
    # A wall or level cannot go while something that is only in the 3D is on it.
    left = apply_edits(edited, edits)
    for x in [x for x in edits if x["op"] == "remove" and x["kind"] in ("walls", "levels")]:
        field = x["kind"][:-1]
        on_it = sorted(r["id"] for k in KINDS for r in left.get(k) or [] if r.get(field) == x["id"])
        if on_it:
            edits.remove(x)
            choices.append({"kind": x["kind"], "id": x["id"], "field": "the part", "plans": "taken out",
                            "3d": "holds " + ", ".join(on_it)})
    north, undecided = _merge_north(old, new, edited)
    choices += undecided
    return _in_order(edits) + north, {"choices": choices, "only_3d_kept": kept, "look_kept": [k for k in LOOK if edited.get(k)]}


def apply_edits(model, edits):
    """The model after these edits, as crossbeam_save_model applies them."""
    m = copy.deepcopy(model)
    for x in edits:
        if x["kind"] == "design":
            # A street was fitted with the old north, as CrossBeam sees it too.
            kept = {k: v for k, v in (m.get("design") or {}).items() if k not in ("streets", "environment")}
            m["design"] = {**kept, **copy.deepcopy(x["value"])}
            continue
        rows = m.setdefault(x["kind"], [])
        if x["op"] == "add":
            rows.append({"id": x["id"], **copy.deepcopy(x["value"])})
            continue
        r = next(r for r in rows if r["id"] == x["id"])
        if x["op"] == "remove":
            rows.remove(r)
        else:
            r.update({k: copy.deepcopy(v) for k, v in x["value"].items() if v is not None})
            for k in [k for k, v in x["value"].items() if v is None]:
                r.pop(k, None)
    return m


def in_the_way(model, before) -> list[dict]:
    """Boxes that stand in a wall and did not in the model before. A person or the agent moves them."""
    known = _in_walls(before)
    return [x for x in _in_walls(model) if x not in known]


def _in_walls(model) -> list[dict]:
    out = []
    for r in model.get("boxes") or []:
        (x, y, z), (w, h, d) = r["center"], r["size"]
        c, s = abs(math.cos(r.get("rotation") or 0)), abs(math.sin(r.get("rotation") or 0))
        w, d = w * c + d * s, w * s + d * c
        for q in model["walls"]:
            if y - h / 2 >= max(q["top"], q.get("endTop") or q["top"]) or y + h / 2 <= q["bottom"]:
                continue
            (ax, az), (bx, bz) = q["a"], q["b"]
            length = math.hypot(bx - ax, bz - az)
            ux, uz = (bx - ax) / length, (bz - az) / length
            t = q["thickness"] / 2 - .02                             # touching a wall is not standing in it
            # Separating axes: the wall's run, the wall's thickness, and the two sides of the box.
            mx, mz = (ax + bx) / 2 - x, (az + bz) / 2 - z
            if all(abs(mx * px + mz * pz) < w / 2 * abs(px) + d / 2 * abs(pz) + length / 2 * abs(ux * px + uz * pz) +
                   t * abs(ux * pz - uz * px) for px, pz in ((ux, uz), (-uz, ux), (1, 0), (0, 1))):
                out.append({"id": r["id"], "wall": q["id"]})
    return out
