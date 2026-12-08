"""Validate model output at the ML/backend trust boundary."""
import math

DISEASE_FIELDS = ("referable_dr", "referable_prob", "grade", "grade_probs", "dme", "dme_prob", "uncertainty")


def probability(value):
    return type(value) in (float, int) and math.isfinite(value) and 0 <= value <= 1


def validate_analysis(data: dict, supported_grades: list[str]):
    if not isinstance(data, dict) or not isinstance(data.get("model_version"), str) or not data["model_version"]:
        raise ValueError("Model output must identify its artifact")
    quality = data.get("quality")
    if not isinstance(quality, dict) or type(quality.get("gradable")) is not bool:
        raise ValueError("Model output requires explicit gradability")
    if quality.get("score") is not None and not probability(quality["score"]):
        raise ValueError("Invalid quality score")
    if type(data.get("needs_review")) is not bool:
        raise ValueError("Model output requires explicit review status")
    if not quality["gradable"]:
        if any(data.get(field) is not None for field in DISEASE_FIELDS):
            raise ValueError("Ungradable images cannot have disease predictions")
        if not data["needs_review"]:
            raise ValueError("Ungradable images require review")
    for field in ("referable_prob", "dme_prob", "referable_threshold", "dme_threshold"):
        if data.get(field) is not None and not probability(data[field]):
            raise ValueError("Invalid probability")
    for field in ("referable_dr", "dme"):
        if data.get(field) is not None and type(data[field]) is not bool:
            raise ValueError("Invalid binary prediction")
    if data.get("uncertainty") not in (None, "low", "moderate", "high"):
        raise ValueError("Invalid uncertainty")
    grade = data.get("grade")
    if grade is not None and grade not in supported_grades:
        raise ValueError("Unsupported grade")
    probs = data.get("grade_probs")
    if probs is not None:
        if not isinstance(probs, dict) or set(probs) != set(supported_grades):
            raise ValueError("Grade probabilities must match supported grades")
        if not all(probability(p) for p in probs.values()) or not math.isclose(sum(probs.values()), 1, abs_tol=1e-4):
            raise ValueError("Invalid grade probability distribution")
    if data.get("uncertainty") == "high" and not data["needs_review"]:
        raise ValueError("High uncertainty requires review")
    return data


def aggregate_status(statuses: list[str]) -> str:
    if not statuses:
        raise ValueError("A screening must contain images")
    if any(s not in ("queued", "processing", "completed", "failed") for s in statuses):
        raise ValueError("Invalid image status")
    if "processing" in statuses:
        return "processing"
    if "queued" in statuses:
        return "queued"
    if all(s == "completed" for s in statuses):
        return "completed"
    if all(s == "failed" for s in statuses):
        return "failed"
    return "partially_failed"
