from src.chunk_config import STRATEGIES, FixedSize, ParentChild
from src.chunking import chunk_doc, fixed_chunks, parent_child_chunks, split_sentences
from src.kb_parse import load_kb

KB = {d.doc_id: d for d in load_kb()}
FIXED, PC = STRATEGIES["fixed"], STRATEGIES["parent_child"]


def norm(text):
    return " ".join(text.split())


def test_config_lives_in_one_place():
    assert FIXED == FixedSize(size=150, overlap=30)
    assert PC == ParentChild(child_words=60, window=600)


def test_fixed_sizes_and_overlap():
    for doc in KB.values():
        chunks = fixed_chunks(doc, FIXED)
        assert all(c.words == 150 for c in chunks[:-1]), doc.doc_id
        for a, b in zip(chunks, chunks[1:]):
            assert a.text.split()[-30:] == b.text.split()[:30]
        assert norm(" ".join(c.text for c in chunks[:1])) in norm(doc.full_text)


def test_children_sit_inside_their_parent():
    for doc in KB.values():
        children, parents = parent_child_chunks(doc, PC)
        by_id = {p.chunk_id: p for p in parents}
        for c in children:
            assert norm(c.text) in norm(by_id[c.metadata["parent_id"]].text), c.chunk_id


def test_children_are_sentence_cut_and_small():
    for doc in KB.values():
        children, _ = parent_child_chunks(doc, PC)
        for c in children:
            assert c.text.rstrip()[-1] in ".!?:\"", c.chunk_id  # ends on a sentence end
            assert c.words <= PC.child_words or len(split_sentences(c.text)) == 1, c.chunk_id


def test_running_example_cut():
    fixed = {c.chunk_id: c.text for c in fixed_chunks(KB["kb-03"], FIXED)}
    assert "never feed the lemurs" in fixed["kb-03-f4"] and "senior keeper" not in fixed["kb-03-f4"]
    assert "senior keeper" in fixed["kb-03-f5"] and "never feed the lemurs" not in fixed["kb-03-f5"]
    _, parents = parent_child_chunks(KB["kb-03"], PC)
    p2 = next(p for p in parents if p.chunk_id == "kb-03-p2")
    assert "never feed the lemurs" in p2.text and "senior keeper" in p2.text


def test_logbook_parents_are_windows():
    log = KB["kb-07"]
    assert len(log.sections) == 1 and log.sections[0].heading is None  # heading-based chunking = one giant chunk
    children, parents = parent_child_chunks(log, PC)
    assert len(parents) == len(children) > 10
    assert all(p.chunk_id.startswith("kb-07-w") and p.words <= PC.window for p in parents)


def test_fact_sheet_parents_are_single_animals():
    _, parents = parent_child_chunks(KB["kb-08"], PC)
    assert all(p.words <= 90 for p in parents)


def test_chunk_ids_unique_and_metadata_complete():
    for name, cfg in STRATEGIES.items():
        ids = []
        for doc in KB.values():
            chunks, _ = chunk_doc(doc, name, cfg)
            ids += [c.chunk_id for c in chunks]
            for c in chunks:
                assert {"doc_id", "title", "section", "effective_date", "effective_date_int",
                        "strategy", "word_start", "supersedes"} <= set(c.metadata)
                assert all(v is not None for v in c.metadata.values())
        assert len(ids) == len(set(ids)), name
