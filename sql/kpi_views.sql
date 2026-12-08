-- KPI views: exactly the KPIs in docs/kpis.md, target and actual side by side.
-- Source: eval_rows (v1 results at threshold 0.70, one row per question x strategy, written by src/evaluate.py).
-- Create or refresh: python -m src.kpis   (runs each statement below; views are free to create in the sandbox)
-- View SQL must name the dataset, because a view has no default dataset when it is queried.

-- 1. Targets, as numbers, from docs/kpis.md. direction: 'min' = actual must be >= target, 'max' = <= target.
CREATE OR REPLACE VIEW zoo_handling_rag.kpi_targets AS
SELECT * FROM UNNEST([
  STRUCT('automatic_handling' AS metric, 0.60 AS target, 'min' AS direction,
         'Share of questions that have an answer in the handbook and were answered automatically' AS definition),
  STRUCT('accuracy', 0.95, 'min', 'Share of automatic answers that are correct'),
  STRUCT('wrong_answers', 0.05, 'max', 'Questions with no answer in the handbook that were answered instead of handed to a person'),
  STRUCT('cost_per_question_usd', 0.01, 'max', 'Cost of the model calls for one question')
]);

-- 2. Actuals per strategy. "Has an answer in the handbook" = expected_route 'answered' (needs_person = false).
CREATE OR REPLACE VIEW zoo_handling_rag.kpi_actuals AS
SELECT
  strategy,
  COUNT(*) AS questions,
  COUNTIF(route = 'answered') AS answered,
  SAFE_DIVIDE(COUNTIF(route = 'answered' AND expected_route = 'answered'), COUNTIF(expected_route = 'answered')) AS automatic_handling,
  SAFE_DIVIDE(COUNTIF(outcome = 'answered_correct'), COUNTIF(route = 'answered')) AS accuracy,
  SAFE_DIVIDE(COUNTIF(route = 'answered' AND expected_route = 'human_review'), COUNTIF(expected_route = 'human_review')) AS wrong_answers,
  1 - SAFE_DIVIDE(COUNTIF(outcome = 'answered_correct'), COUNTIF(route = 'answered')) AS wrong_among_answered,
  SAFE_DIVIDE(SUM(cost_usd), COUNT(DISTINCT id)) AS cost_per_question_usd
FROM zoo_handling_rag.eval_rows
GROUP BY strategy;

-- 3. Target vs actual, one row per strategy x KPI, with pass/fail.
CREATE OR REPLACE VIEW zoo_handling_rag.kpi_summary AS
WITH long AS (
  SELECT strategy, metric, actual
  FROM zoo_handling_rag.kpi_actuals
  UNPIVOT (actual FOR metric IN (automatic_handling, accuracy, wrong_answers, cost_per_question_usd))
)
SELECT
  l.strategy, l.metric, t.definition, t.target, ROUND(l.actual, 4) AS actual,
  IF(t.direction = 'min', l.actual >= t.target, l.actual <= t.target) AS pass
FROM long AS l
JOIN zoo_handling_rag.kpi_targets AS t USING (metric)
ORDER BY l.strategy, l.metric;

-- 4. Daily KPIs for the trend line (day of the question timestamp).
CREATE OR REPLACE VIEW zoo_handling_rag.kpi_daily AS
SELECT
  DATE(q.ts) AS day,
  e.strategy,
  COUNT(*) AS questions,
  COUNTIF(e.route = 'answered') AS answered,
  COUNTIF(e.route = 'human_review') AS human_review,
  COUNTIF(e.route = 'answered' AND e.outcome = 'answered_wrong') AS answered_wrong,
  SAFE_DIVIDE(COUNTIF(e.route = 'answered' AND e.expected_route = 'answered'), COUNTIF(e.expected_route = 'answered')) AS automatic_handling,
  SAFE_DIVIDE(COUNTIF(e.outcome = 'answered_correct'), COUNTIF(e.route = 'answered')) AS accuracy,
  SAFE_DIVIDE(COUNTIF(e.route = 'answered' AND e.expected_route = 'human_review'), COUNTIF(e.expected_route = 'human_review')) AS wrong_answers,
  SAFE_DIVIDE(SUM(e.cost_usd), COUNT(*)) AS cost_per_question_usd
FROM zoo_handling_rag.eval_rows AS e
JOIN zoo_handling_rag.clean_questions AS q USING (id)
GROUP BY day, e.strategy;

-- 5. Alert rule: flag a day when a KPI crosses its threshold (thresholds = KPI targets, owner default),
--    only on days with at least 5 rows behind the metric, so a single question cannot raise an alert.
CREATE OR REPLACE VIEW zoo_handling_rag.kpi_alerts AS
WITH long AS (
  SELECT day, strategy, questions, answered, metric, actual
  FROM zoo_handling_rag.kpi_daily
  UNPIVOT (actual FOR metric IN (automatic_handling, accuracy, wrong_answers, cost_per_question_usd))
)
SELECT l.day, l.strategy, l.metric, ROUND(l.actual, 4) AS actual, t.target AS threshold, t.direction,
       IF(l.metric = 'accuracy', l.answered, l.questions) AS n
FROM long AS l
JOIN zoo_handling_rag.kpi_targets AS t USING (metric)
WHERE IF(l.metric = 'accuracy', l.answered, l.questions) >= 5
  AND IF(t.direction = 'min', l.actual < t.target, l.actual > t.target)
ORDER BY l.day, l.strategy, l.metric;
