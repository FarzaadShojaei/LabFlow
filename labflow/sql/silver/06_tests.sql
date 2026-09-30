-- Silver: tests. Type both timestamps, compute turnaround, and flag the two
-- defects injected here: a missing method_code and a completed_at that precedes
-- started_at (a physically impossible ordering).
CREATE OR REPLACE TABLE silver_tests AS
SELECT
    trim(test_id)                   AS test_id,
    trim(sample_id)                 AS sample_id,
    nullif(trim(method_code), '')   AS method_code,
    trim(instrument_id)             AS instrument_id,
    trim(technician_id)             AS technician_id,
    parse_ts(started_at)            AS started_at,
    parse_ts(completed_at)          AS completed_at,
    date_diff('minute', parse_ts(started_at), parse_ts(completed_at)) / 60.0
                                    AS turnaround_hours,
    -- --- quality flags -------------------------------------------------
    (nullif(trim(method_code), '') IS NULL)                          AS dq_method_code_missing,
    (parse_ts(started_at) IS NULL OR parse_ts(completed_at) IS NULL) AS dq_timestamp_missing,
    (parse_ts(completed_at) < parse_ts(started_at))                  AS dq_completed_before_started,
    _row_num,
    _source_file
FROM bronze_tests;
