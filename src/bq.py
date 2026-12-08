"""Shared BigQuery helpers. Auth comes from ADC (gcloud auth application-default login)."""
from google.cloud import bigquery

from src.config import DATASET_FRIENDLY_NAME, get_settings


def get_client() -> bigquery.Client:
    """BigQuery client bound to our project; finds credentials via ADC automatically."""
    s = get_settings()
    return bigquery.Client(project=s.project_id, location=s.location)


def ensure_dataset(client: bigquery.Client | None = None) -> bigquery.Dataset:
    """Create the project dataset if missing. Safe to run any number of times."""
    client = client or get_client()
    s = get_settings()
    ds = bigquery.Dataset(f"{s.project_id}.{s.dataset}")
    ds.location = s.location
    ds.friendly_name = DATASET_FRIENDLY_NAME
    ds.description = "Zoo handbook RAG portfolio project"
    return client.create_dataset(ds, exists_ok=True)


def run_query(sql: str, client: bigquery.Client | None = None) -> list[dict]:
    """Run standard SQL and return the rows as a list of dicts.

    The default dataset is ours, so SQL can say `staging_questions` instead of the full path.
    """
    client = client or get_client()
    s = get_settings()
    config = bigquery.QueryJobConfig(default_dataset=f"{s.project_id}.{s.dataset}")
    return [dict(row) for row in client.query(sql, job_config=config).result()]


def run_sql_file(path: str, client: bigquery.Client | None = None) -> list[dict]:
    """Run a .sql file from the repo (e.g. sql/clean_questions.sql)."""
    with open(path, encoding="utf-8") as f:
        return run_query(f.read(), client)
