"""LLM judge: is the answer's fact right, and does every claim come from the cited chunks?

Only facts are judged here; route, category and citations are checked deterministically in src/evaluate.py.
Cached in data/runs/judge.jsonl (never paid twice), capped by JUDGE_BUDGET_USD.
"""
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from src.budgeted import load_cache, run_budgeted
from src.eval_config import JUDGE_BUDGET_USD, JUDGE_MODEL, JUDGE_WORKERS
from src.generate import cost_usd
from src.generation_config import PRICES

JUDGE_CACHE = Path("data/runs/judge.jsonl")
JUDGE_VERSION = "v1"  # bump when the judge prompt changes, so old verdicts are not reused
assert JUDGE_MODEL in PRICES, "judge model needs a price"

JUDGE_SYSTEM = """You grade answers written by a zoo staff help bot. The zoo is invented, so its rules are often unusual. Do not use your own knowledge of zoos or animals: judge only against the answer key and the cited sources you are given.

You get: the question and the date it was asked, the answer key (expected key fact plus accepted variants, and possibly an OLD superseded value), the bot's answer, and the full text of the sources the bot cited.

Return JSON:
- fact_correct: true if the answer gives the expected key fact (or an accepted variant or clear equivalent) as the answer to the question and does not contradict it. False if it is missing, wrong, or buried under a different conclusion.
- presents_superseded_as_current: true only if the answer gives the OLD superseded value as the rule that applies now. Mentioning the old value as outdated is fine (false).
- supported_by_cited: true if every factual claim in the answer appears in the cited sources (rewording is fine; polite filler is fine). False if any claim is not in them.
- unsupported_claims: the claims that are not in the cited sources (empty list if none).
- note: one short sentence explaining the verdict."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "fact_correct": {"type": "boolean"},
        "presents_superseded_as_current": {"type": "boolean"},
        "supported_by_cited": {"type": "boolean"},
        "unsupported_claims": {"type": "array", "items": {"type": "string"}},
        "note": {"type": "string"},
    },
    "required": ["fact_correct", "presents_superseded_as_current", "supported_by_cited", "unsupported_claims", "note"],
    "additionalProperties": False,
}


@lru_cache(maxsize=1)
def _fixed_texts() -> dict[str, str]:
    from src.index import collection_name, get_chroma
    got = get_chroma().get_collection(collection_name("fixed")).get(include=["documents"])
    return dict(zip(got["ids"], got["documents"]))


def cited_texts(row: dict) -> dict[str, str]:
    """The exact text the model saw for each cited id (fixed chunk, or parent section)."""
    from src.retrieve import load_parents
    store = _fixed_texts() if row["strategy"] == "fixed" else {k: v["text"] for k, v in load_parents()["parent_child"].items()}
    return {c: store.get(c, "(id not found in index)") for c in row["cited_chunk_ids"] or []}


def needs_judging(row: dict) -> bool:
    """Rows that are answered at some threshold: a real answer whose only possible reason is low_confidence.

    Others (no_source, model_not_found, always_person, ...) are handed off at every threshold,
    so their fact correctness never changes a number.
    """
    return bool(row["raw_output"]) and row["answer"] is not None and bool(row["truth"]["expected_key_fact"]) \
        and set(row["reasons"]) <= {"low_confidence"}


def judge_prompt(row: dict) -> dict:
    t = row["truth"]
    variants = ", ".join(v for v in t["accepted_variants"].split("|") if v) or "-"
    old = f"\nOLD superseded value (wrong if given as current): {t['superseded_fact']}" if t["superseded_fact"] else ""
    sources = "\n\n".join(f"[{cid}]\n{text}" for cid, text in cited_texts(row).items()) or "(no sources cited)"
    user = (f"Question (asked {row['ts']}): {row['text']}\n\n"
            f"Answer key - expected key fact: {t['expected_key_fact']} (accepted variants: {variants}){old}\n\n"
            f"Bot answer: {row['answer']}\n\nCited sources:\n{sources}")
    return {"system": JUDGE_SYSTEM, "user": user}


def judge_key(row: dict) -> str:
    """The expected fact is part of the key: if the answer key changes, the verdict is redone."""
    return f"{row['id']}|{row['strategy']}|{row['prompt_hash']}|{JUDGE_MODEL}|{JUDGE_VERSION}|{row['truth']['expected_key_fact']}"


def estimate(rows: list[dict]) -> tuple[int, float]:
    """(new rows to judge, estimated USD) - about 3.5 characters per token, about 250 output tokens."""
    cache = load_cache(JUDGE_CACHE)
    todo = [r for r in rows if needs_judging(r) and judge_key(r) not in cache]
    chars = sum(len(p["system"] + p["user"]) for p in map(judge_prompt, todo))
    return len(todo), cost_usd(int(chars / 3.5), 250 * len(todo))


def judge_rows(rows: list[dict], generator, budget: float = JUDGE_BUDGET_USD,
               cache_path: Path = JUDGE_CACHE) -> tuple[dict[tuple, dict], dict]:
    """{(id, strategy): verdict} for every row that needs judging. Raises BudgetExceeded past the cap."""
    todo = [r for r in rows if needs_judging(r)]

    def call(r: dict) -> tuple[dict, float]:
        g = generator.generate(judge_prompt(r))
        verdict = json.loads(g.raw_text) if g.raw_text else {}
        c = cost_usd(g.input_tokens, g.output_tokens)
        return {**verdict, "model": g.model, "input_tokens": g.input_tokens, "output_tokens": g.output_tokens,
                "cost_usd": c}, c

    records, stats = run_budgeted(todo, judge_key, call, budget, JUDGE_WORKERS, cache_path, "judged")
    return {(r["id"], r["strategy"]): rec for r, rec in zip(todo, records)}, stats


def cached_verdicts(rows: list[dict]) -> dict[tuple, dict]:
    """Verdicts already paid for (free)."""
    cache = load_cache(JUDGE_CACHE)
    return {(r["id"], r["strategy"]): cache[judge_key(r)] for r in rows if judge_key(r) in cache}


def log_eval_run(kind: str, model: str, stats: dict) -> None:
    """One row per paid eval run in BigQuery eval_runs (append)."""
    from google.cloud import bigquery

    from src.bq import get_client
    from src.ingest import table_id
    F = bigquery.SchemaField
    schema = [F("run_id", "STRING"), F("kind", "STRING"), F("model", "STRING"), F("started_at", "TIMESTAMP"),
              F("api_calls", "INT64"), F("cache_hits", "INT64"), F("spent_usd", "FLOAT64"), F("status", "STRING")]
    now = datetime.now(timezone.utc)
    row = {"run_id": now.strftime(f"{kind}-%Y%m%dT%H%M%S"), "kind": kind, "model": model, "started_at": now.isoformat(),
           "api_calls": stats["api_calls"], "cache_hits": stats["cache_hits"],
           "spent_usd": round(stats["spent_usd"], 6), "status": stats["status"]}
    cfg = bigquery.LoadJobConfig(schema=schema, write_disposition="WRITE_APPEND")
    get_client().load_table_from_json([row], table_id("eval_runs"), job_config=cfg).result()
