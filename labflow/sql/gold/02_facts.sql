-- Gold: facts.
--
-- fct_test  — one row per valid analytical run. Keeps only tests the contract
--             layer did NOT quarantine (method present & real, both timestamps,
--             sane ordering, real parent sample) whose parent also survived into
--             dim_sample. Derives whether the instrument was within its
--             calibration window at the time of the test.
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
WHERE t._row_num NOT IN (SELECT source_row FROM quarantine WHERE table_name = 'tests');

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
WHERE r._row_num NOT IN (SELECT source_row FROM quarantine WHERE table_name = 'results');
