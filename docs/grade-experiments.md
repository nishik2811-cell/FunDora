# November 18 grade and referral experiments

The primary comparison used the same 192 graded local images from 141 patients. The other 12 local images have no reference severity grade. Counts below describe grade classification before the application's quality gate. Every local patient's reference CNN score came from the fold that excluded that patient. The cohort has been used in previous model development. These results support internal comparisons only.

| Grading method | Correct grades | Macro F1 | Quadratic kappa | Mild detected | Severe/PDR detected |
|---|---:|---:|---:|---:|---:|
| Current EfficientNet ensemble | 145/192 | 0.455 | 0.504 | 0/7 | 3/7 |
| Two within-group specialists with the ensemble | 144/192 | 0.424 | 0.471 | 0/7 | 2/7 |
| Ensemble with grade-prior adjustment | 115/192 | 0.396 | 0.508 | 1/7 | 4/7 |
| APTOS spatial classifier | 110/192 | 0.464 | 0.423 | 2/7 | 4/7 |
| Equal blend of the spatial classifier and ensemble | 134/192 | 0.452 | 0.524 | 0/7 | 4/7 |

The within-group specialists used 512-pixel frozen EfficientNet embeddings and separately fitted class-balanced heads within each outer training fold. The prior adjustment used inner-training grade frequencies and selected a strength using the original fold's three checkpoints and disjoint inner-validation patients. Both reduced four-grade macro F1.

The spatial classifier used a frozen ImageNet EfficientNet-B0 at 384 pixels. Its linear head used channel means and the mean of the strongest 5% of spatial responses. It fitted a scaler and class-balanced four-grade classifier on 3,445 APTOS images. In a first pass, a brightness hash matched the common fundus outline too often. The final fit used vessel-structure similarity on standardized retinal crops. Four training images met the cross-source exclusion criterion, 81 had a similar training image with a conflicting grade, and 134 further similar examples were removed among eligible images. The comparison threshold was cosine similarity ≥0.8. The four cross-source matches involved two local images recorded as ungradable. Neither patient contributed any graded image to this evaluation. These are candidate matches. The method cannot establish patient identity.

The spatial classifier gained two mild cases and one severe/PDR case, but correctly graded only 65/136 moderate cases versus 119/136 for the current system. Its macro F1 difference from the current ensemble was +0.009, with a paired patient-bootstrap 95% interval of −0.126 to +0.117. The experiments did not establish a better overall grading model.

## Referable-DR screening

Each model received its own threshold chosen to target 90% sensitivity on the **same inner validation patients**, then applied once to that fold's held-out patients. Both arms used the same 143 referable and 49 non-referable graded images.

| Screening score | True positives | False negatives | True negatives | False positives | Sensitivity | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Current CNN score | 116 | 27 | 37 | 12 | 81.1% | 75.5% | 0.856 |
| Equal blend with the spatial classifier | 121 | 22 | 36 | 13 | 84.6% | 73.5% | 0.874 |

The blend flagged five more referable images and one more non-referable image. Its paired patient-bootstrap 95% interval for the F1 difference was −0.017 to +0.055. The released threshold was selected using a different nested procedure, with a previously reported internal F1 of 0.888. This experiment does not support replacing that threshold. All four methods above are experimental. The serving model, Grad-CAM targets and referral policy retain the existing release.

## Reproduction

From the project root, use the existing ML virtual environment, locally cached ImageNet weights, fold checkpoints and datasets. The NPZ contains the experimental scaler, coefficients and class order. Input image records stay in their existing data locations.

```bash
export HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=3 MKL_NUM_THREADS=3
ml/.venv/bin/python ml/experiments/grade_specialists.py
ml/.venv/bin/python ml/experiments/grade_prior.py
ml/.venv/bin/python ml/experiments/spatial_grade.py \
  "/run/media/nishita-kumari/128GB DRIVE/FunDora-data/aptos" \
  --save-head ml/experiments/spatial_grade.npz
ml/.venv/bin/python ml/experiments/spatial_referral.py
```

[Within-group results](../ml/experiments/grade_specialists.json) · [Grade-prior results](../ml/experiments/grade_prior.json) · [Spatial classifier and blend](../ml/experiments/spatial_grade.json) · [Paired referral results](../ml/experiments/spatial_referral.json)
