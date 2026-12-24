# Versions of the set

Read this the first time you show the owner a build, and whenever notes come in, a 3D is built, or someone asks what changed.

A **version** is a set the owner saw. The kit numbers versions 1, 2, 3 and keeps, for each one, the notes behind it, the sheets that changed and the 3D built from it. A sheet's own version is the last one in which its drawing changed. It prints under the sheet number, so a sheet that carries over says so. Do this without being asked. Talk to the owner about versions, notes and sheets, never about how the history works.

`project.json` and the sheets are the source. The owner may try a change in the 3D first. When they keep one that is true of the building, offer to update the plans in the same reply, and after a yes bring it into `project.json` with `permitkit model3d import` (`3d-review.md` section 6). Never leave a kept change to the building only in the 3D without asking. An updated set does not need a new 3D when the 3D already shows the change.

## The loop

1. **Write down each note as it arrives**, in the owner's words, one command per note:

   ```
   python3 -m permitkit history note project.json --text "Lower the bedroom window" --sheets A-3 A-4
   ```

   `--sheets` names every sheet the note touches: a window is on the plan, the elevations and the schedule. Use `title-block` for a fix to the title block. The numbers are those of the last saved version, and the answer names each sheet with its title: check them. Leave it out for a sheet that does not exist yet. Add `--by` when the note is not the owner's. For a note that came from looking at a 3D, add `--seen-on <3D number>`, and decide what it is about: the building (the default), or only the picture (`--about 3d`), such as furniture the plans do not show.
2. **Draw, build, run QA.** `build` prints `changed_since`: the sheets that differ from the last version. Read it every time. A sheet you did not mean to change is a mistake to fix now.
3. **Save the version before the owner sees the set**, and before it goes to CrossBeam, the 3D or the city:

   ```
   python3 -m permitkit history save project.json --summary "Lower bedroom window, new pantry" --notes 3 4
   ```

   `--notes` lists the notes this version answers (`all` for every open note about the plans). Do not list a note you only partly did. The save redraws the set from its own copy and refuses if one PDF differs, so any version can be drawn again. That holds while sheets read only files in the project folder.
4. **Act on the two lists it prints.** `note_but_no_change`: a note names a sheet that did not change, so a fix was missed or the note names the wrong sheet. `change_but_no_note`: a sheet changed and no note asked for it. If a note does explain it (a cover's sheet index, a "see A-5" reference), add the sheet with `history note project.json --id 3 --sheets A-3 A-4 A-0`. If nothing explains it, look at the sheet and tell the owner.
5. **Record each 3D when it is built**, with the version it came from:

   ```
   python3 -m permitkit history model project.json --version 6 --project-id <CrossBeam project> --job <build job>
   ```

   `--file` keeps a copy of the model file. `--notes` lists the 3D-only notes it fixes. Before a new build, say which changes made only in the old 3D the new one will not have.
6. **Tell the owner** in a few lines: the version, which sheets changed and why, which did not, the open notes, and whether the 3D is behind the plans. `history/CHANGES.md` has all of it in plain words. Never edit it; it is written from `history/versions.json`.

A round of small tries you look at alone is not a version. Do not save one per build.

## Questions it answers

| Question | Command |
|---|---|
| Where do we stand? Is the 3D behind? | `history status project.json` |
| What changed since version 4, or since the set the city has? | `history compare project.json 4` (or `4 6`): the sheets, the words that came and went, new numbers, the notes |
| Can I see or go back to version 3? | `history restore project.json 3` writes its source and PDF to `restored-v3/`. To go back, copy every file it lists under `source` over the current ones (attached PDFs and images too), build, and save a new version. Never remove a version. |
| Is the history intact? | `history check project.json` |
| Can another session, or another computer, go on from here? | `history pack project.json` writes one zip of the last saved version. There, `history unpack <zip> --out <new folder>`. |

An owner who drops a note: `history note project.json --id 5 --close "Owner kept the wall"`.

## How it compares

- It compares what each sheet draws, with no tolerance, so a "see A-5" that became "see A-8" counts as a change. The shared title block (date, release label, revisions) is compared once for the whole set and listed apart.
- A sheet keeps its history when it is renumbered, retitled or its script is renamed, and when it is taken out and comes back.
- A new number alone is not a new sheet version: the drawing is the same. The renumbering is listed, so give the city that list too.
- A sheet changed and then changed back is not listed as changed.
- After a kit update, the last version is redrawn with the new kit before the comparison. A change in how the kit draws is not a change to the plans.
- An attached PDF counts as changed when the file changed.
- Everything is a plain file inside `history/`. Nothing needs git, and nothing leaves the project folder. One project file per folder: the history belongs to the folder. Keep the folder: a new session picks the work up from it (`resume.md`).

## Hand the source on

`history pack` holds what the last saved version is drawn from: `project.json`, the sheet scripts, attached PDFs, the images its sheets print, and every note. It draws the set from the zip alone, with the project folder out of reach, before it writes it. `same_set_checked` says the PDFs came out the same as the saved ones; it is false when another kit version drew them. To pack an older version, `restore` it and pack that folder.

- Edits after the last save are not in it. Save the version first.
- The set PDF, the 3D and the files of earlier versions are not in it. The history goes on from the packed version.
- A photo no sheet prints is left out, and `left_out` names it. A printed photo goes in without its place, date or camera.
- From the sheet folders only scripts, tables, text and fonts go in. Anything else there is named in `left_out`. A script finds its own files by a path from `__file__`.
- An attached PDF goes in as it is (`attached_as_is`), with whatever its maker left in it: a name, a date, a file inside it.
- It holds the owner's own words. Give it only to people who may change the set.

`history unpack` runs nothing. The sheets are Python that runs on this computer when you build: read them first, and do not build a set from someone the owner does not know.

It covers sets the kit draws. For a set the kit did not draw, `revise-sheets.md` writes its own list of changes.
