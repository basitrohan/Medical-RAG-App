"""One place for every chat-completion call: timeouts and retries come from the client, and when Groq is
rate-limited, times out or has a server error, the same request is retried ONCE on a fallback provider.

Fallback is optional. Set all three in .env to enable it (any OpenAI-compatible API works, e.g. Cerebras):
    FALLBACK_API_KEY=...
    FALLBACK_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/   (or https://api.cerebras.ai/v1)
    FALLBACK_MODEL=<model id>
Needs `pip install openai` (only used when a fallback is configured).
Without them behaviour is unchanged: the error is raised and the callers' fail-closed / fail-safe rules apply.
Note: with fallback on, question text is sent to that provider too.
"""
import logging
import os
from types import SimpleNamespace

import groq
from dotenv import load_dotenv
from groq import Groq

from app.core.tracing import update_generation, usage_of

load_dotenv()
log = logging.getLogger(__name__)

TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "1"))
_fb_cache: dict = {}


def make_client() -> Groq:
    """Primary (Groq) client with a request timeout and automatic retries for transient errors."""
    return Groq(api_key=os.environ["GROQ_API_KEY"], timeout=TIMEOUT_S, max_retries=MAX_RETRIES)


def _fallback():
    key, url, model = os.getenv("FALLBACK_API_KEY"), os.getenv("FALLBACK_BASE_URL"), os.getenv("FALLBACK_MODEL")
    if not (key and url and model):
        return None
    if _fb_cache.get("sig") != (key, url):
        from openai import OpenAI  # the Groq SDK adds its own /openai/v1 path, so other providers need the OpenAI client
        _fb_cache.update(sig=(key, url), client=OpenAI(api_key=key, base_url=url, timeout=TIMEOUT_S, max_retries=MAX_RETRIES))
    return _fb_cache["client"], model


def _retryable(e: Exception) -> bool:
    if isinstance(e, groq.APIConnectionError):  # includes timeouts
        return True
    code = getattr(e, "status_code", None)
    return isinstance(code, int) and (code == 429 or code >= 500)


def _call(client, model: str, kwargs: dict):
    """Run one completion request with the fallback rules. Returns (result, model_actually_used).
    FORCE_FALLBACK=true (testing only) skips the primary provider so the fallback can be evaluated."""
    if os.getenv("FORCE_FALLBACK", "").lower() in ("1", "true", "yes"):
        fb = _fallback()
        if fb is None:
            raise RuntimeError("FORCE_FALLBACK is set but FALLBACK_API_KEY / FALLBACK_BASE_URL / FALLBACK_MODEL are not")
        return fb[0].chat.completions.create(model=fb[1], **kwargs), fb[1]
    try:
        return client.chat.completions.create(model=model, **kwargs), model
    except Exception as e:
        fb = _fallback()
        if fb is None or not _retryable(e):
            raise
        log.warning("primary LLM call failed (%s: %s); retrying once on the fallback provider", type(e).__name__, str(e)[:120])
        return fb[0].chat.completions.create(model=fb[1], **kwargs), fb[1]


def chat(client, *, model: str, messages: list, temperature: float = 0, response_format: dict | None = None):
    """client.chat.completions.create with fallback. `client` is the caller's own Groq client."""
    kwargs = {"messages": messages, "temperature": temperature}
    if response_format:
        kwargs["response_format"] = response_format
    response, used = _call(client, model, kwargs)
    update_generation(model=used, usage_details=usage_of(response))
    return response


def chat_stream(client, *, model: str, messages: list, temperature: float = 0):
    """Yields the answer text piece by piece. The fallback applies when the request is refused or times out
    before the first piece arrives; an error in the middle of a stream is raised to the caller."""
    stream, used = _call(client, model, {"messages": messages, "temperature": temperature, "stream": True})
    usage = None
    try:
        for chunk in stream:
            u = getattr(chunk, "usage", None) or getattr(getattr(chunk, "x_groq", None), "usage", None)
            if u:
                usage = u
            if not getattr(chunk, "choices", None):
                continue
            piece = chunk.choices[0].delta.content
            if piece:
                yield piece
    finally:
        try:
            stream.close()
        except Exception:
            pass
        update_generation(model=used, usage_details=usage_of(SimpleNamespace(usage=usage)) if usage else {})