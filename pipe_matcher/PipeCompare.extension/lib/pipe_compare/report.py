# -*- coding: utf-8 -*-
"""Turn the comparison result into tables, CSV files and a readable summary.

No Revit imports: the host script hands over the already-computed rows.
"""

import os
import codecs
import datetime

from . import units


# ---------------------------------------------------------------------------
# Detail table: one row per model pipe
# ---------------------------------------------------------------------------
BASE_HEADERS = [
    "Model Id", "Source Doc", "System Type", "System Name", "Level",
    "Pipe Type", "Diameter", "Model Length",
    "Start X", "Start Y", "Start Z", "End X", "End Y", "End Z",
]

GROUP_HEADER_SUFFIXES = [
    "Status",          # FOUND / PARTIAL / NOT_FOUND
    "Matched Pipes",   # how many found segments make up this run
    "Found Length",    # sum of the true lengths of those segments
    "Covered Length",  # union of their overlap on the model pipe
    "Coverage %",
    "Length Delta",    # found - model
    "Length Delta %",
    "Length Check",    # EQUAL / SHORTER / LONGER
    "Max Offset",
    "Diameter Delta",
    "Flags",
    "Matched Ids",
]


def detail_headers(group_names, unit_suffix):
    headers = []
    for header in BASE_HEADERS:
        if header in ("Diameter", "Model Length") or header.startswith(("Start", "End")):
            headers.append("{0} [{1}]".format(header, unit_suffix))
        else:
            headers.append(header)
    for group in group_names:
        for suffix in GROUP_HEADER_SUFFIXES:
            if suffix in ("Found Length", "Covered Length", "Length Delta",
                          "Max Offset", "Diameter Delta"):
                headers.append("{0} {1} [{2}]".format(group, suffix, unit_suffix))
            else:
                headers.append("{0} {1}".format(group, suffix))
    return headers


def _flags(pipe, result):
    flags = []
    if len(result.matches) > 1:
        flags.append("FRAGMENTED")
    if result.shared_match:
        flags.append("SHARED")
    if pipe.is_approx:
        flags.append("CURVED")
    return "|".join(flags)


def detail_rows(rows, group_names, cfg):
    unit = cfg["output_unit"]
    digits = cfg["round_digits"]
    dia_tol = cfg["diameter_tol_ft"]

    def L(value):
        return units.from_feet(value, unit, digits)

    out = []
    for row in rows:
        pipe = row.pipe
        record = [
            pipe.label(),
            pipe.doc_title,
            pipe.system_type,
            pipe.system_name,
            pipe.level,
            pipe.type_name,
            L(pipe.diameter),
            L(pipe.length),
            L(pipe.p0[0]), L(pipe.p0[1]), L(pipe.p0[2]),
            L(pipe.p1[0]), L(pipe.p1[1]), L(pipe.p1[2]),
        ]
        for group in group_names:
            result = row.results.get(group)
            if result is None or not result.matches:
                record.extend([
                    "NOT_FOUND", 0, 0.0, 0.0, 0.0,
                    L(-pipe.length), -100.0, "-", "", "", "", "",
                ])
                continue
            flags = _flags(pipe, result)
            best = result.best_match
            dia_delta = best.diameter_delta if best is not None else 0.0
            if abs(dia_delta) > dia_tol:
                flags = (flags + "|DIAMETER") if flags else "DIAMETER"
            record.extend([
                result.status,
                len(result.matches),
                L(result.found_total_length),
                L(result.covered_length),
                round(result.coverage * 100.0, 1),
                L(result.length_delta),
                round(result.length_delta_ratio * 100.0, 1),
                result.length_status,
                L(result.max_offset),
                L(dia_delta),
                flags,
                " ".join([m.found.label() for m in result.matches]),
            ])
        out.append(record)
    return out


# ---------------------------------------------------------------------------
# Extra pipes: found by EdgeWise, matching nothing in the model
# ---------------------------------------------------------------------------
EXTRA_HEADERS = ["Group", "Pipe Id", "Source Doc", "System Type", "Level",
                 "Diameter", "Length", "Mid X", "Mid Y", "Mid Z"]


def extra_headers(unit_suffix):
    return [h if h not in ("Diameter", "Length") and not h.startswith("Mid")
            else "{0} [{1}]".format(h, unit_suffix) for h in EXTRA_HEADERS]


def extra_rows(extras, group_names, cfg):
    unit = cfg["output_unit"]
    digits = cfg["round_digits"]
    out = []
    for group in group_names:
        for pipe in extras.get(group, []):
            mid = pipe.midpoint()
            out.append([
                group,
                pipe.label(),
                pipe.doc_title,
                pipe.system_type,
                pipe.level,
                units.from_feet(pipe.diameter, unit, digits),
                units.from_feet(pipe.length, unit, digits),
                units.from_feet(mid[0], unit, digits),
                units.from_feet(mid[1], unit, digits),
                units.from_feet(mid[2], unit, digits),
            ])
    return out


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
SUMMARY_HEADERS = ["Metric"]


def summary_table(summary, cfg):
    """(headers, rows) of a metric-per-row, group-per-column table."""
    unit = cfg["output_unit"]
    suffix = units.suffix(unit)
    digits = cfg["round_digits"]
    groups = summary["groups"]

    def L(value):
        return units.from_feet(value, unit, digits)

    def pct(value):
        return round(value * 100.0, 1)

    metrics = [
        ("Pipes in group", lambda g: g["group_pipe_count"]),
        ("Total length in group [{0}]".format(suffix),
         lambda g: L(g["group_total_length"])),
        ("Model pipes FOUND", lambda g: g["found"]),
        ("Model pipes PARTIAL", lambda g: g["partial"]),
        ("Model pipes NOT FOUND", lambda g: g["not_found"]),
        ("Detection rate %", lambda g: pct(g["detection_rate"])),
        ("Length EQUAL", lambda g: g["length_equal"]),
        ("Length SHORTER", lambda g: g["length_shorter"]),
        ("Length LONGER", lambda g: g["length_longer"]),
        ("Length match rate % (of detected)",
         lambda g: pct(g["length_equal_rate"])),
        ("Matched length total [{0}]".format(suffix),
         lambda g: L(g["matched_length"])),
        ("Covered model length [{0}]".format(suffix),
         lambda g: L(g["covered_length"])),
        ("Model length coverage %", lambda g: pct(g["coverage_rate"])),
        ("Mean abs length delta [{0}]".format(suffix),
         lambda g: L(g["mean_abs_length_delta"])),
        ("Mean max axis offset [{0}]".format(suffix),
         lambda g: L(g["mean_max_offset"])),
        ("Fragmented matches", lambda g: g["fragmented"]),
        ("Shared matches", lambda g: g["shared_matches"]),
        ("Diameter mismatches", lambda g: g["diameter_mismatch"]),
        ("Extra pipes (not in model)", lambda g: g["extra_pipes"]),
        ("Extra pipe length [{0}]".format(suffix),
         lambda g: L(g["extra_length"])),
    ]

    headers = ["Metric"] + [g["group"] for g in groups]
    rows = []
    for name, getter in metrics:
        rows.append([name] + [getter(g) for g in groups])
    return headers, rows


def summary_text(summary, cfg, baseline_group):
    unit = cfg["output_unit"]
    suffix = units.suffix(unit)
    digits = cfg["round_digits"]
    lines = []
    lines.append("{0}: {1} pipes, {2} {3} total".format(
        baseline_group,
        summary["model_pipe_count"],
        units.from_feet(summary["model_total_length"], unit, digits),
        suffix))
    for g in summary["groups"]:
        lines.append("")
        lines.append("{0}".format(g["group"]))
        lines.append("  found {0} / partial {1} / missing {2}  ({3}% detected)".format(
            g["found"], g["partial"], g["not_found"],
            round(g["detection_rate"] * 100.0, 1)))
        lines.append("  length equal {0}, shorter {1}, longer {2}".format(
            g["length_equal"], g["length_shorter"], g["length_longer"]))
        lines.append("  model length covered {0}%, mean abs length delta {1} {2}".format(
            round(g["coverage_rate"] * 100.0, 1),
            units.from_feet(g["mean_abs_length_delta"], unit, digits), suffix))
        lines.append("  extra pipes not in the model: {0} ({1} {2})".format(
            g["extra_pipes"],
            units.from_feet(g["extra_length"], unit, digits), suffix))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------
def _csv_cell(value, delimiter):
    if value is None:
        return ""
    try:
        text = unicode(value)      # IronPython 2.7
    except NameError:
        text = str(value)          # CPython 3
    if delimiter in text or '"' in text or "\n" in text or "\r" in text:
        text = '"' + text.replace('"', '""') + '"'
    return text


def write_csv(path, headers, rows, delimiter=","):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    handle = codecs.open(path, "w", encoding="utf-8-sig")
    try:
        handle.write(delimiter.join([_csv_cell(h, delimiter) for h in headers]))
        handle.write("\r\n")
        for row in rows:
            handle.write(delimiter.join([_csv_cell(c, delimiter) for c in row]))
            handle.write("\r\n")
    finally:
        handle.close()
    return path


def resolve_output_folder(cfg, model_path=None):
    """Config folder, else next to the .rvt, else the Desktop, else temp."""
    folder = cfg.get("output_folder") or ""
    if folder:
        return folder
    if model_path:
        candidate = os.path.dirname(model_path)
        if candidate and os.path.isdir(candidate):
            return candidate
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if os.path.isdir(desktop):
        return desktop
    import tempfile
    return tempfile.gettempdir()


def timestamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def file_stem(model_title):
    safe = "".join([c if (c.isalnum() or c in "-_") else "_"
                    for c in (model_title or "model")])
    return "PipeCompare_{0}_{1}".format(safe, timestamp())
