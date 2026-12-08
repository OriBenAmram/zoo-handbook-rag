import pytest

from src.domain import CATEGORIES
from src.prompt import SYSTEM_PROMPT, build_prompt, format_source, question_date_line
from src.retrieve import Hit

LEMUR = Hit("kb-03-p2", "kb-03", "Lemur feeding", "Visitor feeding", "2025-06-01", "", 0.71,
            "Visitors never feed the lemurs. ... Only a senior keeper may give fruit, and only on Tuesdays.")
OLD = Hit("kb-04-p2", "kb-04", "Opening hours", "Areas", "2024-04-01", "", 0.70, "Bear area closes 18:00.",
          superseded_by="kb-05 (2026-09-15)")


def test_running_example_is_a_tuesday():
    assert question_date_line("2026-11-17T09:12:03Z") == "Question asked: Tuesday 2026-11-17 09:12"


def test_prompt_has_sources_date_and_question():
    p = build_prompt("Can a visitor give the lemurs apple?", "2026-11-17T09:12:03Z", [LEMUR, OLD])
    assert "[kb-03-p2] Lemur feeding / Visitor feeding (effective 2025-06-01)" in p["user"]
    assert "[kb-04-p2]" in p["user"] and "NOTE: superseded by kb-05 (2026-09-15)" in p["user"]
    assert "Tuesday" in p["user"]
    assert p["user"].rstrip().endswith("Question: Can a visitor give the lemurs apple?")
    assert p["user"].index("kb-03-p2") < p["user"].index("kb-04-p2")  # retrieval order kept


def test_system_prompt_lists_every_category_and_the_json_shape():
    for c in CATEGORIES:
        assert c in SYSTEM_PROMPT
    assert '"cited_chunk_ids"' in SYSTEM_PROMPT and '"confidence"' in SYSTEM_PROMPT


def test_no_sources_never_builds_a_prompt():
    with pytest.raises(ValueError):
        build_prompt("Where do the koalas sleep?", "2026-11-16T17:38:04Z", [])


def test_format_source_without_section():
    h = Hit("kb-07-w5", "kb-07", "Keepers' logbook", "", "2026-10-01", "", 0.5, "text")
    assert format_source(h).startswith("[kb-07-w5] Keepers' logbook (effective 2026-10-01)\ntext")
