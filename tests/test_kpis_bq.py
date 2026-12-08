"""The SQL KPI views agree with the Python evaluation (same numbers from two implementations)."""
import pytest

from src.bq import run_query
from src.evaluate import enrich, kpis, load_rows
from src.judge import cached_verdicts
from src.kpis import create_views

pytestmark = pytest.mark.bq


@pytest.fixture(scope="module")
def views():
    create_views()
    rows = load_rows()
    return enrich(rows, cached_verdicts(rows))


def test_sql_kpis_match_python(views):
    sql = {r["strategy"]: r for r in run_query("SELECT * FROM kpi_actuals")}
    for s in ("fixed", "parent_child"):
        k = kpis([r for r in views if r["strategy"] == s])
        assert sql[s]["automatic_handling"] == pytest.approx(k["auto_handling"])
        assert sql[s]["accuracy"] == pytest.approx(k["accuracy"])
        assert sql[s]["wrong_answers"] == pytest.approx(k["no_answer_answered"])


def test_summary_has_every_kpi_per_strategy(views):
    rows = run_query("SELECT strategy, metric FROM kpi_summary")
    assert len(rows) == 8 and {r["metric"] for r in rows} == {
        "automatic_handling", "accuracy", "wrong_answers", "cost_per_question_usd"}


def test_alerts_respect_threshold_and_volume(views):
    for r in run_query("SELECT * FROM kpi_alerts"):
        assert r["n"] >= 5
        assert (r["actual"] < r["threshold"]) if r["direction"] == "min" else (r["actual"] > r["threshold"])
