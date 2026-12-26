from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def normalize_async_database_url(url: str) -> str:
    """Normalize provider Postgres URLs (e.g. Neon/Render/Railway) for SQLAlchemy + asyncpg."""
    normalized = url.strip()
    if normalized.startswith("postgres://"):
        normalized = normalized.replace("postgres://", "postgresql+asyncpg://", 1)
    elif normalized.startswith("postgresql://"):
        normalized = normalized.replace("postgresql://", "postgresql+asyncpg://", 1)

    if not normalized.startswith("postgresql+asyncpg://"):
        return normalized

    parts = urlsplit(normalized)
    if not parts.query:
        return normalized

    params = parse_qsl(parts.query, keep_blank_values=True)
    has_ssl = any(k == "ssl" for k, _ in params)
    cleaned: list[tuple[str, str]] = []
    for k, v in params:
        if k == "channel_binding":
            continue
        if k == "sslmode":
            if not has_ssl and v in {"require", "verify-ca", "verify-full"}:
                cleaned.append(("ssl", "require"))
                has_ssl = True
            elif not has_ssl and v == "disable":
                cleaned.append(("ssl", "disable"))
                has_ssl = True
            continue
        cleaned.append((k, v))

    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(cleaned), parts.fragment))


def create_engine_and_sessionmaker(
    database_url: str,
    *,
    echo: bool = False,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    url = normalize_async_database_url(database_url)
    engine = create_async_engine(url, echo=echo, pool_pre_ping=True)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, session_maker
