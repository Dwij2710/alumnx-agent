import asyncio
import logging
import re
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Literal

import asyncpg
from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StringConstraints

from . import chats, dashboard
from .agent import Turn, answer
from .db import DatabaseNotConfigured, close_pool, get_pool
from .gemini import Meter, ModelBusy
from .labels import Rating, label_turn, unlabelled
from .memory import Memory, summarise_if_long
from .resume import MAX_BYTES, ResumeProblem, read_resume
from .session import ADMIN_COOKIE, current_user, dashboard_is_open, is_admin, sign_in, visitor_key

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("alumnx")
for noisy in ("httpx", "httpx2", "google_genai"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await close_pool()


app = FastAPI(title="Alumnx AI Labs Assistant", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
User = Annotated[uuid.UUID, Depends(current_user)]


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, _: RequestValidationError) -> JSONResponse:
    text = "Please type a message of up to 2,000 characters." if request.url.path == "/api/chat" else "This request is not valid."
    return JSONResponse({"detail": text}, status_code=422)


@app.exception_handler(ResumeProblem)
async def resume_problem(_: Request, error: ResumeProblem) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=415)


@app.exception_handler(ModelBusy)
async def model_busy(_: Request, error: ModelBusy) -> JSONResponse:
    log.warning("No model could answer (%s)", error)
    return JSONResponse({"detail": "I'm getting a lot of questions right now. Please try again in a minute."}, status_code=503)


@app.exception_handler(asyncpg.PostgresError)
@app.exception_handler(asyncpg.InterfaceError)
@app.exception_handler(OSError)
async def database_problem(_: Request, error: Exception) -> JSONResponse:
    log.error("Database problem: %s", type(error).__name__)
    return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=503)


NOT_FOUND = "This chat was not found. Please start a new one."


class ChatIn(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    chat_id: uuid.UUID  # made by the browser, so a new chat has its address from the first message


async def check_limits(request: Request) -> None:
    if await chats.too_many_messages(visitor_key(request)):
        raise HTTPException(429, "You've sent a lot of messages. Please wait a minute and try again.")
    if await chats.budget_is_spent():
        raise HTTPException(503, "I've reached my limit for today. Please come back tomorrow.")


async def take_turn(
    user_id: uuid.UUID, chat_id: uuid.UUID, question: str, later: BackgroundTasks, file: UploadFile | None = None
) -> dict:
    owner = await chats.chat_owner(chat_id)
    if owner not in (None, user_id):
        raise HTTPException(404, NOT_FOUND)
    memory = await chats.load_memory(chat_id) if owner else Memory()
    meter = Meter()
    attachment = None
    # The summary is for the next question, so it is written while this one is being answered.
    summary = asyncio.create_task(summarise_if_long(meter, memory))
    try:
        if file:
            name = re.sub(r"[^\w .()\-]", "_", (file.filename or "resume").replace("\\", "/").split("/")[-1])[-100:]
            data = await file.read(MAX_BYTES + 1)
            attachment = {"name": name, "size": len(data)}
            profile = await read_resume(meter, name, data)
        else:
            saved = await chats.load_resume(user_id)
            profile = saved[1] if saved else None
        reply = await answer(meter, Turn(question, memory.messages, memory.summary, profile, just_uploaded=bool(file)))
    except Exception:
        summary.cancel()
        await chats.save_failed_calls(meter)
        raise
    question_id, message_id, created_at = await chats.save_turn(
        user_id, chat_id, owner is None, question, reply, meter, await summary, attachment, profile
    )
    later.add_task(label_turn, question_id)  # runs after the user has the reply
    return {"id": message_id, "text": reply.text, "sources": reply.sources, "jobs": reply.jobs, "created_at": created_at}


@app.post("/api/chat", dependencies=[Depends(check_limits)])
async def chat(body: ChatIn, user_id: User, later: BackgroundTasks) -> dict:
    return await take_turn(user_id, body.chat_id, body.message, later)


@app.post("/api/resume", dependencies=[Depends(check_limits)])
async def upload_resume(user_id: User, chat_id: Annotated[uuid.UUID, Form()], file: UploadFile, later: BackgroundTasks) -> dict:
    return await take_turn(user_id, chat_id, "Here is my resume. Which jobs fit me?", later, file)


@app.get("/api/resume")
async def get_resume(user_id: User) -> dict:
    saved = await chats.load_resume(user_id)
    return {"name": saved[0] if saved else None}


@app.delete("/api/resume", status_code=204)
async def remove_resume(user_id: User) -> None:
    await chats.delete_resume(user_id)


async def my_chat(chat_id: uuid.UUID, user_id: User) -> uuid.UUID:
    """Someone else's chat and a chat that does not exist get the same answer."""
    if await chats.chat_owner(chat_id) != user_id:
        raise HTTPException(404, NOT_FOUND)
    return chat_id


MyChat = Annotated[uuid.UUID, Depends(my_chat)]


@app.get("/api/chats")
async def get_chats(user_id: User) -> list[dict]:
    return await chats.list_chats(user_id)


@app.get("/api/chats/{chat_id}")
async def get_chat(chat_id: MyChat) -> list[dict]:
    return await chats.read_chat(chat_id)


@app.delete("/api/chats/{chat_id}", status_code=204)
async def remove_chat(chat_id: MyChat) -> None:
    await chats.delete_chat(chat_id)


class RatingIn(BaseModel):
    rating: Rating


@app.put("/api/messages/{message_id}/rating", status_code=204)
async def rate(message_id: int, body: RatingIn, user_id: User) -> None:
    if not await chats.rate_reply(user_id, message_id, body.rating):
        raise HTTPException(404, "This reply was not found.")


class LoginIn(BaseModel):
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


@app.post("/api/admin/login", status_code=204)
async def admin_login(body: LoginIn, request: Request, response: Response) -> None:
    if await chats.too_many_logins(visitor_key(request)):
        raise HTTPException(429, "Too many tries. Please wait a minute.")
    if not sign_in(request, response, body.password):
        raise HTTPException(401, "That password is not correct.")


@app.post("/api/admin/logout", status_code=204)
async def admin_logout(response: Response) -> None:
    response.delete_cookie(ADMIN_COOKIE, path="/api/admin")


async def admin_only(request: Request) -> None:
    if not is_admin(request):
        raise HTTPException(401, "Please sign in.")


@app.get("/api/admin/summary", dependencies=[Depends(admin_only)])
async def admin_summary(days: Literal["0", "1", "7", "30"] = "7") -> dict:
    return {**await dashboard.summary(int(days)), "open": dashboard_is_open()}


@app.get("/api/admin/chats/{chat_id}", dependencies=[Depends(admin_only)])
async def admin_chat(chat_id: uuid.UUID) -> dict:
    detail = await dashboard.chat_detail(chat_id)
    if not detail:
        raise HTTPException(404, NOT_FOUND)
    if dashboard_is_open():
        detail["summary"] = ""  # the agent's notes can hold a visitor's name
    return detail


@app.post("/api/admin/label-missing", dependencies=[Depends(admin_only)])
async def admin_label_missing() -> dict:
    """Catches up on questions that could not be labelled right after the reply."""
    waiting = await unlabelled()
    await asyncio.gather(*(label_turn(question_id) for question_id in waiting))
    return {"labelled": len(waiting)}


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Says whether the app can reach its database, without giving away any details."""
    try:
        pool = await get_pool()
        tables = await pool.fetchval("select count(*) from pg_tables where schemaname = 'public'")
        database = "ok" if tables else "no tables yet"
    except DatabaseNotConfigured:
        database = "not set up"
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, ValueError) as error:
        log.error("Database check failed: %s", type(error).__name__)
        database = "unreachable"
    return {"app": "ok", "database": database}
