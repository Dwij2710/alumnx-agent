"""Creates the database tables. Run from the backend folder: uv run python -m scripts.setup_db"""
import asyncio
from pathlib import Path

from app.db import close_pool, get_pool


async def main() -> None:
    pool = await get_pool()
    await pool.execute((Path(__file__).parents[1] / "schema.sql").read_text(encoding="utf-8"))
    rows = await pool.fetch("select tablename from pg_tables where schemaname = 'public' order by 1")
    print("Tables ready:", ", ".join(r["tablename"] for r in rows))
    await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
