from __future__ import annotations

from sqlalchemy import text

from app.db import Base, create_engine_and_sessionmaker
from app.db.session import normalize_async_database_url


def test_normalize_database_url_adds_asyncpg() -> None:
    assert normalize_async_database_url("postgres://u:p@h/db") == (
        "postgresql+asyncpg://u:p@h/db"  # pragma: allowlist secret
    )
    assert normalize_async_database_url("postgresql://u:p@h/db") == (
        "postgresql+asyncpg://u:p@h/db"  # pragma: allowlist secret
    )
    neon_raw = (
        "postgresql://u:p@ep-test.neon.tech/neondb"  # pragma: allowlist secret
        "?sslmode=require&channel_binding=require"
    )
    neon_expected = "postgresql+asyncpg://u:p@ep-test.neon.tech/neondb?ssl=require"  # noqa: E501  # pragma: allowlist secret
    assert normalize_async_database_url(neon_raw) == neon_expected


async def test_metadata_creates_all_seven_tables() -> None:
    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_maker() as session:
            rows = await session.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            )
            tables = {r[0] for r in rows.fetchall()}
        assert {
            "shipments",
            "conversations",
            "messages",
            "timeline_events",
            "tms_outbox",
            "brand_config",
            "poll_state",
        }.issubset(tables)
    finally:
        await engine.dispose()
