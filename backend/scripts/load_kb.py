"""Loads the Knowledge Base into the database. Run again whenever the document changes:
uv run python -m scripts.load_kb"""
import asyncio

from app.db import close_pool, get_pool
from app.gemini import Meter, embed
from app.knowledge import load_passages
from app.search import to_vector


async def main() -> None:
    passages = load_passages()
    meter = Meter()
    vectors = []
    for start in range(0, len(passages), 20):
        batch = passages[start : start + 20]
        vectors += await embed(meter, "kb_load", [f"title: {p.section} | text: {p.content}" for p in batch])
    pool = await get_pool()
    async with pool.acquire() as connection, connection.transaction():
        await connection.execute("delete from kb_passages")
        await connection.executemany(
            "insert into kb_passages (id, section, content, embedding) values ($1, $2, $3, $4::text::vector)",
            [(p.id, p.section, p.content, to_vector(v)) for p, v in zip(passages, vectors, strict=True)],
        )
    print(f"Loaded {len(passages)} passages for about ${sum(c.cost_usd for c in meter.calls):.5f}")
    await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
