"""Validation: code checks on the model's reply. Any reason -> human_review, none -> answered."""
import json

from src.domain import ALWAYS_PERSON, CATEGORIES
from src.generation_config import THRESHOLD
from src.prompt import NOT_FOUND_ANSWER

FIELDS = {"category": str, "confidence": (int, float), "answer": str, "cited_chunk_ids": list}


def parse_output(raw: str) -> tuple[dict | None, list[str]]:
    """Raw text -> (output, []) if it is a JSON object with the 4 fields of the right type, else (None, ['invalid_json'])."""
    try:
        out = json.loads(raw)
    except (ValueError, TypeError):
        return None, ["invalid_json"]
    if not isinstance(out, dict) or any(not isinstance(out.get(k), t) or isinstance(out.get(k), bool)
                                        for k, t in FIELDS.items()):
        return None, ["invalid_json"]
    if not all(isinstance(c, str) for c in out["cited_chunk_ids"]):
        return None, ["invalid_json"]
    return out, []


def check(out: dict, retrieved_ids: list[str], threshold: float = THRESHOLD) -> list[str]:
    """Every rule that fails, in a fixed order (empty list = safe to answer automatically)."""
    reasons = []
    if out["category"] not in CATEGORIES:
        reasons.append("category_not_allowed")
    if any(c not in retrieved_ids for c in out["cited_chunk_ids"]):
        reasons.append("cited_not_retrieved")
    not_found = out["answer"].strip().rstrip(".").lower() == NOT_FOUND_ANSWER.rstrip(".").lower() \
        or out["category"] == "other_unknown"
    if not_found:
        reasons.append("model_not_found")
    elif not out["cited_chunk_ids"]:
        reasons.append("no_citation")
    if out["confidence"] < threshold:
        reasons.append("low_confidence")
    if out["category"] in ALWAYS_PERSON:
        reasons.append("always_person")
    return reasons


def route(reasons: list[str]) -> str:
    return "human_review" if reasons else "answered"
