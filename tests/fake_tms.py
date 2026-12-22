from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse


@dataclass
class FakeTMSState:
    fail_500_prob: float = 0.0
    next_500_count: int = 0
    next_429_count: int = 0
    retry_after_seconds: int = 1
    drop_next_write_responses: int = 0
    unserviceable_pincodes: set[str] = field(default_factory=lambda: {"999999", "400000"})
    ndrs: dict[str, dict[str, Any]] = field(default_factory=dict)
    shipments: dict[str, dict[str, Any]] = field(default_factory=dict)
    bookings: list[dict[str, Any]] = field(default_factory=list)
    idempotency_cache: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    rng: random.Random = field(default_factory=lambda: random.Random(7))

    def seed_sample_ndr(self, awb: str = "DLVTEST1001") -> None:
        self.ndrs[awb] = {
            "ndr_id": f"NDR-{awb}",
            "awb": awb,
            "brand": "Bewakoof",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "courier_remark": "Phone switched off",
            "attempt_no": 1,
            "attempted_at": "2026-12-21T09:00:00.000Z",
            "payment_mode": "COD",
            "cod_amount": 599,
            "customer": {"name": "Rohan Verma", "phone": "9876543210", "preferred_language": "en"},
            "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
            "items": [{"sku": "SKU1", "name": "T-Shirt", "qty": 1}],
            "status": "open",
        }
        self.shipments[awb] = {
            "awb": awb,
            "brand": "Bewakoof",
            "status": "ndr_open",
            "payment_mode": "COD",
            "cod_amount": 599,
            "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
            "next_attempt": None,
            "opted_out": False,
            "timeline": [
                {
                    "at": "2026-12-21T09:00:00.000Z",
                    "event": "DELIVERY_FAILED",
                    "detail": "CUSTOMER_NOT_REACHABLE",
                }
            ],
        }


def create_fake_tms_app(state: FakeTMSState | None = None) -> tuple[FastAPI, FakeTMSState]:
    st = state or FakeTMSState()
    app = FastAPI(title="Fake Dellivery TMS")

    @app.middleware("http")
    async def fault_injector(request: Request, call_next: Any) -> Any:
        if st.next_429_count > 0:
            st.next_429_count -= 1
            return JSONResponse(
                status_code=429,
                content={"error": "rate_limited"},
                headers={"Retry-After": str(st.retry_after_seconds)},
            )
        if st.next_500_count > 0:
            st.next_500_count -= 1
            return JSONResponse(status_code=500, content={"error": "injected_500"})
        if st.fail_500_prob > 0 and st.rng.random() < st.fail_500_prob:
            return JSONResponse(status_code=500, content={"error": "probabilistic_500"})
        return await call_next(request)

    def _require_auth(authorization: str | None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="missing bearer key")
        return authorization.removeprefix("Bearer ").strip()

    @app.get("/v1/ndr")
    async def list_ndr(
        status: str = Query(default="open"),
        page: int = Query(default=1, ge=1),
        per_page: int = Query(default=50, ge=1, le=50),
        awb: str | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_auth(authorization)
        if awb is not None:
            item = st.ndrs.get(awb)
            data = [item] if item else []
            return {"data": data, "page": 1, "per_page": 1, "total": len(data), "next_page": None}
        matching = [n for n in st.ndrs.values() if n.get("status", "open") == status]
        start = (page - 1) * per_page
        chunk = matching[start : start + per_page]
        next_page = page + 1 if (start + per_page) < len(matching) else None
        return {
            "data": chunk,
            "page": page,
            "per_page": per_page,
            "total": len(matching),
            "next_page": next_page,
        }

    @app.get("/v1/shipments/{awb}")
    async def get_shipment(
        awb: str, authorization: str | None = Header(default=None)
    ) -> dict[str, Any]:
        _require_auth(authorization)
        ship = st.shipments.get(awb)
        if ship is None:
            raise HTTPException(status_code=404, detail="shipment not found")
        return ship

    @app.get("/v1/pincodes/{pincode}")
    async def check_pincode(
        pincode: str, authorization: str | None = Header(default=None)
    ) -> dict[str, Any]:
        _require_auth(authorization)
        serviceable = (
            len(pincode) == 6 and pincode.isdigit() and pincode not in st.unserviceable_pincodes
        )
        return {"pincode": pincode, "serviceable": serviceable}

    def _apply_write(
        awb: str,
        action: str,
        payload: dict[str, Any],
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        if awb not in st.shipments:
            raise HTTPException(status_code=404, detail="shipment not found")

        if idempotency_key:
            cache_key = (awb, idempotency_key)
            if cache_key in st.idempotency_cache:
                cached = st.idempotency_cache[cache_key]
                if st.drop_next_write_responses > 0:
                    st.drop_next_write_responses -= 1
                    raise httpx.RemoteProtocolError("dropped cached write response")
                return cached

        # Apply the write (and double-book if idempotency_key is absent!)
        booking = {
            "awb": awb,
            "action": action,
            "payload": payload,
            "idempotency_key": idempotency_key,
        }
        st.bookings.append(booking)
        event_map = {
            "reattempt": "REATTEMPT_SCHEDULED",
            "address": "ADDRESS_UPDATED",
            "payment_mode": "PAYMENT_MODE_PREPAID",
            "rto": "RTO_CONFIRMED",
            "opt_out": "OPTED_OUT",
        }
        st.shipments[awb]["status"] = f"{action}_done"
        if action == "opt_out":
            st.shipments[awb]["opted_out"] = True
        st.shipments[awb]["timeline"].append(
            {
                "at": "2026-12-22T12:00:00.000Z",
                "event": event_map.get(action, action),
                "detail": payload,
            }
        )
        if awb in st.ndrs:
            st.ndrs[awb]["status"] = "closed"

        result = {"ok": True, "awb": awb, "action": action, "booking_count": len(st.bookings)}
        if idempotency_key:
            st.idempotency_cache[(awb, idempotency_key)] = result

        if st.drop_next_write_responses > 0:
            st.drop_next_write_responses -= 1
            raise httpx.RemoteProtocolError("simulated dropped response after write succeeded")
        return result

    @app.post("/v1/shipments/{awb}/reattempt")
    async def reattempt(
        awb: str,
        payload: dict[str, Any],
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        _require_auth(authorization)
        return _apply_write(awb, "reattempt", payload, idempotency_key)

    @app.post("/v1/shipments/{awb}/address")
    async def address(
        awb: str,
        payload: dict[str, Any],
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        _require_auth(authorization)
        pin = str(payload.get("pincode", ""))
        if pin in st.unserviceable_pincodes or len(pin) != 6 or not pin.isdigit():
            raise HTTPException(status_code=422, detail="unserviceable pincode")
        return _apply_write(awb, "address", payload, idempotency_key)

    @app.post("/v1/shipments/{awb}/payment-mode")
    async def payment_mode(
        awb: str,
        payload: dict[str, Any],
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        _require_auth(authorization)
        return _apply_write(awb, "payment_mode", payload, idempotency_key)

    @app.post("/v1/shipments/{awb}/rto")
    async def rto(
        awb: str,
        payload: dict[str, Any],
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        _require_auth(authorization)
        return _apply_write(awb, "rto", payload, idempotency_key)

    @app.post("/v1/shipments/{awb}/opt-out")
    async def opt_out(
        awb: str,
        payload: dict[str, Any],
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        _require_auth(authorization)
        return _apply_write(awb, "opt_out", payload, idempotency_key)

    return app, st
