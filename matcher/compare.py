#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reconcile the P&ID "expected" list against the Revit export.

Inputs:
    expected_components.csv   (from extract_expected.py)
    revit_components.csv      (from export_schedules.py, run inside Revit)

Reconciliation rules (agreed with the user):
    * Equipment  -> matched by NAME (hyphens stripped). Reports missing / extra.
    * Valves / compensators / reducers -> counts by (category, type, size).
    * Instruments -> listed and explicitly noted as "not modelled" (never an error).

Output: a readable report to stdout, plus reconciliation_report.csv.
"""
import csv
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from normalize import canonical_size, size_label, strip_dash
from family_map import classify_family


def read_expected(path):
    counts = {}          # (category, type, size_tuple) -> {count, tags}
    equipment = {}       # name_match -> raw
    instruments = []     # list of dicts
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        required = {"group", "category", "type", "bore1", "bore2", "count", "tags"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(
                "ERROR: '%s' is missing column(s): %s\n"
                "It looks like a stale or hand-edited expected list. Regenerate it:\n"
                "    python3 extract_expected.py\n"
                "Columns found: %s"
                % (path, ", ".join(sorted(missing)), ", ".join(reader.fieldnames or []))
            )
        for row in reader:
            grp = row.get("group", "")
            if grp == "count-by-size":
                canon = canonical_size(row.get("bore1"), row.get("bore2")) if row.get("bore1") else ()
                counts[(row.get("category"), row.get("type"), canon)] = {
                    "count": int(row.get("count") or 0),
                    "tags": row.get("tags", ""),
                }
            elif grp == "equipment-by-name":
                equipment[row.get("tags", "")] = row.get("note", "")
            elif grp == "instrument-note":
                instruments.append({
                    "tag": row.get("tags", ""),
                    "type": row.get("type", ""),
                    "note": row.get("note", ""),
                })
    return counts, equipment, instruments


def read_revit(path):
    counts = defaultdict(lambda: {"count": 0, "names": []})   # (cat,type,size)->..
    equipment_names = {}      # name_match -> raw
    unmapped = defaultdict(int)
    ignored = defaultdict(int)
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            fam = row.get("family", "")
            cat_type = classify_family(fam)
            if cat_type is None:
                ignored[fam] += 1
                continue
            if cat_type == "UNMAPPED":
                # Could be the B.. / P.. equipment living in Mechanical Equipment,
                # which we match by name rather than by family mapping.
                if (row.get("revit_category") or "").lower().startswith("mechanical"):
                    name = row.get("name") or row.get("type") or ""
                    equipment_names[strip_dash(name)] = name
                else:
                    unmapped[fam] += 1
                continue
            category, typ = cat_type
            canon = canonical_size(row.get("size"))
            key = (category, typ, canon)
            counts[key]["count"] += 1
            if row.get("name"):
                counts[key]["names"].append(row["name"])
    return counts, equipment_names, unmapped, ignored


def main(expected_path, revit_path, report_path):
    exp_counts, exp_equip, instruments = read_expected(expected_path)
    rev_counts, rev_equip, unmapped, ignored = read_revit(revit_path)

    report_rows = []
    print("=" * 72)
    print("P&ID  <->  REVIT  RECONCILIATION")
    print("=" * 72)

    # ---- count-by-size reconciliation ----
    all_keys = sorted(set(exp_counts) | set(rev_counts), key=lambda k: (k[0], k[1], k[2]))
    print("\n[1] COMPONENTS BY CATEGORY / TYPE / SIZE")
    print("-" * 72)
    hdr = "%-14s %-11s %-9s %6s %6s  %s"
    print(hdr % ("category", "type", "size", "P&ID", "Revit", "result"))
    ok = mismatch = 0
    for k in all_keys:
        category, typ, canon = k
        e = exp_counts.get(k, {}).get("count", 0)
        r = rev_counts.get(k, {}).get("count", 0)
        if e == r:
            result = "OK"; ok += 1
        elif r == 0:
            result = "MISSING in model (%d)" % e; mismatch += 1
        elif e == 0:
            result = "EXTRA in model (%d)" % r; mismatch += 1
        else:
            result = "MISMATCH (diff %+d)" % (r - e); mismatch += 1
        print(hdr % (category, typ, size_label(canon), e, r, result))
        report_rows.append(["count-by-size", category, typ, size_label(canon), e, r, result])

    # ---- equipment by name ----
    print("\n[2] EQUIPMENT (matched by name, hyphens stripped)")
    print("-" * 72)
    for name in sorted(set(exp_equip) | set(rev_equip)):
        in_e = name in exp_equip
        in_r = name in rev_equip
        if in_e and in_r:
            res = "OK"
        elif in_e:
            res = "MISSING in model"
        else:
            res = "EXTRA in model"
        print("  %-12s %s" % (name, res))
        report_rows.append(["equipment-by-name", "Equipment", "", name,
                            1 if in_e else 0, 1 if in_r else 0, res])

    # ---- instruments ----
    print("\n[3] INSTRUMENTS (documented; not modelled - no geometric match expected)")
    print("-" * 72)
    for ins in instruments:
        print("  %-14s %-4s  noted (no match required)" % (ins["tag"], ins["type"]))
        report_rows.append(["instrument-note", "Instrument", ins["type"], ins["tag"],
                            1, "", "noted - not modelled"])

    # ---- anything in the model we could not classify ----
    if unmapped:
        print("\n[4] UNMAPPED Revit families (add to family_map.py if relevant)")
        print("-" * 72)
        for fam, n in sorted(unmapped.items()):
            print("  %-40s x%d" % (fam, n))
            report_rows.append(["unmapped", "", "", fam, "", n, "review"])
    if ignored:
        print("\n[5] IGNORED Revit families (excluded by configuration)")
        print("-" * 72)
        for fam, n in sorted(ignored.items()):
            print("  %-40s x%d" % (fam, n))

    # ---- summary ----
    print("\n" + "=" * 72)
    print("SUMMARY: %d size-groups OK, %d mismatched; %d instruments noted." % (ok, mismatch, len(instruments)))
    print("=" * 72)

    with open(report_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["section", "category", "type", "key", "pid_count", "revit_count", "result"])
        w.writerows(report_rows)
    print("\nFull report written to %s" % report_path)


if __name__ == "__main__":
    exp = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "expected_components.csv")
    rev = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "revit_components.csv")
    rep = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "reconciliation_report.csv")
    main(exp, rev, rep)
