"""Central configuration for LabFlow.

Everything the pipeline needs to know about *where* data lives and *how much*
of it to generate lives here, so no path or magic number is hard-coded deep
inside the logic.
"""
from pathlib import Path

# --- paths -----------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"        # source-of-truth CSVs, as a lab system would dump them
BRONZE_DIR = DATA_DIR / "bronze"  # raw landed as Parquet, unchanged, + ingestion metadata
SILVER_DIR = DATA_DIR / "silver"  # typed + cleaned; bad rows quarantined
GOLD_DIR = DATA_DIR / "gold"      # fact/dim + KPI tables, Power BI-ready

# The DuckDB database file the silver/gold transforms build into.
WAREHOUSE = DATA_DIR / "labflow.duckdb"

# --- reproducibility -------------------------------------------------------
RANDOM_SEED = 42

# --- generation scale ------------------------------------------------------
N_CLIENTS = 120
N_INSTRUMENTS = 25
N_TECHNICIANS = 40
N_SAMPLES = 3000

# How far back sample intake spreads (days).
HISTORY_DAYS = 180

# --- data-quality noise ----------------------------------------------------
# Fraction of rows corrupted for EACH dirty-data category. These are the
# problems the Phase 2 validation layer is meant to catch. Keep it small and
# controlled so we know the ground truth.
DIRTY_RATE = 0.03

# The tables we produce, in dependency order (parents before children).
TABLES = [
    "clients",
    "methods",
    "instruments",
    "technicians",
    "samples",
    "tests",
    "results",
]


def ensure_dirs() -> None:
    for d in (RAW_DIR, BRONZE_DIR, SILVER_DIR, GOLD_DIR):
        d.mkdir(parents=True, exist_ok=True)
