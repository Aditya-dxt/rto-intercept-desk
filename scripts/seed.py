from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.clock import default_clock
from app.config import get_settings
from app.db import Shipment, create_engine_and_sessionmaker
from app.security import FieldCipher
from app.tms.ingest import ingest_ndr_event

# Fallback demo rows when data/pack/ndr_events.jsonl is absent (e.g. inside Docker).
BUILTIN_DEMO_NDRS: list[dict[str, Any]] = [
    {
        "ndr_id": "NDRDEMO001",
        "awb": "DLVDEMO1001",
        "brand": "Wakefit",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "courier_remark": "Phone switched off, no answer at door",
        "attempt_no": 2,
        "cod_amount": 399,
        "customer": {"name": "Kavya Sharma", "phone": "9167021521", "preferred_language": None},
        "address": {"line1": "108, Civil Lines", "city": "Mumbai", "pincode": "400013"},
        "items": [{"sku": "SKU8413", "name": "Pillow", "qty": 1}],
    },
    {
        "ndr_id": "NDRDEMO002",
        "awb": "DLVDEMO1002",
        "brand": "Bewakoof",
        "reason_code": "ADDRESS_ISSUE",
        "courier_remark": "House number missing",
        "attempt_no": 1,
        "cod_amount": 749,
        "customer": {"name": "Rohan Verma", "phone": "9215336851", "preferred_language": "en"},
        "address": {"line1": "Sector 21", "city": "Bengaluru", "pincode": "560038"},
        "items": [{"sku": "SKU1376", "name": "Oversized Tee", "qty": 1}],
    },
    {
        "ndr_id": "NDRDEMO003",
        "awb": "DLVDEMO1003",
        "brand": "boAt",
        "reason_code": "COD_NOT_READY",
        "courier_remark": "Customer requested online payment",
        "attempt_no": 1,
        "cod_amount": 999,
        "customer": {"name": "Ananya Iyer", "phone": "9358647758", "preferred_language": "hi"},
        "address": {"line1": "247, Sector 12", "city": "Delhi", "pincode": "110014"},
        "items": [{"sku": "SKU9087", "name": "Airdopes", "qty": 1}],
    },
    {
        "ndr_id": "NDRDEMO004",
        "awb": "DLVDEMO1004",
        "brand": "Mamaearth",
        "reason_code": "FUTURE_DELIVERY_REQUESTED",
        "courier_remark": "Customer travelling until tomorrow",
        "attempt_no": 1,
        "cod_amount": 549,
        "customer": {"name": "Karthik Raj", "phone": "9412983058", "preferred_language": "ta"},
        "address": {"line1": "19, RS Puram", "city": "Coimbatore", "pincode": "641012"},
        "items": [{"sku": "SKU7208", "name": "Face Wash", "qty": 2}],
    },
    {
        "ndr_id": "NDRDEMO005",
        "awb": "DLVDEMO1005",
        "brand": "Snitch",
        "reason_code": "CUSTOMER_REFUSED",
        "courier_remark": "Customer says not ordered",
        "attempt_no": 2,
        "cod_amount": 1299,
        "customer": {"name": "Arjun Mehta", "phone": "9811223344", "preferred_language": "en"},
        "address": {"line1": "B-17, Green Park", "city": "Pune", "pincode": "411021"},
        "items": [{"sku": "SKU4412", "name": "Linen Shirt", "qty": 1}],
    },
]


async def seed_from_pack(
    pack_path: Path, limit: int, *, only_if_empty: bool = False
) -> int:
    settings = get_settings()
    api_key = settings.tms_api_key or "seeded-demo-tenant-key"
    cipher = FieldCipher(settings.app_encryption_key)
    engine, session_maker = create_engine_and_sessionmaker(settings.database_url)
    inserted = 0

    try:
        async with session_maker() as session:
            if only_if_empty:
                existing_count = int(
                    (await session.execute(select(func.count()).select_from(Shipment))).scalar()
                    or 0
                )
                if existing_count > 0:
                    return 0

            if pack_path.exists():
                with pack_path.open("r", encoding="utf-8") as fh:
                    rows = [json.loads(line) for idx, line in enumerate(fh) if idx < limit]
            else:
                rows = BUILTIN_DEMO_NDRS[:limit]

            for raw in rows:
                _, created = await ingest_ndr_event(
                    session,
                    api_key=api_key,
                    raw_ndr=raw,
                    cipher=cipher,
                    clock=default_clock,
                    source="seed_pack" if pack_path.exists() else "seed_builtin",
                    is_seeded=True,
                )
                if created:
                    inserted += 1
            await session.commit()
    finally:
        await engine.dispose()
    return inserted


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed DB with sample NDR events.")
    parser.add_argument("--pack", default="data/pack/ndr_events.jsonl")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--only-if-empty", action="store_true")
    args = parser.parse_args()
    count = asyncio.run(
        seed_from_pack(Path(args.pack), args.limit, only_if_empty=args.only_if_empty)
    )
    print(f"Seeded {count} shipments (is_seeded=True).")


if __name__ == "__main__":
    main()
