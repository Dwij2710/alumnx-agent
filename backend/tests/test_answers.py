import pytest
from google.genai import errors

from app import agent, gemini
from app.agent import Reply, Turn, split_sources
from app.facts import invented_claims, remove_unsupported, unsupported
from app.gemini import BACKUP_MODEL, MODEL, Call, Meter, ModelBusy, _request
from app.knowledge import load_passages
from app.labels import Label, settle

KB = "\n".join(f"{p.section}\n{p.content}" for p in load_passages())


def find(text):
    return [p for p in load_passages() if text in p.content]


def test_every_fee_stays_in_one_passage():
    [fees] = [p for p in find("₹1,25,000") if "₹20,060" in p.content]
    assert "₹25,000" in fees.content and "Placement Support" in fees.content


def test_passages_are_clean_and_not_too_long():
    passages = load_passages()
    assert 35 <= len(passages) <= 60
    assert all("**" not in p.content and "\\" not in p.content and "data:image" not in p.content for p in passages)
    assert max(len(p.content) for p in passages) < 6000


@pytest.mark.parametrize("reply", [
    "The Standard plan is *₹20,060* including GST.",
    "Mentorship costs ₹1.25 lakh.",
    "It starts on 18 January 2027 and ends on 26 February 2027.",
    "Week 1 runs Jan 18 to Jan 22.",
    "Write to support@alumnx.com or visit https://alumnx.com/jobs.",
    "Call +91 99490 14298.",
    "Hi! Ask me about programs, fees or careers.",
])
def test_true_facts_pass(reply):
    assert unsupported(reply, KB) == []


@pytest.mark.parametrize("reply, wrong", [
    ("The fee is ₹19,999.", "₹19,999"),
    ("You pay 15,500 a month.", "15,500"),
    ("The next cohort starts on Jan 19, 2027.", "Jan 19"),
    ("Apply at https://alumnx.com/apply-now.", "https://alumnx.com/apply-now."),
    ("Call +91 98765 43210.", "+91 98765 43210"),
])
def test_invented_facts_are_caught(reply, wrong):
    assert wrong in unsupported(reply, KB)


def test_only_the_wrong_sentence_is_removed():
    text = "The fee is ₹20,060. There is a ₹5,555 discount.\n- Starts 18 January"
    assert remove_unsupported(text, unsupported(text, KB)) == "The fee is ₹20,060.\n- Starts 18 January"


def test_sources_line_is_hidden_from_the_user():
    assert split_sources("It is ₹20,060.\n\nSOURCES: 12, 15") == ("It is ₹20,060.", [12, 15])
    assert split_sources("Hello!") == ("Hello!", [])


def test_cost_counts_thinking_and_cached_tokens():
    call = Call("agent", MODEL, input_tokens=1_000_000, cached_tokens=400_000, output_tokens=100_000, thinking_tokens=100_000, latency_ms=1)
    assert call.cost_usd == pytest.approx(0.6 * 0.25 + 0.4 * 0.025 + 0.2 * 1.50)


def limit(seconds):
    return errors.APIError(429, {"error": {"details": [{"retryDelay": f"{seconds}s"}]}})


@pytest.mark.parametrize("failures, sent", [([errors.APIError(503, {})], 2), ([limit(9)], 2), ([], 1)])
async def test_a_short_outage_is_retried(monkeypatch, failures, sent):
    attempts, failures = [], list(failures)
    monkeypatch.setattr("app.gemini.asyncio.sleep", _no_wait)

    async def send():
        attempts.append(1)
        if failures:
            raise failures.pop()
        return "ok"

    assert await _request("m", send, 5) == "ok" and len(attempts) == sent


@pytest.mark.parametrize("error, sent", [(errors.APIError(429, {}), 1), (limit(54128), 1), (limit(9), 2), (errors.APIError(503, {}), 2), (errors.APIError(404, {}), 1)])
async def test_a_busy_model_lets_the_backup_take_over(monkeypatch, error, sent):
    attempts = []
    monkeypatch.setattr("app.gemini.asyncio.sleep", _no_wait)

    async def send():
        attempts.append(1)
        raise error

    with pytest.raises(ModelBusy):
        await _request("m", send, 5)
    assert len(attempts) == sent


async def _no_wait(_):
    return None


@pytest.mark.parametrize("answered, feeling, reply, sources, expected", [
    ("yes", "happy", "I don't have that. Please write to support@alumnx.com.", False, ("no", "not_happy")),  # the model was fooled
    ("yes", "happy", "Our email is support@alumnx.com.", True, ("yes", "happy")),
    ("no", "neutral", "Sorry, no.", False, ("no", "not_happy")),
    ("partly", "happy", "The fee is 20,060. I have no refund details.", True, ("partly", "neutral")),
    ("yes", "not_happy", "The fee is 20,060.", True, ("yes", "not_happy")),
])
def test_known_facts_beat_the_models_opinion(answered, feeling, reply, sources, expected):
    label = settle(Label(question_type="admission", answered=answered, feeling=feeling, feeling_about_previous_reply=None), reply, sources)
    assert (label.answered, label.feeling) == expected


@pytest.mark.parametrize("reply, sources, caught", [
    ("We do not provide hostel accommodation or housing.", False, True),
    ("There is no EMI option.", False, True),
    ("FDE stands for *Full-Stack Deployment Engineer* or *Forward Deployed Engineer*.", True, True),
    ("We do not guarantee a job.", True, False),  # the Knowledge Base says this
    ("We don't have information about hostels.", False, False),
    ("I don't have that in our records.", False, False),
    ("The Placement Support Plan is *₹25,000*. Vijender Pochampally teaches it.", True, False),
    ("An FDE is a *Forward Deployed Engineer*.", True, False),
    ("Alumnx does not have a branch in Bangalore.", True, True),  # the Knowledge Base only says where the office is
    ("The program does not need prior AI experience.", True, False),
    ("Alumnx is based in Hyderabad at 5th Floor, CS Coworking Spaces, Kondapur, and does not have a branch in Bangalore.", True, True),
    ("If you don't have coding experience, this may be hard.", True, False),
])
def test_claims_the_sources_do_not_make_are_caught(reply, sources, caught):
    assert bool(invented_claims(reply, KB, sources)) is caught


def test_an_invented_name_is_removed_even_in_bold():
    text = "The fee is ₹20,060. It is run by *Global Talent Partners Group*."
    assert remove_unsupported(text, invented_claims(text, KB, True)) == "The fee is ₹20,060."


async def test_the_chat_uses_the_backup_then_waits_for_the_first_model(monkeypatch):
    used = []

    async def run(_meter, model, _turn, patient=True, **_):
        used.append((model, patient))
        if len(used) < 3:
            raise ModelBusy("over its limit")
        return Reply("ok")

    monkeypatch.setattr(agent, "_run", run)
    assert (await agent.answer(Meter(), Turn("Hi"))).text == "ok"
    assert used == [(MODEL, False), (BACKUP_MODEL, False), (MODEL, True)]


def test_the_model_is_the_one_alumnx_asked_for():
    assert MODEL == "gemini-3.1-flash-lite"


async def test_short_jobs_have_a_spare_model_too(monkeypatch):
    used = []

    async def generate(_meter, _stage, model, *_, **__):
        used.append(model)
        if model == MODEL:
            raise ModelBusy("over its daily limit")
        return "ok"

    monkeypatch.setattr(gemini, "generate", generate)
    assert await gemini.generate_small(Meter(), "resume", [], None) == "ok" and used == [MODEL, BACKUP_MODEL]


async def test_with_a_spare_model_ready_there_is_no_waiting(monkeypatch):
    attempts = []

    async def send():
        attempts.append(1)
        raise limit(9)

    with pytest.raises(ModelBusy):
        await _request("m", send, 5, patient=False)
    assert len(attempts) == 1


@pytest.mark.parametrize("reply, searches", [
    ("Which Alumnx program are you asking about?", True),
    ("If you let me know which plan you mean, I can check.", True),
    ("Hi! What would you like to know?", False),
    ("I can't help with cricket here.", False),
])
def test_asking_which_program_triggers_a_search(reply, searches):
    assert bool(agent._ASKS_WHICH.search(reply) or agent._SPEAKS_FOR_ALUMNX.search(reply)) is searches


@pytest.mark.parametrize("message, small_talk", [
    ("Hi", True), ("hii!", True), ("Hello there", True), ("Thanks a lot!", True), ("Good evening sir", True), ("Namaste!", True),
    ("Hi, what is the fee?", False), ("What is the fee?", False), ("Namaste! Accelerator ki fees kitni hai?", False), ("history of Alumnx", False),
])
def test_a_greeting_is_not_treated_as_a_question(message, small_talk):
    assert bool(agent._SMALL_TALK.match(message)) is small_talk
