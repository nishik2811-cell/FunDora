# Stateful screening orchestration

FunDora uses a deterministic LangGraph graph around real image services. The language model is restricted to the separately implemented read-only Retina Copilot.

```mermaid
flowchart TD
  Q[Quality tool] -->|gradable| C[CNN classification]
  Q -->|ungradable or failed| T[Triage and record persistence]
  C --> E[Grad-CAM tool]
  E --> T
  T --> R[Preliminary report generation]
  R --> A[Persisted clinician-review interrupt]
  A -->|committed current review| F[Internal follow-up tracking]
```

Quality, classification and explanation call Claude's inference adapter. Images are validated and masked before queueing. The graph checkpoints references, structured outputs and model metadata; it does not store raw image bytes in state. Tool actions record node, record reference, timing, version and sanitized failure code. No LLM decides a disease grade or clinical urgency.

A persistent SQLite checkpointer allows resumption after a process restart. Screening `status` describes image processing; internal `workflow_status` tracks remaining report/approval/follow-up work. Keeping these separate prevents an inference-complete record from losing its remaining workflow after a crash. A single-process lock and orchestrator lock serialize execution.

Each image tool has at most two attempts; model unavailability is not retried as if it were a photograph-quality failure. One eye can fail while another completes. An unavailable Grad-CAM does not fabricate an overlay or erase a valid prediction.

The clinician interrupt resumes only with an existing review ID and matching revision, from an active reviewer/admin. Prediction records remain immutable. Follow-up only reflects stored review/referral state; it does not send patient messages or prescribe actions.

The preliminary report is available before approval and explicitly identifies review status. This is not a finalized clinical decision. Report downloads regenerate from the latest committed review instead of serving a stale cached PDF.

Sources consulted for persistence and approval behavior: [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [persistence](https://docs.langchain.com/oss/python/langgraph/persistence), and [SQLite checkpointer](https://reference.langchain.com/python/langgraph.checkpoint.sqlite/SqliteSaver). `JsonPlusSerializer` disables pickle fallback and restricts MessagePack reconstruction. Checkpoints must still be protected as private application data.

Tests in `backend/tests/test_agents.py` use explicitly labelled model fixtures, exercise real SQL persistence and LangGraph checkpoints, and verify approval, retries, no classification for ungradable images, preserved predictions, PDFs and restart after inference. Real-model browser checks live in Claude's `frontend/e2e/`.
