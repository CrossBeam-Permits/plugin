"""A-0 - COVER SHEET (title sheet)."""
from permitkit import cover


def build(kit):
    sh = kit.sheet("A-0")
    # Every block prints from project.json: project data, codes, directory, sheet index,
    # scope. No rendering or aerial in this example, so their slots print TO BE PLACED.
    cover.title_sheet(kit, sh)
    return sh
