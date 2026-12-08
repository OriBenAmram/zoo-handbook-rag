"""Answer pipeline: clean question -> retrieve -> (no source? stop) -> prompt -> model -> validate -> route.

Run:  python -m src.answer --dry-run            retrieval only: calls needed + cost estimate (free)
      python -m src.answer --id Q-0140         one question, both strategies, printed in full (not written)
      python -m src.answer --limit 5           first 5 questions, both strategies -> BigQuery
      python -m src.answer --all               every clean question -> BigQuery
Add --offline to read questions from data/raw/ instead of BigQuery (results still go to BigQuery).

Safety: a local cache (data/runs/results.jsonl) means the same prompt is never paid for twice,
and the run stops calling the model once spent passes BUDGET_USD.
"""
import argparse
import hashlib
import json
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from src.chunk_config import STRATEGIES
from src.generate import cost_usd
from src.generation_config import BUDGET_USD, MODEL, THRESHOLD, WORKERS
from src.prompt import NOT_FOUND_ANSWER, build_prompt
from src.retrieve import retrieve
from src.validate import check, parse_output, route

CACHE_PATH = Path("data/runs/results.jsonl")


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Result:
    id: str
    strategy: str
    ts: str
    text: str
    retrieved_ids: list[str]
    top_similarity: float | None
    route: str = "human_review"
    reasons: list[str] = field(default_factory=list)
    category: str | None = None
    confidence: float | None = None
    answer: str | None = None
    cited_chunk_ids: list[str] = field(default_factory=list)
    raw_output: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    model: str = ""  # as returned by the API; "" when no call was made
    stop_reason: str = ""
    prompt_hash: str = ""
    run_id: str = ""  # the run that paid for this answer
    created_at: str = ""


@dataclass
class Task:
    """One (question, strategy) after retrieval: either already final (no source) or a prompt to send."""
    result: Result
    prompt: dict | None = None

    @property
    def key(self) -> str:
        return f"{self.result.id}|{self.result.strategy}|{self.result.prompt_hash}|{MODEL}"


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("gen-%Y%m%dT%H%M%S")


def _iso(ts) -> str:
    return ts.isoformat() if isinstance(ts, datetime) else str(ts)


def prepare(q: dict, strategy: str) -> Task:
    """Retrieve and build the prompt. No source passes the cutoff -> final 'not found', no model call."""
    r = retrieve(q["text"], strategy)
    res = Result(q["id"], strategy, _iso(q["ts"]), q["text"], [h.source_id for h in r.sources],
                 max((h.similarity for h in r.sources), default=None))
    if r.not_found:
        res.reasons, res.answer = ["no_source"], NOT_FOUND_ANSWER
        return Task(res)
    prompt = build_prompt(q["text"], q["ts"], r.sources)
    res.prompt_hash = hashlib.sha256((prompt["system"] + prompt["user"]).encode()).hexdigest()[:16]
    return Task(res, prompt)


def finish(task: Task, gen, run_id: str, threshold: float = THRESHOLD) -> Result:
    """Fill a prepared result from the model reply: parse, check, route, tokens, cost."""
    res = task.result
    res.raw_output, res.model, res.stop_reason = gen.raw_text, gen.model, gen.stop_reason
    res.input_tokens, res.output_tokens = gen.input_tokens, gen.output_tokens
    res.cost_usd = round(cost_usd(gen.input_tokens, gen.output_tokens), 8)
    res.run_id, res.created_at = run_id, datetime.now(timezone.utc).isoformat()
    out, reasons = parse_output(gen.raw_text)
    if out is not None:
        res.category, res.confidence = out["category"], float(out["confidence"])
        res.answer, res.cited_chunk_ids = out["answer"], out["cited_chunk_ids"]
        reasons = check(out, res.retrieved_ids, threshold)
    res.reasons, res.route = reasons, route(reasons)
    return res


def answer_question(q: dict, strategy: str, generator, run_id: str = "adhoc") -> Result:
    """The whole pipeline for one question and one strategy (no cache, no budget)."""
    task = prepare(q, strategy)
    return task.result if task.prompt is None else finish(task, generator.generate(task.prompt), run_id)


def load_cache(path: Path = CACHE_PATH) -> dict[str, dict]:
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["key"]: r["result"] for r in rows}


def run_all(questions: list[dict], generator, strategies=tuple(STRATEGIES), budget: float = BUDGET_USD,
            workers: int = WORKERS, cache_path: Path = CACHE_PATH, run_id: str | None = None) -> tuple[list[Result], dict]:
    """Every question x strategy. Cached prompts are reused; new calls run in parallel until the budget is passed.

    Raises BudgetExceeded (after saving every paid answer to the cache) if spent passes `budget`.
    """
    run_id = run_id or new_run_id()
    tasks = [prepare(q, s) for q in questions for s in strategies]
    cache = load_cache(cache_path)
    results, todo = [], []
    for t in tasks:
        if t.prompt is None:
            t.result.run_id = run_id
            results.append(t.result)
        elif t.key in cache:
            results.append(Result(**cache[t.key]))
        else:
            todo.append(t)
    stats = {"run_id": run_id, "rows": len(tasks), "no_source": sum(t.prompt is None for t in tasks),
             "cache_hits": len(tasks) - len(todo) - sum(t.prompt is None for t in tasks),
             "api_calls": 0, "spent_usd": 0.0, "status": "ok"}
    lock = threading.Lock()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    def call(t: Task) -> Result:
        res = finish(t, generator.generate(t.prompt), run_id)
        with lock:  # count, save to cache at once: nothing paid is ever lost
            stats["api_calls"] += 1
            stats["spent_usd"] += res.cost_usd
            with cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": t.key, "result": asdict(res)}) + "\n")
            if stats["api_calls"] % 25 == 0 or stats["api_calls"] == len(todo):
                print(f"  {stats['api_calls']}/{len(todo)} calls, ${stats['spent_usd']:.4f}", flush=True)
        return res

    pending, queue = set(), iter(todo)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while len(pending) < workers and stats["spent_usd"] <= budget:
                t = next(queue, None)
                if t is None:
                    break
                pending.add(pool.submit(call, t))
            if not pending:
                break
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            results += [f.result() for f in done]
    if stats["spent_usd"] > budget:
        stats["status"] = "budget_exceeded"
        raise BudgetExceeded(f"spent ${stats['spent_usd']:.4f} > budget ${budget:.2f} after "
                             f"{stats['api_calls']} calls; paid answers are cached in {cache_path}")
    order = {(t.result.id, t.result.strategy): i for i, t in enumerate(tasks)}
    return sorted(results, key=lambda r: order[(r.id, r.strategy)]), stats


# ---------------- BigQuery ----------------
def _schemas():
    from google.cloud import bigquery
    F = bigquery.SchemaField
    result = [F("id", "STRING", "REQUIRED"), F("strategy", "STRING", "REQUIRED"), F("ts", "TIMESTAMP"),
              F("text", "STRING"), F("retrieved_ids", "STRING", "REPEATED"), F("top_similarity", "FLOAT64"),
              F("route", "STRING"), F("reasons", "STRING", "REPEATED"), F("category", "STRING"),
              F("confidence", "FLOAT64"), F("answer", "STRING"), F("cited_chunk_ids", "STRING", "REPEATED"),
              F("raw_output", "STRING"), F("input_tokens", "INT64"), F("output_tokens", "INT64"),
              F("cost_usd", "FLOAT64"), F("model", "STRING"), F("stop_reason", "STRING"),
              F("prompt_hash", "STRING"), F("run_id", "STRING"), F("created_at", "TIMESTAMP")]
    runs = [F("run_id", "STRING", "REQUIRED"), F("started_at", "TIMESTAMP"), F("model", "STRING"),
            F("threshold", "FLOAT64"), F("questions", "INT64"), F("rows", "INT64"), F("no_source", "INT64"),
            F("cache_hits", "INT64"), F("api_calls", "INT64"), F("spent_usd", "FLOAT64"),
            F("total_cost_usd", "FLOAT64"), F("cost_per_question_usd", "FLOAT64"),
            F("input_tokens", "INT64"), F("output_tokens", "INT64"), F("answered", "INT64"),
            F("human_review", "INT64"), F("budget_usd", "FLOAT64"), F("status", "STRING")]
    return result, runs


def run_summary(results: list[Result], stats: dict, started_at: str) -> dict:
    """One generation_runs row. Cost per question = total cost of all rows / (questions x strategies)."""
    total = sum(r.cost_usd for r in results)
    return {**stats, "started_at": started_at, "model": MODEL, "threshold": THRESHOLD,
            "questions": len({r.id for r in results}), "spent_usd": round(stats["spent_usd"], 6),
            "total_cost_usd": round(total, 6), "cost_per_question_usd": round(total / max(1, len(results)), 8),
            "input_tokens": sum(r.input_tokens for r in results), "output_tokens": sum(r.output_tokens for r in results),
            "answered": sum(r.route == "answered" for r in results),
            "human_review": sum(r.route == "human_review" for r in results), "budget_usd": BUDGET_USD}


def write_results(results: list[Result], summary: dict) -> dict[str, int]:
    """answered / human_review: WRITE_TRUNCATE (a rerun replaces). generation_runs: WRITE_APPEND (history)."""
    from google.cloud import bigquery

    from src.bq import ensure_dataset, get_client
    from src.ingest import table_id
    client = get_client()
    ensure_dataset(client)
    result_schema, run_schema = _schemas()
    counts = {}
    for table in ("answered", "human_review"):
        rows = [{**asdict(r), "created_at": r.created_at or None} for r in results if r.route == table]
        cfg = bigquery.LoadJobConfig(schema=result_schema, write_disposition="WRITE_TRUNCATE")
        client.load_table_from_json(rows, table_id(table), job_config=cfg).result()
        counts[table] = len(rows)
    cfg = bigquery.LoadJobConfig(schema=run_schema, write_disposition="WRITE_APPEND")
    client.load_table_from_json([summary], table_id("generation_runs"), job_config=cfg).result()
    return counts


# ---------------- CLI ----------------
def dry_run(questions: list[dict]) -> None:
    """Retrieval only: how many model calls a full run needs and what it would cost (rough token estimate)."""
    cache = load_cache()
    for s in STRATEGIES:
        tasks = [prepare(q, s) for q in questions]
        calls = [t for t in tasks if t.prompt is not None]
        new = [t for t in calls if t.key not in cache]
        est_in = sum(len(t.prompt["system"] + t.prompt["user"]) / 3.5 for t in new)  # ~3.5 chars per token
        est = cost_usd(int(est_in), 300 * len(new))
        print(f"{s:<13} questions {len(tasks)}  no_source {len(tasks) - len(calls)}  calls {len(calls)} "
              f"(new {len(new)})  est. input tokens {est_in:,.0f}  est. cost ${est:.3f}")


def show(res: Result) -> None:
    print(f"\n--- {res.strategy}: retrieved {res.retrieved_ids}")
    print(f"raw output: {res.raw_output or '(no model call)'}")
    print(f"reasons: {res.reasons or 'none'}  ->  {res.route.upper()}")
    print(f"tokens in/out {res.input_tokens}/{res.output_tokens}  cost ${res.cost_usd:.6f}  model {res.model or '-'}")


def main() -> None:
    from src.rag_demo import load_questions
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--id")
    g.add_argument("--limit", type=int)
    g.add_argument("--all", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--budget", type=float, default=BUDGET_USD)
    a = ap.parse_args()

    qs = list(load_questions(a.offline).values())
    if a.dry_run:
        return dry_run(qs)
    from src.generate import ClaudeGenerator
    gen = ClaudeGenerator()
    if a.id:
        q = next(q for q in qs if q["id"] == a.id)
        print(f"{q['id']} | {q['ts']} | {q['text']}")
        for s in STRATEGIES:
            show(answer_question(q, s, gen))
        return
    qs = qs[:a.limit] if a.limit else qs
    started = datetime.now(timezone.utc).isoformat()
    print(f"model {MODEL}, threshold {THRESHOLD}, budget ${a.budget:.2f}, {len(qs)} questions x {len(STRATEGIES)} strategies")
    results, stats = run_all(qs, gen, budget=a.budget)
    summary = run_summary(results, stats, started)
    counts = write_results(results, summary)
    print(json.dumps({k: summary[k] for k in ("run_id", "model", "rows", "no_source", "cache_hits", "api_calls",
                                              "spent_usd", "total_cost_usd", "cost_per_question_usd",
                                              "input_tokens", "output_tokens")}, indent=1))
    print(f"BigQuery: answered {counts['answered']}, human_review {counts['human_review']}, +1 row in generation_runs")


if __name__ == "__main__":
    main()
