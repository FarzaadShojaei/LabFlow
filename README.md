# LabFlow — Laboratory Data Quality Pipeline

An end-to-end data pipeline for **laboratory (LIMS-style) data**: it ingests raw,
messy lab records, validates them against explicit data-quality rules, transforms
them into clean, reusable datasets, and serves laboratory KPIs to a dashboard.

The pipeline treats **data quality as a first-class, tested concern** — data
validation rules run in CI the same way software tests do. That engineering
rigour, carried over from a QA-automation background, is the core of the project.

> Built as a portfolio project targeting a **Data Engineering – Digital Laboratory**
> role. Domain (metals, microbiology, chemistry, pharma testing) and spec limits
> are realistic but illustrative, not official regulatory values.

## Architecture (medallion: bronze → silver → gold)

```
  raw CSVs  +  mock REST API            (a lab system dumps messy data)
      │
      ▼
  ┌─────────┐   land unchanged, as strings, + ingestion metadata
  │ BRONZE  │   → raw fidelity, fully traceable to source rows
  └────┬────┘
       ▼
  ┌─────────┐   type + clean + FLAG (DuckDB SQL) — nothing dropped
  │ SILVER  │   → every row carries per-defect data-quality flags
  └────┬────┘
       ▼
  ┌─────────┐   dim / fact + KPI tables (turnaround, out-of-spec…)
  │  GOLD   │   → Power BI-ready CSV/Parquet; flagged rows excluded
  └────┬────┘
       ▼
   Power BI dashboards  +  CI running the data-quality suite on every push
```

## Data model (LIMS)

| Table         | Grain                     | Key relationships                          |
|---------------|---------------------------|--------------------------------------------|
| `clients`     | one per client            | —                                          |
| `methods`     | one per analytical method | defines `unit`, `spec_min/max`, `loq`      |
| `instruments` | one per instrument        | carries calibration validity               |
| `technicians` | one per technician        | —                                          |
| `samples`     | one per received sample   | → `clients`                                |
| `tests`       | one analysis run          | → `samples`, `methods`, `instruments`, `technicians` |
| `results`     | one measured value        | → `tests`; checked against method spec     |

## Status

### Phase 0 — synthetic data + bronze (done)

Generator produces seven related tables and **deliberately injects controlled
data-quality problems** (ground-truth counts in `data/raw/_generation_report.json`):
nulls, duplicate keys, negative concentrations, broken/ future timestamps, orphan
FKs, inconsistent unit spellings, mixed casing, mixed date formats. Legitimate
**out-of-spec results (~15%)** are also generated — real findings, not errors.
Bronze lands the raw CSVs as Parquet with zero cleaning, plus ingestion metadata.

### Phase 1 — silver + gold warehouse (done)

Transforms are **raw SQL in DuckDB** (`labflow/sql/{silver,gold}/`, run in order).

- **Silver** — strong typing (numbers, dual-format timestamp parsing), canonical
  units and categoricals, and a **per-row data-quality flag for every injected
  defect**. Nothing is dropped here: silver is the honest, fully-typed layer that
  records *what* is wrong with each row. *(Phase 2 turns these flags into an
  audited quarantine + a data-quality scorecard.)*
- **Gold** — conformed `dim_*` / `fct_*` tables plus pre-aggregated KPI tables,
  built only from rows that pass the flags, and exported to CSV (Power BI) and
  Parquet (lakehouse):
  - `kpi_turnaround_by_matrix` — avg / median / p90 test turnaround hours
  - `kpi_out_of_spec_by_analyte` — the core product-quality metric
  - `kpi_sample_volume_monthly` — throughput trend
  - `kpi_instrument_utilization` — workload + tests run on expired calibration
  - `kpi_dq_summary` — rows flagged per defect (a preview of the Phase 2 scorecard)

Validation against ground truth (from the test suite): injected defects map to
silver flags, and gold facts are provably clean — zero nulls, negatives, orphans
or duplicate keys leak through.

## Quickstart

```bash
pip install -r requirements.txt      # or: make install
python -m labflow.generate           # or: make generate   -> data/raw/*.csv
python -m labflow.bronze             # or: make bronze     -> data/bronze/*.parquet
python -m labflow.warehouse          # or: make warehouse  -> data/silver, data/gold, labflow.duckdb
python -m pytest -q                  # or: make test
```

`make all` runs the whole pipeline. On Windows without `make`, run the four
`python -m ...` commands directly.

### Connecting Power BI (Phase 3)

Point Power BI at `data/gold/*.csv` (Get Data → Text/CSV) or query the DuckDB
file `data/labflow.duckdb` directly via the DuckDB connector / ODBC.

## Repository layout

```
labflow/
  config.py       paths, scale, dirtiness rate
  catalog.py      curated domain reference data (methods, matrices, industries)
  generate.py     synthetic LIMS data + controlled dirtiness
  bronze.py       raw CSV -> Parquet landing (fidelity, no cleaning)
  warehouse.py    silver + gold build + export (runs the SQL below)
  sql/
    silver/       typing + cleaning + per-row DQ flags (one file per table)
    gold/         dims, facts, KPI tables
data/
  raw/            generated source CSVs (+ ground-truth report)
  bronze/         landed Parquet
  silver/         typed + flagged Parquet
  gold/           dim/fact/KPI as CSV + Parquet
  labflow.duckdb  the warehouse
tests/
  test_smoke.py     Phase 0 plumbing checks
  test_warehouse.py Phase 1: gold-is-clean + flags-match-ground-truth
```

## Roadmap

- **Phase 2** — data-quality layer: Pandera schemas + Great Expectations suite,
  formal row quarantine, a data-quality scorecard table *(the centrepiece)*
- **Phase 3** — Power BI dashboards on gold (KPIs + DQ scorecard)
- **Phase 4** — mock REST API source (FastAPI) + connector; GitHub Actions CI
  running the DQ suite on every push; Docker
- **Phase 5** — anomaly detection on results; architecture docs; optional RAG
  over method documentation
