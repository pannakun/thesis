# -*- coding: utf-8 -*-
"""Decide which of the three groups each pipe belongs to.

The collector writes every plausible identifier of a pipe (workset, piping
system type, link name, comments, ...) into `PipeRecord.source_values`. This
module then picks the source that actually separates "Model", "EdgeWise19" and
"EdgeWise26" and labels the pipes with it.

Comparison is forgiving: values are lower-cased and stripped of spaces,
underscores, dashes and dots before the alias is looked for as a substring, so
"EDGE_WISE 19", "EdgeWise-19" and "edgewise19" all land in EdgeWise19.

No Revit imports.
"""


def normalise(text):
    if text is None:
        return ""
    try:
        s = unicode(text)          # IronPython 2.7
    except NameError:
        s = str(text)              # CPython 3
    s = s.lower()
    for ch in (" ", "_", "-", ".", "\t"):
        s = s.replace(ch, "")
    return s


def _alias_table(group_names, aliases):
    """[(group, normalised alias), ...] with the longest aliases first.

    Longest-first matters: a value like "EdgeWise26 Model" must not be caught
    by the short alias "model" before "edgewise26" gets a chance.
    """
    table = []
    for group in group_names:
        words = list(aliases.get(group, []))
        if group not in words:
            words.append(group)
        for word in words:
            norm = normalise(word)
            if norm:
                table.append((group, norm))
    table.sort(key=lambda item: -len(item[1]))
    return table


def match_value(value, alias_table):
    """Group name whose alias occurs in `value`, or None."""
    norm = normalise(value)
    if not norm:
        return None
    for group, alias in alias_table:
        if alias in norm:
            return group
    return None


def score_sources(pipes, group_names, aliases, candidates):
    """How well does each source separate the groups?

    Returns a list of dicts sorted best-first. A source is good when it can
    label many pipes AND it distinguishes many different groups.
    """
    alias_table = _alias_table(group_names, aliases)
    scored = []
    for position, source in enumerate(candidates):
        labelled = 0
        groups_hit = set()
        distinct = {}
        for pipe in pipes:
            value = pipe.source_values.get(source)
            if value is None or value == "":
                continue
            distinct[value] = distinct.get(value, 0) + 1
            group = match_value(value, alias_table)
            if group is not None:
                labelled += 1
                groups_hit.add(group)
        scored.append({
            "source": source,
            "labelled": labelled,
            "groups_matched": len(groups_hit),
            "groups": sorted(groups_hit),
            "distinct_values": distinct,
            "priority": position,
        })
    scored.sort(key=lambda s: (-s["groups_matched"], -s["labelled"], s["priority"]))
    return scored


def assign_groups(pipes, cfg):
    """Label every pipe in place. Returns a diagnostics dict."""
    group_names = [cfg["baseline_group"]] + list(cfg["compare_groups"])
    aliases = cfg["group_aliases"]
    alias_table = _alias_table(group_names, aliases)
    requested = cfg.get("group_source") or "auto"

    scored = score_sources(pipes, group_names, aliases,
                           cfg["group_source_candidates"])

    if requested == "auto":
        chosen = scored[0]["source"] if scored and scored[0]["groups_matched"] else None
    else:
        chosen = requested

    counts = {}
    ungrouped = []
    for pipe in pipes:
        group = None
        if chosen is not None:
            group = match_value(pipe.source_values.get(chosen), alias_table)
        pipe.group = group
        if group is None:
            ungrouped.append(pipe)
        else:
            counts[group] = counts.get(group, 0) + 1

    return {
        "requested_source": requested,
        "chosen_source": chosen,
        "counts": counts,
        "unlabelled": len(ungrouped),
        # The pipes themselves, so the caller can name them: a pipe that falls
        # in no group is the usual reason the tool counts fewer pipes than a
        # Revit schedule does.
        "ungrouped": ungrouped,
        "scored_sources": scored,
        "missing_groups": [g for g in group_names if counts.get(g, 0) == 0],
    }


def split_by_group(pipes, group_names):
    buckets = {}
    for name in group_names:
        buckets[name] = []
    for pipe in pipes:
        if pipe.group in buckets:
            buckets[pipe.group].append(pipe)
    return buckets


def ungrouped_text(diag, max_rows=25):
    """Name the pipes that landed in no group, with the value that failed."""
    pipes = diag.get("ungrouped") or []
    if not pipes:
        return ""
    source = diag.get("chosen_source")
    lines = []
    lines.append("{0} pipe(s) matched none of the group names and were left "
                 "out of the comparison.".format(len(pipes)))
    lines.append("Their '{0}' value is shown - add it to GROUP_ALIASES, or "
                 "pick another GROUP_SOURCE:".format(source))
    for pipe in pipes[:max_rows]:
        value = ""
        if source:
            value = pipe.source_values.get(source) or ""
        lines.append("  id {0:<10} {1} = '{2}'".format(
            pipe.label(), source, value))
    if len(pipes) > max_rows:
        lines.append("  ... (+{0} more)".format(len(pipes) - max_rows))
    return "\n".join(lines)


def diagnostics_text(diag, max_values=12):
    """Human readable explanation of the grouping, for the log / output window."""
    lines = []
    lines.append("Group source requested : {0}".format(diag["requested_source"]))
    lines.append("Group source used      : {0}".format(diag["chosen_source"]))
    for group in sorted(diag["counts"].keys()):
        lines.append("  {0:<14} {1} pipes".format(group, diag["counts"][group]))
    if diag["unlabelled"]:
        lines.append("  {0:<14} {1} pipes".format("(ungrouped)", diag["unlabelled"]))
        lines.append("")
        lines.append(ungrouped_text(diag))
    if diag["missing_groups"]:
        lines.append("")
        lines.append("WARNING - no pipes found for: {0}".format(
            ", ".join(diag["missing_groups"])))
        lines.append("Values actually present in the model, per source:")
        for entry in diag["scored_sources"]:
            values = entry["distinct_values"]
            if not values:
                continue
            top = sorted(values.items(), key=lambda kv: -kv[1])[:max_values]
            pretty = ", ".join(["{0} ({1})".format(k, n) for k, n in top])
            lines.append("  {0:<22} {1}".format(entry["source"], pretty))
        lines.append("")
        lines.append("Fix it by setting GROUP_SOURCE and/or GROUP_ALIASES in config.py")
        lines.append('e.g. GROUP_SOURCE = "param:Pipe Source"')
    return "\n".join(lines)
