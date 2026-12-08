"""Parse kb/*.md: front matter (doc_id, title, effective_date, supersedes) + sections by `##` heading."""
import re
from dataclasses import dataclass, field
from pathlib import Path

KB_DIR = Path("kb")
NOT_INDEXED = {"RULES.md"}  # the rules list is for testing only


@dataclass
class Section:
    index: int  # 1-based
    heading: str | None  # None for a document without headings
    paragraphs: list[str]

    @property
    def text(self) -> str:
        return "\n\n".join(self.paragraphs)


@dataclass
class KbDoc:
    doc_id: str
    title: str
    effective_date: str
    supersedes: str | None
    filename: str
    sections: list[Section] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        """Whole document as plain text, headings kept as their own line."""
        parts = [(f"{s.heading}\n" if s.heading else "") + s.text for s in self.sections]
        return "\n\n".join(parts)

    @property
    def has_headings(self) -> bool:
        return any(s.heading for s in self.sections)


def parse_front_matter(text: str) -> tuple[dict, str]:
    """Split '---\\nkey: value\\n---\\nbody' into (meta, body)."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, flags=re.S)
    if not m:
        raise ValueError("missing front matter")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip() or None
    return meta, m.group(2)


def _paragraphs(lines: list[str]) -> list[str]:
    """Blank-line separated paragraphs, each collapsed to single spaces."""
    paras, current = [], []
    for line in lines + [""]:
        if line.strip():
            current.append(line.strip())
        elif current:
            paras.append(re.sub(r"\s+", " ", " ".join(current)))
            current = []
    return paras


def parse_doc(path: Path) -> KbDoc:
    """One markdown file -> KbDoc. `# ` is the title line (dropped), each `## ` starts a section."""
    meta, body = parse_front_matter(Path(path).read_text(encoding="utf-8"))
    sections: list[Section] = []
    heading, buf = None, []

    def flush():
        paras = _paragraphs(buf)
        if paras:
            sections.append(Section(len(sections) + 1, heading, paras))

    for line in body.splitlines():
        if line.startswith("## "):
            flush()
            heading, buf = line[3:].strip(), []
        elif line.startswith("# "):
            continue
        else:
            buf.append(line)
    flush()
    return KbDoc(meta["doc_id"], meta["title"], meta["effective_date"], meta.get("supersedes"),
                 Path(path).name, sections)


def load_kb(kb_dir: Path = KB_DIR) -> list[KbDoc]:
    """All handbook documents, sorted by doc_id; RULES.md is skipped."""
    docs = [parse_doc(p) for p in sorted(Path(kb_dir).glob("*.md")) if p.name not in NOT_INDEXED]
    return sorted(docs, key=lambda d: d.doc_id)
