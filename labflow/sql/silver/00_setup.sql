-- Silver setup: helper macros shared by every silver transform.

-- Parse the two timestamp formats the raw feed mixes (ISO and European
-- d/m/Y). Returns NULL for empty or unparseable tokens, which the per-table
-- transforms turn into an explicit quality flag rather than a silent drop.
CREATE OR REPLACE MACRO parse_ts(s) AS
    COALESCE(
        try_strptime(s, '%Y-%m-%d %H:%M:%S'),
        try_strptime(s, '%d/%m/%Y %H:%M')
    );

-- Canonicalise a unit string: strip all whitespace, then map case-insensitively
-- to the one true spelling. 'MG/L', ' mg / l ' and 'mg/L' all collapse to 'mg/L'.
CREATE OR REPLACE MACRO norm_unit(u) AS
    CASE regexp_replace(lower(trim(u)), '\s+', '', 'g')
        WHEN 'mg/l'      THEN 'mg/L'
        WHEN 'mg/kg'     THEN 'mg/kg'
        WHEN 'cfu/100ml' THEN 'CFU/100mL'
        WHEN 'cfu/25g'   THEN 'CFU/25g'
        WHEN 'ph'        THEN 'pH'
        WHEN 'ntu'       THEN 'NTU'
        WHEN 'us/cm'     THEN 'uS/cm'
        WHEN 'ug/l'      THEN 'ug/L'
        WHEN 'ug/kg'     THEN 'ug/kg'
        WHEN '%'         THEN '%'
        ELSE NULL  -- unrecognised spelling: flagged downstream
    END;
