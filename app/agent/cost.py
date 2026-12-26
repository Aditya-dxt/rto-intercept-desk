from __future__ import annotations

from dataclasses import dataclass

# Approximate INR pricing per 1M tokens (1 USD ~ 85 INR; configurable for reporting).
USD_TO_INR = 85.0
MODEL_PRICES_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.5-flash": (0.15, 0.60),
    "fake-llm": (0.0, 0.0),
}
WHATSAPP_UTILITY_CONVERSATION_INR = 0.35


@dataclass(frozen=True)
class UsageCost:
    tokens_in: int
    tokens_out: int
    model: str
    llm_cost_inr: float


def compute_llm_cost_inr(model: str, tokens_in: int, tokens_out: int) -> float:
    in_usd, out_usd = MODEL_PRICES_USD_PER_1M.get(model, (0.15, 0.60))
    usd = (tokens_in / 1_000_000.0) * in_usd + (tokens_out / 1_000_000.0) * out_usd
    return round(usd * USD_TO_INR, 6)
