from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from app.clock import default_clock
from app.config import get_settings
from app.db import create_engine_and_sessionmaker
from app.security import FieldCipher
from app.tms.ingest import ingest_ndr_event


async def seed_from_pack(pack_path: Path, limit: int) -> int:
    settings = get_settings()
    api_key = settings.tms_api_key or "seeded-demo-tenant-key"
    cipher = FieldCipher(settings.app_encryption_key)
    engine, session_maker = create_engine_and_sessionmaker(settings.database_url)
    inserted = 0

    try:
        async with session_maker() as session:
            with pack_path.open("r", encoding="utf-8") as fh:
                for idx, line in enumerate(fh):
                    if idx >= limit:
                        break
                    raw = json.loads(line)
                    _, created = await ingest_ndr_event(
                        session,
                        api_key=api_key,
                        raw_ndr=raw,
                        cipher=cipher,
                        clock=default_clock,
                        source="seed_pack",
                        is_seeded=True,
                    )
                    if created:
                        inserted += 1
            await session.commit()
    finally:
        await engine.dispose()
    return inserted


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed local DB with sample NDR events.")
    parser.add_argument("--pack", default="data/pack/ndr_events.jsonl")
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    count = asyncio.run(seed_from_pack(Path(args.pack), args.limit))
    print(f"Seeded {count} shipments (is_seeded=True).")


if __name__ == "__main__":
    main()
