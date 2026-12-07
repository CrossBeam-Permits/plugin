"""Option A2: open studio. Bath in the NW corner; the rest is one room with the kitchenette on the E wall."""
import common
from permitkit import annot, arch, fixtures


def extents(kit):
    return common.plan_extents(kit.project)


def draw(kit, v):
    p = kit.project
    W, D, te, ti = p.v("int_w"), p.v("int_d"), p.v("t_ext"), p.v("t_int")
    s = common.shell(v, p)
    s.S.infill(p.v("gd_off"), p.v("ed_off") - p.v("gd_off"))
    s.S.door(p.v("ed_off"), p["ed_w"], swing="N", hinge="start")
    s.S.infill(p.v("ed_off") + p.v("ed_w"), p.v("lw_off") - p.v("ed_off") - p.v("ed_w"))
    s.S.window(p.v("lw_off"), p["lw_w"])
    s.S.infill(p.v("lw_off") + p.v("lw_w"), p.v("gd_off") + p.v("gd_w") - p.v("lw_off") - p.v("lw_w"))
    s.W.door(p.v("sd_off"), p["sd_w"], swing="E", hinge="start")
    s.E.window(p.v("bed_s") + ti + p.v("egw_off"), p["egw_w"])
    s.N.window(p.v("btw_off"), p["btw_w"])

    bs, bw = p.v("bed_s"), p.v("bath_w")
    part = arch.Wall(v, (0, bs), "E", bw, p["t_int"], "N", action="new")
    part.door(p.v("btd_off"), p["btd_w"], swing="N", hinge="start")
    arch.Wall(v, (bw, bs), "N", D - bs, p["t_int"], "E", action="new")

    fixtures.tub(v, 0, D - 30, bw, D, drain="W")
    fixtures.toilet(v, (0, D - 30 - 24), "E")
    fixtures.vanity(v, (0, bs + ti + 24), "E", w=30, d=21)
    y0, kl, cdp, rw = p.v("kit_y0"), p.v("kit_len"), p.v("ctr_d"), p.v("ref_w")
    fixtures.counter(v, W - cdp, y0, W, y0 + kl, uppers=(W - 13, y0, W, y0 + kl))
    fixtures.range_(v, (W, y0 + 18), "W", w=30, d=24)
    fixtures.kitchen_sink(v, (W, y0 + 60), "W", w=30, d=22, bowls=1)
    fixtures.refrigerator(v, (W, y0 + kl + rw / 2), "W", w=rw, d=30)

    annot.room_tag(v, (bw / 2 + 10, bs + ti + 30), "BATH", [kit.text("{bath_w:ftin} x {bath_d:ftin}")], size=9)
    annot.room_tag(v, ((bw + W) / 2 - 10, D - 60), "STUDIO", [kit.text("{studio_area:sf}")])
    annot.north_arrow(v, (W + te + 40, D + te + 40))
    annot.dim_chain(v, [p["ext_w"]], start=-te, at=-te - 52, axis="x", ext_from=-te, side=-1)
    annot.dim_chain(v, [p["ext_d"]], start=-te, at=-te - 44, axis="y", ext_from=-te)
