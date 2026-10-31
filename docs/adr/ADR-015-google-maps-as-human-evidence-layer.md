# Architecture Decision Record (ADR)

## ADR-015: Google Maps Platform as Human Evidence Layer, Not Analysis Input

### Status
Accepted

### Context
Public infrastructure auditing often requires ground-level visual verification (e.g. roadside street photography, satellite context overview) to supplement orbital multi-spectral Sentinel-2 imagery. Google Maps Platform provides high-utility geospatial APIs (Street View Metadata & Static Images, Maps Elevation, Static Maps, and Geocoding). However, Google Maps Platform Terms of Service place strict boundaries on automated systems:
1. **No Caching / Storing**: Satellite imagery and Street View tiles cannot be persisted on disk or cached locally.
2. **No Model Training**: Google imagery cannot be used to train, evaluate, or fine-tune machine learning or AI models (including vision foundation models, classifiers, or Gemini).
3. **No Automated Decisions**: Third-party proprietary imagery must not be used to automatically change audit verdicts.

### Decision
1. **Strictly for Human Review**: Google Maps Platform imagery is made available solely for human auditors to inspect visually in the browser interface.
2. **In-Memory Streaming Proxy**: All imagery requests are proxied in memory directly by the backend to the user's browser session. Zero bytes are written to disk; zero imagery is saved in local caches or exported dossiers. The API key is kept strictly in backend environment variables and is never transmitted to the client.
3. **Derived Metadata Only**: The system stores only derived metadata compliant with terms (e.g. `Street View capture date: 2023-04`, `coverage: available`, `camera bearing: 45.0°`).
4. **Triggered on Explicit User Action Only**: No Google API is called automatically on page load, map pan/zoom, or initial tender render. All calls require explicit auditor interaction (e.g. clicking "Check Roadside View" or "Static Map").
5. **Fail-Closed Hard Daily Caps**: All Google APIs are protected by configurable daily call caps that fail closed. When quota is reached or if the feature flag is disabled, the system falls back gracefully to open alternatives (e.g. Nominatim for geocoding, open DEMs for elevation, Mapillary for street photography).
6. **No Verdict Modification**: Street View or Static Maps metadata logs a neutral audit note (`ground_view_checked`) and is completely decoupled from the automated physical rule engine score.

### Alternatives Considered
- *Direct client-side embedding of Google Maps JavaScript API*: Rejected because it exposes the API key to the frontend and risks runaway billing.
- *Saving Street View photos for dossier export*: Rejected due to Google Terms of Service prohibitions against downloading and storing imagery.

### Consequences
- **Positive**: Strict regulatory and legal compliance with Google Terms of Service; zero key exposure; zero per-render cloud costs.
- **Negative**: Auditors cannot include Google imagery in offline exported PDF dossiers; they must view it live in the browser console.

