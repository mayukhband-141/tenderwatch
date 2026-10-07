"""
Unit and integration tests for Firecrawl & Webhook scraping engine.
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from apps.api.main import app
from packages.crawler.firecrawl_client import FirecrawlClient, continuous_crawler

client = TestClient(app)

def test_firecrawl_client_search_fallback():
    fc = FirecrawlClient()
    results = fc.search_and_scrape("bridge ganga", limit=2)
    assert len(results) > 0
    assert "title" in results[0]
    assert "content" in results[0]
    assert results[0]["engine"] in ["firecrawl-api", "stealth-tender-feed"]

def test_crawler_status_endpoint():
    res = client.get("/api/crawler/status")
    assert res.status_code == 200
    data = res.json()
    assert "firecrawl_configured" in data
    assert "engine" in data
    assert "webhook_url" in data
    assert data["webhook_url"] == "/api/webhooks/firecrawl"

def test_continuous_crawler_toggle():
    res_on = client.post("/api/crawler/continuous/toggle?enable=true")
    assert res_on.status_code == 200
    assert res_on.json()["continuous_scraping_active"] is True

    res_off = client.post("/api/crawler/continuous/toggle?enable=false")
    assert res_off.status_code == 200
    assert res_off.json()["continuous_scraping_active"] is False

def test_firecrawl_webhook_ingestion():
    payload = {
        "type": "crawl.page",
        "data": [
            {
                "markdown": "NOTICE INVITING TENDER\nTender Ref: FC-WEBHOOK-TEST-2024\nTitle: Construction of Cable Stay Bridge over Godavari\nCost: Rs 890,00,00,000\nStart: 2020-03-01\nEnd: 2023-08-31\nLocation: Rajahmundry, Andhra Pradesh",
                "metadata": {
                    "title": "Godavari Cable Bridge NIT",
                    "sourceURL": "https://etenders.gov.in/eprocure"
                }
            }
        ]
    }
    res = client.post("/api/webhooks/firecrawl", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "received"
    assert data["processed_count"] == 1
    assert data["ingested"][0]["status"] == "ingested"
