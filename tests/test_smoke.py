"""Phase 0 smoke tests.

Light checks that the generate -> bronze pipeline runs and preserves fidelity.
The real data-quality assertions come in Phase 2; these just guard the plumbing.
Run: python -m pytest -q
"""
import pandas as pd
import pytest

from labflow import config as C
from labflow import bronze, generate


@pytest.fixture(scope="module", autouse=True)
def build_once():
    C.ensure_dirs()
    tables = generate.build()
    generate.dirtify(tables)
    for name in C.TABLES:
        generate.stringify_datetimes(name, tables[name]).to_csv(
            C.RAW_DIR / f"{name}.csv", index=False
        )
    for name in C.TABLES:
        bronze.land_table(name)


def test_all_tables_land():
    for name in C.TABLES:
        assert (C.BRONZE_DIR / f"{name}.parquet").exists()


def test_bronze_matches_raw_rowcount():
    for name in C.TABLES:
        raw = pd.read_csv(C.RAW_DIR / f"{name}.csv", dtype=str, na_filter=False)
        brz = pd.read_parquet(C.BRONZE_DIR / f"{name}.parquet")
        assert len(brz) == len(raw), f"{name}: bronze row count drifted from raw"


def test_bronze_is_all_strings_plus_metadata():
    df = pd.read_parquet(C.BRONZE_DIR / "results.parquet")
    for meta in ("_row_num", "_source_file", "_ingested_at"):
        assert meta in df.columns
    data_cols = [c for c in df.columns if not c.startswith("_")]
    assert all(df[c].map(type).eq(str).all() for c in data_cols), "bronze must keep data as raw strings"


def test_dirtiness_was_injected():
    df = pd.read_parquet(C.BRONZE_DIR / "results.parquet")
    assert (df["value"] == "").any(), "expected some null result values"
    raw_units = set(df["unit"].unique())
    normalised = {u.strip().lower().replace(" ", "") for u in raw_units}
    assert len(raw_units) > len(normalised), "expected inconsistent unit spellings"
