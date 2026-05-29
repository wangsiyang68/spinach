"""
LLM client wrappers — ported from the notebook patterns in 3.1 and 3.2.

Provides:
  generate_response               – plain text completion, with retry
  generate_structured_response    – Pydantic-typed completion via instructor
  generate_structured_responses_parallel – concurrent version via ThreadPoolExecutor
"""
from __future__ import annotations
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, Optional, Type, TypeVar

import instructor
from anthropic import Anthropic
from openai import OpenAI
from pydantic import BaseModel

from app.config import ANTHROPIC_API_KEY, OPENAI_API_KEY

T = TypeVar("T", bound=BaseModel)

# Lazy singletons — both routed through OpenRouter
_anthropic_client: Optional[Anthropic] = None
_openai_client: Optional[OpenAI] = None


def _anthropic() -> Anthropic:
    global _anthropic_client
    if _anthropic_client is None:
        _anthropic_client = Anthropic(
            base_url="https://openrouter.ai/api",
            api_key=ANTHROPIC_API_KEY,
        )
    return _anthropic_client


def _openai() -> OpenAI:
    global _openai_client
    if _openai_client is None:
        _openai_client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=OPENAI_API_KEY,
        )
    return _openai_client


# ── Retry decorator (from 3.1 notebook) ────────────────────────────────────────

def retry_with_exponential_backoff(
    func: Callable,
    max_retries: int = 10,
    initial_sleep: float = 1.0,
    backoff_factor: float = 1.5,
) -> Callable:
    def wrapper(*args, **kwargs):
        sleep_time = initial_sleep
        for _ in range(max_retries):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                if "rate limit" in str(e).lower().replace("_", " "):
                    time.sleep(sleep_time)
                    sleep_time *= backoff_factor
                else:
                    raise
        raise RuntimeError(f"Max retries ({max_retries}) exceeded")
    return wrapper


# ── Plain text completion ───────────────────────────────────────────────────────

def _generate_response_inner(
    model: str,
    messages: List[dict],
    temperature: float = 0.7,
    max_tokens: int = 2000,
    stop_sequences: Optional[List[str]] = None,
) -> str:
    if "gpt" in model:
        # breakpoint()
        resp = _openai().chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_completion_tokens=max_tokens,
            stop=stop_sequences or None,
        )
        return resp.choices[0].message.content or ""

    if "claude" in model:
        has_system = bool(messages and messages[0]["role"] == "system")
        kwargs = {"system": messages[0]["content"]} if has_system else {}
        api_msgs = messages[1:] if has_system else messages
        resp = _anthropic().messages.create(
            model=model,
            messages=api_msgs,
            temperature=temperature,
            max_tokens=max_tokens,
            stop_sequences=stop_sequences or [],
            **kwargs,
        )
        return resp.content[0].text

    raise ValueError(f"Unknown model: {model!r}")


generate_response: Callable = retry_with_exponential_backoff(_generate_response_inner)


# ── Structured completion (instructor) ─────────────────────────────────────────

def _generate_structured_inner(
    model: str,
    messages: List[dict],
    response_format: Type[T],
    temperature: float = 0.3,
    max_tokens: int = 2000,
) -> T:
    if "gpt" in model:
        resp = _openai().beta.chat.completions.parse(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
        )
        return resp.choices[0].message.parsed  # type: ignore[return-value]

    if "claude" in model:
        has_system = bool(messages and messages[0]["role"] == "system")
        kwargs = {"system": messages[0]["content"]} if has_system else {}
        api_msgs = messages[1:] if has_system else messages
        return instructor.from_anthropic(_anthropic()).messages.create(
            model=model,
            messages=api_msgs,
            temperature=temperature,
            max_tokens=max_tokens,
            response_model=response_format,
            **kwargs,
        )

    raise ValueError(f"Unknown model: {model!r}")


generate_structured_response: Callable = retry_with_exponential_backoff(_generate_structured_inner)


# ── Parallel structured completions (from 3.2 notebook) ────────────────────────

def generate_structured_responses_parallel(
    model: str,
    messages_list: List[List[dict]],
    response_format: Type[T],
    temperature: float = 0.3,
    max_tokens: int = 2000,
    max_workers: int = 6,
) -> List[T]:
    def call(messages: List[dict]) -> T:
        return generate_structured_response(
            model=model,
            messages=messages,
            response_format=response_format,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        return list(executor.map(call, messages_list))
