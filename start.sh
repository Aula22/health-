#!/usr/bin/env bash
# Builds the Global Awareness website on this computer (Linux or macOS) and shows it at http://127.0.0.1:8000
# It is the same website that GitHub Pages publishes: plain files, no sign-in, no database, nothing stored about visitors.
# Needs Python 3.12 or newer and an internet connection the first time (to install the libraries).
# Usage: ./start.sh            (set PORT=9000 to use another port)
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8000}"

PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "Python 3.12 or newer is needed. Install it from https://www.python.org/downloads/ and run this again." >&2
  exit 1
fi

[ -d backend/.venv ] || "$PY" -m venv backend/.venv
# shellcheck disable=SC1091
. backend/.venv/bin/activate
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r tools/requirements.txt

python tools/export_static.py --out _site     # builds the site into the folder _site (safe to repeat; it only ever replaces a folder it made)

echo
echo "Global Awareness is ready. Open this address in your browser:  http://127.0.0.1:${PORT}"
echo "Press Ctrl+C in this window to stop it."
exec python -m http.server "$PORT" --bind 127.0.0.1 --directory _site
