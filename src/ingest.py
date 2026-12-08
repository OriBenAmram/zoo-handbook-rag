"""Ingest pipeline: raw JSONL -> raw_lines / staging_questions / quarantine (load jobs) -> clean_questions (SQL).

Run: python -m src.ingest
Idempotent: every load uses WRITE_TRUNCATE, so a rerun replaces rows instead of adding them.
"""
from datetime import datetime, timezone
from pathlib import Path

from google.cloud import bigquery

from src.bq import ensure_dataset, get_client
from src.clean import parse_file
from src.config import get_settings

RAW_FILE = Path("data/raw/staff_form.jsonl")
F = bigquery.SchemaField

SCHEMAS = {
    "raw_lines": [
        F("line_no", "INT64", mode="REQUIRED"),
        F("raw_line", "STRING", mode="REQUIRED"),
        F("source_file", "STRING", mode="REQUIRED"),
        F("ingested_at", "TIMESTAMP", mode="REQUIRED"),
    ],
    "staging_questions": [
        F("id", "STRING", mode="REQUIRED"),
        F("ts", "TIMESTAMP", mode="REQUIRED"),
        F("channel", "STRING", mode="REQUIRED"),
        F("subject", "STRING"),
        F("body", "STRING", mode="REQUIRED"),
        F("text", "STRING", mode="REQUIRED"),
        F("line_no", "INT64", mode="REQUIRED"),
        F("ingested_at", "TIMESTAMP", mode="REQUIRED"),
    ],
    "quarantine": [
        F("line_no", "INT64", mode="REQUIRED"),
        F("id", "STRING"),
        F("raw_line", "STRING", mode="REQUIRED"),
        F("reasons", "STRING", mode="REPEATED"),  # an array: one row can fail several checks
        F("ingested_at", "TIMESTAMP", mode="REQUIRED"),
    ],
}


def table_id(name: str) -> str:
    s = get_settings()
    return f"{s.project_id}.{s.dataset}.{name}"


def load_rows(client: bigquery.Client, table: str, rows: list[dict],
              disposition: str = bigquery.WriteDisposition.WRITE_TRUNCATE) -> bigquery.LoadJob:
    """Load a list of dicts into `table` with a load job (free in the sandbox) and wait for it."""
    config = bigquery.LoadJobConfig(schema=SCHEMAS[table], write_disposition=disposition)
    job = client.load_table_from_json(rows, table_id(table), job_config=config)
    job.result()  # blocks until done; raises if the job failed
    return job


def load_layers(client: bigquery.Client, path: Path = RAW_FILE) -> dict[str, int]:
    """Parse the file in Python, then load raw, staging and quarantine. Returns rows loaded per table."""
    raw, staging, quarantine = parse_file(path)
    ingested_at = datetime.now(timezone.utc).isoformat()
    counts = {}
    for name, rows in (("raw_lines", raw), ("staging_questions", staging), ("quarantine", quarantine)):
        job = load_rows(client, name, [{**r, "ingested_at": ingested_at} for r in rows])
        counts[name] = job.output_rows
    return counts


def main() -> None:
    client = get_client()
    ensure_dataset(client)
    for name, n in load_layers(client).items():
        print(f"{name:<18} {n:>4} rows  (load job, WRITE_TRUNCATE)")


if __name__ == "__main__":
    main()
