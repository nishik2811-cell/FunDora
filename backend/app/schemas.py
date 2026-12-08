from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(StrictModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class EyeReview(StrictModel):
    image_id: str
    grade: str | None = None
    comment: str = Field(default="", max_length=4000)


class ReviewInput(StrictModel):
    expected_revision: int = Field(ge=0)
    eye_results: list[EyeReview] = Field(min_length=1, max_length=50)
    referral_status: Literal["none", "referred", "seen", "declined"]
    comment: str = Field(default="", max_length=4000)


class UserOut(BaseModel):
    id: str
    name: str
    role: Literal["screener", "reviewer", "admin"]


class AuthOut(BaseModel):
    user: UserOut


class EyeResult(BaseModel):
    image_id: str
    eye: Literal["left", "right", "unknown"]
    status: Literal["queued", "processing", "completed", "failed"]
    analysis: dict | None
    original_url: str
    cam_url: str | None
    error: dict | None


class ReviewOut(BaseModel):
    id: str
    screening_id: str
    revision: int
    reviewer_id: str
    created_at: str
    eye_results: list[EyeReview]
    referral_status: Literal["none", "referred", "seen", "declined"]
    comment: str


class ScreeningOut(BaseModel):
    id: str
    patient_id: str | None
    patient_ref: str | None
    created_at: str
    status: Literal["queued", "processing", "completed", "partially_failed", "failed"]
    revision: int
    eyes: list[EyeResult]
    referral: dict | None
    review_status: Literal["not_required", "pending", "reviewed"]
    reviews: list[ReviewOut]


class ScreeningPage(BaseModel):
    items: list[ScreeningOut]
    total: int
    page: int
    page_size: int


class ManifestItem(StrictModel):
    index: int = Field(ge=0, lt=50)
    patient_ref: str | None = Field(default=None, max_length=100)
    eye: Literal["left", "right", "unknown"] = "unknown"


class BatchItemOut(BaseModel):
    index: int
    screening_id: str
    status: str
    error: dict | None


class BatchOut(BaseModel):
    id: str
    status: str
    total: int
    completed: int
    failed: int
    items: list[BatchItemOut]


class ResumeInput(StrictModel):
    expected_revision: int = Field(ge=1)
    review_id: str


class PatientSummary(BaseModel):
    id: str
    reference: str
    screenings: int
    last_screened_at: str
    last_status: str


class PatientPage(BaseModel):
    items: list[PatientSummary]
    total: int
    page: int
    page_size: int
