"""Phase 6 knobs: judge model, budget caps, sweep range, KPI targets (numbers from docs/kpis.md)."""
JUDGE_MODEL = "claude-haiku-5-5"  # owner decision; must have a price in generation_config.PRICES
JUDGE_BUDGET_USD = 0.35
GROUNDING_BUDGET_USD = 0.10  # judge + grounding = 0.45 < phase cap 0.50
JUDGE_WORKERS = 4
THRESHOLDS = [round(0.50 + 0.05 * i, 2) for i in range(9)]  # 0.50 .. 0.90

TARGET_AUTO = 0.60  # automatic handling >= 60%
TARGET_ACCURACY = 0.95  # accuracy >= 95%  (= wrong among answered <= 5%)
TARGET_WRONG = 0.05  # no-answer questions answered <= 5%  (kpis.md wording)
