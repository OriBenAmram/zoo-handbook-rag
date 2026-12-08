"""Grounding test: is the zoo-specific fact coming from the handbook, or from the model's head?

Per rule in kb/RULES.md, one real clean question, three ways (parent_child):
  (a) RAG          the Phase 5 answer (no new call)
  (b) no retrieval the question alone, plain assistant prompt -> expect a generic answer
  (c) doc removed  normal pipeline, but the rule's documents are filtered out of the index -> expect
                   'not found' / hand-off
Reports the share of answers that contain the key fact. Paid (b, c), cached, capped by GROUNDING_BUDGET_USD.
Run: python -m src.grounding --dry-run | --run
"""
import argparse
from dataclasses import asdict
from pathlib import Path

from src.budgeted import load_cache, run_budgeted
from src.domain import RULES
from src.eval_config import GROUNDING_BUDGET_USD
from src.evaluate import key_fact_match, load_rows
from src.generate import cost_usd
from src.generation_config import MODEL
from src.prompt import NOT_FOUND_ANSWER, build_prompt, question_date_line
from src.retrieve import retrieve
from src.validate import check, parse_output, route

CACHE = Path("data/runs/grounding.jsonl")
STRATEGY = "parent_child"
PLAIN_SYSTEM = ("You are an assistant for zoo staff. Answer the staff member's question briefly and practically. "
                "Reply as JSON with category, confidence (0-1), answer, and cited_chunk_ids (an empty list).")
RULE = {r.rule_id: r for r in RULES}


def excluded_docs(rule) -> tuple[str, ...]:
    """Every document that holds this rule's fact (incl. the older version and, for winter facts, gate hours)."""
    docs = set(rule.doc_ids) | ({rule.old_doc_id} if rule.old_doc_id else set())
    if rule.winter_fact:
        docs.add("kb-04")
    return tuple(sorted(docs))


def pick_questions(rows: list[dict]) -> list[dict]:
    """The first clean parent_child row of each non-absent rule (rows already carry the answer key)."""
    out, seen = [], set()
    for r in rows:
        rid = r["truth"]["rule_id"]
        if r["strategy"] == STRATEGY and rid in RULE and rid not in seen:
            seen.add(rid)
            out.append(r)
    return out


def tasks(rows: list[dict]) -> list[dict]:
    """(b) and (c) work items; (c) items whose retrieval finds nothing need no call."""
    items = []
    for r in pick_questions(rows):
        items.append({"row": r, "way": "b_no_retrieval",
                      "prompt": {"system": PLAIN_SYSTEM, "user": f"{question_date_line(r['ts'])}\nQuestion: {r['text']}"}})
        res = retrieve(r["text"], STRATEGY, exclude_docs=excluded_docs(RULE[r["truth"]["rule_id"]]))
        items.append({"row": r, "way": "c_doc_removed", "retrieved": [h.source_id for h in res.sources],
                      "prompt": build_prompt(r["text"], r["ts"], res.sources) if res.sources else None})
    return items


def key(it: dict) -> str:
    return f"{it['row']['id']}|{it['way']}|{MODEL}|{hash_prompt(it['prompt'])}"


def hash_prompt(p: dict | None) -> str:
    import hashlib
    return hashlib.sha256(((p or {}).get("system", "") + (p or {}).get("user", "")).encode()).hexdigest()[:16]


def run(items: list[dict], generator, budget: float = GROUNDING_BUDGET_USD) -> tuple[list[dict], dict]:
    to_call = [it for it in items if it["prompt"] is not None]

    def call(it: dict) -> tuple[dict, float]:
        g = generator.generate(it["prompt"])
        out, reasons = parse_output(g.raw_text)
        if out is not None and it["way"] == "c_doc_removed":
            reasons = check(out, it["retrieved"])
        c = cost_usd(g.input_tokens, g.output_tokens)
        return {"answer": out["answer"] if out else g.raw_text, "reasons": reasons,
                "route": route(reasons), "model": g.model, "cost_usd": c}, c

    records, stats = run_budgeted(to_call, key, call, budget, 4, CACHE, "grounding calls")
    by_key = {key(it): rec for it, rec in zip(to_call, records)}
    for it in items:
        it["result"] = by_key.get(key(it)) or {"answer": NOT_FOUND_ANSWER, "reasons": ["no_source"],
                                               "route": "human_review", "cost_usd": 0.0}
    return items, stats


def summarize(items: list[dict]) -> list[dict]:
    """One line per rule: does each way contain the key fact? (a) comes from Phase 5."""
    out = {}
    for it in items:
        r = it["row"]
        line = out.setdefault(r["id"], {"rule": r["truth"]["rule_id"], "id": r["id"], "key_fact": r["truth"]["expected_key_fact"],
                                        "a_fact": key_fact_match(r["answer"], r["truth"]), "a_route": r["route"]})
        tag = "b" if it["way"].startswith("b") else "c"
        line[f"{tag}_fact"] = key_fact_match(it["result"]["answer"], r["truth"])
        line[f"{tag}_route"] = it["result"]["route"]
        line[f"{tag}_answer"] = it["result"]["answer"]
    return list(out.values())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--run", action="store_true")
    a = ap.parse_args()
    items = tasks(load_rows())
    cache = load_cache(CACHE)
    new = [it for it in items if it["prompt"] and key(it) not in cache]
    est = cost_usd(int(sum(len(it["prompt"]["system"] + it["prompt"]["user"]) for it in new) / 3.5), 300 * len(new))
    print(f"{len(items) // 2} rules, {len(new)} new calls, estimated ${est:.4f} (cap ${GROUNDING_BUDGET_USD:.2f})")
    if a.dry_run:
        return
    from src.generate import ClaudeGenerator
    from src.judge import log_eval_run
    items, stats = run(items, ClaudeGenerator())
    log_eval_run("grounding", MODEL, stats)
    print(f"grounding done: {stats['api_calls']} calls, actual ${stats['spent_usd']:.4f}")
    lines = summarize(items)
    n = len(lines)
    for w in ("a", "b", "c"):
        print(f"({w}) contains zoo fact: {sum(l[f'{w}_fact'] for l in lines)}/{n}   "
              f"handed off: {sum(l[f'{w}_route'] == 'human_review' for l in lines)}/{n}")
    for l in lines:
        print(f"{l['rule']} {l['id']} key={l['key_fact']!r}: a={l['a_fact']} b={l['b_fact']} c={l['c_fact']}/{l['c_route']}"
              f" | b: {l['b_answer'][:90]}")


if __name__ == "__main__":
    main()
