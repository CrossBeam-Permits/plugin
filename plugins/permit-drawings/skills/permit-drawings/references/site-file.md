# Starting from a feasibility report: the site file

Read this at stage 0 or 1 when the project folder has `site/site.json`, or when the owner or builder says a CrossBeam feasibility report came first ("draw plans for the report", "use the site analysis"). The feasibility-report skill writes the site file when its report is done (its `08-handoff.md`). It holds what the report found: the parcel, the zoning and hazards, the governing limits, the builder's site-visit measurements with how each was taken, the photos and the City questions. Import it, and nothing from the report is typed twice.

The format is `schemas/site-file.schema.json`; the feasibility skill ships the same file.

## 1. Import it

Write the `project` block first (title, owner, preparer, date, status label: `project-file.md`). Then:

```
python3 -m permitkit site site/site.json project.json            # dry run: what would change
python3 -m permitkit site site/site.json project.json --apply    # write it
```

Read the dry run before you apply. It lists the values it adds or updates, the conflicts it will not touch, the field-verify tags it adds, the project rules and code decisions it writes, and notes such as an unconfirmed parcel.

## 2. What it writes

| Into | What | How |
|---|---|---|
| `values` | Every site-file number, by its key | tape, laser, scan: MEASURED. Survey, record map, assessor: MEASURED from a confirmed parcel, else ASSUMED. GIS, photo, estimate, paced, owner: ASSUMED with an FV tag (FV-S1, ...) and the range the report gave. Lengths in feet become inches. |
| `sources` | `SF` (the site file), `SF-TAPE`, `SF-SCAN`, `SF-SURVEY`, `SF-RECORD`, one `SF-<photo id>` per photo | Each value names its source. |
| `field_verify` | One entry per estimate | Its FV tag prints on every sheet the value reaches, until someone measures it (`03-measure.md`). |
| `project` | `jurisdiction`; `address` when empty; `apn` and the owner of record (over OWNER NAME PENDING) from a confirmed parcel | Printed on the cover and in every title block. |
| `site` | zoning, overlays, hazards, the parcel match | The cover prints them; the engineer packet lists the hazards. |
| `images` | The aerial as `AER-SF` | Ready for the vicinity map on the cover. |
| `rules` | One `SF-<id>` rule for each site rule that names the value it checks | QA checks the drawn value against the limit from the first draft. A rule with `applies_when` gets no check: it becomes a `code_notes` entry with `conditions: true`, and the dry run says what to add to `rules` once stage 1 finds that the condition holds. |
| `logs/code-decisions.md` | One CD entry per site rule, numbered after the last entry | At the level the report reached: a limit prints on a sheet only at `quoted` or `primary-read` (`05-code-questions.md` section 3). An entry with no quote is `unquoted`. |
| `logs/questions.md` | The report's City questions as `Q-SF-<id>`, open | Ask or carry them as stage 1 and stage 5 say. |

Run it again after the report changes: it updates what it wrote before and finds its own log entries by their headings, so nothing doubles. It rewrites its own code-decision entries from the site file (record your own decision as a new entry, never by editing one of these), drops an `SF-` rule the site file no longer has, keeps a field-verify sign-off, and closes an FV-S tag when the site file now holds a measurement. It adds new City questions and never reopens one. A photo id may not be `TAPE`, `SCAN`, `SURVEY` or `RECORD`, and an aerial whose file is not in the project folder is skipped with a note.

## 3. What it never does

- It never overwrites a value from another source. The owner's taped answer outranks the report (non-negotiable 8). The dry run lists each conflict with both numbers: show the owner both and ask once.
- It never takes lot facts from an unsure parcel. Settle the parcel first (the feasibility skill's `02-site.md` section 2 says how).
- It never settles the scope. The site file's program and scope lines are the wish list; stage 1 still settles scope, room uses and the permit type with the owner. Copy the settled scope into `project.scope` for the cover.
- It never raises a code level. A report's `unquoted` limit stays unquoted until stage 5 gets the quote.

## 4. Then

- Stage 1: start from the program, but confirm each scope line with the owner.
- Stage 2: the site facts are in; skip what section 5 of `02-path.md` already has, and still confirm the parcel number against the assessor when the parcel match was not confirmed.
- Stage 3: measure first what the import tagged FV-S (`permitkit measure`).
- When the layout is open (a conversion, an addition, a new unit), offer layout options next (`layout-options.md`).
