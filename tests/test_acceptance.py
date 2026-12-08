"""Acceptance checks from docs/kpis.md as pass/fail tests (real BigQuery data). A failure here is a real result."""
import pytest

from src.kpis import acceptance

pytestmark = pytest.mark.acceptance


@pytest.fixture(scope="module")
def checks():
    return acceptance()


def test_a1_answers_contain_the_zoo_fact(checks):
    assert checks["A1"]["pass"], f"{checks['A1']['missing_fact']} automatic answers miss the expected zoo fact"


def test_a2_rerun_creates_no_duplicates(checks):
    assert checks["A2"]["pass"], checks["A2"]
