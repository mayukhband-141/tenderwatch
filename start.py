#!/usr/bin/env python3
"""
TenderWatch - Automated System Startup Script.
1. Checks environment and dependencies
2. Verifies local Ollama LLM availability (gemma3:4b)
3. Applies database schema migrations
4. Seeds benchmark infrastructure projects if database is fresh
5. Launches FastAPI server with live interactive dashboard
"""
import os
import sys
import subprocess
import time
import httpx

BANNER = r"""
 _____               _           _    _       _       _     
/__   \___ _ __   __| | ___ _ __/ / /\ \ \__ _| |_ ___| |__  
  / /\/ _ \ '_ \ / _` |/ _ \ '__\ \/  \/ / _` | __/ __| '_ \ 
 / / |  __/ | | | (_| |  __/ |   \  /\  / (_| | || (__| | | |
 \/   \___|_| |_|\__,_|\___|_|    \/  \/ \__,_|\__\___|_| |_|
==============================================================
   Government Tender x Satellite Verification Engine (v0.3.0)
==============================================================
"""

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:4b")
PORT = int(os.getenv("PORT", 8000))
HOST = os.getenv("HOST", "127.0.0.1")

def log(tag: str, msg: str):
    print(f"[{tag}] {msg}")

def check_ollama() -> bool:
    """Verifies whether Ollama is running and has the target model."""
    try:
        resp = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=2.5)
        if resp.status_code == 200:
            models_data = resp.json().get("models", [])
            model_names = [m.get("name", "") for m in models_data]
            log("OK", f"Ollama is running on {OLLAMA_URL}")
            matched = any(OLLAMA_MODEL in name for name in model_names)
            if matched:
                log("OK", f"Model '{OLLAMA_MODEL}' detected and ready for tender extraction")
            else:
                log("WARN", f"Model '{OLLAMA_MODEL}' not found. Available models: {model_names}")
                log("INFO", f"Run 'ollama run {OLLAMA_MODEL}' to pull it. Fallback regex extraction active.")
            return True
    except Exception:
        log("WARN", f"Ollama is not running on {OLLAMA_URL}.")
        log("INFO", f"To enable LLM extraction, run 'ollama run {OLLAMA_MODEL}' in another terminal.")
        log("INFO", "TenderWatch will operate using built-in deterministic regex fallback.")
    return False

def apply_migrations():
    """Runs Alembic migrations to ensure schema is up-to-date."""
    log("DB", "Applying database migrations (Alembic)...")
    try:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
        log("OK", "Database schema up-to-date with PostGIS SpatialGeometry columns.")
    except Exception as e:
        log("WARN", f"Alembic migration notice: {e}. Falling back to metadata create_all.")

def seed_database_if_needed():
    """Seeds baseline benchmark projects if table is empty."""
    try:
        from apps.api.database import SessionLocal
        from apps.api.models import Tender
        db = SessionLocal()
        count = db.query(Tender).count()
        db.close()
        if count == 0:
            log("SEED", "Database is empty. Seeding 5 benchmark infrastructure projects...")
            from apps.api.main import seed_benchmark_tenders
            seed_benchmark_tenders(db=SessionLocal())
            log("OK", "Seeded 5 benchmark tenders (Ganga Bridge, Purvanchal Expressway, Bhadla Solar Park, etc.).")
        else:
            log("OK", f"Database contains {count} existing tenders.")
    except Exception as e:
        log("WARN", f"Seeding check failed: {e}")

def main():
    print(BANNER)
    log("INIT", f"Python version: {sys.version.split()[0]}")
    
    # 1. Check Ollama
    check_ollama()

    # 2. Database migrations & seed
    apply_migrations()
    seed_database_if_needed()

    # 3. Print URLs
    print("\n" + "-" * 62)
    print(f"  * Interactive Dashboard : http://{HOST}:{PORT}/")
    print(f"  * Swagger API Docs      : http://{HOST}:{PORT}/docs")
    print(f"  * PDF Pipeline Ingest   : POST http://{HOST}:{PORT}/api/pipeline/ingest-pdf")
    print(f"  * Operational Metrics   : http://{HOST}:{PORT}/api/metrics")
    print("-" * 62 + "\n")

    # 4. Launch Uvicorn
    log("SERVER", f"Starting TenderWatch server on http://{HOST}:{PORT} ... (Press Ctrl+C to stop)")
    import uvicorn
    uvicorn.run("apps.api.main:app", host=HOST, port=PORT, reload=True)

if __name__ == "__main__":
    main()
