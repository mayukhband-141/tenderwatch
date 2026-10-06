import io
import fitz
import pytest
from packages.crawler.pdf_parser import extract_text_from_pdf, parse_tender_pdf
from packages.geo.geocoder import geocode_location_text
from packages.geo.stac_client import download_scene_preview

def test_pdf_extraction_spike():
    # Create an in-memory PDF document
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "GOVERNMENT OF INDIA\n"
        "Notice Inviting Tender No: NIT/2023/BRIDGE/402\n"
        "Name of Work: Construction of 6-Lane Cable-Stayed Bridge across River\n"
        "Estimated Cost: Rs. 1750.50 Crore\n"
        "Completion Period: 36 Months\n"
    )
    page.insert_text((50, 72), text)
    pdf_bytes = doc.write()
    doc.close()

    extracted = extract_text_from_pdf(pdf_bytes)
    assert "Notice Inviting Tender" in extracted
    assert "Bridge" in extracted

    parsed = parse_tender_pdf(pdf_bytes)
    assert parsed["tender_number"] == "NIT/2023/BRIDGE/402"
    assert parsed["inferred_project_type"] == "bridge"
    assert "1750.50" in parsed["estimated_cost_raw"]

def test_geocoder_empty_input():
    results = geocode_location_text("")
    assert results == []
    results_whitespace = geocode_location_text("   ")
    assert results_whitespace == []

def test_download_scene_preview_empty_urls():
    res = download_scene_preview({}, output_dir="temp_test")
    assert res is None
