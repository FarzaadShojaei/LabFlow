"""Generate synthetic laboratory (LIMS-style) data as raw CSVs.

Produces seven related tables and then *deliberately* corrupts a small,
controlled fraction of rows. The corruptions are the raw material for the
Phase 2 data-quality layer: nulls in required fields, duplicate IDs,
impossible values, broken timestamps, orphan foreign keys and inconsistent
categoricals. Counts of what we injected are written to
`data/raw/_generation_report.json` so later phases can measure how many the
validation rules actually catch.

Run:  python -m labflow.generate
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from faker import Faker

from . import config as C
from . import catalog as CAT

fake = Faker()


def _seed() -> None:
    random.seed(C.RANDOM_SEED)
    np.random.seed(C.RANDOM_SEED)
    Faker.seed(C.RANDOM_SEED)


# ---------------------------------------------------------------------------
# Clean generators — one per table
# ---------------------------------------------------------------------------
def gen_clients() -> pd.DataFrame:
    rows = []
    for i in range(1, C.N_CLIENTS + 1):
        rows.append({
            "client_id": f"CLI-{i:04d}",
            "name": fake.company(),
            "industry": random.choice(CAT.INDUSTRIES),
            "country": fake.country_code(),
        })
    return pd.DataFrame(rows)


def gen_methods() -> pd.DataFrame:
    cols = ["method_code", "analyte", "matrix", "unit", "spec_min", "spec_max", "loq"]
    return pd.DataFrame(CAT.METHODS, columns=cols)


def gen_instruments() -> pd.DataFrame:
    now = datetime.now()
    rows = []
    for i in range(1, C.N_INSTRUMENTS + 1):
        # Most instruments calibrated within the last year; a few older,
        # which naturally produces some expired-calibration tests.
        days_ago = int(np.random.exponential(200)) + 5
        last_cal = now - timedelta(days=days_ago)
        rows.append({
            "instrument_id": f"INST-{i:03d}",
            "name": f"{random.choice(CAT.INSTRUMENT_TYPES)}-{i:03d}",
            "type": random.choice(CAT.INSTRUMENT_TYPES),
            "last_calibrated_at": last_cal,
            "calibration_valid_days": 365,
        })
    return pd.DataFrame(rows)


def gen_technicians() -> pd.DataFrame:
    rows = []
    for i in range(1, C.N_TECHNICIANS + 1):
        rows.append({
            "technician_id": f"TECH-{i:03d}",
            "name": fake.name(),
            "shift": random.choice(["day", "night"]),
        })
    return pd.DataFrame(rows)


def gen_samples(clients: pd.DataFrame) -> pd.DataFrame:
    now = datetime.now()
    rows = []
    for i in range(1, C.N_SAMPLES + 1):
        received = now - timedelta(
            days=random.uniform(0, C.HISTORY_DAYS),
            hours=random.uniform(0, 24),
        )
        rows.append({
            "sample_id": f"SMP-{i:06d}",
            "client_id": random.choice(clients["client_id"].tolist()),
            "matrix": random.choice(CAT.MATRICES),
            "sample_type": random.choice(CAT.SAMPLE_TYPES),
            "received_at": received,
            "status": random.choices(
                ["completed", "in-progress", "cancelled"],
                weights=[0.85, 0.12, 0.03],
            )[0],
        })
    return pd.DataFrame(rows)


def gen_tests(samples: pd.DataFrame, methods: pd.DataFrame,
              instruments: pd.DataFrame, technicians: pd.DataFrame) -> pd.DataFrame:
    rows = []
    tid = 0
    methods_by_matrix = {
        mx: methods[methods["matrix"] == mx]["method_code"].tolist()
        for mx in methods["matrix"].unique()
    }
    inst_ids = instruments["instrument_id"].tolist()
    tech_ids = technicians["technician_id"].tolist()

    for _, s in samples.iterrows():
        candidate_methods = methods_by_matrix.get(s["matrix"], [])
        if not candidate_methods:
            continue
        n_tests = random.randint(1, min(4, len(candidate_methods)))
        chosen = random.sample(candidate_methods, n_tests)
        for method_code in chosen:
            tid += 1
            started = s["received_at"] + timedelta(hours=random.uniform(1, 48))
            tat_hours = random.uniform(2, 72)
            completed = started + timedelta(hours=tat_hours)
            rows.append({
                "test_id": f"TST-{tid:07d}",
                "sample_id": s["sample_id"],
                "method_code": method_code,
                "instrument_id": random.choice(inst_ids),
                "technician_id": random.choice(tech_ids),
                "started_at": started,
                "completed_at": completed,
            })
    return pd.DataFrame(rows)


def gen_results(tests: pd.DataFrame, methods: pd.DataFrame) -> pd.DataFrame:
    spec = methods.set_index("method_code")[["unit", "spec_min", "spec_max", "loq"]].to_dict("index")
    rows = []
    rid = 0
    for _, t in tests.iterrows():
        m = spec[t["method_code"]]
        lo, hi = float(m["spec_min"]), float(m["spec_max"])
        # ~85% in spec, ~15% legitimately out of spec (a real finding, NOT a
        # data-quality error — the DQ layer must not confuse the two).
        if random.random() < 0.85:
            if hi > lo:
                value = random.uniform(lo, hi)
            else:  # microbiology: spec is "must be 0"; in-spec == 0
                value = 0.0
        else:
            if hi > lo:
                value = hi + random.uniform(0.01, 0.5) * (hi - lo + 1e-6)
            else:
                value = random.uniform(1, 500)  # detected colonies -> out of spec
        rid += 1
        rows.append({
            "result_id": f"RES-{rid:07d}",
            "test_id": t["test_id"],
            "value": round(value, 4),
            "unit": m["unit"],
            "entered_at": t["completed_at"] + timedelta(minutes=random.uniform(5, 120)),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Dirtify — inject controlled, ground-truthed problems
# ---------------------------------------------------------------------------
def _sample_idx(df: pd.DataFrame, rate: float) -> np.ndarray:
    n = max(1, int(len(df) * rate))
    return np.random.choice(df.index, size=n, replace=False)


def dirtify(tables: dict[str, pd.DataFrame]) -> dict[str, int]:
    """Corrupt a controlled fraction of rows. Returns a report of counts."""
    rate = C.DIRTY_RATE
    report: dict[str, int] = {}

    samples, tests, results = tables["samples"], tables["tests"], tables["results"]

    # 1) NULLs in required fields
    idx = _sample_idx(results, rate)
    results.loc[idx, "value"] = np.nan
    report["null_result_value"] = len(idx)

    idx = _sample_idx(tests, rate)
    tests.loc[idx, "method_code"] = None
    report["null_test_method_code"] = len(idx)

    # 2) Duplicate primary keys (append copies of existing rows)
    dup = results.sample(max(1, int(len(results) * rate)), random_state=C.RANDOM_SEED).copy()
    tables["results"] = pd.concat([results, dup], ignore_index=True)
    results = tables["results"]
    report["duplicate_result_id"] = len(dup)

    # 3) Impossible negative concentrations
    valid = results[results["value"].notna()]
    idx = np.random.choice(valid.index, size=max(1, int(len(valid) * rate)), replace=False)
    results.loc[idx, "value"] = -results.loc[idx, "value"].abs()
    report["negative_result_value"] = len(idx)

    # 4) Broken timestamps
    idx = _sample_idx(tests, rate)  # completed before started
    tests.loc[idx, "completed_at"] = tests.loc[idx, "started_at"] - timedelta(hours=5)
    report["completed_before_started"] = len(idx)

    now = datetime.now()
    idx = _sample_idx(samples, rate)  # received in the future
    samples.loc[idx, "received_at"] = now + timedelta(days=random.uniform(1, 30))
    report["future_received_at"] = len(idx)

    # 5) Orphan foreign keys (result points to non-existent test)
    idx = _sample_idx(results, rate)
    results.loc[idx, "test_id"] = [f"TST-9{i:06d}" for i in range(len(idx))]
    report["orphan_result_test_id"] = len(idx)

    # 6) Inconsistent unit strings
    def mess_unit(u: str) -> str:
        return random.choice([u.lower(), u.upper(), f" {u} ", u.replace("/", " / ")])
    idx = _sample_idx(results, rate)
    results.loc[idx, "unit"] = results.loc[idx, "unit"].apply(mess_unit)
    report["inconsistent_unit"] = len(idx)

    # 7) Inconsistent categorical casing / whitespace in matrix
    idx = _sample_idx(samples, rate)
    samples.loc[idx, "matrix"] = samples.loc[idx, "matrix"].apply(
        lambda x: random.choice([x.upper(), x.capitalize(), f" {x} "])
    )
    report["inconsistent_matrix"] = len(idx)

    return report


# ---------------------------------------------------------------------------
# Timestamp stringification (raw CSVs are stringy; sources disagree on format)
# ---------------------------------------------------------------------------
DT_COLS = {
    "instruments": ["last_calibrated_at"],
    "samples": ["received_at"],
    "tests": ["started_at", "completed_at"],
    "results": ["entered_at"],
}


def stringify_datetimes(name: str, df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in DT_COLS.get(name, []):
        s = pd.to_datetime(df[col], errors="coerce")
        iso = s.dt.strftime("%Y-%m-%d %H:%M:%S")
        # ~10% of timestamps arrive in European d/m/Y format instead of ISO
        euro_mask = np.random.rand(len(df)) < 0.10
        euro = s.dt.strftime("%d/%m/%Y %H:%M")
        df[col] = np.where(euro_mask, euro, iso)
        # NaT -> empty string (a genuine missing token in the raw file)
        df.loc[s.isna(), col] = ""
    return df


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def build() -> dict[str, pd.DataFrame]:
    _seed()
    clients = gen_clients()
    methods = gen_methods()
    instruments = gen_instruments()
    technicians = gen_technicians()
    samples = gen_samples(clients)
    tests = gen_tests(samples, methods, instruments, technicians)
    results = gen_results(tests, methods)
    return {
        "clients": clients, "methods": methods, "instruments": instruments,
        "technicians": technicians, "samples": samples, "tests": tests,
        "results": results,
    }


def main() -> None:
    C.ensure_dirs()
    tables = build()
    report = dirtify(tables)

    for name in C.TABLES:
        df = stringify_datetimes(name, tables[name])
        out = C.RAW_DIR / f"{name}.csv"
        df.to_csv(out, index=False)
        print(f"  raw/{name}.csv  ->  {len(df):>6d} rows, {df.shape[1]} cols")

    report_path = C.RAW_DIR / "_generation_report.json"
    report_path.write_text(json.dumps(
        {"seed": C.RANDOM_SEED, "dirty_rate": C.DIRTY_RATE, "injected_issues": report},
        indent=2,
    ))
    total = sum(report.values())
    print(f"\nInjected {total} data-quality issues across {len(report)} categories.")
    print(f"Ground-truth report -> {report_path.relative_to(C.BASE_DIR)}")


if __name__ == "__main__":
    main()
