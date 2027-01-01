"""One small connection pool per app instance."""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

from .config import get_settings

_pool: asyncpg.Pool | None = None


class DatabaseNotConfigured(RuntimeError):
    pass


def clean_dsn(dsn: str) -> str:
    """Neon adds channel_binding to its links. asyncpg would send it to the server as a setting and be refused."""
    parts = urlsplit(dsn)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
    return urlunsplit(parts._replace(query=urlencode(query)))


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        dsn = get_settings().database_url.get_secret_value()
        if not dsn:
            raise DatabaseNotConfigured("DATABASE_URL is empty")
        # Neon's pooled link shares connections, so prepared statements cannot be cached.
        _pool = await asyncpg.create_pool(clean_dsn(dsn), min_size=0, max_size=5, statement_cache_size=0, timeout=15)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
