# TenderWatch Technical Methodology & Verification Architecture

## 1. Physical Evidence Multi-Cue Rules vs. Learned Models
TenderWatch follows a strict hierarchy of evidence to maintain legal defensibility and determinism:
- **Primary Rule Suite (Deterministic & Physics-Grounded)**:
  - 1-pixel GSD error bars on physical dimensions (length, width, area).
  - Astronomical solar ephemeris (NOAA equations) for shadow-height inversion.
  - OpenStreetMap topological obstacle crossing gates (Overpass API).
  - Multi-temporal dry-season median compositing (November 1 – March 31).
  - Contractual status gates (completion dates, corrigendum milestones).
- **Secondary / Auxiliary Shadow Models**:
  - LightGBM 12-D shadow inference runner (shadow model logging, divergence delta detection).
  - Pluggable experimental detectors and embedders (`packages/cv/experimental/`).

## 2. Model Policy: Learned vs. Rule-Based
1. **Rule Engine Primacy**: Rule engine scores are sovereign. Machine learning models provide auxiliary corroboration or divergence flags for human review; they cannot unilaterally alter a verdict.
2. **Criteria for Model Training**:
   Before any deep neural network or classifier weights are trained or fine-tuned, all of the following conditions must be satisfied:
   - **Identified Failure**: A named physical cue fails consistently on verified `DEV` split rows.
   - **Label Volume**: At least 100 verified ground-truth labels with authoritative documentation.
   - **Held-Out Test Split**: At least 30 held-out `TEST` rows that are never touched during calibration or training.
   - **Explainability Check**: The model must expose interpretable features (e.g. bounding boxes, attention heatmaps, or physical dimensions with error bars).

## 3. Google Maps Platform & OpenStreetMap Data Policy
- **Human Evidence Only**: Google Maps Platform imagery is strictly for human review in the browser. It is never saved to disk, never cached, and never used as training data.
- **Open Data & ODbL**: OpenStreetMap vector features are credited to OpenStreetMap contributors under ODbL.

