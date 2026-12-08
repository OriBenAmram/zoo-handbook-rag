-- Acceptance checks from docs/kpis.md (pass or fail, not success metrics). Each query returns one row.
-- Run as tests: pytest -m acceptance

-- A1. "The answer contains the zoo-specific fact when one exists": every automatic answer to a question
--     that has a handbook answer contains the expected fact (judge verdict, or key-fact match if not judged).
SELECT
  COUNTIF(route = 'answered' AND expected_route = 'answered') AS answered_with_fact_expected,
  COUNTIF(route = 'answered' AND expected_route = 'answered'
          AND NOT COALESCE(judge_fact_correct, key_fact_match)) AS missing_fact,
  COUNTIF(route = 'answered' AND expected_route = 'answered'
          AND NOT COALESCE(judge_fact_correct, key_fact_match)) = 0 AS pass
FROM zoo_handling_rag.eval_rows;

-- A2. "A rerun does not create duplicate rows in the clean table" (plus the result tables, per strategy).
SELECT
  (SELECT COUNT(*) - COUNT(DISTINCT id) FROM zoo_handling_rag.clean_questions) AS clean_duplicates,
  (SELECT COUNT(*) - COUNT(DISTINCT CONCAT(id, '|', strategy)) FROM zoo_handling_rag.answered)
    + (SELECT COUNT(*) - COUNT(DISTINCT CONCAT(id, '|', strategy)) FROM zoo_handling_rag.human_review) AS result_duplicates,
  (SELECT COUNT(*) - COUNT(DISTINCT id) FROM zoo_handling_rag.clean_questions) = 0
    AND (SELECT COUNT(*) - COUNT(DISTINCT CONCAT(id, '|', strategy)) FROM zoo_handling_rag.answered) = 0
    AND (SELECT COUNT(*) - COUNT(DISTINCT CONCAT(id, '|', strategy)) FROM zoo_handling_rag.human_review) = 0 AS pass;
