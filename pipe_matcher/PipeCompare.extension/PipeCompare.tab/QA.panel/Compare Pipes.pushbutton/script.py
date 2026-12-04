# -*- coding: utf-8 -*-
"""Compare the modelled pipes against the EdgeWise point-cloud exports.

For every pipe of the baseline group (default "Model") the tool reports
whether EdgeWise19 / EdgeWise26 found a pipe in the same place, how long that
pipe is, and whether the two lengths agree. Results are printed here and
written to three CSV files.

Tolerances and group names live in lib/pipe_compare/config.py.
"""

__title__ = "Compare\nPipes"
__author__ = "pipe_compare"
__doc__ = ("Match EdgeWise19 / EdgeWise26 pipes to the modelled pipes by "
           "location and compare their lengths.\n\n"
           "Shift-click to pick the group source and the tolerances.")

from System.Collections.Generic import List

from pyrevit import revit, script, forms, DB

from pipe_compare import runner


doc = revit.doc
uidoc = revit.uidoc
output = script.get_output()
output.set_width(1200)


# ---------------------------------------------------------------------------
# Optional shift-click configuration
# ---------------------------------------------------------------------------
def ask_overrides():
    """Shift-click: let the user adjust the few settings that matter most."""
    overrides = {}
    source = forms.ask_for_string(
        default="auto",
        prompt=("Which parameter carries the group name?\n"
                "auto | workset | system_type | system_name | link_name | "
                "comments | param:Your Parameter"),
        title="Group source")
    if source:
        overrides["group_source"] = source.strip()

    tolerance = forms.ask_for_string(
        default="150",
        prompt="Max distance between pipe axes to count as the same pipe [mm]",
        title="Search tolerance")
    try:
        overrides["axis_offset_tol_ft"] = float(tolerance) / 304.8
    except (TypeError, ValueError):
        pass

    length_tol = forms.ask_for_string(
        default="50",
        prompt="Length difference still counted as EQUAL [mm]",
        title="Length tolerance")
    try:
        overrides["length_tol_ft"] = float(length_tol) / 304.8
    except (TypeError, ValueError):
        pass

    return overrides


overrides = ask_overrides() if __shiftclick__ else {}  # noqa: F821


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
with forms.ProgressBar(title="Comparing pipes - {value}/{max_value}",
                       cancellable=True) as progress_bar:

    def report_progress(done, total, group_name):
        if progress_bar.cancelled:
            raise SystemExit("Cancelled by the user.")
        progress_bar.update_progress(done, total)

    result = runner.run(doc, overrides=overrides, progress=report_progress)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
output.print_md("# Pipe comparison")
output.print_md("```\n{0}\n```".format("\n".join(result["log"])))

if not result["ok"]:
    output.print_md("## Nothing to compare")
    output.print_md(
        "No pipe ended up in the baseline group **{0}**. The log above lists "
        "the values that *are* present in the model - copy the right one into "
        "`GROUP_SOURCE` / `GROUP_ALIASES` in `lib/pipe_compare/config.py`, or "
        "shift-click this button to set the source for a single run."
        .format(result["baseline_group"]))
    script.exit()

baseline = result["baseline_group"]
compare_groups = result["compare_groups"]

output.print_md("## Summary")
output.print_table(table_data=result["summary_rows"],
                   title="{0} vs {1}".format(baseline, " / ".join(compare_groups)),
                   columns=result["summary_headers"])

output.print_md("```\n{0}\n```".format(result["summary_text"]))

# --- pipes that never entered the comparison ------------------------------
# This is what explains a Revit pipe schedule showing more pipes than the
# tool does, so it is named explicitly rather than buried in the log.
skipped = [s for s in result["skipped"] if not s["is_link"]]
ungrouped = [p for p in (result["diagnostics"].get("ungrouped") or [])
             if not p.is_link]
if skipped or ungrouped:
    output.print_md("## Pipes not compared")
    if skipped:
        output.print_md(
            "**{0} pipe(s) have no usable geometry.** Zero length, or no "
            "location curve at all:".format(len(skipped)))
        for entry in skipped:
            output.print_md("- {0} - {1}".format(
                output.linkify(entry["native_id"]), entry["reason"]))
    if ungrouped:
        source = result["diagnostics"].get("chosen_source")
        output.print_md(
            "**{0} pipe(s) matched none of the group names**, read from "
            "`{1}`. Add the value to `GROUP_ALIASES` in `config.py` to "
            "include them:".format(len(ungrouped), source))
        for pipe in ungrouped[:40]:
            value = pipe.source_values.get(source) or "(empty)"
            output.print_md("- {0} - {1} = `{2}`".format(
                output.linkify(pipe.native_id), source, value))
        if len(ungrouped) > 40:
            output.print_md("- ... (+{0} more, see the log above)".format(
                len(ungrouped) - 40))

# --- the per-pipe table ----------------------------------------------------
max_rows = result["config"]["max_table_rows"]
detail_rows = result["detail_rows"]
output.print_md("## Pipe by pipe")
if len(detail_rows) > max_rows:
    output.print_md(
        "_Showing the first {0} of {1} pipes - the CSV holds all of them._"
        .format(max_rows, len(detail_rows)))
output.print_table(table_data=detail_rows[:max_rows],
                   title="Model pipes",
                   columns=result["detail_headers"])

# --- pipes EdgeWise found that the model does not have ---------------------
extra_rows = result["extra_rows"]
if extra_rows:
    output.print_md("## Found pipes with no counterpart in the model")
    output.print_md(
        "_These are EdgeWise pipes that matched no model pipe: either the "
        "model is missing something, or the extraction produced noise._")
    output.print_table(table_data=extra_rows[:max_rows],
                       title="Unmatched EdgeWise pipes",
                       columns=result["extra_headers"])

# --- clickable problem lists ----------------------------------------------
# These are Revit's own ElementId objects, straight from the collector. Do not
# rebuild them with DB.ElementId(some_int): in Revit 2024+ the constructor
# overloads BuiltInParameter / BuiltInCategory / Int64 are all reachable from a
# Python int, and IronPython throws "Multiple targets could match".
problems = result["problem_element_ids"]
labels = [
    ("not_found_in_any", "Model pipes found by neither EdgeWise run"),
    ("not_found_in_some", "Model pipes missing from one EdgeWise run"),
    ("length_mismatch", "Model pipes whose matched length differs"),
    ("fragmented", "Model pipes matched by several found segments"),
]
MAX_LINKS = 60

output.print_md("## Problem pipes")
for key, label in labels:
    ids = problems.get(key, [])
    if not ids:
        output.print_md("- {0}: **0**".format(label))
        continue
    links = " ".join([output.linkify(eid) for eid in ids[:MAX_LINKS]])
    more = ""
    if len(ids) > MAX_LINKS:
        more = " (+{0} more, see the CSV)".format(len(ids) - MAX_LINKS)
    output.print_md("- {0}: **{1}**{2}<br/>{3}".format(
        label, len(ids), more, links))

# --- CSV -------------------------------------------------------------------
if result["csv_files"]:
    output.print_md("## Files")
    for kind in ("summary", "detail", "extra"):
        path = result["csv_files"].get(kind)
        if path:
            output.print_md("- {0}: `{1}`".format(kind, path))


# ---------------------------------------------------------------------------
# Offer to select the problem pipes in Revit
# ---------------------------------------------------------------------------
selectable = [(label, key) for key, label in labels if problems.get(key)]
if selectable:
    options = [label for label, _ in selectable] + ["Select nothing"]
    # Pass `title` explicitly: without it pyRevit looks up its themed default
    # window title and logs a "Missing WPF resource key" warning on versions
    # where that resource is absent.
    choice = forms.CommandSwitchWindow.show(
        options,
        title="Pipe comparison",
        message="Select problem pipes in the model?")
    for label, key in selectable:
        if choice == label:
            ids = problems[key]
            id_list = List[DB.ElementId](ids)
            uidoc.Selection.SetElementIds(id_list)
            output.print_md("Selected {0} pipes.".format(len(ids)))
            break
