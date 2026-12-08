# Zoo Handbook RAG

Staff questions → clean → BigQuery → RAG over an invented zoo staff handbook → LLM answer with citations → validation (unsure goes to a person) → KPIs.

The full story, results and how to run everything come in Phase 9. Until then see [CLAUDE.md](CLAUDE.md) for the roadmap and [docs/](docs/) for the problem, KPIs and domain.

## Reproducibility
- **Model outputs are not fully deterministic.** The same prompt sent twice to the model can return a slightly different answer or confidence, so a fresh rerun may move the numbers a little.
- Every model reply is stored in a local cache (`data/runs/results.jsonl`, keyed by question, strategy, prompt hash and model). A rerun reuses it and makes no new API calls, so the reported numbers stay stable and are never paid for twice.
- Each result row in BigQuery (`answered`, `human_review`) carries the `model` that produced it and the `run_id` of the run that paid for it. `generation_runs` keeps one row per run with tokens, cost and status.
- Model: `claude-haiku-5-5` (set in `src/generation_config.py`; `ANTHROPIC_MODEL` in `.env` overrides it, and a model without a known price is refused). Each run stops calling the model once its spend passes $1.
