-- Silver: samples. Type the timestamp, normalise the matrix categorical, and
-- ATTACH per-row quality flags instead of dropping anything. Silver's job is
-- to make the data usable and honest about its defects; Phase 2 decides what to
-- quarantine on the basis of these flags.
CREATE OR REPLACE TABLE silver_samples AS
SELECT
    trim(sample_id)                 AS sample_id,
    trim(client_id)                 AS client_id,
    lower(trim(matrix))             AS matrix,       -- 'WATER', ' Water ' -> 'water'
    nullif(trim(sample_type), '')   AS sample_type,
    parse_ts(received_at)           AS received_at,
    lower(trim(status))             AS status,
    -- --- quality flags -------------------------------------------------
    (nullif(trim(received_at), '') IS NULL)                       AS dq_received_at_missing,
    (nullif(trim(received_at), '') IS NOT NULL
        AND parse_ts(received_at) IS NULL)                        AS dq_received_at_unparseable,
    (parse_ts(received_at) > current_timestamp)                   AS dq_received_at_future,
    (matrix <> lower(trim(matrix)))                               AS dq_matrix_noncanonical,
    _row_num,
    _source_file
FROM bronze_samples;
