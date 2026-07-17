# embroidary-designs

AI-assisted embroidery digitizing: artwork → production-ready **DST** (Barudan-first).

## Quick start

### Backend (FastAPI)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend (Next.js)

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

Set API URL if needed:

```bash
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev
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
