"""Ranks jobs for one person. Out of 100: skills 50, experience 30, location 10, role 10."""
import re
from dataclasses import dataclass
from datetime import date

from .facts import dates_in
from .portal import Job, add_details, call_portal, merge, parse_jobs
from .resume import Profile, profile_text
from .skills import skill_name, skills_in, with_implied

SHOW = 5
GOOD_ENOUGH = 50

# The portal marks some senior jobs as "Fresher", so the title decides the least experience needed.
_SENIORITY = [
    (r"\b(?:head|director|chief|cto|vp|vice president)\b", 10),
    (r"\b(?:principal|architect|staff)\b", 8),
    (r"\blead\b|(?<!product )(?<!project )(?<!program )(?<!account )(?<!community )\bmanager\b", 5),
    (r"\b(?:senior|sr)\b", 4),
]
_JUNIOR = re.compile(r"\b(?:intern|internship|trainee|apprentice|fresher|freshers|co-op)\b", re.IGNORECASE)
_PLAIN_WORDS = {"engineer", "developer", "and", "the", "of", "for", "in", "with", "associate", "intern", "senior", "junior"}


@dataclass
class Match:
    job: Job
    score: int
    have: list[str]
    missing: list[str]
    experience_fit: float
    reason: str


def years_needed(job: Job) -> tuple[float, float | None]:
    text = job.experience.lower()
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    low = numbers[0] if numbers else 0
    high = numbers[1] if len(numbers) > 1 else None
    title_needs = next((years for pattern, years in _SENIORITY if re.search(pattern, job.title, re.IGNORECASE)), 0)
    return max(low, title_needs), high if high is None or high >= title_needs else None


def _experience(job: Job, years: float) -> float:
    low, high = years_needed(job)
    if years < low:
        return 0.5 if low - years <= 1 else 0.15 if low - years <= 2 else 0
    if years >= 2 and _JUNIOR.search(job.title):
        return 0.2
    if high is not None and years > high:
        return 0.6 if years - high <= 2 else 0.25
    if high is None and years - low >= 8:
        return 0.5  # far more experienced than the job needs
    return 0.6 if years > 4 and job.experience.lower() == "fresher" else 1


def is_over(job: Job, today: date | None = None) -> bool:
    """True for a dated event that has passed, such as "Walk-in Drive (12 Dec)". The portal keeps listing those."""
    today = today or date.today()
    for month, day in dates_in(job.title):
        try:
            held = date(today.year, month + 1, day)
        except ValueError:
            continue
        days_ago = (today - held).days % 365  # titles leave out the year
        if 0 < days_ago < 180:
            return True
    return False


_SAME_CITY = {"bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai", "new delhi": "delhi", "amdavad": "ahmedabad", "banglore": "bengaluru"}


def _place(text: str) -> tuple[str, str]:
    parts = [p.strip().lower() for p in text.split(",") if p.strip()]
    return (_SAME_CITY.get(parts[0], parts[0]) if parts else "", parts[-1] if parts else "")


def asked_for_place(location: str, messages: list[str]) -> bool:
    """True only if the user named this place. The model tends to fill in their home city, which would hide good jobs."""
    city = _place(location)[0]
    names = [city, *(old for old, new in _SAME_CITY.items() if new == city)]
    said = " ".join(messages).lower()
    return bool(city) and (any(name in said for name in names) or not said.isascii())


def _location(job: Job, location: str) -> float:
    city, country = _place(location)
    places = [_place(p) for p in job.locations]
    if not city or not places:
        return 0.6
    remote = job.mode == "remote" or any(c == "remote" for c, _ in places)
    same_country = any(country == c for _, c in places) or country == city
    if any(city == c for c, _ in places) or (remote and same_country):
        return 1
    return 0.6 if same_country else 0


def _role(job: Job, roles: list[str]) -> float:
    title = set(re.findall(r"[a-z+#.]+", job.title.lower())) - _PLAIN_WORDS
    wanted = [set(re.findall(r"[a-z+#.]+", role.lower())) - _PLAIN_WORDS for role in roles]
    return max((len(title & words) / len(words) for words in wanted if words), default=0.5)


def score(job: Job, profile: Profile) -> Match:
    have_all = with_implied([*profile.skills, *skills_in(" , ".join(profile.skills))])
    listed = list(dict.fromkeys(filter(None, map(skill_name, job.skills))))
    described = sorted(skills_in(f"{job.title}\n{job.description}") - set(listed))
    weights = {**dict.fromkeys(described, 1), **dict.fromkeys(listed, 2)}
    lower = {s.lower() for s in have_all}
    have = [s for s in [*listed, *described] if s.lower() in lower]
    missing = [s for s in [*listed, *described] if s.lower() not in lower]
    skill_fit = sum(weights[s] for s in have) / max(sum(weights.values()), 6)
    experience_fit = _experience(job, profile.years_experience)
    points = 50 * skill_fit + 30 * experience_fit + 10 * _location(job, profile.location) + 10 * _role(job, profile.target_roles)
    if re.search(r"\bunpaid\b", job.title, re.IGNORECASE):
        points -= 15
    return Match(job, round(points), have, missing, experience_fit, _reason(job, profile, have, len(weights), experience_fit))


def _reason(job: Job, profile: Profile, have: list[str], total: int, experience_fit: float) -> str:
    years = profile.years_experience
    mine = f"{years:g} year{'' if years == 1 else 's'}" if years else "no experience yet"
    top = have[:3]
    named = f"{', '.join(top[:-1])} and {top[-1]}" if len(top) > 1 else "".join(top)
    parts = [f"You have {len(have)} of the {total} skills it mentions, including {named}." if have else "Few of your skills are mentioned."]
    if experience_fit == 1:
        parts.append(f"It suits someone with {mine} of experience." if years else "It is open to freshers.")
    elif experience_fit > 0:
        parts.append(f"It asks for {job.experience or 'more experience'} and you have {mine}.")
    city = _place(profile.location)[0]
    if city and city in {_place(p)[0] for p in job.locations}:
        parts.append(f"It is in {city.title()}.")
    elif job.mode == "remote":
        parts.append("It is remote.")
    return " ".join(parts)


async def match_jobs(profile: Profile, role: str = "", location: str = "") -> tuple[list[Match], bool]:
    """Searches by resume and by target role, merges the results, reads the best job pages and ranks them.
    Also says whether the jobs are in the place asked for. If none are, the best ones elsewhere are returned."""
    wanted = profile.model_copy(update={"target_roles": [role] if role else profile.target_roles[:3], "location": location or profile.location})
    requests = [("search_jobs_by_resume", {"resumeText": profile_text(wanted), "topN": 25})]
    requests += [("search_jobs_by_keyword", {"keyword": r, "topN": 15}) for r in wanted.target_roles]
    jobs = [job for job in merge([parse_jobs(text) for text in await call_portal(requests)]) if not is_over(job)]
    possible = sorted((m for m in (score(job, wanted) for job in jobs) if m.experience_fit > 0), key=lambda m: -m.score)
    # Keyword results come without skills, so keep room for them until their pages have been read.
    unread = [m.job for m in possible if not m.job.skills][:8]
    shortlist = [m.job for m in possible if m.job.skills][:10] + unread
    ranked = sorted((score(job, wanted) for job in await add_details(shortlist)), key=lambda m: -m.score)
    good = [m for m in ranked if m.score >= GOOD_ENOUGH and len(m.have) >= 2 and m.experience_fit >= 0.15]
    nearby = [m for m in good if _location(m.job, location) == 1] if location else good
    return (nearby or good)[:SHOW], bool(nearby)


async def search_jobs(keyword: str, location: str = "") -> tuple[list[Job], bool]:
    [text] = await call_portal([("search_jobs_by_keyword", {"keyword": keyword, "topN": 30 if location else SHOW + 5})])
    jobs = [job for job in parse_jobs(text) if not is_over(job)]
    nearby = [job for job in jobs if _location(job, location) == 1] if location else jobs
    jobs = await add_details((nearby or jobs)[: SHOW + 5])
    skill = skill_name(keyword)
    if skill and skill in skills_in(keyword):  # the portal also matches parts of words, such as React in "reaction"
        jobs = [j for j in jobs if not j.description or skill in skills_in(f"{j.title} {j.description}") or skill in map(skill_name, j.skills)]
    return jobs[:SHOW], bool(nearby)


def card(job: Job, match: Match | None = None) -> dict:
    """What the user sees, and what the agent is told."""
    shown = {
        "title": job.title, "company": job.company, "url": job.url, "mode": job.mode, "experience": job.experience,
        "location": ", ".join(dict.fromkeys(p.split(",")[0].strip() for p in job.locations)),
    }
    if match:
        shown |= {"match": "Strong match" if match.score >= 75 else "Good match" if match.score >= 62 else "Partial match", "reason": match.reason, "missing": match.missing[:4]}
    return shown
