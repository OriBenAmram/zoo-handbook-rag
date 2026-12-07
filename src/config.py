"""One place for configuration, read from .env (or real environment variables)."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

DEFAULT_PROJECT_ID = "support-triage-pipeline"
DEFAULT_DATASET = "zoo_handling_rag"
DEFAULT_LOCATION = "US"
DATASET_FRIENDLY_NAME = "Zoo Handling RAG"


@dataclass(frozen=True)
class Settings:
    project_id: str
    dataset: str
    location: str


def get_settings() -> Settings:
    """Load .env and return settings; empty or missing values fall back to defaults."""
    load_dotenv()
    return Settings(
        project_id=os.getenv("GCP_PROJECT_ID") or DEFAULT_PROJECT_ID,
        dataset=os.getenv("BQ_DATASET") or DEFAULT_DATASET,
        location=os.getenv("BQ_LOCATION") or DEFAULT_LOCATION,
    )
