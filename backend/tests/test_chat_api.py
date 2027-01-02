import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from app import chats, main, memory
from app.agent import Reply
from app.config import get_settings
from app.gemini import Meter, ModelBusy
from app.memory import Memory, summarise_if_long
from app.session import COOKIE

CHAT = str(uuid.UUID(int=1))


@pytest.fixture
def saved(monkeypatch):
    """Replaces the database and the model, and records what would be saved."""
    monkeypatch.setenv("SESSION_SECRET", "x" * 40)
    monkeypatch.setenv("DASHBOARD_PASSWORD", "open sesame")
    get_settings.cache_clear()
    record = {"owner": {}, "limited": False, "spent": False, "turns": [], "deleted": []}

    async def limited(_): return record["limited"]
    async def spent(): return record["spent"]
    async def owner(chat): return record["owner"].get(chat)
    async def load(_chat): return Memory("Is a Python developer", [{"id": 1, "role": "user", "content": "Hi"}])
    async def listed(user): return [{"id": c} for c, u in record["owner"].items() if u == user]
    async def read(_chat): return [{"text": "Hi"}]
    async def delete(chat): record["deleted"].append(chat)
    async def failed(_): record["failed_cost_saved"] = True
    async def resume(_user): return record.get("resume")
    async def save(user, chat, is_new, question, reply, meter, summary, attachment, profile):
        if attachment:
            record["resume"] = (attachment["name"], profile)
        record["owner"][chat] = user
        record["turns"].append((question, is_new))
        return 100 + len(record["turns"]), len(record["turns"]), datetime.now(UTC)
    async def rated(user, message, rating):
        record["rated"] = (message, rating)
        return user in record["owner"].values()
    async def label(question): record.setdefault("labelled", []).append(question)
    async def answer(_meter, turn):
        record["turn"] = turn
        return Reply(f"Echo: {turn.question} ({len(turn.history)}, {turn.summary or 'no summary'})", ["Fees"])

    for name, fake in {
        "too_many_messages": limited, "budget_is_spent": spent, "chat_owner": owner, "load_memory": load, "list_chats": listed,
        "read_chat": read, "delete_chat": delete, "save_failed_calls": failed, "save_turn": save, "load_resume": resume, "rate_reply": rated,
        "too_many_logins": limited,
    }.items():
        monkeypatch.setattr(chats, name, fake)
    monkeypatch.setattr(main, "answer", answer)
    monkeypatch.setattr(main, "label_turn", label)
    yield record
    get_settings.cache_clear()


def browser():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://localhost")


def say(client, message, chat=CHAT):
    return client.post("/api/chat", json={"message": message, "chat_id": chat})


async def test_second_message_gets_the_chats_memory(saved):
    async with browser() as me:
        assert (await say(me, "  Hi  ")).json()["text"] == "Echo: Hi (0, no summary)"
        assert (await say(me, "Fee?")).json()["text"] == "Echo: Fee? (1, Is a Python developer)"
    assert saved["turns"] == [("Hi", True), ("Fee?", False)] and saved["labelled"] == [101, 102]


async def test_nobody_can_use_read_or_delete_another_persons_chat(saved):
    async with browser() as me, browser() as stranger:
        await say(me, "Hi")
        for forged in (None, f'"{uuid.uuid4()}".forged'):
            if forged:
                stranger.cookies.set(COOKIE, forged)
            assert (await say(stranger, "Hi")).status_code == 404
            assert (await stranger.get(f"/api/chats/{CHAT}")).status_code == 404
            assert (await stranger.delete(f"/api/chats/{CHAT}")).status_code == 404
            assert (await stranger.get("/api/chats")).json() == []
        assert saved["deleted"] == []
        assert len((await me.get("/api/chats")).json()) == 1
        assert (await me.get(f"/api/chats/{CHAT}")).json() == [{"text": "Hi"}]
        assert (await me.delete(f"/api/chats/{CHAT}")).status_code == 204 and len(saved["deleted"]) == 1


@pytest.mark.parametrize("message", ["", "   ", "x" * 2001])
async def test_empty_and_very_long_messages_are_refused(saved, message):
    async with browser() as me:
        response = await say(me, message)
    assert response.status_code == 422 and "2,000" in response.json()["detail"]


async def test_limits_and_busy_models_get_a_clear_message(saved, monkeypatch):
    async def busy(*_): raise ModelBusy("gemini: 429")
    async with browser() as me:
        with monkeypatch.context() as patch:
            patch.setattr(main, "answer", busy)
            response = await say(me, "Hi")
        assert response.status_code == 503 and "try again" in response.json()["detail"] and "gemini" not in response.text
        assert saved["failed_cost_saved"] and not saved["turns"]
        saved["spent"] = True
        assert "tomorrow" in (await say(me, "Hi")).json()["detail"]
        saved["limited"] = True
        assert (await say(me, "Hi")).status_code == 429
    assert not saved["turns"]


@pytest.mark.parametrize("count, covers", [(15, None), (16, 6), (20, 10)])
async def test_long_chats_keep_the_last_ten_messages_and_summarise_the_rest(monkeypatch, count, covers):
    async def generate(_meter, stage, contents, _config):
        assert stage == "summary" and "Old notes" in contents[0] and f"message {covers}\n" not in contents[0]
        return SimpleNamespace(text=" New notes ")
    monkeypatch.setattr(memory, "generate_small", generate)
    messages = [{"id": n, "role": "user", "content": f"message {n}"} for n in range(1, count + 1)]
    result = await summarise_if_long(Meter(), Memory("Old notes", messages))
    assert result == (("New notes", covers) if covers else None)


async def test_a_failed_summary_never_blocks_the_reply(monkeypatch):
    async def busy(*_): raise ModelBusy("x")
    monkeypatch.setattr(memory, "generate_small", busy)
    messages = [{"id": n, "role": "user", "content": "hi"} for n in range(20)]
    assert await summarise_if_long(Meter(), Memory("", messages)) is None


async def test_people_can_rate_only_their_own_replies(saved):
    async with browser() as me, browser() as stranger:
        await say(me, "Hi")
        assert (await me.put("/api/messages/1/rating", json={"rating": "not_happy"})).status_code == 204 and saved["rated"] == (1, "not_happy")
        assert (await stranger.put("/api/messages/1/rating", json={"rating": "happy"})).status_code == 404
        assert (await me.put("/api/messages/1/rating", json={"rating": "angry"})).status_code == 422


async def test_dashboard_needs_the_password(saved, monkeypatch):
    async def numbers(days): return {"days": days}
    async def detail(_chat): return {"title": "Hi"}
    monkeypatch.setattr(main.dashboard, "summary", numbers)
    monkeypatch.setattr(main.dashboard, "chat_detail", detail)
    private = [("GET", "/api/admin/summary"), ("GET", f"/api/admin/chats/{CHAT}"), ("POST", "/api/admin/label-missing")]
    async with browser() as boss:
        for cookie in ("", "ok", "b2s.forged.value"):
            boss.cookies.set("alumnx_dashboard", cookie)
            for method, path in private:
                assert (await boss.request(method, path)).status_code == 401
        boss.cookies.clear()
        assert (await boss.post("/api/admin/login", json={"password": "wrong"})).status_code == 401
        login = await boss.post("/api/admin/login", json={"password": "open sesame"})
        assert login.status_code == 204 and all(part in login.headers["set-cookie"].lower() for part in ("httponly", "samesite=strict", "path=/api/admin"))
        assert (await boss.get("/api/admin/summary?days=30")).json() == {"days": 30, "open": False}
        assert (await boss.get("/api/admin/summary?days=999")).status_code == 422
        monkeypatch.setenv("DASHBOARD_PASSWORD", "changed")
        get_settings.cache_clear()
        assert (await boss.get("/api/admin/summary")).status_code == 401
        saved["limited"] = True
        assert (await boss.post("/api/admin/login", json={"password": "changed"})).status_code == 429


async def test_dashboard_opens_directly_when_no_password_is_set(saved, monkeypatch):
    async def numbers(days): return {"days": days}
    monkeypatch.setattr(main.dashboard, "summary", numbers)
    monkeypatch.setenv("DASHBOARD_PASSWORD", "")
    get_settings.cache_clear()
    async with browser() as anyone:
        assert (await anyone.get("/api/admin/summary")).json() == {"days": 7, "open": True}


def test_the_dashboard_hides_personal_details_but_keeps_alumnx_contacts():
    shown = main.dashboard._private("I'm at asha@example.com or 90000 12345, see linkedin.com/in/asha. Write to support@alumnx.com or +91 99490 14298, or https://alumnx.com/jobs/7896e8d9")
    assert not any(private in shown for private in ("asha@", "90000", "linkedin.com"))
    assert all(public in shown for public in ("support@alumnx.com", "+91 99490 14298", "https://alumnx.com/jobs/7896e8d9"))
