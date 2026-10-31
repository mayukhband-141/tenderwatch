# TenderWatch Responsible Use & Legal Compliance Policy

## 1. Principles of Defensible Infrastructure Auditing
TenderWatch is designed to provide objective, mathematical, and legally defensible evidence regarding public civil works.
- **Strictly No Accusatory Language**: The system uses objective physical characterizations: `CONSISTENT`, `POTENTIAL_MISMATCH`, and `INCONCLUSIVE`. The terms "fraud", "ghost project", or "scam" are strictly forbidden across all user interfaces, database models, and documentation.
- **Human In The Loop**: Machine learning and remote sensing outputs represent probabilistic indicators, not legal adjudications. All automated findings require human auditor review.

## 2. Google Maps Platform Compliance
1. **Human Review Only**: Google Maps Platform imagery (Street View and Static Maps) is intended exclusively for the human auditor to look at in the browser interface.
2. **No Caching / No Disk Storage**: The platform never stores Google tiles or imagery on disk or in persistent caches. All images are streamed directly into memory.
3. **No Model Training or Dataset Extraction**: Google Maps imagery must never be used for machine learning training, fine-tuning, benchmark label assignment, or feature distillation.
4. **Derived Data Boundaries**: Only permitted metadata (capture date, camera approach bearing, coverage availability) may be stored in audit logs.
5. **Decoupled Scoring**: Street View or Google Maps observations do not alter the multi-cue verification verdict. They serve solely as contextual human evidence.

## 3. Open Data Licensing (ODbL)
All vector boundaries, highway corridors, waterways, and bridge locations queried via OpenStreetMap are licensed under the Open Database License (ODbL) by the OpenStreetMap Foundation.
Attribution: `© OpenStreetMap contributors`.

