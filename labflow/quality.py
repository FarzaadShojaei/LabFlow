"""Phase 2 quality layer: validate silver against the contracts, quarantine the
failures, and score the pass rate per rule.

Pipeline position:  silver (typed)  ->  THIS  ->  gold (aggregates)

Steps:
  1. Load silver tables from DuckDB.
  2. Silver-output contract: assert each silver table is structurally well-formed
     (raises if a transform drifted).
  3. Gold-input contract: validate every row against the strict business rules,
     table by table in dependency order (samples -> tests -> results). Failures
     become the `quarantine` table (one row per rule a record breaks). Because
     children inherit their parent's fate, a test whose sample was quarantined
     (and a result whose test was quarantined) is quarantined too, with an
     explicit `parent_*_valid` reason, so nothing disappears silently in gold.
  4. Score: `scorecard` = pass rate per (table, rule) plus a row-level rollup.
  5. Gold-input guard: re-validate the surviving clean rows — they must pass
     cleanly, which proves the quarantine is complete.
  6. Write `quarantine` and `scorecard` into DuckDB and export them.

Run (needs silver built):  python -m labflow.quality
"""
from __future__ import annotations

import duckdb
import pandas as pd
import pandera.pandas as pa

from . import config as C
from . import contracts as K

RULES_BY_TABLE = {
    "samples": ["received_at_present", "received_at_not_future", "matrix_valid"],
    "tests": ["method_code_present", "method_code_exists", "started_at_present",
              "completed_at_present", "completed_after_started", "sample_id_exists",
              "parent_sample_valid"],
    "results": ["value_present", "value_non_negative", "unit_present", "unit_valid",
                "result_id_unique", "test_id_exists", "parent_test_valid"],
}
PK = {"samples": "sample_id", "tests": "test_id", "results": "result_id"}


def _load_silver(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    out = {}
    for name in C.TABLES:
        # Contract tables are read in source order: "keep first" in result_id_unique
        # must mean first in the SOURCE file, not whatever order the engine returns.
        # (Reference tables like methods carry no _row_num and need no ordering.)
        order = " ORDER BY _row_num" if name in K.QUARANTINED_TABLES else ""
        out[name] = con.execute(f"SELECT * FROM silver_{name}{order}").df()
    return out


def _validate_structure(silver: dict[str, pd.DataFrame]) -> None:
    """Silver-output contract. Raises on structural drift."""
    for table, schema in K.silver_schemas().items():
        schema.validate(silver[table], lazy=True)  # raises SchemaErrors on failure


def _failures(schema, df: pd.DataFrame, table: str) -> pd.DataFrame:
    """Run a gold-input schema; return its row-level failure_cases (empty if none).

    The df is indexed by _row_num, so a failure's 'index' is the source row number.
    A failure with NO row index is structural (missing column, wrong dtype for the
    whole column). It cannot be quarantined, and dropping it would let bad data
    through unnoticed, so it raises instead."""
    try:
        schema.validate(df, lazy=True)
        return pd.DataFrame(columns=["check", "failure_case", "index"])
    except pa.errors.SchemaErrors as err:
        fc = err.failure_cases
    structural = fc[fc["index"].isna()]
    if not structural.empty:
        what = structural[["column", "check"]].drop_duplicates().to_dict("records")
        raise RuntimeError(f"structural contract failure in '{table}': {what}")
    return fc


def _refs(silver: dict[str, pd.DataFrame]) -> tuple[set, set, set]:
    return (set(silver["samples"]["sample_id"]),
            set(silver["tests"]["test_id"]),
            set(silver["methods"]["method_code"]))


def build_quarantine(silver: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Validate each table against its gold-input contract; collect failures.

    Tables are validated in dependency order and each stage feeds the next the
    set of parents it quarantined, which makes the cascade transitive:
    sample -> its tests -> their results."""
    sample_ids, test_ids, method_codes = _refs(silver)
    bad_samples: frozenset = frozenset()
    bad_tests: frozenset = frozenset()

    rows = []
    for table in K.QUARANTINED_TABLES:  # order matters: samples, tests, results
        schemas = K.gold_input_schemas(sample_ids, test_ids, method_codes,
                                       bad_samples, bad_tests)
        df = silver[table].set_index("_row_num")
        fc = _failures(schemas[table], df, table)

        stage_rows = []
        if not fc.empty:
            # one quarantine row per (source_row, rule); df-level checks repeat
            # across columns, so dedupe on the pair.
            fc = fc.drop_duplicates(subset=["index", "check"])
            pk_by_row = df[PK[table]]
            for _, r in fc.iterrows():
                src = int(r["index"])
                rule = r["check"]
                if rule in K.DF_LEVEL_RULES:
                    detail = K.RULE_DESCRIPTIONS.get(rule, "")
                else:
                    detail = str(r["failure_case"]) if pd.notna(r["failure_case"]) else ""
                stage_rows.append({
                    "table_name": table,
                    "source_row": src,
                    "record_id": pk_by_row.get(src),
                    "rule": rule,
                    "detail": detail,
                })
        rows += stage_rows

        failed_ids = frozenset(r["record_id"] for r in stage_rows)
        if table == "samples":
            bad_samples = failed_ids
        elif table == "tests":
            bad_tests = failed_ids

    cols = ["table_name", "source_row", "record_id", "rule", "detail"]
    out = pd.DataFrame(rows, columns=cols)
    out["source_row"] = out["source_row"].astype("int64")  # stable type even when empty
    return out


def build_scorecard(silver: dict[str, pd.DataFrame], quarantine: pd.DataFrame) -> pd.DataFrame:
    """Pass rate per (table, rule), plus a row-level rollup per table."""
    rows = []
    for table in K.QUARANTINED_TABLES:
        n_rows = len(silver[table])
        q_tab = quarantine[quarantine["table_name"] == table]
        for rule in RULES_BY_TABLE[table]:
            n_failed = q_tab[q_tab["rule"] == rule]["source_row"].nunique()
            n_passed = n_rows - n_failed
            rows.append({
                "table_name": table,
                "rule": rule,
                "description": K.RULE_DESCRIPTIONS.get(rule, ""),
                "n_checked": n_rows,
                "n_passed": n_passed,
                "n_failed": n_failed,
                "pass_rate_pct": round(100.0 * n_passed / n_rows, 2) if n_rows else None,
            })
        # row-level rollup: a row is clean if it breaks zero rules
        n_dirty_rows = q_tab["source_row"].nunique()
        n_clean = n_rows - n_dirty_rows
        rows.append({
            "table_name": table,
            "rule": "__row_overall__",
            "description": "row passes every rule",
            "n_checked": n_rows,
            "n_passed": n_clean,
            "n_failed": n_dirty_rows,
            "pass_rate_pct": round(100.0 * n_clean / n_rows, 2) if n_rows else None,
        })
    return pd.DataFrame(rows)


def assert_clean_set_passes(silver: dict[str, pd.DataFrame], quarantine: pd.DataFrame) -> None:
    """Gold-input guard: the rows that survive quarantine must satisfy the strict
    contract with zero failures. If not, the quarantine logic has a hole."""
    sample_ids, test_ids, method_codes = _refs(silver)
    ids = lambda t: frozenset(quarantine.loc[quarantine["table_name"] == t, "record_id"])
    schemas = K.gold_input_schemas(sample_ids, test_ids, method_codes,
                                   ids("samples"), ids("tests"))
    for table in K.QUARANTINED_TABLES:
        bad_rows = set(quarantine.loc[quarantine["table_name"] == table, "source_row"])
        clean = silver[table][~silver[table]["_row_num"].isin(bad_rows)].set_index("_row_num")
        fc = _failures(schemas[table], clean, table)
        if not fc.empty:
            raise RuntimeError(
                f"gold-input contract violated: {len(fc)} failures remain in clean "
                f"'{table}' after quarantine — quarantine logic is incomplete"
            )


def run(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    """Validate silver, write quarantine + scorecard into the warehouse, export."""
    silver = _load_silver(con)

    _validate_structure(silver)                 # silver-output contract
    quarantine = build_quarantine(silver)       # gold-input contract -> failures
    scorecard = build_scorecard(silver, quarantine)
    assert_clean_set_passes(silver, quarantine)  # gold-input guard

    con.register("_q_df", quarantine)
    con.execute("CREATE OR REPLACE TABLE quarantine AS SELECT * FROM _q_df")
    con.unregister("_q_df")
    con.register("_s_df", scorecard)
    con.execute("CREATE OR REPLACE TABLE scorecard AS SELECT * FROM _s_df")
    con.unregister("_s_df")

    for name, df in (("quarantine", quarantine), ("scorecard", scorecard)):
        df.to_csv(C.GOLD_DIR / f"{name}.csv", index=False)
        df.to_parquet(C.GOLD_DIR / f"{name}.parquet", index=False)

    return {"quarantine": quarantine, "scorecard": scorecard}


def main() -> None:
    C.ensure_dirs()
    con = duckdb.connect(str(C.WAREHOUSE))
    try:
        out = run(con)
        q, s = out["quarantine"], out["scorecard"]
        print(f"  quarantine: {len(q)} rejection(s) across {q['source_row'].nunique()} rows")
        overall = s[s["rule"] == "__row_overall__"]
        for _, r in overall.iterrows():
            print(f"    {r['table_name']:>8}: {r['pass_rate_pct']:.1f}% of rows clean "
                  f"({r['n_failed']} quarantined)")
    finally:
        con.close()


if __name__ == "__main__":
    main()
