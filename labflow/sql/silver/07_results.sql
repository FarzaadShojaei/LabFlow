-- Silver: results. The richest transform. Type the measured value, canonicalise
-- the unit, and flag every injected defect without dropping rows:
--   * value missing / unparseable
--   * negative concentration (physically impossible)
--   * unrecognised unit spelling
--   * duplicate result_id (2nd+ occurrence)
--   * orphan test_id (points to a test that doesn't exist)
CREATE OR REPLACE TABLE silver_results AS
WITH typed AS (
    SELECT
        trim(result_id)                               AS result_id,
        trim(test_id)                                 AS test_id,
        try_cast(nullif(trim(value), '') AS DOUBLE)   AS value,
        norm_unit(unit)                               AS unit,
        unit                                          AS unit_raw,  -- untrimmed source spelling
        parse_ts(entered_at)                          AS entered_at,
        _row_num,
        _source_file,
        -- 2nd+ appearance of a result_id, ordered by original row number
        row_number() OVER (PARTITION BY trim(result_id) ORDER BY _row_num) AS _occurrence
    FROM bronze_results
)
SELECT
    t.result_id,
    t.test_id,
    t.value,
    t.unit,
    t.entered_at,
    -- --- quality flags -------------------------------------------------
    (t.value IS NULL)                                          AS dq_value_missing,
    (t.value < 0)                                              AS dq_value_negative,
    (t.unit IS NULL)                                           AS dq_unit_unrecognised,
    (t.unit IS NOT NULL AND t.unit_raw <> t.unit)              AS dq_unit_noncanonical,
    (t._occurrence > 1)                                        AS dq_duplicate_result_id,
    (st.test_id IS NULL)                                       AS dq_orphan_test_id,
    t.unit_raw,
    t._row_num,
    t._source_file
FROM typed t
LEFT JOIN silver_tests st ON t.test_id = st.test_id;
