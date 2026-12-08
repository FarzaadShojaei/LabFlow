# LabFlow — Laboratory Data Quality Pipeline

![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)

> Replace `OWNER/REPO` in the badge above with your GitHub path once pushed.

An end-to-end pipeline for **laboratory (LIMS-style) data**. It ingests raw, messy
lab records, **validates them against explicit data-quality contracts**, quarantines
whatever fails, and turns the clean remainder into analytics-ready KPI tables.

Data quality is the point of the project, not a side-effect: the validation rules
are declared once, enforced in CI, and every rejected row is traceable to the rule
it broke — the same tested-contract discipline a QA-automation background brings to
software, applied to data.

```
  raw CSVs                      a lab system dumps messy data
      │                         (nulls, dup IDs, bad dates, orphan FKs, mixed units…)
      ▼
  ┌─────────┐   land unchanged, as strings, + ingestion metadata
  │ BRONZE  │   → raw fidelity, every row traceable to its source
  └────┬────┘
       ▼
  ┌─────────┐   type + repair (casing, units, date formats) — DuckDB SQL
  │ SILVER  │   → typed data, nothing dropped
  └────┬────┘
       ▼
  ┌──────────────┐   validate every row against Pandera contracts
  │  CONTRACTS   │   → failures ─► quarantine (row + reason)
  │ (Pandera)    │   → pass rates ─► scorecard
  └────┬─────────┘
       ▼
  ┌─────────┐   dim / fact + KPI tables, built only from rows that passed
  │  GOLD   │   → Power BI-ready CSV + Parquet (lakehouse)
  └─────────┘
```

## What problems it finds, and how

The rules live in exactly one place — the Pandera contracts in
[`labflow/contracts.py`](labflow/contracts.py). Silver only **types and repairs**;
gold only **aggregates**; the definition of "valid" is never duplicated between them.

Two things can happen to a bad value:

**Repaired in silver** (SQL normalisation) — the value is salvageable, so it's fixed
in place and never reaches the contract as a failure:

| Problem in raw data                         | Repair                                   |
|---------------------------------------------|------------------------------------------|
| Unit spelt `MG/L`, `mg / L`, ` mg/L `       | canonicalised to `mg/L`                  |
| Matrix `WATER`, ` Water `                   | canonicalised to `water`                 |
| Dates in ISO *and* European `d/m/Y`         | parsed to a real timestamp               |

**Quarantined by the contract** (Pandera) — the row can't be trusted, so it's pulled
out with the reason recorded and kept out of gold:

| Rule                      | Catches                                             |
|---------------------------|-----------------------------------------------------|
| `value_present`           | result with no measured value                       |
| `value_non_negative`      | negative concentration (physically impossible)      |
| `unit_present`            | unit that no normalisation could resolve (it becomes NULL) |
| `unit_valid`              | a unit outside the recognised set                   |
| `result_id_unique`        | duplicate `result_id` (keeps the first copy)        |
| `test_id_exists`          | result pointing at a test that doesn't exist        |
| `parent_test_valid`       | result whose parent test was itself quarantined     |
| `method_code_present`     | test that doesn't record which method was run       |
| `method_code_exists`      | test referencing an unknown method                  |
| `sample_id_exists`        | test pointing at a sample that doesn't exist        |
| `parent_sample_valid`     | test whose parent sample was itself quarantined     |
| `completed_after_started` | test finishing before it started                    |
| `received_at_present`     | sample with no intake timestamp                     |
| `received_at_not_future`  | sample received in the future                       |

Validating the silver rows against the contract is what *produces* the quarantine:
rows that fail are pulled out (with their reason) and rows that pass flow into gold.
After the split, the surviving rows are re-validated — they must pass with **zero**
failures, which proves the quarantine is complete. If that guard ever fails, CI goes
red.

**Nothing disappears silently.** A child row inherits its parent's fate: if a sample is
quarantined, its tests are quarantined with reason `parent_sample_valid`, and their
results with `parent_test_valid`. A test asserts that for every table
`silver rows = rows in gold + distinct quarantined rows`.

Each quarantined row is one `(table, record, rule, detail)` entry (first record per
rule from a real run; the date is relative to when the data was generated):

```
table_name record_id   rule                      detail
results    RES-0000003 parent_test_valid         TST-0000003
results    RES-0000024 result_id_unique          result_id is not a duplicate
results    RES-0000002 test_id_exists            TST-9000097
results    RES-0000011 value_non_negative        -1.844
results    RES-0000024 value_present             result has a measured value
samples    SMP-000050  received_at_not_future    2026-12-31 00:58:37
tests      TST-0000003 completed_after_started   completion is not before start
tests      TST-0000009 method_code_present       test records which method was run
tests      TST-0000105 parent_sample_valid       SMP-000050
```

A row can break several rules (`RES-0000024` above is both a duplicate and has no value),
so it appears once per rule.

## The scorecard

`scorecard` reports the pass rate per table × rule, plus a row-level rollup (a row is
clean only if it breaks no rule), from a representative run (fixed seed):

```
table_name rule                     n_checked  n_failed  pass_rate_pct
results    __row_overall__               6536      1204          81.58
results    parent_test_valid             6536       545          91.66
results    value_present                 6536       213          96.74
results    test_id_exists                6536       196          97.00
results    result_id_unique              6536       190          97.09
results    value_non_negative            6536       157          97.60
results    unit_present                  6536         0         100.00
results    unit_valid                    6536         0         100.00
samples    __row_overall__               3000        90          97.00
samples    received_at_not_future        3000        90          97.00
tests      __row_overall__               6346       541          91.47
tests      completed_after_started       6346       190          97.01
tests      method_code_present           6346       190          97.01
tests      parent_sample_valid           6346       178          97.20
```

(Rules at 100% omitted for brevity except the unit rules, below.) The `unit_*` rules read
100% because the unit problems the generator injects (`MG/L`, `mg / L`) are *repaired* in
silver, not rejected. That number alone does not prove the rules work: the generator never
produces a unit that cannot be resolved. They are exercised directly by a regression test
that injects an unresolvable unit and asserts it is quarantined.

`scorecard` and `quarantine` are exported as CSV/Parquet alongside the KPI tables, ready
for a Power BI data-quality page.

## Gold KPIs

Built only from rows that passed the contract, exported to CSV (Power BI) and Parquet:

- `kpi_turnaround_by_matrix` — avg / median / p90 test turnaround hours
- `kpi_out_of_spec_by_analyte` — out-of-spec rate per analyte (a real finding: ~15%
  of results are legitimately out of spec; the data errors were already removed)
- `kpi_sample_volume_monthly` — throughput trend
- `kpi_instrument_utilization` — workload per instrument, incl. tests run on an
  expired calibration (a compliance red flag)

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

The generator injects controlled, ground-truthed defects (counts in
`data/raw/_generation_report.json`) so the contract layer has real work to catch and
the test suite can assert it catches the right amount.

## Quickstart

```bash
pip install -r requirements.txt      # or: make install
python -m labflow.generate           # or: make generate   -> data/raw/*.csv
python -m labflow.bronze             # or: make bronze     -> data/bronze/*.parquet
python -m labflow.warehouse          # or: make warehouse  -> silver, contracts, gold
python -m pytest -q                  # or: make test
```

`make all` runs the whole pipeline. On Windows without `make`, run the four
`python -m ...` commands directly. CI (`.github/workflows/ci.yml`) runs exactly these
on every push.

Point **Power BI** at `data/gold/*.csv` (incl. `scorecard.csv` and `quarantine.csv`)
or connect to the DuckDB file `data/labflow.duckdb` directly.

## Repository layout

```
labflow/
  config.py       paths, scale, dirtiness rate
  catalog.py      curated domain reference data (methods, matrices, industries)
  generate.py     synthetic LIMS data + controlled dirtiness
  bronze.py       raw CSV -> Parquet landing (fidelity, no cleaning)
  contracts.py    Pandera data-quality contracts  ← the single source of rules
  quality.py      validate silver -> quarantine + scorecard (+ gold-input guard)
  warehouse.py    orchestration: bronze -> silver -> contracts -> gold
  sql/
    silver/       typing + repair (one file per table)
    gold/         dims, facts, KPI tables
data/
  raw/ bronze/ silver/ gold/   pipeline outputs
  labflow.duckdb               the warehouse
tests/
  test_smoke.py      Phase 0 plumbing
  test_warehouse.py  gold is clean + units canonical
  test_quality.py    quarantine matches ground truth, no silent row loss, guard can fail
.github/workflows/ci.yml       pipeline + tests on every push
```

## Future work

- **Power BI dashboards** on the gold layer — a KPI page and a data-quality page
  driven by `scorecard` / `quarantine`.
- **REST API ingestion** — a mock lab-instrument API as a second source, with a
  reusable connector, to exercise the bronze layer on live data.
- **Containerisation** — a Dockerfile so the pipeline runs identically anywhere.
