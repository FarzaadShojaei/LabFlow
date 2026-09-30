-- Silver: clients. Trim text, standardise blanks to NULL. Reference data is
-- clean by construction, so this is mostly cosmetic typing.
CREATE OR REPLACE TABLE silver_clients AS
SELECT
    trim(client_id)                    AS client_id,
    nullif(trim(name), '')             AS name,
    nullif(trim(industry), '')         AS industry,
    nullif(trim(country), '')          AS country,
    _row_num,
    _source_file
FROM bronze_clients;
