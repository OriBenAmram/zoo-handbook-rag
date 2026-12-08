"""Retrieval: question -> the sources the model will read.

Pipeline (both strategies):  embed question -> Chroma top FETCH_K -> cutoff
    fixed:         -> drop near-duplicates
    parent_child:  -> swap each child for its parent section, siblings collapse into one
    -> keep TOP_K -> if a memo and the doc it supersedes are both there, newer first
If nothing passes the cutoff: not_found = True (the caller must not call the model).
"""
import json
from dataclasses import dataclass, field
from functools import lru_cache

from src.embed import embed
from src.index import PARENTS_PATH, collection_name, get_chroma
from src.retrieval_config import CUTOFF, DEDUPE_JACCARD, FETCH_K, TOP_K


@dataclass
class Hit:
    source_id: str  # what the model cites: chunk id (fixed) or parent id (parent_child)
    doc_id: str
    title: str
    section: str
    effective_date: str
    supersedes: str  # doc_id this document overrides, "" if none
    similarity: float  # cosine similarity of the best matching search chunk
    text: str
    matched_child_id: str = ""  # parent_child: the child that was actually found
    superseded_by: str = ""  # set when the newer document is also among the sources


@dataclass
class RetrievalResult:
    question: str
    strategy: str
    sources: list[Hit]
    dropped: list[Hit] = field(default_factory=list)  # below the cutoff (shown, never sent to the model)

    @property
    def not_found(self) -> bool:
        return not self.sources


@lru_cache(maxsize=1)
def load_parents() -> dict:
    """parents.json written by src.index: {strategy: {parent_id: {text, metadata}}}."""
    return json.loads(PARENTS_PATH.read_text(encoding="utf-8"))


def search(question: str, strategy: str, n: int = FETCH_K, exclude_docs: tuple[str, ...] = ()) -> list[Hit]:
    """Nearest n search chunks by cosine similarity (Chroma returns distance = 1 - similarity).

    exclude_docs: pretend these documents are not in the index (grounding test, Phase 6).
    """
    col = get_chroma().get_collection(collection_name(strategy))
    where = {"doc_id": {"$nin": list(exclude_docs)}} if exclude_docs else None
    res = col.query(query_embeddings=embed([question]), n_results=n, where=where,
                    include=["distances", "documents", "metadatas"])
    hits = []
    for cid, dist, text, m in zip(res["ids"][0], res["distances"][0], res["documents"][0], res["metadatas"][0]):
        hits.append(Hit(cid, m["doc_id"], m["title"], m["section"], m["effective_date"], m["supersedes"],
                        round(1 - dist, 4), text, matched_child_id=cid if "parent_id" in m else ""))
    return hits


def apply_cutoff(hits: list[Hit], cutoff: float = CUTOFF) -> tuple[list[Hit], list[Hit]]:
    """Split into (kept >= cutoff, dropped < cutoff)."""
    return [h for h in hits if h.similarity >= cutoff], [h for h in hits if h.similarity < cutoff]


def to_parents(hits: list[Hit], strategy: str = "parent_child") -> list[Hit]:
    """Replace each child by its parent section. Siblings collapse; a parent keeps its best child's score."""
    parents = load_parents()[strategy]
    out: dict[str, Hit] = {}
    for h in sorted(hits, key=lambda h: -h.similarity):
        pid = _parent_id(h.matched_child_id, parents)
        if pid in out:
            continue
        p = parents[pid]
        out[pid] = Hit(pid, h.doc_id, h.title, p["metadata"]["section"], h.effective_date, h.supersedes,
                       h.similarity, p["text"], matched_child_id=h.matched_child_id)
    return list(out.values())


def add_neighbours(hits: list[Hit], strategy: str = "parent_child") -> list[Hit]:
    """v2: after each section parent, also return the sections just before and after it in the same document.

    Generic fix for exceptions that live in an adjacent section (Phase 6: bear hours vs gate hours).
    Window parents (documents without headings) are already 600-word windows and get no neighbours.
    A neighbour inherits the score of the section it sits next to.
    """
    parents = load_parents()[strategy]
    out: list[Hit] = []
    seen: set[str] = set()
    for h in hits:
        doc, sep, n = h.source_id.rpartition("-p")
        ids = [h.source_id]
        if sep and n.isdigit():
            ids = [f"{doc}-p{j}" for j in (int(n) - 1, int(n), int(n) + 1)]
        for pid in ids:
            if pid in parents and pid not in seen:
                seen.add(pid)
                if pid == h.source_id:
                    out.append(h)
                else:
                    p = parents[pid]
                    out.append(Hit(pid, h.doc_id, h.title, p["metadata"]["section"], h.effective_date, h.supersedes,
                                   h.similarity, p["text"], matched_child_id=f"neighbour of {h.source_id}"))
    return out


def _parent_id(child_id: str, parents: dict) -> str:
    """kb-03-p2-c3 -> kb-03-p2 ; kb-07-c5 -> kb-07-w5 (window parent of a document without headings)."""
    head, _, tail = child_id.rpartition("-c")
    if head in parents:
        return head
    window = f"{head}-w{tail}"
    if window in parents:
        return window
    raise KeyError(f"no parent for {child_id}")


def _jaccard(a: str, b: str) -> float:
    wa, wb = set(a.lower().split()), set(b.lower().split())
    return len(wa & wb) / max(1, len(wa | wb))


def dedupe(hits: list[Hit], threshold: float = DEDUPE_JACCARD) -> list[Hit]:
    """Drop a chunk whose words mostly repeat a better-scoring one (identical text, re-indexed copies)."""
    kept: list[Hit] = []
    for h in sorted(hits, key=lambda h: -h.similarity):
        if all(_jaccard(h.text, k.text) < threshold for k in kept):
            kept.append(h)
    return kept


def order_by_date(hits: list[Hit]) -> list[Hit]:
    """Similarity order, except a superseded document moves right behind the newer one and is flagged."""
    present = {h.doc_id for h in hits}
    newer = {h.supersedes: h for h in hits if h.supersedes in present}  # old doc_id -> newer hit
    for h in hits:
        if h.doc_id in newer:
            h.superseded_by = f"{newer[h.doc_id].doc_id} ({newer[h.doc_id].effective_date})"
    ordered: list[Hit] = []
    for h in sorted(hits, key=lambda h: -h.similarity):
        if h in ordered or h.superseded_by:  # a superseded doc waits for its newer one
            continue
        ordered.append(h)
        ordered += [o for o in hits if o.doc_id == h.supersedes and o not in ordered]
    return ordered + [h for h in hits if h not in ordered]  # safety net: nothing is lost


def retrieve(question: str, strategy: str, top_k: int = TOP_K, cutoff: float = CUTOFF,
             exclude_docs: tuple[str, ...] = (), neighbours: bool = False) -> RetrievalResult:
    """The whole retrieval step for one question and one strategy (neighbours=True is the v2 variant)."""
    kept, dropped = apply_cutoff(search(question, strategy, exclude_docs=exclude_docs), cutoff)
    kept = to_parents(kept, strategy) if strategy == "parent_child" else dedupe(kept)
    kept = kept[:top_k]
    if neighbours and strategy == "parent_child":
        kept = add_neighbours(kept, strategy)
    return RetrievalResult(question, strategy, order_by_date(kept), dropped)
