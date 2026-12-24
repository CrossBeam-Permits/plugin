"""A-4 - EXTERIOR ELEVATIONS. x along the wall as seen, y up from slab.
Doors, windows and tags come from `model3d` in project.json: `model3d.elevation`."""
from permitkit import annot, model3d, pens, section

ELEV = '3/8" = 1\'-0"'

def build(kit):
    p = kit.project
    sh = kit.sheet("A-4")
    EW, ED, H = p.v("ext_w"), p.v("ext_d"), p.v("plate")
    pitch, te = p["roof_pitch"], p.v("t_ext")
    # SOUTH: gable end faces you
    v = sh.view("SOUTH ELEVATION", ELEV, extents=(-50, -40, EW + 80, 200), cell=(0, 11.4, 13.0, 11.0))
    section.siding(v, 0, 0, EW, H, "stucco")
    v.rect(0, 0, EW, H, **pens.kw("profile"))
    section.roof_profile(v, 0, EW, H, pitch, overhang=p.v("overhang"))
    model3d.elevation(v, "S")
    section.grade(v, -40, EW + 40)
    section.pitch_symbol(v, (EW * 0.78, H + EW * 0.2), pitch, side=-1)
    section.level_marker(v, EW, H, "T.O. PLATE", p["plate"])
    section.level_marker(v, EW, 0, "F.F. / SLAB")
    annot.dim_chain(v, [p["ext_w"]], start=0, at=-30, axis="x", ext_from=0, side=-1)
    # EAST: eave side
    v2 = sh.view("EAST ELEVATION", ELEV, extents=(-50, -40, ED + 80, 200), cell=(13.4, 11.4, 13.0, 11.0))
    section.siding(v2, 0, 0, ED, H, "stucco")
    v2.rect(0, 0, ED, H, **pens.kw("profile"))
    section.roof_eave(v2, 0, ED, H, pitch, EW, overhang=p.v("overhang"))
    drawn = model3d.elevation(v2, "E", left=-te)
    section.grade(v2, -40, ED + 40)
    section.level_marker(v2, ED, H, "T.O. PLATE", p["plate"])
    annot.dim_chain(v2, [p["ext_d"]], start=0, at=-30, axis="x", ext_from=0, side=-1)
    if "W-2" in drawn:                              # the escape window: sill and height
        x = drawn["W-2"][0]
        annot.dim_chain(v2, [p.field("openings", "W-2", f) for f in ("sill", "height")], start=0, at=x - 14, axis="y",
                        ext_from=x)
    v3 = sh.view("NORTH ELEVATION", ELEV, extents=(-50, -40, EW + 80, 200), cell=(0, 0, 13.0, 11.0))
    section.siding(v3, 0, 0, EW, H, "stucco")
    v3.rect(0, 0, EW, H, **pens.kw("profile"))
    section.roof_profile(v3, 0, EW, H, pitch, overhang=p.v("overhang"))
    model3d.elevation(v3, "N")
    section.grade(v3, -40, EW + 40)
    v4 = sh.view("WEST ELEVATION", ELEV, extents=(-50, -40, ED + 80, 200), cell=(13.4, 0, 13.0, 11.0))
    section.siding(v4, 0, 0, ED, H, "stucco")
    v4.rect(0, 0, ED, H, **pens.kw("profile"))
    section.roof_eave(v4, 0, ED, H, pitch, EW, overhang=p.v("overhang"))
    model3d.elevation(v4, "W", left=p.v("int_d") + te)
    section.grade(v4, -40, ED + 40)
    sh.notes(["(E) STUCCO TO REMAIN; PATCH TO MATCH AT INFILL.", "(E) ROOF TO REMAIN."])
    return sh
