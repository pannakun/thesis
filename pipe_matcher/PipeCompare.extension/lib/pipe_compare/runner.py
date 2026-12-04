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
    pipes, collect_log = collect.collect_pipes(doc, cfg)
    log.extend(collect_log)

    # 2. group ---------------------------------------------------------------
    diagnostics = grouping.assign_groups(pipes, cfg)
    log.append("")
    log.append(grouping.diagnostics_text(diagnostics))

    buckets = grouping.split_by_group(pipes, group_names)
    baseline_pipes = buckets.get(baseline, [])

    result = {
        "config": cfg,
        "baseline_group": baseline,
        "group_names": group_names,
        "compare_groups": compare_groups,
        "pipes": pipes,
        "buckets": buckets,
        "diagnostics": diagnostics,
        "log": log,
        "rows": [],
        "extras": {},
        "summary": None,
        "csv_files": {},
        "problem_ids": {},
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
    result["problem_ids"] = collect_problem_ids(rows, compare_groups)

    # 6. CSV -----------------------------------------------------------------
    if cfg["write_csv"]:
        result["csv_files"] = write_reports(doc, result)

    result["ok"] = True
    return result


def collect_problem_ids(rows, compare_groups):
    """Element ids (host-document pipes only) grouped by what is wrong.

    Link pipes are excluded because their ids are not selectable in the host.
    """
    out = {
        "not_found_in_any": [],
        "not_found_in_some": [],
        "length_mismatch": [],
        "fragmented": [],
    }
    for row in rows:
        pipe = row.pipe
        if pipe.is_link:
            continue
        statuses = [row.results[g].status for g in compare_groups
                    if g in row.results]
        if statuses and all([s == "NOT_FOUND" for s in statuses]):
            out["not_found_in_any"].append(pipe.element_id)
        elif "NOT_FOUND" in statuses:
            out["not_found_in_some"].append(pipe.element_id)
        for group in compare_groups:
            result = row.results.get(group)
            if result is None:
                continue
            if result.length_status in ("SHORTER", "LONGER"):
                if pipe.element_id not in out["length_mismatch"]:
                    out["length_mismatch"].append(pipe.element_id)
            if len(result.matches) > 1:
                if pipe.element_id not in out["fragmented"]:
                    out["fragmented"].append(pipe.element_id)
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
