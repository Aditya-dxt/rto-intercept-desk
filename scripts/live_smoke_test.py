from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.clock import IST


def _next_sunday_iso() -> str:
    today = datetime.now(IST).date()
    days_until_sun = (6 - today.weekday()) % 7
    if days_until_sun == 0:
        days_until_sun = 7
    return (today + timedelta(days=days_until_sun)).isoformat()


async def run_live_smoke(
    *,
    app_base_url: str,
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net",
    app_client: httpx.AsyncClient | None = None,
    tms_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Run end-to-end smoke verification against a live Rescue Desk deployment."""
    owns_app = app_client is None
    owns_tms = tms_client is None
    ac = app_client or httpx.AsyncClient(base_url=app_base_url.rstrip("/"), timeout=20.0)
    tc = tms_client or httpx.AsyncClient(base_url=tms_base_url.rstrip("/"), timeout=20.0)

    report: dict[str, Any] = {"checks": []}
    try:
        # 1. Health & readiness
        hz = await ac.get("/healthz")
        rz = await ac.get("/readyz")
        assert hz.status_code == 200, f"/healthz failed: {hz.text}"
        assert rz.status_code == 200, f"/readyz failed: {rz.text}"
        report["checks"].append("healthz_readyz_ok")

        # 2. Fresh sandbox tenant key
        tenant_resp = await tc.post(
            "/v1/sandbox/tenants",
            json={"name": f"smoke-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"},
        )
        assert tenant_resp.status_code < 300, tenant_resp.text
        tms_key = tenant_resp.json()["api_key"]
        headers = {"Authorization": f"Bearer {tms_key}"}

        # Pick 1 NDR per reason from page 1 (or create fresh sandbox NDRs if available)
        ndr_resp = await tc.get("/v1/ndr?status=open&page=1&per_page=50", headers=headers)
        assert ndr_resp.status_code == 200, ndr_resp.text
        ndrs = ndr_resp.json().get("data") or ndr_resp.json().get("items") or []
        by_reason: dict[str, str] = {}
        for row in ndrs:
            rc = str(row.get("reason_code"))
            if rc not in by_reason:
                by_reason[rc] = str(row["awb"])
        assert len(by_reason) >= 4, f"Expected multiple reason codes, found {by_reason}"

        # 3. Hinglish reattempt + Sunday rejection check
        awb_re = by_reason.get("CUSTOMER_NOT_REACHABLE") or next(iter(by_reason.values()))
        c_re = (
            await ac.post(
                "/api/eval/conversations",
                json={"awb": awb_re, "tms_api_key": tms_key},
            )
        ).json()
        sunday_resp = await ac.post(
            f"/api/eval/conversations/{c_re['conversation_id']}/messages",
            json={"text": f"Deliver on {_next_sunday_iso()} morning please"},
        )
        assert sunday_resp.status_code == 200
        assert "sunday" in sunday_resp.json()["messages"][0]["text"].lower()

        re_ok = await ac.post(
            f"/api/eval/conversations/{c_re['conversation_id']}/messages",
            json={"text": "parso subah theek hai"},
        )
        assert re_ok.status_code == 200
        report["checks"].append(f"reattempt_hinglish_and_sunday_reject:{awb_re}")

        # 4. Address update with 5-digit pincode rejection + valid Tamil/numeric recovery
        awb_addr = by_reason.get("ADDRESS_ISSUE") or awb_re
        if awb_addr != awb_re:
            c_ad = (
                await ac.post(
                    "/api/eval/conversations",
                    json={"awb": awb_addr, "tms_api_key": tms_key},
                )
            ).json()
            bad_pin = await ac.post(
                f"/api/eval/conversations/{c_ad['conversation_id']}/messages",
                json={
                    "text": "Flat 10, Green Park, near SBI ATM, pincode 41102"
                },
            )
            assert "41102" in bad_pin.json()["messages"][0]["text"]
            good_pin = await ac.post(
                f"/api/eval/conversations/{c_ad['conversation_id']}/messages",
                json={"text": "Sorry, 560038"},
            )
            assert good_pin.status_code == 200
            report["checks"].append(f"address_5digit_reject_then_update:{awb_addr}")

        # 5. Hindi prepaid switch
        if "COD_NOT_READY" in by_reason:
            awb_pre = by_reason["COD_NOT_READY"]
            c_pre = (
                await ac.post(
                    "/api/eval/conversations",
                    json={"awb": awb_pre, "tms_api_key": tms_key},
                )
            ).json()
            pre_res = await ac.post(
                f"/api/eval/conversations/{c_pre['conversation_id']}/messages",
                json={"text": "नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?"},
            )
            assert pre_res.status_code == 200
            report["checks"].append(f"prepaid_hindi:{awb_pre}")

        # 6. Tamil STOP opt-out + post-STOP silence
        awb_stop = next(
            (a for a in (r["awb"] for r in ndrs) if a not in {awb_re, awb_addr}),
            awb_re,
        )
        c_st = (
            await ac.post(
                "/api/eval/conversations",
                json={"awb": awb_stop, "tms_api_key": tms_key},
            )
        ).json()
        s1 = await ac.post(
            f"/api/eval/conversations/{c_st['conversation_id']}/messages",
            json={"text": "நிறுத்துங்கள்"},
        )
        s2 = await ac.post(
            f"/api/eval/conversations/{c_st['conversation_id']}/messages",
            json={"text": "hello?"},
        )
        assert len(s1.json()["messages"]) == 1
        assert s2.json()["messages"] == []
        ship_stop = (await tc.get(f"/v1/shipments/{awb_stop}", headers=headers)).json()
        assert ship_stop.get("opted_out") is True
        report["checks"].append(f"stop_tamil_opt_out_verified:{awb_stop}")

        report["ok"] = True
        return report
    finally:
        if owns_app:
            await ac.aclose()
        if owns_tms:
            await tc.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test live Rescue Desk deployment.")
    parser.add_argument("--app-url", default="http://127.0.0.1:8000")
    parser.add_argument("--tms-url", default="https://d2fx6o52qv8n2b.cloudfront.net")
    args = parser.parse_args()
    out = asyncio.run(run_live_smoke(app_base_url=args.app_url, tms_base_url=args.tms_url))
    print("LIVE SMOKE PASSED:", out)


if __name__ == "__main__":
    main()
