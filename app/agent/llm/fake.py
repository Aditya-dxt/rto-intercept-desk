from __future__ import annotations

from typing import Any

from app.agent.llm.base import LLMParseOutput, LLMReplyOutput


class FakeLLMClient:
    """Deterministic LLM double for unit tests and offline/no-key execution."""

    def __init__(self, scripted_parses: list[LLMParseOutput] | None = None) -> None:
        self.scripted_parses = list(scripted_parses or [])
        self.captured_prompts: list[dict[str, Any]] = []

    async def parse_turn(
        self,
        *,
        masked_text: str,
        reason_code: str,
        current_state: str,
        preferred_language: str | None,
    ) -> LLMParseOutput:
        self.captured_prompts.append(
            {
                "kind": "parse_turn",
                "masked_text": masked_text,
                "reason_code": reason_code,
                "current_state": current_state,
                "preferred_language": preferred_language,
            }
        )
        if self.scripted_parses:
            return self.scripted_parses.pop(0)
        return LLMParseOutput(
            intent="unknown",
            language=preferred_language or "en",
            confidence=0.0,
            model="fake-llm",
        )

    async def compose_reply(
        self,
        *,
        instruction: str,
        language: str,
        brand: str,
        tone: str,
        fallback_text: str,
        masked_context: dict[str, Any],
    ) -> LLMReplyOutput:
        self.captured_prompts.append(
            {
                "kind": "compose_reply",
                "instruction": instruction,
                "language": language,
                "brand": brand,
                "tone": tone,
                "masked_context": masked_context,
            }
        )
        return LLMReplyOutput(text=fallback_text, model="fake-llm")
