# Worked example: garage to ADU

A six-sheet set that passes kit QA (a unit test rebuilds it). Values are invented: copy patterns, never numbers. Open only the script for the sheet you are drawing.

| Script | Sheet | Pattern it shows | Card |
|---|---|---|---|
| `sheets/a0_cover.py` | A-0 title sheet | `cover.title_sheet(kit, sh)`: the title band, PROJECT DATA from `project` (APN, jurisdiction, `data` rows), sheet index, scope, rendering and vicinity slots, APPLICABLE CODES and PROJECT DIRECTORY in the side column | `kit-sheets.md` |
| `sheets/a1_site.py` | A-1 site plan | `site.property_line`, `site.footprint` (existing and new), `site.paving`, `site.centerline`, `site.street_label`, `site.utility`, `annot.north_arrow`, setback `annot.dim_chain`s, `table` and `legend` panels | `kit-site.md` |
| `sheets/a2_existing.py` | A-2 existing / demo plan | `common.shell` walls, a demo `overhead` door, `annot.room_tag`, `annot.keynote` with leaders, `annot.opening_tag`, dim chains, keynote and legend panels | `kit-plans.md` |
| `sheets/a3_proposed.py` | A-3 proposed plan | Calls `plan_one_bed.draw` (the plan the owner picked) and adds the title, scale and schedules | `kit-plans.md` |
| `sheets/plan_one_bed.py` | (shared) | The A1 plan, drawn once for the options page and A-3, from the `model3d` block: `model3d.walls` over a shell, `wall_dims`, `box` for each fixture; room tags with areas | `kit-plans.md`, `plans-and-3d.md`, `layout-options.md` |
| `options/a1.py`, `options/a2.py` | OPT-1 options page | Two layouts on the same shell (ONE BEDROOM, OPEN STUDIO; the second names each `arch.Wall`, door and window itself): `extents(kit)` and `draw(kit, v)`; `permitkit options project.json` builds the page | `layout-options.md` |
| `sheets/a4_elev.py` | A-4 four elevations | `section.siding`, `roof_profile` (gable end) and `roof_eave` (eave side), `model3d.elevation` for the doors, windows and tags, `section.grade`, `pitch_symbol`, `level_marker` | `kit-elevations-sections.md`, `plans-and-3d.md` |
| `sheets/a5_section.py` | A-5 building section | `"fit"` scale, `section.concrete` slab and footings, `earth`, `insulation`, `wood_cut`, roof profile, level markers, `annot.leader` notes | `kit-elevations-sections.md` |
| `sheets/common.py` | (shared) | Plan scale, `arch.Shell`, extents; A-2 and A-3 `import common` | `kit-plans.md` |

`project.json` shows `values` with statuses and sources, `walls` with `action`, `openings`, a closing `chains` entry, `rooms`, the `model3d` parts, the `sheets` list, the title-sheet fields under `project` and the two `options` (A1 chosen) (`references/project-file.md`). It has no ASSUMED value, so `field_verify` is empty.
