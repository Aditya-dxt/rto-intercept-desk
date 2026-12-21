from __future__ import annotations

from datetime import UTC, date, datetime

import httpx
import respx

from app.clock import Clock
from app.tms.client import TMSClient


def _clock() -> Clock:
    return Clock(now_fn=lambda: datetime(2026, 12, 21, 9, 0, tzinfo=UTC))


async def test_pincode_check_uses_short_ttl_cache() -> None:
    fake_now = [50.0]
    client = TMSClient(
        base_url="https://tms.example",
        clock=_clock(),
        pincode_cache_ttl_seconds=300.0,
        monotonic_fn=lambda: fake_now[0],
    )
    try:
        with respx.mock(base_url="https://tms.example") as mock:
            route = mock.get("/v1/pincodes/560038").mock(
                return_value=httpx.Response(200, json={"pincode": "560038", "serviceable": True})
            )
            first = await client.check_pincode("k1", "560038")
            second = await client.check_pincode("k1", "560038")
            assert first["serviceable"] is True
            assert second["serviceable"] is True
            assert route.call_count == 1

            fake_now[0] += 301.0
            await client.check_pincode("k1", "560038")
            assert route.call_count == 2
    finally:
        await client.close()


async def test_all_write_endpoints_send_idempotency_key_header() -> None:
    client = TMSClient(base_url="https://tms.example", clock=_clock())
    try:
        with respx.mock(base_url="https://tms.example") as mock:
            mock.get("/v1/pincodes/560038").mock(
                return_value=httpx.Response(200, json={"serviceable": True})
            )
            r_reattempt = mock.post("/v1/shipments/AWB1/reattempt").mock(
                return_value=httpx.Response(200, json={"ok": True})
            )
            r_addr = mock.post("/v1/shipments/AWB1/address").mock(
                return_value=httpx.Response(200, json={"ok": True})
            )
            r_prepaid = mock.post("/v1/shipments/AWB1/payment-mode").mock(
                return_value=httpx.Response(200, json={"ok": True})
            )
            r_rto = mock.post("/v1/shipments/AWB1/rto").mock(
                return_value=httpx.Response(200, json={"ok": True})
            )
            r_opt = mock.post("/v1/shipments/AWB1/opt-out").mock(
                return_value=httpx.Response(200, json={"ok": True})
            )

            await client.schedule_reattempt(
                "k1", "AWB1", target_date=date(2026, 12, 22), slot="morning"
            )
            await client.update_address(
                "k1", "AWB1", line1="Flat 10", landmark="ATM", city="Bengaluru", pincode="560038"
            )
            await client.switch_prepaid("k1", "AWB1")
            await client.mark_rto("k1", "AWB1", reason="customer_refused")
            await client.opt_out("k1", "AWB1")

            for route in (r_reattempt, r_addr, r_prepaid, r_rto, r_opt):
                assert route.called
                req = route.calls[0].request
                assert "Idempotency-Key" in req.headers
                assert len(req.headers["Idempotency-Key"]) > 10
    finally:
        await client.close()
