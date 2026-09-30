-- Silver: instruments. Parse the calibration timestamp and derive when the
-- calibration expires (last_calibrated_at + validity window). The derived
-- expiry is what Phase 2 will use to flag tests run on out-of-calibration kit.
CREATE OR REPLACE TABLE silver_instruments AS
SELECT
    trim(instrument_id)                       AS instrument_id,
    nullif(trim(name), '')                    AS name,
    nullif(trim(type), '')                    AS type,
    parse_ts(last_calibrated_at)              AS last_calibrated_at,
    try_cast(calibration_valid_days AS INTEGER) AS calibration_valid_days,
    parse_ts(last_calibrated_at)
        + (try_cast(calibration_valid_days AS INTEGER) * INTERVAL 1 DAY)
                                              AS calibration_expires_at
FROM bronze_instruments;
