-- Silver: results. Type the measured value and canonicalise the unit. All rows
-- are kept (nulls, negatives, duplicates, orphans included) — the contract layer
-- (labflow/contracts.py) validates them and routes failures to quarantine.
CREATE OR REPLACE TABLE silver_results AS
SELECT
    trim(result_id)                              AS result_id,
    trim(test_id)                                AS test_id,
    try_cast(nullif(trim(value), '') AS DOUBLE)  AS value,       -- NULL if empty/non-numeric
    norm_unit(unit)                              AS unit,        -- 'MG/L', 'mg / L' -> 'mg/L'
    parse_ts(entered_at)                         AS entered_at,
    _row_num,
    _source_file
FROM bronze_results;
