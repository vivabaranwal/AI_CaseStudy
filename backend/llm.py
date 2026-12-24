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
_retired: set[str] = set()  # models that answered 404 in this process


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


def _temporary(e: Exception) -> bool:
    return isinstance(e, APIConnectionError) or (
        isinstance(e, APIStatusError) and e.status_code >= 500)


def _request(system: str, user: str, max_tokens: int, json_mode: bool, temperature: float) -> str:
    """One logical call to Gemini. Tests replace this function.

    Tries the main model, then each fallback model, when a model is retired (404),
    overloaded (5xx), unreachable or returns empty text. A retired model is skipped
    for the rest of the process. Rate limits (429) and key errors are not retried here."""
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
    chain = [m for m in dict.fromkeys([config.GEMINI_MODEL, *config.GEMINI_FALLBACK_MODELS])
             if m not in _retired] or [config.GEMINI_MODEL]
    last_error: Exception | None = None
    for model in chain:
        try:
            response = client.chat.completions.create(model=model, **args)
        except NotFoundError as e:
            print(f"[llm] {model} is unavailable (404); trying the next model")
            _retired.add(model)
            last_error = e
            continue
        except Exception as e:
            if not _temporary(e):
                raise
            print(f"[llm] {model} failed: {type(e).__name__} {getattr(e, 'status_code', '')} "
                  f"{str(e)[:200]}; trying the next model")
            last_error = e
            continue
        text = (response.choices[0].message.content or "").strip()
        if text:
            if model != config.GEMINI_MODEL:
                print(f"[llm] answered by fallback model {model}")
            return text
        print(f"[llm] {model} returned empty text; trying the next model")
    if last_error is not None:
        raise last_error
    return ""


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
