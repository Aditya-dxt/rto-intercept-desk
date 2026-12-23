from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class LLMParseOutput:
    intent: str = "unknown"
    language: str = "en"
    relative_day: int | None = None
    weekday: str | None = None
    slot: str | None = None
    address_fields: dict[str, str | None] = field(default_factory=dict)
    pincode: str | None = None
    confidence: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    model: str = "fake-llm"
    cost_inr: float = 0.0


@dataclass(frozen=True)
class LLMReplyOutput:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    model: str = "fake-llm"
    cost_inr: float = 0.0


class LLMClient(Protocol):
    async def parse_turn(
        self,
        *,
        masked_text: str,
        reason_code: str,
        current_state: str,
        preferred_language: str | None,
    ) -> LLMParseOutput: ...

    async def compose_reply(
        self,
        *,
        instruction: str,
        language: str,
        brand: str,
        tone: str,
        fallback_text: str,
        masked_context: dict[str, Any],
    ) -> LLMReplyOutput: ...
