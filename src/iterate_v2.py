"""One bounded improvement iteration (v2): parent-child + neighbouring sections, on the affected rows only.

v1 stays the baseline: BigQuery answered / human_review / eval_rows are never touched here.
v2 re-runs: the 40 parent-child bear rows (R06, R25) + a stratified regression sample of 40 other rows.
Generation cap $0.10, judge cap $0.05 (step cap $0.15). Results go to BigQuery results_v2.
Run: python -m src.iterate_v2 --dry-run | --run | --report
NOTE: this change was designed after seeing the v1 results, so v2 numbers are not clean held-out numbers.
"""
import argparse
import random
from collections import Counter, defaultdict
from dataclasses import asdict

from src.answer import CACHE_PATH, finish, new_run_id, prepare
from src.budgeted import load_cache, run_budgeted
from src.evaluate import CASE_TYPES, enrich, load_rows, load_truth
from src.generate import cost_usd
from src.generation_config import MODEL

STRATEGY = "parent_child"
BEAR_RULES = ("R06", "R25")
GEN_BUDGET, JUDGE_BUDGET = 0.10, 0.05
PER_TYPE = {"A": 7, "B": 7, "C": 7, "updated": 6, "mixed": 6, "absent": 7}  # 40 regression rows


def select(v1_rows: list[dict], seed: int = 3) -> tuple[list[dict], list[dict]]:
    """(bear rows, regression sample) among v1 parent-child rows."""
    pc = [r for r in v1_rows if r["strategy"] == STRATEGY]
    bear = [r for r in pc if r["truth"]["rule_id"] in BEAR_RULES]
    rng, reg = random.Random(seed), []
    for c, n in PER_TYPE.items():
        pool = [r for r in pc if r["truth"]["case_type"] == c and r["truth"]["rule_id"] not in BEAR_RULES]
        reg += rng.sample(pool, n)
    return bear, reg


def tasks_for(rows: list[dict]):
    return [prepare({"id": r["id"], "ts": r["ts"], "text": r["text"]}, STRATEGY, neighbours=True) for r in rows]


def run(rows: list[dict], generator, judge_generator) -> tuple[list[dict], dict]:
    run_id = "v2-" + new_run_id()
    tasks = tasks_for(rows)
    to_call = [t for t in tasks if t.prompt is not None]

    def call(t):
        res = finish(t, generator.generate(t.prompt), run_id)
        return asdict(res), res.cost_usd

    records, gstats = run_budgeted(to_call, lambda t: t.key, call, GEN_BUDGET, 4, CACHE_PATH, "v2 calls")
    called = {r["id"]: r for r in records}
    for t in tasks:
        if t.prompt is None:
            t.result.run_id = run_id
    v2 = [called.get(t.result.id) or asdict(t.result) for t in tasks]
    truth = load_truth()
    v2 = [{**r, "truth": truth[r["id"]]} for r in v2]
    from src import judge
    _, jstats = judge.judge_rows(v2, judge_generator, budget=JUDGE_BUDGET)
    return v2, {"gen": gstats, "judge": jstats, "run_id": run_id}


def write_bq(v2: list[dict]) -> None:
    from google.cloud import bigquery

    from src.answer import _schemas
    from src.bq import get_client
    from src.ingest import table_id
    schema = _schemas()[0] + [bigquery.SchemaField("version", "STRING")]
    rows = [{**{k: v for k, v in r.items() if k != "truth"}, "created_at": r["created_at"] or None, "version": "v2"} for r in v2]
    cfg = bigquery.LoadJobConfig(schema=schema, write_disposition="WRITE_TRUNCATE")
    get_client().load_table_from_json(rows, table_id("results_v2"), job_config=cfg).result()


def load_v2() -> list[dict]:
    """v2 rows from BigQuery (empty if the step was never run)."""
    from src.bq import run_query
    try:
        rows = run_query("SELECT * EXCEPT(version) FROM results_v2 ORDER BY id")
    except Exception:  # table does not exist yet
        return []
    truth = load_truth()
    return [{**r, "truth": truth[r["id"]]} for r in rows]


def compare(v1_all: list[dict], v2: list[dict]) -> dict:
    """Paired v1 vs v2 on exactly the re-run (question, parent_child) rows, both scored with the same judge."""
    from src import judge
    ids = {r["id"] for r in v2}
    v1 = [dict(r) for r in v1_all if r["strategy"] == STRATEGY and r["id"] in ids]
    v1 = enrich(v1, judge.cached_verdicts(v1))
    v2 = enrich([dict(r) for r in v2], judge.cached_verdicts(v2))
    out = {"groups": {}, "rules": {}, "tokens": {}}
    for name, sel in (("bear rows (R06, R25)", lambda r: r["truth"]["rule_id"] in BEAR_RULES),
                      ("regression sample", lambda r: r["truth"]["rule_id"] not in BEAR_RULES)):
        for tag, rows in (("v1", v1), ("v2", v2)):
            g = [r for r in rows if sel(r)]
            out["groups"].setdefault(name, {})[tag] = {
                "n": len(g), "answered": sum(r["route"] == "answered" for r in g),
                "answered_correct": sum(r["outcome"] == "answered_correct" for r in g),
                "answered_wrong": sum(r["outcome"] == "answered_wrong" for r in g),
                "correct_any_route": sum(bool(r["correct"]) for r in g if not r["det"]["needs_person"]),
                "absent_answered": sum(r["route"] == "answered" for r in g if r["truth"]["case_type"] == "absent")}
    for tag, rows in (("v1", v1), ("v2", v2)):
        for c in CASE_TYPES:
            g = [r for r in rows if r["truth"]["case_type"] == c]
            out.setdefault("types", {}).setdefault(c, {})[tag] = (
                sum(r["outcome"] == "answered_correct" for r in g), sum(r["outcome"] == "answered_wrong" for r in g), len(g))
        by = defaultdict(Counter)
        for r in rows:
            by[r["truth"]["rule_id"]][r["outcome"]] += 1
        for rid, c in by.items():
            out["rules"].setdefault(rid, {})[tag] = c
        called = [r for r in rows if r["input_tokens"]]
        out["tokens"][tag] = {"calls": len(called), "input_tokens": sum(r["input_tokens"] for r in called),
                              "output_tokens": sum(r["output_tokens"] for r in called),
                              "cost_usd": sum(r["cost_usd"] for r in called)}
    return out


def print_compare(cmp: dict) -> None:
    print("\n=== v1 vs v2 (parent_child, paired rows; v2 designed after seeing v1)")
    for name, d in cmp["groups"].items():
        for tag in ("v1", "v2"):
            x = d[tag]
            print(f"{name:<22} {tag}: n {x['n']}  answered {x['answered']}  correct {x['answered_correct']}  "
                  f"wrong {x['answered_wrong']}  correct(any route) {x['correct_any_route']}  absent answered {x['absent_answered']}")
    print("per case type (answered correct / answered wrong / n):")
    for c, d in cmp["types"].items():
        print(f"  {c:<8} v1 {d['v1']}  v2 {d['v2']}")
    for tag, t in cmp["tokens"].items():
        print(f"tokens {tag}: {t['calls']} calls, in {t['input_tokens']:,}, out {t['output_tokens']:,}, ${t['cost_usd']:.4f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--run", action="store_true")
    g.add_argument("--report", action="store_true")
    a = ap.parse_args()
    v1 = load_rows()
    bear, reg = select(v1)
    rows = bear + reg
    if a.report:
        return print_compare(compare(v1, load_v2()))
    tasks = tasks_for(rows)
    cache = load_cache(CACHE_PATH)
    new = [t for t in tasks if t.prompt is not None and t.key not in cache]
    est = cost_usd(int(sum(len(t.prompt["system"] + t.prompt["user"]) for t in new) / 3.5), 300 * len(new))
    print(f"v2: {len(bear)} bear + {len(reg)} regression rows; {len(new)} new model calls, est ${est:.4f} "
          f"(+ judge about ${0.0003 * len(new):.4f}); caps gen ${GEN_BUDGET:.2f} judge ${JUDGE_BUDGET:.2f}")
    if a.dry_run:
        return
    from src import judge
    from src.generate import ClaudeGenerator
    v2, stats = run(rows, ClaudeGenerator(), ClaudeGenerator(judge.JUDGE_MODEL, judge.JUDGE_SCHEMA))
    judge.log_eval_run("v2-gen", MODEL, stats["gen"])
    judge.log_eval_run("v2-judge", judge.JUDGE_MODEL, stats["judge"])
    write_bq(v2)
    print(f"v2 done ({stats['run_id']}): gen {stats['gen']['api_calls']} calls ${stats['gen']['spent_usd']:.4f}, "
          f"judge {stats['judge']['api_calls']} calls ${stats['judge']['spent_usd']:.4f}")
    print_compare(compare(v1, load_v2()))


if __name__ == "__main__":
    main()
