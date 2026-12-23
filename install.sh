#!/usr/bin/env bash
# Creates a private Python environment here and installs Varikal into it.
set -euo pipefail
cd "$(dirname "$0")"
PY=""
for c in python3.12 python3.13 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(not (3,10) <= sys.version_info[:2] <= (3,13))'; then PY=$c; break; fi
done
[ -n "$PY" ] || { echo "Python 3.10 to 3.13 is needed: https://www.python.org/downloads/"; exit 1; }
"$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt -r requirements-ml.txt
if [ "$(uname)" = Linux ] && ! ldconfig -p 2>/dev/null | grep -q libportaudio; then
  echo "For sound in the preview, also run: sudo apt install libportaudio2"
fi
echo "Done. Start Varikal with ./run.sh"
