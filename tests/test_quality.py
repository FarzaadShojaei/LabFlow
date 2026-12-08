"""Phase 2 tests: the contract layer (Pandera -> quarantine -> scorecard).

Builds the full pipeline once, then checks that:
  * quarantine counts match the injected ground truth where the mapping is 1:1,
  * repaired defects (unit / matrix casing) are NOT quarantined,
  * the scorecard is internally consistent,
  * the clean set (rows that survive quarantine) satisfies the strict contract.

Run: python -m pytest -q
"""
import json

import duckdb
import pandas as pd
import pytest

from labflow import config as C
from labflow import bronze, contracts, generate, quality, warehouse


@pytest.fixture(scope="module")
def con():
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


@pytest.fixture(scope="module")
def ground_truth():
    return json.loads((C.RAW_DIR / "_generation_report.json").read_text())["injected_issues"]


def _rule_count(con, rule):
    return con.execute(
        "SELECT count(*) FROM quarantine WHERE rule = ?", [rule]
    ).fetchall()[0][0]


def test_quarantine_matches_ground_truth(con, ground_truth):
    # injections that map 1:1 to a contract rule
    assert _rule_count(con, "method_code_present") == ground_truth["null_test_method_code"]
    assert _rule_count(con, "result_id_unique") == ground_truth["duplicate_result_id"]
    assert _rule_count(con, "completed_after_started") == ground_truth["completed_before_started"]
    assert _rule_count(con, "received_at_not_future") == ground_truth["future_received_at"]
    assert _rule_count(con, "test_id_exists") == ground_truth["orphan_result_test_id"]
    # value_present >= injected nulls (duplication can copy null-valued rows)
    assert _rule_count(con, "value_present") >= ground_truth["null_result_value"]


def test_repaired_defects_are_not_quarantined(con):
    # normalisation fixes casing/spelling upstream, so these rules pass for all rows
    assert _rule_count(con, "unit_valid") == 0
    assert _rule_count(con, "matrix_valid") == 0


def test_scorecard_is_consistent(con):
    rows = con.execute(
        "SELECT n_checked, n_passed, n_failed, pass_rate_pct FROM scorecard"
    ).df()
    assert (rows["n_passed"] + rows["n_failed"] == rows["n_checked"]).all()
    assert (rows["pass_rate_pct"] >= 0).all() and (rows["pass_rate_pct"] <= 100).all()
    # row-level rollup exists for every quarantined table
    rollups = con.execute(
        "SELECT count(*) FROM scorecard WHERE rule = '__row_overall__'"
    ).fetchall()[0][0]
    assert rollups == len(contracts.QUARANTINED_TABLES)


def test_clean_set_satisfies_contract(con):
    silver = quality._load_silver(con)
    q = con.execute("SELECT * FROM quarantine").df()
    quality.assert_clean_set_passes(silver, q)  # must not raise


def test_every_quarantine_row_has_a_reason(con):
    nulls = con.execute(
        "SELECT count(*) FROM quarantine WHERE rule IS NULL OR rule = ''"
    ).fetchall()[0][0]
    assert nulls == 0


# --- regression tests for bugs found in the Phase 2 review -----------------

def test_every_silver_row_is_accounted_for(con):
    """Each silver row is either in gold or in quarantine; none vanish silently.
    (Regression: tests/results whose parent was quarantined used to disappear at
    a gold join with no quarantine entry — 169 tests and 497 results.)"""
    for table, gold in [("samples", "dim_sample"), ("tests", "fct_test"),
                        ("results", "fct_result")]:
        n_silver = con.execute(f"SELECT count(*) FROM silver_{table}").fetchall()[0][0]
        n_gold = con.execute(f"SELECT count(*) FROM {gold}").fetchall()[0][0]
        n_quar = con.execute(
            "SELECT count(DISTINCT source_row) FROM quarantine WHERE table_name = ?",
            [table]).fetchall()[0][0]
        assert n_silver == n_gold + n_quar, f"{table}: {n_silver} != {n_gold} + {n_quar}"


def test_cascade_is_recorded_and_transitive(con):
    # a quarantined sample -> its tests carry parent_sample_valid -> their results
    # carry parent_test_valid, each with an explicit reason.
    n_t = con.execute("SELECT count(*) FROM quarantine WHERE rule='parent_sample_valid'").fetchall()[0][0]
    n_r = con.execute("SELECT count(*) FROM quarantine WHERE rule='parent_test_valid'").fetchall()[0][0]
    assert n_t > 0 and n_r > 0
    leaked = con.execute("""
        SELECT count(*) FROM fct_result r JOIN silver_tests t USING(test_id)
        JOIN quarantine q ON q.table_name='samples' AND q.record_id = t.sample_id
    """).fetchall()[0][0]
    assert leaked == 0, "a result under a quarantined sample reached gold"


def test_unrecognised_unit_is_quarantined(con):
    # silver's norm_unit() yields NULL for a spelling it cannot resolve. That must
    # be rejected, not waved through. (Regression: NULL unit used to pass.)
    silver = quality._load_silver(con)
    r = silver["results"]
    target = int(r["_row_num"].iloc[0])
    r.loc[r["_row_num"] == target, "unit"] = None
    q = quality.build_quarantine(silver)
    hit = q[(q.table_name == "results") & (q.source_row == target) & (q.rule == "unit_present")]
    assert len(hit) == 1


def test_guard_fails_when_quarantine_is_incomplete(con):
    # The guard must be able to fail: with an EMPTY quarantine the dirty silver
    # rows are all "clean" candidates, so it has to raise.
    silver = quality._load_silver(con)
    empty = pd.DataFrame(columns=["table_name", "source_row", "record_id", "rule", "detail"])
    with pytest.raises(RuntimeError, match="quarantine logic is incomplete"):
        quality.assert_clean_set_passes(silver, empty)


def test_structural_failure_raises_instead_of_being_dropped(con):
    # a missing column has no row index; it must raise, not silently vanish.
    silver = quality._load_silver(con)
    silver["results"] = silver["results"].drop(columns=["value"])
    with pytest.raises(RuntimeError, match="structural contract failure"):
        quality.build_quarantine(silver)
