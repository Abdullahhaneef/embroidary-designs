# AI Embroidery Digitizing — MVP & Flow Diagrams

## MVP Goal

A web app that turns artwork into a **production-ready DST** for Barudan machines (patches on twill first), using **AI-assisted segmentation** plus a **rule-based stitch engine**.

**Success for MVP:** upload a simple logo → get a DST that sews cleanly on Barudan with minimal manual correction.

---

## MVP Scope

### In scope

| Area | What ships |
|---|---|
| Upload | PNG, JPG, SVG |
| Prep | Auto clean / contrast / noise reduction |
| Structure | Color detection, region segmentation, vector-like contours |
| Classification | Text → satin, fills → tatami, borders → satin |
| Inputs | Size (inches), fabric (default twill), patch vs direct |
| Stitch engine | Satin, tatami, underlay (edge run + zigzag), pull compensation, min-trim pathing |
| Preview | Basic stitch simulation (colors + stitch paths) |
| Export | DST + internal editable JSON |
| Stack | Next.js frontend, FastAPI backend |

### Out of scope (Phase 2+)

- Full editable canvas (drag regions, live density tweaks)
- Thread-break optimization heuristics beyond basic pathing
- PES / EXP / JEF / EMB export
- Multi-user auth / customer portal
- Complex photo-face digitizing quality guarantees

---

## Screens (MVP UI)

1. **Upload** — drop artwork
2. **Settings** — size, fabric, patch/direct
3. **Processing** — progress of clean → segment → stitch
4. **Preview** — stitch simulation + color stops
5. **Export** — download DST (+ JSON design)

---

## Flow 1 — End-to-end user journey

```mermaid
flowchart TD
  A[User opens app] --> B[Upload PNG / JPG / SVG]
  B --> C[Auto image clean + enhance]
  C --> D[Detect colors and shapes]
  D --> E[User sets size / fabric / patch mode]
  E --> F[Classify regions: text / fill / border]
  F --> G[Generate stitches with rules]
  G --> H[Optimize path: entry exit trims]
  H --> I[Show stitch preview]
  I --> J{Acceptable?}
  J -->|Yes| K[Export DST + JSON]
  J -->|No - MVP| L[Re-upload or adjust size/fabric and regenerate]
  K --> M[Sew on Barudan / validate]
```

---

## Flow 2 — System architecture

```mermaid
flowchart LR
  subgraph Frontend["Frontend — Next.js"]
    UI[Upload / Settings / Preview / Export]
  end

  subgraph Backend["Backend — FastAPI"]
    API[API + Job Queue]
    IMG[Image Pipeline<br/>OpenCV + Pillow]
    VEC[Vectorization<br/>Potrace / contours]
    AI[Segmentation + OCR assist]
    ENG[Rule-based Stitch Engine]
    DST[DST Exporter]
  end

  subgraph Store["Storage"]
    RAW[Raw uploads]
    JSON[Design JSON]
    OUT[DST files]
  end

  UI --> API
  API --> IMG --> VEC --> AI --> ENG --> DST
  API --> RAW
  ENG --> JSON
  DST --> OUT
  OUT --> UI
  JSON --> UI
```

---

## Flow 3 — Processing pipeline (backend job)

```mermaid
flowchart TD
  U[Upload received] --> J[Create job_id]
  J --> C1[Decode image]
  C1 --> C2[Clean: denoise, contrast, flatten bg]
  C2 --> C3[Color quantize]
  C3 --> C4[Segment regions / masks]
  C4 --> C5[Contour → polygons]
  C5 --> C6[Optional OCR / text hint]
  C6 --> C7[Classify each region]
  C7 --> C8[Apply fabric + size params]
  C8 --> C9[Generate underlay]
  C9 --> C10[Generate satin / tatami]
  C10 --> C11[Pull compensation]
  C11 --> C12[Path optimize: min trims]
  C12 --> C13[Write Design JSON]
  C13 --> C14[Write DST]
  C14 --> C15[Job complete → preview data]
```

---

## Flow 4 — Shape classification & stitch selection

```mermaid
flowchart TD
  R[Region geometry] --> T{Looks like text?<br/>OCR or thin columns}
  T -->|Yes| S[Satin stitch]
  T -->|No| B{Is outline / border?}
  B -->|Yes| SB[Satin border]
  B -->|No| A{Area large enough for fill?}
  A -->|Yes| F[Tatami fill]
  A -->|No| N[Narrow satin or skip / warn]

  S --> P[Density from column width + fabric]
  SB --> P
  F --> P
  P --> U[Add underlay: edge run + zigzag]
  U --> PC[Apply pull compensation]
  PC --> PATH[Order into stitch sequence]
```

---

## Flow 5 — Stitch parameter decision

```mermaid
flowchart LR
  IN[Inputs] --> F[Fabric preset]
  IN --> SZ[Design size inches]
  IN --> MODE[Patch or direct]
  IN --> TYPE[Stitch type]

  F --> TABLE[Param table]
  SZ --> TABLE
  MODE --> TABLE
  TYPE --> TABLE

  TABLE --> D[Density]
  TABLE --> UL[Underlay style]
  TABLE --> PULL[Pull compensation mm]
  TABLE --> ANGLE[Fill angle]

  D --> ENG[Stitch engine]
  UL --> ENG
  PULL --> ENG
  ANGLE --> ENG
```

**MVP defaults (from brief):**

| Param | Default |
|---|---|
| Fabric | Twill |
| Satin density | 0.35–0.40 mm |
| Fill density | 0.45–0.50 mm |
| Underlay | Edge run + zigzag |
| Pull compensation | 0.2–0.4 mm |
| Export | DST |

Exact values resolve from fabric + stitch type + column width.

---

## Flow 6 — Design JSON → DST export

```mermaid
flowchart TD
  DJ[Design JSON] --> V[Validate regions + units]
  V --> SEQ[Order color blocks / objects]
  SEQ --> ST[Expand to stitch points X Y]
  ST --> CMD[Map to DST commands:<br/>stitch / jump / color change / end]
  CMD --> BIN[Write binary DST]
  BIN --> DL[Return download URL]
```

---

## Flow 7 — MVP job states

```mermaid
stateDiagram-v2
  [*] --> uploaded
  uploaded --> cleaning
  cleaning --> segmenting
  segmenting --> stitching
  stitching --> preview_ready
  preview_ready --> exporting
  exporting --> completed
  cleaning --> failed
  segmenting --> failed
  stitching --> failed
  exporting --> failed
  failed --> [*]
  completed --> [*]
```

---

## Suggested API surface (MVP)

```text
POST   /api/jobs                 # upload artwork + settings
GET    /api/jobs/{id}            # status + progress
GET    /api/jobs/{id}/preview    # stitch simulation payload
GET    /api/jobs/{id}/design.json
GET    /api/jobs/{id}/export.dst
```

---

## Build milestones (MVP)

```mermaid
flowchart LR
  M1[M1 Upload + clean + regions + JSON] --> M2[M2 Stitch engine simple logo]
  M2 --> M3[M3 DST export Barudan test]
  M3 --> M4[M4 Text satin + underlay + pull]
  M4 --> M5[M5 Fabric presets + patch mode + preview UI]
  M5 --> M6[M6 QA vs real samples + docs]
```

| Milestone | Deliverable |
|---|---|
| M1 | Upload, clean, color regions, Design JSON |
| M2 | Satin + tatami for simple flat logos |
| M3 | DST that runs on Barudan |
| M4 | Text handling, underlay, pull compensation |
| M5 | Settings UI + basic stitch preview |
| M6 | Tune against real art/DST/photos |

---

## Risk notes

1. **Stitch engine quality** is the hardest part — treat as core product, not a library wrapper.
2. AI should **assist classification**, not invent densities or pathing.
3. Validate early on real Barudan output; do not wait until UI polish.
4. Keep an internal Design JSON so Phase 2 editing does not require redesign.
