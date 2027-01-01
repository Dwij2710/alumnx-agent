"""Checks that every amount, date, link and phone number in a reply is found in its sources."""
import re

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
DATE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}|\b{_MONTH}\.?\s+(\d{{1,2}})(?!\d)", re.IGNORECASE)
MONEY = re.compile(r"(?:₹|\brs\.?|\binr|\$|\busd)\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k\b)?", re.IGNORECASE)
BIG_NUMBER = re.compile(r"(?<![\d.,+])(\d{1,3}(?:,\d{2,3})+)(?![\d,])")
NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k\b)?", re.IGNORECASE)
LINK = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:https?://|www\.)[^\s)>\]]+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|io|ai|dev|net)\b(?:/[^\s)>\]]*)?", re.IGNORECASE)
PHONE = re.compile(r"\+?\d(?:[\s-]?\d){9,13}")


def _amount(number: str, unit: str | None) -> float:
    value = float(number.replace(",", "").rstrip(".") or 0)
    unit = (unit or "").lower()
    return value * (100_000 if unit[:3] in ("lak", "lac") else 10_000_000 if unit[:3] == "cro" else 1_000 if unit == "k" else 1)


def dates_in(text: str) -> dict[tuple[int, int], str]:
    """Each date as (month from 0 to 11, day), with the words it was written in."""
    return {(MONTHS.index((m[2] or m[3])[:3].lower()), int(m[1] or m[4])): m[0] for m in DATE.finditer(text)}


def _link(text: str) -> str:
    return re.sub(r"^(?:https?://)?(?:www\.)?", "", text.lower()).rstrip("/.,;:!?*_")


def _phone(text: str) -> str:
    return re.sub(r"\D", "", text)[-10:]


def unsupported(reply: str, evidence: str) -> list[str]:
    """Returns the pieces of the reply that do not appear in the evidence."""
    known_amounts = {_amount(m[1], m[2]) for m in NUMBER.finditer(evidence)}
    known_dates = dates_in(evidence).keys()
    known_phones = {_phone(m[0]) for m in PHONE.finditer(evidence)}
    lowered = evidence.lower()
    missing = [m[0] for m in MONEY.finditer(reply) if _amount(m[1], m[2]) not in known_amounts]
    missing += [m[0] for m in BIG_NUMBER.finditer(reply) if _amount(m[1], None) not in known_amounts]
    missing += [found for date, found in dates_in(reply).items() if date not in known_dates]
    missing += [m[0] for m in LINK.finditer(reply) if _link(m[0]) not in lowered]
    missing += [m[0] for m in PHONE.finditer(reply) if _phone(m[0]) not in known_phones]
    return list(dict.fromkeys(missing))


# "We don't offer hostels" is a claim. "We don't have that information" is not.
_DENIAL = re.compile(
    r"(?:(?<!\bi )(?<!\byou )\b(?:do not|don't|does not|doesn't)\s+(?:currently\s+)?(?:have|provide|offer|give|run|accept|include)\b|\b(?:we|alumnx(?: ai labs)?|there(?: is| are)?|the (?:program|accelerator|course|fee))\b[^.!?\n]{0,25}?"
    r"\b(?:do not|don't|does not|doesn't|did not|cannot|can't|no|not|never)\b)(?![^.!?\n]{0,40}\b(?:information|details?|records?|know|sure|exact|find|listed|mentioned)\b)[^.!?\n]*", re.IGNORECASE)
# Names written in capitals, such as a job title, a product or what an abbreviation stands for.
_NAME = re.compile(r"\b[A-Z][a-z]+(?:[- ][A-Z][a-z]+){2,}\b")


# Words that say nothing about what is being denied.
_COMMON = {"alumnx", "offer", "offers", "provide", "provides", "program", "programs", "currently", "there", "option", "options", "available",
           "include", "includes", "require", "requires", "accept", "accepts", "allow", "allows", "support", "supports", "special", "specific"}


def invented_claims(reply: str, sources: str, cites_sources: bool) -> list[str]:
    """Things the number check can't see: names that no source contains, and saying "no" when the sources are silent.
    Sources are Alumnx's own text and tool results. The user's words don't count, or they could prove themselves."""

    def plain(text: str) -> str:
        return re.sub(r"[\s\-–—]+", " ", text.replace("*", "").replace("’", "'")).lower()

    def name(text: str) -> str:
        return re.sub(r"^(?:the|our|an?) | (?:plan|programs?|programme|course|sessions?|team)$", "", plain(text))

    def silent_about(denial: str) -> bool:
        topics = [w for w in re.findall(r"[a-z]{5,}", plain(denial)) if w not in _COMMON]
        return any(word[:5] not in known for word in topics)

    known = plain(sources)
    claims = [m[0] for m in _NAME.finditer(reply.replace("*", "")) if name(m[0]) not in known]
    denials = [m[0].strip() for m in _DENIAL.finditer(reply.replace("’", "'"))]
    claims += [d for d in denials if not cites_sources or silent_about(d)]
    return list(dict.fromkeys(claims))


def remove_unsupported(reply: str, missing: list[str]) -> str:
    """Drops every sentence or list item that contains an unsupported piece."""
    kept = []
    for line in reply.splitlines():
        sentences = re.split(r"(?<=[.!?।])\s+(?=\S)", line)
        good = [s for s in sentences if not any(piece in s.replace("*", "").replace("’", "'") or piece in s for piece in missing)]
        if good or not line.strip():
            kept.append(" ".join(good))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
