# -*- coding: utf-8 -*-
"""pyRevit script: export model components to CSV for P&ID reconciliation.

RUN THIS INSIDE REVIT via pyRevit (IronPython 2.7 / Revit API).
    pyRevit  ->  (your tab)  ->  this script
or drop it in a pyRevit extension as a pushbutton's script.py.

It collects elements from three Revit categories:
    - OST_PipeAccessory   (valves, compensators)
    - OST_PipeFitting     (transitions / reducers)
    - OST_MechanicalEquipment (the B.. / P.. equipment, and anything else there)

For every element it records Family, Type, a best-effort Size string, and the
instance Name/Mark. Output is written next to the model as:
    revit_components.csv   with columns: revit_category, family, type, size, name

The comparator (compare.py) reads this file. It does its own size normalization,
so we export the Size text verbatim in whatever of the two forms Revit uses.
"""
import os
import csv

from Autodesk.Revit.DB import (
    FilteredElementCollector, BuiltInCategory, BuiltInParameter, ElementId
)

try:
    doc = __revit__.ActiveUIDocument.Document  # noqa: F821  (injected by pyRevit)
except Exception:
    doc = None

# Revit category -> label we use on the CSV side.
CATEGORIES = [
    (BuiltInCategory.OST_PipeAccessory, "Pipe Accessory"),
    (BuiltInCategory.OST_PipeFitting, "Pipe Fittings"),
    (BuiltInCategory.OST_MechanicalEquipment, "Mechanical Equipment"),
]

# Parameters that may carry the "150 mmo-125 mmo" style size string. We try each
# in order and take the first non-empty value. Add your model's shared-parameter
# name here if it differs.
SIZE_PARAM_NAMES = [
    "Atmero", u"\u00c1tm\u00e9r\u0151",   # Hungarian "diameter" (plain + accented)
    "Size", "Meret", u"M\u00e9ret",
    "Nominal Diameter", "DN",
]
SIZE_BUILTINS = [
    BuiltInParameter.RBS_CALCULATED_SIZE,
    BuiltInParameter.RBS_PIPE_CALCULATED_SIZE,
]


def param_value(el, by_name_first=True):
    """Return a best-effort size string for an element instance or its type."""
    # 1. named instance parameters
    for name in SIZE_PARAM_NAMES:
        p = el.LookupParameter(name)
        if p and p.HasValue:
            s = p.AsString() or p.AsValueString()
            if s:
                return s
    # 2. built-in size params
    for bip in SIZE_BUILTINS:
        try:
            p = el.get_Parameter(bip)
            if p and p.HasValue:
                s = p.AsString() or p.AsValueString()
                if s:
                    return s
        except Exception:
            pass
    # 3. named parameters on the element's type
    try:
        type_el = doc.GetElement(el.GetTypeId())
    except Exception:
        type_el = None
    if type_el is not None:
        for name in SIZE_PARAM_NAMES:
            p = type_el.LookupParameter(name)
            if p and p.HasValue:
                s = p.AsString() or p.AsValueString()
                if s:
                    return s
    return ""


def family_and_type(el):
    fam, typ = "", ""
    try:
        type_el = doc.GetElement(el.GetTypeId())
    except Exception:
        type_el = None
    # Family name
    p = el.get_Parameter(BuiltInParameter.ELEM_FAMILY_PARAM)
    if p and p.AsValueString():
        fam = p.AsValueString()
    elif type_el is not None:
        try:
            fam = type_el.FamilyName
        except Exception:
            fam = ""
    # Type name
    p = el.get_Parameter(BuiltInParameter.ELEM_TYPE_PARAM)
    if p and p.AsValueString():
        typ = p.AsValueString()
    elif type_el is not None:
        typ = getattr(type_el, "Name", "")
    return fam, typ


def instance_name(el):
    # Prefer Mark (often the tag), fall back to the element Name.
    p = el.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)
    if p and p.AsString():
        return p.AsString()
    try:
        return el.Name
    except Exception:
        return ""


def collect():
    rows = []
    for bic, label in CATEGORIES:
        col = (FilteredElementCollector(doc)
               .OfCategory(bic)
               .WhereElementIsNotElementType()
               .ToElements())
        for el in col:
            fam, typ = family_and_type(el)
            rows.append({
                "revit_category": label,
                "family": fam,
                "type": typ,
                "size": param_value(el),
                "name": instance_name(el),
            })
    return rows


def main():
    rows = collect()
    try:
        model_path = doc.PathName
        out_dir = os.path.dirname(model_path) if model_path else os.path.expanduser("~")
    except Exception:
        out_dir = os.path.expanduser("~")
    out_path = os.path.join(out_dir, "revit_components.csv")

    with open(out_path, "wb") as f:  # IronPython 2.7: binary mode for csv
        w = csv.writer(f)
        w.writerow(["revit_category", "family", "type", "size", "name"])
        for r in rows:
            w.writerow([
                _enc(r["revit_category"]), _enc(r["family"]), _enc(r["type"]),
                _enc(r["size"]), _enc(r["name"]),
            ])

    print("Exported %d components to %s" % (len(rows), out_path))

    # Diagnostic: warn about elements whose size came out empty, so a missing
    # size parameter (like 'Atmero') is obvious instead of silently blank.
    blank = {}
    for r in rows:
        if not (r["size"] or "").strip():
            blank[r["family"]] = blank.get(r["family"], 0) + 1
    if blank:
        print("WARNING: %d element(s) had no size value. Add their size parameter "
              "to SIZE_PARAM_NAMES at the top of this script:" % sum(blank.values()))
        for fam, n in sorted(blank.items()):
            print("    %-45s x%d" % (fam, n))


def _enc(s):
    if s is None:
        return ""
    try:
        return s.encode("utf-8")
    except Exception:
        return str(s)


if __name__ == "__main__":
    main()
