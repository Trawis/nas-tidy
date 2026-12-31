# Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
cd app && DATA_ROOT=/tmp/data CONFIG_DIR=/tmp/config uvicorn main:app --port 8765 --no-proxy-headers
```

| Check | Command |
|---|---|
| Tests (clouds need `rclone`) | `python3 -m pytest -q tests` |
| Random plans with power cuts | `python3 tests/random_plans.py 1` |
| The app from scan to undo | `python3 tests/program_check.py sh start.sh` |
| Updates with two real programs, the second one newer | `python3 tests/update_check.py OLD NEW`, as a systemd service: `sudo python3 tests/update_check.py OLD NEW --service` |
| Site with demo, manual and algorithms, in `dist/demo` | `python3 demo/build.py && python3 demo/pages.py` |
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
- An update is a job, so no file action runs next to it. The old version comes back if the new one doesn't answer
- The updater that runs as root takes only the words `update` and `rollback` from the app
- Before a program is replaced, everything it still needs must be loaded: PyInstaller reads modules from that file
- A new format of the database, `login.json` or `folders.json` needs a higher `SCHEMA` in `app/core.py`
- Nothing from TMDB goes to the AI. IMDb only through its data files. Credit lines stay word for word

## FFmpeg

`ffmpeg.sh` builds it from the official source, only for reading local videos. New version:

1. Change version and checksums in `ffmpeg.sh`
2. **Actions → FFmpeg → Run workflow**: builds all systems into a draft release `ffmpeg-<version>`
3. Put version, sizes and SHA-256 of the draft into `app/ffmpeg.py`, the version into the links in the README and the manual
4. Publish the draft before the next version of the app

## Release

A pull request with a new version in `app/version.py` ([SemVer](https://semver.org)) and `CHANGELOG.md` ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/)). The merge builds the programs and the Docker image, and makes the tag and the release. Every merge also updates the site on GitHub Pages.
