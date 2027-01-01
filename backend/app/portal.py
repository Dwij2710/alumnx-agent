"""The Alumnx Jobs portal, reached through MCP. Only the two search tools can be called."""
import asyncio
import html
import json
import logging
import re
import time
from dataclasses import dataclass, field

import httpx
from mcp import Client

from .config import get_settings

log = logging.getLogger("alumnx")
logging.getLogger("mcp").setLevel(logging.CRITICAL)  # its messages can contain the private link

ALLOWED_TOOLS = {"search_jobs_by_keyword", "search_jobs_by_resume"}  # never post_job: it creates a real job post
JOB_LINK = re.compile(r"https://alumnx\.com/jobs/[\w-]+")


class PortalDown(RuntimeError):
    pass


@dataclass
class Job:
    title: str
    url: str
    company: str = ""
    mode: str = ""
    locations: list[str] = field(default_factory=list)
    experience: str = ""
    skills: list[str] = field(default_factory=list)
    description: str = ""


async def call_portal(requests: list[tuple[str, dict]]) -> list[str]:
    """Runs all searches in one connection. Waits at most 10 seconds and tries twice."""
    for name, _ in requests:
        if name not in ALLOWED_TOOLS:
            raise PermissionError(f"{name} is not allowed")
    url = get_settings().alumnx_mcp_url.get_secret_value()
    if not url:
        raise PortalDown("ALUMNX_MCP_URL is empty")

    async def once() -> list[str]:
        async with Client(url, read_timeout_seconds=9) as client:
            results = await asyncio.gather(*(client.call_tool(name, arguments) for name, arguments in requests))
        if any(r.is_error for r in results):
            raise PortalDown("a search returned an error")
        return ["\n".join(getattr(block, "text", "") for block in r.content) for r in results]

    for attempt in (1, 2):
        try:
            return await asyncio.wait_for(once(), 10)
        except Exception as error:  # noqa: BLE001 - MCP wraps many kinds of error, and their text can hold the private link
            log.warning("Jobs portal attempt %d failed: %s", attempt, type(error).__name__)
    raise PortalDown("no answer after two tries")


def parse_jobs(text: str) -> list[Job]:
    jobs = []
    for block in re.split(r"\n(?=\d+\.\s+\*\*)", text):
        heading = re.search(r"^\d+\.\s+\*\*(.+?)\*\*(?:\s+at\s+(.+))?\s*$", block, re.MULTILINE)
        link = JOB_LINK.search(block)
        if not heading or not link:
            continue
        details = dict(re.findall(r"(Mode|Location|Experience|Skills):\s*(.*?)\s*(?=\|\s*(?:Mode|Location|Experience|Skills):|$)", block, re.MULTILINE))
        jobs.append(Job(
            title=heading[1].strip(), url=link[0], company=(heading[2] or "").strip(), mode=details.get("Mode", "").lower(),
            locations=[p.strip() for p in details.get("Location", "").split("|") if p.strip()],
            experience=details.get("Experience", ""), skills=[s.strip() for s in details.get("Skills", "").split(",") if s.strip()],
        ))
    return jobs


def merge(lists: list[list[Job]]) -> list[Job]:
    """One entry per job link, keeping whichever details each search gave."""
    merged: dict[str, Job] = {}
    for job in (job for jobs in lists for job in jobs):
        known = merged.setdefault(job.url, job)
        for name in ("company", "mode", "locations", "experience", "skills"):
            if not getattr(known, name):
                setattr(known, name, getattr(job, name))
    return list(merged.values())


_pages: dict[str, tuple[float, dict | None]] = {}


async def _read_page(client: httpx.AsyncClient, url: str) -> dict | None:
    """The public job page's details, {} if it could not be read, or None if the job is closed."""
    saved = _pages.get(url)
    if saved and time.monotonic() - saved[0] < 1800:
        return saved[1]
    try:
        response = await client.get(url)
    except httpx.HTTPError:
        return {}
    page: dict | None = {}
    if response.status_code in (404, 410):
        page = None
    elif response.status_code == 200:
        for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', response.text, re.DOTALL):
            try:
                data = json.loads(block)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get("@type") == "JobPosting":
                company = data.get("hiringOrganization")
                page = {
                    "company": html.unescape(str(company.get("name", ""))) if isinstance(company, dict) else "",
                    "description": re.sub(r"<[^>]+>", " ", html.unescape(str(data.get("description", ""))))[:12_000],
                }
    _pages[url] = (time.monotonic(), page)
    if len(_pages) > 500:
        _pages.pop(next(iter(_pages)))
    return page


async def add_details(jobs: list[Job]) -> list[Job]:
    """Adds the company and description from each public job page, and drops jobs that are closed."""
    async with httpx.AsyncClient(timeout=6, follow_redirects=True, headers={"User-Agent": "job-assistant/1.0"}) as client:
        pages = await asyncio.gather(*(_read_page(client, job.url) for job in jobs))
    open_jobs = []
    for job, page in zip(jobs, pages, strict=True):
        if page is not None:
            job.company = job.company or page.get("company", "")
            job.description = page.get("description", "")
            open_jobs.append(job)
    return open_jobs
