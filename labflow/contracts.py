"""Data-quality contracts (Pandera schemas) — the single source of truth for
what a valid laboratory record is.

There are two kinds of contract:

* **silver-output (structural)** — asserts each silver table has the columns and
  types it is supposed to have. If a silver SQL transform drifts, this fails
  loudly. Nulls are allowed here: silver keeps dirty rows on purpose.

* **gold-input (business rules)** — the strict rules a row must satisfy to be fit
  for analytics: no missing required fields, no impossible values, valid foreign
  keys, sane timestamps. Validating silver rows against these contracts is what
  produces the quarantine: rows that fail are quarantined, rows that pass flow
  into gold.

Keeping every rule here (and nowhere else) means silver just types and repairs,
gold just aggregates, and the definition of "valid" lives in exactly one place.
"""
from __future__ import annotations

import pandera.pandas as pa
from pandera import Check

# --- canonical value sets --------------------------------------------------
ALLOWED_MATRICES = {"water", "food", "soil", "pharmaceutical"}
ALLOWED_UNITS = {
    "mg/L", "mg/kg", "CFU/100mL", "CFU/25g", "pH",
    "NTU", "uS/cm", "ug/L", "ug/kg", "%",
}


# ---------------------------------------------------------------------------
# Named check helpers. Each returns a boolean Series (True = row OK).
#
# IMPORTANT: on a nullable=True column, Pandera drops NULLs *before* running
# column checks, so a "not null" rule must be a DATAFRAME-level check (which sees
# every row). The NaN-aware column checks below deliberately let NULLs pass, so
# the dedicated df-level "*_present" rule owns the null failure and no defect is
# counted twice.
# ---------------------------------------------------------------------------
def _present_df(col: str, name: str) -> Check:
    return Check(lambda d: d[col].notna(), name=name)


def _non_negative(name: str) -> Check:
    return Check(lambda s: s.isna() | (s >= 0), name=name, element_wise=False)


def _isin(values: set, name: str) -> Check:
    return Check(lambda s: s.isna() | s.isin(values), name=name, element_wise=False)


def _not_in(values: frozenset, name: str) -> Check:
    return Check(lambda s: ~s.isin(values), name=name, element_wise=False)


def _not_future(name: str) -> Check:
    # import here so the module stays import-light and the "now" is per-run
    import pandas as pd
    return Check(lambda s: s.isna() | (s <= pd.Timestamp.now()), name=name, element_wise=False)


# ===========================================================================
# Silver-output (structural) contracts
# ===========================================================================
def silver_schemas() -> dict[str, pa.DataFrameSchema]:
    """Structural contracts: columns + types. Nulls permitted (silver is dirty)."""
    str_col = pa.Column(str, nullable=True)
    ts_col = pa.Column("datetime64[ns]", nullable=True)
    num_col = pa.Column(float, nullable=True)

    return {
        "samples": pa.DataFrameSchema({
            "sample_id": pa.Column(str), "client_id": str_col, "matrix": str_col,
            "sample_type": str_col, "received_at": ts_col, "status": str_col,
        }, strict=False, coerce=True),
        "tests": pa.DataFrameSchema({
            "test_id": pa.Column(str), "sample_id": str_col, "method_code": str_col,
            "instrument_id": str_col, "technician_id": str_col,
            "started_at": ts_col, "completed_at": ts_col, "turnaround_hours": num_col,
        }, strict=False, coerce=True),
        "results": pa.DataFrameSchema({
            "result_id": pa.Column(str), "test_id": str_col, "value": num_col,
            "unit": str_col, "entered_at": ts_col,
        }, strict=False, coerce=True),
    }


# ===========================================================================
# Gold-input (business-rule) contracts — failures become quarantine
# ===========================================================================
def gold_input_schemas(valid_sample_ids: set,
                       valid_test_ids: set,
                       valid_method_codes: set,
                       quarantined_sample_ids: frozenset = frozenset(),
                       quarantined_test_ids: frozenset = frozenset(),
                       ) -> dict[str, pa.DataFrameSchema]:
    """Strict contracts. Validating silver rows against these yields the
    quarantine (failing rows) and the clean set (passing rows).

    `quarantined_*_ids` carry the cascade: a test whose parent sample was
    quarantined, or a result whose parent test was quarantined, cannot reach gold
    either (its parent dimension/fact row is gone). Making that an explicit rule
    means such rows are *recorded* in quarantine with a reason instead of
    silently vanishing at a gold join. quality.py fills these sets stage by stage
    (samples -> tests -> results) so the cascade is transitive."""
    return {
        "samples": pa.DataFrameSchema(
            {
                "received_at": pa.Column("datetime64[ns]", nullable=True,
                                         checks=_not_future("received_at_not_future")),
                "matrix": pa.Column(str, nullable=True,
                                    checks=_isin(ALLOWED_MATRICES, "matrix_valid")),
            },
            checks=[_present_df("received_at", "received_at_present")],
            strict=False, coerce=True,
        ),
        "tests": pa.DataFrameSchema(
            {
                "method_code": pa.Column(str, nullable=True,
                                         checks=_isin(valid_method_codes, "method_code_exists")),
                "sample_id": pa.Column(str, nullable=True, checks=[
                    _isin(valid_sample_ids, "sample_id_exists"),
                    _not_in(quarantined_sample_ids, "parent_sample_valid"),
                ]),
            },
            checks=[
                _present_df("method_code", "method_code_present"),
                _present_df("started_at", "started_at_present"),
                _present_df("completed_at", "completed_at_present"),
                # only flag when both timestamps present and out of order
                Check(lambda d: d["started_at"].isna() | d["completed_at"].isna()
                      | (d["completed_at"] >= d["started_at"]),
                      name="completed_after_started"),
            ],
            strict=False, coerce=True,
        ),
        "results": pa.DataFrameSchema(
            {
                "value": pa.Column(float, nullable=True,
                                   checks=_non_negative("value_non_negative")),
                "unit": pa.Column(str, nullable=True,
                                  checks=_isin(ALLOWED_UNITS, "unit_valid")),
                "test_id": pa.Column(str, nullable=True, checks=[
                    _isin(valid_test_ids, "test_id_exists"),
                    _not_in(quarantined_test_ids, "parent_test_valid"),
                ]),
            },
            checks=[
                _present_df("value", "value_present"),
                # silver's norm_unit() returns NULL for a spelling it cannot
                # resolve; unit_valid lets NULLs through, so this rule owns them.
                _present_df("unit", "unit_present"),
                # keep-first semantics: only the 2nd+ copy of a result_id fails
                Check(lambda d: ~d["result_id"].duplicated(keep="first"),
                      name="result_id_unique"),
            ],
            strict=False, coerce=True,
        ),
    }


# Which tables carry gold-input contracts (and therefore feed quarantine).
QUARANTINED_TABLES = ["samples", "tests", "results"]

# Rules implemented as DataFrame-level checks (they see every row, including
# NULLs). Their Pandera failure_case is not a single meaningful value, so the
# quarantine stores a human description for these instead of a raw cell value.
DF_LEVEL_RULES = {
    "value_present", "method_code_present", "started_at_present",
    "completed_at_present", "completed_after_started", "result_id_unique",
    "unit_present",
}

# Human-readable one-liners for the scorecard / README.
RULE_DESCRIPTIONS = {
    "received_at_present": "sample has a received-at timestamp",
    "received_at_not_future": "received-at is not in the future",
    "matrix_valid": "matrix is a recognised category",
    "method_code_present": "test records which method was run",
    "method_code_exists": "method_code refers to a real method",
    "started_at_present": "test has a start timestamp",
    "completed_at_present": "test has a completion timestamp",
    "completed_after_started": "completion is not before start",
    "sample_id_exists": "test refers to a real sample",
    "value_present": "result has a measured value",
    "value_non_negative": "measured value is not negative",
    "unit_present": "unit was recognised (unknown spellings normalise to NULL)",
    "unit_valid": "unit is a recognised unit",
    "parent_sample_valid": "test's parent sample was not quarantined",
    "parent_test_valid": "result's parent test was not quarantined",
    "result_id_unique": "result_id is not a duplicate",
    "test_id_exists": "result refers to a real test",
}
