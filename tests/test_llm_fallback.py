"""The model chain: a retired, overloaded or silent model hands over to the next one."""
from types import SimpleNamespace

import httpx
import openai
import pytest

from backend import config, llm

_REAL_REQUEST = llm._request  # conftest swaps llm._request for a fake in every test


def _error(cls, status):
    request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    return cls("boom", response=httpx.Response(status, request=request), body=None)


class FakeClient:
    def __init__(self, behaviour):
        self.behaviour = behaviour  # model -> exception or text
        self.tried = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, **_):
        self.tried.append(model)
        outcome = self.behaviour[model]
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=outcome))])


@pytest.fixture
def chain(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "GEMINI_MODEL", "main")
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ["lite", "latest"])
    monkeypatch.setattr(llm, "_retired", set())

    def install(behaviour):
        client = FakeClient(behaviour)
        monkeypatch.setattr(llm, "_client", client)
        return client
    return install


def call():
    return _REAL_REQUEST("s", "u", max_tokens=10, json_mode=False, temperature=0.0)


def test_overloaded_model_hands_over_to_the_next(chain):
    client = chain({"main": _error(openai.InternalServerError, 503), "lite": "ok", "latest": "no"})
    assert call() == "ok"
    assert client.tried == ["main", "lite"]


def test_retired_model_is_skipped_afterwards(chain):
    client = chain({"main": _error(openai.NotFoundError, 404), "lite": "ok", "latest": "no"})
    assert call() == "ok" and call() == "ok"
    assert client.tried == ["main", "lite", "lite"]


def test_empty_answer_moves_on(chain):
    client = chain({"main": "", "lite": "  ", "latest": "ok"})
    assert call() == "ok"
    assert client.tried == ["main", "lite", "latest"]


def test_rate_limit_is_not_retried_on_other_models(chain):
    client = chain({"main": _error(openai.RateLimitError, 429), "lite": "ok", "latest": "ok"})
    with pytest.raises(openai.RateLimitError):
        call()
    assert client.tried == ["main"]


def test_all_models_down_raises_the_last_error(chain):
    chain({m: _error(openai.InternalServerError, 503) for m in ("main", "lite", "latest")})
    with pytest.raises(openai.InternalServerError):
        call()
