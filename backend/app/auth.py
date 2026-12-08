from datetime import timedelta, timezone
import hmac
import threading
import time
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, select
from .errors import APIError
from .models import AuditEvent, LoginSession, User, utcnow
from .schemas import AuthOut, Login
from .security import hash_password, new_token, token_hash, verify_password

router = APIRouter(prefix="/api/auth", tags=["authentication"])
SESSION_COOKIE = "dr_session"
CSRF_COOKIE = "dr_csrf"
DUMMY_HASH = hash_password(new_token())


class LoginLimiter:
    """Small single-process login limiter, shared by every username from one peer."""
    def __init__(self):
        self.attempts = {}
        self.lock = threading.Lock()

    def check(self, peer: str):
        now = time.monotonic()
        with self.lock:
            self.attempts = {key: value for key, value in self.attempts.items() if value[0] > now}
            expiry, count = self.attempts.get(peer, (now + 300, 0))
            if count >= 10 or (peer not in self.attempts and len(self.attempts) >= 10000):
                raise APIError(429, "rate_limited", "Too many sign-in attempts; try again later")
            self.attempts[peer] = expiry, count + 1


def db_session(request: Request):
    with request.app.state.sessions() as db:
        yield db


def check_origin(request: Request):
    # Browser mutations must originate at the configured UI; no wildcard CORS.
    if request.headers.get("origin") != request.app.state.settings.origin:
        raise APIError(403, "invalid_origin", "Request origin is not allowed")


def current_user(request: Request, db=Depends(db_session)):
    token = request.cookies.get(SESSION_COOKIE, "")
    session = db.get(LoginSession, token_hash(token)) if token else None
    expiry = session.expires_at.replace(tzinfo=timezone.utc) if session else None
    if not session or expiry <= utcnow():
        raise APIError(401, "authentication_required", "Sign in to continue")
    user = db.get(User, session.user_id)
    if not user or not user.active:
        raise APIError(401, "authentication_required", "Sign in to continue")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_origin(request)
        csrf = request.headers.get("x-csrf-token", "")
        cookie = request.cookies.get(CSRF_COOKIE, "")
        if not csrf or not hmac.compare_digest(csrf, cookie) or not hmac.compare_digest(token_hash(csrf), session.csrf_hash):
            raise APIError(403, "invalid_csrf", "Refresh the page and try again")
    return user


def reviewer(user=Depends(current_user)):
    if user.role not in ("reviewer", "admin"):
        raise APIError(403, "reviewer_required", "A reviewer account is required")
    return user


def user_payload(user):
    return {"user": {"id": user.id, "name": user.name, "role": user.role}}


@router.post("/login", response_model=AuthOut)
def login(data: Login, request: Request, response: Response, db=Depends(db_session)):
    check_origin(request)
    request.app.state.login_limiter.check(request.client.host if request.client else "unknown")
    user = db.scalar(select(User).where(User.username == data.username))
    valid = verify_password(data.password, user.password_hash if user else DUMMY_HASH)
    if not valid or not user or not user.active:
        raise APIError(401, "invalid_credentials", "Username or password is incorrect")
    old = request.cookies.get(SESSION_COOKIE)
    if old:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash(old)))
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= utcnow()))
    token, csrf = new_token(), new_token()
    settings = request.app.state.settings
    db.add(LoginSession(token_hash=token_hash(token), user_id=user.id, csrf_hash=token_hash(csrf),
                        expires_at=utcnow() + timedelta(hours=settings.session_hours)))
    db.add(AuditEvent(actor_id=user.id, action="login"))
    db.commit()
    options = dict(secure=settings.secure_cookies, samesite="strict", path="/", max_age=settings.session_hours * 3600)
    response.set_cookie(SESSION_COOKIE, token, httponly=True, **options)
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, **options)
    return user_payload(user)


@router.get("/me", response_model=AuthOut)
def me(user=Depends(current_user)):
    return user_payload(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, user=Depends(current_user), db=Depends(db_session)):
    db.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash(request.cookies[SESSION_COOKIE])))
    db.add(AuditEvent(actor_id=user.id, action="logout"))
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/", secure=request.app.state.settings.secure_cookies, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=request.app.state.settings.secure_cookies, samesite="strict")
