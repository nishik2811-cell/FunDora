# FunDora data and weight provenance

Checked 2026-11-18. This records retrieved source terms and locally inspected artifacts; it does not certify clinical validity or substitute for the organizer's rules.

## Dataset ledger

| Asset | Project use/status | Source and terms |
|---|---|---|
| Hackathon training parquet | Previously independently inspected: 204 rows, 146 patient IDs, six columns, 512×512×3 vectors; decoded data are used by current training. Original supplied path was `/home/nishita-kumari/Downloads/dr-training-dataset.parquet` (112,643,746 bytes). A re-downloaded copy on the external drive was independently verified: SHA-256 `cfb2baea43e51133a1a5d3069be68a76e26a79b12548e83ae57e2c25a95bf4fc`. | User-supplied hackathon material. Original study redistribution licence has not been independently retrieved; do not infer it from “public study”. |
| Hackathon sample testing data | Independently inspected: all 5 rows exactly equal training rows. This is a format/integration fixture, **not held-out evaluation**. SHA-256 `d0db17ba60abb363931b7897617bd602c3436d5317a336361ff0acdf488de9e2`. | Organizer-provided terms must be retained with the download. |
| IDRiD disease grading | Reserved for external evaluation only; 508 images imported on 2026-12-25 from the Zenodo copy, whose archive includes the CC BY 4.0 licence (MD5 `b9239a4b956021a1cf0225522f11f58f`). | [Official data page](https://idrid.grand-challenge.org/Data/) states CC BY 4.0 and describes 516 image-level DR/DME labels; retain author attribution and notices. |
| IDRiD lesion masks | Optional future segmentation work, not implemented disease localization. | Same source describes a smaller pixel-annotated subset. Image-level grades do not supply segmentation ground truth for every image. |
| APTOS 2019 | 3,662 training images, used in the current training folds. | Downloaded after accepting the competition rules on Kaggle. Preserve those terms; no blanket redistribution licence is asserted. |
| OIA-DDR | 9,565 train and valid images, used in the current training folds. The official test split is used for testing only. | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/); see the source review below. Weights are offered for non-commercial research only. |
| EyePACS | Not used. | Review exact supplied terms before use or redistribution. |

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

RETFound was downloaded, evaluated and rejected for deployment. The [official color-fundus weight card](https://huggingface.co/YukunZhou/RETFound_mae_natureCFP) declares CC BY-NC 4.0 and requires account acceptance for file access. Preserve its non-commercial restriction and attribution; do not substitute an OCT checkpoint, a task-fine-tuned derivative, or an unverified mirror. Exact revision, weight hash, accepted terms and pretraining data provenance must be recorded when supplied. Hackathon permission does not remove a weight licence's restrictions.

## Current served artifact snapshot

- Current release `efficientnet_b0-384-ens15-20261225-a02e1998` uses threshold 0.59 and pipeline `fundora-serve-2`. The previous release `efficientnet_b0-384-ens15-20261118-823cc532-t053` used threshold 0.53 and was trained without DDR.
- Metadata SHA-256: `3ab67b4fc464f5789cb94b5ffa3d9d5f477c9daa8357f6fc382247a00a9f560c`.
- All 15 member-file hashes and training/sample checksums are recorded in [artifact-audit.json](artifact-audit.json), independently computed from local files.
- Internal cross-validation and external camera results are reported separately in [the model evaluation](ml.md#current-release-and-external-evaluation).
- `model_info()` now supplies member filenames, folds and SHA-256 hashes. The backend preserves them for newly recorded model versions. Existing version rows are immutable: changed inference behavior needs a new version to avoid mixing historical provenance.

## Hackathon allowance and evaluation controls

External datasets and pretrained retinal weights were confirmed as allowed **for training**; the organizer's written policy has not been obtained. Preserve that policy with the final submission when available; do not claim it was independently verified here.

External data must not include any held-out patient through duplicates, alternate releases, identity aliases or task-fine-tuned weights. Document unresolved pretraining overlap rather than claiming zero contamination. Keep external sources in training folds only. Missing external quality or DME labels remain missing, never negative.

A deployed ensemble of CV models is not evaluated by averaging all its members on the original CV test patients: most members have seen those patients. Build and calibrate each evaluation ensemble solely inside the corresponding outer training fold. Thresholds and ensemble weights must be selected without outer-test labels. Multiple model/augmentation selections on the same outer folds are development choices, not an untouched test. The supplied sample test has now been verified to overlap training completely. The organizer’s hidden test remains unavailable. Independent DeepDRiD results are recorded in the external evaluation.

Two arithmetic/preprocessing discrepancies were corrected on 2026-11-18: serving now uses PIL bicubic resizing and averages seed/TTA logits within each fold before its temperature transform. This addresses calculation parity, not validation of the deployed cross-fold aggregate. The fixes were initially deployed under the unchanged artifact ID; the current release records the pipeline version on each new prediction. Earlier records without that field have unknown pipeline provenance. Keep prior run logs and label corrected evaluations separately.

## DDR source review — 2026-11-18

The [official OIA-DDR repository](https://github.com/nkicsl/DDR-dataset) identifies its images, annotations, labels and other dataset materials as CC BY-NC-SA 4.0. The [licence summary](https://creativecommons.org/licenses/by-nc-sa/4.0/) requires attribution, a licence link, identification of modifications, noncommercial use and ShareAlike for distributed adaptations. Preserve the original notices with any processed dataset; do not package DDR images under the application code's licence.

Whether particular trained weights legally constitute an adaptation is not established by this source review. Do not assert that every trained model automatically inherits ShareAlike, or that hackathon use automatically satisfies NonCommercial. Record applicable terms and obtain clarification before commercial use or ambiguous redistribution. The images came from a full re-upload on Kaggle (`samriddhibagchi/ddr-dataset-credits-to-authors`); its "MIT" tag does not replace the official licence. Split and class counts match the published ones, every image opens, and training images identical to a test image are removed. DDR has no patient IDs, so patient overlap between its splits cannot be checked; near-duplicate and cross-source checks have not been done. DDR's official train and valid splits are part of the current served model's training data; its test split is not.

## Candidate datasets — 2026-12-25

None of these is in the served model's training data. The Asunción set was used to train one experimental model on 2026-12-26, which was not adopted (see its entry below). IDRiD, Messidor-2 and MSHF are used as external tests only (results in [ml.md](ml.md)). IDRiD, Messidor-2 and the Asunción set are downloaded and imported with `ml/fetch_open.py`, and MSHF with `ml/gate_eval.py`; for the others, sizes, labels and terms are as stated on the linked pages.

| Dataset | Images and labels | Terms and access | Planned use |
|---|---|---|---|
| [mBRSET](https://physionet.org/content/mbrset/1.0/) (Brazil) | 5,164 from 1,291 diabetic patients, portable cameras; DR grade, macular edema, quality | PhysioNet credentialed licence: account, CITI training, signed agreement | Training, with a patient-separated part kept for testing |
| [BRSET](https://physionet.org/content/brazilian-ophthalmological/1.0.1/) (Brazil) | 16,266 from 8,524 patients, two clinic cameras; DR grade, macular edema, quality | Same as mBRSET | Training |
| [Messidor-2](https://www.adcis.net/en/third-party/messidor2/) (France) | 1,748; [adjudicated labels](https://www.kaggle.com/datasets/google-brain/messidor2-dr-grades) for DR, macular edema and gradability | Request form; research and education only, no redistribution | External test |
| [IDRiD](https://ieee-dataport.org/open-access/indian-diabetic-retinopathy-image-dataset-idrid) (India) | 516; DR grade and macular edema risk | CC BY 4.0; [Zenodo copy](https://zenodo.org/records/17219542) uploaded by a third party | External test only |
| [Asunción hospital](https://zenodo.org/records/4891308) (Paraguay) | 1,437; seven DR stages, 610 of them severe or worse | CC BY 4.0 | Training: severe disease is rare in the hackathon data |
| [FDR26](https://zenodo.org/records/23101200) (Morocco) | 3,000 stated; five DR stages on the ALFEDIAM scale | CC BY 4.0 | Only after checking the grade mapping |
| [MSHF](https://doi.org/10.6084/m9.figshare.21507564) (China) | 1,302, of which 302 from a portable camera (healthy volunteers); quality labels, no DR grade | CC BY 4.0 | Testing the quality check |
| [Chákṣu](https://doi.org/10.6084/m9.figshare.20123135) (India) | 1,345, of which 1,074 Remidio phone-based and 145 Bosch handheld; glaucoma labels, no DR grade | CC BY 4.0 | Testing the quality check on portable cameras |
| [FD3611](https://doi.org/10.6084/m9.figshare.32086296) (Bangladesh) | 3,611 phone photos of a fundus viewing system; 349 DR without severity, 464 hazy, 645 normal | CC BY 4.0 | Possible stress test; not a portable fundus camera |

No openly downloadable portable-camera dataset with DR grades was found other than mBRSET.

Checks on the imported sets (`ml/overlap.py` looks for the same photo, not the same patient):

- **IDRiD:** 516 images, counts as published. Six photos occur twice; three of those pairs carry different grades. 508 images are kept: one copy per pair, or none where the grades disagree about referral (two pairs).
- **Messidor-2:** all 1,748 images match an adjudicated grade; 874 examinations are used as the patient key; four images are ungradable.
- **Asunción:** 1,437 images, counts as published. 82 pairs are practically the same photo, 16 of them with different grades. `ml/split_paraguay.py` drops repeats and photos that resemble a test photo, leaving 1,037 to train on and 260 set aside. A model trained with them was no better than the served one at separating severe from moderate eyes (AUC 0.909 for both, averaged over DeepDRiD, IDRiD and Messidor-2) and accepted more poor MSHF photos (184 against 174 of 427), so it was not adopted.
- **MSHF:** 802 of the 1,302 images are kept (302 portable, 500 clinic); ultra-widefield photos are left out because the app does not accept them. The published labels are used, except for the 187 DR-ZJU images: that tab of the published spreadsheet has broken formulas, so the majority of the three raters is used. On the other tabs that majority agrees with the published label for 1,077 of 1,115 images. Only 83 of the 302 portable photos are labelled good. MSHF has not been checked for overlap with the other sets.
- **Across datasets:** no shared photo was found between IDRiD, Messidor-2 or Asunción and the hackathon, APTOS or DDR training images. The few matches with DDR were near-blank photos; the closest Asunción ones were viewed and are different images. The check recognises resized and re-saved copies (40/40 for Asunción, 34/40 for Messidor-2) but not copies trimmed into the retina, so it lowers the risk of overlap rather than excluding it.

Not to be used: Kaggle copies of mBRSET (the original terms require credentialed access), merged bundles that repeat APTOS, DDR or IDRiD images (they can leak test images into training), and `dr-multimodal-india` on Kaggle (sampled images are about 4 KB, too small to show lesions).
