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
