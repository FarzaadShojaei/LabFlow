-- Silver: technicians. Clean reference data.
CREATE OR REPLACE TABLE silver_technicians AS
SELECT
    trim(technician_id)         AS technician_id,
    nullif(trim(name), '')      AS name,
    lower(trim(shift))          AS shift
FROM bronze_technicians;
