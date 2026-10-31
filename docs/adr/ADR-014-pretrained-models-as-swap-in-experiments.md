# Architecture Decision Record (ADR)

## ADR-014: Pretrained Models as Swap-in Experiments; No Fine-Tuning Until Benchmark Justifies It

### Status
Accepted

### Context
In public infrastructure verification, decisions must remain deterministic, explainable, and legally defensible before judicial or audit authorities. Traditional computer vision and modern deep learning models (SAM, OWL-ViT, Foundation Embedders like Prithvi or Clay) offer powerful semantic representations. However, blind fine-tuning or end-to-end black-box deep learning models introduce severe operational risks:
1. **Catastrophic Forgetting & Anti-Poisoning Vulnerability**: Model weights can be poisoned by misaligned contractor annotations.
2. **Loss of Mathematical Explainability**: A deep neural network cannot explain why a bridge is marked inconsistent in terms of physical meters or solar shadow ephemeris.
3. **Regulatory and Licensing Restrictions**: Google Maps Platform imagery terms strictly forbid using imagery for ML training data, model weight fine-tuning, or caching on disk. OpenStreetMap data is licensed under ODbL, requiring explicit attribution.

### Decision
1. **Rule Engine Remains Supreme**: The primary decision engine is strictly based on the 7-Phase physical multi-cue rule suite (GSD error bars, solar ephemeris, OSM topological crossing gates, persistence).
2. **Pluggable Experimental Interfaces**: All pretrained models (SAM, OWL-ViT, Foundation Embedders) are isolated in `packages/cv/experimental/` behind their own feature flags (`ENABLE_EXP_SAM`, `ENABLE_EXP_OWL_VIT`, `ENABLE_EXP_EMBEDDINGS`), all default **OFF**.
3. **No Training or Fine-Tuning**: No model weights will be trained or fine-tuned until the benchmark dataset quantitatively demonstrates a named cue failing on DEV rows.
4. **Held-Out TEST Split Policy**: The `TEST` split in `benchmarks/known_projects.csv` is strictly held-out and must never be used for hyperparameter or decision-threshold tuning.
5. **Auxiliary Cue Only**: Experimental model outputs enter the evidence vector strictly as auxiliary cues with their own error bars and failure flags. They **never** override the rule score or alter the verdict by themselves.

### Consequences
- **Positive**: Complete audit determinism, zero risk of weight drift, strict compliance with Google Maps Platform and Esri terms of use.
- **Negative**: Pretrained models cannot automatically override ambiguous cases without explicit human auditor corroboration.

