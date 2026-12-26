# Machine learning

Code in `ml/` (training, evaluation) and `backend/app/inference/` (serving; the canonical preprocessing
and model definition live here so training and serving cannot drift).

## Reproduce

```bash
cd ml
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
.venv/bin/python decode.py ~/Downloads/dr-training-dataset.parquet data      # parquet -> PNGs + labels.csv
.venv/bin/python dataset_report.py data                                       # -> reports/dataset_report.md
.venv/bin/python finetune.py cv efficientnet_b0.ra_in1k                       # nested grouped CV -> reports/finetune_*.json
.venv/bin/python finetune.py cv resnet50.a1_in1k
.venv/bin/python finetune.py cv mobilenetv3_large_100.ra_in1k
.venv/bin/python finetune.py final efficientnet_b0.ra_in1k                    # all-data model -> models/
```

CUDA is used automatically when `torch.cuda.is_available()`. On this machine the NVIDIA kernel module was not loaded,
so the initial baseline came from CPU training (EfficientNet-B0 at 384 px: ~18 s/epoch).
Frozen-feature baselines (`features.py` + `cv.py`) are kept for comparison.

## Dataset (verified, see `ml/reports/dataset_report.md`)

- 204 images, 146 patients (`id`), 512×512 RGB stored as comma-separated integers. No age or laterality column.
- DR grade: Moderate 136, No DR 42, Ungradable 12, Mild 7, Severe 5, PDR 2. **Five-stage grading is not supportable**:
  three classes have 2–7 examples. The model outputs four classes, with Severe NPDR and PDR merged (`severe_pdr`), and the
  primary screening output is **referable DR** (moderate NPDR or worse, ICDR).
- Macular oedema labels (Yes 94 / No 92) are trained as a second head; the 18 "Ungradable"/"Not able to predict" are masked.
- Every image carries **burned-in camera text (ID, eye, timestamp)**. `sanitize()` masks everything outside the retina disc
  before storage and before the model sees the image. Text overlapping the retina itself is not removed.
- 4 near-duplicate pairs, all within one patient (repeat captures). No cross-patient near-duplicates (max cosine 0.475).

## Method

- **Preprocessing** (`fundus-crop-v1`): retina mask from the red channel → mask outside → square crop around the disc →
  384 px → ImageNet normalisation. No contrast enhancement: CLAHE/Ben-Graham style filters were not adopted without
  evidence they help on this data, and they can exaggerate artefacts.
- **Model**: ImageNet-pretrained timm backbone + three linear heads (grade 4-way, DME, gradable). Loss = class-weighted
  (square-root inverse frequency) cross-entropy with 0.05 label smoothing + 0.5 × DME BCE + gradable BCE. AdamW, one-cycle
  LR (backbone 2e-4, heads 1e-3), dropout 0.3, augmentation: flips, 180° rotation, small scale, colour jitter.
  Flip test-time augmentation.
- **Evaluation protocol**: outer 5-fold StratifiedGroupKFold by patient (strata: non-referable / referable / ungradable).
  Inside each outer training fold, an inner grouped validation split (patients disjoint) drives early stopping
  (patience 6), temperature scaling per head, and thresholds: referable threshold = highest that keeps inner-validation
  sensitivity ≥ 90%. Thresholds are applied unchanged to the outer fold. **Only outer-fold predictions are reported.**
- **The served model** uses 15 EfficientNet-B0 members. Within each fold, averaging logits across seeds and both image views precedes temperature scaling. Deployment averages the five resulting probability vectors. Internal evaluation scores each patient with the fold that excluded them.

## Current release and external evaluation

`efficientnet_b0-384-ens15-20261225-a02e1998`, served since 2026-12-26 with pipeline `fundora-serve-2` and a referable threshold of 0.59 (median of the fold thresholds). Same architecture, folds and seeds as the previous release, with two changes: 9,565 OIA-DDR train and valid images were added to the training folds, and training ran for up to 25 epochs instead of 12 (early stopping in both). The gains below therefore cannot be credited to the added images alone. Acceptance rules were written before scoring. Each model is shown at its own cut-off (0.53 previous, 0.59 current), on all graded images before quality rejection, previous → current:

| Test set | Referable AUC | Sensitivity | Specificity | Grade QWK (4 classes) |
|---|---|---|---|---|
| Hackathon cross-validation (192) | 0.911 → 0.934 (n.s.) | see below | see below | 0.504 → 0.565 (n.s.) |
| DeepDRiD evaluation (400) | 0.937 → **0.977** | 68.3% → 97.0% | 96.6% → 88.1% | 0.759 → 0.769 |
| DeepDRiD validation (400) | 0.938 → **0.967** | 69.4% → 95.6% | 98.2% → 85.0% | 0.793 → 0.741 |
| IDRiD (508) | 0.956 → 0.954 (n.s.) | 78.6% → 84.0% | 97.4% → 96.8% | 0.767 → **0.806** |
| Messidor-2 (1,744) | 0.906 → **0.946** | 41.4% → 67.0% | 98.6% → 96.5% | 0.645 → **0.749** |
| OIA-DDR test (3,759), same source as its training data | 0.887 → **0.965** | 31.4% → 68.1% | 99.3% → 98.8% | 0.495 → **0.817** |

Bold: 95% CI of the paired bootstrap difference excludes 0; n.s.: it does not. The DeepDRiD QWK differences were not tested. In hackathon cross-validation at per-fold cut-offs the current model reaches 83.9% sensitivity and 75.5% specificity; no nested estimate exists for its 0.59 cut-off.

- **Still weak:** a third of referable eyes in Messidor-2 and OIA-DDR are missed, and many severe eyes are graded moderate (79 of 110 in Messidor-2).
- **Worse on the hackathon data (small counts):** severe/PDR F1 fell from 0.40 to 0.23 (7 images) and the ranking of ungradable photos from AUC 0.914 to 0.778 (12 images).
- **Quality check (MSHF, `ml/gate_eval.py`), previous → current:** good photos rejected, portable 33 → 5 of 83, clinic 243 → 55 of 292; poor photos accepted, portable 8 → 74 of 219, clinic 0 → 100 of 208.
- **Averaging both models: rejected.** It raised QWK on DeepDRiD, where the idea came from, but on Messidor-2 it was significantly worse than the current model alone.
- **Per-clinic cut-off for the previous model (`ml/site_threshold.py`): failed its preset rule.** With 200 labelled images, median sensitivity on quality-accepted OIA-DDR images was 64.7% (required: 80%) at 88.8% specificity.

The application withholds grades for rejected photos and queues them for human review. Reports for each test set are in `ml/reports/external_*_efficientnet_b0-384-ens15-20261225-a02e1998.json`.

### Previous release (threshold 0.53)

`efficientnet_b0-384-ens15-20261118-823cc532-t053` uses pipeline `fundora-serve-2` and a referable score threshold of 0.53. The 15 weight hashes and all per-fold calibrations match the preceding artifact. Grade predictions and image-quality decisions use the same rules as before this threshold change.

Threshold selection used four inner patient folds within each of five outer folds. Inner models used one seed and outer predictions used three. Each outer fold received its own independently selected threshold. On 192 graded images the pooled counts were TP 127, FN 16, TN 33 and FP 16. Sensitivity was **88.8%** (patient-bootstrap 95% CI 82.2–94.7%), specificity **67.3%** (52.9–81.4%), and referable F1 **0.888**. The fixed deployment value 0.53 was subsequently fitted using the pooled out-of-fold scores. Four-class macro F1 remains **0.455** and quadratic kappa **0.504**. Mild recall was **0/7**, severe/PDR recall **3/7**. [Nested evaluation output](../ml/reports/nested_threshold_b0_384_aptos_s3.json)

**External camera performance.** Each DeepDRiD split has 400 labelled images from 100 patients. The following retrospective comparison applies the already selected 0.53 operating point to the stored probabilities from the same weights and pipeline. Counts are per image. Neither split was used for threshold selection. The archived evaluation at 0.65 is retained. [Challenge split scores](../ml/reports/external_deepdrid_online-challenge1-2-evaluation.json) · [Validation split scores](../ml/reports/external_deepdrid_regular-fundus-validation.json)

| Split | Quality check accepted | Sensitivity across all stored scores | Specificity across all stored scores | Among accepted images: TP / FN / TN / FP |
|---|---:|---:|---:|---:|
| Challenge evaluation | 59/400 | 112/164 (68.3%) | 228/236 (96.6%) | 16 / 13 / 28 / 2 |
| Validation | 80/400 | 125/180 (69.4%) | 216/220 (98.2%) | 21 / 21 / 38 / 0 |

**OIA-DDR official test split (4,105 images; 3,759 with a grade).** Same model at 0.53; DDR was not used for training or threshold selection. DDR publishes no patient IDs, so the confidence interval is per image. [Scores](../ml/reports/external_ddr_test.json)

| Images | Referable AUC | Sensitivity | Specificity |
|---|---:|---:|---:|
| All graded (3,759) | 0.887 (95% CI 0.877–0.898) | 531/1690 (31.4%) | 2055/2069 (99.3%) |
| Accepted by the quality check (2,269) | 0.863 (0.846–0.878) | 172/802 (21.4%) | 1457/1467 (99.3%) |

Ranking partly transfers, but the 0.53 threshold does not: it misses most moderate disease (21% flagged) and about 28% of severe NPDR/PDR. The quality check rejected all 346 ungradable images and also 1,490 of 3,759 gradable ones. This result is why OIA-DDR was added to training.

The application withholds grades for rejected photos. A queue entry records a request for human review. Detection and follow-up outcomes for those images remain unknown. The internal 90% sensitivity target and external quality coverage remain important limitations for the demo.

## Results

Outer-fold results, patient-grouped 5-fold CV (204 images). "Ref" = referable DR (moderate NPDR or worse).

| Model | Ref AUC | Ref F1 | Ref sens / spec | Any-DR AUC | DME AUC | DME F1 | Ungradable AUC | 4-grade weighted F1 | macro F1 | QWK |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| EfficientNet-B0, fine-tuned, single seed (CPU, previously served) | 0.850 | 0.834 | 0.83 / 0.55 | 0.800 | 0.813 | 0.762 | 0.916 | 0.694 | 0.371 | 0.459 |
| EfficientNet-B0, frozen features + logistic head | 0.826 | 0.863 | 0.90 / 0.45 | 0.843 | 0.802 | 0.725 | 0.960 | 0.698 | 0.411 | 0.431 |
| **EfficientNet-B0 + APTOS 2019 + OIA-DDR (training folds only), 3 seeds per fold (served)** | **0.934** | 0.873 | 0.84 / 0.76 | 0.928 | **0.850** | 0.769 | 0.778 | 0.725 | 0.415 | 0.565 |
| **EfficientNet-B0 + APTOS 2019 (training folds only), 3 seeds per fold (original thresholds)** | **0.911** | 0.859 | 0.81 / 0.78 | 0.893 | **0.824** | 0.727 | 0.914 | 0.738 | 0.455 | 0.504 |
| EfficientNet-B0, 3-seed ensemble per fold (served before APTOS) | **0.897** | 0.889 | **0.87 / 0.76** | 0.853 | 0.800 | 0.720 | 0.946 | 0.726 | 0.359 | 0.543 |
| EfficientNet-B0, single seed (GPU rerun) | 0.895 | 0.872 | 0.86 / 0.67 | 0.845 | 0.799 | 0.738 | 0.960 | 0.730 | 0.365 | 0.577 |
| EfficientNet-B0 at 512 px | 0.878 | 0.858 | 0.83 / 0.71 | 0.855 | 0.800 | 0.729 | 0.928 | 0.728 | 0.365 | 0.560 |
| EfficientNet-B3 at 512 px | 0.870 | 0.871 | 0.83 / 0.80 | 0.850 | 0.784 | 0.721 | 0.892 | 0.662 | 0.325 | 0.448 |
| RETFound ViT-L, full fine-tune @224 | 0.756 | 0.844 | 0.87 / 0.45 | 0.717 | 0.644 | 0.695 | 0.811 | 0.609 | 0.270 | 0.270 |
| RETFound ViT-L, frozen features + logistic head @224 | 0.737 | 0.840 | 0.88 / 0.37 | 0.745 | 0.783 | 0.690 | 0.932 | 0.620 | 0.355 | 0.345 |
| ConvNeXt-Tiny (IN-22k) | 0.860 | 0.880 | 0.87 / 0.67 | 0.857 | 0.746 | 0.686 | 0.936 | 0.723 | 0.398 | 0.455 |
| MobileNetV3-Large, fine-tuned | 0.868 | 0.848 | 0.86 / 0.51 | 0.859 | 0.772 | 0.704 | 0.905 | 0.722 | 0.358 | 0.502 |
| ResNet50, fine-tuned | 0.721 | 0.857 | 0.88 / 0.49 | 0.765 | 0.671 | 0.667 | 0.707 | 0.626 | 0.250 | 0.110 |

Fine-tuned B0 detail: referable confusion [[TN 27, FP 22], [FN 25, TP 118]], ECE 0.117. 4-grade per-class F1:
no DR 0.52, mild **0.00** (7 images), moderate 0.81, severe/PDR 0.15 (7 images). Learned ungradable detection at its
threshold catches 4/12 (the deterministic quality checks run in addition). The referable threshold targeted ≥ 90%
sensitivity on inner folds but reached 83% on held-out patients; a stricter target or larger data is needed.

**Model choice (2026-11-18, Phase B: external data).** APTOS 2019 (3,662 graded images, Kaggle) is appended to every
*training* fold; inner validation, calibration, thresholds and all metrics use our patients only. APTOS images carry no
quality label, so their gradability is masked from the quality-head loss (the first, unmasked run had ungradable AUC
0.801). Bootstrap, APTOS ensemble minus previous served ensemble: referable AUC +0.014 [−0.027, +0.055], DME +0.023
[−0.028, +0.079] (both n.s. gains), ungradable AUC −0.032 [−0.068, −0.002] (small significant loss in ranking, although at
the threshold it now catches 8/12 ungradable images vs 4/12), grade QWK −0.037 (n.s.). Per-class: **severe NPDR/PDR F1
0.40 vs 0.00**, any-DR AUC 0.893 vs 0.853. Adopted under the pre-declared rule (no significant loss on referable or DME,
a gain elsewhere). Original threshold artifact `efficientnet_b0-384-ens15-20261118-823cc532`. Caveats: referable sensitivity at the
chosen threshold is 0.81 (thresholds are fitted on ~33 inner-validation patients per fold and are noisy); the gradable
ranking dipped slightly, while the deterministic quality checks still apply to every image.
RETFound (gated weights, user's HF account) was tried and **not** adopted: at its native 224 px it trailed ImageNet-B0
both fine-tuned (0.756) and frozen (0.737), most likely because microaneurysm-scale detail is lost. OIA-DDR has since been
obtained; the model trained with it is the [current release](#current-release-and-external-evaluation).

**Model choice (2026-11-18, Phase A).** Patient-level paired bootstrap (`ml/compare.py`), 3-seed B0 ensemble minus the
previous served model: referable AUC **+0.047 (95% CI +0.015 to +0.082, significant)**, DME −0.013 [−0.052, +0.025],
ungradable +0.030 [−0.014, +0.105], grade QWK +0.083 [−0.029, +0.205] (all n.s.). Adopted: served as an ensemble of all
15 fold×seed models (`efficientnet_b0-384-ens15-20261118-cbd874a4`), each member with its own fold calibration, so the
reported CV numbers describe the served members. Caveat: the identical single-seed config rerun on GPU scored 0.895, so part
of the gap is run-to-run variance in the old CPU run; seed averaging is what reduces that variance. 512 px, B3 and ConvNeXt
gave no significant gain (ConvNeXt DME significantly worse). CPU serving cost of the ensemble: ~0.75 s quality, ~0.75 s
grading, ~1.3 s Grad-CAM per image.

**Earlier model choice.** Paired bootstrap over patients (2,000 resamples) of the outer-fold predictions, MobileNetV3 minus B0:
referable AUC +0.018 (95% CI −0.029 to +0.067, not significant), DME AUC −0.040 (−0.081 to −0.002, significantly worse),
ungradable AUC −0.012 (−0.044 to +0.016). B0 stays the served model: no measurable loss on the primary output, and a better
macular oedema head. ResNet50 underperforms on every task with this data size and recipe. B0 CV ran on CPU and the other
two on the RTX 4060 (same code and seeds); GPU kernels are not bit-identical, so expect small run-to-run differences.

The brief gives a benchmark F1 of 0.88. Its label definition, averaging method and test split remain unverified. The local results use patient-grouped folds of a 204-image subset.

## Quality gate, uncertainty, explanations

- **Quality** = deterministic checks (retina coverage, red-dominance "is this a fundus", brightness, glare, Laplacian
  sharpness: thresholds in `backend/app/inference/__init__.py`, chosen from the dataset distributions) **plus** the learned
  gradable head. Either failing makes the image ungradable, and no grade is produced.
- **Uncertainty** = `high` if the referable score is within 0.15 of its threshold, the top grade is < 50%, or the
  prediction moves > 0.2 when the image is mirrored; `moderate` within 0.30 / top < 70%; else `low`. Anything not `low`,
  any `severe_pdr`, and any disagreement between the grade and the referable flag sets `needs_review`.
- **Grad-CAM**: gradients of the target log-probability w.r.t. the last conv block, ReLU, mapped back through the crop to
  the original pixel grid, masked to the retina, returned as an RGBA PNG. It shows influence, **not lesions**.

## Not implemented (and why)

- **Lesion detection/segmentation** requires pixel or lesion annotations. The current training set supplies image-level grades. IDRiD is used for external evaluation only.
- **Progression prediction**: no longitudinal labels. History shows recorded grades only.
- **ONNX/offline inference**: gradient Grad-CAM needs the PyTorch graph. An ONNX classifier is a possible later path
  once prediction parity is tested; offline mode is not claimed.

The November 18 grade and referral experiments include patient-separated comparisons, minority-grade error counts and a trained APTOS spatial classifier. [Experiment report and reproduction commands](grade-experiments.md)
