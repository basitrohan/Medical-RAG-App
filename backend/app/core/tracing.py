"""Optional Langfuse tracing. Everything here is a no-op unless the keys are set AND the package is installed,
so tests, CI and local runs without Langfuse behave exactly as before.

Privacy: the decorators in this project use capture_input=False / capture_output=False, so questions, answers and
excerpts are NOT sent to Langfuse. Only the step names, timings, models, token counts and safety/risk labels are.
"""
import hashlib
import os
from contextlib import nullcontext

from dotenv import load_dotenv

load_dotenv()

ENABLED = False
_get_client = None
_observe = None
if (
    os.getenv("LANGFUSE_PUBLIC_KEY")
    and os.getenv("LANGFUSE_SECRET_KEY")
    and os.getenv("LANGFUSE_TRACING_ENABLED", "true").lower() not in ("0", "false", "no")
):
    try:
        from langfuse import get_client as _get_client, observe as _observe  # langfuse >= 3
        ENABLED = True
    except Exception:  # package missing or too old: run without tracing
        ENABLED = False


def observe(**kwargs):
    """Drop-in for langfuse.observe; returns the function unchanged when tracing is off."""
    if ENABLED:
        return _observe(**kwargs)
    return lambda fn: fn


def _safe(call):
    if not ENABLED:
        return
    try:
        call(_get_client())
    except Exception:  # tracing must never break a request
        pass


def update_span(**kw):
    """Add metadata etc. to the span that is currently running."""
    _safe(lambda c: c.update_current_span(**kw))


def propagate(**kw):
    """Context manager that puts user_id / session_id / tags on the trace and all its child steps.
    Works on langfuse 3.x, 4.x and 5.x."""
    if not ENABLED:
        return nullcontext()
    try:
        from langfuse import propagate_attributes
        return propagate_attributes(**{k: v for k, v in kw.items() if v is not None})
    except Exception:
        _safe(lambda c: c.update_current_trace(**kw))  # older langfuse
        return nullcontext()


def update_generation(**kw):
    _safe(lambda c: c.update_current_generation(**kw))


def pseudonym(username: str) -> str:
    """Stable, non-reversible id so traces can be grouped per user without storing the username."""
    return hashlib.sha256((username or "").lower().encode()).hexdigest()[:12]


def usage_of(response) -> dict:
    u = getattr(response, "usage", None)
    if not u:
        return {}
    return {"input": getattr(u, "prompt_tokens", 0) or 0, "output": getattr(u, "completion_tokens", 0) or 0}