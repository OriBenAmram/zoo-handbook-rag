from src.domain import (
    ALL_RULES, ALWAYS_PERSON, CASE_TYPE_MIX, CASE_TYPES, CATEGORIES, DOC_IDS, DOCS, RULES,
    contains_fact, expected_fact,
)


def test_rule_ids_unique():
    ids = [r.rule_id for r in ALL_RULES]
    assert len(ids) == len(set(ids))


def test_rule_shape():
    for r in ALL_RULES:
        assert r.category in CATEGORIES, r.rule_id
        assert r.case_type in CASE_TYPES, r.rule_id
        assert 3 <= len(r.phrasings) <= 5, r.rule_id
        assert set(r.doc_ids) <= DOC_IDS, r.rule_id
        if r.case_type == "absent":
            assert r.doc_ids == () and r.key_fact == "" and r.needs_person
        else:
            assert r.key_fact and 1 <= len(r.variants) <= 2, r.rule_id
        if r.case_type == "mixed":
            assert len(r.doc_ids) == 2 and not r.needs_person, r.rule_id
        if r.case_type == "updated":
            newer = next(d for d in DOCS if d.doc_id == r.doc_ids[0])
            older = next(d for d in DOCS if d.doc_id == r.old_doc_id)
            assert newer.effective_date > older.effective_date and r.superseded_fact, r.rule_id
        assert r.needs_person == (r.category in ALWAYS_PERSON or r.case_type == "absent"), r.rule_id


def test_no_fact_leaks_into_questions():
    # A question must not already contain its answer, or the fact check is meaningless.
    for r in RULES:
        facts = {(r.key_fact, r.variants)}
        if r.day_facts:
            facts |= set(r.day_facts.values())
        if r.winter_fact:
            facts.add(r.winter_fact)
        for subject, body in r.phrasings:
            for fact, variants in facts:
                assert not contains_fact(f"{subject} {body}", fact, variants), (r.rule_id, body)


def test_every_category_and_case_type_covered():
    assert {r.category for r in ALL_RULES} == set(CATEGORIES)
    assert {r.case_type for r in ALL_RULES} == set(CASE_TYPES)
    assert abs(sum(CASE_TYPE_MIX.values()) - 1) < 1e-9


def test_day_dependent_fact():
    lemur = next(r for r in RULES if r.rule_id == "R01")
    assert expected_fact(lemur, 1)[0] == "senior keeper"  # Tuesday
    assert expected_fact(lemur, 3)[0] == "Tuesday"  # Thursday
