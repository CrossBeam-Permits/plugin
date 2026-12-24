# Resume a session

Run these steps at the start of every session after the first.

1. Read `logs/release.md` for the last stage line and the current gate. Then read the last entries of `logs/decisions.md` and `logs/questions.md`.
2. Call `crossbeam_guide`. Pass the guide version from `logs/setup.md` in `check_version`.
3. Compare `metadata.version` in SKILL.md with the skill version in `logs/setup.md`. If the host loaded a newer version, record it and the output of `python3 -m permitkit modules` in `logs/setup.md` (`00-connect.md` section 3). If a CrossBeam tool the work needs is missing, use the tool map in `00-connect.md` section 4.
4. Call `crossbeam_list_conversations`. Match each open Ask AI conversation with its entry in `logs/code-decisions.md`. Read any answer that arrived after the last session with `crossbeam_get_conversation`. Ask each question still at `waiting` again (`05-code-questions.md` section 2, step 5).
5. Rebuild into a separate check folder: `python3 -m permitkit build project.json --out build-check --no-determinism`. Compare `file_sha256` in `build-check/build.json` with `file_sha256` in `build/build.json`. If they match, delete `build-check/`. If they differ, find the cause before you change anything, and record it in `logs/decisions.md`. Never rebuild over `build/` for this check.
6. Run `python3 -m permitkit history status project.json` (`versions.md`): the last version, what changed since, the open notes, and whether the 3D is behind the plans. If a 3D exists, `crossbeam_model_versions` shows whether it was changed since the last session; ask about any change the plans do not have (`3d-review.md` section 6).
7. Tell the owner the stage, the open questions and notes, and the next step in five lines or fewer.
