from collections import Counter
from datetime import datetime, timezone
from io import StringIO
from typing import Literal
import csv
import json
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import ValidationError
from sqlalchemy import select, update
from .auth import current_user, db_session, reviewer
from .errors import APIError
from .images import InvalidImage, normalize_image, store_image
from .models import AuditEvent, BatchItem, BatchJob, FollowUp, Patient, RetinalImage, Review, Screening, uid, utcnow
from .processing import load_inference
from .records import review_record, screening_record
from .reports import screening_pdf
from .schemas import PatientPage, BatchOut, ManifestItem, ReviewInput, ReviewOut, ScreeningOut, ScreeningPage
from . import services

router = APIRouter(prefix="/api", tags=["screenings"])


def ready_inference():
    try:
        inference = load_inference()
        if not inference.model_info().get("ready"):
            raise APIError(503, "model_unavailable", "The screening model is not ready")
        return inference
    except (ImportError, OSError):
        raise APIError(503, "model_unavailable", "The screening model is not ready") from None


async def prepare_upload(file, settings, inference):
    try:
        raw = await file.read(settings.max_image_bytes + 1)
        normalized = normalize_image(raw, max_bytes=settings.max_image_bytes, max_pixels=settings.max_image_pixels)
        clean = inference.sanitize_image(normalized)
        # Validate the adapter's output as strictly as the uploaded image.
        return normalize_image(clean, max_bytes=settings.max_image_pixels * 4, max_pixels=settings.max_image_pixels)
    except InvalidImage as exc:
        raise APIError(422, "invalid_image", str(exc)) from None
    finally:
        await file.close()


def create_record(db, user, patient_ref, eye_data, storage_dir, created_paths):
    patient = None
    if patient_ref:
        patient = db.scalar(select(Patient).where(Patient.reference == patient_ref, Patient.owner_id == user.id))
        if not patient:
            patient = Patient(owner_id=user.id, reference=patient_ref)
            db.add(patient)
            db.flush()
    row = Screening(id=uid(), owner_id=user.id, patient_id=patient.id if patient else None,
                    consent_recorded=True, status="queued", revision=0, review_status="pending", referral_status="none")
    db.add(row)
    db.flush()
    for eye, data, error in eye_data:
        image = RetinalImage(id=uid(), screening_id=row.id, eye=eye, eye_slot=eye if eye != "unknown" else None,
                             status="failed" if error else "queued", error=error, has_cam=False)
        if data is not None:
            created_paths.append(store_image(storage_dir, image.id, data))
        db.add(image)
    if all(item[2] is not None for item in eye_data):
        row.status = "failed"
    db.add(AuditEvent(actor_id=user.id, screening_id=row.id, action="screening_created"))
    db.flush()
    return row


@router.post("/screenings", response_model=ScreeningOut, status_code=202)
async def submit(request: Request, consent_recorded: bool = Form(...), patient_ref: str | None = Form(None, max_length=100),
                 left: UploadFile | None = File(None), right: UploadFile | None = File(None),
                 user=Depends(current_user), db=Depends(db_session)):
    if not consent_recorded:
        raise APIError(422, "consent_required", "Consent to store the screening is required")
    uploads = [(eye, upload) for eye, upload in (("left", left), ("right", right)) if upload]
    if not uploads:
        raise APIError(422, "image_required", "Upload at least one eye image")
    inference = ready_inference()
    data = [(eye, await prepare_upload(upload, request.app.state.settings, inference), None) for eye, upload in uploads]
    paths = []
    try:
        row = create_record(db, user, patient_ref, data, request.app.state.settings.storage_dir, paths)
        payload = screening_record(db, row)
        db.commit()
    except Exception:
        db.rollback()
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    request.app.state.worker_wakeup.set()
    return payload


def batch_payload(db, batch):
    items = []
    for item in db.scalars(select(BatchItem).where(BatchItem.batch_id == batch.id).order_by(BatchItem.index)):
        row = db.get(Screening, item.screening_id)
        image = db.scalar(select(RetinalImage).where(RetinalImage.screening_id == row.id))
        items.append({"index": item.index, "screening_id": row.id, "status": row.status, "error": image.error})
    statuses = [item["status"] for item in items]
    completed, failed = statuses.count("completed"), statuses.count("failed")
    if any(s in ("queued", "processing") for s in statuses):
        status = "processing" if any(s != "queued" for s in statuses) else "queued"
    else:
        status = "completed" if completed == len(items) else "failed" if failed == len(items) else "partially_failed"
    return {"id": batch.id, "status": status, "total": len(items), "completed": completed, "failed": failed, "items": items}


@router.post("/screenings/batch", response_model=BatchOut, status_code=202)
async def batch_submit(request: Request, manifest: str = Form(..., max_length=20000), consent_recorded: bool = Form(...),
                       files: list[UploadFile] = File(..., alias="files[]"), user=Depends(current_user), db=Depends(db_session)):
    if not consent_recorded:
        raise APIError(422, "consent_required", "Consent to store the screening is required")
    if not 1 <= len(files) <= 50:
        raise APIError(422, "batch_size", "Upload between 1 and 50 images")
    try:
        parsed = json.loads(manifest)
        if not isinstance(parsed, list):
            raise ValueError()
        entries = [ManifestItem.model_validate(entry) for entry in parsed]
        if len(entries) != len(files) or sorted(e.index for e in entries) != list(range(len(files))):
            raise ValueError()
    except (ValueError, TypeError, ValidationError):
        raise APIError(422, "invalid_manifest", "Manifest must map every file index exactly once") from None
    inference = ready_inference()
    paths = []
    try:
        batch = BatchJob(owner_id=user.id)
        db.add(batch)
        db.flush()
        for entry in sorted(entries, key=lambda e: e.index):
            try:
                data = await prepare_upload(files[entry.index], request.app.state.settings, inference)
                error = None
            except APIError as exc:
                data, error = None, {"code": exc.code, "message": exc.message}
            row = create_record(db, user, entry.patient_ref, [(entry.eye, data, error)], request.app.state.settings.storage_dir, paths)
            db.add(BatchItem(batch_id=batch.id, index=entry.index, screening_id=row.id))
        db.flush()
        payload = batch_payload(db, batch)
        db.commit()
    except Exception:
        db.rollback()
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    request.app.state.worker_wakeup.set()
    return payload


@router.get("/screenings", response_model=ScreeningPage)
def screenings(status: str | None = None, grade: str | None = None, referral: str | None = None,
               review_status: Literal["not_required", "pending", "reviewed"] | None = None,
               q: str | None = Query(None, max_length=100), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               user=Depends(current_user), db=Depends(db_session)):
    return services.search_screenings(db, user, dict(status=status, grade=grade, referral=referral, review_status=review_status,
                                                     q=q, page=page, page_size=page_size))


@router.get("/screenings/{id}", response_model=ScreeningOut)
def screening(id: str, user=Depends(current_user), db=Depends(db_session)):
    return services.get_screening(db, user, id)


@router.get("/patients", response_model=PatientPage)
def patients(q: str | None = Query(None, max_length=100), page: int = Query(1, ge=1),
             page_size: int = Query(20, ge=1, le=100), user=Depends(current_user), db=Depends(db_session)):
    return services.list_patients(db, user, q, page, page_size)


@router.get("/patients/{id}/screenings", response_model=ScreeningPage)
def history(id: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), user=Depends(current_user), db=Depends(db_session)):
    if not db.get(Patient, id):
        raise APIError(404, "patient_not_found", "Patient was not found")
    return services.search_screenings(db, user, {"patient_id": id, "page": page, "page_size": page_size})


@router.get("/images/{id}/{kind}")
def image(id: str, kind: str, request: Request, user=Depends(current_user), db=Depends(db_session)):
    if kind not in ("original", "cam"):
        raise APIError(404, "image_not_found", "Image was not found")
    row = db.get(RetinalImage, id)
    if not row:
        raise APIError(404, "image_not_found", "Image was not found")
    services.screening_row(db, user, row.screening_id)
    if kind == "cam" and not row.has_cam:
        raise APIError(404, "cam_unavailable", "An attention map is not available")
    path = request.app.state.settings.storage_dir / f"{row.id}-{kind}.png"
    if not path.is_file():
        raise APIError(404, "image_unavailable", "Image is unavailable")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.post("/screenings/{id}/reviews", response_model=ReviewOut)
def review(id: str, data: ReviewInput, request: Request, user=Depends(reviewer), db=Depends(db_session)):
    row = services.screening_row(db, user, id)
    if row.status not in ("completed", "partially_failed", "failed"):
        raise APIError(409, "processing_incomplete", "Wait until processing finishes")
    images = set(db.scalars(select(RetinalImage.id).where(RetinalImage.screening_id == id)))
    supplied = [e.image_id for e in data.eye_results]
    if len(supplied) != len(set(supplied)) or set(supplied) != images:
        raise APIError(422, "invalid_review_images", "Review every image in this screening exactly once")
    # A clinician may record original five-stage grades even if the model supports fewer.
    allowed_grades = {"no_dr", "mild", "moderate", "severe", "pdr", "severe_pdr", "ungradable"}
    if any(e.grade not in allowed_grades for e in data.eye_results):
        raise APIError(422, "invalid_grade", "Record a grade or ungradable for every reviewed image")
    changed = db.execute(update(Screening).where(Screening.id == id, Screening.revision == data.expected_revision)
                         .values(revision=data.expected_revision + 1, review_status="reviewed", referral_status=data.referral_status))
    if not changed.rowcount:
        db.rollback()
        raise APIError(409, "revision_conflict", "This screening changed; refresh before reviewing")
    result = Review(screening_id=id, revision=data.expected_revision + 1, reviewer_id=user.id,
                    eye_results=[e.model_dump() for e in data.eye_results], referral_status=data.referral_status, comment=data.comment)
    db.add(result)
    db.add(AuditEvent(actor_id=user.id, screening_id=id, action="review_recorded"))
    followup = db.get(FollowUp, id)
    if followup:
        followup.review_revision = data.expected_revision + 1
        followup.status = "completed" if data.referral_status in ("seen", "declined") else "pending"
        followup.updated_at = utcnow()
    db.commit()
    return review_record(result)


@router.get("/screenings/{id}/report.pdf")
def report(id: str, request: Request, user=Depends(current_user), db=Depends(db_session)):
    record = services.get_screening(db, user, id)
    if record["status"] not in ("completed", "partially_failed", "failed"):
        raise APIError(409, "processing_incomplete", "Wait until processing finishes")
    pdf = screening_pdf(record, request.app.state.settings.storage_dir)
    db.add(AuditEvent(actor_id=user.id, screening_id=id, action="report_downloaded"))
    db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="screening-{record["id"]}.pdf"'})


@router.get("/batches/{id}", response_model=BatchOut)
def batch(id: str, user=Depends(current_user), db=Depends(db_session)):
    services.active_user(db, user)
    row = db.get(BatchJob, id)
    if not row:
        raise APIError(404, "batch_not_found", "Batch was not found")
    return batch_payload(db, row)


@router.get("/batches/{id}/results.csv")
def batch_csv(id: str, user=Depends(current_user), db=Depends(db_session)):
    payload = batch(id, user, db)
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(["index", "screening_id", "eye", "status", "grade", "review_status"])
    for item in payload["items"]:
        record = services.get_screening(db, user, item["screening_id"])
        for eye in record["eyes"]:
            values = [item["index"], record["id"], eye["eye"], eye["status"], (eye["analysis"] or {}).get("grade") or "", record["review_status"]]
            writer.writerow(["'" + str(v) if str(v).lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else v for v in values])
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="batch-results.csv"'})


@router.get("/analytics")
def analytics(from_: datetime | None = Query(None, alias="from"), to: datetime | None = None,
              user=Depends(current_user), db=Depends(db_session)):
    services.active_user(db, user)
    if any(d and d.tzinfo is None for d in (from_, to)) or (from_ and to and from_ >= to):
        raise APIError(422, "invalid_date_window", "Use UTC-aware dates and an increasing date window")
    query = select(Screening)
    if from_:
        query = query.where(Screening.created_at >= from_.astimezone(timezone.utc))
    if to:
        query = query.where(Screening.created_at < to.astimezone(timezone.utc))
    rows = [screening_record(db, row) for row in db.scalars(query)]
    eyes = [eye for row in rows for eye in row["eyes"]]
    return {"screenings": len(rows), "images": len(eyes),
            "ungradable_images": sum(bool(e["analysis"] and not e["analysis"]["quality"]["gradable"]) for e in eyes),
            "by_grade": dict(Counter(e["analysis"].get("grade") for e in eyes if e["analysis"] and e["analysis"].get("grade"))),
            "by_referral": dict(Counter(r["referral"]["category"] for r in rows if r["referral"])),
            "by_review": dict(Counter(r["review_status"] for r in rows)),
            "by_day": dict(sorted(Counter(r["created_at"][:10] for r in rows).items()))}
