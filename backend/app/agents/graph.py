from copy import deepcopy
from io import BytesIO
import sqlite3
import threading
import time
from typing import TypedDict
from PIL import Image
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select
from ..errors import APIError
from ..images import store_image
from ..models import AgentAction, FollowUp, ModelVersion, Prediction, RetinalImage, Review, Screening, User, utcnow
from ..processing import load_inference
from ..records import screening_record
from ..reports import screening_pdf
from ..results import DISEASE_FIELDS, aggregate_status, validate_analysis


class State(TypedDict, total=False):
    screening_id: str
    items: list[dict]
    model: dict
    requires_review: bool
    review_id: str | None
    phase: str


class ScreeningOrchestrator:
    """One local worker; checkpoints survive process restarts and clinician interrupts."""
    def __init__(self, sessions, storage_dir, checkpoint_path):
        self.sessions = sessions
        self.storage_dir = storage_dir
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.connection = sqlite3.connect(checkpoint_path, check_same_thread=False)
        self.lock = threading.RLock()
        saver = SqliteSaver(self.connection, serde=JsonPlusSerializer(pickle_fallback=False, allowed_msgpack_modules=[]))
        builder = StateGraph(State)
        for name in ("quality", "classify", "explain", "triage", "report", "approval", "followup"):
            builder.add_node(name, getattr(self, name))
        builder.add_edge(START, "quality")
        builder.add_conditional_edges("quality", lambda s: "classify" if any((i.get("quality") or {}).get("gradable") for i in s["items"]) else "triage")
        builder.add_edge("classify", "explain")
        builder.add_edge("explain", "triage")
        # A clearly labelled preliminary report is available while clinical approval is pending.
        builder.add_edge("triage", "report")
        builder.add_edge("report", "approval")
        builder.add_edge("approval", "followup")
        builder.add_edge("followup", END)
        self.graph = builder.compile(checkpointer=saver)

    def close(self):
        self.connection.close()

    def config(self, screening_id):
        return {"configurable": {"thread_id": screening_id}, "recursion_limit": 30}

    def run(self, screening_id):
        with self.lock:
            config = self.config(screening_id)
            snapshot = self.graph.get_state(config)
            if snapshot.values and (not snapshot.next or any(task.interrupts for task in snapshot.tasks)):
                result = snapshot.values
            else:
                with self.sessions.begin() as db:
                    db.get(Screening, screening_id).workflow_status = "running"
                result = self.graph.invoke(None if snapshot.values else {"screening_id": screening_id, "review_id": None},
                                           config, durability="sync")
            self.save_workflow_status(screening_id, result)
            return result

    def save_workflow_status(self, screening_id, result):
        with self.sessions.begin() as db:
            db.get(Screening, screening_id).workflow_status = (
                "completed" if result.get("phase") == "completed" else "awaiting_review")

    def resume(self, screening_id, review_id, expected_revision, user):
        with self.lock, self.sessions() as db:
            current = db.get(User, user.id)
            row = db.get(Screening, screening_id)
            review = db.get(Review, review_id)
            if not current or not current.active or current.role not in ("reviewer", "admin"):
                raise APIError(403, "reviewer_required", "A reviewer account is required")
            if not row or not review or review.screening_id != screening_id:
                raise APIError(404, "review_not_found", "Review was not found")
            if row.revision != expected_revision or review.revision != expected_revision:
                raise APIError(409, "revision_conflict", "Refresh the screening before approval")
            snapshot = self.graph.get_state(self.config(screening_id))
            if snapshot.values.get("phase") == "completed" and snapshot.values.get("review_id") == review_id:
                return snapshot.values
            if not any(task.interrupts for task in snapshot.tasks):
                raise APIError(409, "not_awaiting_review", "This workflow is not awaiting approval")
            actor_id = current.id
            db.rollback()
            with self.sessions.begin() as update_db:
                update_db.get(Screening, screening_id).workflow_status = "running"
            result = self.graph.invoke(Command(resume={"review_id": review_id, "revision": expected_revision,
                                                       "actor_user_id": actor_id}), self.config(screening_id), durability="sync")
            self.save_workflow_status(screening_id, result)
            return result

    def audit(self, screening_id, node, status, summary=None, **kwargs):
        with self.sessions.begin() as db:
            action = AgentAction(run_id=screening_id, screening_id=screening_id, node=node, status=status,
                                 input_ref=kwargs.pop("input_ref", screening_id), output_summary=summary or {}, **kwargs)
            db.add(action)
            db.flush()
            return action.id

    def call(self, state, node, image_id, function):
        for attempt in range(2):
            start = time.monotonic()
            action_id = self.audit(state["screening_id"], node, "started",
                                   {"attempt": attempt + 1, "pipeline_version": state["model"].get("pipeline_version")}, input_ref=image_id,
                                   model_version=state["model"].get("version"), preprocess_version=state["model"].get("preprocessing_version"))
            try:
                result = function()
            except Exception as exc:
                code = "model_unavailable" if isinstance(exc, ImportError) or type(exc).__name__ == "ModelUnavailable" else "tool_failed"
                retry = code != "model_unavailable" and attempt == 0
                with self.sessions.begin() as db:
                    event = db.get(AgentAction, action_id)
                    event.status = "retried" if retry else "failed"
                    event.error_code = code
                    event.duration_ms = round((time.monotonic() - start) * 1000)
                if retry:
                    time.sleep(.1)
                    continue
                return None, {"code": code, "message": "The analysis tool could not complete this step"}
            with self.sessions.begin() as db:
                event = db.get(AgentAction, action_id)
                event.status = "succeeded"
                event.duration_ms = round((time.monotonic() - start) * 1000)
            return result, None

    def png(self, image_id):
        return (self.storage_dir / f"{image_id}-original.png").read_bytes()

    def adapter(self, state):
        adapter = load_inference()
        info = adapter.model_info()
        if not info.get("ready"):
            raise adapter.ModelUnavailable("Model not ready")
        if any(info.get(key) != state["model"].get(key) for key in ("version", "pipeline_version")):
            raise ValueError("Model or inference pipeline changed during workflow")
        return adapter

    def quality(self, state):
        with self.sessions.begin() as db:
            row = db.get(Screening, state["screening_id"])
            images = list(db.scalars(select(RetinalImage).where(RetinalImage.screening_id == row.id).order_by(RetinalImage.id)))
            items = [{"image_id": i.id, "eye": i.eye, "error": i.error} for i in images]
            row.status = "processing"
            for image in images:
                if image.status != "failed":
                    image.status = "processing"
        try:
            model = load_inference().model_info()
        except (ImportError, OSError):
            model = {"ready": False, "version": None, "supported_grades": []}
        state = {**state, "model": model}
        for item in items:
            if item["error"]:
                continue
            def assess():
                quality = self.adapter(state).assess_quality(self.png(item["image_id"]))
                value = quality.model_dump(mode="json")
                if type(value.get("gradable")) is not bool:
                    raise ValueError("Missing gradability")
                return value
            value, error = self.call(state, "quality", item["image_id"], assess)
            item.update(quality=value, error=error)
        return {"items": items, "model": model, "phase": "quality"}

    def classify(self, state):
        items = deepcopy(state["items"])
        for item in items:
            if item["error"] or not item["quality"]["gradable"]:
                continue
            def classify():
                result = self.adapter(state).classify(self.png(item["image_id"])).model_dump(mode="json")
                if result.get("model_version") != state["model"]["version"]:
                    raise ValueError("Prediction artifact does not match workflow")
                value = {**result, "dme_threshold": state["model"].get("thresholds", {}).get("dme"),
                         "quality": item["quality"], "preprocess_version": state["model"].get("preprocessing_version"),
                         "cam_method": None, "cam_target": None, "cam_unavailable_reason": None}
                return validate_analysis(value, state["model"]["supported_grades"])
            value, error = self.call(state, "classify", item["image_id"], classify)
            item.update(analysis=value, error=error)
        return {"items": items, "phase": "classify"}

    def explain(self, state):
        items = deepcopy(state["items"])
        for item in items:
            if item["error"] or not item.get("analysis"):
                continue
            target = item["analysis"].get("grade")
            if not target:
                item["analysis"]["cam_unavailable_reason"] = "No supported grade target"
                continue
            def explain():
                result = self.adapter(state).explain(self.png(item["image_id"]), target)
                if result.cam_png is None:
                    return {"method": result.method, "target": result.target, "unavailable_reason": result.unavailable_reason, "available": False}
                with Image.open(BytesIO(self.png(item["image_id"]))) as original, Image.open(BytesIO(result.cam_png)) as cam:
                    if cam.format != "PNG" or cam.mode != "RGBA" or cam.size != original.size:
                        raise ValueError("Misaligned attention map")
                    cam.verify()
                path = self.storage_dir / f"{item['image_id']}-cam.png"
                if not path.exists():
                    store_image(self.storage_dir, item["image_id"], result.cam_png, "cam")
                return {"method": result.method, "target": result.target, "unavailable_reason": None, "available": True}
            value, error = self.call(state, "explain", item["image_id"], explain)
            item["cam"] = value or {"available": False, "unavailable_reason": "Explanation generation failed"}
            item["analysis"]["cam_unavailable_reason"] = item["cam"]["unavailable_reason"]
            if value:
                item["analysis"]["cam_method"] = value["method"]
                item["analysis"]["cam_target"] = value["target"]
        return {"items": items, "phase": "explain"}

    def triage(self, state):
        statuses = []
        reasons = ["clinical_policy_pending_review"]
        assessed_eyes = {item["eye"] for item in state["items"] if not item["error"] and (item.get("quality") or {}).get("gradable")}
        if not {"left", "right"}.issubset(assessed_eyes):
            reasons.append("one_or_both_eyes_unassessed")
        with self.sessions.begin() as db:
            if state["model"].get("version") and not db.get(ModelVersion, state["model"]["version"]):
                db.add(ModelVersion(version=state["model"]["version"], metadata_json=state["model"]))
            for item in state["items"]:
                image = db.get(RetinalImage, item["image_id"])
                if item["error"]:
                    image.status, image.error = "failed", item["error"]
                    reasons.append("analysis_unavailable")
                else:
                    analysis = item.get("analysis")
                    if not item["quality"]["gradable"]:
                        analysis = {**{field: None for field in DISEASE_FIELDS}, "model_version": state["model"]["version"],
                                    "quality": item["quality"], "needs_review": True, "cam_unavailable_reason": "Image is ungradable",
                                    "preprocess_version": state["model"].get("preprocessing_version"), "uncertainty_reasons": [],
                                    "cam_method": None, "cam_target": None}
                        reasons.append("image_ungradable")
                    analysis["pipeline_version"] = state["model"].get("pipeline_version")
                    validate_analysis(analysis, state["model"]["supported_grades"])
                    if not db.get(Prediction, image.id):
                        db.add(Prediction(image_id=image.id, model_version=analysis["model_version"], analysis=analysis))
                    image.status = "completed"
                    image.error = None
                    image.has_cam = bool(item.get("cam", {}).get("available"))
                    if analysis.get("needs_review"):
                        reasons.append("model_requests_review")
                    if analysis.get("referable_dr"):
                        reasons.append("model_flags_referable_dr")
                    if analysis.get("dme"):
                        reasons.append("model_flags_macular_edema")
                    if analysis.get("uncertainty") in ("moderate", "high"):
                        reasons.append("model_uncertainty")
                statuses.append(image.status)
            row = db.get(Screening, state["screening_id"])
            row.status = aggregate_status(statuses)
            row.review_status = "pending"
            # Source review does not constitute clinical approval; no urgency is invented.
            row.referral = {"category": "clinician_review", "reason_codes": sorted(set(reasons)),
                            "rule_id": "manual-review-required", "rule_version": "2",
                            "source_refs": [], "requires_clinician_review": True}
            existing = db.get(FollowUp, row.id)
            if not existing:
                db.add(FollowUp(screening_id=row.id, review_revision=row.revision, status="pending"))
        self.audit(state["screening_id"], "triage", "succeeded", {"requires_review": True, "reason_codes": sorted(set(reasons))}, rule_version="2")
        return {"requires_review": True, "phase": "triage"}

    def report(self, state):
        with self.sessions() as db:
            row = db.get(Screening, state["screening_id"])
            record = screening_record(db, row)
        report = screening_pdf(record, self.storage_dir)
        # Generate on demand for downloads; do not retain stale report copies.
        self.audit(state["screening_id"], "report", "succeeded", {"revision": record["revision"], "bytes": len(report)})
        return {"phase": "awaiting_review"}

    def approval(self, state):
        with self.sessions() as db:
            prior = db.scalar(select(AgentAction.id).where(AgentAction.screening_id == state["screening_id"],
                                                          AgentAction.node == "approval", AgentAction.status == "interrupted"))
        if not prior:
            self.audit(state["screening_id"], "approval", "interrupted", {"reason": "clinician_review_required"})
        decision = interrupt({"type": "clinician_review", "screening_id": state["screening_id"],
                              "message": "An authorized clinician must record a review before workflow completion"})
        with self.sessions() as db:
            review = db.get(Review, decision.get("review_id")) if isinstance(decision, dict) else None
            row = db.get(Screening, state["screening_id"])
            user = db.get(User, decision.get("actor_user_id")) if isinstance(decision, dict) else None
            if not user or not user.active or user.role not in ("reviewer", "admin") or not review or review.screening_id != row.id or review.revision != row.revision or decision.get("revision") != row.revision:
                raise APIError(409, "approval_invalid", "A current, authorized clinician review is required")
        self.audit(state["screening_id"], "approval", "succeeded", {"review_id": review.id, "revision": review.revision}, actor_user_id=user.id)
        return {"review_id": review.id, "phase": "reviewed"}

    def followup(self, state):
        with self.sessions.begin() as db:
            row = db.get(Screening, state["screening_id"])
            follow = db.get(FollowUp, row.id)
            follow.review_revision = row.revision
            follow.status = "completed" if row.referral_status in ("seen", "declined") else "pending"
            follow.updated_at = utcnow()
        self.audit(state["screening_id"], "followup", "succeeded", {"status": follow.status, "outbound_messages": 0})
        return {"phase": "completed"}
