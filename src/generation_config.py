"""Generation knobs: model, effort, threshold, prices and the budget cap live here, nowhere else."""
import os

from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("ANTHROPIC_MODEL") or "claude-haiku-5-5"  # small model (owner decision)
EFFORT = "low"  # short classify-and-answer task
MAX_TOKENS = 1024
THRESHOLD = 0.70  # provisional; final after the Phase 6 sweep
PRICES = {  # USD per 1M tokens (input, output); thinking tokens are billed as output
    "claude-haiku-5-5": (0.10, 0.50),  # prompts <= 100K tokens
}
if MODEL not in PRICES:  # never run with a model whose cost we cannot compute
    raise SystemExit(f"ANTHROPIC_MODEL={MODEL!r} has no price in src/generation_config.py PRICES. "
                     f"Leave ANTHROPIC_MODEL empty (default claude-haiku-5-5) or add its prices.")
PRICE_IN, PRICE_OUT = PRICES[MODEL]
BUDGET_USD = 1.00  # hard cap per run: stop calling the model once spent passes this
WORKERS = 4  # parallel API calls
