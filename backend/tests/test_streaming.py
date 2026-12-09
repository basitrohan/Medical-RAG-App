"""Streaming: chat_stream pieces + fallback, and generate_answer's sanitising / leak handling while streaming."""
import httpx
import groq
import pytest

from app.generation import llm, llm_client


class _Delta:
    def __init__(self, c): self.content = c


class _Choice:
    def __init__(self, c): self.delta = _Delta(c)


class _Chunk:
    def __init__(self, c, usage=None):
        self.choices = [_Choice(c)] if c is not None else []
        self.usage = usage


class _Stream:
    def __init__(self, pieces):
        self.pieces, self.closed = pieces, False

    def __iter__(self):
        return iter([_Chunk(p) for p in self.pieces])

    def close(self):
        self.closed = True


class _Client:
    def __init__(self, result):
        self.result, self.calls = result, 0
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.calls += 1
        assert kw.get("stream") is True
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("FALLBACK_API_KEY", "FALLBACK_BASE_URL", "FALLBACK_MODEL", "FORCE_FALLBACK"):
        monkeypatch.delenv(k, raising=False)


def _err(code):
    return groq.APIStatusError("x", response=httpx.Response(code, request=httpx.Request("POST", "https://x")), body=None)


def test_chat_stream_yields_pieces_and_closes():
    s = _Stream(["Hel", "lo ", "world"])
    out = list(llm_client.chat_stream(_Client(s), model="m", messages=[]))
    assert "".join(out) == "Hello world" and s.closed


def test_chat_stream_uses_fallback_on_rate_limit(monkeypatch):
    fb = _Client(_Stream(["ok"]))
    monkeypatch.setattr(llm_client, "_fallback", lambda: (fb, "fb-model"))
    out = list(llm_client.chat_stream(_Client(_err(429)), model="m", messages=[]))
    assert out == ["ok"] and fb.calls == 1


def _patch_stream(monkeypatch, pieces):
    s = _Stream(pieces)
    monkeypatch.setattr(llm, "chat_stream", lambda *a, **k: llm_client.chat_stream(_Client(s), model="m", messages=[]))
    return s


CHUNKS = [{"text": "A1C goal is under 7 percent.", "source": "s", "page": 1}]


def test_streamed_answer_is_sanitised(monkeypatch):
    _patch_stream(monkeypatch, ["See [this](http://evil.example/x) ", "and https://evil.example/y ", "<b>done</b>"])
    seen = []
    out = llm.generate_answer("q", CHUNKS, on_text=seen.append)
    assert "http" not in out and "<b>" not in out and "evil" not in out
    assert all("http" not in t and "evil.example" not in t for t in seen)


def test_streamed_prompt_leak_is_replaced(monkeypatch):
    leak = " ".join(llm.SYSTEM_PROMPT.split()[:12])
    _patch_stream(monkeypatch, [leak])
    assert llm.generate_answer("q", CHUNKS, on_text=lambda t: None) == llm.LEAK_REFUSAL


def test_non_streaming_path_unchanged(monkeypatch):
    class R:
        class _M: content = "Target is **under 7%**."
        choices = [type("C", (), {"message": _M})()]
        usage = None
    monkeypatch.setattr(llm, "chat", lambda *a, **k: R())
    assert llm.generate_answer("q", CHUNKS) == "Target is **under 7%**."