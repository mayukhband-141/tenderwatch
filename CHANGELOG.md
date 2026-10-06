# TenderWatch Changelog

All notable changes to the TenderWatch system are documented in this file.
Format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [0.6.0] - 2026-10-07

### Fixed & Calibrated
- **Eliminated Fake/Hallucinated Bounding Box Fallback** (`apps/api/main.py`):
  - Removed dummy fallback `regions = [{"bbox_pixels": [cx - 60, cy - 45, cx + 60, cy + 45], "pixel_area": 10800}]` that artificially hallucinated a cyan box in the center of the image.
  - Replaced with honest telemetry: when change detection identifies 0 candidate clusters, no fake bounding box is drawn, and image explicitly displays `NO STRUCTURAL EMERGENCE CONFIRMED (0 CLUSTERS)` along with GPS coordinates.
- **Kacchi Dargah - Bidupur Ganga Bridge Real Alignment Correction** (`datasets/sample_tenders/tenders_seed.json`, `tenderwatch.db`):
  - Corrected coordinates from `(25.5901, 85.281)` (inland highway approach in Patna, 2.2km west of the river) to `(25.5914, 85.3032)` (the actual 9.76 km bridge crossing across River Ganga per OpenStreetMap OSM Way #801304).
- **Independent 1-Click Satellite Verification** (`apps/web/index.html`, `apps/web/static/app.js`):
  - Added direct **"↗ Verify GPS on Google Maps Satellite"** link right inside the Tender card overlay, allowing users to independently verify exact coordinates in Google Maps Satellite with one click.
  - Added `.gitignore` rule for local optical tile cache directory.

---

## [0.5.0] - 2026-10-07

### Added & Fixed
- **High-Resolution Optical Satellite Patch Retrieval Engine** (`packages/geo/satellite_tile_fetcher.py`, `apps/api/main.py`):
  - Added `fetch_real_satellite_patch()` and `generate_multitemporal_satellite_set()` retrieving actual optical satellite photography patches from Esri World Imagery (Maxar/Airbus 0.5m-10m) stitched and cropped to the exact tender coordinates.
  - Replaced cartoonish synthetic geometric placeholders in `/api/tenders/{id}/imagery/render/{phase}` with real high-resolution orbital satellite photography of the actual project site.
  - Real OpenCV difference analysis and bounding box detection overlaid directly on real satellite terrain.
- **Default High-Resolution Satellite Basemap & Geospatial Frame Fix** (`apps/web/static/app.js`, `apps/web/index.html`):
  - Changed default basemap to **`🛰️ High-Res Satellite (Esri)`** so the dashboard opens on real satellite imagery instead of street-level vector tiles.
  - Added `maxZoom: 15` ceiling on `map.flyToBounds` so camera stays at an optimal orbital reconnaissance altitude rather than over-zooming into local street buildings.
  - Repositioned `.map-overlay-card` (`top: 64px`) to eliminate overlap with the floating "Overlay Satellite Detection on Map" button and opacity slider.
- **Geographic Ground Truth Correction**:
  - Corrected AIIMS Vijaypur Complex coordinates from `(32.5658, 75.021)` (old town center) to `(32.5485, 75.0118)` (actual 225-acre AIIMS Vijaypur hospital and medical college campus on NH-44).

---

## [0.4.0] - 2026-10-07

### Added
- **Interactive Multi-Temporal Satellite Evidence Viewer** (`apps/web/index.html`, `apps/web/static/app.js`):
  - View switcher supporting `Split Compare`, `T0 Baseline (Pre-start)`, `T1 Construction Phase`, `T2 Post-Completion`, and `Computer Vision Difference Overlay`.
  - Dynamic opacity slider (`0%` to `100%`) for the Leaflet map overlay, allowing users to cross-fade between raw satellite basemaps (Esri / OpenStreetMap / CARTO) and detected CV change masks directly over project coordinates.
  - Smooth aerial transitions (`map.flyToBounds`) when navigating across different tenders throughout India.
- **1-Click Live Notice Presets**:
  - Added instant sample loaders for authentic Indian infrastructure projects:
    - 🌉 *Chenab Rail Bridge* (Northern Railway, Reasi, J&K)
    - ☀️ *Bhadla Solar Park Phase-IV* (RRECL, Phalodi, Rajasthan)
    - 🛣️ *Atal Setu / Mumbai Trans Harbour Link* (MMRDA, Sewri-Nhava Sheva)
  - Allows one-click end-to-end testing of local Ollama (`gemma3:4b`) parsing, Nominatim geocoding, and Sentinel-2 STAC retrieval.
- **Enhanced Audit Evidence Chain Presentation**:
  - Structured badges and distinct icons for `CLAIM` (📜), `OBSERVATION` (🛰️), and `INFERENCE` (⚖️) components, with confidence scores and change fraction metrics.

---

## [0.3.0] - 2026-10-07

### Added
- **Local Ollama LLM Extraction Engine** (`packages/crawler/ollama_extractor.py`):
  - Added `extract_tender_with_ollama()` targeting local Ollama instances (`http://127.0.0.1:11434`, model: `gemma3:4b`).
  - Strict JSON schema extraction prompt recovering `tender_number`, `project_type`, `location_text`, `work_start`, `work_end`, and `estimated_value`.
  - Built-in heuristic regex fallback ensuring pipeline availability even if Ollama is temporarily stopped.
- **Automated Ingestion-to-Satellite Flow Coordinator** (`packages/crawler/flow_coordinator.py`):
  - Added `process_tender_and_fetch_satellite_data()` implementing the end-to-end user workflow:
    1. Text extraction from raw text or NIT PDF notices via PyMuPDF.
    2. Local LLM extraction via Ollama (`gemma3:4b`).
    3. High-accuracy geocoding of the extracted `location_text` via OpenStreetMap Nominatim.
    4. Project-type adaptive geospatial buffering (`bridge`, `highway`, `solar_farm`, etc.).
    5. Automatic querying of Copernicus Sentinel-2 STAC imagery for that exact coordinate at that exact timeline across Before, During, and After construction phases.
    6. Automatic persistence of Tender, Location, Project, and Imagery entities in the database.
- **Pipeline Ingestion Endpoints** (`apps/api/main.py`):
  - Added `POST /api/pipeline/ingest-pdf` accepting direct NIT PDF uploads.
  - Added `POST /api/pipeline/ingest-text` accepting raw tender notice text.
- **Pipeline Integration Tests** (`tests/test_ollama_pipeline_flow.py`):
  - Added 3 live integration tests verifying Ollama JSON extraction, the end-to-end flow coordinator, and the API endpoints.

---

## [0.2.0] - 2026-10-06

### Added
- **PostGIS Spatial Geometry & Alembic Migrations** (`apps/api/models.py`, `infrastructure/alembic/`):
  - Added `SpatialGeometry` polymorphic `TypeDecorator` mapping to native PostGIS `Geometry('GEOMETRY', srid=4326)` on PostgreSQL, while providing transparent JSON fallback on SQLite for test suites.
  - Added `geom` spatial columns to `locations` and `observations` tables.
  - Configured Alembic environment (`alembic.ini`, `infrastructure/alembic/env.py`) reading `DATABASE_URL` from runtime settings.
  - Generated initial migration revision `a8319775525c_initial_schema_with_postgis.py` and upgraded database schema.
- **Bhadla Solar Farm Benchmark Test** (`tests/test_benchmark_bhadla.py`):
  - Added comprehensive end-to-end test validating the complete verification lifecycle against 500 MW Bhadla Solar Park Phase-IV (Tender #4).
  - Asserts 2,000m project-specific buffer radius, multi-phase imagery discovery, solar grid change detection, consistent evidence score (`overall_score >= 0.70`), and safety against forbidden anti-fraud terminology.

- **OpenCV Connected Components Engine** (`packages/cv/change_detection.py`):
  - Replaced $O(N^2)$ Python connected components loop with `cv2.connectedComponentsWithStats`.
  - Added morphological opening (`cv2.morphologyEx`) with 3x3 structuring elements to eliminate sensor noise and isolated pixels.
  - Computes bounding boxes, centroid coordinates, pixel areas, and aspect-ratio based linear structure classification (`is_linear >= 3.0`) in milliseconds.
- **OpenStreetMap Nominatim Geocoder** (`packages/geo/geocoder.py`):
  - Added `geocode_location_text()` for querying OSM Nominatim API with bounding boxes and confidence scoring.
  - Added `POST /api/geo/geocode` for searching arbitrary geographic locations.
  - Added `POST /api/tenders/{id}/geolocate` for resolving and persisting coordinates for unlocated tenders.
- **PyMuPDF PDF Tender Notice Parser** (`packages/crawler/pdf_parser.py`):
  - Added `extract_text_from_pdf()` and `parse_tender_pdf()` using PyMuPDF (`fitz`).
  - Regex extraction for NIT tender numbers, estimated project costs (INR / Crores / Lakhs), and rule-based project type classification.
  - Added `POST /api/tenders/parse-pdf` file upload endpoint.
- **STAC Client Hardening & Preview Downloader** (`packages/geo/stac_client.py`):
  - Added `download_scene_preview()` for downloading scene thumbnails/visual preview TIFs to local cache.
  - Added `POST /api/tenders/{id}/imagery/download-preview` endpoint.
  - Added exponential backoff retry logic (up to 3 attempts) for STAC queries against Earth Search / Copernicus Data Space.
- **Structured JSON Logging & Metrics** (`apps/api/logging_config.py`):
  - Added `JSONFormatter` producing single-line JSON log events with timestamps, process IDs, and thread context.
  - Added `PipelineMetrics` counter tracking `tenders_ingested`, `imagery_queries`, `imagery_download_failures`, `verification_jobs`, `geocoding_queries`, and `geocoding_failures`.
  - Added `GET /api/metrics` operational monitoring endpoint.
- **Pydantic Schema Validation Hardening** (`packages/schemas/tender.py`):
  - Validated latitude (-90 to 90) and longitude (-180 to 180).
  - Validated that `tender_number` is non-empty and non-whitespace.
  - Validated that `estimated_value` is positive (> 0).
  - Enforced chronological constraints: `work_end >= work_start` and `closing_at >= published_at`.
- **Comprehensive Test Suite** (expanded from 7 to 28 passing tests, 78% code coverage):
  - `tests/test_geo.py`: Project buffer radii, geodesic polygon calculations, degree deltas.
  - `tests/test_cv.py`: Synthetic imagery generation, zero-change, max-change, and linear feature detection.
  - `tests/test_scoring.py`: Multi-factor evidence scoring, Claim/Observation/Inference separation, and Section 30 Risk 7 anti-fraud safety calibration (guaranteeing "fraud" is never used in verdicts).
  - `tests/test_crawler_and_geo.py`: In-memory PDF generation & parsing, geocoder edge cases, preview download fallbacks.
  - `tests/test_pipeline.py`: Added tests for `/api/metrics`, `/api/geo/geocode`, and validation rejection behavior.

### Changed
- Configured `.gitattributes` to enforce LF line endings across Python, JSON, Markdown, YAML, and SQL files.
- Updated `.gitignore` to exclude coverage reports (`.coverage`, `htmlcov/`) and pytest caches.

---

## [0.1.0] - 2026-10-06

### Added
- **Phase 0 Foundation Repository**:
  - Docker Compose environment with PostgreSQL 16 + PostGIS 3.4, Redis 7, MinIO S3 object storage, and FastAPI service.
  - SQLAlchemy ORM models (`tenders`, `locations`, `projects`, `imagery`, `observations`, `verification_runs`, `evidence`, `tender_documents`).
  - Geospatial buffer engine (`packages/geo/search_area.py`) applying project-specific radii (e.g., 2,500m for bridges, 1,500m for highways, 800m for buildings).
  - STAC Satellite Client querying AWS Earth Search Sentinel-2 L2A collections partitioned into Before, During, and After temporal phases.
  - Verification scoring engine (`packages/cv/scoring.py`) implementing 5 weighted evidence dimensions: spatial (30%), temporal (30%), object (20%), size (10%), persistence (10%).
  - Audit evidence trail generation with strict separation of CLAIMS, OBSERVATIONS, and INFERENCES.
  - Interactive web dashboard (`apps/web/index.html`) with Leaflet.js interactive maps, tender selector, search area overlay, and verification report viewer.
  - Seed dataset (`packages/schemas/seeds.py`) with 5 benchmark Indian infrastructure projects (Ganga Bridge, Purvanchal Expressway, AIIMS Guwahati, Bhadla Solar Farm, Medigadda Barrage).
