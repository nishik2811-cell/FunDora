from datetime import timezone
from sqlalchemy import select
from .models import Patient, Prediction, RetinalImage, Review


def timestamp(value):
    return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def review_record(review):
    return {"id": review.id, "screening_id": review.screening_id, "revision": review.revision,
            "reviewer_id": review.reviewer_id, "created_at": timestamp(review.created_at),
            "eye_results": review.eye_results, "referral_status": review.referral_status, "comment": review.comment}


def screening_record(db, screening):
    eyes = []
    images = db.scalars(select(RetinalImage).where(RetinalImage.screening_id == screening.id).order_by(RetinalImage.id))
    for image in images:
        prediction = db.get(Prediction, image.id)
        eyes.append({"image_id": image.id, "eye": image.eye, "status": image.status,
                     "analysis": prediction.analysis if prediction else None,
                     "original_url": f"/api/images/{image.id}/original",
                     "cam_url": f"/api/images/{image.id}/cam" if image.has_cam else None, "error": image.error})
    patient = db.get(Patient, screening.patient_id) if screening.patient_id else None
    reviews = db.scalars(select(Review).where(Review.screening_id == screening.id).order_by(Review.revision))
    return {"id": screening.id, "patient_id": screening.patient_id, "patient_ref": patient.reference if patient else None,
            "created_at": timestamp(screening.created_at), "status": screening.status, "revision": screening.revision,
            "eyes": eyes, "referral": screening.referral, "review_status": screening.review_status,
            "reviews": [review_record(review) for review in reviews]}
