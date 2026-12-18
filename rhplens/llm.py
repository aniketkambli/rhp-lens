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


# Server-side refusal fallbacks exist only for these models; Haiku and older models reject the option.
_FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")


def _model_kwargs(effort: str) -> tuple[dict[str, Any], str]:
    """Model, effort (RHP_EFFORT overrides every call when set) and fallbacks where supported."""
    s = settings()
    kw: dict[str, Any] = {"model": s.model}
    if s.model in _FALLBACK_MODELS:
        kw.update(betas=[FALLBACK_BETA], fallbacks="default")
    return kw, (s.effort or effort)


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
    kw, effort = _model_kwargs(effort)
    response = client().beta.messages.create(
        **kw,
        max_tokens=max_tokens,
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
    kw, effort = _model_kwargs(effort)
    return client().beta.messages.stream(
        **kw,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": effort},
        messages=[{"role": "user", "content": user}],
    )
