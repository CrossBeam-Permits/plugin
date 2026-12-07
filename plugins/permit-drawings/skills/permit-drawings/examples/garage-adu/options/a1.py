"""Option A1: one bedroom. The same drawing A-3 uses, so the plan the owner picks is the plan that is drawn."""
import common
import plan_one_bed


def extents(kit):
    return common.plan_extents(kit.project)


draw = plan_one_bed.draw
