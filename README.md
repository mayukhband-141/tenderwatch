# TenderWatch — Government Tender × Satellite Verification

An automated geospatial evidence platform for independently evaluating whether publicly documented government infrastructure claims are consistent with observable physical-world satellite imagery.

---

## 🎯 Architecture & Workflow

```text
GOVERNMENT TENDER (CPPP/EPMS)
          │
          ▼
   Tender Ingestion & Location Resolution
          │
          ▼
   Project-Specific PostGIS Search Area
   (Bridges: 2500m river corridor | Highways: 1500m | Buildings: 800m | Dams: 4000m)
          │
          ▼
   Copernicus / Sentinel-2 STAC Query
   (Temporal Partitioning: T0 Before | T1 During | T2 After)
          │
          ▼
   Multitemporal Classical Change Detection (OpenCV / NumPy)
          │
          ▼
   5-Factor Evidence Verification Engine
   ├── Spatial Score (30%)
   ├── Temporal Score (30%)
   ├── Object/Geometry Score (20%)
   ├── Size/Footprint Score (10%)
   └── Persistence Score (10%)
          │
          ▼
   Audit-Traceable Evidence Chain (CLAIM ➔ OBSERVATION ➔ INFERENCE)
          │
          ▼
   Investigator Dashboard (Interactive Map & Timeline)
```

---

## 🚀 Quick Start

### ⚡ One-Click Start (Recommended)

Simply run the automated startup script:

```bash
# Cross-platform (Python)
python start.py

# Windows Command Prompt
start.bat

# Windows PowerShell
.\start.ps1
```

The script automatically:
1. Verifies local **Ollama** connection and checks for model `gemma3:4b`
2. Applies **Alembic database migrations** with PostGIS `SpatialGeometry` columns
3. Seeds benchmark infrastructure tenders if database is fresh
4. Launches the **FastAPI Server** and interactive **Dashboard** at [http://localhost:8000](http://localhost:8000)

---

### 🧪 Run the Test Suite

Run the full 33-test suite with coverage:

```bash
python -m pytest --cov=apps --cov=packages --cov-report=term-missing tests/
```


---

### Option B: Docker Compose (PostGIS + Redis + MinIO + API)

```bash
docker compose up -d
```

This starts:
- **PostGIS 16**: Port `5432` with spatial extensions enabled
- **Redis 7**: Port `6379` for async task broker
- **MinIO**: Port `9000` (API) & `9001` (Web Console)
- **TenderWatch API**: Port `8000`

---

## 🧪 Benchmark Dataset

5 real-world mega-infrastructure tenders are preloaded in `datasets/sample_tenders/tenders_seed.json`:
1. **Bridge**: *6-Lane Cable-Stayed Ganga Bridge (NH-19 Spur, Patna)* — ₹4,988 Cr
2. **Highway**: *8-Lane Vadodara-Mumbai Expressway (Pkg IX)* — ₹1,650 Cr
3. **Building**: *AIIMS Vijaypur Hospital Complex (Jammu)* — ₹1,661 Cr
4. **Solar Farm**: *500 MW Bhadla Solar Park Phase-IV (Rajasthan)* — ₹2,200 Cr
5. **Dam / Barrage**: *Lakshmi (Medigadda) Godavari Barrage (KLIS)* — ₹3,250 Cr

---

## 📡 API Endpoints

- `GET /` — Interactive Investigator Dashboard
- `GET /api/health` — Health check
- `POST /api/seed` — Seed benchmark real-world tenders
- `GET /api/tenders` — List all ingested tenders
- `GET /api/tenders/{id}` — Get single tender metadata
- `GET /api/tenders/{id}/search-area` — Project-aware PostGIS search geometry
- `POST /api/tenders/{id}/imagery/search` — Query Sentinel-2 STAC across temporal phases
- `POST /api/tenders/{id}/verification-runs` — Run automated satellite verification
- `GET /api/verification-runs/{id}` — Retrieve audit scores and evidence chain
- `GET /docs` — Interactive OpenAPI Swagger UI

---

## ⚙️ Configuration Flags

| Variable | Default | Description |
|---|---|---|
| `ENABLE_TOPOLOGICAL_GATE` | `true` | Soft topological pre-screening gate against OpenStreetMap / Overpass. Scores candidate pins against declared physical obstacles (waterway, railway, road, canal) without hard-failing. |
| `OVERPASS_API_URL` | `https://overpass-api.de/api/interpreter` | Overpass API endpoint for querying regional physical topological features. Cached locally to `cache/overpass/`. |
| `GEMINI_MODEL` | `gemini-flash-lite-latest` | Default multimodal vision model for explicit verification. Configured to cheaper Flash tier for cost control. |
| `GEMINI_FALLBACK_MODEL` | `gemini-flash-latest` | Single optional fallback model when primary model fails. |
| `GEMINI_MAX_RETRIES` | `1` | Strict cap on API retries to prevent runaway cost loops. |
| `FORCE_GEMINI_VERIFICATION` | `false` | When false, Gemini is invoked only when multi-cue rule score is ambiguous ($0.35 \le S \le 0.70$). When true, forces Gemini on all runs. |
| `DEFAULT_SENSOR` | `sentinel-2` | Satellite sensor context for Ground Sample Distance resolution capping (`sentinel-2` = 10.0 m/px, `esri` = 0.6 m/px, etc.). |

### 📐 Ground-Resolution Scaling & Physical Metrics
All image change detections compute:
- **Nominal vs Effective GSD (m/px)**: Calculated via $156543.03392 \times \cos(\text{lat}) / 2^z$, clamped to sensor native physical resolution limits.
- **Physical Error Bounds**: All reported dimensions, areas, and lane widths include explicit 1-pixel discretisation error bars (e.g. `420 +/- 8 m`).
- **Contour Morphometrics**: Oriented bounding rectangle, perimeter, aspect ratio, solidity (area / convex hull), and estimated lane cross-checks.

### 📊 Characteristics Chart & Multi-Cue Evidence Vector
A 5-factor physical evidence vector evaluates every candidate pin before invoking generative models:
1. **Ground Scale**: Measured span/area vs claims specification with error propagation.
2. **Shadow & Height Inversion**: Solar elevation calculated via NOAA ephemeris equations; height inverted via $h = L \times \tan(\alpha)$ with explicit error bounds ($14.8 \pm 3.1\text{ m}$).
3. **Footprint Morphometry**: Aspect ratio, solidity, and orientation checked against civil structure envelopes.
4. **Topological Crossing**: Alignment against OSM waterway, railway, highway, and existing bridge vectors.
5. **Multi-temporal Persistence**: Intensity shifts across pre-construction, active construction, and post-construction scenes.

Generates a transparent per-cue Characteristics Chart in the Section 17 audit dossier. If composite rule score is confident ($S \ge 0.70$ or $S < 0.35$), the decision is defensibly made without invoking generative vision APIs.

### 📜 Corrigendum Crawler & Contractual Status Gate
- **Strict Defensibility Rule**: Never flags a project as `POTENTIAL_MISMATCH` before its contractual (or revised) completion date.
- **Date Drift Tracking**: Chronologically audits official corrigenda, addenda, and Extension of Time (EOT) notices (`eot_count`, `revised_completion_date`, `corrigendum_history`).
- **Dynamic STAC Window**: Extends Copernicus STAC temporal search window dynamically when an approved EOT shifts the contractual finish date into the future.
- **Legal In-Progress Guard**: If `current_date < effective_completion_date`, preliminary mismatches are automatically guarded to `INCONCLUSIVE` with explicit audit statement: `STATUS: IN_PROGRESS (scheduled completion YYYY-MM-DD, N corrigenda noted)`.




