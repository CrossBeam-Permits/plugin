# Step 8: Hand off to the drawings (the site file)

Read this when the report is done and the project goes on to drawings, or when the person asks for plans, layout options or a plan set after the report. The permit-drawings skill starts where this report ends: the same lot, the same rules, the same measurements. Write them once, in `site/site.json`, and the drawing skill imports them with one command (`permitkit site`), so nobody retypes a number and every number keeps where it came from.

The format is `templates/site-file.schema.json` (the drawing skill ships the same file). `examples/site-file.json` shows a filled one; its values are invented, so copy the shape, never a value.

## 1. Where it goes

Write `site/site.json` in the project folder, beside the report. The inspection report, its photos (`site/photos/`) and the aerial go in the same `site/` folder, so the paths in the file are relative to the project folder and still work when the folder moves. A host that cannot save files gives the person the JSON as a file to download and keep with the report.

## 2. What goes in

| Field | From | Notes |
|---|---|---|
| `address`, `parcel` | Step 2 | `parcel.match` is `confirmed` only when step 2 section 2 settled the parcel. The drawing skill takes the APN, the owner of record and document lot sizes only from a confirmed parcel. |
| `jurisdiction` | Step 2 | `name` as it prints on a cover: CITY OF LOS ALAMITOS, COUNTY OF ORANGE (UNINCORPORATED). |
| `zoning`, `hazards` | Step 2 site facts | One hazard row per layer that matters to design or engineering, with what the source says, including NOT MAPPED. |
| `program` | Step 1 | The wish list as scope lines. The drawing skill still settles the scope with the owner. |
| `inspection`, `photos` | `inspection-report.md` | Date, template name and the report file; each photo with its caption and facing. |
| `values` | Steps 1 and 2 | Every number about the lot and the existing buildings, with `how` and `tag` (section 3). |
| `aerial` | Step 2 section 3 | Only when you saved the image: its path, `north_deg` (0 when north is up), and the provider and date the tool reported. |
| `rules` | Steps 3 and 4 | Each governing limit in the fit table (section 4). |
| `questions` | Section 9 of the report | The Ask the City list, each with the department and what it blocks. |

## 3. Values

- The key becomes the drawing project's value name: short, plain, snake_case, saying what it measures: `lot_w`, `garage_ext_w`, `garage_plate`, `dist_garage_rear_line`, `house_to_garage`.
- `v` and `unit` as measured (`ft` or `in` for lengths, `sf` for areas). Leave feet as feet: the import converts them. Only a feet-and-inches reading becomes inches (`inspection-report.md` section 2).
- `how` from `inspection-report.md` section 2. Site facts read off GIS are `gis`; a lot size from the assessor is `assessor`; a distance read off the aerial is `photo`.
- `tag`: `FIELD` for the visit, `CROSSBEAM` for site facts, `CODE` for a value read in a recorded document, `INFERRED` for your reading.
- `between`, `range`, `photo` and `source` whenever you have them. An estimate with a range lets the drawing skill tell a sure failure from a maybe.

What the import does with them: tape, laser and scan become MEASURED; survey, record map and assessor become MEASURED only from a confirmed parcel; everything else becomes ASSUMED with a field-verify tag that stays on the drawings until someone measures it.

## 4. Rules

One entry per limit in the fit table that the drawings must hold (setbacks, height, coverage, floor area, unit size, separation, parking). For each:

- `requirement` in one sentence, `citation` and `edition` as you read them, `applies_when` for a condition.
- `op`, `limit` and `unit` only when the law text you read writes the number.
- `level`, honestly:
  - `quoted`: a CrossBeam tool returned the verbatim quote that holds the limit, and you copied the quote into `quote`;
  - `primary-read`: you read the section text yourself in this session (tag `CODE`) and copied the words that hold the limit into `quote`;
  - `unquoted`: everything else, including an Ask answer without the quote, a summary, and an `INFERRED` reading.
  The drawing skill prints a limit on a sheet only at `quoted` or `primary-read`; an entry without a quote imports as `unquoted` whatever its level says.
- `check`: only when the limit applies to one value in `values`, such as a rear setback to `$dist_garage_rear_line`. The drawing kit then checks that value against the limit from the first draft.
- Never put a rule in the file that the report did not state, and never upgrade a level.

## 5. Before you hand it over

1. Every value has `how` and `tag`, and no estimate is written as `tape`.
2. `parcel.match` matches step 2; the address and APN agree with the report.
3. Every rule's level matches what you actually read; every `quoted` or `primary-read` rule has its quote.
4. Every path points inside the project folder.
5. The questions match the report's Ask the City list.

Then tell the person in one line: the drawing skill can now start from this lot ("install the CrossBeam permit-drawings skill and draw plans from site/site.json"), and offer layout options as its first step when the scope is a conversion, an addition or a new unit.
