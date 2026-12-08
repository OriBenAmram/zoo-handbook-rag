-- Sanity checks after ingest. Run in the BigQuery console or with:
--   bq query --use_legacy_sql=false --dataset_id=support-triage-pipeline:zoo_handling_rag "<one query>"

-- 1. Rows per layer, and duplicates dropped between staging and clean.
SELECT
  (SELECT COUNT(*) FROM raw_lines)         AS raw,
  (SELECT COUNT(*) FROM staging_questions) AS staging,
  (SELECT COUNT(*) FROM quarantine)        AS quarantine,
  (SELECT COUNT(*) FROM clean_questions)   AS clean,
  (SELECT COUNT(*) FROM staging_questions) - (SELECT COUNT(*) FROM clean_questions) AS duplicates_dropped;

-- 2. Duplicate ids left in clean: must return zero rows.
SELECT id, COUNT(*) AS n
FROM clean_questions
GROUP BY id
HAVING n > 1;

-- 3. Why rows were quarantined. reasons is an ARRAY; UNNEST turns it into one row per reason.
SELECT reason, COUNT(*) AS n
FROM quarantine, UNNEST(reasons) AS reason
GROUP BY reason
ORDER BY n DESC;

-- 4. Questions per day (the later trend line).
SELECT DATE(ts) AS day, COUNT(*) AS questions
FROM clean_questions
GROUP BY day
ORDER BY day;
