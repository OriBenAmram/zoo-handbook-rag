"""Export a small JSON snapshot for the page: site/data.json (no API calls, BigQuery reads only).

Run: python -m src.export_site
Everything the page shows comes from here, so the page needs no backend and no key.
"""
import json
from datetime import date, datetime, timezone
from pathlib import Path

from src.bq import run_query
from src.evaluate import (bucket_table, chunking_table, choose_threshold, enrich, grounding_report, kpis, load_rows,
                          route_at, rule_table, sweep)
from src.generation_config import MODEL, THRESHOLD
from src.judge import cached_verdicts
from src.kpis import acceptance, create_views

OUT = Path("site/data.json")


def _clean(x):
    """JSON-safe: dates to ISO strings, floats rounded."""
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    if isinstance(x, float):
        return round(x, 6)
    return x


def grounding_abc() -> dict:
    """The a/b/c grounding test, from its cache (no new calls)."""
    from src.grounding import run, summarize, tasks
    items, stats = run(tasks(load_rows()), generator=None, budget=0.0)
    lines = summarize(items)
    n = len(lines)
    return {"rules": n, **{f"{w}_fact": sum(l[f"{w}_fact"] for l in lines) for w in "abc"},
            **{f"{w}_handed_off": sum(l[f"{w}_route"] == "human_review" for l in lines) for w in "abc"},
            "new_calls": stats["api_calls"]}


def costs() -> dict:
    gen = run_query("SELECT ROUND(SUM(spent_usd), 6) AS usd, SUM(api_calls) AS calls, SUM(input_tokens) AS tin, "
                    "SUM(output_tokens) AS tout FROM generation_runs")[0]
    ev = {r["kind"]: r for r in run_query("SELECT kind, ROUND(SUM(spent_usd), 6) AS usd, SUM(api_calls) AS calls "
                                          "FROM eval_runs GROUP BY kind")}
    total = (gen["usd"] or 0) + sum(r["usd"] for r in ev.values())
    return {"generation_usd": gen["usd"], "generation_calls": gen["calls"], "evaluation": ev, "total_usd": round(total, 4)}


def build() -> dict:
    from src.iterate_v2 import compare, load_v2
    create_views()
    rows = load_rows()
    rows = enrich(rows, cached_verdicts(rows))
    sw = sweep(rows)
    tune = sweep([r for r in rows if r["split"] == "tune"])
    pipeline = run_query("""SELECT (SELECT COUNT(*) FROM raw_lines) AS raw, (SELECT COUNT(*) FROM quarantine) AS quarantine,
        (SELECT COUNT(*) FROM staging_questions) AS staging, (SELECT COUNT(*) FROM clean_questions) AS clean""")[0]
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": MODEL, "operating_threshold": THRESHOLD, "pipeline": pipeline,
        "kpis": run_query("SELECT strategy, metric, definition, target, actual, pass FROM kpi_summary"),
        "acceptance": acceptance(),
        "daily": run_query("SELECT day, strategy, questions, answered, human_review, answered_wrong, "
                           "automatic_handling, accuracy FROM kpi_daily ORDER BY day, strategy"),
        "alerts": run_query("SELECT day, strategy, metric, actual, threshold, n FROM kpi_alerts ORDER BY day"),
        "kpis_python": {s: kpis([r for r in rows if r["strategy"] == s]) for s in ("fixed", "parent_child")},
        "buckets": {s: {c: dict(v) for c, v in t.items()} for s, t in bucket_table(rows).items()},
        "chunking": chunking_table(rows),
        "rules": [{"rule": rid, "case": case, "cells": cells} for rid, case, cells in rule_table(rows)],
        "sweep": {s: [{"threshold": t, **{k: v for k, v in k_.items()}, "meets": ok} for t, k_, ok in res]
                  for s, res in sw.items()},
        "rule_selected": {s: {"threshold": choose_threshold(res)[0], "why": choose_threshold(res)[1]} for s, res in tune.items()},
        "post_hoc_without_bear": {s: kpis([r for r in rows if r["strategy"] == s and r["truth"]["rule_id"] not in ("R06", "R25")],
                                          lambda r: route_at(r, 0.70)) for s in ("fixed", "parent_child")},
        "grounding_report": {s: {k: (len(v) if isinstance(v, list) else v) for k, v in g.items()}
                             for s, g in grounding_report(rows).items()},
        "grounding_abc": grounding_abc(),
        "v1_vs_v2": compare(rows, load_v2()),
        "costs": costs(),
    }
    return _clean(data)


def main() -> None:
    data = build()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB): {len(data['daily'])} daily rows, {len(data['alerts'])} alerts, "
          f"total cost so far ${data['costs']['total_usd']}")


if __name__ == "__main__":
    main()
