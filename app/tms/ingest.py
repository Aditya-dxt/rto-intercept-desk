from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import IST, Clock, default_clock
from app.db.models import BrandConfig, Shipment
from app.security import FieldCipher, mask_phone
from app.timeline import TimelineActor, TimelineType, record_timeline_event


def tenant_hash(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def _parse_iso_dt(value: str | None, clock: Clock) -> datetime:
    if not value:
        return clock.now_ist()
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except ValueError:
        return clock.now_ist()


async def ensure_brand_config(
    session: AsyncSession, brand: str, clock: Clock = default_clock
) -> BrandConfig:
    existing = await session.get(BrandConfig, brand)
    if existing is not None:
        return existing
    cfg = BrandConfig(
        brand=brand,
        tone="casual",
        allow_prepaid=True,
        allow_address_update=True,
        languages=["en", "hinglish", "hi", "ta"],
        sender_name=f"{brand} Support",
        updated_at=clock.now_ist(),
    )
    session.add(cfg)
    await session.flush()
    return cfg


async def ingest_ndr_event(
    session: AsyncSession,
    *,
    api_key: str,
    raw_ndr: dict[str, Any],
    cipher: FieldCipher,
    clock: Clock = default_clock,
    source: str = "poller",
    is_seeded: bool = False,
) -> tuple[Shipment, bool]:
    """Idempotently persist an NDR event (from poller, webhook, eval hook, or seed)."""
    t_hash = tenant_hash(api_key)
    awb = str(raw_ndr["awb"])
    ndr_id = str(raw_ndr["ndr_id"])

    existing = await session.get(Shipment, (t_hash, awb))
    if existing is not None:
        return existing, False

    by_ndr = await session.execute(
        select(Shipment).where(
            Shipment.tenant_key_hash == t_hash,
            Shipment.ndr_id == ndr_id,
        )
    )
    dup = by_ndr.scalar_one_or_none()
    if dup is not None:
        return dup, False

    now = clock.now_ist()
    customer = raw_ndr.get("customer") or {}
    phone_raw = str(customer.get("phone") or "")
    address = raw_ndr.get("address") or {}
    items = raw_ndr.get("items") or []
    brand = str(raw_ndr.get("brand") or "Dellivery")

    await ensure_brand_config(session, brand, clock=clock)

    shipment = Shipment(
        tenant_key_hash=t_hash,
        awb=awb,
        tenant_key_enc=cipher.encrypt(api_key),
        ndr_id=ndr_id,
        brand=brand,
        reason_code=str(raw_ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE"),
        attempt_no=int(raw_ndr.get("attempt_no") or 1),
        courier_remark=str(raw_ndr.get("courier_remark") or ""),
        cod_amount=int(raw_ndr.get("cod_amount") or 0),
        customer_name=str(customer.get("name") or "Customer"),
        phone_enc=cipher.encrypt(phone_raw),
        phone_masked=mask_phone(phone_raw),
        preferred_language=customer.get("preferred_language"),
        address_json=address,
        items_json=items,
        ndr_attempted_at=_parse_iso_dt(raw_ndr.get("attempted_at"), clock),
        status="open",
        outcome=None,
        opted_out=False,
        escalated=False,
        taken_over_by=None,
        is_seeded=is_seeded,
        created_at=now,
        updated_at=now,
    )
    session.add(shipment)
    await session.flush()

    await record_timeline_event(
        session,
        tenant_key_hash=t_hash,
        awb=awb,
        event_type=TimelineType.NDR_INGESTED,
        actor=TimelineActor.SYSTEM,
        payload={
            "ndr_id": ndr_id,
            "reason_code": shipment.reason_code,
            "attempt_no": shipment.attempt_no,
            "source": source,
            "is_seeded": is_seeded,
        },
        clock=clock,
    )
    return shipment, True
