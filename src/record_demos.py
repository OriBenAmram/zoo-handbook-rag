"""Record the 3 page demos from real runs: site/demos.json (no API calls).

For each demo question and strategy: what retrieval kept and dropped (with scores), the exact prompt
(rebuilt and checked against the prompt hash stored when the model was called), the model's raw JSON
from the Phase 5 run, the validation result, and the judge verdict.
Run: python -m src.record_demos
"""
import hashlib
import json
from pathlib import Path

from src.evaluate import enrich, load_rows
from src.judge import cached_verdicts
from src.prompt import build_prompt
from src.retrieve import retrieve

OUT = Path("site/demos.json")

DEMOS = [
    {"id": "Q-0018", "key": "hippos", "title": "Hungry hippos on a Monday",
     "expected": {
         "fixed": "Type A rule: the 'Tuesday evening only, with classical music' detail sits deep in the hippo "
                  "feeding section. A 150-word chunk can catch the start of the section and miss the rule.",
         "parent_child": "A small child chunk matches, and the whole 'Feeding the hippos' section goes to the model, "
                         "so the Tuesday-only rule and the classical music travel with it."}},
    {"id": "Q-0219", "key": "koalas", "title": "Where do the koalas sleep?",
     "expected": {
         "fixed": "The zoo has no koalas. Retrieval still returns the closest chunks (owls, sloths) above the 0.40 "
                  "cutoff, so the model itself must say 'not found'.",
         "parent_child": "Same: similarity scores cannot tell 'no koalas' from a real question. The prompt rule "
                         "'answer not found, even if you know the answer' has to do the work."}},
    {"id": "Q-0017", "key": "bears", "title": "School trip to the bears at 18:00 (in November)",
     "expected": {
         "fixed": "Needs two facts from two documents: the memo (bear section 20:00, but leave when the gates close) "
                  "and opening hours (gates 17:00 in winter). Fixed chunks ignore headings, so one chunk may hold both.",
         "parent_child": "Returns whole sections. The bear section and the gate hours are different sections of "
                         "opening-hours.md, so the model may only see the bear section and answer 20:00."}},
]


def strategy_view(row: dict) -> dict:
    r = retrieve(row["text"], row["strategy"])
    prompt = build_prompt(row["text"], row["ts"], r.sources) if r.sources else None
    rebuilt = hashlib.sha256((prompt["system"] + prompt["user"]).encode()).hexdigest()[:16] if prompt else ""
    return {
        "kept": [{"id": h.source_id, "score": h.similarity, "title": h.title, "section": h.section,
                  "via": h.matched_child_id, "superseded_by": h.superseded_by,
                  "snippet": " ".join(h.text.split()[:45]) + " ..."} for h in r.sources],
        "dropped": [{"id": h.source_id, "score": h.similarity, "title": h.title, "section": h.section}
                    for h in r.dropped[:3]],
        "prompt_user": prompt["user"] if prompt else None,
        "prompt_matches_recorded_run": bool(prompt) and rebuilt == row["prompt_hash"],
        "raw_output": row["raw_output"], "route": row["route"], "reasons": row["reasons"],
        "category": row["category"], "confidence": row["confidence"], "answer": row["answer"],
        "cited": row["cited_chunk_ids"], "outcome": row["outcome"], "key_fact_match": row["det"]["key_fact_match"],
        "judge_note": row["judge"]["note"] if row["judge"] else None,
        "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"], "cost_usd": row["cost_usd"],
        "run_id": row["run_id"], "model": row["model"],
    }


def main() -> None:
    rows = load_rows()
    rows = enrich(rows, cached_verdicts(rows))
    by = {(r["id"], r["strategy"]): r for r in rows}
    out = {"system_prompt": build_prompt("x", "2026-11-01T00:00:00Z", [_dummy()])["system"], "demos": []}
    for d in DEMOS:
        base = by[(d["id"], "fixed")]
        demo = {**d, "question": base["text"], "ts": str(base["ts"]), "truth_fact": base["truth"]["expected_key_fact"],
                "needs_person": base["det"]["needs_person"],
                "strategies": {s: strategy_view(by[(d["id"], s)]) for s in ("fixed", "parent_child")}}
        for s, v in demo["strategies"].items():
            assert v["prompt_matches_recorded_run"] or v["prompt_user"] is None, f"{d['id']} {s}: prompt drifted"
        out["demos"].append(demo)
    OUT.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print(f"wrote {OUT}: " + ", ".join(f"{d['id']} ({d['key']})" for d in out["demos"]) +
          " - every rebuilt prompt matches the hash recorded at generation time")


def _dummy():
    from src.retrieve import Hit
    return Hit("x", "x", "x", "", "2025-01-01", "", 1.0, "x")


if __name__ == "__main__":
    main()
