# Fix sheets of a set the kit did not draw

Read this when someone has a plan set the kit did not draw (a designer's PDF, the set a CrossBeam PreCheck or city review read, a set the City commented on) and asks you to fix sheets: "fix my sheets", "fix these findings", "fix cr-15 on A-5", "answer the City's comments on my architect's set". Read it too when a change they kept in a 3D must reach such a set (`3d-review.md` section 6 says which sheets).

That set has no `project.json` and no sheet scripts, so it cannot be rebuilt. `python3 -m permitkit revise` draws each fix over the original sheet instead: the sheet's own page from the city's plan PDF, in colour and at full size. The original prints at its true size; each change paints its box white and draws the new note, table or detail there. Everything outside the change boxes stays the original. Never redraw the whole sheet to fix a note, and never edit the original file. It is the prior version, and `revise-report.json` records its SHA-256.

You work on a light copy and export onto the original, the way a video editor cuts on proxy files and renders from the camera originals. Look at a sheet only through `crossbeam_get_sheet_image` views: a whole-sheet view to find your way, then a `region` zoom to read fine print. Never look at a whole full-size sheet as an image: a picture is cut down to about the same size before you see it, so it shows no more detail than a zoom and fills the conversation. Every box is a 0-1 fraction of the sheet, so a box placed on a view lands on the same spot of the full-size page.

When the building changed in 3D and the sheets must follow, start with `patch-sheets.md`: it writes this file's `revise.json` for you.

A set drawn with the kit is fixed in `project.json` and the sheet scripts, then rebuilt (`09-city-corrections.md`), never with this.

## 1. Which round: ask when it is not clear

The round decides how every change looks:

| Round | When | How the changes look | `mode` |
|---|---|---|---|
| First submittal | The set has not gone to the City yet, and the person is fixing it from a CrossBeam PreCheck or review | Clean. No clouds, no delta tags, no revision entry. The sheet reads as if it had always been drawn that way. | `first_submittal` |
| Resubmittal | The person is answering City corrections or preparing a later round | Every change is clouded and tagged with the revision delta. Each sheet prints a revision entry in its own revision block, and `response.md` lists every change by the comment it answers. | `resubmittal` |

These point to a first submittal: a PreCheck, or "before I submit". These point to a resubmittal: a City corrections letter, City comment numbers, a Backcheck, "round 2" or "resubmit". When the conversation has not made the round clear, ask once, in chat, with exactly these words:

> Is this for your first submittal, or are you answering City corrections and want clouds for the modifications?

Write the answer as `mode` in `revise.json`. If there is a project folder, also add it to `logs/decisions.md`. Do not ask again in the same job.

## 2. What each fix asks, and on which sheet

- Call `crossbeam_get_finding_detail` for each finding. `change_on` lists each sheet the fix changes, with what to change there and who makes the change. A pin marked `evidence` is where the review saw the problem, not where the fix goes. An entry with `sheet` null names a `document` outside this set (calculations, a new sheet): `revise` cannot draw it, so tell the person who makes it, and draw a new sheet with the kit when it is one. When a finding has no `change_on`, read the sheets from `required_action`.
- Change only what the findings or comments ask (`09-city-corrections.md` section 2).
- Some values only the person knows: a service rating on the panel label, an eave distance to tape, an appliance list. Ask for those before you draw. Never print a guess. On a resubmittal, never send a sheet with a blank to fill in.
- When `who` names an engineer or another professional, or the sheet carries a stamp (`crossbeam_get_sheet_index`, `stamp`), the change is theirs. Say so once. You can draft it for them, but the revised sheet goes back to that professional to adopt before it is filed.

## 3. Get the originals

- For each sheet, call `crossbeam_get_sheet_image` with `download: true`. Fetch `download.vector_page.url` into the job folder before it expires (an hour), for example `curl -o revise/A-9.pdf "<url>"`, and give it to `revise` as that sheet's `page_pdf`. It is the sheet as its own one-page PDF: the city's page, turned upright, cut to what the views show, at the printed size. It needs no `dpi` or `paper_in`.
- Only when `vector_page` is an error (no page of the uploaded PDF matches the sheet, or an older review), fetch `download.url` (the page PNG) instead, for example `curl -o revise/A-9.png "<url>"`, and give it as `image` with the answer's `dpi`. When `dpi` is null, ask for the printed sheet size and give `paper_in` instead. Tell the person that sheet comes out on a picture of the page, not the city's own page.
- To find the box of each fix, zoom with `region` and use `find`. Every box is 0-1 of the whole sheet, with x from the left edge and y from the top, so a printed word's box copies straight into a change.
- For a box on blank paper, zoom in first and make sure nothing is printed there.

## 4. Write `revise.json`

Put it in the same folder as the sheet files:

```json
{"schema": "permitkit-revise/1", "mode": "resubmittal", "set_name": "cliff-dr-rev4",
 "source": {"project_id": "…", "output_id": "…"},
 "revision": {"n": 4, "date": "2026-11-28", "description": "Response to plan check comments"},
 "sheets": [{"sheet_id": "A-9", "page_pdf": "A-9.pdf",
   "revision_entry": {"box": [0.9385, 0.1025, 0.983, 0.1205], "text": "11/28/2026"},
   "changes": [
     {"id": "note12", "comment": "cr-23", "what": "Note 12 points at the load calculation",
      "box": [0.6595, 0.7727, 0.7965, 0.7829], "delta_corner": "tl",
      "text": {"size": 7.8, "lead": 1.17, "pad": 0.2, "hang": 10,
               "lines": ["12. SERVICE AND DWELLING LOAD CALCULATION PER CEC 220.82: SEE LOAD CALCULATION ON THIS SHEET."]}},
     {"id": "loadcalc", "comment": "cr-23", "what": "CEC 220.82 load calculation", "cover": false,
      "box": [0.632, 0.20, 0.79, 0.33], "table": {"size": 7, "widths": [5, 2, 1.6], "rows": [["LOAD", "BASIS", "VA"], ["…", "…", "…"]]}}]}]}
```

Each change has an `id`, `what` (one line for the report) and a `box`, and exactly one of these:

- `text`: `lines`, plus `size` in points. A line wraps to fit the box. Leading spaces indent it, and a wrapped line continues `hang` points further in. Optional: `lead` (line spacing, a multiple of `size`), `pad` and `bold_first`.
- `table`: `rows` (the first row is the header unless `header` is false), `size`, and optional `widths` (column shares).
- `detail`: `script` (a `.py` file in this folder whose `draw(v)` draws on a kit View, in real inches), `scale` (a true scale, "FULL SIZE" for a legend swatch) and `extents` [x0, y0, x1, y1]. Use this for a legend row, a small replacement detail or a line sample.
- `remove: true`: paints the box white and draws nothing. Use it when a finding says to delete a note.
- `redraw`: moves the sheet's own lines, and sets a printed word again in the sheet's own font (`patch-sheets.md` section 4). It needs `page_pdf`, not `image`. Use it to change one number or name: `{"words": [{"box": [ … ], "old": "4'-6\"", "new": "5'-0\""}]}`.

Other change fields:

- `cover` (default true) paints the box white first. Set it to false on blank paper, so a resubmittal cloud follows what you drew instead of the whole box.
- `leader_to` [x, y] draws a leader from a note or table to the spot it names.
- `comment` names the finding or City comment the change answers. A resubmittal requires it on every change.
- Resubmittal only: `delta_corner` (`tr`, `tl`, `br`, `bl`) keeps the delta tag off printed text. `cloud` [box] sets the cloud by hand when the automatic one would cross printed text. It must enclose `box`.

A resubmittal also needs `revision` and, on each sheet, a `revision_entry`. Use the next number after the highest delta in the sheet's revision block. The entry's box is the first empty row of that block. Its `text` prints beside the delta, in the format the block already uses (often the date alone). When the block has a column for each thing, give `cells` instead, one `{box, text}` per column, and `box` is the number's own cell.

Text size: read the neighbouring notes in a zoomed `crossbeam_get_sheet_image` and pick the `size` that matches. Most plan notes print at 6 to 9 points. A text layer's box heights cannot give it, because they differ from one PDF maker to the next.

Nothing is shrunk to fit. A note that does not fit its box fails, and the error gives the height it needs against the height the box has. Make the box taller (there is often room above or below), use the free paper beside the drawing, or choose a slightly smaller size that still matches the sheet. In a dense list, put the box's edges in the gaps between the printed lines.

## 5. Run, look, fix

```
python3 -m permitkit revise revise.json            # writes revised/
python3 -m permitkit preview revised --dpi 100     # revised/png/<sheet>.png
```

When `revise` lists `look_again`, zoom in on each of those places first: a line, a dimension or a wall's fill was cut there and not put back. Fix it, or name it to the person (`patch-sheets.md` section 6).

Look at every change zoomed in, at 150 to 200 dpi (crop the sheet PDF with `pdftoppm -r 200 -x … -y … -W … -H …`), next to its neighbours:

- Does the text size match theirs?
- Does a cloud or delta cross printed text?
- Did a cover box clip a neighbour's letters?

Fix `revise.json` and run again until each change reads like part of the sheet. Then check the whole sheet once at preview size.

## 6. Hand it over

`revised/` holds one PDF per sheet, the set PDF `<set_name>.pdf` and `revise-report.json`. A resubmittal also gets `response.md`. Tell the person which change answers which finding, on which sheet, and what is still theirs to do: a value to give, a professional to adopt a change.

- First submittal: the revised sheets replace the originals in the set they file. Offer a new CrossBeam check on the revised set only as a paid option they approve (non-negotiable 2).
- Resubmittal: write the response sheet from `response.md` (`templates/response-sheet.md`), then follow `09-city-corrections.md` sections 6 to 8 for mirroring and sending.
