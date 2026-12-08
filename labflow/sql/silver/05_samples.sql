-- Silver: samples. Type the timestamp and normalise the matrix categorical.
-- Silver's job is to TYPE and REPAIR (casing, whitespace, formats); it keeps
-- every row. Deciding which rows are fit for analytics is the contract layer's
-- job (labflow/contracts.py -> quarantine), not silver's.
CREATE OR REPLACE TABLE silver_samples AS
SELECT
    trim(sample_id)                 AS sample_id,
    trim(client_id)                 AS client_id,
    lower(trim(matrix))             AS matrix,       -- 'WATER', ' Water ' -> 'water'
    nullif(trim(sample_type), '')   AS sample_type,
    parse_ts(received_at)           AS received_at,  -- NULL if empty/unparseable
    lower(trim(status))             AS status,
    _row_num,
    _source_file
FROM bronze_samples;
