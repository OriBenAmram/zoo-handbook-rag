"""Chunking strategies: every size, overlap and parent size lives here, nowhere else.

Each entry becomes one ChromaDB collection named kb_<name>.
To add a control collection later, add one line, e.g.:
    "fixed_60": FixedSize(size=60, overlap=0),
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class FixedSize:
    size: int  # words per chunk
    overlap: int  # words shared with the next chunk


@dataclass(frozen=True)
class ParentChild:
    child_words: int  # target child size; children are cut at sentence ends
    window: int  # parent size (words) for documents without headings


STRATEGIES = {
    "fixed": FixedSize(size=150, overlap=30),
    "parent_child": ParentChild(child_words=60, window=600),
}
