#!/bin/sh
set -e
cd "$(dirname "$0")"
uv venv -q --clear --python 3.13 --managed-python build/venv
python=build/venv/bin/python
[ -e "$python" ] || python=build/venv/Scripts/python.exe
uv pip install -q --python "$python" --require-hashes -r requirements.txt -r requirements-build.txt
"$python" -c "import sqlite3; v = sqlite3.sqlite_version_info; assert v >= (3, 51, 3), v"
"$python" -m PyInstaller --onefile --noconfirm --name nas-tidy --paths app --hidden-import main --hidden-import extract \
  --collect-submodules pypdf --collect-data guessit --collect-all babelfish --copy-metadata guessit \
  --exclude-module tkinter --add-data app/static:static nas_tidy.py
"$python" licenses.py
