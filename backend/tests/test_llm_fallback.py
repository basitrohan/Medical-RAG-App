import httpx
import groq
import pytest

from app.generation import llm_client


def _status_err(code):
    req = httpx.Request("POST", "https://x")
    return groq.APIStatusError("boom", response=httpx.Response(code, request=req), body=None)


class _Client:
    def __init__(self, result):
        self.result = result
        self.calls = 0
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class _Resp:
    usage = None


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("FALLBACK_API_KEY", "FALLBACK_BASE_URL", "FALLBACK_MODEL"):
        monkeypatch.delenv(k, raising=False)


def _enable_fallback(monkeypatch, fb_client):
    monkeypatch.setenv("FALLBACK_API_KEY", "k")
    monkeypatch.setenv("FALLBACK_BASE_URL", "http://fb")
    monkeypatch.setenv("FALLBACK_MODEL", "fb-model")
    monkeypatch.setattr(llm_client, "_fallback", lambda: (fb_client, "fb-model"))


def test_primary_ok_no_fallback(monkeypatch):
    fb = _Client(_Resp())
    _enable_fallback(monkeypatch, fb)
    primary = _Client(_Resp())
    llm_client.chat(primary, model="m", messages=[])
    assert primary.calls == 1 and fb.calls == 0


@pytest.mark.parametrize("code", [429, 500, 503])
def test_retryable_error_uses_fallback(monkeypatch, code):
    fb = _Client(_Resp())
    _enable_fallback(monkeypatch, fb)
    primary = _Client(_status_err(code))
    llm_client.chat(primary, model="m", messages=[])
    assert fb.calls == 1


def test_bad_request_is_not_retried(monkeypatch):
    fb = _Client(_Resp())
    _enable_fallback(monkeypatch, fb)
    with pytest.raises(groq.APIStatusError):
        llm_client.chat(_Client(_status_err(400)), model="m", messages=[])
    assert fb.calls == 0


def test_no_fallback_configured_raises(monkeypatch):
    with pytest.raises(groq.APIStatusError):
        llm_client.chat(_Client(_status_err(429)), model="m", messages=[])


def test_both_down_raises(monkeypatch):
    _enable_fallback(monkeypatch, _Client(_status_err(503)))
    with pytest.raises(groq.APIStatusError):
        llm_client.chat(_Client(_status_err(429)), model="m", messages=[])


def test_force_fallback_skips_primary(monkeypatch):
    fb = _Client(_Resp())
    _enable_fallback(monkeypatch, fb)
    monkeypatch.setenv("FORCE_FALLBACK", "true")
    primary = _Client(_Resp())
    llm_client.chat(primary, model="m", messages=[])
    assert primary.calls == 0 and fb.calls == 1


def test_force_fallback_without_config_errors(monkeypatch):
    monkeypatch.setenv("FORCE_FALLBACK", "true")
    with pytest.raises(RuntimeError):
        llm_client.chat(_Client(_Resp()), model="m", messages=[])