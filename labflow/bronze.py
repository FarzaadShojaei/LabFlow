"""Bronze layer: land raw CSVs as Parquet with no cleaning.

The bronze rule is *fidelity*: preserve the source exactly as it arrived,
every column as a string, including empty tokens and malformed values. We only
add ingestion metadata (when we loaded it, from which file, and the original
row number) so anything found downstream can be traced back to its source row.
Cleaning, typing and validation happen later, in silver.

Run:  python -m labflow.bronze
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from . import config as C


def land_table(name: str) -> pd.DataFrame:
    src = C.RAW_DIR / f"{name}.csv"
    if not src.exists():
        raise FileNotFoundError(f"missing raw file: {src} (run `python -m labflow.generate` first)")

    # dtype=str + na_filter=False: read every value as the literal string it is,
    # so empty cells stay "" rather than being silently turned into NaN. Bronze
    # must not interpret the data.
    df = pd.read_csv(src, dtype=str, na_filter=False)

    df.insert(0, "_row_num", range(1, len(df) + 1))
    df["_source_file"] = f"{name}.csv"
    df["_ingested_at"] = datetime.now(timezone.utc).isoformat()

    out = C.BRONZE_DIR / f"{name}.parquet"
    df.to_parquet(out, index=False)
    return df


def main() -> None:
    C.ensure_dirs()
    total = 0
    for name in C.TABLES:
        df = land_table(name)
        total += len(df)
        print(f"  bronze/{name}.parquet  <-  {len(df):>6d} rows")
    print(f"\nLanded {total} rows across {len(C.TABLES)} tables into {C.BRONZE_DIR.relative_to(C.BASE_DIR)}/")


if __name__ == "__main__":
    main()
