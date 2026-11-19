"""DeepSeek chat client (OpenAI-compatible) with retries, thinking toggle and cost accounting.

Notes from the DeepSeek docs:
- Thinking mode is ON by default, so we always send thinking enabled/disabled explicitly.
- With `tools` and thinking on, every earlier assistant `reasoning_content` must be sent back
  (else HTTP 400). We store assistant messages verbatim, including reasoning_content.
- Prefix caching is automatic; usage reports prompt_cache_hit_tokens / prompt_cache_miss_tokens.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, RateLimitError

from ..config import Price, RoleModel, Settings
from .cost import Ledger, Usage, usage_from_response

log = logging.getLogger(__name__)


@dataclass
class Reply:
    message: dict          # assistant message, ready to append to history
    usage: Usage
    finish_reason: str


def _message_to_dict(msg) -> dict:
    d: dict = {"role": "assistant", "content": msg.content or ""}
    reasoning = getattr(msg, "reasoning_content", None)
    if reasoning is None and getattr(msg, "model_extra", None):
        reasoning = msg.model_extra.get("reasoning_content")
    if reasoning:
        d["reasoning_content"] = reasoning
    if msg.tool_calls:
        d["tool_calls"] = [
            {"id": tc.id, "type": "function",
             "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
            for tc in msg.tool_calls
        ]
    return d


class LLM:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = AsyncOpenAI(api_key=settings.deepseek_api_key, base_url=settings.base_url,
                                  max_retries=0, timeout=600)
        self.sem = asyncio.Semaphore(settings.concurrency.llm_calls)

    def price(self, model: str) -> Price:
        return self.settings.prices.get(model) or self.settings.prices["deepseek-v4-pro"]

    async def chat(self, role: RoleModel, messages: list[dict], ledger: Ledger,
                   tools: list[dict] | None = None, max_tokens: int = 8192,
                   thinking: bool | None = None) -> Reply:
        ledger.check()
        think = role.thinking if thinking is None else thinking
        kwargs: dict = {
            "model": role.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "extra_body": {"thinking": {"type": "enabled" if think else "disabled"}},
        }
        if tools:
            kwargs["tools"] = tools
        if not think:
            kwargs["temperature"] = 0.3

        delay = 2.0
        for attempt in range(6):
            try:
                async with self.sem:
                    resp = await self.client.chat.completions.create(**kwargs)
                break
            except (RateLimitError, APIConnectionError) as e:
                log.warning("LLM transient error (%s), retry in %.0fs", type(e).__name__, delay)
            except APIStatusError as e:
                if e.status_code < 500:
                    raise
                log.warning("LLM server error %s, retry in %.0fs", e.status_code, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)
        else:
            raise RuntimeError("LLM request failed after retries")

        usage = usage_from_response(resp.usage, self.price(role.model))
        ledger.charge(usage)
        if not resp.choices:
            raise RuntimeError("LLM returned no choices")
        choice = resp.choices[0]
        return Reply(_message_to_dict(choice.message), usage, choice.finish_reason or "")
