"""Knowledge Base search: by meaning (vectors) and by exact words, then both rankings are merged."""
import logging
import re

from .db import get_pool
from .gemini import Meter, ModelBusy, embed

log = logging.getLogger("alumnx")

SQL = """
with meaning as (
    select id, row_number() over (order by embedding <=> $1::text::vector) as place
    from kb_passages where $1::text is not null order by embedding <=> $1::text::vector limit 10
), exact as (
    select id, row_number() over (order by ts_rank_cd(words, q) desc, id) as place
    from kb_passages, websearch_to_tsquery('english', $2) q where words @@ q
    order by ts_rank_cd(words, q) desc, id limit 10
), merged as (
    select id, sum(1.0 / (60 + place)) as score
    from (select * from meaning union all select * from exact) both_lists group by id
)
select p.id, p.section, p.content from merged join kb_passages p using (id) order by score desc, p.id limit $3
"""


def to_vector(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.7g}" for v in values) + "]"


def any_word(query: str) -> str:
    """"fee for mentorship" becomes "fee or for or mentorship", so one matching word is enough."""
    return " or ".join(w for w in re.findall(r"[\w.]+", query.lower()) if w != "or")


async def search_knowledge_base(meter: Meter, query: str, limit: int = 5) -> list[dict]:
    try:
        [vector] = await embed(meter, "kb_search", [f"task: question answering | query: {query}"])
        meaning = to_vector(vector)
    except ModelBusy:
        log.warning("Meaning search is unavailable, using exact words only")
        meaning = None
    pool = await get_pool()
    return [dict(row) for row in await pool.fetch(SQL, meaning, any_word(query), limit)]
