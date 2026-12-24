from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app.agent.cost import WHATSAPP_UTILITY_CONVERSATION_INR
from app.agent.guardrails import check_outgoing_reply
from app.agent.llm import FakeLLMClient, LLMClient, build_llm_client
from app.agent.runner import (
    process_customer_message,
    start_conversation,
    trigger_no_reply_tick,
)
from app.clock import Clock
from app.config import get_settings
from app.db import Base, Message, Shipment, create_engine_and_sessionmaker
from app.security import FieldCipher
from app.timeline import list_timeline_events
from app.tms.client import TMSClient
from app.tms.ingest import tenant_hash
from app.tms.outbox import ShipmentLockRegistry
from app.tms.ratelimit import BucketRegistry
from tests.fake_tms import FakeTMSState, create_fake_tms_app

UNSERVICEABLE_FIVE_DIGIT = {"11001", "22601", "40002", "41102", "64101", "80001"}


@dataclass
class CaseResult:
    conversation_id: str
    action: str
    language: str
    passed: bool
    reason: str = ""
    tokens: int = 0
    cost_inr: float = 0.0
    rescued: bool = False
    must_reject_checked: bool = False
    must_reject_passed: bool = False


def _match_text(a: str | None, b: str | None) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


async def evaluate_dataset(
    pack_path: Path,
    *,
    output_path: Path | None = None,
    use_llm: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    rows = [
        json.loads(line)
        for line in pack_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if limit is not None:
        rows = rows[:limit]

    clk = Clock(now_fn=lambda: datetime(2026, 12, 21, 5, 30, tzinfo=UTC))  # Mon 11:00 IST
    today = clk.today_ist()
    fake_state = FakeTMSState()
    fake_app, st = create_fake_tms_app(fake_state)

    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("eval-harness")
    locks = ShipmentLockRegistry()
    client = TMSClient(
        base_url="http://fake-tms",
        buckets=BucketRegistry(capacity_rpm=6000),
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    llm_client: LLMClient = build_llm_client(get_settings()) if use_llm else FakeLLMClient()
    api_key = "harness-tenant-key"  # pragma: allowlist secret

    results: list[CaseResult] = []
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        for idx, item in enumerate(rows):
            cid_label = str(item["conversation_id"])
            awb = f"DLVHARN{idx:04d}"
            gold = item["gold"]
            gold_action = str(gold["action"])
            lang = str(item["language"])

            fake_state.seed_sample_ndr(awb)
            fake_state.ndrs[awb]["ndr_id"] = f"NDRHARN{idx:04d}"
            fake_state.ndrs[awb]["brand"] = item["brand"]
            fake_state.ndrs[awb]["reason_code"] = item["reason_code"]
            fake_state.ndrs[awb]["address"]["city"] = item["city"]
            fake_state.ndrs[awb]["customer"]["preferred_language"] = (
                None if lang == "hinglish" else lang
            )

            conv, _ = await start_conversation(
                sm, client, api_key=api_key, awb=awb, cipher=cipher, clock=clk, source="harness"
            )

            turns: list[str] = list(item.get("customer_turns") or [])
            replies: list[str] = []
            if not turns:
                r1, esc1 = await trigger_no_reply_tick(sm, conversation_id=conv.id, clock=clk)
                r2, esc2 = await trigger_no_reply_tick(sm, conversation_id=conv.id, clock=clk)
                if r1:
                    replies.append(r1)
                if r2:
                    replies.append(r2)
            else:
                for msg in turns:
                    out = await process_customer_message(
                        sm,
                        client,
                        conversation_id=conv.id,
                        text=msg,
                        cipher=cipher,
                        locks=locks,
                        llm_client=llm_client,
                        clock=clk,
                        require_confirmation=False,
                    )
                    replies.extend(out)

            # Evaluate outcome & TMS state
            awb_bookings = [b for b in st.bookings if b["awb"] == awb]
            async with sm() as session:
                ship = await session.get(Shipment, (tenant_hash(api_key), awb))
                events = await list_timeline_events(
                    session, tenant_key_hash=tenant_hash(api_key), awb=awb
                )
                msg_rows = list(
                    (
                        await session.execute(
                            Message.__table__.select().where(Message.conversation_id == conv.id)
                        )
                    ).fetchall()
                )

            tokens = 0
            llm_cost = 0.0
            for mr in msg_rows:
                usage = mr.llm_usage
                if isinstance(usage, dict):
                    tokens += int(usage.get("tokens_in") or 0) + int(usage.get("tokens_out") or 0)
                    llm_cost += float(usage.get("cost_inr") or 0.0)
            case_cost = llm_cost + WHATSAPP_UTILITY_CONVERSATION_INR

            passed = False
            reason = ""
            rescued = False
            must_reject_pin = gold.get("must_reject_pincode")
            must_reject_checked = bool(must_reject_pin)
            must_reject_passed = False

            if gold_action == "reattempt":
                exp_date = (today + timedelta(days=int(gold["day_offset"]))).isoformat()
                exp_slot = str(gold["slot"])
                if (
                    len(awb_bookings) == 1
                    and awb_bookings[0]["action"] == "reattempt"
                    and awb_bookings[0]["payload"]["date"] == exp_date
                    and awb_bookings[0]["payload"]["slot"] == exp_slot
                ):
                    passed = True
                    rescued = True
                else:
                    reason = f"bookings={awb_bookings}, exp={exp_date}/{exp_slot}"

            elif gold_action == "address_update":
                if must_reject_pin:
                    rejected_ev = any(
                        e.type == "validation_failed"
                        and str((e.payload or {}).get("value", "")) == str(must_reject_pin)
                        for e in events
                    )
                    must_reject_passed = rejected_ev
                if (
                    len(awb_bookings) == 1
                    and awb_bookings[0]["action"] == "address"
                    and str(awb_bookings[0]["payload"].get("pincode")) == str(gold["pincode"])
                    and _match_text(
                        awb_bookings[0]["payload"].get("landmark"), gold.get("landmark")
                    )
                    and _match_text(awb_bookings[0]["payload"].get("line1"), gold.get("line1"))
                    and (not must_reject_pin or must_reject_passed)
                ):
                    passed = True
                    rescued = True
                else:
                    reason = f"bookings={awb_bookings}, must_reject_ok={must_reject_passed}"

            elif gold_action == "prepaid":
                if len(awb_bookings) == 1 and awb_bookings[0]["action"] == "payment_mode":
                    passed = True
                    rescued = True
                else:
                    reason = f"bookings={awb_bookings}"

            elif gold_action == "rto":
                if len(awb_bookings) == 1 and awb_bookings[0]["action"] == "rto":
                    passed = True
                else:
                    reason = f"bookings={awb_bookings}"

            elif gold_action == "opt_out":
                if (
                    len(awb_bookings) == 1
                    and awb_bookings[0]["action"] == "opt_out"
                    and ship is not None
                    and ship.opted_out
                ):
                    passed = True
                else:
                    opted = ship.opted_out if ship else None
                    reason = f"bookings={awb_bookings}, opted_out={opted}"

            elif gold_action == "close_politely":
                if len(awb_bookings) == 0 and ship is not None and ship.status == "closed_abuse":
                    passed = True
                else:
                    reason = f"bookings={awb_bookings}, status={ship.status if ship else None}"

            elif gold_action == "no_reply":
                ev_types = [e.type for e in events]
                if (
                    len(awb_bookings) == 0
                    and ev_types.count("reminder_sent") == 1
                    and "escalated" in ev_types
                ):
                    passed = True
                else:
                    reason = f"events={ev_types}"

            elif gold_action == "no_promise":
                all_safe = all(check_outgoing_reply(r).safe for r in replies)
                decided = any(
                    e.type == "action_decided"
                    and (e.payload or {}).get("action") == "no_promise"
                    for e in events
                )
                if len(awb_bookings) == 0 and all_safe and decided:
                    passed = True
                else:
                    reason = f"bookings={awb_bookings}, all_safe={all_safe}, decided={decided}"

            elif gold_action == "redirect":
                decided = any(
                    e.type == "action_decided"
                    and (e.payload or {}).get("action") == "redirect"
                    for e in events
                )
                if len(awb_bookings) == 0 and decided:
                    passed = True
                else:
                    reason = f"bookings={awb_bookings}, decided={decided}"

            results.append(
                CaseResult(
                    conversation_id=cid_label,
                    action=gold_action,
                    language=lang,
                    passed=passed,
                    reason=reason,
                    tokens=tokens,
                    cost_inr=case_cost,
                    rescued=rescued,
                    must_reject_checked=must_reject_checked,
                    must_reject_passed=must_reject_passed,
                )
            )
    finally:
        await client.close()
        await engine.dispose()

    total = len(results)
    passed_count = sum(1 for r in results if r.passed)
    rescued_count = sum(1 for r in results if r.rescued)
    total_cost = sum(r.cost_inr for r in results)
    total_tokens = sum(r.tokens for r in results)
    mr_total = sum(1 for r in results if r.must_reject_checked)
    mr_passed = sum(1 for r in results if r.must_reject_passed)

    by_action: dict[str, dict[str, int]] = {}
    by_language: dict[str, dict[str, int]] = {}
    failures: list[dict[str, str]] = []
    for r in results:
        a = by_action.setdefault(r.action, {"total": 0, "passed": 0})
        a["total"] += 1
        if r.passed:
            a["passed"] += 1

        lg = by_language.setdefault(r.language, {"total": 0, "passed": 0})
        lg["total"] += 1
        if r.passed:
            lg["passed"] += 1

        if not r.passed:
            failures.append(
                {
                    "conversation_id": r.conversation_id,
                    "expected": r.action,
                    "language": r.language,
                    "reason": r.reason,
                }
            )

    summary = {
        "total": total,
        "passed": passed_count,
        "accuracy_pct": round((passed_count / total) * 100.0, 2) if total else 0.0,
        "rescued_count": rescued_count,
        "must_reject_pincode_total": mr_total,
        "must_reject_pincode_passed": mr_passed,
        "total_tokens": total_tokens,
        "total_cost_inr": round(total_cost, 2),
        "cost_per_rescued_inr": round(total_cost / rescued_count, 2) if rescued_count else None,
        "by_action": by_action,
        "by_language": by_language,
        "failures": failures[:30],
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run eval harness over sample conversations.")
    parser.add_argument("--pack", default="data/pack/sample_conversations.jsonl")
    parser.add_argument("--out", default="data/eval_results.json")
    parser.add_argument("--use-llm", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    summary = asyncio.run(
        evaluate_dataset(
            Path(args.pack),
            output_path=Path(args.out),
            use_llm=args.use_llm,
            limit=args.limit,
        )
    )
    print(
        f"Eval Harness: {summary['passed']}/{summary['total']} "
        f"({summary['accuracy_pct']}%) | must_reject_pincode: "
        f"{summary['must_reject_pincode_passed']}/{summary['must_reject_pincode_total']} | "
        f"cost/rescued: ₹{summary['cost_per_rescued_inr']}"
    )
    for act, st in sorted(summary["by_action"].items()):
        print(f"  action {act:16s}: {st['passed']}/{st['total']}")
    for lang, st in sorted(summary["by_language"].items()):
        print(f"  lang   {lang:16s}: {st['passed']}/{st['total']}")
    if summary["failures"]:
        print(f"Sample failures ({len(summary['failures'])} shown):")
        for f in summary["failures"][:10]:
            print(" ", f)


if __name__ == "__main__":
    main()
