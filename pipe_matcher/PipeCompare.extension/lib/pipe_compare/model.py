# -*- coding: utf-8 -*-
"""Plain data objects shared by the collector, the matcher and the report.

Deliberately free of Revit imports so the matching engine can run (and be
tested) outside Revit. All lengths are Revit internal units: decimal feet.
"""

from . import vectors as v


class PipeRecord(object):
    """One pipe, reduced to what the comparison needs."""

    __slots__ = (
        "uid", "element_id", "native_id", "doc_title", "is_link", "link_name",
        "group", "source_values",
        "p0", "p1", "direction", "length", "diameter",
        "system_type", "system_name", "level", "type_name", "family_name",
        "comments", "mark", "workset", "is_approx",
    )

    def __init__(self, uid, element_id, p0, p1, length, diameter=0.0):
        self.uid = uid                  # unique across host + links
        self.element_id = element_id    # integer Revit id, for display/CSV
        # Revit's own ElementId object. Kept because rebuilding one from an
        # integer is ambiguous in IronPython: ElementId overloads
        # BuiltInParameter / BuiltInCategory / Int64 are all reachable from a
        # Python int, so DB.ElementId(42) raises "Multiple targets could match".
        self.native_id = None
        self.doc_title = ""
        self.is_link = False
        self.link_name = ""
        self.group = None               # filled in by grouping.assign_groups
        self.source_values = {}         # source name -> raw parameter value
        self.p0 = p0                    # start point, link transform applied
        self.p1 = p1                    # end point
        self.direction = v.unit(v.sub(p1, p0))
        self.length = length            # true curve length, feet
        self.diameter = diameter        # feet
        self.system_type = ""
        self.system_name = ""
        self.level = ""
        self.type_name = ""
        self.family_name = ""
        self.comments = ""
        self.mark = ""
        self.workset = ""
        self.is_approx = False          # True for chord-approximated flex pipe

    def midpoint(self):
        return v.scale(v.add(self.p0, self.p1), 0.5)

    def bbox(self):
        """Axis-aligned bounds of the centre line as (min_xyz, max_xyz)."""
        return (
            (min(self.p0[0], self.p1[0]),
             min(self.p0[1], self.p1[1]),
             min(self.p0[2], self.p1[2])),
            (max(self.p0[0], self.p1[0]),
             max(self.p0[1], self.p1[1]),
             max(self.p0[2], self.p1[2])),
        )

    def label(self):
        if self.is_link:
            return "{0} [{1}]".format(self.element_id, self.link_name)
        return str(self.element_id)

    def __repr__(self):
        return "<PipeRecord {0} group={1} len={2:.3f}ft>".format(
            self.uid, self.group, self.length)


class PairMatch(object):
    """One model pipe <-> one found pipe, with the geometry of the overlap."""

    __slots__ = ("found", "overlap", "interval", "offset", "angle",
                 "diameter_delta", "shared")

    def __init__(self, found, overlap, interval, offset, angle, diameter_delta):
        self.found = found              # the PipeRecord from the EdgeWise group
        self.overlap = overlap          # overlap along the model axis, feet
        self.interval = interval        # (t0, t1) on the model axis, feet
        self.offset = offset            # perpendicular axis distance, feet
        self.angle = angle              # axis angle, degrees
        self.diameter_delta = diameter_delta  # found - model, feet
        self.shared = False             # also matched to another model pipe


class GroupResult(object):
    """Result of comparing one model pipe against one whole group."""

    __slots__ = ("group", "matches", "covered_length", "coverage",
                 "found_total_length", "status", "length_status",
                 "length_delta", "length_delta_ratio", "max_offset",
                 "best_match", "shared_match")

    def __init__(self, group):
        self.group = group
        self.matches = []
        self.covered_length = 0.0       # union of overlaps on the model axis
        self.coverage = 0.0             # covered_length / model length
        self.found_total_length = 0.0   # sum of true lengths of matched pipes
        self.status = "NOT_FOUND"       # FOUND / PARTIAL / NOT_FOUND
        self.length_status = "-"        # EQUAL / SHORTER / LONGER / -
        self.length_delta = 0.0         # found_total_length - model length
        self.length_delta_ratio = 0.0
        self.max_offset = 0.0
        self.best_match = None          # PairMatch with the largest overlap
        self.shared_match = False       # a matched pipe is used by >1 model pipe


class ComparisonRow(object):
    """One model pipe plus its result for every compared group."""

    __slots__ = ("pipe", "results")

    def __init__(self, pipe):
        self.pipe = pipe
        self.results = {}               # group name -> GroupResult
