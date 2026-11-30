#!/usr/bin/env python3
"""Read the P&ID engineering-items workbook and emit a normalized "expected" list.

Output: expected_components.csv with columns
    group, category, type, size, bore1, bore2, count, tags, note

Grouping rules (agreed with the user):
  * Equipment (B.., P..)  -> matched later by NAME; one row per item, '-' stripped.
  * Control valves        -> split Globe vs Butterfly (from "Body Type").
  * Hand valves           -> Ball vs Butterfly (from Description / Class Name).
  * Reducers              -> by (size1,size2), order-insensitive.
  * Compensators          -> by size.
  * Instruments           -> listed, flagged not-modelled (no geometric match expected).

Everything except equipment is aggregated into counts by (category, type, size).
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from xlsx_reader import Workbook
from normalize import canonical_size, size_label, strip_dash

DEFAULT_XLSX = os.path.join(HERE, "..", ".github", "workflows", "B0222-Engineering Items.xlsx")


def classify_control_valve(row):
    body = (row.get("Body Type") or "").lower()
    if "globe" in body:
        return "Globe"
    if "butterfly" in body:
        return "Butterfly"
    return body.title() or "Unknown"


def classify_hand_valve(row):
    # Prefer the human description / class name over the tag code, because
    # BL-009 is coded "BL" but is actually a BUTTERFLY VALVE.
    desc = (row.get("Description") or row.get("Class Name") or "").lower()
    if "ball" in desc:
        return "Ball"
    if "butterfly" in desc:
        return "Butterfly"
    return desc.title() or "Unknown"


def aggregate(counter, category, typ, canon, tag):
    key = (category, typ, canon)
    entry = counter.setdefault(key, {"count": 0, "tags": []})
    entry["count"] += 1
    if tag:
        entry["tags"].append(tag)


def main(xlsx_path, out_path):
    wb = Workbook(xlsx_path)
    names = set(wb.sheet_names())

    counter = {}          # (category, type, canonical_size) -> {count, tags}
    equipment_rows = []   # matched by name
    instrument_rows = []  # documented, not matched

    # --- Control valves: Globe vs Butterfly ---
    if "Control Valve" in names:
        for row in wb.rows_as_dicts("Control Valve"):
            typ = classify_control_valve(row)
            canon = canonical_size(row.get("Size"))
            aggregate(counter, "Control Valve", typ, canon, row.get("Tag"))

    # --- Hand valves: Ball vs Butterfly ---
    if "Hand Valves" in names:
        for row in wb.rows_as_dicts("Hand Valves"):
            typ = classify_hand_valve(row)
            canon = canonical_size(row.get("Size"))
            aggregate(counter, "Hand Valve", typ, canon, row.get("Tag"))

    # --- Reducers / transitions: two bores, order-insensitive ---
    if "Reducers" in names:
        for row in wb.rows_as_dicts("Reducers"):
            canon = canonical_size(row.get("Size"), row.get("Size2"))
            aggregate(counter, "Reducer", "Transition", canon, "")

    # --- Compensators: single size ---
    if "Compensator" in names:
        for row in wb.rows_as_dicts("Compensator"):
            canon = canonical_size(row.get("Size"))
            aggregate(counter, "Compensator", "Compensator", canon, row.get("Tag"))

    # --- Equipment: matched by name, '-' stripped ---
    if "Equipment" in names:
        for row in wb.rows_as_dicts("Equipment"):
            tag = row.get("Tag")
            equipment_rows.append({
                "name_raw": tag,
                "name_match": strip_dash(tag),
                "description": row.get("Description"),
                "pnp_guid": row.get("PnPGuid"),
            })

    # --- Instruments: documented only (from the three detail sheets) ---
    for sheet in ("Inline Instruments", "Field Discrete Instrument", "Field DCS"):
        if sheet in names:
            for row in wb.rows_as_dicts(sheet):
                # Inline Instruments duplicates the control valves (same PnPGuid);
                # only keep genuine instruments, i.e. not the CV rows.
                if sheet == "Inline Instruments" and (row.get("Type") or "").upper() == "CV":
                    continue
                instrument_rows.append({
                    "tag": row.get("Tag"),
                    "type": row.get("Type"),
                    "description": row.get("Description") or row.get("Class Name"),
                    "pnp_guid": row.get("PnPGuid"),
                })

    # --- write expected_components.csv ---
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["group", "category", "type", "size", "bore1", "bore2", "count", "tags", "note"])

        for (category, typ, canon), entry in sorted(counter.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
            b1 = canon[0] if len(canon) >= 1 else ""
            b2 = canon[1] if len(canon) >= 2 else ""
            w.writerow(["count-by-size", category, typ, size_label(canon), b1, b2,
                        entry["count"], ";".join(entry["tags"]), ""])

        for e in equipment_rows:
            w.writerow(["equipment-by-name", "Equipment", e["description"], "", "", "",
                        1, e["name_match"], "raw=%s guid=%s" % (e["name_raw"], e["pnp_guid"])])

        for ins in instrument_rows:
            w.writerow(["instrument-note", "Instrument", ins["type"], "", "", "",
                        1, ins["tag"], "not modelled - no geometric match expected (guid=%s)" % ins["pnp_guid"]])

    # --- console summary ---
    n_counts = sum(e["count"] for e in counter.values())
    print("Wrote %s" % out_path)
    print("  count-by-size groups : %d  (%d components)" % (len(counter), n_counts))
    print("  equipment (by name)  : %d" % len(equipment_rows))
    print("  instruments (noted)  : %d" % len(instrument_rows))


if __name__ == "__main__":
    xlsx = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_XLSX
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "expected_components.csv")
    main(xlsx, out)
