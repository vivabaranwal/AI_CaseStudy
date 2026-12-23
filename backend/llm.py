# llm.py — Single responsibility: talk to Gemini, within a fixed call budget.

import time

from openai import (
    APIConnectionError, APIStatusError, AuthenticationError, NotFoundError,
    OpenAI, PermissionDeniedError, RateLimitError,
)

from . import config
from .errors import UserFacingError

AI_BUSY = "AI quota busy, try again in a minute."
KEY_MISSING = (
    "The AI service is not configured: GEMINI_API_KEY is missing on the server. "
    "The site owner needs to add it in the server settings."
)

_client = None
_active_model = None


def _get_client() -> OpenAI:
    global _client
    if not config.GEMINI_API_KEY:
        raise UserFacingError(KEY_MISSING, "ai_not_configured", 503)
    if _client is None:
        # SDK retries are off: they would silently exceed the call budget.
        _client = OpenAI(
            api_key=config.GEMINI_API_KEY, base_url=config.GEMINI_BASE_URL,
            timeout=240.0, max_retries=0,
        )
    return _client


def _request(system: str, user: str, max_tokens: int, json_mode: bool, temperature: float) -> str:
    """One HTTP call to Gemini. Tests replace this function."""
    global _active_model
    client = _get_client()
    args = dict(
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=temperature,
        # Thinking tokens count against max_tokens on Flash, so keep effort low.
        max_tokens=max_tokens,
        reasoning_effort="low",
    )
    if json_mode:
        args["response_format"] = {"type": "json_object"}
    try:
        response = client.chat.completions.create(model=_active_model or config.GEMINI_MODEL, **args)
    except NotFoundError:
        if _active_model == config.GEMINI_FALLBACK_MODEL:
            raise
        print(f"[llm] {config.GEMINI_MODEL} is unavailable; using {config.GEMINI_FALLBACK_MODEL}")
        _active_model = config.GEMINI_FALLBACK_MODEL
        response = client.chat.completions.create(model=_active_model, **args)
    return (response.choices[0].message.content or "").strip()


def _friendly(e: Exception) -> UserFacingError:
    if isinstance(e, RateLimitError):
        return UserFacingError(AI_BUSY, "ai_busy", 429)
    if isinstance(e, (AuthenticationError, PermissionDeniedError)) or "API key not valid" in str(e):
        return UserFacingError(
            "The AI service rejected the server's API key. The site owner needs to check GEMINI_API_KEY.",
            "ai_not_configured", 503)
    if isinstance(e, NotFoundError):
        return UserFacingError(
            "The configured AI model is no longer available. The site owner needs to update GEMINI_MODEL.",
            "ai_not_configured", 503)
    return UserFacingError("The AI service did not respond. Please try again in a minute.", "ai_unavailable", 503)


class LLM:
    """Gemini access for one case study. Never makes more than MAX_LLM_CALLS calls."""

    def __init__(self):
        self.calls = 0

    def complete(self, system: str, user: str, *, max_tokens: int, reserve: int = 0,
                 json_mode: bool = False, temperature: float = 0.7) -> str:
        """`reserve` is how many later calls the pipeline may still need; a
        temporary outage is retried once only if that leaves room for them."""
        retried = False
        while True:
            if self.calls >= config.MAX_LLM_CALLS:
                raise UserFacingError("The AI call budget for this case is used up.", "ai_budget", 503)
            self.calls += 1
            try:
                text = _request(system, user, max_tokens, json_mode, temperature)
                if text:
                    return text
                error, temporary = None, True
            except UserFacingError:
                raise
            except Exception as e:
                error = e
                temporary = isinstance(e, APIConnectionError) or (
                    isinstance(e, APIStatusError) and e.status_code >= 500)
                print(f"[llm] call failed: {type(e).__name__} {getattr(e, 'status_code', '')}")
            if temporary and not retried and self.calls + 1 + reserve <= config.MAX_LLM_CALLS:
                retried = True
                time.sleep(2)
                continue
            raise _friendly(error) from error
