"""Phase 7: create the KPI views (sql/kpi_views.sql), print target vs actual, alerts and acceptance checks.

Run: python -m src.kpis            create/refresh views, print the summary
     python -m src.kpis --daily    also print the daily trend and every alert
Free: views and queries on a few hundred rows cost nothing in the BigQuery sandbox.
"""
import argparse
from pathlib import Path

from src.bq import run_query

VIEWS_SQL = Path("sql/kpi_views.sql")
ACCEPTANCE_SQL = Path("sql/acceptance.sql")


def sql_statements(path: Path) -> list[str]:
    """Split a .sql file on ';' after dropping full-line comments."""
    text = "\n".join(l for l in Path(path).read_text(encoding="utf-8").splitlines() if not l.strip().startswith("--"))
    return [s.strip() for s in text.split(";") if s.strip()]


def create_views() -> int:
    stmts = sql_statements(VIEWS_SQL)
    for s in stmts:
        run_query(s)
    return len(stmts)


def acceptance() -> dict[str, dict]:
    """{'A1': row, 'A2': row} from sql/acceptance.sql."""
    return {f"A{i}": run_query(s)[0] for i, s in enumerate(sql_statements(ACCEPTANCE_SQL), start=1)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--daily", action="store_true")
    a = ap.parse_args()
    print(f"created/refreshed {create_views()} views")
    print(f"\n{'strategy':<13}{'metric':<24}{'target':>8}{'actual':>9}  pass")
    for r in run_query("SELECT * FROM kpi_summary"):
        print(f"{r['strategy']:<13}{r['metric']:<24}{r['target']:>8}{r['actual']:>9.4f}  {'PASS' if r['pass'] else 'FAIL'}")
    for k, r in acceptance().items():
        print(f"acceptance {k}: {'PASS' if r['pass'] else 'FAIL'}  {dict((x, y) for x, y in r.items() if x != 'pass')}")
    alerts = run_query("SELECT strategy, metric, COUNT(*) AS days FROM kpi_alerts GROUP BY 1, 2 ORDER BY 1, 2")
    print("\nalert days (day crossing a KPI threshold, >= 5 rows):", {f"{r['strategy']}/{r['metric']}": r['days'] for r in alerts})
    if a.daily:
        for r in run_query("SELECT * FROM kpi_daily ORDER BY day, strategy"):
            print(f"{r['day']} {r['strategy']:<13} q {r['questions']:>3} answered {r['answered']:>3} "
                  f"auto {r['automatic_handling'] or 0:.0%} acc {r['accuracy'] if r['accuracy'] is not None else float('nan'):.0%}")


if __name__ == "__main__":
    main()
