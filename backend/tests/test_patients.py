from datetime import datetime, timezone, timedelta
import pytest
from app.db import database
from app.errors import APIError
from app.models import Base, Patient, Screening, User
from app.services import list_patients


def test_patient_search_pagination_counts_latest_and_disabled_access(tmp_path):
    engine, sessions = database(f"sqlite:///{tmp_path / 'patients.db'}")
    Base.metadata.create_all(engine)
    with sessions.begin() as db:
        user = User(id="u", username="u", name="Test", password_hash="unused", role="screener")
        db.add(user)
        db.flush()
        db.add_all([Patient(id="a", owner_id="u", reference="TEST%ONE"), Patient(id="b", owner_id="u", reference="TEST-TWO")])
        db.flush()
        for id, patient, day, status in (("s1", "a", 1, "failed"), ("s2", "a", 2, "completed"), ("s3", "b", 3, "queued")):
            db.add(Screening(id=id, owner_id="u", patient_id=patient, consent_recorded=True,
                             created_at=datetime(2026, 11, day, tzinfo=timezone.utc), status=status))
    with sessions() as db:
        page = list_patients(db, user, page_size=1)
        assert page["total"] == 2 and page["items"][0]["id"] == "b"
        patient = list_patients(db, user, page=2, page_size=1)["items"][0]
        assert patient["screenings"] == 2 and patient["last_status"] == "completed"
        assert patient["last_screened_at"].endswith("Z")
        assert list_patients(db, user, q="%")['total'] == 1  # literal %, not a SQL wildcard
        from app.screenings import analytics
        ist = timezone(timedelta(hours=5, minutes=30))
        window = analytics(datetime(2026, 11, 2, 5, 30, tzinfo=ist),
                           datetime(2026, 11, 3, 5, 30, tzinfo=ist), user, db)
        assert window["screenings"] == 1 and window["by_day"] == {"2026-11-02": 1}
        db.get(User, "u").active = False
        db.commit()
        with pytest.raises(APIError):
            list_patients(db, user)
    engine.dispose()
