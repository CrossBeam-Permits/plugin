# Draw a house that already exists

Read this when the owner wants an existing building drawn or put in 3D from photos, old plans, a scan or a description, with no permit in view yet: "draw my house", "make a 3D of my client's place", "here are some photos".

The goal is a set that looks like the house, soon, so the owner can correct it. It is not a permit set. This page replaces stages 1 to 5. Skip 7 to 10 too, and `logs/required-documents.md`. Every non-negotiable in `SKILL.md` still holds. When the owner later wants a permit, start at stage 1; section 6 says what carries over.

## 1. Read what they gave you first

1. Copy every file into `sources/`, with an `orientation_note` for each photo: which side of the house, and where the camera stood (`photo-to-plans.md` sections 1 and 2).
2. With an address, call `crossbeam_get_site_facts` for the lot and its aerial photo: true north, the outline of the roof, the street, the yard. Ask before you use a street photo of someone else's house.
3. For each side of the house, write one line: the windows and doors on each floor, **left to right as seen from outside, facing that side**. Do the same for each room you have a photo of.
4. Look for a side, a corner or a room that no photo shows. Ask for that photo by name ("the back, from the corner by the driveway"), and go on without it. The best set is one walk around the house: one photo from each corner, so that two sides show in each, then one square to each side. Four from the corners will do.
5. Mark each line with the photo or plan it came from. Old plans and photos can disagree: the photo decides what is there now, the plans decide its size (section 3).

## 2. One page of questions

Copy `templates/existing-house-questions.md` to `questions/`, fill in what you already know, and delete every question the files answered. Send what is left **once, on one page**, before you draw. This page is the one exception to the limit of five questions in `asking-the-owner.md`: a house has many facts, and a page the owner can answer in one sitting beats six rounds.

- Put one thing at the top: **a length they can tape**, best the front wall and one side wall from the same corner, end to end along the bottom of the siding. It sets the size of everything in the photos. It is the only size to ask for before you draw, and the drawing does not wait for it.
- Show your own reading beside a question when you have one: "I count two windows upstairs on the driveway side. Right?" A yes is quicker than a description.
- Attach a photo with the spot marked where words could confuse.
- "I don't know" is a good answer. Say so on the page.

**Do not wait for the answers.** Send the page, then draw the first set in the same turn, with the kit, up to version 1. A reply that only asks is not a first draft. None of these stops it:

| Missing | Do this |
|---|---|
| The address or the owner's name | Write `ADDRESS PENDING` and `OWNER NAME PENDING` in `project.json`; the kit refuses an empty field. Draw the house without its lot lines. The site plan shows the house, the street side and what the photos show, with north marked as not known. A 3D can be built with only the city, and put on the address later. |
| Sizes | Estimate them (section 3). |
| The inside | Draw the rooms the owner named, in a layout that fits the windows, doors and plumbing you can see. Print "ROOM LAYOUT IS AN ESTIMATE" on that plan. With no word about the rooms, draw the outside walls and leave the inside open. |
| A roof you see from two sides only | Read the ridge from the gable ends: the ridge runs from one gable to the other. |

## 3. Estimates on this path

`photo-to-plans.md` section 3 says a number read off a photo needs the owner's acceptance. On this path only, you may draw it first and ask after:

**With a taped length, and `crossbeam_photo_sizes` on the connection, work the sizes out.** It needs no 3D and no plans, only photos saved with the property (`crossbeam_add_photos`, which needs the address with its city and state).

- Mark the same corners in every photo that shows them. The corners of the house, at the bottom of the siding and at the top of the wall, are what tie one side to the next: mark those first, in every photo. Then the edges of each door and window, always on the same line (the opening, not its trim), and the ends of the ridge.
- Count from the front corner on the left: that is 0, 0, 0. One name for each line that things share: the bottom of the siding, the back wall, the top of the windows when they line up.
- A size it gives comes with a give or take. Use it. A size it leaves out has no number: look for another photo of that corner, or estimate it as below and say so.

**Without a tape, an address or that tool, compare** with something of known size in the same plane: a door, a stair riser, a garage door, a course of block or siding. Check it a second way when you can: the aerial photo, a room size on an old plan. One photo judged by eye is easily a foot off, more at the far end of a wall.

Either way:

- Record an estimate as ASSUMED with an FV tag, with the photo as its `source`. The 3D then says "estimated from a photo" on that part. Put how you got it and your margin in `note`: "worked out from P1 and P3, give or take 3 in.", or "P3, against a standard 80 in. door, give or take 6 in." A length they taped is MEASURED.
- The size of a wall, opening, floor, stair or built-in cabinet comes from old plans when they show it, also where a photo gives another number. Say both numbers and ask for one taped length. A loose thing, such as a refrigerator, takes the size in the photo.
- Close the chains anyway. Rooms and walls must add up to the outside of the house.
- Never call an estimate measured, and never let one support a code claim.
- A thing you cannot see and nobody described (a fireplace, a skylight, a deck) is left out and listed as open. Do not fill it in because houses usually have one.

Set `project.status_label` to `REVIEW — NOT FOR CONSTRUCTION`, and print one note on every plan: "DRAWN FROM PHOTOS AND THE OWNER'S DESCRIPTION. SIZES MARKED FV ARE ESTIMATES. NOT FOR PERMIT OR CONSTRUCTION."

## 4. Draw

Follow "Drawing only" in `06-draw.md`. Put the walls, openings, floors and roof in a `model3d` block (`3d-views.md` section 2), so that the set brings its own 3D (`plans-and-3d.md` section 6). Draw these sheets: site plan, a floor plan for each level, roof plan, four elevations, one section through the stairs. `3d-review.md` section 2 lists what each must say. Leave out the structural and energy sheets, and do not ask about them.

`model3d export` writes the building only. Put what the photos show around it into that JSON before you send it: the colors in `materials` (`surface`, `material`, `color`, and a `source` on every row), and the path, driveway, patio, trees and shrubs in `siteItems`. The field lists are in `crossbeam_save_model`. Leave out what only shows in the distance.

A house usually stands on a base, a foot or so above the lawn. Draw that base as a slab down to the ground, give the lawn its height (`top`), and name the slab, and every patio and step above the grass, as raised: `"design": {"outlook": null, "reason": "Nothing chosen yet.", "grading": {"points": [], "surfaces": [{"id": "BASE", "contact": "raised", "source": "P1"}]}}`. Without it the grass is drawn as a bank up to the walls.

Lay the drawing over the photos when you can: the corners and openings of the 3D, seen from the place each photo was taken. What is off shows at once.

Before you show it, look at each elevation next to the photo of that side. Count the openings left to right. Then check that each opening is the same on the plan, the elevation and the schedule.

## 5. Show, correct, build

1. Save version 1 (`versions.md`) and send the plans with your three least certain things named: "I am least sure about the stair direction, the bath window and the drop to the garage."
2. When a correction disagrees with a photo or a sheet, show the owner that photo or sheet and ask which is right **before you change anything**. People mix up left and right, front and back, before and after a remodel. If the picture is old, their word wins; write down which it was.
3. Fix, build, save the next version.
4. Show the 3D that comes with the drawings (`plans-and-3d.md` section 6). Nothing is built or paid. Then put each photo beside it: `crossbeam_see_model` with `spots`, the places `crossbeam_photo_sizes` gave for the photos. Fix what does not match, on the plans and in the 3D.
5. Only a set without its own 3D needs a build (`3d-review.md` section 3). Offer it once the owner says the plans look like the house, and wait for a yes: mistakes are cheaper to fix on the plans than after a build.

## 6. If it becomes a permit job

Start at stage 1. The drawings carry over; the estimates do not count as measurements. `python3 -m permitkit measure project.json` lists every FV value, ranked, and that is the tape checklist for stage 3.

## Exit condition

- Every file is in `sources/`, and the questions page and its answers are in `questions/` and `logs/questions.md`.
- Each opening on each side matches a photo, a plan or the owner's words, or it is listed as open.
- Every estimate has an FV tag and says where it came from.
- The owner has seen the plans, and each correction is in a saved version.
