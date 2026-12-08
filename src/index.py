"""Build the vector index: one ChromaDB collection per strategy in src/chunk_config.py.

Run:  python -m src.index                  build (recreates every collection, so reruns never append)
      python -m src.index --show kb-03     how each strategy cut one document
      python -m src.index --peek "..."     top-3 per collection for a question, with cosine similarity
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import chromadb
from chromadb.config import Settings

from src.chunk_config import STRATEGIES
from src.chunking import chunk_doc
from src.embed import MODEL_NAME, embed
from src.kb_parse import load_kb

CHROMA_DIR = Path("chroma")
PARENTS_PATH = Path("data/index/parents.json")


def collection_name(strategy: str) -> str:
    return f"kb_{strategy}"


def get_chroma() -> chromadb.ClientAPI:
    """Local, file-based Chroma client (folder chroma/, gitignored)."""
    return chromadb.PersistentClient(path=str(CHROMA_DIR), settings=Settings(anonymized_telemetry=False))


def build_index() -> dict[str, dict]:
    """Chunk every doc with every strategy, embed, and (re)create one collection per strategy."""
    docs = load_kb()
    client = get_chroma()
    stats, all_parents = {}, {}
    for name, cfg in STRATEGIES.items():
        chunks, parents = [], []
        for doc in docs:
            c, p = chunk_doc(doc, name, cfg)
            chunks += c
            parents += p
        if collection_name(name) in [c.name for c in client.list_collections()]:
            client.delete_collection(collection_name(name))  # recreate: a rerun never appends
        col = client.create_collection(
            collection_name(name),
            configuration={"hnsw": {"space": "cosine"}},  # distance = 1 - cosine similarity
            metadata={"embedding_model": MODEL_NAME, "config": repr(cfg)},
            embedding_function=None,  # we always pass our own vectors
        )
        col.add(ids=[c.chunk_id for c in chunks], embeddings=embed([c.text for c in chunks]),
                documents=[c.text for c in chunks], metadatas=[c.metadata for c in chunks])
        all_parents[name] = {p.chunk_id: {"text": p.text, "metadata": p.metadata} for p in parents}
        sizes = [c.words for c in chunks]
        stats[name] = {"chunks": col.count(), "parents": len(parents),
                       "avg_words": round(sum(sizes) / len(sizes), 1), "min": min(sizes), "max": max(sizes),
                       "per_doc": dict(Counter(c.doc_id for c in chunks))}
    PARENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    PARENTS_PATH.write_text(json.dumps(all_parents, indent=1, ensure_ascii=False), encoding="utf-8")
    return stats


def _short(text: str, n: int = 10) -> str:
    w = text.split()
    return " ".join(w) if len(w) <= 2 * n else f"{' '.join(w[:n])} ... {' '.join(w[-n:])}"


def show_doc(doc_id: str) -> None:
    """Print how each strategy cut one document (no embedding needed)."""
    doc = next(d for d in load_kb() if d.doc_id == doc_id)
    for name, cfg in STRATEGIES.items():
        chunks, parents = chunk_doc(doc, name, cfg)
        print(f"\n=== {name} {cfg}: {len(chunks)} search chunks, {len(parents)} parents")
        for c in chunks:
            parent = f"  -> parent {c.metadata['parent_id']}" if "parent_id" in c.metadata else ""
            print(f"{c.chunk_id:<14} words {c.metadata['word_start']:>4}+{c.words:<4}{parent}\n    {_short(c.text)}")
        for p in parents:
            print(f"PARENT {p.chunk_id:<10} {p.words:>4} words  [{p.metadata['section'] or 'window'}]")


def peek(question: str, k: int = 3) -> None:
    """Top-k chunks per collection for one question, with cosine similarity (1 - distance)."""
    client = get_chroma()
    q = embed([question])
    print(f"Q: {question}")
    for name in STRATEGIES:
        res = client.get_collection(collection_name(name)).query(query_embeddings=q, n_results=k,
                                                                 include=["distances", "documents", "metadatas"])
        print(f"\n=== {collection_name(name)}")
        for cid, dist, text, meta in zip(res["ids"][0], res["distances"][0], res["documents"][0], res["metadatas"][0]):
            parent = f" -> {meta['parent_id']}" if "parent_id" in meta else ""
            print(f"{1 - dist:.2f}  {cid}{parent}  [{meta['title']} / {meta['section'] or '-'}]\n      {_short(text, 8)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", metavar="DOC_ID")
    ap.add_argument("--peek", metavar="QUESTION")
    args = ap.parse_args()
    if args.show:
        return show_doc(args.show)
    if args.peek:
        return peek(args.peek)
    for name, s in build_index().items():
        print(f"{collection_name(name):<18} chunks {s['chunks']:>3}  parents {s['parents']:>3}  "
              f"words avg {s['avg_words']} (min {s['min']}, max {s['max']})")
        print(f"   per doc: {s['per_doc']}")
    print(f"wrote {CHROMA_DIR}/ and {PARENTS_PATH}")


if __name__ == "__main__":
    main()
