-- Silver: methods. Cast the numeric spec window and LOQ to real numbers.
-- This is the authoritative reference for units and acceptance limits, so it
-- must be strongly typed before anything joins to it.
CREATE OR REPLACE TABLE silver_methods AS
SELECT
    trim(method_code)              AS method_code,
    nullif(trim(analyte), '')      AS analyte,
    lower(trim(matrix))            AS matrix,
    norm_unit(unit)                AS unit,
    try_cast(spec_min AS DOUBLE)   AS spec_min,
    try_cast(spec_max AS DOUBLE)   AS spec_max,
    try_cast(loq AS DOUBLE)        AS loq
FROM bronze_methods;
