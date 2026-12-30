#!/bin/sh
set -e
cd "$(dirname "$0")"
run() {
  uv run --python 3.13 --managed-python --no-project --with-requirements requirements.txt \
    --with-requirements requirements-build.txt "$@"
}
run python -c "import sqlite3; v = sqlite3.sqlite_version_info; assert v >= (3, 51, 3), v"
run pyinstaller --onefile --noconfirm --name nas-tidy --paths app --hidden-import main --hidden-import extract \
  --collect-submodules pypdf --collect-data guessit --collect-all babelfish --copy-metadata guessit \
  --exclude-module tkinter --add-data app/static:static nas_tidy.py
run python licenses.py
