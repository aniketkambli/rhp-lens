"""The one place that talks to Claude. Every call is traced by llm-lens."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import anthropic
import llmlens

from .config import settings

# Server-side fallback: if a request is declined by a safety classifier, the API reruns it on a
# fallback model chosen by refusal category, inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


@lru_cache
def client() -> llmlens.anthropic.TracedAnthropic:
    s = settings()
    llmlens.init(endpoint=s.lens_endpoint, api_key=s.lens_api_key, project="rhp-lens", environment=s.environment)
    return llmlens.wrap_anthropic(anthropic.Anthropic())


class ModelRefused(RuntimeError):
    pass


def structured(
    system: str,
    user: str,
    schema: dict[str, Any],
    effort: str = "medium",
    max_tokens: int = 16000,
) -> dict[str, Any]:
    """One request whose reply is JSON that matches `schema` (structured outputs)."""
    response = client().beta.messages.create(
        model=settings().model,
        max_tokens=max_tokens,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason == "refusal":
        raise ModelRefused("the model declined this request")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("reply was cut off at max_tokens")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def stream_text(system: str, user: str, effort: str = "low", max_tokens: int = 8000):
    """Context manager over a streaming reply; iterate `.text_stream`, then `.get_final_message()`."""
    return client().beta.messages.stream(
        model=settings().model,
        max_tokens=max_tokens,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": effort},
        messages=[{"role": "user", "content": user}],
    )
