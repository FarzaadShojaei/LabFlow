-- Gold: dimensions. Clean, conformed entity tables the facts and Power BI model
-- join against. Reference dimensions pass through as-is; dim_sample excludes any
-- sample the contract layer quarantined (missing / future intake timestamp), via
-- an anti-join on the quarantine table rather than a hand-written filter.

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
WHERE _row_num NOT IN (SELECT source_row FROM quarantine WHERE table_name = 'samples');
