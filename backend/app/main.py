from contextlib import asynccontextmanager
import importlib
import logging
import fcntl
import threading
import uuid
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from .auth import LoginLimiter, current_user, router as auth_router
from .screenings import router as screening_router
from .agents.routes import router as agent_router
from .config import Settings
from .db import database
from .errors import APIError

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, *, run_worker: bool = True):
    settings = settings or Settings.from_env()
    engine, sessions = database(settings.database_url)

    @asynccontextmanager
    async def lifespan(app):
        lock_file = None
        worker = None
        if run_worker:
            from .agents.graph import ScreeningOrchestrator
            from .agents.worker import Worker
            settings.storage_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            lock_file = (settings.storage_dir.parent / "worker.lock").open("a")
            try:
                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock_file.close()
                raise RuntimeError("Run exactly one backend worker for the local prototype") from None
            orchestrator = ScreeningOrchestrator(sessions, settings.storage_dir, settings.storage_dir.parent / "checkpoints.db")
            app.state.orchestrator = orchestrator
            worker = Worker(orchestrator, sessions, app.state.worker_wakeup)
            worker.start()
        try:
            yield
        finally:
            if worker:
                worker.shutdown()
            if lock_file:
                lock_file.close()
            engine.dispose()

    app = FastAPI(title="DR Screening API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.sessions = sessions
    app.state.engine = engine
    app.state.login_limiter = LoginLimiter()
    app.state.worker_wakeup = threading.Event()

    def error(request, status, code, message, fields=None):
        body = {"code": code, "message": message}
        if fields:
            body["field_errors"] = fields
        return JSONResponse(status_code=status, content={"error": body, "request_id": getattr(request.state, "request_id", "unknown")},
                            headers={"Cache-Control": "no-store"})

    @app.middleware("http")
    async def private_responses(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(APIError)
    async def known_error(request, exc):
        return error(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Never reflect input values (which can contain passwords or patient identifiers).
        fields = {".".join(str(p) for p in e["loc"]): e["type"] for e in exc.errors()}
        return error(request, 422, "validation_error", "Check the submitted fields", fields)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return error(request, exc.status_code, "http_error", "Request could not be completed")

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        logger.error("Request %s failed (%s)", request.state.request_id, type(exc).__name__)
        return error(request, 500, "internal_error", "Request could not be completed")

    app.include_router(auth_router)
    app.include_router(screening_router)
    app.include_router(agent_router)
    try:
        copilot = importlib.import_module("app.copilot")
    except ModuleNotFoundError as exc:
        if exc.name != "app.copilot":
            raise
    else:
        app.include_router(copilot.router)

    @app.get("/api/health", tags=["service"])
    def health():
        return {"status": "ok"}

    @app.get("/api/model", tags=["service"])
    def model(user=Depends(current_user)):
        try:
            inference = importlib.import_module("app.inference")
        except ModuleNotFoundError as exc:
            if exc.name != "app.inference":
                logger.error("Inference dependency unavailable")
            raise APIError(503, "model_unavailable", "The screening model is not ready") from None
        return inference.model_info()

    if settings.frontend_dir:
        from .web import FrontendFiles
        app.mount("/", FrontendFiles(directory=settings.frontend_dir, html=True), name="frontend")

    return app
