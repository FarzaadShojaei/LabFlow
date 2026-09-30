-- Gold: facts.
--
-- fct_test  — one row per valid analytical run. Keeps only tests with a method,
--             both timestamps, a sane time ordering, and a parent sample that
--             survived into dim_sample. Derives whether the instrument was
--             within its calibration window at the time of the test.
CREATE OR REPLACE TABLE fct_test AS
SELECT
    t.test_id,
    t.sample_id,
    t.method_code,
    t.instrument_id,
    t.technician_id,
    t.started_at,
    t.completed_at,
    t.turnaround_hours,
    (t.started_at <= i.calibration_expires_at) AS calibration_valid_at_test
FROM silver_tests t
JOIN dim_sample s      ON t.sample_id = s.sample_id
LEFT JOIN dim_instrument i ON t.instrument_id = i.instrument_id
WHERE NOT t.dq_method_code_missing
  AND NOT t.dq_timestamp_missing
  AND NOT t.dq_completed_before_started;

-- fct_result — one row per valid measurement, tied back to its test, sample and
--              method, with the in-spec / out-of-spec verdict. Out-of-spec here
--              is a REAL laboratory finding, not a data error: the data errors
--              were already filtered out above.
CREATE OR REPLACE TABLE fct_result AS
SELECT
    r.result_id,
    r.test_id,
    ft.sample_id,
    ft.method_code,
    r.value,
    r.unit,
    r.entered_at,
    m.analyte,
    m.matrix,
    m.spec_min,
    m.spec_max,
    (r.value BETWEEN m.spec_min AND m.spec_max)       AS in_spec,
    NOT (r.value BETWEEN m.spec_min AND m.spec_max)    AS out_of_spec
FROM silver_results r
JOIN fct_test ft   ON r.test_id = ft.test_id
JOIN dim_method m  ON ft.method_code = m.method_code
WHERE NOT r.dq_value_missing
  AND NOT r.dq_value_negative
  AND NOT r.dq_unit_unrecognised
  AND NOT r.dq_duplicate_result_id
  AND NOT r.dq_orphan_test_id;
