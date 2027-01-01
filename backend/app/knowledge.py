"""Turns the Alumnx overview document (Markdown) into passages, one per section, so tables are never cut."""
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

SOURCE = Path(__file__).parents[1] / "data" / "alumnx_overview.md"


class Passage(NamedTuple):
    id: int
    section: str
    content: str


def clean(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\](?:\[[^\]]*\]|\([^)]*\))", "", text)  # images
    text = re.sub(r"^\[[^\]]+\]:\s*<?data:.*$", "", text, flags=re.MULTILINE)  # image data
    text = re.sub(r"\[([^\]]+)\]\((?:mailto:)?([^)]+)\)", lambda m: m[1] if m[1].strip("/") in m[2] else f"{m[1]} ({m[2]})", text)
    text = text.replace("**", "")
    text = re.sub(r"\\([^\w\s])", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_sections(markdown: str) -> list[Passage]:
    passages: list[Passage] = []
    path: dict[int, str] = {}
    body: list[str] = []

    def save() -> None:
        content = "\n".join(body).strip()
        if content and path:
            # A numbered heading such as "3.1 AI FDE Accelerator" is clear without its parent.
            levels = [path[k] for k in sorted(path)]
            start = max((i for i, h in enumerate(levels) if re.match(r"\d+\.\d", h)), default=0)
            passages.append(Passage(len(passages) + 1, ": ".join(levels[start:]), content))
        body.clear()

    for line in clean(markdown).splitlines():
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            save()
            level = len(heading[1])
            path = {k: v for k, v in path.items() if k < level}
            path[level] = re.sub(r"\s+", " ", heading[2]).strip()
        else:
            body.append(line)
    save()
    return passages


@lru_cache
def whole_text() -> str:
    return SOURCE.read_text(encoding="utf-8")


def load_passages() -> list[Passage]:
    return split_sections(SOURCE.read_text(encoding="utf-8"))
