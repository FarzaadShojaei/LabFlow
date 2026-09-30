"""Curated domain knowledge for a testing laboratory (Eurofins-style).

This is the reference data that gives the synthetic pipeline a realistic shape:
real analytes, plausible matrices, sensible spec limits and units. Spec limits
here are illustrative (loosely regulatory-inspired), not official values.

A "method" ties an analyte to a matrix, a unit, and the acceptance window
[spec_min, spec_max] a result must fall inside to be "in spec". LOQ is the
limit of quantitation (below it the instrument can't reliably measure).
"""

# method_code, analyte, matrix, unit, spec_min, spec_max, loq
METHODS = [
    # --- heavy metals -----------------------------------------------------
    ("HM-PB-01", "Lead",        "water",          "mg/L",      0.0,  0.010, 0.001),
    ("HM-CD-01", "Cadmium",     "water",          "mg/L",      0.0,  0.005, 0.0005),
    ("HM-AS-01", "Arsenic",     "water",          "mg/L",      0.0,  0.010, 0.001),
    ("HM-HG-01", "Mercury",     "water",          "mg/L",      0.0,  0.001, 0.0001),
    ("HM-PB-02", "Lead",        "food",           "mg/kg",     0.0,  0.10,  0.01),
    ("HM-CD-02", "Cadmium",     "food",           "mg/kg",     0.0,  0.05,  0.005),
    ("HM-PB-03", "Lead",        "soil",           "mg/kg",     0.0,  50.0,  1.0),
    ("HM-AS-03", "Arsenic",     "soil",           "mg/kg",     0.0,  20.0,  0.5),
    # --- microbiology -----------------------------------------------------
    ("MB-EC-01", "E. coli",         "water", "CFU/100mL", 0.0, 0.0,   1.0),
    ("MB-TC-01", "Total coliform",  "water", "CFU/100mL", 0.0, 0.0,   1.0),
    ("MB-SA-01", "Salmonella",      "food",  "CFU/25g",   0.0, 0.0,   1.0),
    ("MB-LI-01", "Listeria",        "food",  "CFU/25g",   0.0, 0.0,   1.0),
    # --- chemistry / physical --------------------------------------------
    ("CH-PH-01", "pH",           "water", "pH",   6.5, 8.5,  0.01),
    ("CH-NO3-01", "Nitrate",     "water", "mg/L", 0.0, 50.0, 0.5),
    ("CH-TU-01", "Turbidity",    "water", "NTU",  0.0, 4.0,  0.1),
    ("CH-CO-01", "Conductivity", "water", "uS/cm", 0.0, 2500.0, 1.0),
    # --- organics / residues ---------------------------------------------
    ("OR-BZ-01", "Benzene",           "water", "ug/L",  0.0, 1.0,  0.1),
    ("OR-PE-01", "Pesticide residue", "food",  "mg/kg", 0.0, 0.01, 0.001),
    ("OR-AF-01", "Aflatoxin B1",      "food",  "ug/kg", 0.0, 2.0,  0.1),
    # --- pharma -----------------------------------------------------------
    ("PH-AS-01", "Assay purity",   "pharmaceutical", "%",     98.0, 102.0, 0.1),
    ("PH-DI-01", "Dissolution",    "pharmaceutical", "%",     80.0, 100.0, 1.0),
    ("PH-IM-01", "Impurity total", "pharmaceutical", "%",     0.0,  0.5,   0.01),
]

MATRICES = sorted({m[2] for m in METHODS})  # water, food, soil, pharmaceutical

INDUSTRIES = [
    "Food & Beverage",
    "Municipal Water",
    "Agriculture",
    "Pharmaceutical",
    "Cosmetics",
    "Environmental",
    "Manufacturing",
]

INSTRUMENT_TYPES = [
    "ICP-MS",     # metals
    "GC-MS",      # organics
    "HPLC",       # pharma / organics
    "Spectrophotometer",
    "pH Meter",
    "Incubator",  # microbiology
]

SAMPLE_TYPES = ["routine", "priority", "regulatory", "internal-QC"]
