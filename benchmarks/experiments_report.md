# TenderWatch Pretrained Models & Experiments Evaluation Report

**Date:** 2026-10-31 02:57:52 UTC  
**Split Evaluated:** `ALL` (Total Projects: 3)  
**Gemini Multimodal Calls:** 0 (Deterministic Physical Cues Only)  

## 1. Summary Scorecard Across Experiments

| Experiment Name | Accuracy | Inconclusive Rate | BUILT Precision | BUILT Recall | Avg Runtime / Project | Gemini Calls Avoided | Recommendation |
|---|---|---|---|---|---|---|---|
| `baseline` | **100.0%** | 0.0% | 100.0% | 100.0% | 0.02s | 3 | **INSUFFICIENT_DATA** |

## 2. Plain Recommendations & Empirical Justification

### Recommendation for `baseline`: `INSUFFICIENT_DATA`

> Evaluated sample size (3 rows) is too small to draw decisive statistical conclusions (requires >= 30 test rows).

- **Adoption Standard**: Experiments are only admitted to the production decision path if they demonstrate positive delta on held-out TEST rows without increasing inconclusive rates.
- **Zero Model Fine-Tuning**: All evaluations used strictly frozen, pretrained, or deterministic rule weights. No weights were updated or fine-tuned.

## 3. Disagreement Matrix vs. Baseline

- **Rows Experimental Got Wrong That Baseline Got Right**: None (0 regressions)
- **Rows Experimental Got Right That Baseline Got Wrong**: None

## 4. Per-Project Verification Results

| Project ID | Project Name | Split | Ground Truth | Verdict | Multi-Cue Score | Correct |
|---|---|---|---|---|---|---|
| `KP-01` | Mahatma Gandhi Setu Ganga Bridge | `DEV` | `BUILT` | `CONSISTENT` | 0.728 | yes |
| `KP-02` | Bhadla Solar Park Phase IV | `DEV` | `BUILT` | `CONSISTENT` | 0.777 | yes |
| `KP-03` | Bogibeel Rail-cum-Road Bridge | `DEV` | `BUILT` | `CONSISTENT` | 0.728 | yes |
