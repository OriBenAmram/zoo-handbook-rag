-- Build the clean table from staging: one row per question id.
-- Duplicates (same id sent twice) keep the first line in the file and drop the rest.
-- CREATE OR REPLACE makes it idempotent: a rerun rebuilds the table, never appends.
-- Runs with default dataset = zoo_handling_rag (set by src/ingest.py, or bq --dataset_id).
CREATE OR REPLACE TABLE clean_questions
OPTIONS (description = "One row per staff question; deduplicated from staging_questions") AS
SELECT
  id,
  ts,
  channel,
  text
FROM staging_questions
WHERE TRUE  -- BigQuery requires a WHERE, GROUP BY or HAVING clause next to QUALIFY
QUALIFY ROW_NUMBER() OVER (PARTITION BY id ORDER BY line_no) = 1;
