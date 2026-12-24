"""A-3 - PROPOSED FLOOR PLAN. Every dimension comes from project.json.
Fixture and device positions are schematic layout unless dimensioned."""
import common
import plan_one_bed

def build(kit):
    p = kit.project
    sh = kit.sheet("A-3")
    v = sh.view("PROPOSED FLOOR PLAN", common.PLAN, extents=common.plan_extents(p), cell=(0, 3.4, 17.0, 19.0))

    plan_one_bed.draw(kit, v)  # the layout the owner picked (option A1)

    leg = sh.panel((0, 0, 7.6, 3.2), "LEGEND")
    leg.legend([("poche_e", "(E) WALL TO REMAIN"), ("poche_n", "(N) 2x4 WALL @ 16\" O.C."),
                ("demo", "WALL OR ITEM REMOVED")])
    sched = sh.panel((17.4, 3.4, 9.0, 19.0), "DOOR AND WINDOW SCHEDULE")
    sched.opening_schedule(types=("door", "overhead", "bypass"))
    sched.space(10)
    sched.opening_schedule(types=("window",))
    sh.notes([
        "ALL DIMENSIONS ARE TO FACE OF STUD OR FINISH AS SHOWN; FIELD-VERIFY BEFORE FRAMING.",
        "FIXTURE AND APPLIANCE OUTLINES ARE SCHEMATIC; SEE MANUFACTURER DATA.",
        kit.text("CONDITIONED FLOOR AREA: {floor_area:sf} (EXTERIOR FACES)."),
    ])
    return sh
