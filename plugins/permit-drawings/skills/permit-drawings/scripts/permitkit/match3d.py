"""Pair a 3D that has ids of its own, such as one CrossBeam read from the PDF, with project.json (references/plans-and-3d.md).

The 3D keeps its ids and its place, so its links, colors, furniture and other people's copies still work. The
pairs are kept in project.json as `model3d.match`:

    ids       by kind, a part's id in project.json to its id in the 3D
    at        where the plans' zero point is in the 3D, in feet
    no_pair   parts of project.json that the 3D draws another way, or not at all
    only_3d   parts of the 3D that project.json does not have
    seen      those parts of the 3D as they were when `import` last looked, so a later change to one is told
    lines_up  what those edits change, before and after, for a 3D in which nobody saved them yet
    shape     parts that are paired and keep a shape the plans do not draw, such as a round table

    find      the pairs, and the edits that line the 3D up with the plans
    line_up   the 3D with those edits, when it does not have them yet
    inward    the 3D as link3d reads it: ids and places of the plans
    outward   link3d's edits as the 3D needs them
"""
from __future__ import annotations

import copy
import itertools
import math
import re
from statistics import median

from .link3d import FOLLOWS, KINDS, PLAN_FIELDS, LinkError, _differs, _edit, apply_edits, _in_order, index, same

NEAR = 2 / 12           # feet: a size read from a sheet can be this far off. More is a change, or a wrong reading: ask
OFF = 1.0               # feet: a wall, door or cabinet further away than this is another one
COVER = .6              # two parts are the same when each covers this much of the other
ENOUGH = .5             # of the length of the plans' walls has to find a wall, or this is another house
ANGLE = math.radians(2)
OTHER = "-3d"           # added to the id of a 3D part when that id names another part in project.json
#: How each field places a part: on the plan, up, or both.
PLACE = {"levels": {"y": "y"}, "rooms": {"polygon": "xz"}, "walls": {"a": "xz", "b": "xz", "bottom": "y", "top": "y", "endTop": "y"},
         "openings": {"sill": "y"}, "slabs": {"polygon": "xz", "y": "y", "slope": "slope"}, "roofs": {"points": "xyz"}, "boxes": {"center": "xyz"}}
#: The fields that say where a part stands on the plan. The others are sizes and heights.
ON_PLAN = ("a", "b", "offset", "polygon", "points", "center")
AXES = {"y": (1,), "xz": (0, 2), "xyz": (0, 1, 2)}


# ------------------------------------------------------------------ between the 3D and the plans


def _shift(v, how, by):
    if v is None:
        return None
    if how == "slope":
        return {**v, **{f: _shift(v.get(f), "xz" if f != "y" else "y", by) for f in ("from", "to", "y") if f in v}}
    if how == "y":
        return round(v + by[1], 6) + 0.0
    if v and isinstance(v[0], (list, tuple)):
        return [_shift(p, how, by) for p in v]
    return [round(x + by[k], 6) + 0.0 for x, k in zip(v, AXES[how])]


def _moved(kind, fields, by, names) -> dict:
    """These fields of a part, shifted, with the wall and level they name under their other id."""
    out = {f: _shift(v, PLACE[kind][f], by) if f in PLACE[kind] else copy.deepcopy(v) for f, v in fields.items()}
    for f, of in (("wall", "walls"), ("level", "levels")):
        if out.get(f) is not None:
            out[f] = names.get(of, {}).get(out[f], out[f])
    return out


def fitting(match, model):
    """The pairs, when this is the 3D they were made for. None when the 3D uses the ids of the plans itself."""
    if not match:
        return None
    have, pairs = index(model), [(k, i, j) for k, ids in match["ids"].items() for i, j in ids.items()]
    if sum((k, j) in have for k, _, j in pairs) * 2 >= len(pairs):
        return match
    if sum((k, i) in have for k, i, _ in pairs) * 2 >= len(pairs):
        return None
    raise LinkError("this is not the 3D that project.json was paired with. Pair this one: `permitkit model3d match`")


def _ours(match, kind) -> set:
    return {*match["ids"].get(kind, ()), *match.get("no_pair", {}).get(kind, ())}


def _strays(model, match) -> list:
    """Doors and windows that a person put on a wall only the 3D has: (id in the 3D, id in project.json or None, the wall)."""
    only, names = match.get("only_3d", {}), {j: i for i, j in match["ids"].get("openings", {}).items()}
    return [(r["id"], names.get(r["id"]), r["wall"]) for r in model.get("openings") or []
            if r["wall"] in only.get("walls", ()) and r["id"] not in only.get("openings", ())]


def by_hand(model, match) -> list[dict]:
    """What a person changed in the 3D that `import` cannot bring over, because the part or its wall has no pair."""
    if not match:
        return []
    out, have = [{"id": i or j, "why": f"in the 3D it stands on {wall}, a wall that has no pair in project.json. Draw it by hand, or pair the wall first"}
                 for j, i, wall in _strays(model, match)], index(model)
    for kind, rows in match.get("seen", {}).items():
        for j, was in rows.items():
            now = have.get((kind, j))
            what = {f: [was.get(f), now.get(f)] for f in _differs(kind, was, now)} if now else "taken out"
            if what:
                out.append({"id": j, "changed": what, "why": "somebody changed it in the 3D, and it has no pair in project.json. Draw the change on the plans by hand"})
    return out


def seen(model, match) -> dict:
    """The parts that only the 3D has, by kind and id, as the plans would hold them."""
    have = index(model)
    out = {kind: {j: {f: have[kind, j].get(f) for f in PLAN_FIELDS[kind]} for j in ids if (kind, j) in have}
           for kind, ids in match.get("only_3d", {}).items() if kind not in FOLLOWS}
    return {kind: rows for kind, rows in out.items() if rows}


def waiting(edits, model) -> list[dict]:
    """The edits that line a 3D up, with what each field was: how `line_up` knows a 3D that does not have them."""
    have = index(model)
    return [{"kind": x["kind"], "id": x["id"], "to": x["value"], "was": {f: have[x["kind"], x["id"]].get(f) for f in x["value"]}}
            for x in edits if x["op"] == "update" and (x["kind"], x["id"]) in have]


def line_up(model, match) -> tuple[dict, list]:
    """(the 3D with the edits of `match`, those edits), or the 3D as it is when they were saved in it.

    The owner may leave the 3D alone and change it again later. What is still as it was read takes the plans' place and
    size; a part somebody moved since keeps that move, and a size somebody gave stays as given."""
    have = index(model)
    rows = [(x, have[x["kind"], x["id"]]) for x in (match or {}).get("lines_up", ()) if (x["kind"], x["id"]) in have]
    is_ = lambda which: sum(same(x[which][f], r.get(f)) for x, r in rows for f in x["to"] if not same(x["to"][f], x["was"][f]))
    if is_("was") <= is_("to"):
        return model, []
    edits = []
    for x, r in rows:
        value = {f: to if same(x["was"][f], r.get(f)) else _plus(r.get(f), x["was"][f], to) if f in ON_PLAN else r.get(f) for f, to in x["to"].items()}
        value = {f: v for f, v in value.items() if not same(v, r.get(f))}
        if value:
            edits.append({"op": "update", "kind": x["kind"], "id": x["id"], "value": value})
    return apply_edits(model, edits), edits


def _plus(now, was, to):
    """A place that moved since it was read, with the correction the reading gets. As it is when it has another shape now."""
    if all(isinstance(v, (int, float)) for v in (now, was, to)):
        return round(now + to - was, 6)
    if all(isinstance(v, (list, tuple)) for v in (now, was, to)) and len(now) == len(was) == len(to):
        return [_plus(*v) for v in zip(now, was, to)]
    return now


def inward(model, match, base) -> dict:
    """The 3D with the plans' ids and places. base: the 3D of the plans that this one was last in step with."""
    if not match:
        return model
    names = {}
    for kind in KINDS:
        pairs, ours = {j: i for i, j in match["ids"].get(kind, {}).items()}, _ours(match, kind)
        names[kind] = {r["id"]: pairs.get(r["id"], r["id"] + OTHER * (r["id"] in ours)) for r in model.get(kind) or []}
    by, out, held = [-v for v in match["at"]], dict(model), index(base)
    gone = {(k, i) for k, ids in match.get("only_3d", {}).items() for i in ids}
    # What the 3D draws another way reads as the plans have it: these parts, and what stands on such a wall.
    alone = {(k, i) for k, ids in match.get("no_pair", {}).items() for i in ids}
    stand_in = alone | {("openings", i) for _, i, _ in _strays(model, match) if i}
    stand_in |= {k for k, r in held.items() if ("walls", r.get("wall")) in alone}
    for kind in KINDS:
        rows = []
        for r in model.get(kind) or []:
            ident = names[kind][r["id"]]
            if (kind, r["id"]) in gone or ("walls", r.get("wall")) in gone or (kind, ident) in stand_in:
                continue
            row, plan = {**_moved(kind, r, by, names), "id": ident}, held.get((kind, ident)) or {}
            if row.get("endTop") is not None and same(row["endTop"], row["top"]):
                row["endTop"] = None                    # a flat top, said twice
            if ident in match.get("shape", {}).get(kind, ()):
                row.update({f: plan.get(f) for f in (("polygon",) if kind == "rooms" else ("outline",))})
            if ("levels", plan.get("level")) in alone:
                row["level"] = plan["level"]
            rows.append(row)
        out[kind] = rows + [copy.deepcopy(r) for k, r in held.items() if k[0] == kind and k in stand_in]
    return out


def _level_at(kind, r, model):
    """The 3D's own level for a part whose level it does not have."""
    low = {"walls": lambda: r["bottom"], "openings": lambda: r["sill"], "slabs": lambda: r["y"], "roofs": lambda: min(p[1] for p in r["points"]),
           "boxes": lambda: r["center"][1] - r["size"][1] / 2}.get(kind, lambda: 0.0)()
    levels = sorted(model["levels"], key=lambda x: x["y"])
    return next((x for x in reversed(levels) if x["y"] <= low + NEAR), levels[0])["id"]


def outward(edits, match, model) -> tuple[list, list]:
    """The edits with the 3D's ids and places, and the parts they would change that the 3D has no pair for."""
    if not match:
        return edits, []
    alone = {(k, i) for k, ids in match.get("no_pair", {}).items() for i in ids}
    names = {k: {**{i + OTHER: i for i in _ours(match, k)}, **match["ids"].get(k, {})} for k in KINDS}
    have, out, left = index(model), [], []
    for x in edits:
        kind, given = x["kind"], x.get("value") or {}
        if kind == "design":
            out.append(x)
            continue
        if (kind, x["id"]) in alone or ("walls", given.get("wall")) in alone:
            left.append(x["id"])
            continue
        ident = names[kind].get(x["id"], x["id"])
        r = have.get((kind, ident)) or {}
        if x["op"] == "add" and r:
            raise LinkError(f"the 3D has another part called {ident}: give {x['id']} another id in project.json")
        value = _moved(kind, given, match["at"], names)
        if ("levels", given.get("level")) in alone:
            value["level"] = r.get("level") or _level_at(kind, value, model)
        if x["op"] == "update" and "top" in given and r.get("endTop") is not None and given.get("endTop") is None:
            if "endTop" in given or same(r["endTop"], r["top"]):       # the 3D says a flat top twice
                value["endTop"] = value["top"]
        out.append({**x, "id": ident, **({"value": value} if "value" in x else {})})
    return out, left


# ------------------------------------------------------------------ how well two parts fit


def _run(w):
    """A wall's direction, side, middle and length on the plan."""
    (ax, az), (bx, bz) = w["a"], w["b"]
    n = math.hypot(bx - ax, bz - az) or 1e-9
    ux, uz = (bx - ax) / n, (bz - az) / n
    return ux, uz, ax * -uz + az * ux, (ax * ux + az * uz, bx * ux + bz * uz), n


def _part_of(a, b) -> float:
    """How much two spans cover of the longer one."""
    (a0, a1), (b0, b1) = sorted(a), sorted(b)
    return max(0.0, min(a1, b1) - max(a0, b0)) / (max(a1 - a0, b1 - b0) or 1e-9)


def _along(w, frame):
    """A wall's ends measured along another one, and how far it stands to the side of it."""
    ux, uz, side, _, _ = frame
    ends = [p[0] * ux + p[1] * uz for p in (w["a"], w["b"])]
    return ends, (sum(p[0] * -uz + p[1] * ux for p in (w["a"], w["b"])) / 2) - side


def _wall_cost(p, q):
    f, g = _run(p), _run(q)
    if abs(f[0] * g[1] - f[1] * g[0]) > ANGLE:
        return None
    ends, side = _along(q, f)
    tall = [(w["bottom"], max(w["top"], w.get("endTop") or w["top"])) for w in (p, q)]
    if abs(side) > OFF or _part_of(ends, f[3]) < COVER or _part_of(*tall) < COVER:
        return None
    return abs(side) + sum(abs(a - b) for a, b in zip(sorted(ends), sorted(f[3]))) / 4 + sum(abs(a - b) for a, b in zip(*tall)) / 4


def _opening_cost(p, q):
    """Both are on the same wall already, and measured along the plans' one."""
    if p["wall"] != q["wall"] or p["kind"] != q["kind"]:
        return None
    apart = abs(p["offset"] - q["offset"])
    if apart + abs(p["width"] - q["width"]) > OFF or _part_of((0, p["width"]), (0, q["width"])) < COVER:
        return None
    return apart + sum(abs(p[f] - q[f]) for f in ("width", "sill", "height")) / 3


def _extent(kind, r):
    """Spans in x and z, and the middle height."""
    if kind == "boxes":
        (x, y, z), (w, _, d) = r["center"], r["size"]
        return (x - w / 2, x + w / 2), (z - d / 2, z + d / 2), y
    pts = r["points"] if kind == "roofs" else [(x, r.get("y", 0), z) for x, z in r["polygon"]]
    xs, ys, zs = zip(*pts)
    return (min(xs), max(xs)), (min(zs), max(zs)), sum(ys) / len(ys)


def _flat_cost(kind):
    def cost(p, q):
        if kind == "boxes" and q.get("rotation"):
            return None                                 # a turned box is measured along itself
        (ax, az, ay), (bx, bz, by) = _extent(kind, p), _extent(kind, q)
        if _part_of(ax, bx) < COVER or _part_of(az, bz) < COVER or abs(ay - by) > OFF:
            return None
        return sum(abs(s - t) for s, t in zip((*ax, *az), (*bx, *bz))) / 4 + abs(ay - by)
    return cost


def _marks(r) -> str:
    return "".join(filter(str.isalnum, r["id"])).lower()


def _named(p, q) -> bool:
    """The 3D part's id ends in the plans' mark: `o1-W1` for W-1."""
    return _marks(p) in (_marks(q), re.search(r"[a-z]*\d*[a-z]?$", q["id"].lower())[0])


def _pairs(plans, model, cost, said=(), marked=False) -> tuple[dict, dict]:
    """Each part of the plans with the one part it can be, and those that could be more than one. said: pairs the
    person gave. marked: the plans print a mark on each, so a mark that names another one is a doubt."""
    found = sorted(((c, i, j) for (i, p), (j, q) in itertools.product(enumerate(plans), enumerate(model)) if (c := cost(p, q)) is not None),
                   key=lambda x: x[0])
    pairs = {i: j for i, p in enumerate(plans) for j, q in enumerate(model) if (p["id"], q["id"]) in said}
    unsure, used = {}, set(pairs.values())
    for c, i, j in found:
        if i in pairs or i in unsure or j in used:
            continue
        rivals = [(a, b) for d, a, b in found if (a == i) != (b == j) and a not in pairs and b not in used and d - c < NEAR]
        named = _named(plans[i], model[j])
        if rivals and named and not any(_named(plans[a], model[b]) for a, b in rivals):
            rivals = []
        if marked and not named:
            theirs = [q["id"] for q in model if _named(plans[i], q)]
            if theirs or any(_named(p, model[j]) for p in plans):
                unsure[i] = sorted({model[j]["id"], *theirs})
                continue
        if rivals:
            for a in {i, *(a for a, _ in rivals)}:
                unsure[a] = sorted({model[b]["id"] for _, k, b in found if k == a and b not in used})
            continue
        pairs[i] = j
        used.add(j)
    return ({plans[i]["id"]: model[j]["id"] for i, j in pairs.items()}, {plans[i]["id"]: v for i, v in unsure.items() if i not in pairs})


# ------------------------------------------------------------------ where the plans lie in the 3D


def _steps(plans, model, axis):
    """The shifts along one axis that put the most wall on wall, the best first."""
    def faces(walls):
        for w in walls:
            (ax, az), (bx, bz) = w["a"], w["b"]
            if abs((bx - ax, bz - az)[axis]) < .01 * math.hypot(bx - ax, bz - az):
                yield (ax, az)[axis], math.hypot(bx - ax, bz - az)
    seen = [(b - a, min(m, n)) for a, m in faces(plans) for b, n in faces(model) if min(m, n) > COVER * max(m, n)]
    score = {round(d, 3): sum(n for e, n in seen if abs(e - d) < NEAR) for d, _ in seen}
    out = []
    for d in sorted(score, key=lambda d: (-score[d], abs(d))):
        if all(abs(d - e) > NEAR for e in out):
            out.append(d)
    return out[:6] or [0.0]


def _walls_at(plans, model, at):
    shifted = [_moved("walls", w, [-v for v in at], {}) for w in model]
    pairs, unsure = _pairs(plans, shifted, _wall_cost)
    return pairs, unsure, {w["id"]: w for w in shifted}


def _best(plans, model, few) -> tuple:
    """The shift that puts the most wall on wall, from this many along each axis."""
    walls, length = plans["walls"], {w["id"]: _run(w)[4] for w in plans["walls"]}
    ups = sorted({round(b["y"] - a["y"], 4) for a in plans["levels"] for b in model["levels"]}, key=abs)[:6]
    x, z = (_steps(walls, model["walls"], axis)[:few] for axis in (0, 1))
    return max(itertools.product(x, ups, z), key=lambda at: sum(length[i] for i in _walls_at(walls, model["walls"], at)[0]))


def _fit(plans, model, at) -> float:
    """How much of the plans finds its pair there: feet of wall, and the doors and windows on them."""
    m = _Match(plans, {k: model[k] for k in ("levels", "walls", "openings")}, at=at)
    m.run()
    return sum(_run(w)[4] for w in plans["walls"] if w["id"] in m.match["ids"]["walls"]) + 3 * len(m.match["ids"]["openings"])


def _other_way(plans, model, at) -> bool:
    """The 3D fits better turned or mirrored. The outer walls of a plain house lie on each other either way."""
    fit = _fit(plans, model, at) * 1.1
    for swap, x, z in itertools.product((False, True), (1, -1), (1, -1)):
        if (swap, x, z) == (False, 1, 1):
            continue

        def turned(p):
            return [x * p[swap], z * p[not swap]]
        other = {**model, "walls": [{**w, "a": turned(w["a"]), "b": turned(w["b"])} for w in model["walls"]]}
        if _fit(plans, other, _best(plans, other, 2)) > fit:
            return True
    return False


def _place(plans, model) -> list:
    """Where the plans' zero point is in the 3D."""
    walls = plans["walls"]
    at = list(_best(plans, model, 6))
    pairs, unsure, there = _walls_at(walls, model["walls"], at)
    known = {w["id"]: _run(w)[4] for w in walls if ".end-" not in w["id"]}      # a gable end is often drawn another way
    if sum(n for i, n in known.items() if i in pairs or i in unsure) < ENOUGH * sum(known.values()) or _other_way(plans, model, at):
        raise LinkError("the walls of this 3D do not lie on the walls of these plans, so its parts cannot be paired. It is a 3D of "
                        "other plans, or it is turned or mirrored. Send the 3D of these plans instead: permitkit model3d export")
    apart = {0: [], 1: []}
    for w in walls:
        ux, uz, *_ = frame = _run(w)
        if w["id"] in pairs and min(abs(ux), abs(uz)) < .01:
            apart[0 if abs(uz) > .5 else 1].append(_along(there[pairs[w["id"]]], frame)[1] * (-uz if abs(uz) > .5 else ux))
    for k, axis in ((0, 0), (1, 2)):
        if apart[k]:
            at[axis] += median(apart[k])
    return [round(v, 6) + 0.0 for v in at]


# ------------------------------------------------------------------ line the 3D up with the plans


class _Match:
    def __init__(self, plans, model, keep_plans=(), said=(), first=None, at=None):
        self.plans, self.model, self.keep, self.said = plans, model, set(keep_plans), {tuple(x) for x in said}
        self.first = as_read = index(first or {})
        self.start = {}                                 # by wall: how far its first end now stands past the plans' one
        # A part nobody changed since CrossBeam read it holds a reading of the plans, so the plans know better.
        self.new = set(index(model)) - set(as_read) if first else set()
        self.untouched = {k for k, r in index(model).items() if k in as_read and not _differs(k[0], as_read[k], r)}
        self.match = {"ids": {}, "at": at or _place(plans, model), "no_pair": {}, "only_3d": {}, "shape": {}}
        self.unsure, self.ask = {}, []

    def pair(self, kind, cost, rows=None):
        rows = self.now[kind] if rows is None else rows
        pairs, unsure = _pairs(self.plans.get(kind) or [], rows, cost, self.said, kind == "openings")
        self.match["ids"][kind] = pairs
        self.keep |= {i for i, j in pairs.items() if (kind, j) in self.untouched}
        self.unsure.update(unsure)
        self.match["no_pair"][kind] = [r["id"] for r in self.plans.get(kind) or [] if r["id"] not in pairs]
        return {i: next(r for r in rows if r["id"] == j) for i, j in pairs.items()}

    def settle(self, ident, field, plans, now, near=NEAR, says=None):
        """What one number of the 3D becomes: the plans' when it is close, or when the person said the plans are right."""
        if abs(plans - now) <= near or self.kept(ident):
            return plans
        return self.question(ident, field, round(plans, 3), says or round(now, 3)) or now

    def kept(self, ident) -> bool:
        return ident in self.keep or "all" in self.keep

    def question(self, ident, field, plans, now):
        self.ask.append({"id": ident, "field": field, "plans": plans, "3d": now})

    def word(self, ident, field, p, q):
        """A name or a kind of door, which is never a little off."""
        if same(p.get(field), q.get(field)) or self.kept(ident):
            return p.get(field)
        return self.question(ident, field, p.get(field), q.get(field)) or q.get(field)

    def wall(self, p, q):
        """One wall in the plans' direction. Its ends follow the plans when only the corner is drawn another way."""
        ux, uz, _, ends, _ = frame = _run(p)
        (e0, e1), side = _along(q, frame)
        if abs(abs(e1 - e0) - _run(q)[4]) > NEAR:       # turned by hand: `import` says what the plans can take
            if not self.kept(p["id"]):
                self.question(p["id"], "direction", "as drawn", "turned")
                return {**q, "level": p["level"]}, lambda offset: offset
            return {**q, **{f: p.get(f) for f in ("a", "b", "level", "bottom", "top", "endTop", "thickness")}}, lambda offset: offset
        turned = e0 > e1
        lo, hi = sorted((e0, e1))
        read = self.first.get(("walls", q["id"]))
        by_hand = read and any(not same(read[f], self.raw["walls", q["id"]][f]) for f in "ab")      # its ends are no reading any more
        corner = NEAR if by_hand else max(p["thickness"], q["thickness"]) + NEAR
        east, south = -uz * side, ux * side
        way = ("east" if east > 0 else "west") if abs(east) > abs(south) else ("south" if south > 0 else "north")
        s = self.settle(p["id"], "place", 0.0, side, says=f"{abs(side):.2f} ft further {way}")
        lo, hi = (self.settle(p["id"], f, a, b, corner) for f, a, b in (("start", ends[0], lo), ("end", ends[1], hi)))
        self.start[p["id"]] = lo - ends[0]
        foot = [p["a"][0] - ux * ends[0] - uz * s, p["a"][1] - uz * ends[0] + ux * s]
        tops = [q["top"], q["top"] if q.get("endTop") is None else q["endTop"]]
        tops = tops[::-1] if turned else tops
        top, end = (self.settle(p["id"], f, a, b) for f, a, b in zip(("top", "endTop"), (p["top"], p.get("endTop") or p["top"]), tops))
        out = {**q, "a": [foot[0] + ux * lo, foot[1] + uz * lo], "b": [foot[0] + ux * hi, foot[1] + uz * hi], "level": p["level"],
               "bottom": self.settle(p["id"], "bottom", p["bottom"], q["bottom"]), "top": top, "endTop": None if same(top, end) else end,
               "thickness": self.settle(p["id"], "thickness", p["thickness"], q["thickness"])}
        # Where an opening on the old wall is on this one.
        return out, lambda offset: (e0 - offset if turned else e0 + offset) - lo

    def opening(self, p, q):
        """Measured from the end of its wall as that wall is now, so it stays where it is when only the wall got longer."""
        place = p["offset"] - self.start.get(p["wall"], 0.0)
        if p["wall"] != q["wall"]:                      # moved to another wall by hand
            if not self.kept(p["id"]):
                self.question(p["id"], "wall", p["wall"], q["wall"])
                return q
            return {**q, **{f: p.get(f) for f in PLAN_FIELDS["openings"]}, "offset": place}
        return {**q, "level": p["level"], **{f: self.word(p["id"], f, p, q) for f in ("kind", "sliding")},
                "offset": self.settle(p["id"], "offset", place, q["offset"]),
                **{f: self.settle(p["id"], f, p[f], q[f]) for f in ("width", "sill", "height")}}

    def flat(self, kind, p, q):
        """A slab, roof or room: the plans' outline when every corner is close."""
        f = "points" if kind == "roofs" else "polygon"
        far = max(min(math.dist(a, b) for b in q[f]) for a in p[f])
        back = max(min(math.dist(a, b) for b in p[f]) for a in q[f])
        out = {**q, "level": p["level"]}
        if kind == "rooms":
            if max(far, back) > OFF:
                self.match["shape"].setdefault(kind, []).append(p["id"])
            return {**out, f: p[f], "name": self.word(p["id"], "name", p, q)}
        if self.settle(p["id"], "corners", 0.0, max(far, back)) == 0:
            out[f] = p[f]
        for k in ("y", "thickness"):
            if k in p:
                out[k] = self.settle(p["id"], k, p[k], q[k])
        return out

    def box(self, p, q):
        out = {**q, "level": p["level"]}
        for f in ("center", "size"):
            out[f] = [self.settle(p["id"], f"{f} {axis}", a, b) for axis, a, b in zip("xyz", p[f], q[f])]
        if q.get("outline"):
            self.match["shape"].setdefault("boxes", []).append(p["id"])
        return out

    def run(self):
        plans, raw, match = self.plans, self.model, self.match
        self.raw = index(raw)
        self.now = {k: [_moved(k, r, [-v for v in match["at"]], {}) for r in raw.get(k) or []] for k in KINDS}
        done: dict = {k: {} for k in KINDS}
        levels = self.pair("levels", lambda p, q: abs(p["y"] - q["y"]) if abs(p["y"] - q["y"]) < 3 else None)
        done["levels"] = {i: {**q, "y": self.settle(i, "y", next(r["y"] for r in plans["levels"] if r["id"] == i), q["y"])} for i, q in levels.items()}
        by_id = {k: {r["id"]: r for r in plans.get(k) or []} for k in KINDS}
        along = {}
        for i, q in self.pair("walls", _wall_cost).items():
            done["walls"][i], along[q["id"]] = self.wall(by_id["walls"][i], q)
        wall_of = {j: i for i, j in match["ids"]["walls"].items()}
        on = [{**r, "wall": wall_of[r["wall"]], "offset": along[r["wall"]](r["offset"])} for r in self.now["openings"] if r["wall"] in wall_of]
        for i, q in self.pair("openings", _opening_cost, on).items():
            done["openings"][i] = self.opening(by_id["openings"][i], q)
        for kind in ("slabs", "roofs", "rooms"):
            for i, q in self.pair(kind, _flat_cost(kind)).items():
                done[kind][i] = self.flat(kind, by_id[kind][i], q)
        for i, q in self.pair("boxes", _flat_cost("boxes")).items():
            done["boxes"][i] = self.box(by_id["boxes"][i], q)
        self.leftovers()
        return self.edits(done, on)

    def since(self, was) -> list:
        """Parts that had a pair in the first reading and have none now: a person took them out, or put them on a wall that has
        no pair. `import` brings the first to the plans and lists the second. Returns the edits that put back what the plans keep."""
        plans, back, none = index(self.plans), [], self.match["no_pair"]
        for (kind, i), j in was.items():
            if i not in none[kind]:
                continue
            none[kind].remove(i)
            r, now = plans[kind, i], self.raw.get((kind, j))
            if now:
                self.match["only_3d"][kind].remove(j)
            if now or self.kept(i):
                self.match["ids"][kind][i] = j
            if self.kept(i):
                back.append(_edit("update" if now else "add", kind, r, PLAN_FIELDS[kind]))
            else:
                self.question(i, "wall" if now else "the part", r["wall"] if now else "there", now["wall"] if now else "taken out")
        return outward(_in_order(back), self.match, self.model)[0]

    def leftovers(self):
        """Parts of the 3D with no pair. A box is furniture. The rest is a reading of its own, unless a person added it since:
        that one is new work, and `import` brings it to the plans."""
        for kind in KINDS:
            paired = set(self.match["ids"][kind].values())
            alone = [r["id"] for r in self.model.get(kind) or [] if r["id"] not in paired]
            if kind not in ("boxes", "levels"):
                self.match["only_3d"][kind] = [i for i in alone if (kind, i) not in self.new]

    def edits(self, done, on):
        """What the 3D has to take over, in its own ids and places."""
        match, out = self.match, []
        held = inward(self.model, {**match, "shape": {}}, {})
        have = index(held)
        for kind in KINDS:
            for i, r in done[kind].items():
                fields = _differs(kind, have[kind, i], r)
                if i in match["shape"].get(kind, ()):
                    fields = [f for f in fields if f not in ("polygon", "outline")]
                if fields:
                    out.append(_edit("update", kind, {**r, "id": i}, fields))
        edits, _ = outward(_in_order(out), match, self.model)
        # An opening that only the 3D has stays where it is when its wall gets another end.
        paired = set(match["ids"]["openings"].values())
        for r in on:
            if r["id"] not in paired and not same(r["offset"], self.raw["openings", r["id"]]["offset"]):
                edits.append(_edit("update", "openings", r, ["offset"]))
        for x in edits:
            _keep_source(x, self.raw[x["kind"], x["id"]])
        return edits


def _keep_source(x, r):
    """CrossBeam drops where a size came from when an edit moves the part. These edits move it onto the same plans, so it stays."""
    value = x["value"]
    resized = any(abs(value[f] - r[f]) > NEAR for f in ("width", "height") if isinstance(value.get(f), (int, float)))
    value.update({f: r[f] for f in ("sizes", "clear") if r.get(f) is not None and f not in value and not (f == "clear" and resized)})


def _asked(rows) -> list:
    """One question for every part that differs in the same way, such as a floor that is 2 inches higher in the 3D."""
    out: dict = {}
    for x in rows:
        field = "top" if x["field"] == "endTop" else x["field"]
        ids = out.setdefault((field, x["plans"], x["3d"]), {"parts": [], "field": field, "plans": x["plans"], "3d": x["3d"]})["parts"]
        if x["id"] not in ids:
            ids.append(x["id"])
    return list(out.values())


def find(plans, model, keep_plans=(), said=(), first=None) -> tuple[dict, list, dict]:
    """(what project.json keeps as model3d.match, the edits that line the 3D up, the report).

    plans        the 3D of project.json
    model        the 3D there is, with ids of its own
    keep_plans   parts where the plans are right and the 3D is not, or "all": an answer to `ask`
    said         (id in project.json, id in the 3D): pairs the person gave, an answer to `unsure`
    first        the 3D as CrossBeam first read it, so only what a person changed since is asked"""
    said, was = [tuple(x) for x in said], {}
    if first:                                           # a person may have changed a part a lot, so the pairs come from the first reading
        read = _Match(plans, first, said=said)
        read.run()
        was = {(k, i): j for k, ids in read.match["ids"].items() for i, j in ids.items()}
    unknown = set(keep_plans) - {i for _, i in index(plans)} - {"all"}
    if unknown:
        raise LinkError(f"project.json has no part {', '.join(sorted(unknown))}")
    m = _Match(plans, model, keep_plans, [*said, *((i, j) for (_, i), j in was.items())], first, read.match["at"] if first else None)
    edits = m.run()
    edits += m.since(was)
    lost = [f"{a}={b}" for a, b in said if all(ids.get(a) != b for ids in m.match["ids"].values())]
    if lost:
        raise LinkError(f"no such pair: {', '.join(lost)}. A door or window pairs only when its wall does, so pair the wall first")
    match = {k: {kind: v for kind, v in x.items() if v} if isinstance(x, dict) else x for k, x in m.match.items()}
    match["seen"] = seen(first or model, match)
    match["lines_up"] = waiting(edits, model)
    lined = {(x["kind"], x["id"]) for x in edits}
    ours = {(k, j): i for k, ids in match["ids"].items() for i, j in ids.items()}
    furniture = len(model.get("boxes") or []) - len(match["ids"].get("boxes", {}))
    report = {"paired": {k: len(v) for k, v in match["ids"].items()},
              "ask": _asked(m.ask), "unsure": m.unsure,
              "not_in_3d": {k: [i for i in v if i not in m.unsure] for k, v in match["no_pair"].items() if set(v) - set(m.unsure)},
              "only_in_3d": {k: v for k, v in match["only_3d"].items() if k not in FOLLOWS},
              "by_hand": by_hand(model, match), "added_since": [i for kind, i in sorted(m.new) if kind != "boxes"], "furniture": furniture}
    if first:                                           # a change by hand of less than 2 inches reads as a reading
        changed = (lined - m.untouched) & set(index(first)) & set(ours)
        report["small_changes_undone"] = sorted({ours[k] for k in changed} - {x["id"] for x in m.ask})
    return match, edits, report
