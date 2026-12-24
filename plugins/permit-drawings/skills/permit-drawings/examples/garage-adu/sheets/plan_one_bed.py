"""The one-bedroom layout (option A1), drawn into a view. A-3 draws it as the
proposed plan; options/a1.py shows it on the layout-options page. Walls, doors,
windows, tags and fixtures stand where `model3d` in project.json puts them, so a
change there (or one brought back from the 3D) is on this plan without an edit here."""
import common
from permitkit import annot, fixtures, model3d


def draw(kit, v):
    p = kit.project
    W, D, te, ti = p.v("int_w"), p.v("int_d"), p.v("t_ext"), p.v("t_int")
    s = common.shell(v, p)
    s.S.infill(p.v("gd_off"), p["gd_w"])            # the (E) garage door opening, closed with new wall
    model3d.walls(v, shell=("N", "S", "E", "W"))    # partitions, then every door and window with its tag

    # a fixture whose box is taken out of the file is not drawn
    if r := model3d.box(p, "TUB"):
        fixtures.tub(v, *r, drain="W")
    if r := model3d.box(p, "TOILET"):
        fixtures.toilet(v, (r[0], (r[1] + r[3]) / 2), "E")
    if r := model3d.box(p, "VANITY"):
        fixtures.vanity(v, (r[0], (r[1] + r[3]) / 2), "E", w=r[3] - r[1], d=r[2] - r[0])
    if r := model3d.box(p, "COUNTER"):
        x0, y0, x1, y1 = r
        fixtures.counter(v, *r, uppers=(x1 - 13, y0, x1, y1))
        fixtures.range_(v, (x1, y0 + 18), "W", w=30, d=24)
        fixtures.kitchen_sink(v, (x1, y0 + 60), "W", w=30, d=22, bowls=1)
    if r := model3d.box(p, "FRIDGE"):
        fixtures.refrigerator(v, (r[2], (r[1] + r[3]) / 2), "W", w=r[3] - r[1], d=r[2] - r[0])

    # room tags
    bs, bw, cw, cd = p.v("bed_s"), p.v("bath_w"), p.v("clo_w"), p.v("clo_d")
    annot.room_tag(v, (bw / 2 + 10, bs + ti + 30), "BATH", [kit.text("{bath_w:ftin} x {bath_d:ftin}")], size=9)
    annot.room_tag(v, ((bw + ti + W - cw) / 2 + 6, bs + 66), "BEDROOM",
                   [kit.text("{bed_w:ftin} x {bed_d:ftin}"), kit.text("{bed_area:sf}")])
    annot.room_tag(v, (W / 2 - 22, bs / 2 + 8), "LIVING / KITCHEN",
                   [kit.text("{int_w:ftin} x {liv_d:ftin}"), kit.text("{liv_area:sf}")])
    v.text(W - cw / 2, D - cd / 2, "CLOSET", size=6.5, bold=True, anchor="middle", dy=-2)
    annot.north_arrow(v, (W + te + 40, D + te + 40))

    # dimensions last: one string of openings on each outside wall, between the inside faces
    x, y = ("$zero", "$int_w"), ("$zero", "$int_d")
    model3d.wall_dims(v, "S", -te - 34, ext_from=-te, between=x, side=-1)
    model3d.wall_dims(v, "N", D + te + 52, ext_from=D + te, between=x)
    model3d.wall_dims(v, "W", -te - 32, ext_from=-te, between=y)
    model3d.wall_dims(v, "E", W + te + 40, ext_from=W + te, between=y, side=-1)
    annot.dim_chain(v, [p["ext_w"]], start=-te, at=-te - 52, axis="x", ext_from=-te, side=-1)
    annot.dim_chain(v, [p["bath_w"], p["t_int"], p["bed_w"]], start=0, at=D + te + 34, axis="x", ext_from=D + te)
    annot.dim_chain(v, [p["liv_d"], p["t_int"], p["bed_d"]], start=0, at=W + te + 54, axis="y", ext_from=W + te, side=-1)
    annot.dim_chain(v, [p["ext_d"]], start=-te, at=-te - 50, axis="y", ext_from=-te)
