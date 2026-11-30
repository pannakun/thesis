# P&ID ⇄ Revit component matcher

Reconciles the engineering-items list exported from the P&ID
(`.github/workflows/B0222-Engineering Items.xlsx`) against the components in the
Revit 3D model. Option B: schedules are exported from Revit by a pyRevit script,
then compared off-line by a Python tool.

## Pipeline

```
 Excel (P&ID)                         Revit model
     │                                     │
     ▼                                     ▼
 extract_expected.py              export_schedules.py  (run inside Revit, pyRevit)
     │                                     │
 expected_components.csv            revit_components.csv
     └──────────────┬──────────────────────┘
                    ▼
                compare.py
                    │
     reconciliation_report.csv  +  console report
```

## How to run

1. **Extract the expected list from the Excel** (stdlib only, no openpyxl):
   ```bash
   python3 extract_expected.py
   # -> expected_components.csv
   ```

2. **Export the model components from Revit.** Open the model in Revit and run
   `export_schedules.py` through pyRevit. It collects three categories
   (Pipe Accessory, Pipe Fittings, Mechanical Equipment) and writes
   `revit_components.csv` next to the model.

3. **Compare:**
   ```bash
   python3 compare.py expected_components.csv revit_components.csv
   # -> console report + reconciliation_report.csv
   ```

A worked example using the data from the two Revit schedule screenshots is in
`sample_revit_from_screenshots.csv`:
```bash
python3 compare.py expected_components.csv sample_revit_from_screenshots.csv
```

## Matching rules

| Group | How it is matched |
|-------|-------------------|
| **Equipment** (`B..`, `P..`) | By **name**, hyphens stripped (`B-0222` → `B0222`). Reports missing / extra. |
| **Control valves** | Counts by **type + size**. Globe vs Butterfly split from the Excel *Body Type*. |
| **Hand valves** | Counts by **type + size**. Ball vs Butterfly from the *Description* (so `BL-009`, described as a butterfly valve, counts as butterfly). |
| **Reducers / transitions** | Counts by the **two bores**, order-insensitive (200→150 = 150→200). |
| **Compensators** | Counts by **size**. |
| **Instruments** | Listed and flagged *not modelled – no geometric match expected*. Never an error. |

Sizes are normalized so the two Revit text forms (`100 mmø-100 mmø`,
`250 mmø-250 mm`) and the plain Excel numbers all compare on the numeric bores.

## Family → category map

The Revit family names (from the model) are mapped to P&ID categories in
`family_map.py`:

| Revit family | Category / type |
|--------------|-----------------|
| `Tavvezerlesu nyomasszabalyzo ulekes` | Control Valve / Globe |
| `Tawezerles_Pillangszelep_karimaval` | Control Valve / Butterfly |
| `Pillangoszelep karimaval` | Hand Valve / Butterfly |
| `Leereszto` | Hand Valve / Ball |
| `Rezgéscsillapító - 25-1000 mm` | Compensator |
| `Transition - Generic` | Reducer / Transition |
| `B0222`, `P0242` (Mechanical Equipment) | Equipment (matched by name) |

Ignored families (excluded on purpose): `Karima` (flanges) and
`Aramlasmero - szerelvény nélküli` (flow meter / instrument).
Add or change entries in `family_map.py` if the model changes.

## Files

| File | Purpose |
|------|---------|
| `xlsx_reader.py` | Minimal stdlib `.xlsx` reader (no openpyxl needed). |
| `normalize.py` | Size parsing / canonical size key / equipment name stripping. |
| `family_map.py` | Revit family → (category, type) map. |
| `extract_expected.py` | Excel → `expected_components.csv`. |
| `export_schedules.py` | pyRevit: model → `revit_components.csv`. Run inside Revit. |
| `compare.py` | Reconciliation report. |
| `sample_revit_from_screenshots.csv` | Worked example built from the schedule screenshots. |

## Notes

- `export_schedules.py` runs under IronPython 2.7 (Revit). The other scripts run
  under CPython 3. They share only CSV files, so this split is fine.
- The size parameter in this model is **`Atmero`** (Hungarian for diameter);
  it is already in `SIZE_PARAM_NAMES`. If a family uses a different size
  parameter, add its exact name there. On export, any element with no size is
  listed in a WARNING so a missing parameter is never silent.
- A missing size makes every element of a family collapse into one `(no size)`
  row, so per-size counts all read as MISSING/EXTRA — that is the signature of a
  size-parameter problem, not a real model discrepancy.
- The Excel currently has equipment tag `B-222`; per the agreed fix it should be
  `B-0222` so it strips to `B0222` and matches the Revit equipment name.
