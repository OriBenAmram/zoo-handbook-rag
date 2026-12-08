"""Paid API calls, safely: a local JSONL cache (never pay twice) + a hard budget cap + a small thread pool.

Used by the answer pipeline (src/answer.py) and the judge (src/judge.py).
"""
import json
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Callable


class BudgetExceeded(RuntimeError):
    pass


def load_cache(path: Path) -> dict[str, dict]:
    """{key: record} from a JSONL file of {"key": ..., "result": ...} lines."""
    if not Path(path).exists():
        return {}
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["key"]: r["result"] for r in rows}


def run_budgeted(items: list, key: Callable, call: Callable, budget: float, workers: int,
                 cache_path: Path, label: str = "calls") -> tuple[list[dict], dict]:
    """Records for `items` in order. Cached keys are reused; `call(item) -> (record, cost_usd)` runs for the rest.

    Stops submitting once spent passes `budget`, saves every paid record, then raises BudgetExceeded.
    """
    cache_path = Path(cache_path)
    cache = load_cache(cache_path)
    out: list = [cache.get(key(it)) for it in items]
    todo = [i for i, rec in enumerate(out) if rec is None]
    stats = {"cache_hits": len(items) - len(todo), "api_calls": 0, "spent_usd": 0.0, "status": "ok"}
    lock = threading.Lock()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    def run(i: int) -> None:
        record, cost = call(items[i])
        with lock:  # count and save at once: nothing paid is ever lost
            out[i] = record
            stats["api_calls"] += 1
            stats["spent_usd"] += cost
            with cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key(items[i]), "result": record}) + "\n")
            if stats["api_calls"] % 25 == 0 or stats["api_calls"] == len(todo):
                print(f"  {stats['api_calls']}/{len(todo)} {label}, ${stats['spent_usd']:.4f}", flush=True)

    pending, queue = set(), iter(todo)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while len(pending) < workers and stats["spent_usd"] <= budget:
                i = next(queue, None)
                if i is None:
                    break
                pending.add(pool.submit(run, i))
            if not pending:
                break
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for f in done:
                f.result()  # re-raise API errors
    if stats["spent_usd"] > budget:
        stats["status"] = "budget_exceeded"
        raise BudgetExceeded(f"spent ${stats['spent_usd']:.4f} > budget ${budget:.2f} after "
                             f"{stats['api_calls']} {label}; paid records are cached in {cache_path}")
    return out, stats
