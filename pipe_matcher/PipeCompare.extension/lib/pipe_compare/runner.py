# -*- coding: utf-8 -*-
"""One call that does the whole job, shared by the pyRevit button and Dynamo.

    from pipe_compare import runner
    result = runner.run(doc)

`result` is a dict holding the raw objects (rows / extras / summary) plus
ready-made tables, CSV paths and the element ids of every problem pipe.
"""

from . import config as default_config
from . import collect, grouping, matching, report, units


def build_config(overrides=None):
    cfg = default_config.as_dict()
    if overrides:
        cfg.update(overrides)
    return cfg


def run(doc, overrides=None, write_csv=None, progress=None):
    cfg = build_config(overrides)
    if write_csv is not None:
        cfg["write_csv"] = bool(write_csv)

    baseline = cfg["baseline_group"]
    compare_groups = list(cfg["compare_groups"])
    group_names = [baseline] + compare_groups

    log = []

    # 1. collect -------------------------------------------------------------
    pipes, collect_log, skipped = collect.collect_pipes(doc, cfg)
    log.extend(collect_log)

    # 2. group ---------------------------------------------------------------
    diagnostics = grouping.assign_groups(pipes, cfg)
    log.append("")
    log.append(grouping.diagnostics_text(diagnostics))

    buckets = grouping.split_by_group(pipes, group_names)
    baseline_pipes = buckets.get(baseline, [])

    # 3. reconciliation ------------------------------------------------------
    # Lets you tie the numbers to a Revit pipe schedule: the schedule counts
    # every element of the Pipes category, this tool compares the subset that
    # has usable geometry and a recognised group name.
    log.append("")
    log.extend(reconciliation_lines(pipes, skipped, buckets, group_names,
                                    diagnostics))

    result = {
        "config": cfg,
        "baseline_group": baseline,
        "group_names": group_names,
        "compare_groups": compare_groups,
        "pipes": pipes,
        "skipped": skipped,
        "buckets": buckets,
        "diagnostics": diagnostics,
        "log": log,
        "rows": [],
        "extras": {},
        "summary": None,
        "csv_files": {},
        "problem_records": {},
        "problem_ids": {},
        "problem_element_ids": {},
        "ok": False,
    }

    if not baseline_pipes:
        log.append("")
        log.append("ABORTED - no pipes landed in the baseline group '{0}'.".format(
            baseline))
        return result

    groups = [(name, buckets.get(name, [])) for name in compare_groups]
    for name, group_pipes in groups:
        if not group_pipes:
            log.append("NOTE - group '{0}' is empty; every model pipe will "
                       "report NOT_FOUND for it.".format(name))

    # 3. compare -------------------------------------------------------------
    rows, extras = matching.compare(baseline_pipes, groups, cfg,
                                    progress=progress)
    summary = matching.summarise(rows, extras, groups, cfg)
    result["rows"] = rows
    result["extras"] = extras
    result["summary"] = summary

    # 4. tables --------------------------------------------------------------
    unit_suffix = units.suffix(cfg["output_unit"])
    result["detail_headers"] = report.detail_headers(compare_groups, unit_suffix)
    result["detail_rows"] = report.detail_rows(rows, compare_groups, cfg)
    result["extra_headers"] = report.extra_headers(unit_suffix)
    result["extra_rows"] = report.extra_rows(extras, compare_groups, cfg)
    sum_headers, sum_rows = report.summary_table(summary, cfg)
    result["summary_headers"] = sum_headers
    result["summary_rows"] = sum_rows
    result["summary_text"] = report.summary_text(summary, cfg, baseline)

    # 5. problem pipes, so the host can select or colour them -----------------
    problem_records = collect_problem_records(rows, compare_groups)
    result["problem_records"] = problem_records
    result["problem_ids"] = dict([
        (key, [r.element_id for r in records])
        for key, records in problem_records.items()])
    # Revit's own ElementId objects - use these for selection and linkify,
    # never DB.ElementId(an_int).
    result["problem_element_ids"] = dict([
        (key, [r.native_id for r in records if r.native_id is not None])
        for key, records in problem_records.items()])

    # 6. CSV -----------------------------------------------------------------
    if cfg["write_csv"]:
        result["csv_files"] = write_reports(doc, result)

    result["ok"] = True
    return result


def reconciliation_lines(pipes, skipped, buckets, group_names, diagnostics):
    """Account for every element of the Pipes category, host document only.

    A Revit pipe schedule counts category elements; this tool compares the ones
    with usable geometry and a recognised group name. Printing the difference
    explicitly means a schedule showing 98 and a tool showing 95 is a question
    with an answer in the log, not a mystery.
    """
    host_pipes = [p for p in pipes if not p.is_link]
    host_skipped = [s for s in skipped if not s["is_link"]]
    host_ungrouped = [p for p in (diagnostics.get("ungrouped") or [])
                      if not p.is_link]
    total = len(host_pipes) + len(host_skipped)

    lines = []
    lines.append("Reconciliation, host model only "
                 "(compare with a Revit pipe schedule):")
    lines.append("  {0:>5}  pipes in the Pipes category".format(total))
    lines.append("  {0:>5}  skipped, no usable geometry".format(
        len(host_skipped)))
    lines.append("  {0:>5}  in no recognised group".format(len(host_ungrouped)))
    for name in group_names:
        in_group = len([p for p in buckets.get(name, []) if not p.is_link])
        lines.append("  {0:>5}  in group {1}".format(in_group, name))

    linked = len(pipes) - len(host_pipes)
    if linked:
        lines.append("  {0:>5}  more from linked models (not in a host "
                     "schedule)".format(linked))
    if len(host_skipped) or len(host_ungrouped):
        lines.append("A Revit schedule counts the first number. The difference "
                     "is the two lines above it, both listed by id.")
    return lines


PROBLEM_KEYS = ("not_found_in_any", "not_found_in_some",
                "length_mismatch", "fragmented")


def collect_problem_records(rows, compare_groups):
    """Pipes (host document only) grouped by what is wrong with them.

    Link pipes are left out because they cannot be selected in the host.
    """
    out = {}
    for key in PROBLEM_KEYS:
        out[key] = []
    seen = {}
    for key in PROBLEM_KEYS:
        seen[key] = set()

    def remember(key, pipe):
        if pipe.uid not in seen[key]:
            seen[key].add(pipe.uid)
            out[key].append(pipe)

    for row in rows:
        pipe = row.pipe
        if pipe.is_link:
            continue
        statuses = [row.results[g].status for g in compare_groups
                    if g in row.results]
        if statuses and all([s == "NOT_FOUND" for s in statuses]):
            remember("not_found_in_any", pipe)
        elif "NOT_FOUND" in statuses:
            remember("not_found_in_some", pipe)
        for group in compare_groups:
            result = row.results.get(group)
            if result is None:
                continue
            if result.length_status in ("SHORTER", "LONGER"):
                remember("length_mismatch", pipe)
            if len(result.matches) > 1:
                remember("fragmented", pipe)
    return out


def write_reports(doc, result):
    """Write the three CSV files; returns {kind: path}."""
    cfg = result["config"]
    model_path = ""
    try:
        model_path = doc.PathName
    except Exception:
        model_path = ""
    folder = report.resolve_output_folder(cfg, model_path)
    stem = report.file_stem(getattr(doc, "Title", "model"))
    delimiter = cfg["csv_delimiter"]

    paths = {}
    paths["detail"] = report.write_csv(
        _join(folder, stem + "_detail.csv"),
        result["detail_headers"], result["detail_rows"], delimiter)
    paths["summary"] = report.write_csv(
        _join(folder, stem + "_summary.csv"),
        result["summary_headers"], result["summary_rows"], delimiter)
    paths["extra"] = report.write_csv(
        _join(folder, stem + "_extra_pipes.csv"),
        result["extra_headers"], result["extra_rows"], delimiter)
    return paths


def _join(folder, name):
    import os
    return os.path.join(folder, name)
