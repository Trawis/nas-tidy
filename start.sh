#!/bin/sh
set -e
here=$(cd "$(dirname "$0")" && pwd)
venv="$here/.venv"
if ! cmp -s "$here/requirements.txt" "$venv/installed.txt" || ! "$venv/bin/python" -c "import uvicorn" 2>/dev/null; then
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is needed: https://www.python.org/downloads/"; exit 1; }
  echo "Installing..."
  python3 -m venv --clear "$venv"
  "$venv/bin/python" -m pip install -q --disable-pip-version-check -r "$here/requirements.txt"
  cp "$here/requirements.txt" "$venv/installed.txt"
fi
exec "$venv/bin/python" "$here/nas_tidy.py" "$@"
