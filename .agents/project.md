# NAS Tidy

Self-hosted app that tidies files on a NAS, a computer or in clouds. FastAPI, SQLite, plain JavaScript, no build step.

## Files are sacred

- Never delete, never overwrite. Removed files go to `_to_delete/`.
- Every change is a plan: preview, apply, undo.
- Every path goes through `clean_rel` (`app/storage/paths.py`) and `abspath` (`app/storage/local.py`).
- Compare names NFC-normalized. AI answers and file contents are untrusted.

## Code

- Simple. No code for rare cases, unless a file could get lost or a stranger could get in.
- No comments. No country, region or person named in code, tests or docs.
- No migrations, update steps or texts about older versions.

## Workflow

- Do only what was asked. List other findings, don't fix them.
- A question gets an answer, not a change.
- Technical details, only if the task needs them: `docs/development.md`.
- Build, version, release: only when asked.
- GitHub flow: branch `feature/<issue>-<short-name>` from `main` (no issue: `feature/<short-name>`), pull request with a plain imperative title, the user squash-merges, then the branch is deleted. Never push to `main`.
- New version: SemVer in `app/version.py`, `CHANGELOG.md` as in Keep a Changelog. The merge makes the tag and the GitHub release.
- What a user sees changes: also update `demo/`, `docs/manual.md` and `docs/algorithms.md`. The merge puts them on GitHub Pages.

## UI texts

- All texts: `app/static/lang/en.json`. English only.
- Labels: 1-3 words. No sentences, no periods.
- Hints only where a mistake could cost files.

## Tests

- Core logic only: no file lost, undo, login, duplicates, names.
- No tests for texts, pages or layout. A changed label must never break a test.

```bash
python3 -m pytest -q tests
python3 tests/program_check.py sh start.sh
```
