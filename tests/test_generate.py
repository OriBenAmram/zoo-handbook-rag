import json
from collections import Counter

from src.generate_questions import BROKEN_MESS, TRUTH_COLUMNS, case_type_counts, generate, write_outputs

N, SEED = 400, 42


def _parse(lines):
    """JSON-parse the lines that parse; malformed ones are skipped."""
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            pass
    return out


def test_same_seed_same_output(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        write_outputs(*generate(N, SEED), raw_path=d / "raw.jsonl", truth_path=d / "truth.csv", sample_dir=d / "s")
    assert (a / "raw.jsonl").read_bytes() == (b / "raw.jsonl").read_bytes()
    assert (a / "truth.csv").read_bytes() == (b / "truth.csv").read_bytes()


def test_case_type_mix_exact():
    _, truth = generate(N, SEED)
    clean = Counter(t["case_type"] for t in truth if t["mess_type"] not in BROKEN_MESS)
    assert dict(clean) == case_type_counts(N, {"A": .25, "B": .15, "C": .20, "updated": .15, "absent": .10, "mixed": .15})


def test_one_truth_row_per_id():
    lines, truth = generate(N, SEED)
    ids = [t["id"] for t in truth]
    assert len(ids) == len(set(ids))
    assert {r["id"] for r in _parse(lines)} <= set(ids)
    assert all(set(t) == set(TRUTH_COLUMNS) for t in truth)


def test_raw_has_no_truth_fields():
    lines, _ = generate(N, SEED)
    for row in _parse(lines):
        assert set(row) <= {"id", "ts", "channel", "subject", "body"}


def test_running_example_q0412():
    lines, truth = generate(N, SEED)
    q = next(r for r in _parse(lines) if r["id"] == "Q-0412")
    assert q == {"id": "Q-0412", "ts": "2026-11-17T09:12:03Z", "channel": "staff-form",
                 "subject": "Lemur feeding", "body": "A visitor wants to give the lemurs some apple. Is that okay today?"}
    t = next(t for t in truth if t["id"] == "Q-0412")
    assert (t["rule_id"], t["expected_key_fact"], t["expected_doc_id"]) == ("R01", "senior keeper", "kb-03")
    assert sum('"Q-0412"' in ln for ln in lines) == 2  # sent twice: one copy must be dropped in Phase 2


def test_running_example_bad_row_q0413():
    lines, truth = generate(N, SEED)
    q = next(r for r in _parse(lines) if r["id"] == "Q-0413")
    assert q == {"id": "Q-0413", "ts": "14/11/26 ??", "channel": "staff-form", "subject": "", "body": None}
    assert next(t for t in truth if t["id"] == "Q-0413")["mess_type"] == "missing_body+bad_ts"


def test_mess_rate_about_5_percent():
    lines, truth = generate(N, SEED)
    broken = sum(t["mess_type"] in BROKEN_MESS for t in truth)
    duplicates = len(lines) - len(truth)
    assert 0.04 <= (broken + duplicates) / len(lines) <= 0.06
    malformed = len(lines) - len(_parse(lines))
    assert malformed == sum(t["mess_type"] == "malformed" for t in truth) == 4
