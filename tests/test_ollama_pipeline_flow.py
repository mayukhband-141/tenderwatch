import os
import sys
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from apps.api.main import app
from apps.api.database import SessionLocal
from packages.crawler.ollama_extractor import extract_tender_with_ollama
from packages.crawler.flow_coordinator import process_tender_and_fetch_satellite_data

client = TestClient(app)

SAMPLE_TENDER_NOTICE = """
GOVERNMENT OF RAJASTHAN
Rajasthan Renewable Energy Corporation Limited (RRECL)
Notice Inviting Tender: RRECL/SOLAR/BHADLA-IV/2019/88
Development of 500 MW Solar Park Phase-IV at Bhadla Village, Phalodi, Rajasthan.
Estimated Contract Cost: Rs. 2200 Crore.
Work Commencement: 2019-01-15. Completion Period: 30 Months (Ending 2021-08-31).
Scope: EPC works, inverter stations, high voltage grid connection, solar PV arrays.
"""

def test_ollama_tender_extraction():
    """Validates LLM extraction on raw tender notice text."""
    extracted = extract_tender_with_ollama(SAMPLE_TENDER_NOTICE)
    assert extracted is not None
    assert "tender_number" in extracted
    assert extracted["tender_number"] != ""
    assert "project_type" in extracted
    assert extracted["project_type"] in ("solar_farm", "other", "building")
    assert "location_text" in extracted
    assert "Bhadla" in extracted["location_text"] or "Rajasthan" in extracted["location_text"]

def test_end_to_end_flow_coordinator():
    """
    Validates complete pipeline flow:
    Tender Notice -> Ollama Extraction -> Geocoding -> Geospatial Buffer -> STAC Satellite Discovery.
    """
    db = SessionLocal()
    try:
        result = process_tender_and_fetch_satellite_data(SAMPLE_TENDER_NOTICE, db=db, filename="test_notice.txt")
        assert result["status"] == "success"
        assert result["tender_id"] is not None
        assert result["geocoded_location"]["lat"] > 0
        assert result["geocoded_location"]["lon"] > 0
        assert result["search_area"]["buffer_meters"] > 0
        assert len(result["search_area"]["bounding_box"]) == 4

        # Satellite scenes for Before, During, and After phases must be fetched
        sat_data = result["satellite_data"]
        assert sat_data["total_scenes_found"] > 0
        assert "before" in sat_data["phases"]
        assert "during" in sat_data["phases"]
        assert "after" in sat_data["phases"]
    finally:
        db.close()

def test_pipeline_api_endpoint():
    """Tests POST /api/pipeline/ingest-text endpoint."""
    response = client.post("/api/pipeline/ingest-text", params={"tender_text": SAMPLE_TENDER_NOTICE})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "tender_id" in data
    assert "satellite_data" in data
    assert data["satellite_data"]["total_scenes_found"] > 0
