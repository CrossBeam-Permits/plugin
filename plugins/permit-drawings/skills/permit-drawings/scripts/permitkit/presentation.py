"""Presentation model: the same 3D model as the sheets, dressed for the owner's buyer.

The sheets' 3D views (render3d.py) are plain on purpose: a plan checker wants flat colour and
clean lines. A homeowner deciding whether to buy the project wants real light, real materials,
furniture and a garden. This module takes the faces render3d.py already builds from
`model3d` and writes one self-contained web page, `presentation.html`, that draws them with
textures, sun and sky, soft shadows, furniture and planting.

Two files feed it:

- `project.json` `model3d`: the building. Geometry is never retyped here, so the
  presentation and the sheets cannot drift. A wall that moves in project.json moves in both.
- `presentation.json` beside project.json (optional): the look only. Finishes per material,
  furniture and site props, time of day. It holds nothing a sheet prints and the kit never
  reads it for a sheet, so a sofa placed for a picture can never reach a drawing.

The page is a review and sales aid, never a drawing. It prints CONCEPT on screen, and a still
saved from it is a `kind: "concept"` image if it ever goes on a sheet (images-and-finishes.md).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

from . import render3d as r3

HERE = os.path.dirname(os.path.abspath(__file__))
VIEWER = os.path.join(HERE, "data", "presentation.html")

FORMAT = 1

#: Finishes the viewer can draw (data/presentation.html FINISHES). A material with no
#: finish in presentation.json gets DEFAULT_FINISH for its name, else a plain painted surface.
FINISHES = (
    "paint", "satin_paint", "stucco", "smooth_stucco", "lap_siding", "board_batten", "shingle_siding",
    "brick", "stone", "asphalt_shingle", "standing_seam", "clay_tile", "concrete", "pavers", "gravel",
    "lawn", "soil", "deck", "oak_plank", "walnut_plank", "tile", "large_tile", "marble", "quartz",
    "porcelain", "brushed_steel", "black_metal", "glass", "wood", "wood_door",
)

DEFAULT_FINISH = {
    "stucco": "stucco", "siding": "lap_siding", "trim": "satin_paint", "roof": "asphalt_shingle",
    "glass": "glass", "door": "wood_door", "concrete": "concrete", "grass": "lawn", "ground": "soil",
    "wood_floor": "oak_plank", "tile": "tile", "drywall": "paint", "ceiling": "paint",
    "cabinet": "satin_paint", "counter": "quartz", "steel": "brushed_steel", "appliance": "brushed_steel",
    "dark": "black_metal", "wood": "wood", "fixture": "porcelain", "plate": "satin_paint", "cut": "paint",
}

#: Furniture and site props the viewer can place (presentation.html PROPS). Sizes are typical, in inches.
PROPS = (
    "bed", "bed_king", "nightstand", "dresser", "sofa", "armchair", "coffee_table", "tv_console",
    "dining_set", "bar_stools", "rug", "floor_lamp", "pendant", "plant", "tub", "toilet", "vanity",
    "shower", "washer_dryer", "desk", "bookshelf", "wardrobe", "patio_set", "lounge_chair", "grill",
    "tree", "shrub", "hedge", "planter", "car",
)

TIMES = ("day", "golden", "dusk", "night")
FACES = ("N", "E", "S", "W")


class PresentationError(ValueError):
    """presentation.json is malformed, or the project has nothing to present."""


# ------------------------------------------------------------------ the look


def load_look(project_dir: str) -> dict:
    """presentation.json beside project.json, checked; {} when there is none."""
    path = os.path.join(project_dir, "presentation.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            look = json.load(fh)
    except json.JSONDecodeError as exc:
        raise PresentationError(f"presentation.json is not valid JSON: {exc}") from None
    return check_look(look)


def _num(where, v, errs):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        errs.append(f"{where} must be a number of inches")


def check_look(look) -> dict:
    """Validate presentation.json. Raises PresentationError listing every problem."""
    errs: list[str] = []
    if not isinstance(look, dict):
        raise PresentationError("presentation.json must be an object")
    known = {"title", "time", "materials", "props", "site", "cameras"}
    for k in look:
        if k not in known:
            errs.append(f"unknown key {k!r} (known: {', '.join(sorted(known))})")
    if "time" in look and look["time"] not in TIMES:
        errs.append(f"time must be one of {', '.join(TIMES)}")
    for key, kind in (("materials", dict), ("props", list), ("site", dict), ("cameras", list)):
        if key in look and not isinstance(look[key], kind):
            errs.append(f"{key} must be {'an object' if kind is dict else 'a list'}")
            look = {k: v for k, v in look.items() if k != key}
    for name, spec in (look.get("materials") or {}).items():
        if not isinstance(spec, dict):
            errs.append(f"materials.{name} must be an object")
            continue
        if "finish" in spec and spec["finish"] not in FINISHES:
            errs.append(f"materials.{name}.finish {spec['finish']!r} is not one of {', '.join(FINISHES)}")
        if "rgb" in spec and not (isinstance(spec["rgb"], str) and len(spec["rgb"]) == 7 and spec["rgb"][0] == "#"):
            errs.append(f"materials.{name}.rgb must look like #a1b2c3")
    for i, p in enumerate(look.get("props") or []):
        where = f"props[{i}]"
        if not isinstance(p, dict):
            errs.append(f"{where} must be an object")
            continue
        if p.get("type") not in PROPS:
            errs.append(f"{where}.type {p.get('type')!r} is not one of {', '.join(PROPS)}")
        for f in ("x", "y"):
            if f not in p:
                errs.append(f"{where} needs {f} (inches, project axes)")
            else:
                _num(f"{where}.{f}", p[f], errs)
        for f in ("z", "w", "d", "h", "rot"):
            if f in p:
                _num(f"{where}.{f}", p[f], errs)
        if "faces" in p and p["faces"] not in FACES:
            errs.append(f"{where}.faces must be one of {', '.join(FACES)}")
    site = look.get("site") or {}
    if not isinstance(site.get("pads", []), list):
        errs.append("site.pads must be a list")
        site = {k: v for k, v in site.items() if k != "pads"}
    if "ground" in site and site["ground"] not in FINISHES:
        errs.append(f"site.ground {site['ground']!r} is not one of {', '.join(FINISHES)}")
    for i, pad in enumerate(site.get("pads") or []):
        where = f"site.pads[{i}]"
        if not isinstance(pad, dict):
            errs.append(f"{where} must be an object")
            continue
        for f in ("x0", "y0", "x1", "y1"):
            if f not in pad:
                errs.append(f"{where} needs {f}")
            else:
                _num(f"{where}.{f}", pad[f], errs)
        if pad.get("finish") not in FINISHES:
            errs.append(f"{where}.finish {pad.get('finish')!r} is not one of {', '.join(FINISHES)}")
    for i, cam in enumerate(look.get("cameras") or []):
        where = f"cameras[{i}]"
        if not isinstance(cam, dict) or not cam.get("id"):
            errs.append(f"{where} needs an id")
            continue
        for f in ("eye", "target"):
            v = cam.get(f)
            if not (isinstance(v, list) and len(v) == 3):
                errs.append(f"{where}.{f} must be [x, y, z] in inches")
    if errs:
        raise PresentationError("presentation.json: " + "; ".join(errs))
    return look


# ------------------------------------------------------------------ the scene


def _r(v, nd=3):
    return round(float(v), nd)


def _cameras(scene: r3.Scene, project) -> list[dict]:
    """model3d cameras with their eye points resolved. Axons become orbit views by bearing."""
    out = []
    for ident, spec in scene.cameras.items():
        cam = {"id": ident, "type": spec.get("type", "axon"), "hide": list(spec.get("hide", ()))}
        if cam["type"] == "perspective":
            for key in ("eye", "target"):
                cam[key] = [_r(r3._resolve(project, c)) for c in spec[key]]
            cam["lens"] = float(spec.get("lens", 24.0))
        else:
            cam["azimuth"] = float(spec.get("azimuth", 225.0))
            cam["elevation"] = float(spec.get("elevation", 30.0))
            cam["fit"] = list(spec.get("fit", ()))
        out.append(cam)
    return out


def scene_data(project, look: dict | None = None) -> dict:
    """Everything the viewer draws: faces from render3d.py, cameras, sun, the look."""
    if not (project.data.get("model3d") or {}).get("elements"):
        raise PresentationError(
            "project.json has no model3d elements. Build the model first (references/3d-views.md section 2): "
            "the presentation draws the same model as the sheets.")
    look = look or {}
    sc = r3.Scene.from_project(project)
    elements, lo, hi = [], None, None
    for el in sc.elements:
        faces = []
        for f in el.faces:
            # The kit draws a roof's underside in the roofing colour (no one sees it on a sheet). Inside
            # the presentation it is the ceiling of a vaulted room, so it gets the ceiling finish.
            mat = "ceiling" if el.kind == "roof" and f.n[2] < -0.2 and f.mat == el.material else f.mat
            faces.append({"p": [[_r(c) for c in pt] for pt in f.pts], "n": [_r(c, 5) for c in f.n],
                          "m": mat, "k": f.kind, "two": bool(f.two)})
        if el.lo is not None:
            lo = el.lo if lo is None else tuple(min(a, b) for a, b in zip(lo, el.lo))
            hi = el.hi if hi is None else tuple(max(a, b) for a, b in zip(hi, el.hi))
        elements.append({"id": el.id, "kind": el.kind, "status": el.status, "fv": list(el.fv), "faces": faces})
    materials = {}
    for name, (rgb, label) in sc.materials.items():
        materials[name] = {"rgb": "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in rgb), "label": label,
                           "finish": DEFAULT_FINISH.get(name, "paint")}
    for name, spec in (look.get("materials") or {}).items():
        materials.setdefault(name, {"rgb": "#d8d4cc", "label": name.upper(), "finish": "paint"})
        materials[name].update({k: v for k, v in spec.items() if k in ("finish", "rgb", "label")})
        if "rgb" in spec:
            materials[name]["rgb_set"] = True
    unverified = sum(1 for e in elements if e["status"] != r3.VERIFIED)
    return {
        "format": FORMAT,
        "units": "in",
        "axes": "x east, y north, z up",
        "title": look.get("title") or "Concept model",
        "true_north_deg": float((project.data.get("axes") or {}).get("true_north_deg", 0.0)),
        "sun": {"azimuth": sc.sun[0], "altitude": sc.sun[1]},
        "time": look.get("time", "day"),
        "bbox": [[_r(c) for c in lo], [_r(c) for c in hi]],
        "materials": materials,
        "elements": elements,
        "unverified": unverified,
        "cameras": _cameras(sc, project) + [dict(c, type="perspective", hide=list(c.get("hide", ())))
                                             for c in look.get("cameras") or []],
        "props": look.get("props") or [],
        "site": look.get("site") or {},
    }


def page(data: dict) -> str:
    """The self-contained page: the viewer (data/presentation.html) with the scene inlined."""
    with open(VIEWER, encoding="utf-8") as fh:
        html = fh.read()
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return html.replace("/*__SCENE__*/null", blob, 1)


def write(project, out_dir: str) -> dict:
    """Write presentation.html into out_dir. Returns its path and what the scene holds."""
    look = load_look(project.dir)
    data = scene_data(project, look)
    os.makedirs(out_dir, exist_ok=True)
    html_path = os.path.join(out_dir, "presentation.html")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(page(data))
    return {"html": html_path, "elements": len(data["elements"]), "props": len(data["props"]),
            "cameras": [c["id"] for c in data["cameras"]], "unverified": data["unverified"]}


# ------------------------------------------------------------------ stills


def _browser() -> str | None:
    """A Chrome or Chromium binary for a headless still, or None."""
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Chromium.app/Contents/MacOS/Chromium",
                 "/opt/pw-browsers/chromium/chrome-linux/chrome",
                 r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
        if os.path.isfile(path):
            return path
    return None


def still(html_path: str, out_png: str, camera: str | None = None, time: str | None = None,
          size: tuple[int, int] = (1920, 1080), clay: bool = False) -> str:
    """Save one still of the page from a camera, headless. Returns the PNG path.

    Uses Playwright when it is installed (it waits for the page to say it is ready), else a
    Chrome or Chromium binary. Without either, the owner clicks Save still in the page."""
    query = "still=1"
    if camera:
        query += f"&cam={camera}"
    if time:
        query += f"&time={time}"
    if clay:
        query += "&clay=1"
    url = "file://" + os.path.abspath(html_path) + "?" + query
    w, h = size
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        pass
    else:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            except Exception:  # Playwright without its browsers: use a Chrome binary below.
                browser = None
            if browser is not None:
                try:
                    pg = browser.new_page(viewport={"width": w, "height": h})
                    pg.goto(url)
                    pg.wait_for_function("window.__presentationReady === true", timeout=120_000)
                    err = pg.evaluate("window.__presentationError || null")
                    if err:
                        raise PresentationError(f"the page could not draw the model: {err}")
                    pg.screenshot(path=out_png)
                except PresentationError:
                    raise
                except Exception as exc:  # Playwright's TimeoutError and Error share no base we can import.
                    raise PresentationError(
                        f"the page did not finish drawing ({exc.__class__.__name__}). It loads three.js from "
                        "the internet the first time; check the connection, or open presentation.html.") from exc
                finally:
                    browser.close()
                return out_png
    binary = _browser()
    if binary is None:
        raise PresentationError(
            "no headless browser here (Playwright or Chrome). Open presentation.html and click Save still.")
    with tempfile.TemporaryDirectory() as profile:
        cmd = [binary, "--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
               "--hide-scrollbars", f"--user-data-dir={profile}", f"--window-size={w},{h}",
               "--virtual-time-budget=20000", f"--screenshot={os.path.abspath(out_png)}", url]
        subprocess.run(cmd, check=True, capture_output=True, timeout=180)
    return out_png
