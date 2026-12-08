"""Acceptance check from docs/kpis.md: a rerun does not create duplicate rows in the clean table.

Runs against real BigQuery: `pytest -m bq`. Needs data/raw/staff_form.jsonl (python -m src.generate_questions).
"""
import pytest

from src.bq import get_client, run_query
from src.ingest import run_pipeline

pytestmark = pytest.mark.bq


@pytest.fixture(scope="module")
def two_runs():
    client = get_client()
    return client, run_pipeline(client), run_pipeline(client)


def test_rerun_gives_identical_counts(two_runs):
    _, first, second = two_runs
    assert first == second
    assert first == {"raw": 420, "staging": 407, "quarantine": 13, "clean": 402, "duplicates_dropped": 5}


def test_clean_has_no_duplicate_ids(two_runs):
    client, _, _ = two_runs
    assert run_query("SELECT id FROM clean_questions GROUP BY id HAVING COUNT(*) > 1", client) == []


def test_running_example_once_with_exact_text(two_runs):
    client, _, _ = two_runs
    rows = run_query("SELECT id, text FROM clean_questions WHERE id = 'Q-0412'", client)
    assert rows == [{"id": "Q-0412",
                     "text": "Lemur feeding. A visitor wants to give the lemurs some apple. Is that okay today?"}]
    bad = run_query("SELECT reasons FROM quarantine WHERE id = 'Q-0413'", client)
    assert bad == [{"reasons": ["missing_body", "bad_timestamp"]}]
