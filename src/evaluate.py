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


def chunking_table(rows: list[dict]) -> dict:
    """Per strategy x case type: retrieval hit rate (gold doc retrieved) vs answer correctness (any route).

    'Found but not correct' = gold retrieved, but the answer is wrong: the chunk was there, the fact was not.
    """
    out = defaultdict(dict)
    for s in sorted({r["strategy"] for r in rows}):
        for c in CASE_TYPES:
            if c == "absent":
                continue
            sr = [r for r in rows if r["strategy"] == s and r["truth"]["case_type"] == c and not r["det"]["needs_person"]]
            out[s][c] = {"n": len(sr), "hit": sum(r["det"]["gold_retrieved"] for r in sr),
                         "correct": sum(bool(r["correct"]) for r in sr),
                         "found_not_correct": sum(r["det"]["gold_retrieved"] and not r["correct"] for r in sr)}
    return out


def rule_table(rows: list[dict]) -> list[tuple]:
    """(rule, case, cells) per answerable rule: answered / wrong / accuracy for each strategy, worst first."""
    out = []
    rules = sorted({r["truth"]["rule_id"] for r in rows if not r["det"]["needs_person"]})
    for rid in rules:
        cells, worst = [], 0
        for s in ("fixed", "parent_child"):
            rr = [r for r in rows if r["strategy"] == s and r["truth"]["rule_id"] == rid]
            ans = [r for r in rr if r["route"] == "answered"]
            wrong = sum(r["outcome"] == "answered_wrong" for r in ans)
            worst = max(worst, wrong)
            cells += [f"{len(ans)}/{len(rr)}", str(wrong), f"{(len(ans) - wrong) / len(ans):.0%}" if ans else "-"]
        case = next(r["truth"]["case_type"] for r in rows if r["truth"]["rule_id"] == rid)
        out.append((worst, rid, case, cells))
    return [(rid, case, cells) for _, rid, case, cells in sorted(out, key=lambda x: (-x[0], x[1]))]


GOLDEN_PATH = Path("docs/golden_set.csv")
REASON_NAMES = {"low_confidence": "low confidence only", "model_not_found": "the model said not found",
                "no_source": "no source passed the cutoff", "always_person": "labelled as an incident",
                "invalid_json": "invalid reply", "cited_not_retrieved": "cited a piece it did not retrieve",
                "no_citation": "no citation"}


def handoff_reasons(rows: list[dict]) -> dict:
    """Answerable questions (needs_person false) that went to a person, per strategy, by main reason."""
    out = {}
    for s in sorted({r["strategy"] for r in rows}):
        ans = [r for r in rows if r["strategy"] == s and not r["det"]["needs_person"]]
        off = [r for r in ans if r["route"] == "human_review"]
        out[s] = {"answerable": len(ans), "handed_off": len(off), "by_reason": Counter(r["outcome_reason"] for r in off),
                  "right_anyway": sum(bool(r["correct"]) for r in off)}
    return out


def handoff_section(rows: list[dict]) -> list[str]:
    h = handoff_reasons(rows)
    reasons = sorted({k for x in h.values() for k in x["by_reason"]}, key=lambda k: -h["fixed"]["by_reason"].get(k, 0))
    L = ["", "## Answerable questions that went to a person (threshold 0.70)", "",
         "Questions the handbook can answer (needs_person false) that were handed off anyway, by main reason. "
         "'Low confidence only' means no other check failed.", "",
         "| main reason | fixed | parent_child |", "|---|---|---|"]
    for k in reasons:
        L.append(f"| {REASON_NAMES.get(k, k)} | {h['fixed']['by_reason'].get(k, 0)} | {h['parent_child']['by_reason'].get(k, 0)} |")
    L.append(f"| **total handed off** | **{h['fixed']['handed_off']} of {h['fixed']['answerable']}** | "
             f"**{h['parent_child']['handed_off']} of {h['parent_child']['answerable']}** |")
    L.append(f"| of which the answer was already correct | {h['fixed']['right_anyway']} | {h['parent_child']['right_anyway']} |")
    return L


def golden_agreement(rows: list[dict]) -> dict | None:
    """Owner labels (docs/golden_set.csv, parent_child rows) against the evaluation. None if not labelled."""
    if not GOLDEN_PATH.exists():
        return None
    with GOLDEN_PATH.open(encoding="utf-8-sig") as f:
        labels = [x for x in csv.DictReader(f) if x["owner_correct_yes_no"].strip()]
    if not labels:
        return None
    by = {(r["id"], r["strategy"]): r for r in rows}
    yes = lambda v: v.strip().lower() == "yes"  # noqa: E731
    out = {"n": len(labels), "correct_agree": 0, "judged": 0, "judge_agree": 0, "expected_route_agree": 0,
           "actual_route_agree": 0, "correct_disagree": [], "judge_disagree": [], "route_disagree": [], "per_type": Counter()}
    for x in labels:
        r = by[(x["id"], "parent_child")]
        out["per_type"][r["truth"]["case_type"]] += 1
        owner_ok, owner_off = yes(x["owner_correct_yes_no"]), yes(x["owner_should_hand_off_yes_no"])
        # for a question that needs a person, "correct" means it was handed off
        system_ok = r["outcome"] == "handed_off_correctly" if r["det"]["needs_person"] else bool(r["correct"])
        if owner_ok == system_ok:
            out["correct_agree"] += 1
        else:
            out["correct_disagree"].append((x["id"], r["truth"]["case_type"], owner_ok, system_ok, x["owner_note"]))
        if r["judge"]:
            out["judged"] += 1
            if owner_ok == r["judge"]["fact_correct"]:
                out["judge_agree"] += 1
            else:
                out["judge_disagree"].append((x["id"], owner_ok, r["judge"]["fact_correct"], r["judge"]["note"]))
        out["expected_route_agree"] += owner_off == r["det"]["needs_person"]
        if owner_off == (r["route"] == "human_review"):
            out["actual_route_agree"] += 1
        else:
            out["route_disagree"].append((x["id"], r["truth"]["case_type"], owner_off, r["route"], r["reasons"], x["owner_note"]))
    return out


def golden_section(rows: list[dict]) -> list[str]:
    g = golden_agreement(rows)
    if not g:
        return ["", "## Golden set", "", "Not labelled yet."]
    L = ["", "## Golden set: owner labels against the evaluation", "",
         f"{g['n']} parent-child rows, stratified at 5 per question type ({', '.join(f'{k} {v}' for k, v in sorted(g['per_type'].items()))}). "
         "Labelled with AI assistance against truth.csv, reviewed and confirmed by the owner. "
         "The labels come from the key facts in truth.csv, so this shows the pipeline is consistent, not independently validated. "
         "**Stratified, so it must not be extrapolated to the full set.**", "",
         f"- Correctness: the evaluation agrees with the owner on {g['correct_agree']}/{g['n']} rows "
         "(for absent animals, 'correct' means the question was handed off).",
         f"- LLM judge alone (rows it judged): {g['judge_agree']}/{g['judged']}.",
         f"- Hand-off: the owner's labels match the answer key's expected route on {g['expected_route_agree']}/{g['n']}, "
         f"and the system's actual route on {g['actual_route_agree']}/{g['n']}.", "",
         "Correctness disagreements:", "", "| id | type | owner | evaluation | owner note |", "|---|---|---|---|---|"]
    for i, c, o, s, note in g["correct_disagree"]:
        L.append(f"| {i} | {c} | {'correct' if o else 'wrong'} | {'correct' if s else 'wrong'} | {note} |")
    L += ["", "Hand-off disagreements (the owner says it should be answered, the system handed it off):", "",
          "| id | type | system route | reasons | owner note |", "|---|---|---|---|---|"]
    for i, c, o, route, reasons, note in g["route_disagree"]:
        L.append(f"| {i} | {c} | {route} | {', '.join(reasons)} | {note} |")
    return L


def v2_section(rows: list[dict]) -> list[str]:
    """v1 vs v2 (one bounded post-hoc iteration) if results_v2 exists."""
    from src.iterate_v2 import compare, load_v2
    v2 = load_v2()
    if not v2:
        return []
    c = compare(rows, v2)
    L = ["", "## One improvement iteration: v2 = parent-child + neighbouring sections (post-hoc)", "",
         "> **Disclosure:** this change was designed *after* seeing the v1 errors, and is measured on the rows it "
         "was designed for (the 40 parent-child bear rows) plus a stratified regression sample of 40 other "
         "parent-child rows. The v2 numbers are not clean held-out numbers. **v1 remains the reported result.**", "",
         "- *Tried:* top-k 3 -> 5 brought the gate-hours section (`kb-04-p1`) into the sources for only 5/40 bear "
         "questions (it is not semantically close to 'bear closing'): rejected. Returning the sections just before "
         "and after each retrieved section brought it in for 40/40 at similar prompt growth: chosen (generic, no "
         "rule-specific logic).",
         "- *Outcome:* the retrieval gap closed (40/40), but the answer gap only partly: answers still lead with "
         "'20:00' and mention the winter clause without applying it to the November date. Not fixed, so per the "
         "one-iteration rule v2 is documented and not adopted.", "",
         "| rows | version | answered | answered correct | answered wrong | correct (any route) |", "|---|---|---|---|---|---|"]
    for name, d in c["groups"].items():
        for tag in ("v1", "v2"):
            x = d[tag]
            L.append(f"| {name} (n={x['n']}) | {tag} | {x['answered']} | {x['answered_correct']} | {x['answered_wrong']} | "
                     f"{x['correct_any_route']} |")
    L += ["", "| case type | v1 correct / wrong / n | v2 correct / wrong / n |", "|---|---|---|"]
    for ct, d in c["types"].items():
        L.append(f"| {ct} | {' / '.join(map(str, d['v1']))} | {' / '.join(map(str, d['v2']))} |")
    L += ["", "| rule | v1 outcomes | v2 outcomes |", "|---|---|---|"]
    for rid in sorted(c["rules"]):
        fmt = lambda x: ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sorted(x.items()))  # noqa: E731
        L.append(f"| {rid} | {fmt(c['rules'][rid].get('v1', {}))} | {fmt(c['rules'][rid].get('v2', {}))} |")
    L += ["", "| version | model calls | input tokens | output tokens | cost USD |", "|---|---|---|---|---|"]
    for tag, t in c["tokens"].items():
        L.append(f"| {tag} | {t['calls']} | {t['input_tokens']:,} | {t['output_tokens']:,} | {t['cost_usd']:.4f} |")
    L.append("- Fixed-size was not changed in v2 (its numbers are v1).")
    return L


def golden_set(rows: list[dict], per_type: int = 5, seed: int = 11) -> list[dict]:
    """30 rows (5 per case type, parent_child) for the owner to label by hand; judge verdicts not shown."""
    import random
    rng, out = random.Random(seed), []
    for c in CASE_TYPES:
        pool = [r for r in rows if r["strategy"] == "parent_child" and r["truth"]["case_type"] == c]
        for r in rng.sample(pool, min(per_type, len(pool))):
            out.append({"id": r["id"], "case_type": c, "question": r["text"], "answer": r["answer"] or "",
                        "cited": " ".join(r["cited_chunk_ids"] or []), "route": r["route"],
                        "owner_correct_yes_no": "", "owner_should_hand_off_yes_no": "", "owner_note": ""})
    return out


def write_outputs(rows: list[dict], chosen: dict) -> None:
    """docs/results.md (all tables), docs/golden_set.csv (owner labels), BigQuery eval_rows (one row per result)."""
    from src.eval_config import TARGET_ACCURACY, TARGET_AUTO, TARGET_WRONG
    L = ["# Phase 6 results", "",
         "Generated by `python -m src.evaluate --report --write` from BigQuery results, `data/truth.csv` and the "
         "judge cache. Do not edit by hand.", "",
         "> **Read this first: the two strategies differ in more than one variable.** Fixed-size searches 150-word "
         "chunks and the model reads those chunks; parent-child searches ~60-word sentence-cut children and the model "
         "reads the whole parent section (~28% more input tokens). Top-3 also means 3 chunks vs 3 parents. So these "
         "numbers compare two pipelines; they do not prove that returning the parent, on its own, causes a difference.",
         "", "> **Answer-key fix (2026-12-08):** the bear-hours rules (R06, R25) now expect 17:00 for October-March "
         "questions, because the bear memo says guests leave when the main gates close (17:00 in winter). The "
         "first judge run exposed this: the model was right and the key was wrong.", ""]
    L += ["## Outcomes per case type (actual routes, threshold 0.70)", ""]
    bt = bucket_table(rows)
    for s in sorted(bt):
        L += [f"**{s}**", "", "| case | " + " | ".join(BUCKETS) + " |", "|---" * (len(BUCKETS) + 1) + "|"]
        for c in CASE_TYPES:
            L.append(f"| {c} | " + " | ".join(str(bt[s][c][b]) for b in BUCKETS) + " |")
        L.append("")
    L += ["## Chunking experiment: retrieval hit rate vs answer correctness (answerable questions, any route)", "",
          "| case | " + " | ".join(f"{s} hit / correct / found-not-correct" for s in ("fixed", "parent_child")) + " |",
          "|---|---|---|"]
    ct = chunking_table(rows)
    for c in [c for c in CASE_TYPES if c != "absent"]:
        cells = [f"{ct[s][c]['hit']}/{ct[s][c]['n']} / {ct[s][c]['correct']}/{ct[s][c]['n']} / {ct[s][c]['found_not_correct']}"
                 for s in ("fixed", "parent_child")]
        L.append(f"| {c} | " + " | ".join(cells) + " |")
    L += ["", "## Operating point: threshold 0.70 (all 402 questions, v1 = the reported result)", "",
          f"Targets: automatic handling >= {TARGET_AUTO:.0%}, accuracy >= {TARGET_ACCURACY:.0%}, "
          f"no-answer questions answered <= {TARGET_WRONG:.0%}. 'Wrong among answered' = 1 - accuracy.", "",
          "| strategy | auto handling | accuracy | wrong among answered | no-answer answered | answered | cost USD |",
          "|---|---|---|---|---|---|---|"]
    for s in ("fixed", "parent_child"):
        k = kpis([r for r in rows if r["strategy"] == s])
        L.append(f"| {s} | {k['auto_handling']:.1%} | {k['accuracy']:.1%} | {k['wrong_among_answered']:.1%} | "
                 f"{k['no_answer_answered']:.1%} | {k['answered']} | {k['cost_usd']:.3f} |")
    for s in ("fixed", "parent_child"):  # sensitivity: the judge is strict on the winter bear answers
        alt = [dict(r, correct=(r["det"]["key_fact_match"] and r["det"]["gold_cited"])
                    if r["truth"]["rule_id"] in ("R06", "R25") else r["correct"]) for r in rows if r["strategy"] == s]
        L.append(f"- Sensitivity, {s}: scoring the 80 bear rows by key-fact match (answer contains 17:00) instead of "
                 f"the judge gives accuracy {kpis(alt)['accuracy']:.1%}.")
    L += ["", "## Errors by rule (operating point 0.70)", "",
          "Questions are generated from templates, so errors cluster by rule. Answerable rules only; "
          "accuracy = correct among answered.", "",
          "| rule | case | fixed answered | fixed wrong | fixed accuracy | parent_child answered | parent_child wrong | parent_child accuracy |",
          "|---|---|---|---|---|---|---|---|"]
    for rid, case, cells in rule_table(rows):
        L.append(f"| {rid} | {case} | " + " | ".join(cells) + " |")
    L += ["", "## Full threshold sweep (all 402 questions)", "",
          "Marks: auto / accuracy / no-answer. **No threshold meets both the automation and the accuracy target, "
          "for either strategy.** Raising the threshold removes mostly correct answers, because the wrong answers "
          "are confident (0.80-0.90).", ""]
    for s, res in sweep(rows).items():
        L += [f"**{s}**", "", "| thr | auto | accuracy | no-answer answered | answered | meets |", "|---|---|---|---|---|---|"]
        for t, k, ok in res:
            mark = "".join("✓" if ok[x] else "✗" for x in ("auto", "accuracy", "no_answer"))
            bold = "**" if t == 0.70 else ""
            L.append(f"| {bold}{t:.2f}{bold} | {k['auto_handling']:.1%} | {k['accuracy']:.1%} | "
                     f"{k['no_answer_answered']:.1%} | {k['answered']} | {mark} |")
        L.append("")
    L += ["## What the pre-set selection rule produced (tune half -> test half)", "",
          "Rule, fixed before looking: on the tune half pick the lowest threshold that meets all three targets; if "
          "none does, pick the most accurate one. The questions are split 50/50 by a hash of the id. Since no "
          "threshold meets the targets, the rule produced 0.90. **This is shown as what the rule produced, not "
          "adopted:** the operating point stays 0.70, because 0.90 hands off most answerable questions and still "
          "misses 95% for parent-child.", ""]
    for half in ("tune", "test"):
        sw = sweep([r for r in rows if r["split"] == half])
        for s, res in sw.items():
            if half == "tune":
                L.append(f"- Tune half, {s} (n={res[0][1]['n']}): rule produced **{chosen[s][0]:.2f}** ({chosen[s][1]}).")
            else:
                t = chosen[s][0]
                k = next(k for tt, k, _ in res if tt == t)
                L.append(f"- Test half, {s} at {t:.2f}: auto {k['auto_handling']:.1%}, accuracy {k['accuracy']:.1%}, "
                         f"no-answer answered {k['no_answer_answered']:.1%} (n={k['n']}).")
    L += ["", "## Post-hoc diagnostic (NOT a result)", "",
          "Computed after seeing which rules fail; it explains the gap and must not be quoted as performance."]
    for s in ("fixed", "parent_child"):
        nb = [r for r in rows if r["strategy"] == s and r["truth"]["rule_id"] not in ("R06", "R25")]
        k = kpis(nb, lambda r: route_at(r, 0.70))
        L.append(f"- {s} without the two bear rules (R06, R25) at 0.70: auto {k['auto_handling']:.1%}, "
                 f"accuracy {k['accuracy']:.1%}.")
    L += handoff_section(rows)
    L += golden_section(rows)
    L += v2_section(rows)
    g = grounding_report(rows)
    L += ["", "## Citations and grounding", "",
          "| strategy | answered | cited id not retrieved | claims not in cited chunks (judge, strict) | updated: correct / cite old doc too / old value as current | absent answered |",
          "|---|---|---|---|---|---|"]
    for s, x in g.items():
        L.append(f"| {s} | {x['answered']} | {x['cited_not_retrieved']} | {len(x['unsupported'])} | "
                 f"{x['updated_correct']}/{x['updated_answered']} / {x['updated_cites_old_doc']} / {x['updated_old_as_current']} | "
                 f"{x['absent_answered']}/{x['absent_total']} |")
    j = [r for r in rows if r["judge"]]
    agree = sum(r["det"]["key_fact_match"] == r["judge"]["fact_correct"] for r in j)
    L += ["", f"Judge vs key-fact match agreement: {agree}/{len(j)} ({agree / max(1, len(j)):.1%}). "
          "The judge is stricter: it marks a fact as wrong when the answer buries it under a different conclusion.",
          "", "### Spot-check sample (20 answered rows, seed 7)", "", "| id | strategy | cited | supported | correct |",
          "|---|---|---|---|---|"]
    for r in spot_check(rows):
        L.append(f"| {r['id']} | {r['strategy']} | {' '.join(r['cited_chunk_ids'])} | "
                 f"{r['judge']['supported_by_cited']} | {r['correct']} |")
    Path("docs/results.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    gs = golden_set(rows)
    if not GOLDEN_PATH.exists():  # never overwrite the owner's labels
        with GOLDEN_PATH.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(gs[0]))
            w.writeheader()
            w.writerows(gs)

    from google.cloud import bigquery

    from src.bq import get_client
    from src.ingest import table_id
    F = bigquery.SchemaField
    schema = [F("id", "STRING"), F("strategy", "STRING"), F("split", "STRING"), F("case_type", "STRING"),
              F("rule_id", "STRING"), F("route", "STRING"), F("expected_route", "STRING"), F("outcome", "STRING"),
              F("outcome_reason", "STRING"), F("correct", "BOOL"), F("category_ok", "BOOL"), F("gold_retrieved", "BOOL"),
              F("gold_cited", "BOOL"), F("key_fact_match", "BOOL"), F("judge_fact_correct", "BOOL"),
              F("judge_supported", "BOOL"), F("confidence", "FLOAT64"), F("cost_usd", "FLOAT64")]
    out = [{"id": r["id"], "strategy": r["strategy"], "split": r["split"], "case_type": r["truth"]["case_type"],
            "rule_id": r["truth"]["rule_id"], "route": r["route"], "expected_route": r["det"]["expected_route"],
            "outcome": r["outcome"], "outcome_reason": r["outcome_reason"], "correct": bool(r["correct"]),
            "category_ok": r["det"]["category_ok"], "gold_retrieved": r["det"]["gold_retrieved"],
            "gold_cited": r["det"]["gold_cited"], "key_fact_match": r["det"]["key_fact_match"],
            "judge_fact_correct": r["judge"]["fact_correct"] if r["judge"] else None,
            "judge_supported": r["judge"]["supported_by_cited"] if r["judge"] else None,
            "confidence": r["confidence"], "cost_usd": r["cost_usd"]} for r in rows]
    cfg = bigquery.LoadJobConfig(schema=schema, write_disposition="WRITE_TRUNCATE")
    get_client().load_table_from_json(out, table_id("eval_rows"), job_config=cfg).result()
    print(f"wrote docs/results.md, docs/golden_set.csv ({len(gs)} rows), BigQuery eval_rows ({len(out)} rows)")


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
    ap.add_argument("--write", action="store_true", help="with --report: write docs/results.md, golden set, eval_rows")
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
    chosen = print_sweep(rows)
    if a.write:
        write_outputs(rows, chosen)
    for s in ("fixed", "parent_child"):
        k = kpis([r for r in rows if r["strategy"] == s])
        print(f"{s:<13} auto {k['auto_handling']:.1%}  accuracy {k['accuracy']:.1%}  "
              f"no-answer answered {k['no_answer_answered']:.1%}  answered {k['answered']}")


if __name__ == "__main__":
    main()
