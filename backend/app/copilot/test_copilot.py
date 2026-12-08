"""Copilot tests with a scripted fake LLM client (no network, no API key).
Run: cd backend && PYTHONPATH=. .venv/bin/python -m pytest app/copilot -q
"""
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.copilot import routes
from app.main import create_app
from app.models import AgentAction, Base, Patient, Screening, User
from app.security import hash_password

ORIGIN = "http://testserver"


class FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for b in self.msg.content:
            if b.type == "text":
                yield NS(type="text", text=b.text)

    def get_final_message(self):
        return self.msg


class FakeClient:
    """Replays a script of assistant turns; records the requests it received."""
    def __init__(self, turns):
        self.turns, self.requests = list(turns), []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kw):
        self.requests.append(kw)
        return FakeStream(self.turns.pop(0))


def tool(id_, name, **inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


def text(t):
    return NS(type="text", text=t)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    a = create_app(Settings(database_url=f"sqlite:///{tmp_path / 't.db'}", storage_dir=tmp_path / "img", origin=ORIGIN), run_worker=False)
    Base.metadata.create_all(a.state.engine)
    with a.state.sessions.begin() as db:
        u = User(username="rev", name="Reviewer", role="reviewer", password_hash=hash_password("test-only-password"))
        db.add(u)
        db.flush()
        p = Patient(owner_id=u.id, reference="KNP-1")
        db.add(p)
        db.flush()
        db.add(Screening(id="s1", owner_id=u.id, patient_id=p.id, consent_recorded=True, status="completed", revision=0,
                         review_status="pending", referral_status="none"))
    return a


def signed_in(app):
    c = TestClient(app)
    assert c.post("/api/auth/login", headers={"Origin": ORIGIN}, json={"username": "rev", "password": "test-only-password"}).status_code == 200
    return c


def events(resp):
    import json
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def test_status_reports_disabled_without_key(app, monkeypatch):
    monkeypatch.setenv("DR_COPILOT_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    c = signed_in(app)
    s = c.get("/api/copilot/status").json()
    assert s["enabled"] is False and "ANTHROPIC_API_KEY" in s["reason"]
    r = c.post("/api/copilot/messages", headers={"Origin": ORIGIN, "X-CSRF-Token": c.cookies["dr_csrf"]}, json={"message": "hi"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "copilot_disabled"


def test_requires_auth_and_csrf(app):
    assert TestClient(app).get("/api/copilot/status").status_code == 401
    c = signed_in(app)
    assert c.post("/api/copilot/messages", headers={"Origin": ORIGIN}, json={"message": "hi"}).status_code == 403


def test_tool_loop_reads_real_records_audits_and_drafts(app, monkeypatch):
    fake = FakeClient([
        NS(stop_reason="tool_use", content=[text("Looking it up. "), tool("t1", "get_screening", screening_id="s1"),
                                             tool("t2", "get_screening", screening_id="nope")]),
        NS(stop_reason="tool_use", content=[tool("t3", "propose_draft", title="Summary", text="Recorded: pending review.")]),
        NS(stop_reason="end_turn", content=[text("Recorded: this screening is awaiting review.")]),
    ])
    monkeypatch.setattr(routes, "_client", lambda: fake)
    c = signed_in(app)
    r = c.post("/api/copilot/messages", headers={"Origin": ORIGIN, "X-CSRF-Token": c.cookies["dr_csrf"]},
               json={"message": "Why was this flagged?", "screening_id": "s1"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = events(r)
    kinds = [e["type"] for e in ev]
    assert kinds[0] == "conversation" and kinds[-1] == "done"
    results = [e for e in ev if e["type"] == "tool_result"]
    assert results[0]["ok"] is True and results[1]["ok"] is False  # unknown screening -> tool error, not invented data
    assert any(e["type"] == "draft" and e["title"] == "Summary" for e in ev)
    # The model saw the real record (patient reference from the DB) and the error for the bad id.
    tool_msg = fake.requests[1]["messages"][2]["content"]  # [user, assistant(tool_use), user(tool_results), ...]
    assert "KNP-1" in tool_msg[0]["content"] and tool_msg[1]["is_error"] is True
    # Screening context reached the model; system prompt and read-only tools only.
    first_user = fake.requests[0]["messages"][0]["content"]
    assert "s1" in first_user[0]["text"]
    names = {t["name"] for t in fake.requests[0]["tools"]}
    assert names >= {"get_screening", "review_queue", "propose_draft"}
    assert not any(n.startswith(("update", "set", "create", "delete", "submit")) for n in names)
    with app.state.sessions() as db:
        acts = db.scalars(select(AgentAction).where(AgentAction.node == "copilot:get_screening")).all()
        assert len(acts) == 1 and acts[0].status == "succeeded" and acts[0].actor_user_id  # bad id: not auditable (FK)


def test_conversation_continues_and_round_limit(app, monkeypatch):
    loop = [NS(stop_reason="tool_use", content=[tool(f"t{i}", "model_info")]) for i in range(routes.MAX_TOOL_ROUNDS)]
    fake = FakeClient(loop)
    monkeypatch.setattr(routes, "_client", lambda: fake)
    c = signed_in(app)
    h = {"Origin": ORIGIN, "X-CSRF-Token": c.cookies["dr_csrf"]}
    ev = events(c.post("/api/copilot/messages", headers=h, json={"message": "loop"}))
    assert ev[-2]["type"] == "error" and "too many" in ev[-2]["message"]
    conv = ev[0]["conversation_id"]
    fake2 = FakeClient([NS(stop_reason="end_turn", content=[text("ok")])])
    monkeypatch.setattr(routes, "_client", lambda: fake2)
    events(c.post("/api/copilot/messages", headers=h, json={"message": "again", "conversation_id": conv}))
    assert len(fake2.requests[0]["messages"]) > 2  # history carried over


def test_screening_list_filters_by_review_status(app):
    # Regression: GET /api/screenings used to ignore review_status, so the review queue listed reviewed cases.
    with app.state.sessions.begin() as db:
        owner = db.scalar(select(User)).id
        db.add(Screening(id="s2", owner_id=owner, consent_recorded=True, status="completed", revision=1,
                         review_status="reviewed", referral_status="none"))
    c = signed_in(app)
    ids = lambda q: {s["id"] for s in c.get(f"/api/screenings{q}").json()["items"]}  # noqa: E731
    assert ids("?review_status=pending") == {"s1"}
    assert ids("?review_status=reviewed") == {"s2"}
    assert ids("") == {"s1", "s2"}
    assert c.get("/api/screenings?review_status=bogus").status_code == 422
