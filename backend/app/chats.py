"""Saving and reading chats, costs and limits."""
import json
import os
import uuid
from datetime import datetime

from .agent import Reply
from .db import get_pool
from .gemini import Meter
from .memory import Memory
from .resume import Profile

# (who, seconds, most messages allowed)
DAILY_BUDGET_USD = float(os.getenv("DAILY_BUDGET_USD") or 2)
LIMITS = [("visitor", 60, 10), ("visitor", 86_400, 150), ("everyone", 86_400, 800)]


LOGIN_LIMITS = [("login", 60, 5), ("login", 86_400, 40)]


async def too_many_messages(visitor: str) -> bool:
    return await _over_limit(visitor, LIMITS)


async def too_many_logins(visitor: str) -> bool:
    return await _over_limit(visitor, LOGIN_LIMITS)


async def _over_limit(visitor: str, limits: list[tuple[str, int, int]]) -> bool:
    """Counts this attempt and says whether any limit is now passed."""
    pool = await get_pool()
    rows = [(f"{who}:{'all' if who == 'everyone' else visitor}:{seconds}", seconds) for who, seconds, _ in limits]
    hits = await pool.fetch(
        """insert into rate_limits as r (key, window_start)
           select key, to_timestamp(floor(extract(epoch from now()) / seconds) * seconds)
           from unnest($1::text[], $2::int[]) as t (key, seconds)
           on conflict (key, window_start) do update set hits = r.hits + 1
           returning key, hits""",
        [key for key, _ in rows], [seconds for _, seconds in rows],
    )
    count = {row["key"]: row["hits"] for row in hits}
    if count[rows[-1][0]] == 1:  # first message of the day
        await pool.execute("delete from rate_limits where window_start < now() - interval '2 days'")
    return any(count[key] > most for (key, _), (_, _, most) in zip(rows, limits, strict=True))


async def budget_is_spent() -> bool:
    pool = await get_pool()
    spent = await pool.fetchval("select coalesce(sum(cost_usd), 0) from llm_calls where created_at >= date_trunc('day', now())")
    return spent >= DAILY_BUDGET_USD


async def chat_owner(chat_id: uuid.UUID) -> uuid.UUID | None:
    pool = await get_pool()
    return await pool.fetchval("select user_id from conversations where id = $1", chat_id)


async def load_memory(chat_id: uuid.UUID) -> Memory:
    """The summary, plus every message after the point it covers, so nothing falls in between."""
    pool = await get_pool()
    chat = await pool.fetchrow("select summary, summarised_to from conversations where id = $1", chat_id)
    rows = await pool.fetch(
        "select id, role, content, jobs from messages where conversation_id = $1 and id > $2 order by id desc limit 40",
        chat_id, chat["summarised_to"],
    )
    messages = [{"id": r["id"], "role": r["role"], "content": r["content"] + _jobs_as_text(r["jobs"])} for r in reversed(rows)]
    return Memory(summary=chat["summary"], messages=messages)


def _jobs_as_text(saved: str) -> str:
    """Lets the agent remember which job cards it showed."""
    lines = [
        f"{n}. {job['title']} at {job['company'] or 'unknown company'}, {job['location']}, asks for {job['experience'] or 'no stated experience'}"
        + (f", missing skills: {', '.join(job['missing'])}" if job.get("missing") else "") + f", {job['url']}"
        for n, job in enumerate(json.loads(saved), 1)
    ]
    return "\n[Job cards shown]\n" + "\n".join(lines) if lines else ""


async def list_chats(user_id: uuid.UUID) -> list[dict]:
    pool = await get_pool()
    rows = await pool.fetch(
        """select c.id, c.title, c.updated_at,
                  (select left(m.content, 120) from messages m where m.conversation_id = c.id order by m.id desc limit 1) as preview
           from conversations c where c.user_id = $1 order by c.updated_at desc limit 100""",
        user_id,
    )
    return [dict(row) for row in rows]


async def read_chat(chat_id: uuid.UUID) -> list[dict]:
    pool = await get_pool()
    rows = await pool.fetch(
        """select m.id, role, content as text, sources, jobs, attachment, m.created_at, f.rating
           from messages m left join feedback f on f.message_id = m.id and f.source = 'human'
           where conversation_id = $1 order by m.id""",
        chat_id,
    )
    return [
        {**row, "sources": json.loads(row["sources"]), "jobs": json.loads(row["jobs"]), "attachment": json.loads(row["attachment"] or "null")}
        for row in rows
    ]


async def load_resume(user_id: uuid.UUID) -> tuple[str, Profile] | None:
    pool = await get_pool()
    row = await pool.fetchrow("select file_name, profile from resume_profiles where user_id = $1", user_id)
    return (row["file_name"], Profile.model_validate_json(row["profile"])) if row else None


async def delete_resume(user_id: uuid.UUID) -> None:
    pool = await get_pool()
    await pool.execute("delete from resume_profiles where user_id = $1", user_id)


async def rate_reply(user_id: uuid.UUID, message_id: int, rating: str) -> bool:
    """Saves the user's own rating. Only for a reply in one of their own chats."""
    pool = await get_pool()
    return bool(await pool.fetchval(
        """insert into feedback (message_id, source, rating)
           select m.id, 'human', $3 from messages m join conversations c on c.id = m.conversation_id
           where m.id = $2 and m.role = 'assistant' and c.user_id = $1
           on conflict (message_id, source) do update set rating = excluded.rating, created_at = now() returning 1""",
        user_id, message_id, rating,
    ))


async def delete_chat(chat_id: uuid.UUID) -> None:
    pool = await get_pool()
    await pool.execute("delete from conversations where id = $1", chat_id)


async def save_turn(
    user_id: uuid.UUID, chat_id: uuid.UUID, is_new: bool, question: str, reply: Reply, meter: Meter,
    summary: tuple[str, int] | None = None, attachment: dict | None = None, profile: Profile | None = None,
) -> tuple[int, int, datetime]:
    """Saves the question, the reply and every model call together, or nothing at all.
    Returns the id of the question, then the id and time of the reply."""
    pool = await get_pool()
    async with pool.acquire() as connection, connection.transaction():
        if is_new:
            await connection.execute(
                "insert into users (id) values ($1) on conflict (id) do update set last_seen_at = now()", user_id
            )
            title = question if len(question) <= 60 else question[:57].rstrip() + "..."
            await connection.execute(
                "insert into conversations (id, user_id, title) values ($1, $2, $3)", chat_id, user_id, title
            )
        question_id = await connection.fetchval(
            "insert into messages (conversation_id, role, content, attachment) values ($1, 'user', $2, $3::jsonb) returning id",
            chat_id, question, json.dumps(attachment) if attachment else None,
        )
        if attachment and profile:
            await connection.execute(
                """insert into resume_profiles (user_id, file_name, profile) values ($1, $2, $3::jsonb)
                   on conflict (user_id) do update set file_name = $2, profile = $3::jsonb, updated_at = now()""",
                user_id, attachment["name"], profile.model_dump_json(),
            )
        saved = await connection.fetchrow(
            """insert into messages (conversation_id, role, content, sources, jobs, created_at)
               values ($1, 'assistant', $2, $3::jsonb, $4::jsonb, clock_timestamp()) returning id, created_at""",
            chat_id, reply.text, json.dumps(reply.sources), json.dumps(reply.jobs),
        )
        await connection.execute("update conversations set updated_at = now() where id = $1", chat_id)
        if summary:
            await connection.execute("update conversations set summary = $2, summarised_to = $3 where id = $1", chat_id, *summary)
        await insert_calls(connection, meter, chat_id, question_id)
    return question_id, saved["id"], saved["created_at"]


async def save_failed_calls(meter: Meter) -> None:
    """A question that failed still used tokens, so its cost is kept."""
    if meter.calls:
        pool = await get_pool()
        async with pool.acquire() as connection:
            await insert_calls(connection, meter, None, None)


async def insert_calls(connection, meter: Meter, chat_id: uuid.UUID | None, question_id: int | None) -> None:
    await connection.executemany(
        """insert into llm_calls (conversation_id, question_id, stage, model, input_tokens, cached_tokens,
                                  output_tokens, thinking_tokens, cost_usd, latency_ms)
           values ($1, $2, $3, $4, $5, $6, $7, $8, $9::float8::numeric, $10)""",
        [(chat_id, question_id, c.stage, c.model, c.input_tokens, c.cached_tokens, c.output_tokens, c.thinking_tokens,
          c.cost_usd, c.latency_ms) for c in meter.calls],
    )
