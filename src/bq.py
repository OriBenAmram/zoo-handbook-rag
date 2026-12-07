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
    """Run standard SQL and return the rows as a list of dicts."""
    client = client or get_client()
    return [dict(row) for row in client.query(sql).result()]
