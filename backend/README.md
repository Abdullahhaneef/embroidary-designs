# Embroidery Digitizing API

**Requires Python 3.9+** (3.10–3.12 recommended).

## Setup

```bash
cd backend
python3 --version          # must be 3.9+
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Or from repo root:

```bash
./scripts/dev-api.sh
```

Health: `GET http://127.0.0.1:8000/api/health`

## Troubleshooting

### `No matching distribution found for fastapi...`

Usually the wrong Python/pip is being used (too old, or not the venv).

1. Check version: `python3 --version` → need **3.9+**
2. Always install with the venv interpreter:
   ```bash
   source .venv/bin/activate
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```
3. Do **not** use a global `pip` that points at another Python.
4. On Windows, if `python3` is missing, use `py -3.12 -m venv .venv`.
