from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.cost import WHATSAPP_UTILITY_CONVERSATION_INR
from app.db.models import Message, Shipment, TimelineEvent, TMSOutbox

RESCUED_OUTCOMES = frozenset({"reattempt", "address_update", "prepaid"})

METRIC_DEFINITIONS: dict[str, str] = {
    "contacted_rate": (
        "Shipments with at least one outbound message divided by total NDR shipments."
    ),
    "within_30m_sla": (
        "Contacted shipments where first_contact_at - ndr_attempted_at <= 30 minutes."
    ),
    "rescued_rate": (
        "Confirmed reattempt, address_update, or prepaid shipments whose TMS outbox write is done, "
        "divided by total shipments. RTO, opt-out, and abuse closures are excluded."
    ),
    "median_ttr_minutes": (
        "Median minutes from ndr_attempted_at to resolved_at across resolved shipments."
    ),
    "cost_per_rescued_inr": (
        "(Total LLM token cost + WhatsApp utility fee per contacted shipment) / rescued count."
    ),
    "estimated_savings_inr": "Rescued count * configured RTO freight midpoint (default ₹175).",
}


@dataclass(frozen=True)
class MetricsSnapshot:
    total_shipments: int
    contacted_count: int
    contacted_rate_pct: float
    within_30m_sla_count: int
    within_30m_sla_pct: float
    resolved_count: int
    rescued_count: int
    rescued_rate_pct: float
    median_ttr_minutes: float | None
    mean_ttr_minutes: float | None
    outcome_breakdown: dict[str, int]
    language_breakdown: dict[str, int]
    total_llm_cost_inr: float
    total_channel_cost_inr: float
    cost_per_rescued_inr: float | None
    estimated_savings_inr: float
    rto_freight_midpoint_inr: int
    clarifications_count: int
    guardrail_blocked_count: int
    definitions: dict[str, str]


async def compute_metrics(
    session: AsyncSession,
    *,
    rto_freight_midpoint_inr: int = 175,
) -> MetricsSnapshot:
    shipments = list((await session.execute(select(Shipment))).scalars().all())
    outbox_rows = list((await session.execute(select(TMSOutbox))).scalars().all())
    messages = list((await session.execute(select(Message))).scalars().all())
    events = list((await session.execute(select(TimelineEvent))).scalars().all())

    done_shipments: set[tuple[str, str]] = {
        (o.tenant_key_hash, o.awb) for o in outbox_rows if o.status == "done"
    }

    total = len(shipments)
    contacted = 0
    within_30m = 0
    resolved = 0
    rescued = 0
    ttr_mins: list[float] = []
    outcome_counts: dict[str, int] = {}
    lang_counts: dict[str, int] = {}

    for s in shipments:
        if s.first_contact_at is not None:
            contacted += 1
            diff_m = (s.first_contact_at - s.ndr_attempted_at).total_seconds() / 60.0
            if 0.0 <= diff_m <= 30.0:
                within_30m += 1

        if s.resolved_at is not None:
            resolved += 1
            ttr = max(0.0, (s.resolved_at - s.ndr_attempted_at).total_seconds() / 60.0)
            ttr_mins.append(ttr)

        out_key = s.outcome or s.status or "open"
        outcome_counts[out_key] = outcome_counts.get(out_key, 0) + 1

        lang_key = s.preferred_language or "unknown"
        lang_counts[lang_key] = lang_counts.get(lang_key, 0) + 1

        if (
            s.outcome in RESCUED_OUTCOMES
            and (s.tenant_key_hash, s.awb) in done_shipments
        ):
            rescued += 1

    llm_cost = 0.0
    for m in messages:
        usage: dict[str, Any] | None = m.llm_usage
        if usage and "cost_inr" in usage:
            llm_cost += float(usage["cost_inr"] or 0.0)

    channel_cost = round(contacted * WHATSAPP_UTILITY_CONVERSATION_INR, 4)
    total_cost = llm_cost + channel_cost
    cost_per_rescued = round(total_cost / rescued, 2) if rescued > 0 else None

    guardrail_blocks = sum(1 for e in events if e.type == "guardrail_blocked")
    clarifications = sum(
        1
        for e in events
        if e.type == "llm_parse" and str((e.payload or {}).get("intent", "")) == "unknown"
    )

    return MetricsSnapshot(
        total_shipments=total,
        contacted_count=contacted,
        contacted_rate_pct=round((contacted / total) * 100.0, 1) if total else 0.0,
        within_30m_sla_count=within_30m,
        within_30m_sla_pct=round((within_30m / contacted) * 100.0, 1) if contacted else 0.0,
        resolved_count=resolved,
        rescued_count=rescued,
        rescued_rate_pct=round((rescued / total) * 100.0, 1) if total else 0.0,
        median_ttr_minutes=round(median(ttr_mins), 1) if ttr_mins else None,
        mean_ttr_minutes=round(sum(ttr_mins) / len(ttr_mins), 1) if ttr_mins else None,
        outcome_breakdown=outcome_counts,
        language_breakdown=lang_counts,
        total_llm_cost_inr=round(llm_cost, 4),
        total_channel_cost_inr=channel_cost,
        cost_per_rescued_inr=cost_per_rescued,
        estimated_savings_inr=float(rescued * rto_freight_midpoint_inr),
        rto_freight_midpoint_inr=rto_freight_midpoint_inr,
        clarifications_count=clarifications,
        guardrail_blocked_count=guardrail_blocks,
        definitions=dict(METRIC_DEFINITIONS),
    )
