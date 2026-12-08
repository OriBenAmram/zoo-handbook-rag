from collections import Counter

import pytest

from src.evaluate import (deterministic, doc_of, enrich, is_correct, key_fact_match, kpis, outcome, route_at,
                          split_of)


def truth(case="A", cat="feeding", docs="kb-03", rule="R01", fact="senior keeper", variants="senior staff",
          person="false"):
    return {"case_type": case, "true_category": cat, "expected_doc_id": docs, "rule_id": rule,
            "expected_key_fact": fact, "accepted_variants": variants, "superseded_fact": "", "needs_person": person}


def row(route="answered", reasons=(), conf=0.9, answer="Only a senior keeper may.", cited=("kb-03-p2",),
        retrieved=("kb-03-p2",), cat="feeding", strategy="parent_child", qid="Q-0001", **t):
    return {"id": qid, "strategy": strategy, "route": route, "reasons": list(reasons), "confidence": conf,
            "answer": answer, "cited_chunk_ids": list(cited), "retrieved_ids": list(retrieved), "category": cat,
            "cost_usd": 0.0003, "truth": truth(**t)}


def test_doc_of_every_id_shape():
    assert [doc_of(x) for x in ("kb-03-f4", "kb-03-p2", "kb-03-p2-c1", "kb-07-w5")] == ["kb-03"] * 3 + ["kb-07"]


def test_key_fact_variants_case_insensitive():
    t = truth(fact="20:00", variants="8 pm|8pm")
    assert key_fact_match("Closes at 8PM now", t) and key_fact_match("until 20:00", t)
    assert not key_fact_match("until 18:00", t) and not key_fact_match(None, t)


def test_gold_cited_mixed_and_updated():
    d = deterministic(row(cited=("kb-12-f1",), docs="kb-12|kb-05", rule="R25", case="mixed"))
    assert d["gold_cited"] and not d["both_gold_cited"]
    d = deterministic(row(cited=("kb-11-w1", "kb-01-p2"), docs="kb-11", rule="R05", case="updated"))
    assert d["gold_cited"] and d["cites_superseded_doc"]  # the giraffe pattern


@pytest.mark.parametrize("r, bucket", [
    (row(), "answered_correct"),
    (row(answer="Visitors may not feed them."), "answered_wrong"),
    (row(person="true"), "answered_wrong"),
    (row(route="human_review", reasons=["always_person"], person="true"), "handed_off_correctly"),
    (row(route="human_review", reasons=["low_confidence"]), "handed_off_unnecessarily"),
])
def test_buckets(r, bucket):
    enrich([r], {})
    assert r["outcome"] == bucket


def test_wrong_source_vs_wrong_fact():
    r = enrich([row(cited=("kb-01-p1",))], {})[0]
    assert (r["outcome"], r["outcome_reason"]) == ("answered_wrong", "wrong_source")


def test_judge_overrides_key_fact_and_catches_superseded():
    r = enrich([row()], {})[0]
    assert not is_correct(r, {"fact_correct": False, "presents_superseded_as_current": False})
    assert not is_correct(r, {"fact_correct": True, "presents_superseded_as_current": True})
    assert is_correct(r, {"fact_correct": True, "presents_superseded_as_current": False})


def test_route_at_threshold():
    r = row(route="human_review", reasons=["low_confidence"], conf=0.60)
    assert route_at(r, 0.60) == "answered" and route_at(r, 0.65) == "human_review"
    assert route_at(row(route="human_review", reasons=["always_person", "low_confidence"], conf=0.6), 0.5) == "human_review"
    assert route_at(row(route="human_review", reasons=["no_source"], conf=None), 0.5) == "human_review"


def test_split_is_deterministic_and_balanced():
    ids = [f"Q-{i:04d}" for i in range(1, 415)]
    assert [split_of(i) for i in ids] == [split_of(i) for i in ids]
    c = Counter(split_of(i) for i in ids)
    assert 0.4 < c["tune"] / len(ids) < 0.6


def test_kpis():
    rows = enrich([row(), row(qid="Q-2", route="human_review", reasons=["low_confidence"]),
                   row(qid="Q-3", route="human_review", reasons=["model_not_found"], person="true", case="absent")], {})
    k = kpis(rows)
    assert k["auto_handling"] == 0.5 and k["accuracy"] == 1.0 and k["no_answer_answered"] == 0.0


class FakeJudge:
    """Returns a fixed verdict; $0.10 per call."""
    def __init__(self):
        self.calls = 0

    def generate(self, prompt):
        from src.generate import Generation
        self.calls += 1
        v = '{"fact_correct": true, "presents_superseded_as_current": false, "supported_by_cited": true, ' \
            '"unsupported_claims": [], "note": "ok"}'
        return Generation(v, 1_000_000, 0, "mock", "end_turn")


def test_judge_respects_budget_and_skips_handoffs(tmp_path, monkeypatch):
    import src.judge as judge
    from src.budgeted import BudgetExceeded
    monkeypatch.setattr(judge, "cited_texts", lambda r: {"kb-03-p2": "text"})
    rows = [dict(row(qid=f"Q-{i}"), ts="2026-11-17", text="q", raw_output="{}", prompt_hash="h") for i in range(10)]
    rows.append(dict(row(qid="Q-x", route="human_review", reasons=["always_person"]), ts="t", text="q",
                     raw_output="{}", prompt_hash="h"))
    assert sum(map(judge.needs_judging, rows)) == 10
    gen = FakeJudge()
    with pytest.raises(BudgetExceeded):
        judge.judge_rows(rows, gen, budget=0.25, cache_path=tmp_path / "j.jsonl")
    assert gen.calls <= 3 + 3  # stops submitting once over budget (up to workers-1 in flight)


def test_sweep_and_choice():
    from src.evaluate import choose_threshold, sweep
    good = [row(qid=f"Q-{i}", route="human_review", reasons=["low_confidence"], conf=0.6) for i in range(7)]
    bad = [row(qid="Q-b", conf=0.95, answer="wrong"), row(qid="Q-c", conf=0.6, answer="wrong", route="human_review",
                                                          reasons=["low_confidence"])]
    rows = enrich(good + bad, {})
    res = sweep(rows, [0.5, 0.7])["parent_child"]
    k50, k70 = res[0][1], res[1][1]
    assert k50["answered"] == 9 and k70["answered"] == 1  # 0.6 rows answered only at 0.5
    assert k70["accuracy"] == 0.0  # the confident wrong one is left
    t, why = choose_threshold(res)
    assert t == 0.5 and "highest accuracy" in why  # 7/9 beats 0/1; no threshold meets all targets
