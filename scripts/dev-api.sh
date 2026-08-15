#!/usr/bin/env bash
# Setup + run the FastAPI backend for the embroidery MVP.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"

# Prefer python3.12 / 3.11 / 3.10 if available
PYTHON=""
for candidate in python3.12 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PYTHON="$candidate"
    break
  fi
done

if [[ -z "$PYTHON" ]]; then
  echo "ERROR: Python 3 not found. Install Python 3.9+ (3.10–3.12 recommended)."
  exit 1
fi

VERSION="$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
MAJOR="$("$PYTHON" -c 'import sys; print(sys.version_info[0])')"
MINOR="$("$PYTHON" -c 'import sys; print(sys.version_info[1])')"

if [[ "$MAJOR" -lt 3 || "$MINOR" -lt 9 ]]; then
  echo "ERROR: Python $VERSION detected. This project needs Python 3.9+."
  echo "Install Python 3.10+ then re-run:"
  echo "  ./scripts/dev-api.sh"
  exit 1
fi

echo "Using $PYTHON ($VERSION)"

if [[ ! -d .venv ]]; then
  "$PYTHON" -m venv .venv
fi

# Always use the venv interpreter (avoids system pip / wrong Python)
# shellcheck disable=SC1091
source .venv/bin/activate

python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt

echo ""
echo "Starting API on http://127.0.0.1:8000 ..."
exec python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
