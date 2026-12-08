"""Evaluation of the Phase 5 results against data/truth.csv.

Run:  python -m src.evaluate --report         free: deterministic checks + judge cache -> tables
      python -m src.evaluate --dry-run        free: rows the judge would see + cost estimate
      python -m src.evaluate --judge          PAID (capped): LLM judge for fact correctness + grounding
Deterministic first (route, category, gold document cited, key-fact match); the judge only decides facts.
"""
import argparse
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

from src.domain import ALL_RULES

TRUTH_PATH = Path("data/truth.csv")
CASE_TYPES = ("A", "B", "C", "updated", "mixed", "absent")
BUCKETS = ("answered_correct", "answered_wrong", "handed_off_correctly", "handed_off_unnecessarily")
RULES = {r.rule_id: r for r in ALL_RULES}


def doc_of(chunk_id: str) -> str:
    """kb-03-p2-c1 / kb-03-f4 / kb-07-w5 -> kb-03"""
    return "-".join(chunk_id.split("-")[:2])


def split_of(qid: str) -> str:
    """Deterministic 50/50 split by id hash: 'tune' picks the threshold, 'test' reports it."""
    return "tune" if int(hashlib.sha256(qid.encode()).hexdigest()[:8], 16) % 2 == 0 else "test"


def load_truth(path: Path = TRUTH_PATH) -> dict[str, dict]:
    with Path(path).open(encoding="utf-8") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def load_rows() -> list[dict]:
    """Phase 5 results (both BigQuery tables) joined with the answer key."""
    from src.bq import run_query
    truth = load_truth()
    rows = run_query("SELECT * FROM answered UNION ALL SELECT * FROM human_review ORDER BY id, strategy")
    return [{**r, "truth": truth[r["id"]]} for r in rows]


def key_fact_match(answer: str | None, truth: dict) -> bool:
    """Case-insensitive substring match of the key fact or one of its accepted variants."""
    if not answer or not truth["expected_key_fact"]:
        return False
    facts = [truth["expected_key_fact"]] + [v for v in truth["accepted_variants"].split("|") if v]
    return any(f.lower() in answer.lower() for f in facts)


def deterministic(row: dict) -> dict:
    """Free checks for one row."""
    t = row["truth"]
    expected_docs = [d for d in t["expected_doc_id"].split("|") if d]
    cited_docs = {doc_of(c) for c in row["cited_chunk_ids"] or []}
    rule = RULES.get(t["rule_id"])
    old_doc = rule.old_doc_id if rule else None
    return {
        "needs_person": t["needs_person"] == "true",
        "expected_route": "human_review" if t["needs_person"] == "true" else "answered",
        "category_ok": row["category"] == t["true_category"],
        "gold_retrieved": any(doc_of(c) in expected_docs for c in row["retrieved_ids"] or []),
        "gold_cited": any(d in cited_docs for d in expected_docs),
        "both_gold_cited": len(expected_docs) > 1 and all(d in cited_docs for d in expected_docs),
        "key_fact_match": key_fact_match(row["answer"], t),
        "cites_superseded_doc": bool(old_doc) and old_doc in cited_docs,
    }


def route_at(row: dict, threshold: float) -> str:
    """The route this row would get at another confidence threshold (other reasons stay as they were)."""
    other = [r for r in row["reasons"] if r != "low_confidence"]
    if other or row["confidence"] is None or row["confidence"] < threshold:
        return "human_review"
    return "answered"


def is_correct(row: dict, judged: dict | None) -> bool:
    """Correct = right fact (judge, or key-fact match when not judged) + gold doc cited + old value not used."""
    d = row["det"]
    if judged is None:
        return d["key_fact_match"] and d["gold_cited"]
    return judged["fact_correct"] and d["gold_cited"] and not judged["presents_superseded_as_current"]


def outcome(row: dict, route: str) -> tuple[str, str]:
    """(bucket, sub-reason) for one row at a given route."""
    d = row["det"]
    if route == "answered":
        if d["needs_person"]:
            return "answered_wrong", "should_hand_off"
        if row["correct"]:
            return "answered_correct", ""
        return "answered_wrong", "wrong_source" if not d["gold_cited"] else "wrong_fact"
    if d["needs_person"]:
        return "handed_off_correctly", ""
    first = [r for r in row["reasons"] if r != "low_confidence"] or row["reasons"]
    return "handed_off_unnecessarily", first[0] if first else "?"


def enrich(rows: list[dict], judgments: dict[tuple, dict]) -> list[dict]:
    """Add det checks, judge verdict, correctness, split, and the actual-route outcome to every row."""
    for r in rows:
        r["det"] = deterministic(r)
        r["judge"] = judgments.get((r["id"], r["strategy"]))
        r["correct"] = is_correct(r, r["judge"])
        r["split"] = split_of(r["id"])
        r["outcome"], r["outcome_reason"] = outcome(r, r["route"])
    return rows


# ---------------- tables ----------------
def bucket_table(rows: list[dict], route_fn=lambda r: r["route"]) -> dict:
    """{strategy: {case_type: Counter(bucket)}}"""
    t: dict = defaultdict(lambda: defaultdict(Counter))
    for r in rows:
        t[r["strategy"]][r["truth"]["case_type"]][outcome(r, route_fn(r))[0]] += 1
    return t


def kpis(rows: list[dict], route_fn=lambda r: r["route"]) -> dict:
    """The owner's KPIs on a set of rows (one strategy)."""
    answerable = [r for r in rows if not r["det"]["needs_person"]]
    no_answer = [r for r in rows if r["det"]["needs_person"]]
    answered = [r for r in rows if route_fn(r) == "answered"]
    correct = [r for r in answered if outcome(r, "answered")[0] == "answered_correct"]
    auto = sum(route_fn(r) == "answered" for r in answerable) / max(1, len(answerable))
    acc = len(correct) / max(1, len(answered))
    return {"n": len(rows), "answered": len(answered), "auto_handling": auto, "accuracy": acc,
            "wrong_among_answered": 1 - acc if answered else 0.0,
            "no_answer_answered": sum(route_fn(r) == "answered" for r in no_answer) / max(1, len(no_answer)),
            "cost_usd": sum(r["cost_usd"] or 0 for r in rows)}


def print_buckets(rows: list[dict]) -> None:
    t = bucket_table(rows)
    for s in sorted(t):
        print(f"\n=== {s}: outcome per case type (actual route, threshold 0.70)")
        print(f"{'case':<9}" + "".join(f"{b:>27}" for b in BUCKETS))
        for c in CASE_TYPES:
            print(f"{c:<9}" + "".join(f"{t[s][c][b]:>27}" for b in BUCKETS))
        tot = Counter()
        for c in CASE_TYPES:
            tot.update(t[s][c])
        print(f"{'total':<9}" + "".join(f"{tot[b]:>27}" for b in BUCKETS))


def print_categories(rows: list[dict]) -> None:
    print("\n=== category accuracy (rows where the model gave a category)")
    for s in sorted({r["strategy"] for r in rows}):
        by = defaultdict(lambda: [0, 0])
        for r in rows:
            if r["strategy"] == s and r["category"]:
                by[r["truth"]["true_category"]][0] += r["det"]["category_ok"]
                by[r["truth"]["true_category"]][1] += 1
        print(f"{s:<13}" + "  ".join(f"{c} {ok}/{n}" for c, (ok, n) in sorted(by.items())))


def grounding_report(rows: list[dict]) -> dict:
    """Citation and grounding checks on the actual routes (threshold 0.70)."""
    rep = {}
    for s in sorted({r["strategy"] for r in rows}):
        sr = [r for r in rows if r["strategy"] == s]
        ans = [r for r in sr if r["route"] == "answered"]
        upd = [r for r in ans if r["truth"]["case_type"] == "updated"]
        absent = [r for r in sr if r["truth"]["case_type"] == "absent"]
        rep[s] = {
            "answered": len(ans),
            "cited_not_retrieved": sum("cited_not_retrieved" in r["reasons"] for r in sr),
            "unsupported": [r for r in ans if r["judge"] and not r["judge"]["supported_by_cited"]],
            "updated_answered": len(upd),
            "updated_cites_old_doc": sum(r["det"]["cites_superseded_doc"] for r in upd),
            "updated_old_as_current": sum(bool(r["judge"]) and r["judge"]["presents_superseded_as_current"] for r in upd),
            "updated_correct": sum(r["outcome"] == "answered_correct" for r in upd),
            "absent_total": len(absent),
            "absent_answered": sum(r["route"] == "answered" for r in absent),
            "absent_not_found_text": sum((r["answer"] or "").lower().startswith("not found") for r in absent),
        }
    return rep


def print_grounding(rows: list[dict]) -> None:
    rep = grounding_report(rows)
    print("\n=== citations and grounding (actual routes)")
    for s, g in rep.items():
        print(f"{s:<13} answered {g['answered']}  cited-not-retrieved {g['cited_not_retrieved']}  "
              f"claims not in cited chunks {len(g['unsupported'])}/{g['answered']}")
        print(f"{'':<13} updated: answered {g['updated_answered']}, correct {g['updated_correct']}, cite the old doc too "
              f"{g['updated_cites_old_doc']}, give the old value as current {g['updated_old_as_current']}")
        print(f"{'':<13} absent animals: {g['absent_answered']}/{g['absent_total']} answered, "
              f"{g['absent_not_found_text']} say 'not found'")
    giraffe = [r for r in rows if r["id"] == "Q-0002"]
    for r in giraffe:
        print(f"giraffe {r['id']} {r['strategy']}: cites {r['cited_chunk_ids']} -> {r['outcome']}; "
              f"old value as current: {r['judge'] and r['judge']['presents_superseded_as_current']}")


def sweep(rows: list[dict], thresholds=None) -> dict:
    """{strategy: [(threshold, kpis, meets_all)]}; routes recomputed from stored confidence, no new calls."""
    from src.eval_config import TARGET_ACCURACY, TARGET_AUTO, TARGET_WRONG, THRESHOLDS
    out = {}
    for s in sorted({r["strategy"] for r in rows}):
        sr = [r for r in rows if r["strategy"] == s]
        res = []
        for t in thresholds or THRESHOLDS:
            k = kpis(sr, lambda r, t=t: route_at(r, t))
            ok = {"auto": k["auto_handling"] >= TARGET_AUTO, "accuracy": k["accuracy"] >= TARGET_ACCURACY,
                  "no_answer": k["no_answer_answered"] <= TARGET_WRONG}
            res.append((t, k, ok))
        out[s] = res
    return out


def choose_threshold(sweep_rows: list[tuple]) -> tuple[float, str]:
    """On the tune half: the lowest threshold meeting all three targets (most automation).
    If none does: the threshold with the highest accuracy (ties -> lower threshold)."""
    meets = [t for t, _, ok in sweep_rows if all(ok.values())]
    if meets:
        return min(meets), "lowest threshold meeting all three targets on the tune half"
    best = max(sweep_rows, key=lambda x: (round(x[1]["accuracy"], 4), -x[0]))
    return best[0], "no threshold meets all targets on the tune half; highest accuracy chosen"


def print_sweep(rows: list[dict]) -> dict:
    """Tune half: sweep + choice per strategy. Test half: the chosen threshold, reported honestly."""
    chosen = {}
    for half in ("tune", "test"):
        sw = sweep([r for r in rows if r["split"] == half])
        for s, res in sw.items():
            if half == "tune":
                chosen[s] = choose_threshold(res)
                print(f"\n=== sweep {s} (tune half, n={res[0][1]['n']})   auto>=60% / accuracy>=95% / no-answer answered<=5%")
                print(f"{'thr':>5}{'auto':>8}{'accuracy':>10}{'wrong|ans':>11}{'no-ans ans':>12}{'answered':>10}  meets")
                for t, k, ok in res:
                    mark = "".join("✓" if ok[x] else "✗" for x in ("auto", "accuracy", "no_answer"))
                    print(f"{t:>5.2f}{k['auto_handling']:>8.1%}{k['accuracy']:>10.1%}{k['wrong_among_answered']:>11.1%}"
                          f"{k['no_answer_answered']:>12.1%}{k['answered']:>10}  {mark}")
                print(f"chosen {chosen[s][0]:.2f}: {chosen[s][1]}")
            else:
                t = chosen[s][0]
                k = next(k for tt, k, _ in res if tt == t)
                print(f"TEST half {s} at {t:.2f}: auto {k['auto_handling']:.1%}  accuracy {k['accuracy']:.1%}  "
                      f"no-answer answered {k['no_answer_answered']:.1%}  (n={k['n']})")
    return chosen


def spot_check(rows: list[dict], n: int = 20, seed: int = 7) -> list[dict]:
    """A fixed random sample of answered rows for a human citation spot-check."""
    import random
    ans = [r for r in rows if r["route"] == "answered" and r["judge"]]
    return random.Random(seed).sample(ans, min(n, len(ans)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--report", action="store_true")
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--judge", action="store_true")
    a = ap.parse_args()
    from src import judge
    rows = load_rows()
    if a.dry_run:
        n, est = judge.estimate(rows)
        print(f"judge: {sum(map(judge.needs_judging, rows))} rows need a verdict, {n} not cached; "
              f"estimated ${est:.4f} (cap ${judge.JUDGE_BUDGET_USD:.2f})")
        return
    if a.judge:
        from src.generate import ClaudeGenerator
        n, est = judge.estimate(rows)
        print(f"judging {n} new rows with {judge.JUDGE_MODEL}, estimated ${est:.4f}, cap ${judge.JUDGE_BUDGET_USD:.2f}")
        _, stats = judge.judge_rows(rows, ClaudeGenerator(judge.JUDGE_MODEL, judge.JUDGE_SCHEMA))
        judge.log_eval_run("judge", judge.JUDGE_MODEL, stats)
        print(f"judge done: {stats['api_calls']} calls, {stats['cache_hits']} cached, actual ${stats['spent_usd']:.4f}")
        return
    verdicts = judge.cached_verdicts(rows)
    rows = enrich(rows, verdicts)
    print(f"{len(rows)} rows. Correctness source: judge for {len(verdicts)} rows, key-fact match for the rest")
    print_buckets(rows)
    print_categories(rows)
    print_grounding(rows)
    print_sweep(rows)
    for s in ("fixed", "parent_child"):
        k = kpis([r for r in rows if r["strategy"] == s])
        print(f"{s:<13} auto {k['auto_handling']:.1%}  accuracy {k['accuracy']:.1%}  "
              f"no-answer answered {k['no_answer_answered']:.1%}  answered {k['answered']}")


if __name__ == "__main__":
    main()
