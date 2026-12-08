"""Generate staff questions (raw JSONL) and a separate answer key (truth.csv).

Run: python -m src.generate_questions --n 400 --seed 42
Everything comes from one random.Random(seed): same seed, same files.
"""
import argparse
import csv
import json
import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.domain import CASE_TYPE_MIX, RULES, Rule, expected_fact, rules_by_case_type

RAW_PATH = Path("data/raw/staff_form.jsonl")
TRUTH_PATH = Path("data/truth.csv")
SAMPLE_DIR = Path("data/samples")
CHANNEL = "staff-form"
MONTH_START = datetime(2026, 11, 1, tzinfo=timezone.utc)
DAYS = 30

TRUTH_COLUMNS = [
    "id", "case_type", "true_category", "expected_doc_id", "rule_id", "expected_key_fact",
    "accepted_variants", "superseded_fact", "needs_person", "mess_type",
]

# The running example from CLAUDE.md, fixed so every phase can show it.
RUNNING_EXAMPLE_ID = "Q-0412"
RUNNING_EXAMPLE = {"ts": "2026-11-17T09:12:03Z", "channel": CHANNEL, "subject": "Lemur feeding",
                   "body": "A visitor wants to give the lemurs some apple. Is that okay today?"}
RESERVED_IDS = {"Q-0412", "Q-0413"}
# The running example's bad row (missing body + unparseable timestamp).
BAD_ROW_ID = "Q-0413"
BAD_ROW = {"ts": "14/11/26 ??", "channel": CHANNEL, "subject": "", "body": None}

# Mess plan, ~5% of lines. Broken rows are EXTRA questions on top of the n clean ones;
# duplicates are extra copies of clean lines. "duplicated" ids are still answerable.
MESS_PLAN = {"missing_body": 3, "missing_subject": 2, "bad_ts": 5, "malformed": 4, "duplicated": 4}
# (+ Q-0413 as a 4th missing-body row, + the second Q-0412 as a 5th duplicate)
BAD_TIMESTAMPS = ["2026-13-45T99:00:00Z", "yesterday morning", "", "31/11/2026 25:61", "N/A"]
BROKEN_MESS = {"missing_body", "missing_subject", "bad_ts", "malformed", "missing_body+bad_ts"}

STAFF_NAMES = ["Dana", "Yossi", "Maya", "Omer", "Noa", "Avi", "Tamar", "Eitan", "Shira", "Sam", "Priya", "Tom"]
GREETINGS = ["Hi, ", "Hey team, ", "Morning! ", "Quick one: ", "Hello, "]
SIGN_OFFS = [" Thanks, {name}", " - {name}", " Thx! {name}", " ({name}, river zone)"]


@dataclass
class Record:
    """One question before serialization: raw form fields + its answer key."""
    raw: dict  # ts, channel, subject, body (id is added at the end)
    truth: dict
    sort_ts: str  # real timestamp, used for id order even if raw ts gets broken
    fixed_id: str | None = None
    id: str = ""
    extra: dict = field(default_factory=dict)  # mess details used at serialization


def random_ts(rng: random.Random) -> str:
    """A timestamp in Nov 2026, during opening hours (07:00-19:59 UTC)."""
    day = MONTH_START + timedelta(days=rng.randrange(DAYS))
    t = day.replace(hour=rng.randint(7, 19), minute=rng.randrange(60), second=rng.randrange(60))
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def add_noise(body: str, rng: random.Random) -> str:
    """Make a phrasing look typed by a real person: greeting, sign-off, a typo, lowercase."""
    if rng.random() < 0.15:
        words = body.split(" ")
        idx = [i for i, w in enumerate(words) if len(w) >= 5 and w.isalpha()]
        if idx:
            i = rng.choice(idx)
            w = words[i]
            j = rng.randrange(1, len(w) - 2)
            words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]  # swap two neighbouring letters
            body = " ".join(words)
    if rng.random() < 0.10:
        body = body.lower()
    if rng.random() < 0.30:
        body = rng.choice(GREETINGS) + body[0].lower() + body[1:]
    if rng.random() < 0.30:
        body += rng.choice(SIGN_OFFS).format(name=rng.choice(STAFF_NAMES))
    return body


def truth_row(rule: Rule, ts: str) -> dict:
    """The answer key for one question; day- and season-dependent facts use the question's date."""
    d = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
    fact, variants = expected_fact(rule, d.weekday(), d.month)
    return {
        "case_type": rule.case_type,
        "true_category": rule.category,
        "expected_doc_id": "|".join(rule.doc_ids),
        "rule_id": rule.rule_id,
        "expected_key_fact": fact,
        "accepted_variants": "|".join(variants),
        "superseded_fact": rule.superseded_fact or "",
        "needs_person": str(rule.needs_person).lower(),
        "mess_type": "",
    }


def make_question(rule: Rule, rng: random.Random) -> Record:
    """One question for `rule`: random phrasing, timestamp and noise."""
    subject, body = rng.choice(rule.phrasings)
    ts = random_ts(rng)
    raw = {"ts": ts, "channel": CHANNEL, "subject": subject, "body": add_noise(body, rng)}
    return Record(raw=raw, truth=truth_row(rule, ts), sort_ts=ts)


def case_type_counts(n: int, mix: dict[str, float]) -> dict[str, int]:
    """Split n into whole counts per case type that add up to exactly n (largest remainder)."""
    exact = {ct: n * share for ct, share in mix.items()}
    counts = {ct: int(v) for ct, v in exact.items()}
    for ct in sorted(exact, key=lambda c: exact[c] - counts[c], reverse=True)[: n - sum(counts.values())]:
        counts[ct] += 1
    return counts


def build_questions(n: int, rng: random.Random, mix: dict[str, float] = CASE_TYPE_MIX) -> list[Record]:
    """n clean questions in the given case-type mix; the running example is one of the type-A ones."""
    by_type = rules_by_case_type()
    counts = case_type_counts(n, mix)
    counts["A"] -= 1  # the running example fills one A slot
    records = []
    for ct, k in counts.items():
        for _ in range(k):
            records.append(make_question(rng.choice(by_type[ct]), rng))
    lemur = next(r for r in RULES if r.rule_id == "R01")
    records.append(Record(raw=dict(RUNNING_EXAMPLE), truth=truth_row(lemur, RUNNING_EXAMPLE["ts"]),
                          sort_ts=RUNNING_EXAMPLE["ts"], fixed_id=RUNNING_EXAMPLE_ID))
    return records


def inject_mess(records: list[Record], rng: random.Random, mix: dict[str, float] = CASE_TYPE_MIX) -> list[Record]:
    """Add broken extra rows and mark some clean rows for duplication. Truth records what was done."""
    by_type = rules_by_case_type()
    types, weights = list(mix), list(mix.values())

    def extra(mess_type: str) -> Record:
        rec = make_question(rng.choice(by_type[rng.choices(types, weights)[0]]), rng)
        rec.truth["mess_type"] = mess_type
        return rec

    out = list(records)
    for variant in range(MESS_PLAN["missing_body"]):
        rec = extra("missing_body")
        if variant == 0:
            rec.raw["body"] = None
        elif variant == 1:
            del rec.raw["body"]
        else:
            rec.raw["body"] = "   "
        out.append(rec)
    for variant in range(MESS_PLAN["missing_subject"]):
        rec = extra("missing_subject")
        if variant == 0:
            rec.raw["subject"] = ""
        else:
            del rec.raw["subject"]
        out.append(rec)
    for bad in BAD_TIMESTAMPS[: MESS_PLAN["bad_ts"]]:
        rec = extra("bad_ts")
        rec.raw["ts"] = bad
        out.append(rec)
    for variant in range(MESS_PLAN["malformed"]):
        rec = extra("malformed")
        rec.extra["malformed"] = variant
        out.append(rec)

    # The running example's bad row: no underlying question, so the truth is empty.
    empty = {c: "" for c in TRUTH_COLUMNS if c != "id"}
    out.append(Record(raw=dict(BAD_ROW), truth={**empty, "mess_type": "missing_body+bad_ts"},
                      sort_ts="2026-11-14T00:00:00Z", fixed_id=BAD_ROW_ID))

    # Duplicates: the running example plus a few random clean rows get sent twice.
    clean = [r for r in records if r.fixed_id != RUNNING_EXAMPLE_ID]
    for rec in [next(r for r in records if r.fixed_id == RUNNING_EXAMPLE_ID)] + rng.sample(clean, MESS_PLAN["duplicated"]):
        rec.extra["duplicate"] = True
        rec.truth["mess_type"] = "duplicated"
    return out


def assign_ids(records: list[Record]) -> list[Record]:
    """Ids follow submission time (Q-0001, Q-0002, ...); fixed ids keep their number."""
    free = (f"Q-{i:04d}" for i in range(1, 10_000) if f"Q-{i:04d}" not in RESERVED_IDS)
    for rec in sorted(records, key=lambda r: r.sort_ts):
        rec.id = rec.fixed_id or next(free)
        rec.truth["id"] = rec.id
    return sorted(records, key=lambda r: r.id)


def to_line(rec: Record) -> str:
    """Serialize one record as a JSON line; malformed records get broken JSON on purpose."""
    line = json.dumps({"id": rec.id, **rec.raw}, ensure_ascii=False)
    variant = rec.extra.get("malformed")
    if variant == 0:
        return line[: len(line) // 2]  # truncated mid-way
    if variant == 1:
        return str({"id": rec.id, **rec.raw})  # Python dict with single quotes, not JSON
    if variant == 2:
        return line[:-1] + ", }"  # trailing comma
    if variant == 3:
        return line + " <<sent from my phone>>"  # junk after the object
    return line


def generate(n: int, seed: int) -> tuple[list[str], list[dict]]:
    """Build everything in memory: raw JSONL lines (with mess) and truth rows (one per id)."""
    rng = random.Random(seed)
    records = assign_ids(inject_mess(build_questions(n, rng), rng))
    lines = [to_line(r) for r in records]
    for rec in [r for r in records if r.extra.get("duplicate")]:
        line = to_line(rec)
        lines.insert(rng.randint(lines.index(line) + 1, len(lines)), line)  # resent later
    return lines, [r.truth for r in records]


def write_outputs(lines: list[str], truth: list[dict], raw_path: Path = RAW_PATH,
                  truth_path: Path = TRUTH_PATH, sample_dir: Path = SAMPLE_DIR, sample_size: int = 20) -> None:
    """Write the raw JSONL, truth.csv, and a small committed sample of both."""
    for p in (raw_path.parent, truth_path.parent, sample_dir):
        p.mkdir(parents=True, exist_ok=True)
    raw_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_csv(truth_path, truth)
    # Sample: the first lines, plus the running example rows (Q-0412 twice, Q-0413).
    special = [ln for ln in lines if '"Q-0412"' in ln or "'Q-0412'" in ln or '"Q-0413"' in ln]
    sample_lines = lines[: sample_size - len(special)] + special
    sample_ids = {t["id"] for t in truth if any(f'"{t["id"]}"' in ln for ln in sample_lines)}
    (sample_dir / "staff_form_sample.jsonl").write_text("\n".join(sample_lines) + "\n", encoding="utf-8")
    _write_csv(sample_dir / "truth_sample.csv", [t for t in truth if t["id"] in sample_ids])


def _write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=TRUTH_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def summarize(lines: list[str], truth: list[dict]) -> str:
    """Counts per case type, per category, and per mess type."""
    clean = [t for t in truth if t["mess_type"] not in BROKEN_MESS]
    mess = Counter(t["mess_type"] for t in truth if t["mess_type"] in BROKEN_MESS)
    dup_lines = len(lines) - len(truth)
    messy = sum(mess.values()) + dup_lines
    parts = [
        f"raw lines: {len(lines)} | unique ids: {len(truth)} | clean ids: {len(clean)}",
        f"case types (clean): {dict(Counter(t['case_type'] for t in clean))}",
        f"categories (clean): {dict(Counter(t['true_category'] for t in clean))}",
        f"needs person (clean): {sum(t['needs_person'] == 'true' for t in clean)}",
        f"mess: {dict(mess)} + duplicate lines: {dup_lines} -> {messy}/{len(lines)} = {messy / len(lines):.1%}",
    ]
    return "\n".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, default=400, help="number of clean questions")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    lines, truth = generate(args.n, args.seed)
    write_outputs(lines, truth)
    print(summarize(lines, truth))
    print(f"wrote {RAW_PATH}, {TRUTH_PATH}, {SAMPLE_DIR}/")


if __name__ == "__main__":
    main()
