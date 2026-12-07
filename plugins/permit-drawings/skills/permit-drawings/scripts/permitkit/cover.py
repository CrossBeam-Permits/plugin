"""The title sheet (cover): one call composes a professional cover from project.json.

A cover that reads as professional carries a title band, ruled project-data,
area and hazard tables, the applicable codes, a project directory, the sheet
index, the scope of work with any deferred submittals, and a rendering and a
vicinity map. Reviewers send back covers that miss project data, and a thin
cover makes the whole set read as amateur. Everything here prints from
project.json, so the cover agrees with the rest of the set:

    from permitkit import cover
    def build(kit):
        sh = kit.sheet("A-0")
        out = cover.title_sheet(kit, sh, rendering="REN-1", vicinity="AER-1")
        return sh            # out["missing"] lists the cover data still to settle

Where each block comes from (all optional except the project basics):
  title band     project.title, project.description, project.address, project.jurisdiction.name
  PROJECT DATA   owner, address, project.apn, jurisdiction, site.zoning and site.overlays, then
                 each project.data row: {"label", "text", "group"}; text may hold {key:fmt}
                 templates, filled with kit.text so their numbers carry FV tags
  HAZARDS        site.hazards rows (written by `permitkit site`, from the feasibility site file)
  CODES          project.codes, one line each, as CrossBeam states the code basis
  DIRECTORY      project.directory [{role, name, firm, license, phone, email}]; without it the
                 owner, the preparer and the contractor
  SHEET INDEX    project.json sheets, in bound order
  SCOPE OF WORK  project.scope lines (or the `scope` argument); project.deferred under
                 DEFERRED SUBMITTALS
  pictures       `rendering` and `vicinity`: project.json image ids. `vicinity` must be an
                 aerial (images.vicinity_map). A missing picture leaves a framed slot that
                 prints TO BE PLACED, and the call lists it in `missing`.

The kit invents nothing: a block with no data prints no made-up value. Its name
goes into the returned `missing` list, so the cover can be finished before the
city submittal (references/kit-sheets.md, "The title sheet").
"""
from __future__ import annotations

from . import layout

BAND_H = 2.5            # inches of drawing area the title band takes
GAP = 0.3


def _text(kit, s):
    """A cell: model templates go through kit.text so QA reads their keys and FV tags."""
    s = str(s)
    return kit.text(s) if "{" in s else s


def jurisdiction_name(meta) -> str:
    return (meta.get("jurisdiction") or {}).get("name", "")


def _data_rows(kit) -> tuple[list, list]:
    """PROJECT DATA rows from project.json, and the names of the basics it lacks."""
    p = kit.project
    meta, site = p.meta, p.data.get("site", {})
    missing = []
    rows = [["PROPERTY OWNER", meta["owner"]], ["ADDRESS", meta["address"]]]
    for label, value, name in (("APN", meta.get("apn"), "apn"),
                               ("JURISDICTION", jurisdiction_name(meta), "jurisdiction"),
                               ("ZONING", site.get("zoning"), "zoning")):
        if value:
            rows.append([label, str(value)])
        else:
            missing.append(name)
    if site.get("overlays"):
        rows.append(["OVERLAYS", ", ".join(str(o) for o in site["overlays"])])
    group = None
    for row in meta.get("data", []):
        if row.get("group") and row["group"] != group:
            group = row["group"]
            rows.append(("group", str(group).upper()))
        rows.append([str(row["label"]).upper(), _text(kit, row["text"])])
    hazards = site.get("hazards") or []
    if hazards:
        rows.append(("group", "SITE HAZARDS"))
        rows += [[str(h["name"]).upper(), str(h["value"]).upper()] for h in hazards]
    return rows, missing


def _directory_rows(meta) -> list:
    """PROJECT DIRECTORY rows: the directory block, else owner, preparer and contractor."""
    people = meta.get("directory")
    if not people:
        prep = meta["preparer"]
        people = [{"role": "OWNER", "name": meta["owner"]},
                  {"role": prep.get("role") or "PREPARER", "name": prep["name"], "firm": prep.get("firm"),
                   "license": prep.get("license"), "phone": prep.get("phone"), "email": prep.get("email")}]
        if meta.get("contractor"):
            people.append({"role": "CONTRACTOR", "name": meta["contractor"]})
    rows = []
    for d in people:
        who = " / ".join(str(x) for x in (d.get("name"), d.get("firm")) if x)
        contact = "  ".join(str(x) for x in (d.get("license") and f"LIC. {d['license']}", d.get("phone"),
                                               d.get("email")) if x)
        rows.append([str(d.get("role", "")).upper(), who + (f"; {contact}" if contact else "")])
    return rows


def _picture(sh, name, cell, title, image_id, aerial: bool, missing: list):
    """An image in its cell, or a slot that prints TO BE PLACED."""
    if image_id and aerial:
        from .images import vicinity_map
        vicinity_map(sh, cell, image_id, title=title)
        return
    sh.slot(name, cell, title)
    if image_id:
        sh.place_image(None, image_id, slot=name)
    else:
        missing.append(name)


def _stack(sh, cell, blocks):
    """Panels stacked down one column, each as tall as its content."""
    rest = cell
    for title, fill in blocks:
        if rest is None:
            raise layout.LayoutError(f"{sh.id}: the cover column has no room left for {title}; "
                                     "use a larger sheet or shorten the text")
        panel = sh.panel(rest, title)
        fill(panel)
        rest = panel.fit()
    return rest


def title_sheet(kit, sh, scope=None, rendering: str | None = None, vicinity: str | None = None,
                zoning=None, band: float = BAND_H, size: float = 9.0) -> dict:
    """Compose the whole title sheet on `sh` from project.json. Returns {"cells", "missing"}.

    scope      scope-of-work lines; default project.scope
    rendering  an image id for the rendering slot (a 3D view export, a photo or a labeled
               concept rendering); None leaves a TO BE PLACED slot
    vicinity   an aerial image id for the vicinity map; None leaves a slot
    zoning     rows for tables.zoning_table (ITEM / REQUIRED / EXISTING / PROPOSED), printed as
               ZONING SUMMARY under PROJECT DATA; a `required` naming a rule id prints its limit
               and citation only from that rule (references/kit-site.md)
    band       the most inches the title band may take at the top; it shrinks to its text
    size       text size of the tables (points)

    Layout: the title band across the top; PROJECT DATA on the left; the
    rendering over the vicinity map in the middle; SHEET INDEX then SCOPE OF
    WORK on the right; APPLICABLE CODES and PROJECT DIRECTORY in the column
    above the title block (below the general notes when the script set them
    with sh.notes() first). `cells` gives the drawing-area cells in inches,
    with `data_rest` and `right_rest` the space left under the stacked
    panels (None when none is left), so a script can add a zoning table.
    `missing` names the cover data project.json does not have yet: apn,
    jurisdiction, zoning, codes, scope, rendering, vicinity. Settle each one,
    or record why the city does not need it, before the PERMIT REVIEW gate.
    """
    meta = kit.project.meta
    dw, dh = sh.drawing_area_in
    scope = list(scope if scope is not None else meta.get("scope", []))
    missing: list[str] = []

    head = sh.panel((0.0, dh - band, dw, band))
    lines = [x for x in (meta.get("description"), meta["address"], jurisdiction_name(meta)) if x]
    head.banner(meta["title"], [str(x).upper() for x in lines], size=30.0)
    rest = head.fit(gap=GAP)
    band_h = dh - (rest[1] + rest[3]) if rest else band

    body = (0.0, 0.0, dw, dh - band_h)
    left, mid, right = layout.split(body, [0.37, 0.36, 0.27], "x", GAP)
    top, bottom = layout.split(mid, [0.56, 0.44], "y", GAP)

    rows, gaps = _data_rows(kit)
    missing += gaps
    blocks = [("PROJECT DATA", lambda pn: pn.grid_table([("ITEM", 2.3), ("VALUE", None, "wrap")], rows, size=size))]
    if zoning:
        from . import tables
        blocks.append(("ZONING SUMMARY", lambda pn: tables.zoning_table(kit, pn, zoning, size=size)))
    data_rest = _stack(sh, left, blocks)

    def scope_block(pn):
        if scope:
            pn.numbered([str(s).upper() for s in scope], size=size)
        else:
            missing.append("scope")
            pn.para("SCOPE OF WORK NOT YET RECORDED.", size=size)
        if meta.get("deferred"):
            pn.heading("DEFERRED SUBMITTALS", size=8.5)
            pn.numbered([str(s).upper() for s in meta["deferred"]], size=size)

    right_rest = _stack(sh, right, [
        ("SHEET INDEX", lambda pn: sh.sheet_index(pn, grid=True, size=size)),
        ("SCOPE OF WORK", scope_block)])

    side = sh.side_panel("APPLICABLE CODES")
    if meta.get("codes"):
        side.numbered([str(c).upper() for c in meta["codes"]], size=size)
    else:
        missing.append("codes")
        side.para("CODE BASIS NOT YET RECORDED.", size=size)
    side.space(10)
    side.heading("PROJECT DIRECTORY")
    side.grid_table([("ROLE", 1.6, "wrap"), ("NAME / CONTACT", None, "wrap")], _directory_rows(meta), size=size)

    _picture(sh, "rendering", top, "PROJECT RENDERING", rendering, False, missing)
    _picture(sh, "vicinity", bottom, "VICINITY MAP", vicinity, True, missing)
    cells = {"band": (0.0, dh - band_h, dw, band_h), "data": left, "rendering": top, "vicinity": bottom,
             "right": right, "data_rest": data_rest, "right_rest": right_rest}
    return {"cells": cells, "missing": missing}
