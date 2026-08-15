# embroidary-designs

AI-assisted embroidery digitizing: artwork → production-ready **DST** (Barudan-first).

## Prerequisites

- **Python 3.9+** (3.10–3.12 recommended)
- **Node.js 18+** for the frontend

## Quick start

### Backend (FastAPI)

```bash
cd backend
python3 --version
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Shortcut: `./scripts/dev-api.sh`

### Frontend (Next.js)

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

```bash
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev
```

## If `pip install` fails on FastAPI

`No matching distribution found for fastapi` almost always means **Python/pip is too old or not the venv**.

```bash
python3 --version                  # need 3.9+
source backend/.venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt
```

## MVP flow

1. Upload PNG/JPG/WEBP
2. Set size (inches), fabric (default twill), patch/direct
3. Pipeline: clean → segment colors → classify → stitch rules → DST
4. Preview stitch paths and download `.dst` + `design.json`

## API

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Health check |
| POST | `/api/jobs` | Upload + settings → start job |
| GET | `/api/jobs/{id}` | Status |
| GET | `/api/jobs/{id}/preview` | Stitch preview payload |
| GET | `/api/jobs/{id}/design.json` | Internal design format |
| GET | `/api/jobs/{id}/export.dst` | DST download |

## Notes

- Stitch engine is rule-based (satin / tatami / underlay / pull compensation).
- Region geometry is bounding-box based in MVP; contour-accurate pathing is next.
- Bring 3–5 real art → DST → photo samples to tune quality.
