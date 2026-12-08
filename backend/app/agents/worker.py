import logging
import threading
from sqlalchemy import select
from ..models import AuditEvent, RetinalImage, Screening

logger = logging.getLogger(__name__)


class Worker:
    def __init__(self, orchestrator, sessions, wakeup):
        self.orchestrator = orchestrator
        self.sessions = sessions
        self.wakeup = wakeup
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="screening-worker", daemon=True)

    def run(self):
        while not self.stop.is_set():
            with self.sessions() as db:
                ids = list(db.scalars(select(Screening.id).where(Screening.workflow_status.in_(("queued", "running")))
                                      .order_by(Screening.created_at).limit(50)))
            for screening_id in ids:
                if self.stop.is_set():
                    break
                try:
                    self.orchestrator.run(screening_id)
                except Exception as exc:
                    logger.error("Screening workflow failed (%s)", type(exc).__name__)
                    with self.sessions.begin() as db:
                        screening = db.get(Screening, screening_id)
                        screening.workflow_status = "failed"
                        # Preserve already completed predictions if a later workflow tool fails.
                        if screening.status in ("queued", "processing"):
                            screening.status = "failed"
                            for image in db.scalars(select(RetinalImage).where(RetinalImage.screening_id == screening_id,
                                                                             RetinalImage.status.in_(("queued", "processing")))):
                                image.status = "failed"
                                image.error = {"code": "workflow_failed", "message": "Screening workflow could not complete"}
                        db.add(AuditEvent(screening_id=screening_id, action="workflow_failed"))
                    self.orchestrator.audit(screening_id, "orchestrator", "failed", error_code="workflow_failed")
            self.wakeup.wait(1)
            self.wakeup.clear()

    def start(self):
        self.thread.start()

    def shutdown(self):
        self.stop.set()
        self.wakeup.set()
        self.thread.join()
        if not self.thread.is_alive():
            self.orchestrator.close()
