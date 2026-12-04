# -*- coding: utf-8 -*-
"""Pipe comparison - Dynamo Python Script node (IronPython 2.7 or Python 3).

Paste this into a Python Script node and set the number of inputs to 6:

  IN[0]  Library folder (string)   path to ...\\PipeCompare.extension\\lib
                                   leave empty to auto-search the usual spots
  IN[1]  Group source (string)     "auto" | "workset" | "system_type" |
                                   "system_name" | "link_name" | "comments" |
                                   "param:Your Parameter"
  IN[2]  Axis tolerance (number)   max distance between pipe axes, mm (150)
  IN[3]  Length tolerance (number) difference still called EQUAL, mm (50)
  IN[4]  Write CSV (bool)          True to also write the three CSV files
  IN[5]  Run (bool)                flip to True to execute

OUT is a Dictionary; read it with Dictionary.ValueAtKey. Keys:
  log, summary_headers, summary_rows, summary_text,
  detail_headers, detail_rows, extra_headers, extra_rows,
  csv_files, not_found_elements, length_mismatch_elements,
  not_found_ids, length_mismatch_ids, fragmented_ids

If you would rather not deal with the library path at all, use the single-file
build instead: dist/PipeCompare_Dynamo_standalone.py (see tools/bundle_dynamo.py).
"""

import os
import sys

import clr
clr.AddReference("RevitServices")
from RevitServices.Persistence import DocumentManager

doc = DocumentManager.Instance.CurrentDBDocument


# ---------------------------------------------------------------------------
# Inputs, read defensively so the node also works with fewer inputs wired up
# ---------------------------------------------------------------------------
def arg(index, default=None):
    try:
        value = IN[index]  # noqa: F821  (Dynamo injects IN)
    except Exception:
        return default
    if value is None:
        return default
    return value


lib_path = arg(0, "")
group_source = arg(1, "auto")
axis_tol_mm = arg(2, 150.0)
length_tol_mm = arg(3, 50.0)
write_csv = arg(4, True)
run_it = arg(5, True)


# ---------------------------------------------------------------------------
# Find the library
# ---------------------------------------------------------------------------
DEFAULT_LOCATIONS = [
    os.path.join(os.getenv("APPDATA") or "", "pyRevit", "Extensions",
                 "PipeCompare.extension", "lib"),
    os.path.join(os.getenv("APPDATA") or "", "pyRevit-Master", "extensions",
                 "PipeCompare.extension", "lib"),
    os.path.join(os.getenv("PROGRAMDATA") or "", "PipeCompare",
                 "PipeCompare.extension", "lib"),
    r"C:\PipeCompare\PipeCompare.extension\lib",
]


def resolve_lib_path(given):
    candidates = []
    if given:
        text = str(given)
        candidates.append(text)
        # allow pointing at the extension folder instead of its lib folder
        candidates.append(os.path.join(text, "lib"))
    candidates.extend(DEFAULT_LOCATIONS)
    for candidate in candidates:
        if candidate and os.path.isdir(os.path.join(candidate, "pipe_compare")):
            return candidate
    return None


resolved = resolve_lib_path(lib_path)
if resolved is None:
    OUT = ("pipe_compare library not found. Wire the path to "
           "...\\PipeCompare.extension\\lib into IN[0]. Looked in: " +
           "; ".join([c for c in DEFAULT_LOCATIONS if c]))
elif not run_it:
    OUT = "Set IN[5] (Run) to True. Library found at: " + resolved
else:
    if resolved not in sys.path:
        sys.path.append(resolved)

    from pipe_compare import runner

    overrides = {"group_source": str(group_source) if group_source else "auto"}
    try:
        overrides["axis_offset_tol_ft"] = float(axis_tol_mm) / 304.8
    except (TypeError, ValueError):
        pass
    try:
        overrides["length_tol_ft"] = float(length_tol_mm) / 304.8
    except (TypeError, ValueError):
        pass

    result = runner.run(doc, overrides=overrides, write_csv=bool(write_csv))

    # Wrap the problem pipes as Dynamo elements so they can be coloured or
    # tagged downstream (Element.OverrideColorInView, Element.SetParameter...).
    # `ids` are Revit's own ElementId objects from the collector; never rebuild
    # them from an int, because ElementId(BuiltInParameter/BuiltInCategory/
    # Int64) is ambiguous for a Python integer.
    def to_elements(ids):
        out = []
        try:
            clr.AddReference("RevitNodes")
            import Revit  # noqa: F401
            clr.ImportExtensions(Revit.Elements)
            for eid in ids:
                element = doc.GetElement(eid)
                if element is not None:
                    out.append(element.ToDSType(True))
        except Exception:
            return []
        return out

    problems = result.get("problem_element_ids", {})
    not_found = list(problems.get("not_found_in_any", [])) + \
        list(problems.get("not_found_in_some", []))
    mismatch = list(problems.get("length_mismatch", []))
    int_ids = result.get("problem_ids", {})

    OUT = {
        "log": result["log"],
        "summary_headers": result.get("summary_headers", []),
        "summary_rows": result.get("summary_rows", []),
        "summary_text": result.get("summary_text", ""),
        "detail_headers": result.get("detail_headers", []),
        "detail_rows": result.get("detail_rows", []),
        "extra_headers": result.get("extra_headers", []),
        "extra_rows": result.get("extra_rows", []),
        "csv_files": [[k, v] for k, v in result.get("csv_files", {}).items()],
        # Pipes the comparison never saw - this is what explains a Revit pipe
        # schedule counting more pipes than the tool reports.
        "skipped": [[s["element_id"], s["reason"]]
                    for s in result.get("skipped", [])],
        "ungrouped_ids": [p.element_id for p
                          in (result["diagnostics"].get("ungrouped") or [])],
        "not_found_ids": list(int_ids.get("not_found_in_any", [])) +
                         list(int_ids.get("not_found_in_some", [])),
        "length_mismatch_ids": list(int_ids.get("length_mismatch", [])),
        "fragmented_ids": list(int_ids.get("fragmented", [])),
        "not_found_elements": to_elements(not_found),
        "length_mismatch_elements": to_elements(mismatch),
    }
