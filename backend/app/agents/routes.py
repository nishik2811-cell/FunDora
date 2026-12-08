from fastapi import APIRouter, Depends, Request
from ..auth import current_user, db_session, reviewer
from ..errors import APIError
from ..schemas import ResumeInput
from .. import services

router = APIRouter(prefix="/api", tags=["workflow"])


@router.get("/screenings/{id}/agent-run")
def agent_run(id: str, request: Request, user=Depends(current_user), db=Depends(db_session)):
    payload = services.agent_run(db, user, id)
    orchestrator = getattr(request.app.state, "orchestrator", None)
    if orchestrator:
        with orchestrator.lock:
            snapshot = orchestrator.graph.get_state(orchestrator.config(id))
        payload["phase"] = snapshot.values.get("phase", "queued") if snapshot.values else "queued"
        payload["awaiting_review"] = any(task.interrupts for task in snapshot.tasks)
    return payload


@router.post("/screenings/{id}/workflow/resume")
def resume(id: str, data: ResumeInput, request: Request, user=Depends(reviewer), db=Depends(db_session)):
    services.screening_row(db, user, id)
    orchestrator = getattr(request.app.state, "orchestrator", None)
    if not orchestrator:
        raise APIError(503, "workflow_unavailable", "Workflow processing is unavailable")
    orchestrator.resume(id, data.review_id, data.expected_revision, user)
    return agent_run(id, request, user, db)


@router.get("/followups")
def followups(status: str | None = None, user=Depends(current_user), db=Depends(db_session)):
    return {"items": services.followups(db, user, status)}
