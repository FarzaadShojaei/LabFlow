-- Silver: tests. Type both timestamps and compute turnaround. Rows are kept
-- as-is (including impossible orderings and missing method codes); the contract
-- layer decides what to quarantine.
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
    _row_num,
    _source_file
FROM bronze_tests;
