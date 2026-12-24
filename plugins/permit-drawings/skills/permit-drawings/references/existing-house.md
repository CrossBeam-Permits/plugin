# Draw a house that already exists

Read this when the owner wants an existing building drawn or put in 3D from photos, old plans, a scan or a description, with no permit in view yet: "draw my house", "make a 3D of my client's place", "here are some photos".

The goal is a set that looks like the house, soon, so the owner can correct it. It is not a permit set. This page replaces stages 1 to 5. Skip 7 to 10 too, and `logs/required-documents.md`. Every non-negotiable in `SKILL.md` still holds. When the owner later wants a permit, start at stage 1; section 6 says what carries over.

## 1. Read what they gave you first

1. Copy every file into `sources/`, with an `orientation_note` for each photo: which side of the house, and where the camera stood (`photo-to-plans.md` sections 1 and 2).
2. With an address, call `crossbeam_get_site_facts` for the lot and its aerial photo: true north, the outline of the roof, the street, the yard. Ask before you use a street photo of someone else's house.
3. For each side of the house, write one line: the windows and doors on each floor, **left to right as seen from outside, facing that side**. Do the same for each room you have a photo of.
4. Mark each line with the photo or plan it came from. Old plans and photos can disagree. The photo shows what is there now.

## 2. One page of questions

Copy `templates/existing-house-questions.md` to `questions/`, fill in what you already know, and delete every question the files answered. Send what is left **once, on one page**, before you draw. This page is the one exception to the limit of five questions in `asking-the-owner.md`: a house has many facts, and a page the owner can answer in one sitting beats six rounds.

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

- Record it as ASSUMED with an FV tag. Put the photo, what you compared it with and your margin in `note`: "P3, against a standard 80 in. door, give or take 6 in."
- Compare with something of known size in the same plane: a door, a stair riser, a garage door, a course of block or siding. Check it a second way when you can: the aerial photo, a room size on an old plan.
- Close the chains anyway. Rooms and walls must add up to the outside of the house.
- Never call an estimate measured, and never let one support a code claim.
- A thing you cannot see and nobody described (a fireplace, a skylight, a deck) is left out and listed as open. Do not fill it in because houses usually have one.

Set `project.status_label` to `REVIEW — NOT FOR CONSTRUCTION`, and print one note on every plan: "DRAWN FROM PHOTOS AND THE OWNER'S DESCRIPTION. SIZES MARKED FV ARE ESTIMATES. NOT FOR PERMIT OR CONSTRUCTION."

## 4. Draw

Follow "Drawing only" in `06-draw.md`. Draw these sheets, because the 3D is built from them: site plan, a floor plan for each level, roof plan, four elevations, one section through the stairs. `3d-review.md` section 2 lists what each must say. Leave out the structural and energy sheets, and do not ask about them.

Before you show it, look at each elevation next to the photo of that side. Count the openings left to right. Then check that each opening is the same on the plan, the elevation and the schedule.

## 5. Show, correct, build

1. Save version 1 (`versions.md`) and send the plans with your three least certain things named: "I am least sure about the stair direction, the bath window and the drop to the garage."
2. When a correction disagrees with a photo or a sheet, show the owner that photo or sheet and ask which is right **before you change anything**. People mix up left and right, front and back, before and after a remodel. If the picture is old, their word wins; write down which it was.
3. Fix, build, save the next version.
4. Offer the 3D once the owner says the plans look like the house (`3d-review.md`), and wait for a yes to the build. Mistakes are cheaper to fix on the plans than after a build.

## 6. If it becomes a permit job

Start at stage 1. The drawings carry over; the estimates do not count as measurements. `python3 -m permitkit measure project.json` lists every FV value, ranked, and that is the tape checklist for stage 3.

## Exit condition

- Every file is in `sources/`, and the questions page and its answers are in `questions/` and `logs/questions.md`.
- Each opening on each side matches a photo, a plan or the owner's words, or it is listed as open.
- Every estimate has an FV tag and says where it came from.
- The owner has seen the plans, and each correction is in a saved version.
