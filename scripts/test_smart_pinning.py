import sys
sys.path.insert(0, ".")
from packages.geo.satellite_tile_fetcher import fetch_real_satellite_patch
from packages.cv.structure_verifier import verify_infrastructure_with_gemini

def find_barrage():
    points = [
        (18.710, 80.020, "E +1.2km"),
        (18.718, 80.025, "NE +1.9km"),
        (18.723, 80.032, "NE +2.8km"),
        (18.725, 80.040, "NE +3.6km"),
        (18.705, 80.030, "SE +2.3km")
    ]
    for lat, lon, label in points:
        print(f"\nChecking {label} ({lat}, {lon})...")
        patch = fetch_real_satellite_patch(lat=lat, lon=lon, zoom=15, width=440, height=330)
        res = verify_infrastructure_with_gemini(patch, "dam", "Lakshmi Medigadda Barrage Godavari River", lat, lon)
        det = res.get("structure_detected")
        print(f"Detected: {det} | Status: {res.get('completion_status')} | Type: {res.get('structure_type')}")
        print(f"Evidence: {res.get('visual_evidence')}")
        if det:
            print(f">>> FOUND STRUCTURE AT ({lat}, {lon})!")
            return lat, lon, res

if __name__ == "__main__":
    find_barrage()
