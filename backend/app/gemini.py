"""Every Gemini call goes through here, so tokens and cost are always recorded."""
import asyncio
import os
import re
import time
from dataclasses import dataclass, field
from functools import lru_cache

from google import genai
from google.genai import errors, types

from .config import get_settings

MAIN_MODEL = "gemini-helium"
SMALL_MODEL = "gemini-3.5-flash-lite"
SPARE_MODEL = "gemini-3.1-flash-lite"  # almost as good, used when the small model is over its limit
EMBED_MODEL = "gemini-embedding-2"
EMBED_SIZE = 768

# US dollars per 1 million tokens: input, cached input, output (thinking is billed as output).
# Source: ai.google.dev/gemini-api/docs/pricing, 1 January 2027.
PRICES = {MAIN_MODEL: (1.50, 0.075, 7.50), SMALL_MODEL: (0.30, 0.03, 2.50), SPARE_MODEL: (0.25, 0.025, 1.50), EMBED_MODEL: (0.20, 0.20, 0.0)}


def chat_models() -> list[str]:
    """The model that runs the chat, then its backups in order. Each model has its own limits on a free key.
    On that key Helium took about 30 seconds a call (1 January 2027) and allows 20 calls a day, so it comes last.
    Set CHAT_MODEL=gemini-helium to put it first."""
    fast = [SMALL_MODEL, SPARE_MODEL]
    return [MAIN_MODEL, *fast] if os.getenv("CHAT_MODEL") == MAIN_MODEL else [*fast, MAIN_MODEL]


class ModelBusy(RuntimeError):
    """The model is over its limit or temporarily down. Another model may still work."""


@dataclass
class Call:
    stage: str
    model: str
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    thinking_tokens: int
    latency_ms: int

    @property
    def cost_usd(self) -> float:
        fresh, cached, output = PRICES[self.model]
        return (
            (self.input_tokens - self.cached_tokens) * fresh
            + self.cached_tokens * cached
            + (self.output_tokens + self.thinking_tokens) * output
        ) / 1_000_000


@dataclass
class Meter:
    """Collects the calls made while answering one question."""

    calls: list[Call] = field(default_factory=list)


@lru_cache
def client() -> genai.Client:
    key = get_settings().gemini_api_key.get_secret_value()
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=40_000))


LONGEST_WAIT = 15  # seconds


def _wait_asked(error: errors.APIError) -> float | None:
    """How long Gemini asks us to wait, for example "9s" when the per-minute limit is reached."""
    delay = re.search(r"'retryDelay': '(\d+(?:\.\d+)?)s'", str(error.details))
    return float(delay[1]) + 0.5 if delay else None


async def _request(name: str, send, timeout: float, patient: bool = True):
    """Sends a request. A short outage, or a per-minute limit that clears soon, gets one retry.
    After that the caller can use another model. Without patience it moves on at once when a limit is reached."""
    for attempt in (1, 2):
        try:
            return await asyncio.wait_for(send(), timeout)
        except TimeoutError as error:
            raise ModelBusy(f"{name}: no answer in {timeout:g}s") from error
        except errors.APIError as error:
            wait = 0.8 if error.code in (500, 502, 503) else _wait_asked(error) if error.code == 429 and patient else None
            if wait is not None and wait <= LONGEST_WAIT and attempt == 1:
                await asyncio.sleep(wait)
            elif error.code in (429, 500, 502, 503, 504):
                raise ModelBusy(f"{name}: {error.code}") from error
            else:
                raise


async def generate(meter: Meter, stage: str, model: str, contents: list, config: types.GenerateContentConfig, timeout: float = 15, patient: bool = True):
    started = time.perf_counter()
    models = client().aio.models
    response = await _request(model, lambda: models.generate_content(model=model, contents=contents, config=config), timeout, patient)
    used = response.usage_metadata
    meter.calls.append(
        Call(
            stage=stage,
            model=model,
            input_tokens=(used.prompt_token_count or 0) + (used.tool_use_prompt_token_count or 0),
            cached_tokens=used.cached_content_token_count or 0,
            output_tokens=used.candidates_token_count or 0,
            thinking_tokens=used.thoughts_token_count or 0,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
    )
    return response


async def generate_small(meter: Meter, stage: str, contents: list, config: types.GenerateContentConfig, timeout: float = 15):
    """For short jobs such as reading a resume or labelling a question."""
    try:
        return await generate(meter, stage, SMALL_MODEL, contents, config, timeout, patient=False)
    except ModelBusy:
        return await generate(meter, stage, SPARE_MODEL, contents, config, timeout)


async def embed(meter: Meter, stage: str, texts: list[str]) -> list[list[float]]:
    """One vector per text. Each text is its own content, because this model merges parts of one content."""
    started = time.perf_counter()
    contents = [types.Content(parts=[types.Part(text=t)]) for t in texts]
    config = types.EmbedContentConfig(output_dimensionality=EMBED_SIZE)
    models = client().aio.models
    response = await _request(
        EMBED_MODEL, lambda: models.embed_content(model=EMBED_MODEL, contents=contents, config=config), timeout=15
    )
    vectors = [e.values for e in response.embeddings]
    if len(vectors) != len(texts):
        raise RuntimeError(f"Expected {len(texts)} vectors, got {len(vectors)}")
    # The API does not report tokens for this call, so this is the usual estimate of 4 characters a token.
    tokens = sum(len(t) for t in texts) // 4
    meter.calls.append(Call(stage, EMBED_MODEL, tokens, 0, 0, 0, int((time.perf_counter() - started) * 1000)))
    return vectors
