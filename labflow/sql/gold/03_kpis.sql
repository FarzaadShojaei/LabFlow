-- Gold: KPI tables. Pre-aggregated, Power BI-ready laboratory metrics. Each is a
-- reusable data model for a dashboard tile (Phase 3).

-- Turnaround time by matrix: how long, in hours, from test start to completion.
CREATE OR REPLACE TABLE kpi_turnaround_by_matrix AS
SELECT
    s.matrix,
    count(*)                                        AS n_tests,
    round(avg(ft.turnaround_hours), 1)              AS avg_turnaround_hours,
    round(quantile_cont(ft.turnaround_hours, 0.5), 1) AS median_turnaround_hours,
    round(quantile_cont(ft.turnaround_hours, 0.9), 1) AS p90_turnaround_hours
FROM fct_test ft
JOIN dim_sample s ON ft.sample_id = s.sample_id
GROUP BY s.matrix
ORDER BY s.matrix;

-- Out-of-spec rate by analyte: the core quality-of-product metric.
CREATE OR REPLACE TABLE kpi_out_of_spec_by_analyte AS
SELECT
    analyte,
    matrix,
    count(*)                                             AS n_results,
    sum(CASE WHEN out_of_spec THEN 1 ELSE 0 END)         AS n_out_of_spec,
    round(100.0 * sum(CASE WHEN out_of_spec THEN 1 ELSE 0 END) / count(*), 1)
                                                         AS out_of_spec_pct
FROM fct_result
GROUP BY analyte, matrix
ORDER BY out_of_spec_pct DESC;

-- Sample intake volume by month: throughput trend.
CREATE OR REPLACE TABLE kpi_sample_volume_monthly AS
SELECT
    date_trunc('month', received_at)::DATE AS month,
    matrix,
    count(*)                               AS n_samples
FROM dim_sample
GROUP BY 1, 2
ORDER BY 1, 2;

-- Instrument utilisation: workload per instrument, and how much of it ran on an
-- expired calibration (a compliance red flag).
CREATE OR REPLACE TABLE kpi_instrument_utilization AS
SELECT
    i.instrument_id,
    i.name,
    i.type,
    count(*)                                                          AS n_tests,
    sum(CASE WHEN ft.calibration_valid_at_test THEN 0 ELSE 1 END)     AS n_tests_expired_calibration,
    round(100.0 * sum(CASE WHEN ft.calibration_valid_at_test THEN 0 ELSE 1 END) / count(*), 1)
                                                                     AS expired_calibration_pct
FROM fct_test ft
JOIN dim_instrument i ON ft.instrument_id = i.instrument_id
GROUP BY i.instrument_id, i.name, i.type
ORDER BY n_tests DESC;

-- Data-quality summary: rows flagged per defect category across silver. A
-- Phase-1 preview of the full Phase-2 data-quality scorecard.
CREATE OR REPLACE TABLE kpi_dq_summary AS
SELECT 'samples' AS table_name, 'received_at_missing'      AS issue, sum(dq_received_at_missing::INT)      AS n_flagged, count(*) AS n_rows FROM silver_samples
UNION ALL SELECT 'samples', 'received_at_unparseable',  sum(dq_received_at_unparseable::INT),  count(*) FROM silver_samples
UNION ALL SELECT 'samples', 'received_at_future',       sum(dq_received_at_future::INT),       count(*) FROM silver_samples
UNION ALL SELECT 'samples', 'matrix_noncanonical',      sum(dq_matrix_noncanonical::INT),      count(*) FROM silver_samples
UNION ALL SELECT 'tests',   'method_code_missing',      sum(dq_method_code_missing::INT),      count(*) FROM silver_tests
UNION ALL SELECT 'tests',   'timestamp_missing',        sum(dq_timestamp_missing::INT),        count(*) FROM silver_tests
UNION ALL SELECT 'tests',   'completed_before_started', sum(dq_completed_before_started::INT), count(*) FROM silver_tests
UNION ALL SELECT 'results', 'value_missing',            sum(dq_value_missing::INT),            count(*) FROM silver_results
UNION ALL SELECT 'results', 'value_negative',           sum(dq_value_negative::INT),           count(*) FROM silver_results
UNION ALL SELECT 'results', 'unit_unrecognised',        sum(dq_unit_unrecognised::INT),        count(*) FROM silver_results
UNION ALL SELECT 'results', 'unit_noncanonical',        sum(dq_unit_noncanonical::INT),        count(*) FROM silver_results
UNION ALL SELECT 'results', 'duplicate_result_id',      sum(dq_duplicate_result_id::INT),      count(*) FROM silver_results
UNION ALL SELECT 'results', 'orphan_test_id',           sum(dq_orphan_test_id::INT),           count(*) FROM silver_results
ORDER BY table_name, issue;
