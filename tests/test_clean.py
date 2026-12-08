import json
from datetime import datetime, timezone

from src.clean import build_text, parse_file, parse_line, parse_ts
from src.generate_questions import BROKEN_MESS, generate, write_outputs

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)
Q0412 = ('{"id": "Q-0412", "ts": "2026-11-17T09:12:03Z", "channel": "staff-form", "subject": "Lemur feeding", '
         '"body": "A visitor wants to give the lemurs some apple. Is that okay today?"}')
Q0413 = '{"id":"Q-0413","ts":"14/11/26 ??","channel":"staff-form","subject":"","body":null}'


def test_running_example_parses():
    row, bad = parse_line(1, Q0412, NOW)
    assert bad is None
    assert row["text"] == "Lemur feeding. A visitor wants to give the lemurs some apple. Is that okay today?"
    assert row["ts"] == "2026-11-17T09:12:03+00:00"


def test_running_example_bad_row():
    row, bad = parse_line(2, Q0413, NOW)
    assert row is None
    assert bad["id"] == "Q-0413" and bad["reasons"] == ["missing_body", "bad_timestamp"]


def test_malformed_variants():
    good = json.loads(Q0412)
    for line in (Q0412[: len(Q0412) // 2], str(good), Q0412[:-1] + ", }", Q0412 + " <<sent from my phone>>", "[1, 2]"):
        row, bad = parse_line(1, line, NOW)
        assert row is None and bad["reasons"] == ["malformed_json"], line


def test_blank_body_and_missing_subject():
    obj = json.loads(Q0412)
    _, bad = parse_line(1, json.dumps({**obj, "body": "   "}), NOW)
    assert bad["reasons"] == ["missing_body"]
    del obj["subject"]
    row, _ = parse_line(1, json.dumps(obj), NOW)
    assert row["text"] == obj["body"]


def test_timestamps_strict():
    assert parse_ts("2026-11-17T09:12:03Z", NOW)
    for bad in ("17/11/2026 09:12", "2026-13-45T99:00:00Z", "", "N/A", None, 1700000000, "2027-01-01T00:00:00Z"):
        assert parse_ts(bad, NOW) is None, bad


def test_build_text_punctuation():
    assert build_text("Red panda show?", "A group…") == "Red panda show? A group…"
    assert build_text("", "Just the body") == "Just the body"


def test_cleaner_matches_answer_key(tmp_path):
    # Quarantined ids must be exactly the broken ids in truth.csv; missing_subject rows are kept.
    lines, truth = generate(400, 42)
    write_outputs(lines, truth, raw_path=tmp_path / "raw.jsonl", truth_path=tmp_path / "t.csv", sample_dir=tmp_path / "s")
    raw, staging, quarantine = parse_file(tmp_path / "raw.jsonl", NOW)
    expected_bad = {t["id"] for t in truth if t["mess_type"] in BROKEN_MESS - {"missing_subject"}}
    # Malformed lines have no parsed id, so find it in the raw text ('Q-0382' or "Q-0382").
    found_bad = {q["id"] for q in quarantine if q["id"]} | {
        next(t["id"] for t in truth if t["id"] in q["raw_line"]) for q in quarantine if not q["id"]}
    assert found_bad == expected_bad
    assert len(raw) == 420 and len(quarantine) == 13 and len(staging) == 407
