-- Gold: dimensions. Clean, conformed entity tables the facts and Power BI model
-- join against. Reference dimensions pass through as-is; dim_sample drops rows
-- whose timestamp is missing, unparseable or in the future, since a sample with
-- no trustworthy intake time cannot anchor a turnaround or a monthly count.
-- (Phase 2 turns these silent drops into an explicit, audited quarantine.)

CREATE OR REPLACE TABLE dim_client AS
SELECT client_id, name, industry, country
FROM silver_clients;

CREATE OR REPLACE TABLE dim_method AS
SELECT method_code, analyte, matrix, unit, spec_min, spec_max, loq
FROM silver_methods;

CREATE OR REPLACE TABLE dim_instrument AS
SELECT instrument_id, name, type,
       last_calibrated_at, calibration_valid_days, calibration_expires_at
FROM silver_instruments;

CREATE OR REPLACE TABLE dim_technician AS
SELECT technician_id, name, shift
FROM silver_technicians;

CREATE OR REPLACE TABLE dim_sample AS
SELECT sample_id, client_id, matrix, sample_type, received_at, status
FROM silver_samples
WHERE NOT dq_received_at_missing
  AND NOT dq_received_at_unparseable
  AND NOT dq_received_at_future;
