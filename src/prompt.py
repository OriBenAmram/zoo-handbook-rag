"""Augmentation: retrieved sources + question + question date -> the exact prompt the model sees.

Plain string templates on purpose: what you read here is what the model reads.
"""
from datetime import datetime

from src.domain import ALWAYS_PERSON, CATEGORIES
from src.retrieve import Hit

NOT_FOUND_ANSWER = "Not found in the handbook."

SYSTEM_PROMPT = f"""You answer questions from zoo staff using ONLY the handbook sources given to you.

Rules:
1. Use only facts written in the sources. Do not use general knowledge about animals or zoos.
2. If the sources do not answer the question (for example, an animal the sources never mention), answer exactly "{NOT_FOUND_ANSWER}", cite nothing, and give confidence 0.2 or lower. If the sources do not mention the animal or topic asked about, answer not found, even if you know the answer from general knowledge.
3. Some rules depend on the day or time. Use the date and time the question was asked, given with the question.
4. If two sources disagree, follow the one with the later effective date and cite it. A source marked "superseded" is outdated on the point where the newer one differs.
5. Read each source to the end: exceptions often sit in the last paragraph.
6. Cite the id in square brackets of every source your answer relies on, e.g. "kb-03-p2".
7. Confidence is a number from 0 to 1: how sure you are that the answer is correct and fully supported by the cited sources.

Categories (pick exactly one): {", ".join(CATEGORIES)}.
{", ".join(sorted(ALWAYS_PERSON))}: any accident, injury, fight, escape or emergency that is happening or has happened.
other_unknown: the question is not about any topic in the sources.

Reply with one JSON object and nothing else:
{{"category": "<one category>", "confidence": <0..1>, "answer": "<short answer for a staff member, 1-3 sentences>", "cited_chunk_ids": ["<source id>", ...]}}"""


def format_source(h: Hit) -> str:
    """One source block: id, title, section, effective date, a superseded note if needed, then the text."""
    where = f"{h.title} / {h.section}" if h.section else h.title
    head = f"[{h.source_id}] {where} (effective {h.effective_date})"
    if h.superseded_by:
        head += f"\nNOTE: superseded by {h.superseded_by}"
    return f"{head}\n{h.text.strip()}"


def _as_datetime(ts) -> datetime:
    if isinstance(ts, datetime):
        return ts
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def question_date_line(ts) -> str:
    """'2026-11-17T09:12:03Z' -> 'Question asked: Tuesday 2026-11-17 09:12' (ts taken as zoo time)."""
    d = _as_datetime(ts)
    return f"Question asked: {d:%A %Y-%m-%d %H:%M}"


def build_context(sources: list[Hit]) -> str:
    """All sources, separated, in the order retrieval gave them."""
    return "\n\n---\n\n".join(format_source(h) for h in sources)


def build_prompt(question: str, ts, sources: list[Hit]) -> dict:
    """{'system': ..., 'user': ...}. Never called with zero sources: that case is "not found" without a model call."""
    if not sources:
        raise ValueError("no sources: return 'not found' without calling the model")
    user = (f"SOURCES\n\n{build_context(sources)}\n\n===\n\n"
            f"{question_date_line(ts)}\nQuestion: {question.strip()}")
    return {"system": SYSTEM_PROMPT, "user": user}
