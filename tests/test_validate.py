import pytest

from src.generate import cost_usd
from src.prompt import SYSTEM_PROMPT
from src.validate import check, parse_output, route

IDS = ["kb-03-p2", "kb-01-p1"]


def out(**kw):
    return {"category": "feeding", "confidence": 0.93, "answer": "Only a senior keeper, on Tuesdays.",
            "cited_chunk_ids": ["kb-03-p2"], **kw}


def test_clean_answer_passes():
    assert check(out(), IDS) == []
    assert route([]) == "answered"


@pytest.mark.parametrize("raw", ["{not json", "[]", '{"category": "feeding"}',
                                 '{"category": "feeding", "confidence": "high", "answer": "x", "cited_chunk_ids": []}',
                                 '{"category": "feeding", "confidence": true, "answer": "x", "cited_chunk_ids": []}'])
def test_invalid_json(raw):
    assert parse_output(raw) == (None, ["invalid_json"])


def test_valid_json_parses():
    parsed, reasons = parse_output('{"category": "feeding", "confidence": 1, "answer": "x", "cited_chunk_ids": ["a"]}')
    assert reasons == [] and parsed["confidence"] == 1


@pytest.mark.parametrize("kw, reason", [
    ({"category": "parking"}, "category_not_allowed"),
    ({"cited_chunk_ids": ["kb-99-x1"]}, "cited_not_retrieved"),
    ({"cited_chunk_ids": []}, "no_citation"),
    ({"confidence": 0.69}, "low_confidence"),
    ({"category": "incidents"}, "always_person"),
    ({"answer": "Not found in the handbook."}, "model_not_found"),
    ({"category": "other_unknown"}, "model_not_found"),
])
def test_each_rule(kw, reason):
    reasons = check(out(**kw), IDS)
    assert reason in reasons
    assert route(reasons) == "human_review"


def test_threshold_is_inclusive():
    assert check(out(confidence=0.70), IDS) == []


def test_cost_math():
    assert cost_usd(1_000_000, 0) == pytest.approx(0.10)
    assert cost_usd(2000, 300) == pytest.approx(0.00035)


def test_system_prompt_forbids_general_knowledge():
    assert "even if you know the answer" in SYSTEM_PROMPT
