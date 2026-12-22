from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock, default_clock
from app.db.models import PollState
from app.security import FieldCipher
from app.tms.client import TMSClient
from app.tms.ingest import ingest_ndr_event, tenant_hash


@dataclass
class PollResult:
    pages_fetched: int
    ingested_count: int
    completed_full_sync: bool
    next_page: int


async def poll_ndr_pages(
    session_maker: async_sessionmaker[AsyncSession],
    tms_client: TMSClient,
    *,
    api_key: str,
    cipher: FieldCipher,
    clock: Clock = default_clock,
    max_pages_per_tick: int = 5,
    per_page: int = 50,
) -> PollResult:
    """Resumable paginated poller that yields budget to high-priority writes."""
    t_hash = tenant_hash(api_key)
    pages_fetched = 0
    ingested_count = 0
    completed_full_sync = False

    async with session_maker() as session:
        state = await session.get(PollState, t_hash)
        if state is None:
            state = PollState(
                tenant_key_hash=t_hash,
                last_full_sync_at=None,
                last_page=1,
                counters={"total_ingested": 0, "total_pages": 0},
                updated_at=clock.now_ist(),
            )
            session.add(state)
            await session.flush()

        current_page = max(1, state.last_page)
        for _ in range(max_pages_per_tick):
            resp = await tms_client.list_ndr_page(
                api_key, status="open", page=current_page, per_page=per_page
            )
            pages_fetched += 1
            items = resp.get("data") or resp.get("items") or []
            for raw_ndr in items:
                _, created = await ingest_ndr_event(
                    session,
                    api_key=api_key,
                    raw_ndr=raw_ndr,
                    cipher=cipher,
                    clock=clock,
                    source="poller",
                )
                if created:
                    ingested_count += 1

            next_page = resp.get("next_page")
            if next_page is None:
                current_page = 1
                state.last_full_sync_at = clock.now_ist()
                completed_full_sync = True
                break
            current_page = int(next_page)

        counters = dict(state.counters or {})
        counters["total_ingested"] = int(counters.get("total_ingested", 0)) + ingested_count
        counters["total_pages"] = int(counters.get("total_pages", 0)) + pages_fetched
        state.last_page = current_page
        state.counters = counters
        state.updated_at = clock.now_ist()
        await session.commit()

    return PollResult(
        pages_fetched=pages_fetched,
        ingested_count=ingested_count,
        completed_full_sync=completed_full_sync,
        next_page=current_page,
    )
