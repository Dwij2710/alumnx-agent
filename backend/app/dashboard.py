"""Numbers for the analytics dashboard. Each reply counts once: by the user's own rating if there is one, otherwise by the AI's."""
import re
import uuid
from datetime import datetime, timedelta

from .agent import INDIA
from .db import get_pool
from .resume import remove_contacts

_RATED = """select m.id, m.conversation_id, m.created_at, coalesce(h.rating, a.rating) as rating,
                   case when h.rating is not null then 'human' when a.rating is not null then 'ai' end as source
            from messages m
            left join feedback h on h.message_id = m.id and h.source = 'human'
            left join feedback a on a.message_id = m.id and a.source = 'ai'
            where m.role = 'assistant'"""


# Alumnx's own contact details are public, so they stay readable.
_ALUMNX = {"support@alumnx.com": "\x01", "+91 99490 14298": "\x02"}


def _private(text: str) -> str:
    """Hides emails, phone numbers and personal links that a visitor typed, because the dashboard can be open to anyone."""
    for known, mark in _ALUMNX.items():
        text = text.replace(known, mark)
    text = re.sub(r"https?://(?:www\.)?alumnx\.com\S*", lambda m: m[0].replace("https://", "\x03"), text)
    text = remove_contacts(text).replace("\x03", "https://")
    for known, mark in _ALUMNX.items():
        text = text.replace(mark, known)
    return text


def period(days: int) -> tuple[datetime, datetime | None]:
    """The start of the period in India time, and the start of the one before it. 0 days means everything."""
    if not days:
        return datetime(2026, 12, 1, tzinfo=INDIA), None
    today = datetime.now(INDIA).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=days - 1)
    return start, start - timedelta(days=days)


async def _totals(start: datetime, end: datetime) -> dict:
    pool = await get_pool()
    row = await pool.fetchrow(
        f"""select (select count(distinct conversation_id) from messages where created_at >= $1 and created_at < $2) as conversations,
                   (select count(*) from messages where role = 'user' and created_at >= $1 and created_at < $2) as questions,
                   (select coalesce(sum(input_tokens + output_tokens + thinking_tokens), 0) from llm_calls where created_at >= $1 and created_at < $2) as tokens,
                   (select coalesce(sum(cost_usd), 0)::float8 from llm_calls where created_at >= $1 and created_at < $2) as cost,
                   (select (count(*) filter (where rating = 'happy'))::float8 / nullif(count(rating), 0) from ({_RATED}) r where created_at >= $1 and created_at < $2) as happy""",
        start, end,
    )
    return dict(row)


async def summary(days: int) -> dict:
    start, before = period(days)
    now = datetime.now(INDIA)
    pool = await get_pool()
    types = await pool.fetch(
        "select question_type as type, count(*) as count from messages where role = 'user' and created_at >= $1 group by 1 order by 2 desc", start
    )
    ratings = await pool.fetch(
        f"select source, rating, count(*) as count from ({_RATED}) r where created_at >= $1 and rating is not null group by 1, 2", start
    )
    # Hours for one day, days for anything longer.
    step = "hour" if days == 1 else "day"
    timeline = await pool.fetch(
        """with used as (
               select date_trunc($2, created_at at time zone 'Asia/Kolkata') as slot, sum(input_tokens) as input,
                      sum(output_tokens + thinking_tokens) as output, sum(cost_usd)::float8 as cost
               from llm_calls where created_at >= $1 group by 1),
           first as (select case when $3 then (select min(slot) from used) else date_trunc($2, $1 at time zone 'Asia/Kolkata') end as slot)
           select s.slot, coalesce(u.input, 0) as input, coalesce(u.output, 0) as output, coalesce(u.cost, 0) as cost
           from first, generate_series(first.slot, date_trunc($2, now() at time zone 'Asia/Kolkata'), ('1 ' || $2)::interval) s (slot)
           left join used u using (slot) order by 1""",
        start, step, days == 0,
    )
    stages = await pool.fetch(
        """select stage, model, count(*) as calls, sum(input_tokens) as input, sum(cached_tokens) as cached, sum(output_tokens) as output,
                  sum(thinking_tokens) as thinking, sum(cost_usd)::float8 as cost
           from llm_calls where created_at >= $1 group by 1, 2 order by cost desc""",
        start,
    )
    gaps = await pool.fetch(
        """select id, conversation_id, content as question, answered, created_at from messages
           where role = 'user' and answered in ('no', 'partly') and question_type <> 'jobs' and created_at >= $1 order by id desc limit 12""",
        start,
    )
    return {
        "step": step,
        "totals": await _totals(start, now),
        "before": await _totals(before, start) if before else None,
        "types": [dict(r) for r in types],
        "ratings": [dict(r) for r in ratings],
        "timeline": [{**r, "slot": r["slot"].isoformat()} for r in timeline],
        "stages": [dict(r) for r in stages],
        "gaps": [{**r, "question": _private(r["question"])} for r in gaps],
        "chats": await _chats(start),
    }


async def _chats(start: datetime) -> list[dict]:
    pool = await get_pool()
    rows = await pool.fetch(
        f"""select c.id, c.title, c.updated_at, q.questions, coalesce(u.input, 0) as input, coalesce(u.output, 0) as output,
                   coalesce(u.cost, 0) as cost, r.rating, r.source
            from conversations c
            join lateral (select count(*) as questions from messages where conversation_id = c.id and role = 'user') q on true
            left join lateral (select sum(input_tokens) as input, sum(output_tokens + thinking_tokens) as output, sum(cost_usd)::float8 as cost
                               from llm_calls where conversation_id = c.id) u on true
            left join lateral (select rating, source from ({_RATED}) x where x.conversation_id = c.id and rating is not null
                               order by (source = 'human') desc, id desc limit 1) r on true
            where c.updated_at >= $1 order by c.updated_at desc limit 50""",
        start,
    )
    return [{**r, "title": _private(r["title"])} for r in rows]


async def chat_detail(chat_id: uuid.UUID) -> dict | None:
    pool = await get_pool()
    chat = await pool.fetchrow("select title, created_at, summary from conversations where id = $1", chat_id)
    if not chat:
        return None
    messages = await pool.fetch(
        """select m.id, m.role, m.content as text, m.question_type as type, m.answered, m.created_at, jsonb_array_length(m.jobs) as jobs,
                  m.attachment is not null as file, h.rating as human, a.rating as ai
           from messages m left join feedback h on h.message_id = m.id and h.source = 'human'
           left join feedback a on a.message_id = m.id and a.source = 'ai' where m.conversation_id = $1 order by m.id""",
        chat_id,
    )
    calls = await pool.fetch(
        """select question_id, stage, model, count(*) as calls, sum(input_tokens) as input, sum(cached_tokens) as cached, sum(output_tokens) as output,
                  sum(thinking_tokens) as thinking, sum(cost_usd)::float8 as cost, sum(latency_ms) as ms
           from llm_calls where conversation_id = $1 group by 1, 2, 3 order by min(id)""",
        chat_id,
    )
    return {
        **chat, "title": _private(chat["title"]), "summary": _private(chat["summary"]),
        "messages": [{**r, "text": _private(r["text"])} for r in messages], "calls": [dict(r) for r in calls],
    }
