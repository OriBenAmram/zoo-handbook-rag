"""Phase 0 smoke test: ensure the dataset exists and run one query from Python.

Run: python -m src.smoke_test
"""
from src.bq import ensure_dataset, get_client, run_query

SMOKE_SQL = "SELECT 1 AS ok, CURRENT_TIMESTAMP() AS ts, @@project_id AS project_id"


def main() -> None:
    client = get_client()
    ds = ensure_dataset(client)
    print(f"dataset: {ds.full_dataset_id} ({ds.friendly_name}, {ds.location})")
    print(f"sql:     {SMOKE_SQL}")
    for row in run_query(SMOKE_SQL, client):
        print(f"row:     {row}")


if __name__ == "__main__":
    main()
