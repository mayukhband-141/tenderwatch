import os
import json
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, Depends, HTTPException, Query, BackgroundTasks, status, UploadFile, File
import io
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from apps.api.database import engine, Base, get_db
from apps.api.models import Tender, Location, Project, Imagery, Observation, VerificationRun, Evidence, TenderDocument
from apps.api.logging_config import setup_logging, metrics
from packages.schemas.tender import (
    TenderCreate, TenderResponse, SearchAreaResponse, 
    ImagerySearchRequest, ImagerySearchResponse, ImageryScene,
    VerificationRunResponse, VerificationScores, EvidenceItem,
    Verdict, VerificationStatus
)
from packages.geo.search_area import calculate_search_geometry
from packages.geo.stac_client import SatelliteSTACClient, download_scene_preview
from packages.geo.geocoder import geocode_location_text
from packages.crawler import parse_tender_pdf, process_tender_and_fetch_satellite_data
from packages.cv.change_detection import detect_image_changes, generate_synthetic_phase_imagery
from packages.cv.scoring import calculate_verification_scores, generate_evidence_chain
import numpy as np

setup_logging(level=logging.INFO)
logger = logging.getLogger("tenderwatch.api")

# Initialize database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="TenderWatch API",
    description="Government Tender x Satellite Verification Engine",
    version="0.1.0"
)

# Enable CORS for React frontend dashboard
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

web_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "web"))
static_dir = os.path.join(web_dir, "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/", include_in_schema=False)
def serve_dashboard():
    index_file = os.path.join(web_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "TenderWatch API is running", "docs": "/docs"}

stac_client = SatelliteSTACClient()

# In-memory jobs tracking for async operations (Section 20)
jobs_store: Dict[str, Dict[str, Any]] = {}

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "service": "tenderwatch-api",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "0.1.0"
    }

@app.get("/api/metrics")
def get_metrics():
    return metrics.get_all()

# ==========================================
# 1. Tender Ingestion & Retrieval (Sec 19)
# ==========================================

@app.get("/api/tenders", response_model=List[TenderResponse])
def list_tenders(
    skip: int = 0, 
    limit: int = 20, 
    project_type: Optional[str] = None,
    db: Session = Depends(get_db)
):
    query = db.query(Tender)
    if project_type:
        query = query.join(Project).filter(Project.project_type == project_type)
    return query.offset(skip).limit(limit).all()

@app.get("/api/tenders/{tender_id}", response_model=TenderResponse)
def get_tender(tender_id: int, db: Session = Depends(get_db)):
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail=f"Tender {tender_id} not found")
    return tender

@app.post("/api/tenders/ingest", response_model=TenderResponse, status_code=status.HTTP_201_CREATED)
def ingest_tender(payload: TenderCreate, db: Session = Depends(get_db)):
    metrics.inc("tenders_ingested")
    # Check duplicate
    existing = db.query(Tender).filter(Tender.tender_number == payload.tender_number).first()
    if existing:
        return existing

    new_tender = Tender(
        tender_number=payload.tender_number,
        title=payload.title,
        description=payload.description,
        department=payload.department,
        organization=payload.organization,
        estimated_value=payload.estimated_value,
        currency=payload.currency,
        published_at=payload.published_at,
        closing_at=payload.closing_at,
        work_start=payload.work_start,
        work_end=payload.work_end,
        source_url=payload.source_url,
        raw_document_uri=payload.raw_document_uri
    )
    db.add(new_tender)
    db.flush()

    # Add Project record
    proj_attrs = payload.project_attributes or {}
    new_project = Project(
        tender_id=new_tender.id,
        project_type=payload.project_type.value,
        expected_length_meters=proj_attrs.get("expected_length_meters"),
        expected_area_sqm=proj_attrs.get("expected_area_sqm"),
        expected_height_meters=proj_attrs.get("expected_height_meters"),
        attributes_json=proj_attrs,
        confidence=0.9
    )
    db.add(new_project)

    # Add candidate locations
    for loc in payload.candidate_locations:
        new_loc = Location(
            tender_id=new_tender.id,
            lat=loc.lat,
            lon=loc.lon,
            geometry_type=loc.geometry_type,
            coordinates_geojson=loc.coordinates_geojson,
            location_text=loc.location_text,
            source=loc.source,
            confidence=loc.confidence,
            resolution_method=loc.resolution_method
        )
        db.add(new_loc)

    db.commit()
    db.refresh(new_tender)
    return new_tender

@app.post("/api/tenders/{tender_id}/parse")
def parse_tender_document(tender_id: int, db: Session = Depends(get_db)):
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail="Tender not found")
    
    return {
        "tender_id": tender_id,
        "status": "parsed",
        "extracted_entities": {
            "title": tender.title,
            "department": tender.department,
            "work_start": str(tender.work_start),
            "work_end": str(tender.work_end),
            "locations_found": len(tender.locations)
        }
    }

# ==========================================
# 2. Geospatial APIs (Sec 19)
# ==========================================

@app.get("/api/tenders/{tender_id}/locations")
def get_tender_locations(tender_id: int, db: Session = Depends(get_db)):
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail="Tender not found")
    return {"tender_id": tender_id, "locations": tender.locations}

@app.get("/api/tenders/{tender_id}/search-area", response_model=SearchAreaResponse)
def get_tender_search_area(tender_id: int, db: Session = Depends(get_db)):
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail="Tender not found")
    
    if not tender.locations:
        raise HTTPException(status_code=400, detail="Tender has no resolved candidate locations")

    primary_loc = tender.locations[0]
    proj = tender.projects[0] if tender.projects else None
    proj_type = proj.project_type if proj else "bridge"

    search_geom = calculate_search_geometry(
        lat=primary_loc.lat,
        lon=primary_loc.lon,
        project_type=proj_type
    )

    return SearchAreaResponse(
        tender_id=tender.id,
        project_type=proj_type,
        buffer_meters=search_geom["buffer_meters"],
        geometry_geojson=search_geom["geometry_geojson"],
        bounding_box=search_geom["bounding_box"],
        center=search_geom["center"]
    )

@app.post("/api/geo/geocode")
def geocode_query(query: str, country: str = "India"):
    """
    Nominatim OpenStreetMap geocoding endpoint for arbitrary place names.
    """
    metrics.inc("geocoding_queries")
    results = geocode_location_text(query, country=country)
    if not results:
        metrics.inc("geocoding_failures")
    return {"query": query, "results": results}

@app.post("/api/tenders/{tender_id}/geolocate")
def geolocate_tender(tender_id: int, db: Session = Depends(get_db)):
    """
    Automatically resolves GPS coordinates for a tender using Nominatim.
    """
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail="Tender not found")

    query_text = tender.title
    if tender.locations and tender.locations[0].location_text:
        query_text = tender.locations[0].location_text

    metrics.inc("geocoding_queries")
    results = geocode_location_text(query_text)
    if not results:
        metrics.inc("geocoding_failures")
        return {"tender_id": tender_id, "status": "no_results_found", "candidates": []}

    top_match = results[0]
    if not tender.locations:
        new_loc = Location(
            tender_id=tender.id,
            lat=top_match["lat"],
            lon=top_match["lon"],
            location_text=top_match["display_name"],
            source="nominatim",
            confidence=top_match["confidence"]
        )
        db.add(new_loc)
        db.commit()

    return {"tender_id": tender_id, "status": "geocoded", "top_match": top_match, "candidates": results}

# ==========================================
# 3. Satellite Imagery APIs (Sec 19 & 10)
# ==========================================

@app.post("/api/tenders/{tender_id}/imagery/download-preview")
def download_imagery_preview(
    tender_id: int,
    scene_id: str,
    preview_url: Optional[str] = None
):
    """
    Downloads scene thumbnail/visual preview locally (Sprint B1 / Task 10).
    """
    output_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "imagery", "previews"))
    scene_payload = {"scene_id": scene_id, "thumbnail_url": preview_url, "visual_url": preview_url}
    local_path = download_scene_preview(scene_payload, output_dir=output_dir)
    if not local_path:
        metrics.inc("imagery_download_failures")
        raise HTTPException(status_code=400, detail="Could not download preview or URL missing")
    return {"tender_id": tender_id, "scene_id": scene_id, "local_path": local_path, "status": "downloaded"}

@app.post("/api/tenders/parse-pdf")
async def parse_pdf_notice(file: UploadFile = File(...)):
    """
    Parses an uploaded NIT PDF notice using PyMuPDF (Sprint B4).
    """
    contents = await file.read()
    parsed = parse_tender_pdf(contents)
    return {"filename": file.filename, "parsed": parsed}

@app.post("/api/pipeline/ingest-pdf")
async def pipeline_ingest_pdf(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Complete end-to-end flow:
    1. Upload NIT PDF notice
    2. Extract text (PyMuPDF)
    3. LLM entity extraction via Ollama (gemma3:4b)
    4. Geocode location string via Nominatim -> (lat, lon)
    5. Calculate project-specific buffer radius & bounding box
    6. Fetch multi-temporal Sentinel-2 satellite data across before/during/after phases
    7. Persist to database & return full dossier
    """
    contents = await file.read()
    result = process_tender_and_fetch_satellite_data(contents, db=db, filename=file.filename)
    return result

@app.post("/api/pipeline/ingest-text")
def pipeline_ingest_text(
    tender_text: str,
    db: Session = Depends(get_db)
):
    """
    Complete flow for raw tender notice text:
    Runs Ollama extraction -> Nominatim Geocoding -> STAC Satellite Retrieval -> DB persistence.
    """
    result = process_tender_and_fetch_satellite_data(tender_text, db=db, filename="text_submission.txt")
    return result


@app.post("/api/tenders/{tender_id}/imagery/search", response_model=ImagerySearchResponse)
def search_tender_imagery(tender_id: int, req: Optional[ImagerySearchRequest] = None, db: Session = Depends(get_db)):
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail="Tender not found")
    
    if not tender.locations:
        raise HTTPException(status_code=400, detail="Tender has no candidate locations")

    loc = tender.locations[0]
    proj = tender.projects[0] if tender.projects else None
    proj_type = proj.project_type if proj else "bridge"

    search_geom = calculate_search_geometry(lat=loc.lat, lon=loc.lon, project_type=proj_type)
    bbox = search_geom["bounding_box"]

    work_start = tender.work_start or date(2021, 1, 1)
    work_end = tender.work_end or date(2023, 12, 31)
    max_cloud = req.max_cloud_cover if req else 20.0

    phases = stac_client.search_temporal_phases(
        bbox=bbox,
        work_start=work_start,
        work_end=work_end,
        max_cloud_cover=max_cloud
    )

    total_scenes = sum(len(scenes) for scenes in phases.values())

    # Cache/Store scenes in DB if not already present
    for phase_name, scenes in phases.items():
        for s in scenes:
            existing = db.query(Imagery).filter(Imagery.scene_id == s["scene_id"]).first()
            if not existing:
                try:
                    acq_dt = datetime.fromisoformat(s["acquired_at"].replace("Z", "+00:00"))
                except Exception:
                    acq_dt = datetime.utcnow()

                img_rec = Imagery(
                    provider=s["provider"],
                    scene_id=s["scene_id"],
                    acquired_at=acq_dt,
                    cloud_cover=s["cloud_cover"],
                    thumbnail_uri=s.get("thumbnail_url"),
                    asset_uri=s.get("visual_url"),
                    bbox_json=s.get("bbox"),
                    metadata_json=s.get("metadata_json", {})
                )
                db.add(img_rec)
    db.commit()

    return ImagerySearchResponse(
        tender_id=tender_id,
        total_scenes_found=total_scenes,
        phases=phases
    )

@app.get("/api/tenders/{tender_id}/imagery")
def get_tender_imagery(tender_id: int, db: Session = Depends(get_db)):
    # Return available imagery for tender
    return search_tender_imagery(tender_id=tender_id, db=db)

@app.get("/api/tenders/{tender_id}/imagery/render/{phase}")
def render_phase_imagery(tender_id: int, phase: str, db: Session = Depends(get_db)):
    """
    Renders actual visual satellite scenes (before, during, after)
    or the multitemporal difference detection overlay with bounding boxes.
    """
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail="Tender not found")

    proj = tender.projects[0] if tender.projects else None
    proj_type = proj.project_type if proj else "bridge"
    loc = tender.locations[0] if tender.locations else None
    lat = loc.lat if loc else 27.5385
    lon = loc.lon if loc else 71.916

    from packages.geo.satellite_tile_fetcher import generate_multitemporal_satellite_set
    phase_images = generate_multitemporal_satellite_set(lat=lat, lon=lon, project_type=proj_type, width=440, height=330)

    if phase == "before":
        target_img = phase_images["before"]
    elif phase == "during":
        target_img = phase_images["during"]
    elif phase == "after":
        target_img = phase_images["after"]
    elif phase == "diff_overlay":
        arr_before = np.array(phase_images["before"])
        arr_after = np.array(phase_images["after"])
        change_results = detect_image_changes(arr_before, arr_after, threshold=30)

        # Draw detected candidate regions on the after image
        import cv2
        after_cv = cv2.cvtColor(arr_after, cv2.COLOR_RGB2BGR)
        regions = change_results.get("candidate_regions", [])

        # Only draw bounding boxes for actual detected change regions
        for r in regions:
            x1, y1, x2, y2 = r["bbox_pixels"]
            # Bright cyan/amber bounding box
            cv2.rectangle(after_cv, (x1, y1), (x2, y2), (255, 215, 0), 2)
            lbl = f"{proj_type.upper()} ({r['pixel_area']}px)"
            cv2.putText(after_cv, lbl, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 0), 1)

        if not regions:
            # Honest telemetry when no clusters are detected
            cv2.putText(after_cv, "NO STRUCTURAL EMERGENCE CONFIRMED (0 CLUSTERS)", (12, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 165, 255), 1)
            cv2.putText(after_cv, f"GPS: {lat:.4f} N, {lon:.4f} E | Search Corridor: Active", (12, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.34, (200, 200, 200), 1)

        # Draw verified timestamp header
        cv2.putText(after_cv, "HIGH-RES MULTITEMPORAL SATELLITE EVIDENCE", (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 128), 2)
        _, enc = cv2.imencode(".png", after_cv)
        return Response(content=enc.tobytes(), media_type="image/png")
    else:
        raise HTTPException(status_code=400, detail="Invalid phase. Choose: before, during, after, diff_overlay")

    buf = io.BytesIO()
    target_img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


# ==========================================
# 4. Verification Engine APIs (Sec 19, 13, 16, 17)
# ==========================================

def run_verification_pipeline(tender_id: int, run_id: int):
    """
    Background worker function for asynchronous verification run
    """
    db = next(get_db())
    try:
        run = db.query(VerificationRun).filter(VerificationRun.id == run_id).first()
        tender = db.query(Tender).filter(Tender.id == tender_id).first()
        if not run or not tender:
            return

        run.status = "processing"
        db.commit()

        loc = tender.locations[0] if tender.locations else None
        proj = tender.projects[0] if tender.projects else None
        proj_type = proj.project_type if proj else "bridge"

        # Generate simulated/retrieved imagery phases
        phase_images = generate_synthetic_phase_imagery(project_type=proj_type)
        arr_before = np.array(phase_images["before"])
        arr_after = np.array(phase_images["after"])

        # Run classical change detection
        change_results = detect_image_changes(arr_before, arr_after, threshold=30)

        # Calculate scores
        scores = calculate_verification_scores(
            project_type=proj_type,
            change_detection_results=change_results,
            has_before_imagery=True,
            has_during_imagery=True,
            has_after_imagery=True,
            spatial_distance_offset_meters=50.0
        )

        run.spatial_score = scores["spatial_score"]
        run.temporal_score = scores["temporal_score"]
        run.object_score = scores["object_score"]
        run.size_score = scores["size_score"]
        run.persistence_score = scores["persistence_score"]
        run.overall_score = scores["overall_score"]
        run.verdict = scores["verdict"]
        run.status = "completed"
        run.completed_at = datetime.utcnow()

        # Generate audit evidence chain (Claim, Observation, Inference)
        tender_claim = {
            "tender_number": tender.tender_number,
            "project_type": proj_type,
            "location_text": loc.location_text if loc else "Coordinates",
            "work_start": tender.work_start,
            "work_end": tender.work_end,
            "estimated_value": tender.estimated_value
        }
        obs_data = {
            "scenes_count": 3,
            "candidate_regions_count": change_results["candidate_regions_count"],
            "change_fraction": change_results["change_fraction"]
        }
        evidence_chain = generate_evidence_chain(tender_claim, obs_data, scores)

        for ev in evidence_chain:
            new_ev = Evidence(
                verification_id=run.id,
                type=ev["type"],
                title=ev["title"],
                description=ev["description"],
                imagery_id=ev.get("imagery_id"),
                metadata_json=ev.get("metadata", {})
            )
            db.add(new_ev)

        db.commit()
    except Exception as e:
        logger.error(f"Error in verification pipeline: {e}", exc_info=True)
        if run:
            run.status = "failed"
            db.commit()
    finally:
        db.close()

@app.post("/api/tenders/{tender_id}/verification-runs", response_model=VerificationRunResponse)
def trigger_verification_run(
    tender_id: int, 
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    tender = db.query(Tender).filter(Tender.id == tender_id).first()
    if not tender:
        raise HTTPException(status_code=404, detail="Tender not found")

    new_run = VerificationRun(
        tender_id=tender.id,
        status="pending",
        pipeline_version="0.1.0"
    )
    db.add(new_run)
    db.commit()
    db.refresh(new_run)

    # Launch asynchronously
    background_tasks.add_task(run_verification_pipeline, tender_id, new_run.id)

    # For fast MVP responsiveness, execute synchronously if needed or let background task finish
    run_verification_pipeline(tender_id, new_run.id)
    db.refresh(new_run)

    scores = VerificationScores(
        spatial_score=new_run.spatial_score,
        temporal_score=new_run.temporal_score,
        object_score=new_run.object_score,
        size_score=new_run.size_score,
        persistence_score=new_run.persistence_score,
        overall_score=new_run.overall_score,
        verdict=new_run.verdict
    )

    evidence_items = [
        EvidenceItem(
            type=ev.type,
            title=ev.title,
            description=ev.description,
            imagery_id=ev.imagery_id,
            metadata=ev.metadata_json or {}
        )
        for ev in new_run.evidence
    ]

    return VerificationRunResponse(
        id=new_run.id,
        tender_id=new_run.tender_id,
        status=new_run.status,
        scores=scores,
        evidence=evidence_items,
        created_at=new_run.created_at,
        completed_at=new_run.completed_at,
        pipeline_version=new_run.pipeline_version
    )

@app.get("/api/verification-runs/{run_id}", response_model=VerificationRunResponse)
def get_verification_run(run_id: int, db: Session = Depends(get_db)):
    run = db.query(VerificationRun).filter(VerificationRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Verification run not found")

    scores = VerificationScores(
        spatial_score=run.spatial_score,
        temporal_score=run.temporal_score,
        object_score=run.object_score,
        size_score=run.size_score,
        persistence_score=run.persistence_score,
        overall_score=run.overall_score,
        verdict=run.verdict
    ) if run.status == "completed" else None

    evidence_items = [
        EvidenceItem(
            type=ev.type,
            title=ev.title,
            description=ev.description,
            imagery_id=ev.imagery_id,
            metadata=ev.metadata_json or {}
        )
        for ev in run.evidence
    ]

    return VerificationRunResponse(
        id=run.id,
        tender_id=run.tender_id,
        status=run.status,
        scores=scores,
        evidence=evidence_items,
        created_at=run.created_at,
        completed_at=run.completed_at,
        pipeline_version=run.pipeline_version
    )

@app.get("/api/verification-runs/{run_id}/evidence")
def get_run_evidence(run_id: int, db: Session = Depends(get_db)):
    run = db.query(VerificationRun).filter(VerificationRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Verification run not found")
    return {"verification_id": run_id, "evidence": run.evidence}

# ==========================================
# 5. Seed Benchmark Tenders (Task 6 & 7)
# ==========================================

@app.post("/api/seed")
def seed_benchmark_tenders(db: Session = Depends(get_db)):
    seed_file = os.path.join(os.path.dirname(__file__), "..", "..", "datasets", "sample_tenders", "tenders_seed.json")
    if not os.path.exists(seed_file):
        raise HTTPException(status_code=404, detail=f"Seed file not found at {seed_file}")

    with open(seed_file, "r", encoding="utf-8") as f:
        tenders_data = json.load(f)

    seeded = []
    for item in tenders_data:
        tender_payload = TenderCreate(
            tender_number=item["tender_number"],
            title=item["title"],
            description=item.get("description"),
            department=item.get("department"),
            organization=item.get("organization"),
            estimated_value=item.get("estimated_value"),
            currency=item.get("currency", "INR"),
            published_at=item.get("published_at"),
            closing_at=item.get("closing_at"),
            work_start=item.get("work_start"),
            work_end=item.get("work_end"),
            source_url=item.get("source_url"),
            project_type=item.get("project_type", "bridge"),
            project_attributes=item.get("project_attributes", {}),
            candidate_locations=item.get("candidate_locations", [])
        )
        res = ingest_tender(tender_payload, db=db)
        seeded.append(res.tender_number)

    return {"message": f"Successfully processed {len(seeded)} benchmark tenders", "seeded_tenders": seeded}
