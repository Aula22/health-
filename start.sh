#!/usr/bin/env bash
# Starts Global Awareness on this computer (Linux or macOS) and prints the address to open.
# Needs Python 3.12 or newer and an internet connection the first time (to install the libraries).
# Usage: ./start.sh            (set PORT=9000 to use another port)
set -euo pipefail
cd "$(dirname "$0")/backend"
PORT="${PORT:-8000}"

PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "Python 3.12 or newer is needed. Install it from https://www.python.org/downloads/ and run this again." >&2
  exit 1
fi

[ -d .venv ] || "$PY" -m venv .venv
# shellcheck disable=SC1091
. .venv/bin/activate
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt

python -m app.cli init-db            # creates the tables in a local file (safe to repeat)
python -m app.cli seed               # countries and the source registry (safe to repeat)
# The two real organizations in the Ways to Help directory (researched from their own pages, not verified).
python -m app.cli org-import ../data/organizations/listings.json --reviewer "AI-assisted research, not a human review"

echo
echo "Global Awareness is starting. Open this address in your browser:  http://127.0.0.1:${PORT}"
echo "Press Ctrl+C in this window to stop it."
exec python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port "$PORT"
