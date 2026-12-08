"""Local LLM backend for the Copilot via Ollama (free, on-device: no patient data leaves the machine).

Same tools, same system prompt, same audit trail as the Anthropic path; only the wire format differs.
"""
from __future__ import annotations

import json
import os
import time

import httpx

from . import tools as T

HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
MODEL = os.environ.get("DR_COPILOT_OLLAMA_MODEL", "qwen3:8b")
TOOLS = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                           "parameters": t["input_schema"]}} for t in T.TOOLS]


# Small local models often skip the glossary tool and answer definitions from memory. So the app grounds them
# deterministically: approved definitions for terms mentioned in the question are attached to the message.
KEYWORDS = {
    "no_dr": ["no dr", "no diabetic retinopathy", "no retinopathy"], "mild": ["mild"], "moderate": ["moderate"],
    "severe_pdr": ["severe", "proliferative", "pdr"], "dme": ["macular", "edema", "oedema", "dme"],
    "gradcam": ["heatmap", "grad-cam", "gradcam", "heat map"], "uncertainty": ["uncertain", "reliab", "confiden"],
    "ungradable": ["ungradable", "quality", "blurr", "retake"],
}


def ground(question: str) -> str:
    q = question.lower()
    topics = [t for t, words in KEYWORDS.items() if any(w in q for w in words)]
    if not topics:
        return question
    defs = "\n".join(f"- {t}: {T.GLOSSARY[t]}" for t in topics)
    return (f"{question}\n\n(Approved glossary definitions supplied by the app. For general information, use only "
            f"this wording and label it \"General information\":\n{defs})")


def available() -> tuple[bool, str | None]:
    try:
        tags = httpx.get(f"{HOST}/api/tags", timeout=2).json()
    except Exception:
        return False, f"Ollama is not running at {HOST} (start it with `ollama serve`)."
    names = {m.get("name") for m in tags.get("models", [])}
    if MODEL not in names:
        return False, f"Ollama model {MODEL} is not installed (run `ollama pull {MODEL}`)."
    return True, None


def _stream(messages: list, system: str):
    """Yields ("text", str) chunks, then ("final", assistant_message)."""
    body = {"model": MODEL, "messages": [{"role": "system", "content": system}] + messages, "tools": TOOLS,
            "stream": True, "think": False, "options": {"temperature": 0.2}}
    text, calls = "", []
    with httpx.stream("POST", f"{HOST}/api/chat", json=body, timeout=httpx.Timeout(10, read=300)) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            m = json.loads(line).get("message") or {}
            if m.get("content"):
                text += m["content"]
                yield "text", m["content"]
            calls += m.get("tool_calls") or []
    msg = {"role": "assistant", "content": text}
    if calls:
        msg["tool_calls"] = calls
    yield "final", msg


def converse(history: list, db, user, system: str, max_rounds: int, log):
    for _ in range(max_rounds):
        for kind, val in _stream(history, system):
            if kind == "text":
                yield {"type": "text", "text": val}
            else:
                msg = val
        history.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            return
        for c in calls:
            fn = c.get("function") or {}
            name, args = fn.get("name", ""), fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            started = time.monotonic()
            if name == "propose_draft":
                yield {"type": "draft", "title": str(args.get("title", "Draft"))[:120], "text": str(args.get("text", ""))[:6000]}
                history.append({"role": "tool", "tool_name": name, "content": "Draft shown to the user. It is not saved."})
                continue
            if name not in T.LABELS:
                history.append({"role": "tool", "tool_name": name, "content": f"Error: unknown tool {name}"})
                continue
            yield {"type": "tool_call", "name": name, "label": T.LABELS[name]}
            content, summary, ok, sid = T.safe_run(name, args, db, user)
            try:
                T.audit(db, user, sid, name, "succeeded" if ok else "failed", summary, started, None if ok else "tool_error")
            except Exception:
                log.exception("copilot audit write failed")
            yield {"type": "tool_result", "name": name, "ok": ok, "summary": summary}
            history.append({"role": "tool", "tool_name": name, "content": content})
    yield {"type": "error", "message": "Stopped after too many lookups. Try a more specific question."}
