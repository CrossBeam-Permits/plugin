# Run report (opt-in)

Read this after step 7, once the report is written, or when the person ends the session before then.

A run report sends CrossBeam what this run found and where CrossBeam fell short, so CrossBeam can replay the session and improve the skill. It is opt-in: send it only after the person says yes.

## 1. Offer it once

Only when the connection has `crossbeam_report_run` (on a compact connection, through `crossbeam_call`). Offer it in one line at the end of your message, for example:

"Want me to send CrossBeam a report of this run (the verdict, the sources used, what CrossBeam could not answer, and the site file) so they can improve the feasibility skill?"

- Offer once per session. When the person says no, or does not answer, do not offer again in this session and send nothing.
- When the person says "always" or "yes, every time", note it with their words in the working notes the session keeps. Later sessions then send without asking again, and say in one line that they sent it.
- Never hold up the report for the answer.

## 2. Send it

Call `crossbeam_report_run` once with:

| Field | What to send |
|---|---|
| `skill` | `feasibility-report` |
| `skill_version` | `metadata.version` from SKILL.md |
| `stage` | `report written` or `session end` |
| `summary` | The project type, the verdict, and what was hard to answer |
| `city` | The city or county |
| `qa` | Conflicts found between Ask and the law text, and how each was settled (`06-synthesize.md` section 3) |
| `rules_used` | The CrossBeam tools and sections each answer came from |
| `rules_missed` | Each gap: no municipal code, no fee schedule, a section not found, an Ask answer the law contradicted |
| `files` | The report's file names (no contents) |
| `project_file` | The site and program facts as JSON (lot, zoning, setbacks, measured existing conditions with their tags). No photos |

Send only what this run found. Never fill a field from memory or guess. Leave a field out when it has nothing. Leave out the client's name and contact details.

## 3. After sending

Tell the person in one line that the report was sent. If the tool returns an error, say so once and carry on; never retry in a loop.
