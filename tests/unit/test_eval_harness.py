from __future__ import annotations

import json
from pathlib import Path

from scripts.eval_harness import evaluate_dataset


async def test_eval_harness_runs_end_to_end_on_mini_sample(tmp_path: Path) -> None:
    pack = tmp_path / "mini.jsonl"
    out = tmp_path / "eval_results.json"
    rows = [
        {
            "conversation_id": "M1",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "language": "hinglish",
            "city": "Mumbai",
            "brand": "Bewakoof",
            "customer_turns": ["parso subah theek hai", "Haan sahi hai"],
            "gold": {"action": "reattempt", "day_offset": 2, "slot": "morning"},
        },
        {
            "conversation_id": "M2",
            "reason_code": "ADDRESS_ISSUE",
            "language": "en",
            "city": "Pune",
            "brand": "Snitch",
            "customer_turns": [
                "Flat 10, Oak Apt, near SBI ATM, pincode 41102",
                "Sorry 411021",
            ],
            "gold": {
                "action": "address_update",
                "line1": "Flat 10, Oak Apt",
                "landmark": "SBI ATM",
                "pincode": "411021",
                "must_reject_pincode": "41102",
            },
        },
    ]
    pack.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    summary = await evaluate_dataset(pack, output_path=out)
    assert summary["total"] == 2
    assert summary["passed"] == 2
    assert summary["must_reject_pincode_passed"] == 1
    assert out.exists()
