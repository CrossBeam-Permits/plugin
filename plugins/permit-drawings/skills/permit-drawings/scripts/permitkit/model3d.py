"""Plans and elevations drawn from the parts in `model3d`, so no sheet types a place.

`model3d.elements` in project.json lists the walls (with their openings), slabs,
roofs and boxes of the building. These calls draw them on a sheet. A door that is
added, moved or taken out in project.json is added, moved or taken out on every
sheet that uses them, and CrossBeam's 3D model comes from the same list (link3d.py).

    from permitkit import model3d
    model3d.walls(v)                                  # every wall, door, window and tag in plan
    model3d.wall_dims(v, "S", at=-40, ext_from=-5)    # the string of openings along one wall
    model3d.elevation(v, "S")                         # the openings of one wall, seen from outside
    model3d.box(p, "TUB")                             # x0, y0, x1, y1 of a box, for a fixture symbol

An opening may say how it is drawn: `swing` (N, S, E or W) and `hinge` (start or
end, along the wall's run) for a door, `operation` (XO, OX, casement, fixed,
single-hung, double-hung) for a window.
"""
from __future__ import annotations

from . import arch, pens
from .display import WHITE, LayoutError
from .symbols import opening_tag

#: Default materials: name -> (hex colour, swatch label). project.json
#: model3d.materials adds to or overrides these.
MATERIALS = {
    "stucco": ("#e6dcc6", "STUCCO"),
    "siding": ("#d8d1bf", "SIDING"),
    "trim": ("#f6f4ee", "TRIM, WHITE"),
    "roof": ("#5d646d", "ROOFING"),
    "glass": ("#9dc1d6", "GLASS"),
    "door": ("#7a5236", "DOOR"),
    "concrete": ("#cdc8bd", "CONCRETE"),
    "grass": ("#b7c99c", "LAWN"),
    "ground": ("#ddd6c5", "GRADE"),
    "wood_floor": ("#c9a06c", "WOOD FLOOR"),
    "tile": ("#dcd8cf", "TILE"),
    "drywall": ("#f1ede4", "PAINTED GYPSUM BOARD"),
    "ceiling": ("#f7f5ef", "CEILING, PAINTED"),
    "cabinet": ("#efe5cb", "CABINETS"),
    "counter": ("#e4e2dd", "COUNTERTOP"),
    "steel": ("#c4c8cc", "STAINLESS STEEL"),
    "appliance": ("#d3d6d9", "APPLIANCE"),
    "dark": ("#3b3e42", "DARK METAL"),
    "wood": ("#b27e4f", "WOOD"),
    "fixture": ("#f6f6f2", "FIXTURE, WHITE"),
    "plate": ("#f8f8f4", "DEVICE PLATE"),
    "cut": ("#6f6f6f", "CUT WALL"),
}
_REQUIRED = {"box": ("x", "y", "z", "w", "d", "h"), "slab": ("x0", "y0", "x1", "y1", "z", "t"),
             "wall": ("x0", "y0", "x1", "y1", "t", "z", "h"),
             "roof": ("x0", "y0", "x1", "y1", "z", "pitch", "overhang"),
             "member": ("x0", "y0", "z0", "x1", "y1", "z1", "w", "d"), "device": ("x", "y", "z")}
_RUN = {d: name for name, d in arch.DIRS.items()}


# ------------------------------------------------------------------ the parts


def elements(project, kind: str | None = None) -> list[dict]:
    """The elements that stand after the work: everything not marked demo."""
    return [e for e in (project.data.get("model3d") or {}).get("elements", [])
            if e.get("action") != "demo" and (kind is None or e["kind"] == kind)]


def num(project, ref):
    """The Value behind a '$key' reference or an inline Value."""
    return project.lookup(ref) if isinstance(ref, str) else project.dim(ref)


def _wall(project, wall: str) -> dict:
    for e in elements(project, "wall"):
        if e["id"] == wall:
            return e
    raise LayoutError(f"no wall {wall!r} in model3d.elements")


def wall_openings(project, element: dict) -> list[dict]:
    """The openings that stand in a wall element, along its run: `item` (the entry in
    `openings`) and the Values `offset`, `width`, `height`, `sill` (None when not given)."""
    out = []
    for o in element.get("openings", []):
        item = project.item("openings", o["ref"]) if o.get("ref") else {"id": o["id"], "type": o.get("kind", "door")}
        if item.get("action") == "demo":
            continue
        row = {"item": item}
        for f in ("offset", "width", "height", "sill"):
            ref = o.get(f) if o.get(f) is not None else item.get(f)
            row[f] = None if ref is None else num(project, ref)
        for f in ("offset", "width"):
            if row[f] is None:
                raise LayoutError(f"model3d wall {element['id']}: opening {item['id']} has no {f}")
        out.append(row)
    return sorted(out, key=lambda r: float(r["offset"]))


def box(project, ident: str):
    """x0, y0, x1, y1 of a box in plan, or None when it is no longer in the file."""
    e = next((e for e in elements(project, "box") if e["id"] == ident), None)
    if e is None:
        return None
    x, y, w, d = (float(num(project, e[f])) for f in "xywd")
    return x, y, x + w, y + d


def _run(project, e):
    """Start point, run direction and length of a wall that runs with an axis."""
    x0, y0, x1, y1 = (float(num(project, e[f])) for f in ("x0", "y0", "x1", "y1"))
    dx, dy = x1 - x0, y1 - y0
    if (abs(dx) > 1e-6) == (abs(dy) > 1e-6):
        raise LayoutError(f"model3d wall {e['id']} does not run N, S, E or W. Draw it in the sheet script and "
                          f"leave it out here: skip=({e['id']!r},)")
    length = abs(dx) + abs(dy)
    return (x0, y0), (round(dx / length), round(dy / length)), length


def _body(e, a) -> str:
    side = e.get("body", "left")
    return {"left": _RUN[(-a[1], a[0])], "right": _RUN[(a[1], -a[0])]}.get(side, side)


# ------------------------------------------------------------------ on a sheet


def walls(view, shell=(), skip=(), tag_out: float | None = 14.0) -> dict:
    """Every wall of `model3d` in plan, with its doors, windows and tags.

    shell    ids of walls whose fill is already drawn (by arch.Shell): only their openings are drawn.
    skip     ids of walls the sheet script draws itself.
    tag_out  real inches from the wall face to the opening tag; None draws no tags.
    Returns {wall id: arch.Wall}.
    """
    p, done = view.project, {}
    for e in elements(p, "wall"):
        if e["id"] in skip:
            continue
        start, a, length = _run(p, e)
        w = arch.Wall(view, start, _RUN[a], length, num(p, e["t"]), _body(e, a), action=e.get("action", "existing"),
                      draw=e["id"] not in shell)
        inside = _RUN[tuple(-k for k in w.n)]
        for o in wall_openings(p, e):
            item, at = o["item"], (o["offset"], o["width"])
            kind = item["type"]
            if kind in ("window", "slider", "bypass", "cased", "overhead"):
                getattr(w, kind)(*at)
            elif kind == "bifold":
                w.bifold(*at, swing=item.get("swing", inside))
            else:
                w.door(*at, swing=item.get("swing", inside), hinge=item.get("hinge", "start"))
            if tag_out is not None:
                # Outside of an existing shell; on the open side of a partition.
                depth = w.th + tag_out if e["id"] in shell else -tag_out
                opening_tag(view, w.pt(float(at[0]) + float(at[1]) / 2, depth), item.get("mark") or item["id"])
        done[e["id"]] = w
    return done


def elevation(view, wall: str, left=None, tags: bool = True) -> dict:
    """The doors and windows of an outside wall, seen from outside, with their tags.

    The view's x = 0 is the left end as seen and y is the project's z. `left` is the real
    coordinate of that left end (x for a N or S wall, y for an E or W wall); default the
    end of the wall itself. Give it when the wall stops short of the building corner.
    Returns {opening id: (x0, sill, x1, head)} on the view, for a dimension beside one.
    """
    p = view.project
    e = _wall(p, wall)
    start, a, length = _run(p, e)
    along = 0 if a[0] else 1
    body = _body(e, a)
    sign = 1 if body in "SE" else -1                       # seen from outside, does the axis run left to right?
    ends = (start[along], start[along] + a[along] * length)
    left = (min(ends) if sign > 0 else max(ends)) if left is None else float(left)
    base, at = float(num(p, e["z"])), {}
    for o in wall_openings(p, e):
        item, w = o["item"], float(o["width"])
        if o["height"] is None:
            raise LayoutError(f"opening {item['id']} needs a height to be drawn in elevation")
        h, sill = float(o["height"]), base + (float(o["sill"]) if o["sill"] is not None else 0.0)
        near = start[along] + a[along] * float(o["offset"])
        far = near + a[along] * w
        x = min(sign * (near - left), sign * (far - left))
        hinge_at_start = item.get("hinge", "start") == "start"
        hinge = "left" if hinge_at_start == (a[along] == sign) else "right"
        kind, tag_y = item["type"], sill + h / 2
        if kind == "window":
            arch.elev_window(view, x, sill, w, h, kind=item.get("operation", "XO"), hinge=hinge)
            tag_y = sill - 12
        elif kind == "slider":
            arch.elev_slider(view, x, w, h, sill=sill)
        elif kind in ("overhead", "cased"):
            view.rect(x, sill, x + w, sill + h, fill=WHITE, **pens.kw("object"))
            for k in (1, 2, 3) if kind == "overhead" else ():
                view.line(x, sill + h * k / 4, x + w, sill + h * k / 4, **pens.kw("fine"))
        else:
            arch.elev_door(view, x, w, h, hinge=hinge, sill=sill)
        if tags:
            opening_tag(view, (x + w / 2, tag_y), item.get("mark") or item["id"])
        at[item["id"]] = (x, sill, x + w, sill + h)
    return at


def wall_dims(view, wall: str, at: float, ext_from=None, between=None, side: int = 1):
    """One closed string along a wall: wall, opening, wall, opening, wall.

    between  two '$key' references where the string starts and ends (default the ends of the
             wall), for a string that runs between inside faces: ("$zero", "$int_w").
    at, ext_from, side  as in annot.dim_chain.
    The wall pieces are worked out from the openings, so the string closes after any change.
    """
    from .annot import dim_chain
    p = view.project
    e = _wall(p, wall)
    start, a, _ = _run(p, e)
    along = 0 if a[0] else 1
    first, last = (num(p, e["xy"[along] + n]) for n in "01")
    up = a[along] > 0
    lo, hi = (first, last) if up else (last, first)
    if between:
        lo, hi = (num(p, r) for r in between)
    rows = wall_openings(p, e)
    if not up:
        rows.reverse()
    segs, prev = [], None

    def piece(expr, where):
        val = expr if not isinstance(expr, str) else p.calc(expr)
        if float(val) < -1e-6:
            raise LayoutError(f"wall {wall}: {where} overlap or run past the end of the string ({float(val):g} in.)")
        if float(val) > 1e-6:
            segs.append(val)

    for o in rows:
        off, w, name = o["offset"].key, o["width"].key, o["item"]["id"]
        if prev is None:
            if up:
                piece(o["offset"] if lo is first else f"{first.key} + {off} - {lo.key}", name)
            else:
                piece(f"{first.key} - {off} - {w} - {lo.key}", name)
        else:
            q = prev["offset"].key
            piece(f"{off} - {q} - {prev['width'].key}" if up else f"{q} - {off} - {w}", f"{prev['item']['id']} and {name}")
        segs.append(o["width"])
        prev = o
    if prev is None:
        piece(f"{hi.key} - {lo.key}", "its ends")
    elif up:
        piece(f"{hi.key} - {first.key} - {prev['offset'].key} - {prev['width'].key}", prev["item"]["id"])
    else:
        piece(f"{hi.key} - {first.key} + {prev['offset'].key}", prev["item"]["id"])
    return dim_chain(view, segs, start=float(lo), at=at, axis="xy"[along], ext_from=ext_from, side=side)


# ------------------------------------------------------------------ checks on project.json (called by model.py)


def model3d_issues(project) -> list:
    """(severity, code, where, message) for the model3d block."""
    m = project.data.get("model3d")
    if not m:
        return []
    out = []
    names = set(MATERIALS) | set((m.get("materials") or {}).keys())
    seen = set()
    openings = {o["id"] for o in project.data.get("openings", [])}
    for e in m.get("elements", []):
        where = f"model3d.{e['id']}"
        if e["id"] in seen:
            out.append(("error", "model3d-duplicate", where, "element id appears more than once"))
        seen.add(e["id"])
        for f in _REQUIRED.get(e["kind"], ()):
            if f not in e:
                out.append(("error", "model3d-field", where, f"a {e['kind']} needs {f!r}"))
        for f in ("material", "inner", "wall_material", "fascia_material"):
            if e.get(f) and e[f] not in names:
                out.append(("error", "model3d-material", where,
                            f"material {e[f]!r} is not a default material or in model3d.materials"))
        for o in e.get("openings", []):
            if o.get("ref") and o["ref"] not in openings:
                out.append(("error", "model3d-opening", where, f"opening ref {o['ref']!r} is not in openings"))
            if not o.get("ref") and not o.get("id"):
                out.append(("error", "model3d-opening", where, "an opening needs a ref or an id"))
        a = e.get("assumed")
        if a and a.get("fv") and a["fv"] not in project.fv:
            out.append(("error", "unknown-fv", where, f"fv tag {a['fv']} is not in field_verify"))
    cams = set()
    for c in m.get("cameras", []):
        where = f"model3d.cameras.{c['id']}"
        if c["id"] in cams:
            out.append(("error", "model3d-duplicate", where, "camera id appears more than once"))
        cams.add(c["id"])
        if c.get("type") == "perspective" and (not c.get("eye") or not c.get("target")):
            out.append(("error", "model3d-camera", where, "a perspective camera needs eye and target"))
        for h in c.get("hide", []):
            if h not in seen:
                out.append(("warning", "model3d-camera", where, f"hide names no element {h!r}"))
        for h in c.get("fit", []):
            if h not in seen:
                out.append(("error", "model3d-camera", where, f"fit names no element {h!r}"))
        if c.get("fit") and c.get("type") == "perspective":
            out.append(("warning", "model3d-camera", where, "fit applies to axon cameras only"))
    return out
