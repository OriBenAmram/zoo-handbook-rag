"""The two chunking strategies. Sizes come from src/chunk_config.py.

fixed:        kb-03-f1, kb-03-f2, ...   every `size` words, `overlap` words shared, headings ignored
parent_child: children kb-03-p2-c1 ... (searched)  ->  parent kb-03-p2 = the whole `##` section (returned)
              no headings: children kb-07-c5 -> parent kb-07-w5 = `window` words centred on child 5
"""
import re
from dataclasses import dataclass, field

from src.chunk_config import FixedSize, ParentChild
from src.kb_parse import KbDoc


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    text: str
    metadata: dict = field(default_factory=dict)

    @property
    def words(self) -> int:
        return len(self.text.split())


def _base_meta(doc: KbDoc, strategy: str) -> dict:
    # Chroma metadata values must be str/int/float/bool (no None).
    return {
        "doc_id": doc.doc_id,
        "title": doc.title,
        "effective_date": doc.effective_date,
        "effective_date_int": int(doc.effective_date.replace("-", "")),
        "supersedes": doc.supersedes or "",
        "strategy": strategy,
    }


def fixed_chunks(doc: KbDoc, cfg: FixedSize, strategy: str = "fixed") -> list[Chunk]:
    """Slide a window of cfg.size words over the whole document, stepping size - overlap."""
    tagged = []  # (word, section heading) so each chunk knows where it starts
    for s in doc.sections:
        text = (f"{s.heading}\n" if s.heading else "") + s.text
        tagged += [(w, s.heading or "") for w in text.split()]
    step = cfg.size - cfg.overlap
    chunks, start, n = [], 0, 0
    while True:
        n += 1
        piece = tagged[start:start + cfg.size]
        meta = {**_base_meta(doc, strategy), "section": piece[0][1], "word_start": start}
        chunks.append(Chunk(f"{doc.doc_id}-f{n}", doc.doc_id, " ".join(w for w, _ in piece), meta))
        if start + cfg.size >= len(tagged):
            return chunks
        start += step


def split_sentences(text: str) -> list[str]:
    """Split on . ! ? followed by whitespace, and on paragraph breaks."""
    out = []
    for para in text.split("\n\n"):
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+", para) if s.strip()]
    return out


def _pack(sentences: list[str], target: int) -> list[str]:
    """Group whole sentences into pieces of about `target` words (never split a sentence)."""
    pieces, cur = [], []
    for s in sentences:
        if cur and len(" ".join(cur + [s]).split()) > target:
            pieces.append(" ".join(cur))
            cur = []
        cur.append(s)
    if cur:
        pieces.append(" ".join(cur))
    return pieces


def parent_child_chunks(doc: KbDoc, cfg: ParentChild, strategy: str = "parent_child") -> tuple[list[Chunk], list[Chunk]]:
    """Returns (children, parents). Children are searched; their parent is what the model reads."""
    children, parents = [], []
    if doc.has_headings:
        word_pos = 0
        for s in doc.sections:
            pid = f"{doc.doc_id}-p{s.index}"
            ptext = (f"{s.heading}\n" if s.heading else "") + s.text
            meta = {**_base_meta(doc, strategy), "section": s.heading or "", "word_start": word_pos}
            parents.append(Chunk(pid, doc.doc_id, ptext, meta))
            child_pos = word_pos + len((s.heading or "").split())
            for n, piece in enumerate(_pack(split_sentences(s.text), cfg.child_words), start=1):
                children.append(Chunk(f"{pid}-c{n}", doc.doc_id, piece,
                                      {**meta, "word_start": child_pos, "parent_id": pid}))
                child_pos += len(piece.split())
            word_pos += len(ptext.split())
        return children, parents

    # No headings: a parent is a window of cfg.window words centred on each child.
    words = doc.full_text.split()
    pos = 0
    for n, piece in enumerate(_pack(split_sentences(doc.full_text), cfg.child_words), start=1):
        size = len(piece.split())
        centre = pos + size // 2
        start = max(0, min(centre - cfg.window // 2, len(words) - cfg.window))
        pid = f"{doc.doc_id}-w{n}"
        meta = {**_base_meta(doc, strategy), "section": "", "word_start": pos}
        parents.append(Chunk(pid, doc.doc_id, " ".join(words[start:start + cfg.window]), {**meta, "word_start": start}))
        children.append(Chunk(f"{doc.doc_id}-c{n}", doc.doc_id, piece, {**meta, "parent_id": pid}))
        pos += size
    return children, parents


def chunk_doc(doc: KbDoc, name: str, cfg) -> tuple[list[Chunk], list[Chunk]]:
    """Dispatch on the config type. Returns (chunks to search, parents); parents is empty for fixed."""
    if isinstance(cfg, FixedSize):
        return fixed_chunks(doc, cfg, name), []
    if isinstance(cfg, ParentChild):
        return parent_child_chunks(doc, cfg, name)
    raise TypeError(f"unknown strategy config: {cfg!r}")
