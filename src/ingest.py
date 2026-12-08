"""Ingest pipeline: raw JSONL -> raw_lines / staging_questions / quarantine (load jobs) -> clean_questions (SQL).

Run: python -m src.ingest
Idempotent: every load uses WRITE_TRUNCATE, so a rerun replaces rows instead of adding them.
"""
from datetime import datetime, timezone
from pathlib import Path

from google.cloud import bigquery

from src.bq import ensure_dataset, get_client, run_query, run_sql_file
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
    "ingest_runs": [  # append-only run log: shows that reruns give the same counts
        F("run_id", "STRING", mode="REQUIRED"),
        F("started_at", "TIMESTAMP", mode="REQUIRED"),
        F("raw", "INT64"),
        F("staging", "INT64"),
        F("quarantine", "INT64"),
        F("clean", "INT64"),
        F("duplicates_dropped", "INT64"),
    ],
}
CLEAN_SQL = "sql/clean_questions.sql"
COUNTS_SQL = """
SELECT
  (SELECT COUNT(*) FROM raw_lines)         AS raw,
  (SELECT COUNT(*) FROM staging_questions) AS staging,
  (SELECT COUNT(*) FROM quarantine)        AS quarantine,
  (SELECT COUNT(*) FROM clean_questions)   AS clean
"""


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


def build_clean(client: bigquery.Client) -> None:
    """Rebuild clean_questions from staging with SQL (dedupe by id, keep the first line)."""
    run_sql_file(CLEAN_SQL, client)


def table_counts(client: bigquery.Client) -> dict[str, int]:
    """Rows per layer, counted by BigQuery, plus duplicates dropped between staging and clean."""
    counts = run_query(COUNTS_SQL, client)[0]
    counts["duplicates_dropped"] = counts["staging"] - counts["clean"]
    return counts


def run_pipeline(client: bigquery.Client | None = None, path: Path = RAW_FILE) -> dict[str, int]:
    """Full run: parse -> load raw/staging/quarantine -> build clean -> log the run. Returns the counts."""
    client = client or get_client()
    ensure_dataset(client)
    started = datetime.now(timezone.utc)
    load_layers(client, path)
    build_clean(client)
    counts = table_counts(client)
    run = {"run_id": started.strftime("run-%Y%m%dT%H%M%S"), "started_at": started.isoformat(), **counts}
    load_rows(client, "ingest_runs", [run], bigquery.WriteDisposition.WRITE_APPEND)
    return counts


def main() -> None:
    counts = run_pipeline()
    print(f"raw {counts['raw']} -> staging {counts['staging']} + quarantine {counts['quarantine']}"
          f" -> clean {counts['clean']} (duplicates dropped: {counts['duplicates_dropped']})")


if __name__ == "__main__":
    main()
