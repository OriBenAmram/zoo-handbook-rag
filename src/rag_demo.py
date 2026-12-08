"""See retrieval and the final prompt for real questions. No model call (that is Phase 5).

Run:  python -m src.rag_demo --id Q-0219                      one clean question from BigQuery
      python -m src.rag_demo --text "..." --ts 2026-11-17T09:12:03Z
      python -m src.rag_demo --examples                        5 full example prompts
      python -m src.rag_demo --scores                          top-1 similarity per case type vs the cutoff
Add --offline to read questions from data/raw/ (parsed like Phase 2) instead of BigQuery.
"""
import argparse
import csv
from pathlib import Path
from statistics import median

from src.chunk_config import STRATEGIES
from src.prompt import build_prompt
from src.retrieval_config import CUTOFF, TOP_K
from src.retrieve import RetrievalResult, retrieve, search

TRUTH_PATH = Path("data/truth.csv")
EXAMPLE_RULES = (  # (label, pick)
    ("A: lemur rule with a far exception (asked on a Tuesday)", lambda t, q: t["rule_id"] == "R01" and _weekday(q) == 1),
    ("A, funny: restless hippos on a Tuesday evening", lambda t, q: t["rule_id"] == "R02"),
    ("updated: bear area closing time (old 18:00, memo 20:00)", lambda t, q: t["rule_id"] == "R06"),
    ("B: flamingo pump code buried in the logbook", lambda t, q: t["rule_id"] == "R16"),
    ("absent: koalas (the zoo has none)", lambda t, q: t["case_type"] == "absent" and "koala" in q["text"].lower()),
)


def _weekday(q: dict) -> int:
    from src.prompt import _as_datetime
    return _as_datetime(q["ts"]).weekday()  # Monday = 0


def load_questions(offline: bool = False) -> dict[str, dict]:
    """Clean questions {id: {id, ts, text}}: BigQuery clean_questions, or the raw file parsed locally."""
    if offline:
        from src.clean import parse_file
        from src.ingest import RAW_FILE
        _, staging, _ = parse_file(RAW_FILE)
        out = {}
        for r in staging:  # same dedupe rule as sql/clean_questions.sql: first line wins
            out.setdefault(r["id"], {"id": r["id"], "ts": r["ts"], "text": r["text"]})
        return out
    from src.bq import run_query
    return {r["id"]: r for r in run_query("SELECT id, ts, text FROM clean_questions ORDER BY id")}


def load_truth() -> dict[str, dict]:
    with TRUTH_PATH.open(encoding="utf-8") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def show_retrieval(r: RetrievalResult) -> None:
    print(f"\n--- {r.strategy}: {len(r.sources)} source(s) kept, {len(r.dropped)} dropped by cutoff {CUTOFF}")
    for h in r.sources:
        via = f"  (found via child {h.matched_child_id})" if h.matched_child_id else ""
        old = f"  SUPERSEDED by {h.superseded_by}" if h.superseded_by else ""
        print(f"  KEEP {h.similarity:.2f}  {h.source_id:<12} {h.title} / {h.section or '-'}{via}{old}")
    for h in r.dropped[:3]:
        print(f"  drop {h.similarity:.2f}  {h.source_id:<12} {h.title} / {h.section or '-'}")
    if r.not_found:
        print("  -> NOT FOUND: no model call, goes to human_review")


def show_question(q: dict, show_prompt_for: tuple[str, ...] = tuple(STRATEGIES)) -> None:
    print(f"\n{'=' * 100}\n{q['id']} | ts={q['ts']} | {q['text']}")
    for strategy in STRATEGIES:
        r = retrieve(q["text"], strategy)
        show_retrieval(r)
        if strategy in show_prompt_for and not r.not_found:
            p = build_prompt(q["text"], q["ts"], r.sources)
            print(f"\n>>> PROMPT ({strategy}) - user message; system prompt printed once above\n{p['user']}")


def examples(offline: bool) -> None:
    """5 full prompts the owner should read: one per interesting case type."""
    from src.prompt import SYSTEM_PROMPT
    qs, truth = load_questions(offline), load_truth()
    print(f">>> SYSTEM PROMPT (same for every question)\n{SYSTEM_PROMPT}")
    for label, pick in EXAMPLE_RULES:
        q = next(q for qid, q in qs.items() if qid in truth and pick(truth[qid], q))
        print(f"\n\n##### {label}")
        show_question(q, show_prompt_for=("parent_child",))


def scores(offline: bool) -> None:
    """Top-1 similarity per case type and strategy: does the cutoff separate answerable from absent?"""
    qs, truth = load_questions(offline), load_truth()
    rows = [(truth[qid]["case_type"], q["text"]) for qid, q in qs.items() if qid in truth]
    print(f"{len(rows)} clean questions, cutoff {CUTOFF}, top-k {TOP_K}")
    for strategy in STRATEGIES:
        by_type: dict[str, list[float]] = {}
        for case, text in rows:
            by_type.setdefault(case, []).append(search(text, strategy, n=1)[0].similarity)
        print(f"\n=== {strategy}   top-1 similarity        below cutoff = 'not found'")
        print(f"{'case':<9}{'n':>4}{'min':>7}{'median':>8}{'max':>7}   below cutoff")
        for case in ("A", "B", "C", "updated", "mixed", "absent"):
            s = by_type.get(case, [])
            if s:
                below = sum(x < CUTOFF for x in s)
                print(f"{case:<9}{len(s):>4}{min(s):>7.2f}{median(s):>8.2f}{max(s):>7.2f}   {below:>3} ({below / len(s):.0%})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id")
    ap.add_argument("--text")
    ap.add_argument("--ts", default="2026-11-17T09:12:03Z")
    ap.add_argument("--examples", action="store_true")
    ap.add_argument("--scores", action="store_true")
    ap.add_argument("--offline", action="store_true", help="read data/raw instead of BigQuery")
    a = ap.parse_args()
    if a.examples:
        return examples(a.offline)
    if a.scores:
        return scores(a.offline)
    if a.id:
        return show_question(load_questions(a.offline)[a.id])
    if a.text:
        return show_question({"id": "(typed)", "ts": a.ts, "text": a.text})
    ap.print_help()


if __name__ == "__main__":
    main()
