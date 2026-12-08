"""Pipeline tests with the keyword mock (no API key, no cost). Retrieval is faked except in the last test."""
from pathlib import Path

import pytest

import src.answer as answer
from src.retrieve import Hit, RetrievalResult
from tests.mock_generator import MockGenerator

LEMUR_SRC = Hit("kb-03-p2", "kb-03", "Lemur feeding", "Visitor feeding", "2025-06-01", "", 0.71, "Only a senior keeper...")


def fake_retrieve(question, strategy, **kw):
    if "pump" in question:
        return RetrievalResult(question, strategy, [])  # nothing passes the cutoff
    return RetrievalResult(question, strategy, [LEMUR_SRC])


@pytest.fixture(autouse=True)
def no_real_retrieval(monkeypatch):
    monkeypatch.setattr(answer, "retrieve", fake_retrieve)


def q(i, text):
    return {"id": f"Q-{i:04d}", "ts": "2026-11-17T09:12:03Z", "text": text}


def test_clean_answer_goes_to_answered():
    r = answer.answer_question(q(1, "Can a visitor feed the lemurs apple?"), "parent_child", MockGenerator())
    assert r.route == "answered" and r.cited_chunk_ids == ["kb-03-p2"] and r.reasons == []
    assert r.cost_usd == pytest.approx(0.00025)  # 2000 in + 100 out


def test_incident_always_goes_to_a_person():
    r = answer.answer_question(q(2, "A visitor fell near the otters"), "fixed", MockGenerator())
    assert r.route == "human_review" and "always_person" in r.reasons


def test_koala_model_not_found():
    r = answer.answer_question(q(3, "Where do the koalas sleep?"), "fixed", MockGenerator())
    assert r.reasons == ["model_not_found", "low_confidence"]


def test_no_source_never_calls_the_model():
    gen = MockGenerator()
    r = answer.answer_question(q(4, "pump code?"), "fixed", gen)
    assert gen.calls == 0
    assert r.route == "human_review" and r.reasons == ["no_source"] and r.cost_usd == 0


@pytest.mark.parametrize("mode, reason", [("broken_json", "invalid_json"), ("foreign_id", "cited_not_retrieved"),
                                          ("low_conf", "low_confidence")])
def test_bad_replies_are_handed_off(mode, reason):
    r = answer.answer_question(q(5, "feed lemurs?"), "fixed", MockGenerator(mode))
    assert r.route == "human_review" and reason in r.reasons


def test_rerun_uses_the_cache(tmp_path: Path):
    qs = [q(i, "feed lemurs?") for i in range(3)] + [q(9, "pump code?")]
    gen = MockGenerator()
    first, s1 = answer.run_all(qs, gen, cache_path=tmp_path / "c.jsonl", workers=2)
    second, s2 = answer.run_all(qs, gen, cache_path=tmp_path / "c.jsonl", workers=2)
    assert s1["api_calls"] == 6 and s1["no_source"] == 2
    assert s2["api_calls"] == 0 and s2["cache_hits"] == 6 and gen.calls == 6
    assert [(r.id, r.strategy, r.route) for r in first] == [(r.id, r.strategy, r.route) for r in second]


def test_budget_cap_stops_the_run(tmp_path: Path):
    qs = [q(i, "feed lemurs?") for i in range(50)]
    gen = MockGenerator(tokens=(1_000_000, 0))  # $0.10 per call
    with pytest.raises(answer.BudgetExceeded):
        answer.run_all(qs, gen, budget=0.25, cache_path=tmp_path / "c.jsonl", workers=1)
    assert gen.calls == 3  # 0.10, 0.20, 0.30 > 0.25 -> stop
    assert len(answer.load_cache(tmp_path / "c.jsonl")) == 3  # every paid answer was saved


def test_results_carry_run_id(tmp_path: Path):
    results, stats = answer.run_all([q(1, "feed lemurs?")], MockGenerator(), cache_path=tmp_path / "c.jsonl",
                                    run_id="gen-test")
    assert {r.run_id for r in results} == {"gen-test"} and {r.model for r in results} == {"mock"}
