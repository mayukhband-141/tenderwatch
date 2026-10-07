"""
End-to-end flow coordinator:
1. Ingest tender PDF / text
2. Extract metadata via Ollama (gemma3:4b)
3. Geocode location text to GPS coordinates
4. Calculate project-specific geospatial search buffer
5. Fetch multi-temporal satellite scenes (Sentinel-2 Before, During, After) for those exact coordinates and dates
6. Persist records in database
"""
import os
import logging
from datetime import datetime, date
from typing import Dict, Any, Optional
from sqlalchemy.orm import Session

from packages.crawler.pdf_parser import extract_text_from_pdf
from packages.crawler.ollama_extractor import extract_tender_with_ollama
from packages.geo.geocoder import geocode_location_text
from packages.geo.search_area import calculate_search_geometry
from packages.geo.stac_client import SatelliteSTACClient
from apps.api.models import Tender, Location, Project, Imagery

logger = logging.getLogger(__name__)

def parse_iso_date(date_str: Optional[str], default: date) -> date:
    """Safely parses YYYY-MM-DD or returns default date."""
    if not date_str:
        return default
    try:
        # Handles YYYY-MM-DD or YYYY
        parts = date_str.strip().split("-")
        if len(parts) == 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        elif len(parts) == 1 and len(parts[0]) == 4:
            return date(int(parts[0]), 1, 1)
    except Exception:
        pass
    return default

def process_tender_and_fetch_satellite_data(
    doc_bytes_or_text: Any,
    db: Session,
    filename: Optional[str] = None,
    pre_extracted: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Executes the complete ingestion and satellite retrieval workflow.
    """
    # Step 1: Text extraction (OCR / PDF parser)
    if isinstance(doc_bytes_or_text, bytes):
        raw_text = extract_text_from_pdf(doc_bytes_or_text)
    else:
        raw_text = str(doc_bytes_or_text)

    # Step 2: Extract structured fields (use pre_extracted if available, else Ollama)
    if pre_extracted:
        extracted = pre_extracted
    else:
        extracted = extract_tender_with_ollama(raw_text)
    tender_number = extracted.get("tender_number") or f"TENDER-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"

    # Step 3: Geocode location string to (lat, lon)
    location_text = extracted.get("location_text") or "India"
    geo_candidates = geocode_location_text(location_text)
    
    if geo_candidates:
        top_geo = geo_candidates[0]
        lat = top_geo["lat"]
        lon = top_geo["lon"]
        geo_source = "nominatim"
        confidence = top_geo.get("confidence", 0.8)
    else:
        # Default fallback to center of India if geocoder unreachable
        lat, lon = 23.5937, 78.9629
        geo_source = "default_centroid"
        confidence = 0.5

    # Step 4: Calculate project-specific buffer and bounding box
    project_type = extracted.get("project_type", "bridge")
    search_geom = calculate_search_geometry(lat=lat, lon=lon, project_type=project_type)
    bbox = search_geom["bounding_box"]

    # Step 5: Parse temporal window
    start_date = parse_iso_date(extracted.get("work_start"), default=date(2019, 1, 1))
    end_date = parse_iso_date(extracted.get("work_end"), default=date(2021, 12, 31))

    # Step 6: Query Copernicus / Earth Search STAC for satellite scenes
    stac_client = SatelliteSTACClient()
    phases = stac_client.search_temporal_phases(
        bbox=bbox,
        work_start=start_date,
        work_end=end_date,
        max_cloud_cover=20.0
    )

    total_scenes = sum(len(s_list) for s_list in phases.values())

    # Step 7: Persist or update in database
    existing_tender = db.query(Tender).filter(Tender.tender_number == tender_number).first()
    if existing_tender:
        tender_rec = existing_tender
    else:
        tender_rec = Tender(
            tender_number=tender_number,
            title=extracted.get("title", "Infrastructure Project"),
            department=extracted.get("department", "Government Department"),
            estimated_value=extracted.get("estimated_value"),
            work_start=start_date,
            work_end=end_date,
            raw_document_uri=filename or "direct_upload.pdf"
        )
        db.add(tender_rec)
        db.flush()

        # Add location
        loc_rec = Location(
            tender_id=tender_rec.id,
            lat=lat,
            lon=lon,
            location_text=location_text,
            source=geo_source,
            confidence=confidence,
            geometry_type="POINT",
            coordinates_geojson={"type": "Point", "coordinates": [lon, lat]}
        )
        db.add(loc_rec)

        # Add project
        proj_rec = Project(
            tender_id=tender_rec.id,
            project_type=project_type,
            confidence=0.85
        )
        db.add(proj_rec)

    # Persist imagery scenes
    for phase_name, scenes in phases.items():
        for s in scenes:
            existing_img = db.query(Imagery).filter(Imagery.scene_id == s["scene_id"]).first()
            if not existing_img:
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

    return {
        "status": "success",
        "tender_id": tender_rec.id,
        "tender_number": tender_number,
        "extracted_metadata": extracted,
        "geocoded_location": {
            "lat": lat,
            "lon": lon,
            "location_text": location_text,
            "source": geo_source
        },
        "search_area": search_geom,
        "satellite_data": {
            "total_scenes_found": total_scenes,
            "phases": phases
        }
    }
