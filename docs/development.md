# Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
cd app && DATA_ROOT=/tmp/data CONFIG_DIR=/tmp/config uvicorn main:app --port 8765
```

| Check | Command |
|---|---|
| Tests (clouds need `rclone`) | `python3 -m pytest -q tests` |
| Random plans with power cuts | `python3 tests/random_plans.py 1` |
| The app from scan to undo | `python3 tests/program_check.py sh start.sh` |
| Style | `ruff check .`, `ruff format .`, `npx prettier@3.10.3 --write .` |

## Must stay true

- Never overwrite, never delete. Check again right before each move
- A duplicate goes only if another separate, unchanged copy is on disk
- Each step is saved right after its move, so a crash can be repaired
- Files of two home folders are never mixed
- Names can look the same and differ in Unicode form (NFC, NFD)
- A failed listing is not an empty folder
- Only configured rclone names, never connection strings
- One process per config folder, SQLite 3.51.3 or later, uvicorn with `--no-proxy-headers`
- Nothing from TMDB goes to the AI. IMDb only through its data files. Credit lines stay word for word

## Release

A pull request with a new version in `app/version.py` ([SemVer](https://semver.org)) and `CHANGELOG.md` ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/)). The merge builds the programs and the Docker image, and makes the tag and the release. Every merge also updates the demo on GitHub Pages.
