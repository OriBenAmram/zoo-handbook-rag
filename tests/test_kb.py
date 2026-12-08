"""The handbook obeys the spec in src/domain.py."""
import re

import pytest

from src.domain import DOCS, RULES, contains_fact
from src.kb_parse import load_kb
from src.overlap import MAX_OVERLAP, overlap_report, phrasing_overlaps

KB = {d.doc_id: d for d in load_kb()}
ABSENT_WORDS = ("koala", "giant panda", "dolphin", "elephant", "polar bear")


def facts_of(rule):
    facts = {rule.key_fact}
    if rule.day_facts:
        facts |= {f for f, _ in rule.day_facts.values()}
    return facts


def words(text):
    return len(text.split())


def test_every_planned_doc_exists_with_matching_front_matter():
    assert set(KB) == {d.doc_id for d in DOCS}
    for spec in DOCS:
        doc = KB[spec.doc_id]
        assert (doc.filename, doc.title, doc.effective_date, doc.supersedes) == \
               (spec.filename, spec.title, spec.effective_date, spec.supersedes), spec.doc_id


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
def test_key_facts_are_in_their_docs(rule):
    for fact in facts_of(rule):
        assert any(contains_fact(KB[d].full_text, fact, ()) for d in rule.doc_ids), (rule.rule_id, fact)
    if rule.winter_fact:  # the gate time lives in the opening-hours doc; the memo says gates win in winter
        assert contains_fact(KB["kb-04"].full_text, rule.winter_fact[0], ())
        assert "winter" in KB["kb-05"].full_text


@pytest.mark.parametrize("rule", [r for r in RULES if r.case_type == "updated"], ids=lambda r: r.rule_id)
def test_updated_rules_old_vs_new(rule):
    old, new = KB[rule.old_doc_id], KB[rule.doc_ids[0]]
    old_value = re.compile(rf"(?<![\d:]){re.escape(rule.superseded_fact)}(?![\d:])")  # "20" must not match "2026"
    assert old_value.search(old.full_text)
    assert not old_value.search(new.full_text)  # the memo states only the new value
    assert contains_fact(new.full_text, rule.key_fact, ())
    assert new.effective_date > old.effective_date and new.supersedes == old.doc_id


@pytest.mark.parametrize("rule", [r for r in RULES if r.case_type == "A"], ids=lambda r: r.rule_id)
def test_type_a_exception_sits_in_last_paragraph(rule):
    doc = KB[rule.doc_ids[0]]
    facts = facts_of(rule)
    section = next(s for s in doc.sections if all(contains_fact(s.text, f, ()) for f in facts))
    assert 350 <= words(section.text) <= 450, (rule.rule_id, words(section.text))
    for f in facts:
        assert contains_fact(section.paragraphs[-1], f, ()), (rule.rule_id, f)
        assert not any(contains_fact(p, f, ()) for p in section.paragraphs[:-1]), (rule.rule_id, f)


def test_type_b_logbook_is_long_without_headings():
    log = KB["kb-07"]
    assert not log.has_headings
    assert 1300 <= words(log.full_text) <= 1700


def test_type_c_fact_sheets_are_short_single_animal_entries():
    sheets = KB["kb-08"]
    assert len(sheets.sections) >= 12
    for s in sheets.sections:
        assert s.heading and words(s.text) <= 80, (s.heading, words(s.text))


def test_absent_animals_appear_nowhere():
    for doc in KB.values():
        text = doc.full_text.lower()
        assert not any(w in text for w in ABSENT_WORDS), doc.doc_id


def test_doc_lengths():
    for doc in KB.values():
        if not doc.filename.startswith("memo-"):
            assert 300 <= words(doc.full_text) <= 1500, (doc.doc_id, words(doc.full_text))


def test_question_doc_overlap():
    rows = phrasing_overlaps(KB)
    print("\n" + overlap_report(rows))
    flagged = [(r["rule_id"], round(r["overlap"], 2), r["question"]) for r in rows if r["overlap"] > MAX_OVERLAP]
    assert not flagged, flagged
