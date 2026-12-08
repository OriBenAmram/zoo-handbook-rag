"""Generation knobs: model, effort, threshold, prices and the budget cap live here, nowhere else."""
import os

from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("ANTHROPIC_MODEL") or "claude-haiku-5-5"  # small model (owner decision)
EFFORT = "low"  # short classify-and-answer task
MAX_TOKENS = 1024
THRESHOLD = 0.70  # provisional; final after the Phase 6 sweep
PRICE_IN = 0.10  # USD per 1M input tokens  (Haiku 5.5, prompts <= 100K tokens)
PRICE_OUT = 0.50  # USD per 1M output tokens (thinking tokens are billed as output)
BUDGET_USD = 1.00  # hard cap per run: stop calling the model once spent passes this
WORKERS = 4  # parallel API calls
