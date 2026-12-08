# Demo walkthrough

![New screening](screenshots/new-screening.png)

1. **Landing page** (`/`): what FunDora does, the five-step workflow, and what it is *not*.
2. **Sign in** as a reviewer. The overview shows real counts (zero on a fresh database) and the review queue.
3. **New screening**: drop a right-eye and a left-eye photo, enter an anonymised reference (e.g. `DEMO-01`), tick
   consent, and click *Screen both eyes*. Try a non-image file first to show client-side validation.
4. **Results**, the centrepiece:
   - The eye tabs carry grade chips. The **grading ruler** shows the model's score for each grade, with the referral
     line between mild and moderate, so a spread-out result reads as uncertain at a glance.
   - Switch the viewer to **Side by side**, zoom in, and adjust heatmap opacity in **Overlay** mode.
   - Point out the quality panel, the uncertainty reasons, the model version, and the caveat under the scores.
5. **Screening workflow** panel: each orchestrator step (quality → grading → explanation → triage → paused for
   clinician) with timings and versions.
6. **Ask Copilot**: "Why was this screening flagged?" It shows which records it looked up and labels recorded facts vs
   model predictions. Then "Summarise this for the referring clinician" produces a *draft* that is never saved.
7. **Clinician review**: confirm one eye, correct the other, choose a referral status, and sign off. The workflow
   resumes, the queue empties, and the review history shows "corrected · AI said …".
8. **Download report**: a PDF built from recorded results, including the review.
9. **Ungradable case**: upload a non-retinal or blurred image. It gets no grade, plus retake advice.
10. **Patients → history**: the grade timeline and before/after slider (needs two screenings of the same reference).
11. **Batch**: upload several images with eye and reference per row, watch progress, filter, and export CSV.
12. **Model page**: metrics from held-out folds, confusion matrix, limitations. **Hindi**: toggle in the sidebar.
