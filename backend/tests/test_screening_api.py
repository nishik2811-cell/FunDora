from io import BytesIO
from types import SimpleNamespace
from PIL import Image
from sqlalchemy import select
from app.models import Prediction, Screening, User
from app.agents.graph import ScreeningOrchestrator
from test_auth_api import client, signin
from test_agents import Payload


def png():
    output = BytesIO()
    Image.new("RGB", (32, 32), (150, 60, 30)).save(output, "PNG")
    return output.getvalue()


def setup_adapter(monkeypatch):
    adapter = SimpleNamespace(
        model_info=lambda: {"ready": True, "version": "test-only-artifact", "supported_grades": ["no_dr", "moderate"],
                            "preprocessing_version": "test-transform"},
        sanitize_image=lambda data: data,
        assess_quality=lambda data: Payload(), classify=lambda data: Payload(),
        explain=lambda data, target: SimpleNamespace(cam_png=None, method="test-only", target=target, unavailable_reason="test fixture"),
    )
    monkeypatch.setattr("app.screenings.load_inference", lambda: adapter)
    monkeypatch.setattr("app.agents.graph.load_inference", lambda: adapter)
    return adapter


def headers(client):
    return {"Origin": "http://testserver", "X-CSRF-Token": client.cookies["dr_csrf"]}


def test_upload_review_report_history_and_authorization(client, monkeypatch, tmp_path):
    setup_adapter(monkeypatch)
    signin(client)
    response = client.post("/api/screenings", headers=headers(client), data={"consent_recorded": "true", "patient_ref": "TEST-ONLY"},
                           files={"left": ("retina.png", png(), "image/png")})
    assert response.status_code == 202
    record = response.json()
    assert record["status"] == "queued"
    sid, image_id = record["id"], record["eyes"][0]["image_id"]
    patients = client.get("/api/patients?q=TEST-ONLY&page_size=1")
    assert patients.status_code == 200
    assert patients.json()["total"] == 1
    patient = patients.json()["items"][0]
    assert patient["id"] == record["patient_id"]
    assert patient["reference"] == "TEST-ONLY" and patient["screenings"] == 1
    assert patient["last_status"] == "queued"
    assert client.get("/api/patients?page=0").status_code == 422
    assert client.get("/api/patients?page_size=101").status_code == 422
    assert client.get(f"/api/screenings/{sid}/report.pdf").status_code == 409
    graph = ScreeningOrchestrator(client.app.state.sessions, client.app.state.settings.storage_dir, tmp_path / "checkpoints.db")
    client.app.state.orchestrator = graph
    try:
        graph.run(sid)
        review = {"expected_revision": 0, "eye_results": [{"image_id": image_id, "grade": "moderate", "comment": "test-only correction"}],
                  "referral_status": "referred", "comment": "test-only review"}
        assert client.post(f"/api/screenings/{sid}/reviews", headers=headers(client), json=review).status_code == 403
        with client.app.state.sessions.begin() as db:
            db.scalar(select(User)).role = "reviewer"
        response = client.post(f"/api/screenings/{sid}/reviews", headers=headers(client), json=review)
        assert response.status_code == 200
        assert client.post(f"/api/screenings/{sid}/reviews", headers=headers(client), json=review).status_code == 409
        response = client.post(f"/api/screenings/{sid}/workflow/resume", headers=headers(client),
                               json={"review_id": response.json()["id"], "expected_revision": 1})
        assert response.status_code == 200 and not response.json()["awaiting_review"]
        assert client.get(f"/api/patients/{record['patient_id']}/screenings").json()["total"] == 1
        assert client.get("/api/screenings?review_status=pending").json()["total"] == 0
        assert client.get("/api/analytics").json()["by_grade"] == {"no_dr": 1}
        report = client.get(f"/api/screenings/{sid}/report.pdf")
        assert report.status_code == 200 and report.content.startswith(b"%PDF-")
        assert "no-store" in report.headers["cache-control"]
        with client.app.state.sessions() as db:
            assert db.get(Prediction, image_id).analysis["grade"] == "no_dr"
        client.cookies.clear()
        assert client.get("/api/patients").status_code == 401
        assert client.get(f"/api/images/{image_id}/original").status_code == 401
        assert client.get(f"/api/screenings/{sid}/report.pdf").status_code == 401
    finally:
        graph.close()


def test_bad_upload_unavailable_model_and_batch_partial_failure(client, monkeypatch):
    adapter = setup_adapter(monkeypatch)
    signin(client)
    data = {"consent_recorded": "true"}
    assert client.post("/api/screenings", headers=headers(client), data=data,
                       files={"left": ("bad.png", b"broken", "image/png")}).status_code == 422
    adapter.model_info = lambda: {"ready": False}
    response = client.post("/api/screenings", headers=headers(client), data=data,
                           files={"left": ("retina.png", png(), "image/png")})
    assert response.status_code == 503 and response.json()["error"]["code"] == "model_unavailable"
    with client.app.state.sessions() as db:
        assert list(db.scalars(select(Screening))) == []
    setup_adapter(monkeypatch)
    response = client.post("/api/screenings/batch", headers=headers(client),
                           data={"consent_recorded": "true", "manifest": '[{"index":0,"eye":"left"},{"index":1,"eye":"right"}]'},
                           files=[("files[]", ("good.png", png(), "image/png")), ("files[]", ("bad.png", b"broken", "image/png"))])
    assert response.status_code == 202
    batch = response.json()
    assert batch["total"] == 2 and batch["failed"] == 1 and batch["completed"] == 0
    assert batch["items"][1]["error"]["code"] == "invalid_image"
    assert client.get(f"/api/batches/{batch['id']}/results.csv").status_code == 200
