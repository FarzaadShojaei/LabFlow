"""Phase 1 tests: the silver + gold warehouse.

Builds the warehouse once, then asserts the two properties that matter:
  * gold facts are clean (no nulls / negatives / orphans / duplicates leaked),
  * silver quality flags line up with the injected ground truth.

Run: python -m pytest -q
"""
import json

import duckdb
import pytest

from labflow import config as C
from labflow import bronze, generate, warehouse


@pytest.fixture(scope="module")
def con():
    # full pipeline: generate -> bronze -> warehouse
    C.ensure_dirs()
    tables = generate.build()
    generate.dirtify(tables)
    for name in C.TABLES:
        generate.stringify_datetimes(name, tables[name]).to_csv(
            C.RAW_DIR / f"{name}.csv", index=False
        )
    for name in C.TABLES:
        bronze.land_table(name)
    warehouse.build()

    connection = duckdb.connect(str(C.WAREHOUSE))
    yield connection
    connection.close()


def test_gold_tables_exist(con):
    existing = {r[0] for r in con.sql("SHOW TABLES").fetchall()}
    for t in warehouse.GOLD_TABLES:
        assert t in existing, f"missing gold table {t}"


def test_fct_result_is_clean(con):
    assert con.sql("SELECT count(*) FROM fct_result WHERE value IS NULL").fetchone()[0] == 0
    assert con.sql("SELECT count(*) FROM fct_result WHERE value < 0").fetchone()[0] == 0
    dup = con.sql("SELECT count(*) - count(DISTINCT result_id) FROM fct_result").fetchone()[0]
    assert dup == 0, "duplicate result_ids leaked into gold"
    orphans = con.sql(
        "SELECT count(*) FROM fct_result r LEFT JOIN fct_test t USING(test_id) "
        "WHERE t.test_id IS NULL"
    ).fetchone()[0]
    assert orphans == 0, "orphan results leaked into gold"


def test_fct_test_is_clean(con):
    # every gold test has a method, valid ordering, and a parent sample
    bad = con.sql(
        "SELECT count(*) FROM fct_test WHERE method_code IS NULL "
        "OR completed_at < started_at OR turnaround_hours < 0"
    ).fetchone()[0]
    assert bad == 0
    orphan_samples = con.sql(
        "SELECT count(*) FROM fct_test t LEFT JOIN dim_sample s USING(sample_id) "
        "WHERE s.sample_id IS NULL"
    ).fetchone()[0]
    assert orphan_samples == 0


def test_no_future_samples_in_gold(con):
    n = con.sql("SELECT count(*) FROM dim_sample WHERE received_at > current_timestamp").fetchone()[0]
    assert n == 0


def test_dq_flags_match_ground_truth(con):
    gt = json.loads((C.RAW_DIR / "_generation_report.json").read_text())["injected_issues"]
    dq = {r[0]: r[1] for r in con.sql("SELECT issue, n_flagged FROM kpi_dq_summary").fetchall()}
    # exact matches: these injections map 1:1 to a flag
    assert dq["method_code_missing"] == gt["null_test_method_code"]
    assert dq["duplicate_result_id"] == gt["duplicate_result_id"]
    assert dq["completed_before_started"] == gt["completed_before_started"]
    assert dq["received_at_future"] == gt["future_received_at"]
    assert dq["orphan_test_id"] == gt["orphan_result_test_id"]
    assert dq["matrix_noncanonical"] == gt["inconsistent_matrix"]
    # value_missing >= injected nulls (duplication can copy null rows)
    assert dq["value_missing"] >= gt["null_result_value"]


def test_units_are_canonical_in_gold(con):
    allowed = {"mg/L", "mg/kg", "CFU/100mL", "CFU/25g", "pH", "NTU", "uS/cm", "ug/L", "ug/kg", "%"}
    units = {r[0] for r in con.sql("SELECT DISTINCT unit FROM fct_result").fetchall()}
    assert units <= allowed, f"non-canonical units in gold: {units - allowed}"
