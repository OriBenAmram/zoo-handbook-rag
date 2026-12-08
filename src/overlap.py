"""Word overlap between each staff phrasing and the handbook sentence that holds its answer.

If a question reuses the document's own words, retrieval is too easy and the test says little.
Run: python -m src.overlap   (prints mean / max overlap per question type)
"""
import re
from collections import defaultdict

from src.chunking import split_sentences
from src.domain import RULES, Rule, contains_fact
from src.kb_parse import KbDoc, load_kb

MAX_OVERLAP = 0.5
STOPWORDS = set("""
a an the and or but if then so to of in on at by for from with without into onto about as is are was were be been
being am do does did doing have has had having i me my we our us you your he she it its they them their this that
these those there here what which who whom whose when where why how can could should would will shall may might must
not no yes any some all each every both either just only also too very really still now than more most much many
up down out over off again once let get got go going s t ok okay hi hey hello thanks thx please
""".split())


def content_words(text: str) -> set[str]:
    """Lowercase words minus stopwords, with a plural 's' stripped ('lemurs' -> 'lemur')."""
    words = re.findall(r"[a-z]+", text.lower())
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOPWORDS}


def fact_sentences(rule: Rule, docs: dict[str, KbDoc]) -> list[str]:
    """Sentences in the rule's expected docs that contain its key fact."""
    out = []
    for doc_id in rule.doc_ids:
        out += [s for s in split_sentences(docs[doc_id].full_text) if contains_fact(s, rule.key_fact, ())]
    return out


def overlap(question: str, sentence: str) -> float:
    """Share of the question's content words that also appear in the sentence."""
    q = content_words(question)
    return len(q & content_words(sentence)) / len(q) if q else 0.0


def phrasing_overlaps(docs: dict[str, KbDoc] | None = None) -> list[dict]:
    """One row per phrasing: rule, case type, question, worst-case overlap with a fact sentence."""
    docs = docs or {d.doc_id: d for d in load_kb()}
    rows = []
    for r in RULES:
        sentences = fact_sentences(r, docs)
        for subject, body in r.phrasings:
            q = f"{subject} {body}"
            rows.append({"rule_id": r.rule_id, "case_type": r.case_type, "question": q,
                         "overlap": max((overlap(q, s) for s in sentences), default=0.0)})
    return rows


def overlap_report(rows: list[dict] | None = None) -> str:
    """Mean and max overlap per question type."""
    rows = rows if rows is not None else phrasing_overlaps()
    by_type = defaultdict(list)
    for row in rows:
        by_type[row["case_type"]].append(row["overlap"])
    lines = [f"{'type':<8} {'n':>3} {'mean':>6} {'max':>6}   (fail above {MAX_OVERLAP})"]
    for ct, vals in by_type.items():
        lines.append(f"{ct:<8} {len(vals):>3} {sum(vals) / len(vals):>6.2f} {max(vals):>6.2f}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(overlap_report())
