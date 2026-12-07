from src.config import get_settings


def test_settings_defaults(monkeypatch):
    # Empty values (as in .env.example) must fall back to the defaults.
    monkeypatch.setattr("src.config.load_dotenv", lambda: None)
    for var in ("GCP_PROJECT_ID", "BQ_DATASET", "BQ_LOCATION"):
        monkeypatch.setenv(var, "")
    s = get_settings()
    assert s.project_id == "support-triage-pipeline"
    assert s.dataset == "zoo_handling_rag"
    assert s.location == "US"
