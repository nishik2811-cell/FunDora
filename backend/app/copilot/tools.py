"""Copilot tools: thin, read-only wrappers over app.services. Each returns (result_for_model, ui_summary, screening_id).

Results sent to the model are trimmed to what is needed to answer (no URLs, no raw quality measurements).
"""
from __future__ import annotations

import json
import time
from typing import Any

from .. import services
from ..errors import APIError
from ..models import AgentAction, Screening

# Approved general-information text (ICDR-based plain-language descriptions). The model may quote these as
# "general information"; it is told not to elaborate beyond them for clinical specifics.
GLOSSARY = {
    "no_dr": "No diabetic retinopathy: no visible microvascular lesions on the photograph.",
    "mild": "Mild non-proliferative DR (NPDR): microaneurysms only.",
    "moderate": "Moderate NPDR: more than microaneurysms (e.g. dot/blot haemorrhages, hard exudates, cotton-wool spots) "
                "but less than severe NPDR. In the international (ICDR) scale this is the usual threshold for referable DR.",
    "severe_pdr": "Severe NPDR: e.g. many intraretinal haemorrhages in all four quadrants, venous beading, or IRMA, "
                  "without neovascularisation. Proliferative DR: neovascularisation or vitreous/preretinal haemorrhage. "
                  "This app merges both into one output class because training examples were very few.",
    "dme": "Diabetic macular oedema: retinal thickening or hard exudates near the centre of the macula. Can threaten "
           "central vision at any DR grade.",
    "gradcam": "Grad-CAM heatmap: highlights image regions that most increased the model's referable-DR score. It is "
               "not a lesion detector; bright areas are not confirmed findings and can include artefacts.",
    "uncertainty": "Uncertainty in this app is high when the referable score is near the decision threshold, when no "
                   "single grade dominates, or when the prediction changes on a mirrored image. Uncertain results are "
                   "sent for clinician review.",
    "ungradable": "An ungradable image is too blurred, dark, over-exposed, or not a fundus photo. No grade is given; "
                  "the image should be retaken.",
}

TOOLS: list[dict] = [
    {"name": "get_screening", "description": "Get one screening by id: per-eye model results (grade, scores, uncertainty, "
     "image quality), triage recommendation, review status and clinician reviews.",
     "input_schema": {"type": "object", "properties": {"screening_id": {"type": "string"}}, "required": ["screening_id"],
                      "additionalProperties": False}, "strict": True},
    {"name": "patient_history", "description": "List all screenings for a patient (internal patient id from get_screening), newest first.",
     "input_schema": {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"],
                      "additionalProperties": False}, "strict": True},
    {"name": "search_screenings", "description": "Search screenings. All filters optional. review_status: pending|reviewed|not_required. "
     "grade: no_dr|mild|moderate|severe_pdr. q: patient reference substring.",
     "input_schema": {"type": "object", "properties": {
         "review_status": {"type": "string", "enum": ["pending", "reviewed", "not_required"]},
         "grade": {"type": "string", "enum": ["no_dr", "mild", "moderate", "severe_pdr"]},
         "q": {"type": "string"}}, "additionalProperties": False}},
    {"name": "review_queue", "description": "Screenings currently awaiting clinician review (reviewer accounts only).",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "followups", "description": "Follow-up tracking records, optionally filtered by status (pending|completed).",
     "input_schema": {"type": "object", "properties": {"status": {"type": "string", "enum": ["pending", "completed"]}},
                      "additionalProperties": False}},
    {"name": "workflow_steps", "description": "The orchestrator's recorded steps for a screening (quality check, grading, explanation, triage, review pause, report).",
     "input_schema": {"type": "object", "properties": {"screening_id": {"type": "string"}}, "required": ["screening_id"],
                      "additionalProperties": False}, "strict": True},
    {"name": "model_info", "description": "The screening model's version, supported grades, thresholds, cross-validation metrics and limitations.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "glossary", "description": "Approved plain-language definitions. topic: no_dr|mild|moderate|severe_pdr|dme|gradcam|uncertainty|ungradable.",
     "input_schema": {"type": "object", "properties": {"topic": {"type": "string", "enum": sorted(GLOSSARY)}}, "required": ["topic"],
                      "additionalProperties": False}, "strict": True},
    {"name": "propose_draft", "description": "Show the user a DRAFT text (e.g. a referral letter summary or review comment) for them "
     "to edit and use. Nothing is saved or sent. Only include facts already retrieved with other tools.",
     "input_schema": {"type": "object", "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                      "required": ["title", "text"], "additionalProperties": False}, "strict": True},
]

LABELS = {"get_screening": "screening record", "patient_history": "patient history", "search_screenings": "screening search",
          "review_queue": "review queue", "followups": "follow-ups", "workflow_steps": "workflow steps",
          "model_info": "model information", "glossary": "approved glossary", "propose_draft": "draft"}


def _eye(e: dict) -> dict:
    a = e.get("analysis") or {}
    q = a.get("quality") or {}
    return {k: v for k, v in {
        "image_id": e["image_id"], "eye": e["eye"], "status": e["status"],
        "error": e.get("error"),
        "gradable": q.get("gradable"), "quality_issues": q.get("issues"), "quality_score": q.get("score"),
        "model_grade": a.get("grade"), "grade_scores": a.get("grade_probs"),
        "referable_dr": a.get("referable_dr"), "referable_score": a.get("referable_prob"),
        "dme_suspected": a.get("dme"), "dme_score": a.get("dme_prob"),
        "uncertainty": a.get("uncertainty"), "uncertainty_reasons": a.get("uncertainty_reasons"),
        "needs_review": a.get("needs_review"), "heatmap_available": bool(e.get("cam_url")),
        "model_version": a.get("model_version"),
    }.items() if v is not None}


def _screening(s: dict) -> dict:
    return {
        "screening_id": s["id"], "patient_id": s.get("patient_id"), "patient_ref": s.get("patient_ref"),
        "created_at": s["created_at"], "status": s["status"], "review_status": s["review_status"],
        "triage_recommendation": s.get("referral"),
        "eyes": [_eye(e) for e in s["eyes"]],
        "clinician_reviews": [{"revision": r["revision"], "created_at": r["created_at"], "eye_grades": r["eye_results"],
                               "referral_status": r["referral_status"], "comment": r["comment"]} for r in s.get("reviews", [])],
    }


def _brief(s: dict) -> dict:
    return {"screening_id": s["id"], "patient_ref": s.get("patient_ref"), "created_at": s["created_at"],
            "status": s["status"], "review_status": s["review_status"],
            "eyes": [{"eye": e["eye"], "model_grade": (e.get("analysis") or {}).get("grade"),
                      "gradable": ((e.get("analysis") or {}).get("quality") or {}).get("gradable")} for e in s["eyes"]]}


def run(name: str, args: dict, db, user) -> tuple[Any, str, str | None]:
    if name == "get_screening":
        s = services.get_screening(db, user, args["screening_id"])
        return _screening(s), f"{len(s['eyes'])} eye(s), {s['status']}", s["id"]
    if name == "patient_history":
        page = services.patient_history(db, user, args["patient_id"])
        return [_screening(s) for s in page["items"]], f"{page['total']} screening(s)", None
    if name == "search_screenings":
        page = services.search_screenings(db, user, {**args, "page_size": 25})
        return {"total": page["total"], "items": [_brief(s) for s in page["items"]]}, f"{page['total']} match(es)", None
    if name == "review_queue":
        page = services.review_queue(db, user)
        return {"total": page["total"], "items": [_brief(s) for s in page["items"]]}, f"{page['total']} awaiting review", None
    if name == "followups":
        items = services.followups(db, user, args.get("status"))
        return items, f"{len(items)} record(s)", None
    if name == "workflow_steps":
        run_ = services.agent_run(db, user, args["screening_id"])
        steps = [{k: s.get(k) for k in ("node", "status", "output_summary", "model_version", "rule_version", "error_code", "started_at")}
                 for s in run_["steps"] if not str(s.get("node", "")).startswith("copilot:")]
        return steps, f"{len(steps)} step(s)", args["screening_id"]
    if name == "model_info":
        info = services.model_info(db, user)
        keep = ("ready", "version", "supported_grades", "grade_definitions", "thresholds", "calibration_status", "metrics",
                "limitations", "explanation_method", "trained_on")
        return {k: info.get(k) for k in keep}, info.get("version") or "not loaded", None
    if name == "glossary":
        return {"topic": args["topic"], "text": GLOSSARY[args["topic"]], "source": "approved glossary"}, args["topic"], None
    raise ValueError(f"unknown tool {name}")


def audit(db, user, screening_id: str | None, name: str, status: str, summary: str, started: float, error: str | None = None):
    """Screening-scoped Copilot tool calls go into the agent audit table (it requires a screening id)."""
    if not screening_id or db.get(Screening, screening_id) is None:
        return  # lookups of non-existent screenings have nothing to attach to; the API log still records the request
    try:
        db.add(AgentAction(run_id=f"copilot:{user.id}", screening_id=screening_id, actor_user_id=user.id,
                           node=f"copilot:{name}", status=status, input_ref=screening_id,
                           output_summary={"summary": summary[:200]}, error_code=error,
                           duration_ms=int((time.monotonic() - started) * 1000)))
        db.commit()
    except Exception:  # auditing must never break the answer; the failure itself is logged by the caller
        db.rollback()
        raise


def to_content(result: Any) -> str:
    return json.dumps(result, default=str, ensure_ascii=False)


def safe_run(name: str, args: dict, db, user) -> tuple[str, str, bool, str | None]:
    """Returns (content_for_model, ui_summary, ok, screening_id). Authorisation/not-found errors become tool errors."""
    try:
        result, summary, sid = run(name, args, db, user)
        return to_content(result), summary, True, sid
    except APIError as e:
        return f"Error: {e.message}", e.message, False, args.get("screening_id")
    except (KeyError, ValueError, TypeError):
        return "Error: invalid tool input", "invalid input", False, None
