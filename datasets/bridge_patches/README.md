# Bridge & Road Corridor Patch Dataset Manifest

## 1. Overview
This manifest provides ground-truth geographical coordinate pairs for positive (bridges) and negative (open water / highway corridors) samples across major infrastructure corridors in India.

- **Total Samples:** 8
- **Positive (BRIDGE):** 4
- **Negative (NO_BRIDGE):** 4

## 2. Licensing & Compliance Guidelines

### OpenStreetMap Attribution (ODbL)
All vector way geometries, tags, and spatial coordinates are derived from [OpenStreetMap](https://www.openstreetmap.org/) contributors, made available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/).
Attribution requirement: `© OpenStreetMap contributors`.

### Imagery Source Policy for Training Patches
- **Permitted**: Sentinel-2 Level-2A (Copernicus Open Access / CDSE). Open for scientific and commercial model training.
- **STRICTLY FORBIDDEN**: Google Maps Platform imagery. Google Terms of Service prohibit scraping, caching, downloading, and using imagery for ML training or model weights.
- **Esri World Imagery**: Esri Terms of Use prohibit mass extraction for machine learning model training datasets without explicit enterprise license. Excluded from patch downloads.

## 3. Integration Contract with Pin Snapping Ladder
This manifest serves the contract defined in `packages/geo/pin_snapping_ladder.py` under `LocalBridgePatchClassifierStub`:
```python
class LocalBridgePatchClassifierStub:
    def predict(self, image_patch, lat: float, lon: float) -> dict:
        # Returns structured bridge_detected probability once local open-weights are trained
```
