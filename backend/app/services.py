"""Authorized read services shared by HTTP routes and the read-only Copilot."""
from sqlalchemy import select
from .errors import APIError
from .models import AgentAction, FollowUp, Patient, Screening, User
from .processing import load_inference
from .records import screening_record, timestamp


def active_user(db, user):
    existing = db.get(User, user.id) if user is not None else None
    if not existing or not existing.active or existing.role not in ("screener", "reviewer", "admin"):
        raise APIError(401, "authentication_required", "Sign in to continue")
    return existing


def screening_row(db, user, id):
    active_user(db, user)
    row = db.get(Screening, id)
    if not row:
        raise APIError(404, "screening_not_found", "Screening was not found")
    return row


def get_screening(db, user, id):
    return screening_record(db, screening_row(db, user, id))


def search_screenings(db, user, filters=None):
    active_user(db, user)
    filters = filters or {}
    page = int(filters.get("page", 1))
    size = int(filters.get("page_size", 20))
    if page < 1 or not 1 <= size <= 100:
        raise APIError(422, "invalid_pagination", "Invalid page or page size")
    query = select(Screening).order_by(Screening.created_at.desc(), Screening.id)
    for key in ("status", "review_status", "patient_id"):
        if filters.get(key):
            query = query.where(getattr(Screening, key) == filters[key])
    if filters.get("q"):
        query = query.join(Patient).where(Patient.reference.contains(filters["q"], autoescape=True))
    # shortcut: loads matching records before JSON filtering; use indexed SQL aggregation when clinic history grows.
    rows = [screening_record(db, row) for row in db.scalars(query)]
    if filters.get("grade"):
        rows = [r for r in rows if any(e["analysis"] and e["analysis"].get("grade") == filters["grade"] for e in r["eyes"])]
    if filters.get("referral"):
        rows = [r for r in rows if r["referral"] and r["referral"]["category"] == filters["referral"]]
    return {"items": rows[(page - 1) * size:page * size], "total": len(rows), "page": page, "page_size": size}


def patient_history(db, user, patient_id):
    active_user(db, user)
    if not db.get(Patient, patient_id):
        raise APIError(404, "patient_not_found", "Patient was not found")
    return search_screenings(db, user, {"patient_id": patient_id, "page_size": 100})


def review_queue(db, user):
    if active_user(db, user).role not in ("reviewer", "admin"):
        raise APIError(403, "reviewer_required", "A reviewer account is required")
    return search_screenings(db, user, {"review_status": "pending", "page_size": 100})


def followups(db, user, status=None):
    active_user(db, user)
    query = select(FollowUp).order_by(FollowUp.updated_at.desc()).limit(100)
    if status:
        query = query.where(FollowUp.status == status)
    return [{"screening_id": f.screening_id, "review_revision": f.review_revision,
             "status": f.status, "updated_at": timestamp(f.updated_at)} for f in db.scalars(query)]


def agent_run(db, user, screening_id):
    screening_row(db, user, screening_id)
    steps = db.scalars(select(AgentAction).where(AgentAction.screening_id == screening_id)
                       .order_by(AgentAction.started_at, AgentAction.id))
    fields = ("id", "run_id", "screening_id", "actor_user_id", "node", "status", "input_ref", "output_summary",
              "model_version", "preprocess_version", "rule_version", "error_code", "duration_ms")
    return {"screening_id": screening_id, "steps": [{**{key: getattr(s, key) for key in fields},
                                                   "started_at": timestamp(s.started_at)} for s in steps]}


def model_info(db, user):
    active_user(db, user)
    try:
        return load_inference().model_info()
    except (ImportError, OSError):
        raise APIError(503, "model_unavailable", "The screening model is not ready") from None


def list_patients(db, user, q=None, page=1, page_size=20):
    from sqlalchemy import func
    active_user(db, user)
    if page < 1 or not 1 <= page_size <= 100:
        raise APIError(422, "invalid_pagination", "Invalid page or page size")
    counts = (select(Screening.patient_id, func.count().label("screenings"), func.max(Screening.created_at).label("last_screened_at"))
              .where(Screening.patient_id.is_not(None)).group_by(Screening.patient_id).subquery())
    latest_status = (select(Screening.status).where(Screening.patient_id == Patient.id)
                     .order_by(Screening.created_at.desc(), Screening.id.desc()).limit(1).correlate(Patient).scalar_subquery())
    query = (select(Patient.id, Patient.reference, counts.c.screenings, counts.c.last_screened_at, latest_status.label("last_status"))
             .join(counts, counts.c.patient_id == Patient.id))
    if q:
        query = query.where(Patient.reference.contains(q, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(counts.c.last_screened_at.desc(), Patient.id)
                      .offset((page - 1) * page_size).limit(page_size)).mappings()
    return {"items": [{**row, "last_screened_at": timestamp(row["last_screened_at"])} for row in rows],
            "total": total, "page": page, "page_size": page_size}
