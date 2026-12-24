# Plans and the 3D in step

Read this when the project has a CrossBeam 3D model, or when someone wants to change the building in 3D and get the plans redrawn, or the other way round. For a 3D view printed on a sheet, see `3d-views.md`.

`project.json` holds the building once. The sheets draw from it, and the 3D is made from it. A change on either side goes through it to the other.

- **One part, one id.** A wall, slab or box is its `model3d` element id, a door or window its `openings` id, a room its `rooms` id. Keep ids when you change either side. A part with a new id is a new part.
- **The plans decide** where a part is and how big it is. **The 3D decides** color, finish, furniture and planting. Neither overwrites the other.
- **A size keeps its status.** A 3D change moves only PROPOSED values by itself.

## 1. Commands

| Someone changed | Command | Then |
|---|---|---|
| nothing yet: make the 3D file | `permitkit model3d export project.json` | Send it with the plans (section 6). The file has the ids the other two commands need. |
| the 3D | `permitkit model3d import project.json <3d.json> [--apply] [--out FILE] [--edits FILE]` | Without `--apply` it only reports. With it, `project.json` has the change. Build the sheets, then send the whole 3D (`--out`) with them (section 6), or save the edits to the 3D there is. |
| the plans | `permitkit model3d update project.json <3d.json> --old <old project.json> [--out FILE] [--edits FILE]` | Send the whole 3D (`--out`) with the new plans (section 6), or save the edits to the 3D there is. `--old` is the `project.json` that the 3D last matched. |

`<3d.json>` is the 3D as it is now, with everyone's changes. The edits are in the form `crossbeam_save_model` takes; send them with the version you read, so a newer save by someone else is never written over. Both commands work with a 3D whose parts have the ids in `project.json`. A 3D built from a PDF has ids of its own, and the commands refuse it.

**Also for one window.** Do not type the new size into `project.json` by hand when `import` can bring it. The 3D measures to the middle of an opening in feet, the plans to its edge in inches, and `import` also finds what else moved along.

**Read a 3D once.** Run `import` without `--apply` until the owner has answered, then once with it. Save the edits it gives to the 3D before you read that 3D again: until then the 3D does not have what moved along, and reading it again would undo it. `import` refuses the same file twice.

**Both sides changed.** When `project.json` changed after the 3D last matched it, give `import` that older file too: `--old <old project.json>`. Without it, every plan change since then reads as someone moving it back in the 3D.

After each round, save a version (`versions.md`): the plans, and the 3D it matches. Keep that `project.json`; it is the next `--old`.

## 2. What the file needs

- A `model3d` block with the walls, their openings, slabs, roof and boxes (`3d-views.md` section 2 has the fields). Mark each element `existing` or `new`. An element with no `action` counts as existing.
- Sizes in `values`, not typed inside the part. A 3D change can only move a value that has a key.
- `rooms` with `x0 y0 x1 y1`, when the 3D should name them.
- Sheets that draw from the block (section 3).
- `axes.true_north_deg`, when you know it. With it, the 3D can stand on its real lot between its neighbors.

A wall on a slope, a floor that is not a rectangle, a hip or shed roof, a post and a device have no 3D part yet. `export` lists what it left out.

## 3. Sheets that draw from the file

A sheet script that names each window by hand does not draw the window someone adds in 3D. The schedule lists it, because the schedule prints from the file, and the plan does not show it. Use the `model3d` calls instead (`permitkit api model3d`):

```python
from permitkit import model3d

model3d.walls(v)                                    # plan: every wall, door, window and tag
model3d.walls(v, shell=("N", "S", "E", "W"))        # the same over an arch.Shell you drew
model3d.wall_dims(v, "S", at=-39, ext_from=-5, between=("$zero", "$int_w"), side=-1)
at = model3d.elevation(v, "E", left=-5)             # elevation; left = the building corner as seen
box = model3d.box(p, "TUB")                         # x0, y0, x1, y1, or None when it is gone
```

An opening says how it is drawn in `openings`: `swing` and `hinge` for a door, `operation` for a window. QA `openings_drawn` fails when a new door or window is on no plan and no elevation. Pattern: `examples/garage-adu/sheets/plan_one_bed.py` and `a4_elev.py`.

## 4. Read the import report

| Field | What to do |
|---|---|
| `values`, `added`, `removed` | Done. Tell the owner what changed in plain words. |
| `own_size` | Done. A door that shared its size with others now has its own. `rules_on_the_shared_size` names the rules that still check only the old size: when one is about this opening too, add it again for the new value. |
| `moved_along` | Parts that moved because something they lean on moved. The edits bring them into the 3D. Tell the owner. |
| `questions` | The plans kept their size: it is MEASURED or MANUFACTURER, or the part is there today. A door waits when its wall waits. Ask. If the tape was wrong, correct the value with its new source. If it is new work, add the new size as its own PROPOSED value. If the plans are right, save `put_back` to the 3D. |
| `guesses` | ASSUMED sizes. Ask the one question it gives, once for the whole list, then run again with `--guesses house` or `--guesses build`. |
| `kept_as_existing`, `sheets_to_point` | After `--guesses build`: each old name and the name of its proposed copy, and the scripts and `project.json` blocks that use the old names. Existing-conditions sheets keep the old name. Change every proposed one to the copy, then compare the two plans by eye. The parts and the `rules` point at the copies already. |
| `only_3d` | New boxes that stayed in the 3D: furniture. For one that belongs on the plans, such as an island, run again with `--on-plans <id>`. |
| `by_hand` | The kit cannot bring it over: a turned box, a wall that runs at an angle, a new room or level, a new room name, a hinged door made sliding. `why` says which. Write it in `project.json` yourself, or tell the owner that the plans do not have it. |
| `choices` | Both sides changed the same thing, or the plans took out a wall that holds something only the 3D has. The 3D keeps its own until the owner picks. |
| `read_notes` | A note can hold a typed size. Correct it. |
| `not_in_step` | Must be empty. If not, stop and compare that part. |

`--guesses house` corrects the guess and keeps its field-verify tag: seeing a wall in a 3D is not measuring it. `--guesses build` keeps the guess as what is there today and records the new size as PROPOSED.

`import` and `update` also give `in_a_wall`: a cabinet, fixture or piece of furniture that now stands in a wall, because it moved or the wall did. QA does not see this. Move it, or ask.

## 5. After an import

1. Build, run QA, and look at each changed sheet. `build` lists them in `changed_since`.
2. Read the room labels and tags: a moved wall can leave a label too close to it.
3. QA runs the rules again on the new sizes, except the ones `rules_on_the_shared_size` names. A 3D change can break one, such as an escape window's opening.
4. Save the version.
5. Offer to send the new set to CrossBeam as the next version of the same project, with its 3D (section 6). When the owner does not want to send it now, save the edits to the 3D there is.

## 6. Send the plans with their 3D

A set drawn from a `project.json` with a `model3d` block needs no build: CrossBeam opens the 3D you send as the 3D of those plans, as soon as the sheets are read. When the owner asks to see their plans in 3D, do this instead of asking for a build.

1. `permitkit model3d export project.json`. Tell the owner what `no_3d_part` left out.
2. Send the PDF and `model3d.json` with `crossbeam_upload_plan_set`, one call each.
3. `crossbeam_build_model_prepare` with the PDF in `upload_ids`, the JSON in `model_upload_id`, and the address and city. Leave `new_3d` out. Show the owner what it answers, and run it after their yes.
4. Export the 3D once it is there (`crossbeam_model_versions` says when) and record it: `history model`.

**The next version, when the project has a 3D.** Read that 3D (`crossbeam_export_model` with `include_json`). Bring it in step with the new plans: `import --apply --out` when the change was made in the 3D, `update --out` when it was made on the plans. Send that file as `model_upload_id`, with `project_id` and `model_base_sha256`, the sha256 of the 3D you read. Colors, furniture and yard stay. If someone saved the 3D in between, prepare says so and nothing starts: read it again. An `export` alone would lose what was added in the 3D.

**A 3D for plans that are there already:** `project_id` and `model_upload_id`, with no `upload_ids`.

Send only the 3D of the same drawings. A 3D of another set, or one that is behind the sheets, shows people a house the plans do not have.
