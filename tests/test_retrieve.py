from pathlib import Path

import pytest

from src.retrieve import Hit, _parent_id, apply_cutoff, dedupe, order_by_date, retrieve


def hit(sid, doc, sim, text="some words here", supersedes="", date="2025-01-01"):
    return Hit(sid, doc, "t", "s", date, supersedes, sim, text)


def test_cutoff_splits_kept_and_dropped():
    kept, dropped = apply_cutoff([hit("a", "kb-01", 0.71), hit("b", "kb-02", 0.32)], 0.40)
    assert [h.source_id for h in kept] == ["a"]
    assert [h.source_id for h in dropped] == ["b"]


def test_nothing_passes_cutoff_means_not_found():
    kept, _ = apply_cutoff([hit("a", "kb-01", 0.2)], 0.40)
    assert kept == []


def test_dedupe_drops_near_identical_keeps_best():
    out = dedupe([hit("x", "kb-01", 0.5, "the hippos eat at six"),
                  hit("y", "kb-01", 0.6, "the hippos eat at six"),
                  hit("z", "kb-02", 0.4, "lemurs never get fruit from visitors")])
    assert [h.source_id for h in out] == ["y", "z"]


def test_parent_id_for_sections_and_windows():
    parents = {"kb-03-p2": {}, "kb-07-w5": {}}
    assert _parent_id("kb-03-p2-c3", parents) == "kb-03-p2"
    assert _parent_id("kb-07-c5", parents) == "kb-07-w5"


def test_newer_memo_goes_first_and_old_is_flagged():
    old = hit("kb-04-p2", "kb-04", 0.80, date="2024-04-01")  # old doc scores higher
    new = hit("kb-05-w1", "kb-05", 0.60, supersedes="kb-04", date="2026-09-15")
    other = hit("kb-07-w3", "kb-07", 0.70)
    out = order_by_date([old, other, new])
    assert [h.source_id for h in out] == ["kb-07-w3", "kb-05-w1", "kb-04-p2"]
    assert old.superseded_by == "kb-05 (2026-09-15)"
    assert new.superseded_by == ""


# ---- against the real local index (built by `python -m src.index`) ----
needs_index = pytest.mark.skipif(not Path("chroma").exists(), reason="run python -m src.index first")


@needs_index
@pytest.mark.parametrize("strategy", ["fixed", "parent_child"])
def test_lemur_question_finds_lemur_doc(strategy):
    r = retrieve("A visitor wants to give the lemurs some apple. Is that okay today?", strategy)
    assert r.sources[0].doc_id == "kb-03"


@needs_index
def test_parent_child_returns_whole_section():
    r = retrieve("A visitor wants to give the lemurs some apple. Is that okay today?", "parent_child")
    top = r.sources[0]
    assert top.source_id == "kb-03-p2" and top.matched_child_id.startswith("kb-03-p2-c")
    assert "Tuesday" in top.text  # the far exception travels with the rule
    assert len({h.source_id for h in r.sources}) == len(r.sources)  # siblings collapsed


@needs_index
@pytest.mark.parametrize("strategy", ["fixed", "parent_child"])
def test_bear_hours_newer_memo_before_old(strategy):
    docs = [h.doc_id for h in retrieve("Until when can visitors stay in the bear area?", strategy).sources]
    assert "kb-05" in docs
    if "kb-04" in docs:
        assert docs.index("kb-05") < docs.index("kb-04")


@needs_index
def test_exclude_docs_hides_a_document():
    r = retrieve("A visitor wants to give the lemurs some apple. Is that okay today?", "parent_child",
                 exclude_docs=("kb-03",))
    assert all(h.doc_id != "kb-03" for h in r.sources + r.dropped)


def test_grounding_removes_every_doc_holding_the_fact():
    from src.grounding import RULE, excluded_docs
    assert excluded_docs(RULE["R06"]) == ("kb-04", "kb-05")  # memo, old doc, and gate hours
    assert excluded_docs(RULE["R24"]) == ("kb-02", "kb-13")


@needs_index
def test_neighbours_add_adjacent_sections_only_in_v2():
    q = "Evening school trip. School trip starting late, around 18:00. How long will they have at the bears? Thanks, Maya"
    v1 = [h.source_id for h in retrieve(q, "parent_child").sources]
    v2 = retrieve(q, "parent_child", neighbours=True)
    ids = [h.source_id for h in v2.sources]
    assert "kb-04-p2" in v1 and "kb-04-p1" not in v1  # the v1 gap: gate hours are one section up
    assert {"kb-04-p1", "kb-04-p3"} <= set(ids) and set(v1) <= set(ids)
    assert len(ids) == len(set(ids))
    nb = next(h for h in v2.sources if h.source_id == "kb-04-p1")
    assert nb.matched_child_id == "neighbour of kb-04-p2" and nb.superseded_by  # kb-05 still flagged newer
