"""Retina Copilot (owned by Claude): a read-only, tool-using assistant for clinic staff.

Safety model
- Every case-specific fact comes from a tool that calls the authorised read services in app/services.py with
  the signed-in user. The Copilot has NO write tools: it can only return a *draft* text (shown to the user,
  never saved), and the clinician acts through the normal review form.
- The system prompt requires answers to label facts as recorded data, model prediction, or general
  information, and forbids diagnosis, treatment advice, or inventing data. Triage stays with the rule engine.
- Tool calls on a screening are written to the agent audit table (node "copilot:<tool>", actor = user).
- No API key -> GET /api/copilot/status reports disabled; nothing else in the app depends on the Copilot.
"""
from .routes import router  # noqa: F401
