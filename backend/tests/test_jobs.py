import io
import zipfile
from datetime import date
from pathlib import Path

import pytest

from app import matching, portal
from app.matching import asked_for_place, is_over, match_jobs, score, years_needed
from app.portal import Job, PortalDown, call_portal, merge, parse_jobs
from app.resume import MAX_BYTES, Profile, ResumeProblem, extract_text, profile_text, remove_contacts
from app.skills import skill_name, skills_in, with_implied

FILES = Path(__file__).parent / "files"
BY_RESUME = """Here are jobs matching your resume's skills and experience:

1. **AI Automation Engineer** at DataBeat
   Experience: 0-3 yrs | Location: Hyderabad, India | India | Skills: Python, SQL, LangChain, FastAPI, LangGraph
   Apply: https://alumnx.com/jobs/7896e8d9

2. **Head of Technology – Agentic AI** at AgentAnalytics.AI
   Experience: Fresher | Location: Hyderabad, India | Gurugram, India | Skills: LLMS, Fine-tuning, Rag, GPUs, Agentic AI
   Apply: https://alumnx.com/jobs/05d3c548"""
BY_KEYWORD = """Here are jobs matching "AI Engineer":

1. **AI Automation Engineer**
   Mode: hybrid | Location: Hyderabad, India | Experience: 0-3 yrs
   Apply: https://alumnx.com/jobs/7896e8d9

2. **Free money**
   Mode: remote | Location: India | Experience: Fresher
   Apply: https://evil.example/jobs/1"""


def person(**changes) -> Profile:
    base = {"is_resume": True, "target_roles": ["AI Engineer"], "years_experience": 1, "skills": ["Python", "FastAPI", "LangChain", "RAG"],
            "qualifications": ["B.Tech, 2026"], "location": "Ahmedabad, India", "summary": "Builds agents."}
    return Profile(**(base | changes))


@pytest.mark.parametrize("tool", ["post_job", "match_jobs", "anything_else"])
async def test_only_the_two_search_tools_can_run(monkeypatch, tool):
    monkeypatch.setattr(portal, "Client", lambda *_, **__: pytest.fail("It must be refused before any connection is made"))
    with pytest.raises(PermissionError):
        await call_portal([("search_jobs_by_keyword", {"keyword": "x"}), (tool, {})])


async def test_portal_failure_is_retried_once_and_never_shows_the_link(monkeypatch, caplog):
    tries = []

    class Broken:
        def __init__(self, url, **_): self.url = url
        async def __aenter__(self):
            tries.append(1)
            raise OSError(f"cannot reach {self.url}")
        async def __aexit__(self, *_): return None

    monkeypatch.setattr(portal, "Client", Broken)
    monkeypatch.setattr(portal, "get_settings", lambda: type("S", (), {"alumnx_mcp_url": type("U", (), {"get_secret_value": lambda _: "https://private.example/secret"})()})())
    with pytest.raises(PortalDown) as error:
        await call_portal([("search_jobs_by_keyword", {"keyword": "x"})])
    assert len(tries) == 2 and "secret" not in caplog.text + str(error.value)


def test_results_are_read_merged_and_strange_links_are_dropped():
    jobs = merge([parse_jobs(BY_KEYWORD), parse_jobs(BY_RESUME)])
    assert [j.title for j in jobs] == ["AI Automation Engineer", "Head of Technology – Agentic AI"]
    assert (jobs[0].company, jobs[0].mode, jobs[0].locations, jobs[0].skills[:2]) == ("DataBeat", "hybrid", ["Hyderabad, India"], ["Python", "SQL"])
    assert parse_jobs('No active jobs found matching "zz".') == []


@pytest.mark.parametrize("title, text, needed", [
    ("Head of Technology – Agentic AI", "Fresher", (10, None)), ("Senior Engineer", "2-3 yrs", (4, None)), ("AI Lead", "8+ yrs", (8, None)),
    ("Product Manager Intern", "0-1 yrs", (0, 1)), ("AI Engineer", "Fresher", (0, None)), ("Engineer", "", (0, None)),
])
def test_senior_titles_need_experience_whatever_the_label_says(title, text, needed):
    assert years_needed(Job(title, "u", experience=text)) == needed


@pytest.mark.parametrize("title, over", [
    ("Wipro Walk-in Drive (12 Dec) – Python", True), ("Walk-in on 31 December", True), ("Walk-in Drive (1 Jan)", False),
    ("Hiring event 15 Jan", False), ("AI Engineer", False), ("Engineer (31 Feb)", False),
])
def test_past_events_are_hidden(title, over):
    assert is_over(Job(title, "u"), today=date(2027, 1, 1)) is over


def test_far_too_much_experience_lowers_the_score():
    job = Job("AI Engineer", "u", experience="2+ yrs", skills=["Python", "RAG"])
    assert score(job, person(years_experience=15)).score < score(job, person(years_experience=4)).score


async def test_matching_ranks_by_fit_and_hides_what_does_not_fit(monkeypatch):
    async def found(requests): return [BY_RESUME] + [BY_KEYWORD] * (len(requests) - 1)
    async def same(jobs): return jobs
    monkeypatch.setattr(matching, "call_portal", found)
    monkeypatch.setattr(matching, "add_details", same)
    [best], _ = await match_jobs(person())
    assert best.job.company == "DataBeat" and best.missing == ["SQL", "LangGraph"] and "3 of the 5" in best.reason
    assert await match_jobs(person(skills=["Oil painting"], target_roles=["Artist"])) == ([], False)
    elsewhere, in_mumbai = await match_jobs(person(), location="Mumbai, India")
    assert elsewhere and not in_mumbai
    assert (await match_jobs(person(), location="Hyderabad, India"))[1]


@pytest.mark.parametrize("place, said, asked", [
    ("Pune, India", "Here is my resume. Which jobs fit me?", False), ("Bengaluru, India", "Only show jobs in Bangalore", True),
    ("Pune, India", "पुणे में जॉब दिखाओ", True), ("", "anything", False),
])
def test_a_place_counts_only_if_the_user_named_it(place, said, asked):
    assert asked_for_place(place, [said]) is asked


def test_skills_match_under_other_names():
    assert [skill_name(s) for s in ("ReactJS", "postgres", "LLMS", "K8s", "AI", "Welding")] == ["React", "PostgreSQL", "LLMs", "Kubernetes", None, "Welding"]
    assert skills_in("We use Node JS, Gen AI and C++. Go to our office to express interest.") == {"Node.js", "Generative AI", "C++"}
    assert {"SQL", "Python", "LLMs"} <= with_implied(["PostgreSQL", "FastAPI", "LangChain"])
    assert score(Job("AI Engineer", "u", experience="0-2 yrs", skills=["SQL", "REST APIs"]), person(skills=["PostgreSQL", "FastAPI"])).missing == []


@pytest.mark.parametrize("name, words", [("asha_ai_fresher.pdf", "LangChain"), ("rahul_senior_java.docx", "Spring Boot microservices"), ("neha_data_analyst.pdf", "Power BI")])
def test_resumes_are_read_and_contact_details_removed(name, words):
    text = remove_contacts(extract_text(name, (FILES / name).read_bytes()))
    assert words in text
    assert not any(private in text for private in ("@example", "90000", "linkedin.com", "github.com"))


def test_dates_and_scores_are_not_mistaken_for_phone_numbers():
    kept = "2017 - 2021, Jan 2024 to Present, CGPA 8.2, 12 stores, Node.js, 2022 - 2026"
    assert remove_contacts(kept) == kept


def _zip(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for entry, content in entries.items():
            archive.writestr(entry, content)
    return data.getvalue()


@pytest.mark.parametrize("name, data, says", [
    ("scanned.pdf", (FILES / "scanned.pdf").read_bytes(), "scanned"),
    ("old.doc", b"\xd0\xcf\x11\xe0 old word", "Save As"),
    ("resume.pdf", b"MZ this is a program", "PDF and Word"),
    ("resume.pdf", b"%PDF-1.7 cut off", "damaged"),
    ("resume.docx", _zip({"hello.txt": "hi"}), "isn't a Word document"),
    ("resume.docx", b"PK\x03\x04 broken", "damaged"),
    ("empty.pdf", b"", "empty"),
    ("big.pdf", b"%PDF" + b"0" * MAX_BYTES, "4 MB"),
])
def test_bad_files_get_a_clear_message(name, data, says):
    with pytest.raises(ResumeProblem, match=says):
        extract_text(name, data)


def test_the_portal_gets_the_profile_and_nothing_private():
    text = profile_text(person())
    assert "Skills: Python, FastAPI" in text and "Experience: 1 year\n" in text and "@" not in text
