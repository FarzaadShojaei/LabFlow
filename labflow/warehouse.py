"""Silver + gold layers: build the DuckDB warehouse from bronze Parquet.

The warehouse engine. It:
  1. exposes the bronze Parquet files to DuckDB as views,
  2. runs the silver SQL (typing + repair — casing, units, timestamp formats),
  3. runs the contract layer (labflow/quality.py): validates silver against the
     Pandera contracts, writes the `quarantine` and `scorecard` tables,
  4. runs the gold SQL (dim / fact + KPI tables), built only from rows that were
     NOT quarantined (anti-join on quarantine),
  5. exports silver, gold, quarantine and scorecard for Power BI / the lakehouse.

SQL transforms live under `labflow/sql/{silver,gold}/`, executed in filename
order. Keeping transform logic in SQL (and all data-quality RULES in one place,
the Pandera contracts) makes each layer readable and close to the target role.

Run:  python -m labflow.warehouse
"""
from __future__ import annotations

from pathlib import Path

import duckdb

from . import config as C
from . import quality

SQL_DIR = Path(__file__).resolve().parent / "sql"

GOLD_TABLES = [
    "dim_client", "dim_method", "dim_instrument", "dim_technician", "dim_sample",
    "fct_test", "fct_result",
    "kpi_turnaround_by_matrix", "kpi_out_of_spec_by_analyte",
    "kpi_sample_volume_monthly", "kpi_instrument_utilization",
]
SILVER_TABLES = [f"silver_{t}" for t in C.TABLES]


def register_bronze(con: duckdb.DuckDBPyConnection) -> None:
    """Expose each bronze Parquet file as a DuckDB view named bronze_<table>."""
    for name in C.TABLES:
        path = C.BRONZE_DIR / f"{name}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"missing bronze file: {path} (run `python -m labflow.bronze` first)")
        con.execute(
            f"CREATE OR REPLACE VIEW bronze_{name} AS "
            f"SELECT * FROM read_parquet('{path.as_posix()}')"
        )


def run_sql_dir(con: duckdb.DuckDBPyConnection, layer: str) -> None:
    """Execute every .sql file in labflow/sql/<layer>/ in filename order."""
    files = sorted((SQL_DIR / layer).glob("*.sql"))
    if not files:
        raise FileNotFoundError(f"no .sql files found under {SQL_DIR / layer}")
    for f in files:
        con.execute(f.read_text())
        print(f"    {layer}/{f.name}")


def export_gold(con: duckdb.DuckDBPyConnection) -> None:
    """Write each gold table to CSV (Power BI) and Parquet (lakehouse)."""
    for t in GOLD_TABLES:
        csv_path = (C.GOLD_DIR / f"{t}.csv").as_posix()
        pq_path = (C.GOLD_DIR / f"{t}.parquet").as_posix()
        con.execute(f"COPY {t} TO '{csv_path}' (HEADER, DELIMITER ',')")
        con.execute(f"COPY {t} TO '{pq_path}' (FORMAT PARQUET)")


def export_silver(con: duckdb.DuckDBPyConnection) -> None:
    """Persist silver tables to Parquet so the layer is inspectable on disk."""
    for t in SILVER_TABLES:
        pq_path = (C.SILVER_DIR / f"{t}.parquet").as_posix()
        con.execute(f"COPY {t} TO '{pq_path}' (FORMAT PARQUET)")


def build() -> None:
    C.ensure_dirs()
    # Fresh build every run: the warehouse is derived, never hand-edited.
    if C.WAREHOUSE.exists():
        C.WAREHOUSE.unlink()

    con = duckdb.connect(str(C.WAREHOUSE))
    try:
        print("  registering bronze views...")
        register_bronze(con)

        print("  building silver...")
        run_sql_dir(con, "silver")
        export_silver(con)

        print("  validating contracts (quarantine + scorecard)...")
        quality.run(con)

        print("  building gold...")
        run_sql_dir(con, "gold")
        export_gold(con)

        # small run summary
        n_res = con.execute("SELECT count(*) FROM fct_result").fetchall()[0][0]
        n_test = con.execute("SELECT count(*) FROM fct_test").fetchall()[0][0]
        n_q = con.execute("SELECT count(DISTINCT source_row) FROM quarantine").fetchall()[0][0]
        print(f"\n  warehouse -> {C.WAREHOUSE.relative_to(C.BASE_DIR)}")
        print(f"  gold CSV/Parquet -> {C.GOLD_DIR.relative_to(C.BASE_DIR)}/")
        print(f"  valid facts: {n_test} tests, {n_res} results | "
              f"{n_q} source rows quarantined by the contract layer")
    finally:
        con.close()


def main() -> None:
    build()


if __name__ == "__main__":
    main()
