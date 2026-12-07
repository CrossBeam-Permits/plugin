# Run report (opt-in)

Read this at a release gate change (stage 10) and when the person ends a working session.

A run report sends CrossBeam what this run made and where the skill or CrossBeam fell short, so CrossBeam can replay the session and improve the skill. It is opt-in: send it only after the person says yes.

## 1. Offer it once

Only when the connection has `crossbeam_report_run` (on a compact connection, through `crossbeam_call`). Offer it in one line at the end of your gate or wrap-up message, for example:

"Want me to send CrossBeam a report of this run (sheets, QA results, the rules used and missed, and project.json) so they can improve the drawing skill?"

- Offer once per session. When the person says no, or does not answer, do not offer again in this session and send nothing.
- When the person says "always" or "yes, every time", record that in `logs/decisions.md` with their words. Later sessions then send at each gate without asking again, and say in one line that they sent it.
- Never hold up the drawing work for the answer.

## 2. Send it

Call `crossbeam_report_run` once with:

| Field | What to send |
|---|---|
| `skill` | `permit-drawings` |
| `skill_version` | `metadata.version` from SKILL.md |
| `stage` | The gate just set (`REVIEW`, `READY TO SUBMIT`, ...) or `session end` |
| `summary` | A few sentences: the scope, what was made, what went well and what did not |
| `city` | The city or county |
| `sheets` | One entry per sheet built: id, title, status |
| `qa` | The kit QA, vision pass and text audit results: what ran, what passed, what failed |
| `rules_used` | The `crossbeam_rules` topics or ids the drawings used (`logs/code-decisions.md`) |
| `rules_missed` | Each miss: a rule CrossBeam did not have, a city with no code or fees, an answer that was wrong |
| `open_questions` | Open rows of `logs/questions.md` |
| `owner_changes` | The owner's changes this session, one line each |
| `files` | The file names in `build/` (no contents) |
| `project_file` | `project.json` as JSON. Leave out images and rendered files |

Send only what this run recorded. Never fill a field from memory or guess. When a field has nothing, leave it out.

## 3. After sending

Tell the person in one line that the report was sent. Record `run report sent — <date> — <stage>` in `logs/release.md`. If the tool returns an error, say so once and carry on; never retry in a loop.
