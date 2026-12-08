# Clinical policy evidence and activation status

Reviewed by Codex against primary public sources on 2026-11-18. This is engineering source review, **not clinician approval or clinical validation of FunDora**.

## Current executable policy

Every screening enters clinician review. The rule returns `category=clinician_review`, `rule_id=manual-review-required`, `rule_version=2`, and `requires_clinician_review=true`. Ungradable photographs and operational failures are separately recorded. Structured reason codes also preserve unassessed eyes, model uncertainty, and positive referable-DR/DME model signals; these are model outputs, not confirmed disease findings. No automated treatment, urgency tier or rescreen interval is assigned. Clinicians record referral workflow actions and approve completion.

## Evidence for a future reviewed policy

The [ICMR/DHR diabetic retinopathy workflow](https://www.icmr.gov.in/icmrobject/uploads/STWs/1726569102_diabetic_retinopathy.pdf), July 2020, uses clinically observed findings and directs non-ophthalmologists to refer detected DR. It also requires examinations beyond fundus classification. FunDora cannot claim those examination findings from an image score.

The [ICO diabetic eye-care guidelines](https://icoph.org/eye-care-delivery/diabetic-eye-care/) provide screening/evaluation recommendations with differing resource settings. A clinical lead must choose the applicable pathway before translating it into thresholds or scheduling rules.

The [NHS screening standards](https://www.gov.uk/government/publications/diabetic-eye-screening-programme-standards/nhs-diabetic-eye-screening-pathway-standards-from-1st-october-2024-public-facing-guidance-information) retain a specialist assessment route for ungradable photography. An ungradable image cannot be treated as a negative screening result.

## Why urgency automation remains inactive

The model combines severe NPDR/PDR, has very small minority support, lacks externally validated DME capability and lacks symptom/visual-acuity inputs. Its calibration is transferred from cross-validation and is not a held-out estimate for the exact served checkpoint. Directly mapping those outputs into apparently finalized clinical urgency would overstate what has been verified.

Before activating a clinical policy, obtain a clinician-reviewed mapping for this setting, preserve missing-eye/failed-image flags, version its source and definitions, test mixed-eye and uncertain cases, and present recommendations as pending human review. Any revised category/shape is coordinated with Claude before the UI builds against it.

## Accuracy round 2 operating-point review — 2026-11-18

A target sensitivity of 0.90 is an experimental model-selection objective, not clinical approval of a score threshold. The ICMR workflow above describes examination and referral pathways; it does not validate a FunDora threshold. Another device's headline sensitivity cannot establish acceptability here without matching population, reference standard, endpoint and handling of ungradable cases.

For each outer patient fold, choose calibration and thresholds using only that fold's training patients. If pooling inner out-of-fold predictions, train every contributing inner model without the outer-test patients. Reusing the other outer folds' predictions for threshold selection is contaminated: their models were trained on the current outer-test patients. Treat such existing results as exploratory, not clean validation. Repeated selection on outer-fold results also makes them development estimates.

Keep argmax grades for now: the proposed ordinal decoder's higher kappa and mild recall accompanied lower severe/PDR recall and macro F1. A metric tradeoff alone does not justify changing recorded severity. Preserve the model's grade and binary referable output separately, including disagreements.

Report classifier-only results and complete workflow routing separately: denominator, false negatives/positives, quality rejection, abstention, review completion and referral completion. Sending an image to a review queue does not prove it was reviewed or that disease was detected. All cases remain subject to the existing human-review policy; no urgency or referral rule is changed by this review.
