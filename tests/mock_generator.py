"""Fake generator for UNIT TESTS ONLY: keyword rules, no API key, no cost, deterministic.

Never import this from src/ and never use it for a reported result.
"""
import json
import re

from src.generate import Generation


class MockGenerator:
    """Answers by keywords in the question. `mode` forces a failure: broken_json, foreign_id, low_conf."""

    def __init__(self, mode: str = "", tokens: tuple[int, int] = (2000, 100)):
        self.mode = mode
        self.tokens = tokens
        self.calls = 0

    def generate(self, prompt: dict) -> Generation:
        self.calls += 1
        user = prompt["user"]
        question = user.rsplit("Question:", 1)[-1].lower()
        ids = re.findall(r"^\[([\w-]+)\]", user, flags=re.M)
        if "koala" in question:
            out = {"category": "other_unknown", "confidence": 0.1, "answer": "Not found in the handbook.",
                   "cited_chunk_ids": []}
        elif "fell" in question or "injur" in question:
            out = {"category": "incidents", "confidence": 0.9, "answer": "Call first aid.", "cited_chunk_ids": ids[:1]}
        else:
            category = "feeding" if re.search(r"feed|fruit|apple|banana|food", question) else "animal_care"
            out = {"category": category, "confidence": 0.9, "answer": "Mock answer.", "cited_chunk_ids": ids[:1]}
        if self.mode == "foreign_id":
            out["cited_chunk_ids"] = ["kb-99-x1"]
        if self.mode == "low_conf":
            out["confidence"] = 0.3
        raw = "{not json" if self.mode == "broken_json" else json.dumps(out)
        return Generation(raw, self.tokens[0], self.tokens[1], "mock", "end_turn")
