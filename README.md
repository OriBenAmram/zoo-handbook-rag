# Zoo Handbook RAG

Staff questions → clean → BigQuery → RAG over an invented zoo staff handbook → LLM answer with citations → validation (unsure goes to a person) → KPIs.

The full story, results and how to run everything come in Phase 9. Until then see [CLAUDE.md](CLAUDE.md) for the roadmap and [docs/](docs/) for the problem, KPIs and domain.

## Reproducibility
- **Model outputs are not fully deterministic.** The same prompt sent twice to the model can return a slightly different answer or confidence, so a fresh rerun may move the numbers a little.
- Every model reply is stored in a local cache (`data/runs/results.jsonl`, keyed by question, strategy, prompt hash and model). A rerun reuses it and makes no new API calls, so the reported numbers stay stable and are never paid for twice.
- Each result row in BigQuery (`answered`, `human_review`) carries the `model` that produced it and the `run_id` of the run that paid for it. `generation_runs` keeps one row per run with tokens, cost and status.
- Model: `claude-haiku-5-5` (set in `src/generation_config.py`; `ANTHROPIC_MODEL` in `.env` overrides it, and a model without a known price is refused). Each run stops calling the model once its spend passes $1.

## Limitations (evaluation)
- **Tuning and reporting data.** The threshold is chosen on one half of the questions (split by a hash of the id) and reported on the other half, so the reported number is not the one we tuned on. Both halves come from the same synthetic generator, though, and each half has only about 200 questions, so the test half is not a truly independent sample. The 0.70 tables in `docs/results.md` use all 402 questions and are descriptive, not a held-out result.
- **The judge is the same model family as the generator** (Claude Haiku 5.5 judging Claude Haiku 5.5). It agrees with a plain key-fact string match on 95% of judged rows and is stricter where it disagrees. It is still not a human; the 30-row golden set in `docs/golden_set.csv` is waiting for hand labels.
- **Two variables change between the chunking strategies** (search-unit size and what the model reads), so the comparison is between two pipelines, not a controlled test of "returning the parent".
- **Synthetic data:** invented zoo, invented questions, one month (November 2026), one answer key written by the same person who wrote the handbook. That key had a bug (bear hours in winter), which the judge exposed and which was fixed.
