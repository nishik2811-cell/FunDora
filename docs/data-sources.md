# FunDora data and weight provenance

Checked 2026-11-18. This records retrieved source terms and locally inspected artifacts; it does not certify clinical validity or substitute for the organizer's rules.

## Dataset ledger

| Asset | Project use/status | Source and terms |
|---|---|---|
| Hackathon training parquet | Previously independently inspected: 204 rows, 146 patient IDs, six columns, 512×512×3 vectors; decoded data are used by current training. Original supplied path was `/home/nishita-kumari/Downloads/dr-training-dataset.parquet` (112,643,746 bytes). A re-downloaded copy on the external drive was independently verified: SHA-256 `cfb2baea43e51133a1a5d3069be68a76e26a79b12548e83ae57e2c25a95bf4fc`. | User-supplied hackathon material. Original study redistribution licence has not been independently retrieved; do not infer it from “public study”. |
| Hackathon sample testing data | Independently inspected: all 5 rows exactly equal training rows. This is a format/integration fixture, **not held-out evaluation**. SHA-256 `d0db17ba60abb363931b7897617bd602c3436d5317a336361ff0acdf488de9e2`. | Organizer-provided terms must be retained with the download. |
| IDRiD disease grading | Reserved for external evaluation only; exact supplied archive, checksum and included licence still need inspection. | [Official data page](https://idrid.grand-challenge.org/Data/) states CC BY 4.0 and describes 516 image-level DR/DME labels; retain author attribution and notices. |
| IDRiD lesion masks | Optional future segmentation work, not implemented disease localization. | Same source describes a smaller pixel-annotated subset. Image-level grades do not supply segmentation ground truth for every image. |
| APTOS 2019 | Claude reports 3,662 training images downloaded and used in current training folds. | Claude records acceptance of competition rules by the user’s Kaggle account; exact accepted terms have not been independently audited by Codex. Preserve those terms; no blanket redistribution licence is asserted. |
| DDR / EyePACS | Not used in the current served artifact according to Claude. The DDR multipart download is incomplete. | Review exact supplied terms before use or redistribution. |

IDRiD's DME grading is based on exudate position relative to the macula. It must not silently become an interchangeable clinical edema target for the hackathon's binary label: document provenance and either justify the mapping or exclude that target for external rows. Namespace patient IDs by source and inspect exact/near duplicates across sources before any train/evaluation split. Follow the original authors' citation: Porwal et al., *Indian Diabetic Retinopathy Image Dataset (IDRiD): A Database for Diabetic Retinopathy Screening Research*, [Data 2018, 3(3), 25](https://www.mdpi.com/2306-5729/3/3/25).

## Pretrained weight ledger

The following model cards declare Apache-2.0. These are pretrained weight sources; upstream training-image redistribution rights are separate.

| Model/source | Local use | Snapshot revision | SHA-256 of cached `model.safetensors` |
|---|---|---|---|
| [EfficientNet-B0 ra_in1k](https://huggingface.co/timm/efficientnet_b0.ra_in1k) | Current backbone and baseline | `1b5383e5f79cc0f7fc067e372f8f26a5fa73f26a` | `d569899762ea9b1384ee07f4af64805cf8caa1c55f9253ebb1080dc40e87a2cd` |
| [ResNet50 a1_in1k](https://huggingface.co/timm/resnet50.a1_in1k) | Comparison | `767268603ca0cb0bfe326fa87277f19c419566ef` | `773525d5821de224f8f30c33377b7a795d7863e08522698200d3217d3f2a41bb` |
| [MobileNetV3 large ra_in1k](https://huggingface.co/timm/mobilenetv3_large_100.ra_in1k) | Comparison | `96f46a1c52932f27492dff66c72378eb99b443a7` | `f425af34cc1cead2b5d6211f789a1f30b94835dc32f9c0fcc5a916e4fd2dde85` |
| [EfficientNet-B3 ra2_in1k](https://huggingface.co/timm/efficientnet_b3.ra2_in1k) | Cached candidate; no promotion implied | `0366a75518620e0f2077789202073759f2d61393` | `279d2a53898aa89dab43fd6bd7df9f706aea4cb9cf916223988bbcb8e5850469` |
| [ConvNeXt Tiny in12k_ft_in1k](https://huggingface.co/timm/convnext_tiny.in12k_ft_in1k) | Cached candidate; pretrained on ImageNet-12k then fine-tuned on 1k, not the entire 22k | `aa096f03029c7f0ec052013f64c819b34f8ad790` | `a1aefa409b513cf209b085424eb3efffe4e4a9f511491bc2c12ea35209e6bb95` |

Claude reports downloading RETFound via the user’s account, evaluating it, and rejecting it for deployment; local weight files are present on the external drive. Exact local weight checksums and accepted terms have not yet been audited by Codex. The [official color-fundus weight card](https://huggingface.co/YukunZhou/RETFound_mae_natureCFP) declares CC BY-NC 4.0 and requires account acceptance for file access. Preserve its non-commercial restriction and attribution; do not substitute an OCT checkpoint, a task-fine-tuned derivative, or an unverified mirror. Exact revision, weight hash, accepted terms and pretraining data provenance must be recorded when supplied. Hackathon permission does not remove a weight licence's restrictions.

## Current served artifact snapshot

- Current release `efficientnet_b0-384-ens15-20261118-823cc532-t053` uses threshold 0.53 and pipeline `fundora-serve-2`. The previous release at 0.65 used the same 15 weight files.
- Metadata SHA-256: `1e997ba688fc328e72b5b8b00c87c8a3c509994491a26474e70101367563e85b`.
- All 15 member-file hashes and training/sample checksums are recorded in [artifact-audit.json](artifact-audit.json), independently computed from local files.
- Internal cross-validation and external camera results are reported separately in [the model evaluation](ml.md#current-release-and-external-evaluation).
- `model_info()` now supplies member filenames, folds and SHA-256 hashes. The backend preserves them for newly recorded model versions. Existing version rows are immutable: changed inference behavior needs a new version to avoid mixing historical provenance.

## Hackathon allowance and evaluation controls

Claude's 2026-11-18 coordination entry reports the user's confirmation that external datasets and pretrained retinal weights are allowed **for training**. Codex has not independently obtained the organizer's written policy. Preserve that policy with the final submission when available; do not claim it was independently verified here.

External data must not include any held-out patient through duplicates, alternate releases, identity aliases or task-fine-tuned weights. Document unresolved pretraining overlap rather than claiming zero contamination. Keep external sources in training folds only. Missing external quality or DME labels remain missing, never negative.

A deployed ensemble of CV models is not evaluated by averaging all its members on the original CV test patients: most members have seen those patients. Build and calibrate each evaluation ensemble solely inside the corresponding outer training fold. Thresholds and ensemble weights must be selected without outer-test labels. Multiple model/augmentation selections on the same outer folds are development choices, not an untouched test. The supplied sample test has now been verified to overlap training completely. The organizer’s hidden test remains unavailable. Independent DeepDRiD results are recorded in the external evaluation.

Claude corrected the two reported arithmetic/preprocessing discrepancies on 2026-11-18: serving now uses PIL bicubic resizing and averages seed/TTA logits within each fold before its temperature transform. This addresses calculation parity, not validation of the deployed cross-fold aggregate. The fixes were initially deployed under the unchanged artifact ID; the current release records the pipeline version on each new prediction. Earlier records without that field have unknown pipeline provenance. Keep prior run logs and label corrected evaluations separately.

## DDR source review — 2026-11-18

The [official OIA-DDR repository](https://github.com/nkicsl/DDR-dataset) identifies its images, annotations, labels and other dataset materials as CC BY-NC-SA 4.0. The [licence summary](https://creativecommons.org/licenses/by-nc-sa/4.0/) requires attribution, a licence link, identification of modifications, noncommercial use and ShareAlike for distributed adaptations. Preserve the original notices with any processed dataset; do not package DDR images under the application code's licence.

Whether particular trained weights legally constitute an adaptation is not established by this source review. Do not assert that every trained model automatically inherits ShareAlike, or that hackathon use automatically satisfies NonCommercial. Record applicable terms and obtain clarification before commercial use or ambiguous redistribution. Claude reports a browser download in progress; archive completeness, checksums, labels, patient grouping and cross-source duplicate checks remain unverified. DDR is not recorded as part of the current served model.
