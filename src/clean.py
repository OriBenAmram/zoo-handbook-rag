"""Parse and validate the raw staff-form JSONL into one schema (id, ts, channel, text).

Pure Python, no cloud. Malformed JSON must be caught here: a BigQuery load job
would fail the whole file on a single bad line.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

CHANNEL = "staff-form"
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"  # strict ISO 8601 UTC; anything else is rejected, not guessed


def parse_ts(value, now: datetime | None = None) -> datetime | None:
    """Strict ISO 8601 UTC timestamp, not in the future; None if it fails."""
    if not isinstance(value, str):
        return None
    try:
        ts = datetime.strptime(value, TS_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return ts if ts <= (now or datetime.now(timezone.utc)) else None


def build_text(subject, body: str) -> str:
    """'Lemur feeding' + 'A visitor…' -> 'Lemur feeding. A visitor…'; body only if no subject."""
    body = body.strip()
    subject = subject.strip() if isinstance(subject, str) else ""
    if not subject:
        return body
    sep = " " if subject[-1] in ".?!" else ". "
    return subject + sep + body


def parse_line(line_no: int, line: str, now: datetime | None = None) -> tuple[dict | None, dict | None]:
    """One raw line -> (staging_row, None) if valid, else (None, quarantine_row) with every reason found."""
    try:
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError("not a JSON object")
    except ValueError:  # JSONDecodeError is a ValueError
        return None, {"line_no": line_no, "id": None, "raw_line": line, "reasons": ["malformed_json"]}

    reasons = []
    qid = obj.get("id")
    if not isinstance(qid, str) or not qid.strip():
        reasons.append("missing_id")
    body = obj.get("body")
    if not isinstance(body, str) or not body.strip():
        reasons.append("missing_body")
    ts = parse_ts(obj.get("ts"), now)
    if ts is None:
        reasons.append("bad_timestamp")
    if obj.get("channel") != CHANNEL:
        reasons.append("bad_channel")

    if reasons:
        return None, {"line_no": line_no, "id": qid if isinstance(qid, str) else None,
                      "raw_line": line, "reasons": reasons}
    subject = obj.get("subject")
    return {
        "id": qid.strip(),
        "ts": ts.isoformat(),
        "channel": CHANNEL,
        "subject": subject if isinstance(subject, str) else None,
        "body": body,
        "text": build_text(subject, body),
        "line_no": line_no,
    }, None


def parse_file(path: Path, now: datetime | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """Whole file -> (raw_rows, staging_rows, quarantine_rows). Line numbers start at 1; blank lines are skipped."""
    raw, staging, quarantine = [], [], []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        raw.append({"line_no": line_no, "raw_line": line, "source_file": Path(path).name})
        ok, bad = parse_line(line_no, line, now)
        if ok:
            staging.append(ok)
        else:
            quarantine.append(bad)
    return raw, staging, quarantine
