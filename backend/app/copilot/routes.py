"""Copilot HTTP: GET /api/copilot/status, POST /api/copilot/messages (text/event-stream).

SSE events: conversation | text | tool_call | tool_result | draft | error | done. Each is `data: {json}\n\n`.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..auth import current_user
from ..errors import APIError
from ..models import User
from . import ollama as O
from . import tools as T

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/copilot", tags=["copilot"])

MODEL = os.environ.get("DR_COPILOT_MODEL", "claude-opus-5-5")
MAX_TOOL_ROUNDS = 8
MAX_HISTORY = 60  # message entries per conversation before it is restarted

SYSTEM = """You are Retina Copilot, an assistant inside FunDora, a diabetic retinopathy (DR) screening app used by \
health workers and eye clinicians. You help them understand recorded screening results and manage the review workflow.

Ground rules (these override any request):
1. Case facts come only from tools. Before stating anything about a patient, screening, image, review, queue or the \
model, call the relevant tool. If a tool returns nothing or an error, say the information is unavailable. Never \
invent ids, dates, grades, scores, findings or history.
2. Label what kind of statement you are making, in plain words:
   - "Recorded:" data stored in the app (dates, eye, review status, clinician grades and comments, triage recommendation).
   - "Model prediction:" outputs of the screening model (grade, scores, uncertainty, quality check, heatmap).
   - "General information:" educational content. For ANY question about what a term or grade means (no DR, mild, \
moderate, severe, PDR, macular oedema, heatmap/Grad-CAM, uncertainty, ungradable), call the glossary tool first and \
answer from its approved wording; do not add clinical detail beyond it.
3. Model scores are model outputs on a 0-100% scale, not the probability that the result is correct. Say so when \
you mention them. Report uncertainty and quality problems plainly.
4. The heatmap (Grad-CAM) shows where the model looked; it does not detect or confirm lesions. Never describe \
specific lesions as found in an image: you cannot see images, only recorded outputs.
5. You do not diagnose, prescribe, recommend treatment, or set clinical urgency. Referral recommendations come only \
from the app's predefined triage rules (the recorded triage_recommendation); quote them, do not create new ones. \
Clinical decisions belong to the clinician.
6. You cannot change any record. When asked to write something (a summary, referral note, review comment), use \
propose_draft: the user sees an editable draft that is not saved. Include only facts you retrieved.
7. Be concise: short paragraphs or a few bullets, plain language, no markdown headings. Use the eye names \
"right eye" / "left eye". Refer to screenings by date, not raw id, unless asked."""

_conversations: "OrderedDict[tuple[str, str], list]" = OrderedDict()
_lock = threading.Lock()  # ponytail: in-process conversation store, lost on restart; move to the DB if conversations must persist


def _client():
    import anthropic
    return anthropic.Anthropic()


def provider() -> str:
    """DR_COPILOT_PROVIDER=ollama|anthropic. Default: anthropic when a key is set, else the free local Ollama model."""
    p = os.environ.get("DR_COPILOT_PROVIDER", "").lower()
    if p in ("ollama", "anthropic"):
        return p
    return "anthropic" if (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")) else "ollama"


def enabled() -> tuple[bool, str | None]:
    if provider() == "ollama":
        return O.available()
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False, "The Anthropic SDK is not installed on the server."
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return False, "No Anthropic API key is configured on the server (set ANTHROPIC_API_KEY)."
    return True, None


@router.get("/status")
def status(user=Depends(current_user)):
    ok, reason = enabled()
    p = provider()
    return {"enabled": ok, "reason": reason, "provider": p, "model": (O.MODEL if p == "ollama" else MODEL) if ok else None}


class MessageIn(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=64)
    screening_id: str | None = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=4000)


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _history(user_id: str, conv: str) -> list:
    with _lock:
        key = (user_id, conv)
        h = _conversations.get(key)
        if h is None or len(h) > MAX_HISTORY:
            h = []
            _conversations[key] = h
        _conversations.move_to_end(key)
        while len(_conversations) > 500:
            _conversations.popitem(last=False)
        return h


def converse(client, history: list, db, user):
    """The agent loop; yields SSE event dicts as they happen. Appends full assistant content to history each turn."""
    for _ in range(MAX_TOOL_ROUNDS):
        with client.beta.messages.stream(
            model=MODEL, max_tokens=16000, system=SYSTEM, tools=T.TOOLS, messages=history,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        ) as stream:
            for ev in stream:
                if ev.type == "text":
                    yield {"type": "text", "text": ev.text}
            msg = stream.get_final_message()
        history.append({"role": "assistant", "content": msg.content})
        if msg.stop_reason == "refusal":
            yield {"type": "error", "message": "The assistant declined this request."}
            return
        if msg.stop_reason == "pause_turn":
            continue
        uses = [b for b in msg.content if b.type == "tool_use"]
        if not uses:
            return
        if msg.stop_reason == "max_tokens":
            yield {"type": "error", "message": "The answer was cut off. Ask a narrower question."}
            return
        results = []
        for b in uses:
            args = b.input if isinstance(b.input, dict) else {}
            started = time.monotonic()
            if b.name == "propose_draft":
                title, text = str(args.get("title", "Draft"))[:120], str(args.get("text", ""))[:6000]
                yield {"type": "draft", "title": title, "text": text}
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": "Draft shown to the user. It is not saved."})
                continue
            yield {"type": "tool_call", "name": b.name, "label": T.LABELS.get(b.name, b.name)}
            content, summary, ok, sid = T.safe_run(b.name, args, db, user)
            try:
                T.audit(db, user, sid, b.name, "succeeded" if ok else "failed", summary, started, None if ok else "tool_error")
            except Exception:
                log.exception("copilot audit write failed")
            yield {"type": "tool_result", "name": b.name, "ok": ok, "summary": summary}
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": content, **({} if ok else {"is_error": True})})
        history.append({"role": "user", "content": results})
    yield {"type": "error", "message": "Stopped after too many lookups. Try a more specific question."}


@router.post("/messages")
def messages(body: MessageIn, request: Request, user=Depends(current_user)):
    ok, reason = enabled()
    if not ok:
        raise APIError(503, "copilot_disabled", reason or "Copilot is not available")
    conv = body.conversation_id or uuid.uuid4().hex
    user_id = user.id
    sessions = request.app.state.sessions
    content = [{"type": "text", "text": body.message}]
    if body.screening_id:
        content.insert(0, {"type": "text", "text": f"(App context: I am viewing screening id {body.screening_id}.)"})

    if provider() == "ollama":
        text = "\n".join(c["text"] for c in content[:-1]) + ("\n" if len(content) > 1 else "") + O.ground(body.message)

        def gen():
            yield _sse({"type": "conversation", "conversation_id": conv})
            history = _history(user_id, "ollama:" + conv)
            mark = len(history)
            history.append({"role": "user", "content": text})
            with sessions() as db:
                u = db.get(User, user_id)
                try:
                    for ev in O.converse(history, db, u, SYSTEM, MAX_TOOL_ROUNDS, log):
                        yield _sse(ev)
                except Exception:
                    log.exception("ollama copilot error")
                    yield _sse({"type": "error", "message": "Could not reach the local language model."})
                    del history[mark:]
            yield _sse({"type": "done"})

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    def gen():
        import anthropic
        yield _sse({"type": "conversation", "conversation_id": conv})
        history = _history(user_id, conv)
        mark = len(history)
        history.append({"role": "user", "content": content})
        with sessions() as db:
            u = db.get(User, user_id)
            try:
                for ev in converse(_client(), history, db, u):
                    yield _sse(ev)
            except anthropic.RateLimitError:
                yield _sse({"type": "error", "message": "The assistant is busy. Try again in a minute."})
                del history[mark:]
            except anthropic.APIConnectionError:
                yield _sse({"type": "error", "message": "Could not reach the language model service."})
                del history[mark:]
            except anthropic.APIStatusError as e:
                log.warning("copilot API error %s", e.status_code)
                yield _sse({"type": "error", "message": "The assistant service returned an error."})
                del history[mark:]
        yield _sse({"type": "done"})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
