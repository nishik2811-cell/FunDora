from io import BytesIO
from types import SimpleNamespace
from PIL import Image
from pydantic import BaseModel
import pytest
from sqlalchemy import select
from app.agents.graph import ScreeningOrchestrator
from app.db import database
from app.errors import APIError
from app.images import store_image
from app.models import AgentAction, Base, FollowUp, Prediction, RetinalImage, Review, Screening, User
from app.reports import screening_pdf
from app.records import screening_record


class Payload(BaseModel):
    model_version: str = "test-only-artifact"
    gradable: bool = True
    score: float | None = .9
    issues: list[str] = []
    method: str = "test-only"
    measurements: dict = {}
    referable_dr: bool = False
    referable_prob: float = .1
    grade: str = "no_dr"
    grade_probs: dict = {"no_dr": .9, "moderate": .1}
    dme: bool = False
    dme_prob: float = .1
    uncertainty: str = "low"
    uncertainty_reasons: list[str] = []
    needs_review: bool = False


@pytest.fixture
def setup(tmp_path, monkeypatch):
    engine, sessions = database(f"sqlite:///{tmp_path / 'data.db'}")
    Base.metadata.create_all(engine)
    with sessions.begin() as db:
        user = User(id="reviewer", username="reviewer", name="Reviewer", password_hash="test-only", role="reviewer")
        db.add(user)
        db.flush()
        db.add(Screening(id="case", owner_id=user.id, consent_recorded=True))
        db.flush()
        db.add(RetinalImage(id="image", screening_id="case", eye="left", eye_slot="left"))
    original = BytesIO()
    Image.new("RGB", (32, 32), (180, 70, 40)).save(original, "PNG")
    storage = tmp_path / "images"
    store_image(storage, "image", original.getvalue())
    cam = BytesIO()
    Image.new("RGBA", (32, 32), (255, 0, 0, 80)).save(cam, "PNG")
    calls = []
    def quality(png):
        calls.append("quality")
        return Payload()
    def classify(png):
        calls.append("classify")
        return Payload()
    adapter = SimpleNamespace(model_info=lambda: {"ready": True, "version": "test-only-artifact",
                              "supported_grades": ["no_dr", "moderate"], "preprocessing_version": "test-transform",
                              "pipeline_version": "fixture-pipeline"},
                              assess_quality=quality, classify=classify,
                              explain=lambda png, target: SimpleNamespace(cam_png=cam.getvalue(), method="test-only", target=target, unavailable_reason=None))
    monkeypatch.setattr("app.agents.graph.load_inference", lambda: adapter)
    orchestrator = ScreeningOrchestrator(sessions, storage, tmp_path / "checkpoints.db")
    yield orchestrator, sessions, user, adapter, calls, storage
    orchestrator.close()
    engine.dispose()


def test_durable_pause_resume_immutable_prediction_and_report(setup):
    graph, sessions, user, adapter, calls, storage = setup
    result = graph.run("case")
    assert result["__interrupt__"]
    assert calls == ["quality", "classify"]
    with sessions() as db:
        row = db.get(Screening, "case")
        original = db.get(Prediction, "image").analysis.copy()
        assert row.status == "completed" and row.review_status == "pending"
        assert db.get(RetinalImage, "image").has_cam
        pdf = screening_pdf(screening_record(db, row), storage)
        assert pdf.startswith(b"%PDF-")
        assert db.scalar(select(AgentAction).where(AgentAction.status == "interrupted"))
    # A reconstructed graph reads the persisted interrupt without repeating inference.
    other = ScreeningOrchestrator(sessions, storage, storage.parent / "checkpoints.db")
    try:
        other.run("case")
        assert calls == ["quality", "classify"]
        with pytest.raises(APIError):
            other.resume("case", "invented-review", 1, user)
        with sessions.begin() as db:
            row = db.get(Screening, "case")
            row.revision = 1
            row.review_status = "reviewed"
            row.referral_status = "seen"
            db.add(Review(id="review", screening_id="case", revision=1, reviewer_id=user.id,
                          eye_results=[{"image_id": "image", "grade": "moderate", "comment": "test review"}],
                          referral_status="seen", comment="test"))
        resumed = other.resume("case", "review", 1, user)
        assert resumed["phase"] == "completed"
        with sessions() as db:
            assert db.get(Prediction, "image").analysis == original
            assert db.get(FollowUp, "case").status == "completed"
    finally:
        other.close()


def test_ungradable_skips_classification(setup):
    graph, sessions, user, adapter, calls, storage = setup
    adapter.assess_quality = lambda png: Payload(gradable=False)
    graph.run("case")
    assert "classify" not in calls
    with sessions() as db:
        prediction = db.get(Prediction, "image").analysis
        assert prediction["grade"] is None and prediction["referable_prob"] is None
        assert not prediction["quality"]["gradable"]
        assert prediction["pipeline_version"] == "fixture-pipeline"


def test_bounded_retry_failure_is_not_ungradable(setup):
    graph, sessions, user, adapter, calls, storage = setup
    def broken(png):
        calls.append("failure")
        raise RuntimeError("private exception must not leak")
    adapter.assess_quality = broken
    graph.run("case")
    assert calls.count("failure") == 2
    with sessions() as db:
        image = db.get(RetinalImage, "image")
        assert image.status == "failed"
        assert db.get(Prediction, "image") is None
        assert "private" not in str(image.error)
        steps = list(db.scalars(select(AgentAction).where(AgentAction.node == "quality")))
        assert [s.status for s in steps] == ["retried", "failed"]


def test_restart_after_inference_before_approval_checkpoint(setup):
    graph, sessions, user, adapter, calls, storage = setup
    # Stop after triage: clinical results are terminal but the report/approval nodes remain pending.
    config = graph.config("case")
    graph.graph.invoke({"screening_id": "case", "review_id": None}, config,
                       interrupt_before=["report"], durability="sync")
    with sessions.begin() as db:
        row = db.get(Screening, "case")
        assert row.status == "completed"
        row.workflow_status = "running"
    other = ScreeningOrchestrator(sessions, storage, storage.parent / "checkpoints.db")
    try:
        other.run("case")
        assert calls == ["quality", "classify"]
        with sessions() as db:
            assert db.get(Screening, "case").workflow_status == "awaiting_review"
        snapshot = other.graph.get_state(config)
        assert any(task.interrupts for task in snapshot.tasks)
    finally:
        other.close()


def test_review_rejects_blank_grades_and_stale_revision(setup):
    from app.schemas import ReviewInput
    from app.screenings import review as record_review
    graph, sessions, user, adapter, calls, storage = setup
    graph.run("case")
    with sessions() as db:
        empty = ReviewInput(expected_revision=0, eye_results=[{"image_id": "image", "grade": None}],
                            referral_status="none", comment="")
        with pytest.raises(APIError) as error:
            record_review("case", empty, None, user, db)
        assert error.value.code == "invalid_grade"
        good = ReviewInput(expected_revision=0, eye_results=[{"image_id": "image", "grade": "no_dr"}],
                           referral_status="none", comment="Reviewed")
        result = record_review("case", good, None, user, db)
        assert result["revision"] == 1
        with pytest.raises(APIError) as error:
            record_review("case", good, None, user, db)
        assert error.value.code == "revision_conflict"
        assert len(list(db.scalars(select(Review)))) == 1


def test_screener_cannot_resume_committed_review(setup):
    graph, sessions, user, adapter, calls, storage = setup
    graph.run("case")
    with sessions.begin() as db:
        user = db.get(User, user.id)
        user.role = "screener"
    with pytest.raises(APIError) as error:
        graph.resume("case", "anything", 1, user)
    assert error.value.status == 403


def test_review_reasons_preserve_model_signals_and_missing_eye(setup):
    graph, sessions, user, adapter, calls, storage = setup
    adapter.classify = lambda png: Payload(referable_dr=True, referable_prob=.8, dme=True, dme_prob=.7,
                                           uncertainty="high", needs_review=True)
    graph.run("case")
    with sessions() as db:
        referral = db.get(Screening, "case").referral
        assert referral["category"] == "clinician_review"
        assert referral["requires_clinician_review"]
        assert {"one_or_both_eyes_unassessed", "model_flags_referable_dr", "model_flags_macular_edema", "model_uncertainty"}.issubset(referral["reason_codes"])
        assert referral["rule_version"] == "2"


def test_ensemble_metadata_and_audit_retain_exact_version(setup):
    from app.models import ModelVersion
    graph, sessions, user, adapter, calls, storage = setup
    info = adapter.model_info()
    info["members"] = [{"version": "test-only-member-a", "weights_sha256": "a" * 64},
                       {"version": "test-only-member-b", "weights_sha256": "b" * 64}]
    adapter.model_info = lambda: info
    graph.run("case")
    with sessions() as db:
        assert db.get(ModelVersion, info["version"]).metadata_json["members"] == info["members"]
        assert db.get(Prediction, "image").model_version == info["version"]
        for event in db.scalars(select(AgentAction).where(AgentAction.node.in_(("quality", "classify", "explain")))):
            assert event.model_version == info["version"]
            assert event.output_summary["pipeline_version"] == "fixture-pipeline"


def test_checkpoint_refuses_changed_pipeline_with_same_weights(setup):
    graph, _, _, adapter, _, _ = setup
    saved = adapter.model_info()
    adapter.model_info = lambda: {**saved, "pipeline_version": "new-pipeline"}
    with pytest.raises(ValueError, match="pipeline changed"):
        graph.adapter({"model": saved})
