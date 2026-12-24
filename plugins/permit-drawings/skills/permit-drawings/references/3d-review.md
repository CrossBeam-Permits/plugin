# The 3D: build it, look, change it, take it back to the plans

Read this when the owner wants to see the set in 3D, asks for a change while looking at a 3D, or wants to show someone the design. A design question the sheets cannot answer (a stair, a level change, a built-in, a tight room) is a good reason to offer it.

## 1. Which 3D

| The owner wants | Use |
|---|---|
| A 3D house to walk through, change by asking, and share with a link | CrossBeam builds it from the set PDF: sections 2 to 7 |
| The same, but the CrossBeam 3D tools are not on this connection | The kit's own page, `python3 -m permitkit present` (`presentation.md`). The checks in section 2, and sections 4, 6 and 8, still apply, with that page in place of the CrossBeam 3D |
| A 3D view printed on a sheet | `3d-views.md` |

Look for the tools by name: `crossbeam_build_model_prepare`, `crossbeam_model_versions`, `crossbeam_see_model`, `crossbeam_export_model`, `crossbeam_save_model`, `crossbeam_share_model`, `crossbeam_copy_model`, `crossbeam_send_idea`, `crossbeam_ideas`, `crossbeam_use_idea`, `crossbeam_place_model`. They are listed only for accounts that have 3D. Never write your own viewer page when either row above works.

The plans stay the source. A 3D is a way to look and to try things.

## 2. Make the set ready

CrossBeam reads the sheets, not `project.json`. A thing the sheets do not say, it must guess. Before the upload, check that the set shows:

- every floor plan, the four elevations, one section with the level heights printed, the roof plan, and the site plan with true north labelled;
- each opening's width, height and sill as printed text, the same on the plan, the elevation and the schedule. An estimate prints with its FV tag; a PLACEHOLDER never prints;
- what each door is: solid, glass, sliding, and how many panels;
- each stair and step: the count, the rise and the direction. A sloped driveway or ramp is one slope with the level at both ends;
- finishes and colours on the elevations;
- that the lines are drawn to scale. Do not print a bare "do not scale": where a size has no number, the drawing is all there is to read.

Leave loose furniture off the plan. The viewer places its own, and a drawn sofa can show up twice.

## 3. Build it

1. Save the version (`versions.md`), so the 3D has a set to belong to.
2. `crossbeam_upload_plan_set` with the set PDF. Give the owner the upload page link it returns, first, in case this app cannot send files. Its answer names the review tool as the next step; for a 3D, go to step 3 instead.
3. `crossbeam_build_model_prepare` with the upload id, the address and the city. Tell the owner what it will build and that it is not a plan check. Run `crossbeam_build_model_execute` only after a yes to this build. "Do what you can" is a yes to drawing, not to a build.
4. Reading the sheets takes a few minutes and the build 10 to 20 more. Ask `crossbeam_model_versions` every few minutes for where it stands. Do not start a second build because the first is slow.
5. Record it: `python3 -m permitkit history model project.json --version <n> --project-id <project>`.

## 4. Look

1. Look at it yourself. `crossbeam_see_model` returns pictures: the street and the yard by default, or `above`, or a room by name. Go around the outside and through each room, and compare with the photos and the sheets. Its pictures leave out the real street and the slope of the ground.
2. Give the owner the viewer link from `crossbeam_export_model`. It lasts an hour; get a new one when they need it.
3. Ask them to look too. They know the house, and you know only the sheets. Ask about named places, not "how is it": "Stand in the yard and face the house. Is the sliding door on the right?" Ask for a screenshot of anything that looks wrong.
4. Compare the numbers. Export with `include_json` and check each opening's size and place, each level and each stair against `project.json`. A difference is a misread sheet: fix the sheet so it cannot be read that way again.

Without that tool, and without a browser to open the viewer in, you know only the numbers. Say that you cannot see it, and let the owner look. Right numbers do not mean it looks right. Never tell the owner that a change looks good when nobody has looked.

In one project the owner found eight errors in a 3D that the sheets did not show, among them a ramp drawn backwards, a stair turned 90 degrees and a walkway too narrow for the table. Every catch came from the owner's eyes, not from a number check.

## 5. Change it

1. **Check the request against the evidence first.** When it disagrees with a photo or a sheet, show the owner that photo or sheet and ask which is right, before you change anything. "The window on the left" depends on where they stand: say the wall and the side you mean ("seen from the yard").
2. Export the newest version with `include_json`. Find the part by its id.
3. `crossbeam_save_model` with `edits` that touch only that part, the newest `sha256` as `base_sha256`, and a `note` in the owner's words. One request, one save. Give each part you add a material.
4. Read the answer: the counts under `changes` must match what you meant to do, and nothing in `flat_parts` should be left without a material.
5. Look before you say it is done: `crossbeam_see_model` with `compare_to` "previous" shows the changed parts before and after, from the same spot. Fix what floats, overlaps, faces the wrong way or looks like plastic. Close every gap it lists in `narrow_gaps` between parts that should touch: a picture hides those.
6. Ask the owner to look. The page behind the viewer link updates by itself. A 3D they opened inside CrossBeam must be closed and opened again. Section 4 applies to every change.

Every save is a new version and the old ones stay. To go back, `crossbeam_model_versions` lists them; export the one they liked and save it again as the newest.

How the numbers in the 3D differ from `project.json`:

| | 3D | `project.json` |
|---|---|---|
| Units | feet | inches |
| Axes | `[x, z]`: x right, z **down** the page; y is up | x east, y **north**, z up |
| An opening's place | `offset` from the wall's `a` end to the opening's **center** | in `model3d`, `offset` from `x0,y0` to its **near edge**; elsewhere, what the value's `between` says |
| Sill | height above the lowest floor's zero | in `model3d`, height above the wall's `z`; elsewhere, usually above that room's floor |

## 6. Take it back to the plans

A 3D is a good place to try a change. The set does not know about it until you write it there.

**When the owner says they like a change to the building, offer the plan update in the same reply:** "Do you want the plans to match? It changes A-1, A-3 and the window schedule." Do not wait to be asked. After a yes, a set with a `project.json` takes these steps. A set someone else drew has its own, below.

1. `python3 -m permitkit history note project.json --text "<their words>" --sheets <each sheet it touches> --seen-on <3D number>`.
2. Write the values in `project.json`. Feet times 12. For an opening, take half its width off the center, and check which end of the wall is `a`. Take the level's height off the sill. A design choice is PROPOSED. A correction to what exists is MEASURED only if someone taped it; otherwise it is ASSUMED with an FV tag.
3. A changed window, door, stair, wall or room use can bring a code rule. Get it before the new dimension prints (`05-code-questions.md` section 0). Nothing in a 3D has been checked against code.
4. Build, run QA, read `changed_since`, save the version (`versions.md`).
5. Export the 3D as JSON, compare the changed parts with the new values, and record it against the new version: `history model project.json --version <new> --file <the JSON> --project-id <project>`. Otherwise `history status` says the 3D is behind.
6. Tell the owner which sheets changed, and that the 3D and the plans agree on this change.

A change that is only about the picture (a sofa, a plant, a paint colour the plans do not name) stays in the 3D: `history note --about 3d`.

**A set someone else drew.** With no `project.json`, draw the change over the original sheets with `revise` (`revise-sheets.md`, which also says when to ask about clouds). The original file stays as it is.

1. List every sheet that shows the part before you draw: the floor plan, each elevation that sees it, the section, the schedule, and any note that gives its size. A window moved on the plan and not on the elevation is a new error.
2. Get the code rule first, as in step 3 above.
3. Write each change in `revise.json`: `text` or `table` for a size, a note or a schedule row, `detail` at the sheet's own scale for a part that is drawn.
4. The proven use of `revise` is notes, tables and details. For a wall, window or door drawn over a plan, measure the new part against the sheet's own printed dimensions before you show it, and make sure the lines meet the original at every edge of the box.
5. Show the person each changed sheet, zoomed in on the change, and say what you compared it with. On a stamped sheet, the change goes back to that professional to adopt.

Give a list of the changes with sizes instead when the change is too big to draw over: a new room layout, a moved stair, a roof. Say why.

**A new 3D.** Changes the owner made in the 3D are already there, so an updated set does not need a new build by itself. Build again when the plans changed in ways the 3D does not have and editing it would take longer. A new build is a fresh model from the sheets, in a new project, so client links must be made again. Before you start, list the changes made only in the old one (furniture, materials, yard) that it will not have, and ask.

## 7. Share it

- `crossbeam_share_model` makes a link that works for 30 days with no account. It shows the version it was made for, so make a new link after a change they should see. Anyone with the link can open it: say that, and get a yes before you make one. The same tool turns a link off.
- `crossbeam_copy_model` lets someone change the house: a link for one person, who gets their own copy. Neither side sees the other's changes. The address and the room names stay behind unless the owner says to send them, so ask. From a copy, `crossbeam_send_idea` sends a change back. The owner looks at it with `crossbeam_ideas` and takes all or some of it with `crossbeam_use_idea`, as a new version. When they keep one that changes the building, section 6 applies.
- `crossbeam_place_model` shows the same model on another address, for a stock plan or a second lot.

Record each link, who it is for and when it ends in `logs/decisions.md`.

## 8. What it cannot prove

Tell the owner once, when you first give them the 3D:

- It does not prove code compliance, accessibility, structural capacity or fabrication fit.
- A part drawn from an estimate is still an estimate, however real it looks.
- Furniture, planting and neighbors are illustrations.

Code questions it raises go to stage 5.

## Exit condition

- The 3D is recorded with the version of the set it came from.
- The owner, or you in a browser, looked at every change.
- Each change to the building that the owner kept is in `project.json` and in a saved version (or in `revised/`, for a set someone else drew), or the owner said to leave the plans alone (record it in `logs/decisions.md`).
