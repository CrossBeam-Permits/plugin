# Draw a 3D change on another architect's sheets

Read this when the building was changed in 3D and its plan set was not drawn with this kit: "make my architect's plans match", "I moved the wall in the 3D, now fix the floor plan". A set drawn with the kit goes through `project.json` instead (`plans-and-3d.md`). A note or table to fix without a 3D change is `revise-sheets.md`.

`permitkit patch` finds the plans, elevations and sections of this house on the person's own PDF, page by page, and proposes what moves on each. The architect's own lines are moved by their ends, and numbers are set again in the sheet's own font. A picture or a scan is covered with the paper's own color and drawn again on top. Everything outside the change boxes stays as it is, and the original file is never touched.

The command proposes. You read every page and decide. It cannot tell that an entry became too narrow, that a braced wall panel lost its length, or that a schedule on another page names the old window.

## 1. Before you start

- **The two 3Ds.** `--before` is the 3D the plans show today, `--after` the changed one. Get both with `crossbeam_export_model`; `crossbeam_model_versions` lists the older ones. Ask which version matches the plans when it is not clear.
- **The set.** The whole PDF as the person has it, not single sheets.
- **A standard plan?** Look at the cover and the title blocks for a standard or pre-approved plan, such as "ADU Standard Plan No. 27003". A change to one can end that approval. Say it first in your answer, and that the City decides whether the plan still counts. Write its name in `standard_plan`.
- **The round.** Ask the question in `revise-sheets.md` section 1, once. A set the City already has gets clouds, deltas and a revision row on each changed sheet.

```
python3 -m permitkit patch --before old.json --after new.json --set plans.pdf --mode first_submittal --name smith-rev2 --out patch/
```

It writes `patch/revise.json` and answers which pages it can draw (`sheets`), and which it cannot, with the reason (`cannot_patch`). Nothing is drawn yet. It never writes over a `revise.json` that is there: for a new start, give another `--out` folder. `--pages 1-12,30` reads only those; the others stay on your list to look at.

## 2. Read every page

Look at every page of the set, also the ones it found nothing on: framing and foundation plans, schedules, details, energy forms, code tables. In `revise.json`, fill every empty field. `permitkit revise` refuses to draw while one is empty.

| Field | What to write |
|---|---|
| `changed_in_3d[]` and `by_hand[]`: `person_named_it` | `yes` when the person said they changed this, else `no`. A 3D often holds a change they forgot, or never meant. |
| `by_hand[].answer` | A part the kit does not draw: a wall height, a roof, furniture, or a new or removed part that no plan shows in lines. Draw it as in section 4 and say on which sheets, or say who draws it, or why no sheet shows it. |
| `beside_walls[].items[].goes` | What stands against a wall that moved: a toilet, a counter, an outlet. The 3D does not say whether it follows. Look at the sheets in `on` and write one of the ways in `can`: `with the wall`, `stays`, or, for a thing that runs out from the wall, `shorter` or `longer`: its end at the wall moves and its other end stays. One answer moves the thing on every sheet that draws it, and sets a printed size that ends at it to what is drawn. A note, a dimension or a shelf that belongs to the other wall stays. `runs_into` marks a spot the thing would land on when it goes along, such as the stove at the end of a counter: when `shorter` is in `can`, draw that as the draft and ask; else say in `answer` what no longer fits. `longer` needs the person's own words about this thing in the item's `person_said`; until then the thing `stays` and `ask_person` asks. A bought thing, such as a tub, gets neither shorter nor longer. `reads` holds the sizes in its name, such as "(72\" x 30\")": write what each says once it is shorter or longer. One that is still right as it was, such as a depth alone, also needs why in `reads_same`. Whether a real fixture may move is for the person: put it in `ask_person`, and the draft in `drawn_as`. |
| `other_sheets[].needs`, `who` | What the change asks of that page, and who decides it: "Header over the wider window", "the structural engineer". `needs` is `none` when the page does not show the change. |
| `sheets[].questions[].answer` | What you found. `near` holds the words printed around each moved part. Read them, and the names of the rooms, for a rule the change could break: accessible, egress, fire rating, a clearance. |
| `sheets[].questions[].ask_person`, `drawn_as` | A question only the person can decide, in plain words: "The entry gets 6 inches narrower and this unit is called accessible ready. Keep the old width?" Do not wait for the answer: draw the likeliest reading as a draft, and write in `drawn_as` what the sheets show until they answer. Both stay empty when there is nothing to decide. A fact only they know, such as a service rating, is not a reading: never print a guess. |
| `sheets[].questions[].person_said` | Their own words, copied, that answer this very question. "Go ahead" or "looks good" answers no question: leave it empty, and the question stays open. Never shorten, reorder or write what they did not say. |
| `standard_plan.answer` | The standard plan's name and number, or `none`. |
| `sheets[].stamp.answer` | Whose stamp or seal the sheet carries, or `none`. |
| `changes[].comment` | Resubmittal only: the City comment it answers, or who asked for it. |

Never fill a field to get past the refusal. "Not checked" is not an answer.

**A sheet that is an engineer's to change.** Where the moved part carries a braced panel, a header, a truss or a footing, do not draw the sheet, also when the command could. Give it `"leave": {"needs": "The panel left of the window is now 3'-3\", the schedule asks for 4'-0\"", "who": "the structural engineer"}`. It goes on the list for the person.

**A page it cannot place.** Do not guess either. Tell the person which page and why, in plain words. When the change on it is small and clear (one number in a table), draw it by hand as in section 4.

## 3. Tags and schedules

A window that got wider is no longer the type its tag names. Give it a tag of its own, and ask the person when they may want the whole type changed:

```
python3 -m permitkit retag patch/revise.json --part op-b2 --old B --new E --row 2 --set "4'-6\" x 4'-0\"=5'-6\" x 4'-0\""
```

This prints the new tag beside that opening on every sheet that draws it, and adds its row to the schedule on page 2: in the first empty row, or at the foot of the table. The row is a copy of the old tag's, with the words you give in `--set` changed. Read the whole old row first: the area, the header size and the U-factor may change too. Leave `--new` out to change the type's own row. The answer lists the pages where the tag stands in a picture: change those by hand.

The command knows a table by its ruled lines and its two sides. When it says that the row cannot be told (no side lines, no lines at all, or the tag in two tables), look at the sheet and add a box around the old tag's row, and that row alone: `--row-box 0.61,0.32,0.93,0.34`, as 0-1 fractions from the top left.

## 4. Add what the command missed

On an elevation the mark goes along with a window, and so does a height measured down from its sill. What stayed behind (another note, a leader that ends at it) comes as a question that starts "left where it was": move each one, or say why it still fits.

A thing against the moved wall that is too large to go along and that the kit cannot make shorter or longer, such as an L of counters, comes as a question too. Stretch it with two pieces, one for the edge at the moved wall and one for what stands in its middle, and set its printed size again. When it is a bought size, ask the person: a tub does not grow.

Each change has a `redraw` with these lists. Every box is a 0-1 fraction of the sheet, `[x0, y0, x1, y1]` from the top left. Add to them, or add a change of your own with an `id`, `what`, `box` and `redraw`:

| List | What it does |
|---|---|
| `pieces` `{from, to}` | Moves or stretches what is inside `from`. A line with one end inside is made longer or shorter. With `"whole": true` only marks that lie wholly inside move, and they keep their shape: use it for an outlet, a switch or a fixture on a moved wall. |
| `words` `{box, old, new, by}` | Sets a printed word again. `by` moves it along. |
| `cuts` `{box, within, keep}` | Takes lines away inside `box`. `keep`, here and in `fills` and `copies`: the boxes of marks left alone, such as a grid line that runs on through the wall. |
| `fills` `{box, from}` | Fills `box` with a copy of the lines at `from`, such as siding where a window was. |
| `rows` `{from, to, words}` | A copy of a schedule row with other words. |
| `adds` `{lines, like}` | New lines, `[x0, y0, x1, y1]` each, in the pen of the sheet's own line at `like`. |
| `drops` `{box}` | Takes out what lies wholly inside: a door's swing, a tag's bubble. In `cuts`, `drops`, `fills` and `copies` a place at an angle is `corners`, four points in order, with `box` or `to` around them (`from_corners` for `from`). |
| `copies` `{from, to}` | Draws a window, a door or a fixture once more at `to`. |

**Changes that touch each other.** What moves is drawn first, then what goes, then what is new, each on the sheet the last one left (a wall at an angle that goes, and a window that no longer fits its shorter wall, come out before anything moves): a change with `"step": 2` or higher has its boxes on that later sheet, not on the original. A change of your own without a `step` is drawn first, on the original.

**Your own drawing goes in the same `revise.json`.** What you want to draw over the kit's lines, or take away from them, is a change of your own with the next `step` after the last one there (up to 9): look at the sheet `revise` drew, take the boxes from it, add the change, run `revise` again. A box may lie on that of an earlier step. Never draw on a finished PDF of `revised/` in a second `revise.json`, never write over the kit's boxes to make room, and never join PDFs by hand: then nothing looks at the sheet, and what the kit put back gets lost. What you draw on a plan or an elevation is measured too: a wall, a window or a door that the 3D has where you drew, and the sheet does not have there, comes back in `look_again` (section 6). To change where one stands, change the 3D and draft again; a step of your own only brings the sheet to the 3D. A `redraw` comes before any `text`, `table`, `detail` or `remove` in the same place.

**New and removed walls, windows and doors.** On a floor plan in lines the command draws them: a removed one is cut out, with its swing and its tag, and the wall is closed again; a new wall takes the lines and hatch of one that is there; a new window or door is a copy of the nearest one of its kind, best one that stands the same way, and carries its tag when it is as large. A low wall the sheet shows, such as a bar's, is drawn too, and the counter against a removed one keeps its back. A wall at an angle is mitred where it ends with another wall; one that turns or moves goes and is drawn again, with its windows and doors. A curved wall is drawn in the straight pieces the 3D has. When two walls get shorter at the corner they shared, as when a corner of the house is cut off, both are cut back there. The sizes in line with it are set again: where a part goes, the numbers on both sides of its ticks become one, and where a window or door comes, its wall's string gets its ticks and numbers. The questions list each of them; read them against the sheet. They also say what is still yours: a tick whose number stands outside its two ends, a size for a new wall, for a door inside the house and for all that stands at an angle, the layers inside a new outside wall, a fire line that ran through a corner that is gone, the room names and sizes, a note whose leader ends at a removed wall, what a new wall runs through, the way a door opens, the schedule row (`retag`). On an elevation in lines a window or door is taken out or copied the same way, with the height measured from its sill, and siding is carried on where one was. An outside wall that is new or gone, all that stands at an angle on an elevation, and any view that is a picture or lies on a gray background, stay by hand. Whether a removed wall carries something is a question for the person and an engineer, always.

`text`, `table`, `detail` and `remove` from `revise-sheets.md` work here too. A new part that is drawn by hand is `copies` or `adds`, or a `detail` at the view's own scale; one that is gone is `cuts` with `fills`, or `remove`. A letter in a tag you drew is `text` with `"cover": false`: the white behind it would take part of the tag's outline. End a line you add at what stands in front of it, such as a vent. To draw on a page the command proposed nothing for, add it to `sheets`: `{"sheet_id": "A-5", "page_pdf": "original.pdf", "page": 7, "changes": [ … ]}`.

## 5. A picture or a scan

The command finds walls and windows in a picture, also when the page lies crooked, and redraws the dimension lines it can follow. It cannot read words there. So:

- It says which numbers it typed. The old ones are measured, not read: zoom in and check each against the print.
- Zoom in around every change. A number, tag or note that no longer fits goes in `words` with a `size` in points: `{"box": …, "old": "3'-6\"", "new": "4'-6\"", "size": 7.5}`. The old print in `box` is covered and the new one typed there. Copy `paper` from a word the command wrote, so the cover has the color of the scan. A bold mark in a bubble needs `"bold": true`.
- A schedule in a picture: give `retag` the box around the old tag's row, and what that row prints, cell by cell, also the empty ones: `--row-box 0.09,0.82,0.28,0.84 --cells "D | 2'-0\" x 3'-0\" | SLIDING | | U-0.30"`. Zoom in to read it. It copies the row as a picture and types only the tag and the words in `--set`. The table needs its ruled lines for this. Compare the new row with the ones above it.
- What stood against a moved wall (a counter, an outlet, a room name) stays where it was. Move it with `pieces`, and cover the spot it leaves with `wipes` `{box, paper}`. A piece takes everything in its box, so keep a printed size that stands close out of it. Do the same on every other sheet that shows the counter.
- A picture is cut and slid in one step: `wipes`, `pieces`, `fills` and `words` of your own there have the same `step` as the command's, in a box beside theirs. Over the command's box, use `remove`, `text` or `detail` with a later step.

## 6. Draw, look, hand over

```
python3 -m permitkit revise patch/revise.json      # writes patch/revised/
python3 -m permitkit preview patch/revised --dpi 100
```

`revise` measures the new sheets against the new 3D. When a line or a size is not where it should be, it refuses and says which. Then it lays each finished sheet beside its original and lists in `look_again` what looks damaged: a wall that stands and lost its fill, a dimension's end mark without its line, a line that now stops in the open, a short piece or a speck left over, a white patch that cuts off a line, a tag or a word, a new number printed on a line. On a plan and an elevation it also names a wall, window or door, also a new one, that is not where the 3D has it on a spot you drew on yourself ("mid: its face is not drawn where the new 3D has it"): put it there, or, when the sheet is right and the 3D is not, correct the 3D. A wall that the 3D shows whole and you drew with a door is such a case. It does not measure sections, walls at an angle on an elevation, or something you drew that the 3D does not have: read those yourself. `at` holds the places, as 0-1 boxes. **Zoom in on every one. Put back what was lost, in `revise.json`, and run again until each spot left is right as it is.** Take the leftover away with `cuts` or `drops`, carry a line on with `adds`, fill a wall with `fills`. A spot you leave (a leader whose wall is gone, and the architect has to say where it points now) you name in your answer, with the sheet and the place. Never hand over a sheet with a spot on that list that you did not look at.

The list finds what was lost, not what was drawn wrong. Look at every change at 150 to 200 dpi beside the same spot of the original too: does a line stop short, does a number sit on a line, is something left behind? Fix `revise.json` and run again. Do not call a sheet done while something stands in a wall: a refrigerator, a counter or a sink that the moved wall now cuts through, or that stands away from the wall it belongs to.

The set PDF in `revised/` holds every page of the original, with only the changed ones drawn anew. It is the next version of the plans: save it as one (`crossbeam_upload_plan_set`), and keep the 3D it matches with it. When every wall, opening and size is the same in both, say so as you send it (`3d-review.md` section 6). Never put it in place of the original.

When you made the final PDF in any other way, compare it before you hand it over. `look_again` is the same list, for every page that changed:

```
python3 -m permitkit compare plans.pdf final.pdf
```

On a resubmittal the clouds step aside for printed words. Changes in the same spot share one cloud (`one_cloud_with` in the report), and each keeps its own row in `response.md`; a slanted wall's cloud runs along it. Where the report says `cloud_crosses_words`, look, and give that change a `cloud` box of its own when a size or a tag is hard to read. Look for the first empty row of each sheet's own revision block. `revision_entry` takes one box for the number and one cell for each column: `{"box": …, "cells": [{"box": …, "text": "12/24/2026"}, {"box": …, "text": "Wider window"}]}`.

Your answer to the person starts with what is open, before any table of changes. The report has it in this order:

1. `still_to_ask_the_person`: each question, with what you drew for now (`drawn_as`). The sheets are a draft while this list has something in it. On a resubmittal `response.md` marks those rows, and nothing goes to the City before they are decided;
2. `changed_in_3d_but_not_named`: "Your 3D also has these changes, which you did not mention. Are they meant?";
3. `changes_a_pre_approved_plan`, when it is there;
4. `may_also_need_a_change`: every sheet with the reason and who has to decide, first what no longer fits, such as a braced panel that is now too short;
5. each spot of `look_again` that you left, with the sheet, what is missing there and who puts it right;
6. what changed, on which sheets, and the path of the PDF, then `beside_a_moved_wall`: what went along with the wall and what stayed, and `drawn_by_hand_or_not_at_all`: what the 3D has and no sheet shows;
7. `stamped_sheets_someone_must_adopt`: the sheet is theirs, and goes back to them before it is filed;
8. any page you could not place, and why.

`the_person_decided` holds their words and the questions each answers. One sentence beside many questions is a sign that some are still open: ask those again. After their answer, change only what it changes, and say which questions are still open.
