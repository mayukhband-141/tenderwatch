# TenderWatch Changelog

All notable changes to the TenderWatch system are documented in this file.
Format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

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
