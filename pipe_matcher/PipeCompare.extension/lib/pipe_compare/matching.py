# -*- coding: utf-8 -*-
"""The geometric matching engine.

A model pipe and a found (EdgeWise) pipe are treated as the same physical pipe
when all of these hold:

  1. the axes are near parallel          -> angle <= angle_tol_deg
  2. the axes are close                  -> perpendicular offset <= axis_offset_tol
  3. they overlap along the model axis    -> overlap >= overlap_min and
                                             overlap >= ratio * min(len_model, len_found)
  4. optionally, diameters agree          -> require_diameter_match

Point-cloud extraction usually breaks one modelled run into several short
segments, so a model pipe may legitimately match *many* found pipes. Every
qualifying pipe is kept; the overlaps are then unioned on the model axis to get
an honest "how much of this pipe was actually found" coverage figure, which is
what drives the FOUND / PARTIAL / NOT_FOUND status.

No Revit imports: everything here works on PipeRecord objects in feet.
"""

import math

from . import vectors as v
from .model import PairMatch, GroupResult, ComparisonRow


# ---------------------------------------------------------------------------
# Spatial index
# ---------------------------------------------------------------------------
class GridIndex(object):
    """Uniform grid hash over pipe centre lines, so matching is not O(n*m).

    Each pipe is registered in every cell its centre-line bounding box touches.
    Pipes are nearly always axis aligned, so that box hugs the pipe tightly.
    """

    def __init__(self, cell_ft):
        self.cell = float(cell_ft) if cell_ft and cell_ft > 0 else 10.0
        self.cells = {}

    def _keys_for_box(self, box_min, box_max, pad):
        c = self.cell
        ix0 = int(math.floor((box_min[0] - pad) / c))
        iy0 = int(math.floor((box_min[1] - pad) / c))
        iz0 = int(math.floor((box_min[2] - pad) / c))
        ix1 = int(math.floor((box_max[0] + pad) / c))
        iy1 = int(math.floor((box_max[1] + pad) / c))
        iz1 = int(math.floor((box_max[2] + pad) / c))
        keys = []
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                for iz in range(iz0, iz1 + 1):
                    keys.append((ix, iy, iz))
        return keys

    def add(self, pipe):
        box_min, box_max = pipe.bbox()
        for key in self._keys_for_box(box_min, box_max, 0.0):
            bucket = self.cells.get(key)
            if bucket is None:
                self.cells[key] = [pipe]
            else:
                bucket.append(pipe)

    def query(self, pipe, pad):
        """Pipes whose cells touch this pipe's box grown by `pad` feet."""
        box_min, box_max = pipe.bbox()
        seen = set()
        out = []
        for key in self._keys_for_box(box_min, box_max, pad):
            bucket = self.cells.get(key)
            if not bucket:
                continue
            for cand in bucket:
                if cand.uid not in seen:
                    seen.add(cand.uid)
                    out.append(cand)
        return out


def build_index(pipes, cell_ft):
    idx = GridIndex(cell_ft)
    for p in pipes:
        idx.add(p)
    return idx


# ---------------------------------------------------------------------------
# Pair evaluation
# ---------------------------------------------------------------------------
def evaluate_pair(model_pipe, found_pipe, cfg):
    """Return a PairMatch if the two pipes are the same run, else None."""
    if model_pipe.length <= 0.0 or found_pipe.length <= 0.0:
        return None

    u = model_pipe.direction
    angle = v.angle_between_axes_deg(u, found_pipe.direction)
    if angle > cfg["angle_tol_deg"]:
        return None

    # Project the found pipe's endpoints onto the model axis.
    w0 = v.sub(found_pipe.p0, model_pipe.p0)
    w1 = v.sub(found_pipe.p1, model_pipe.p0)
    t0 = v.dot(w0, u)
    t1 = v.dot(w1, u)
    if t1 < t0:
        t0, t1 = t1, t0

    # Clip to the model pipe's own extent -> the overlapping stretch.
    a = max(t0, 0.0)
    b = min(t1, model_pipe.length)
    overlap = b - a
    if overlap <= 0.0:
        return None

    min_len = min(model_pipe.length, found_pipe.length)
    if overlap < cfg["overlap_min_ft"]:
        return None
    if overlap < cfg["overlap_min_ratio"] * min_len:
        return None

    # Perpendicular distance between the axes, averaged over both endpoints so
    # a slightly skewed found pipe is judged on its whole length.
    d0 = v.point_to_axis_distance(found_pipe.p0, model_pipe.p0, u)
    d1 = v.point_to_axis_distance(found_pipe.p1, model_pipe.p0, u)
    offset = 0.5 * (d0 + d1)
    if offset > cfg["axis_offset_tol_ft"]:
        return None

    dia_delta = found_pipe.diameter - model_pipe.diameter
    if cfg["require_diameter_match"] and abs(dia_delta) > cfg["diameter_tol_ft"]:
        return None

    return PairMatch(found_pipe, overlap, (a, b), offset, angle, dia_delta)


def _classify(result, model_length, cfg):
    """Fill in coverage, status and the length verdict of a GroupResult."""
    if not result.matches:
        result.status = "NOT_FOUND"
        result.length_status = "-"
        result.length_delta = -model_length
        result.length_delta_ratio = -1.0 if model_length > 0 else 0.0
        return result

    result.matches.sort(key=lambda m: -m.overlap)
    result.best_match = result.matches[0]
    result.covered_length = v.union_length([m.interval for m in result.matches])
    result.coverage = (result.covered_length / model_length) if model_length > 0 else 0.0
    result.found_total_length = sum([m.found.length for m in result.matches])
    result.max_offset = max([m.offset for m in result.matches])
    result.shared_match = any([m.shared for m in result.matches])

    if result.coverage >= cfg["found_coverage_min"]:
        result.status = "FOUND"
    elif result.coverage >= cfg["partial_coverage_min"]:
        result.status = "PARTIAL"
    else:
        result.status = "NOT_FOUND"

    result.length_delta = result.found_total_length - model_length
    if model_length > 0:
        result.length_delta_ratio = result.length_delta / model_length
    tol = max(cfg["length_tol_ft"], cfg["length_tol_ratio"] * model_length)
    if abs(result.length_delta) <= tol:
        result.length_status = "EQUAL"
    elif result.length_delta < 0:
        result.length_status = "SHORTER"
    else:
        result.length_status = "LONGER"
    return result


# ---------------------------------------------------------------------------
# Group comparison
# ---------------------------------------------------------------------------
def compare(baseline_pipes, groups, cfg, progress=None):
    """Compare every baseline pipe against every group.

    `groups` is an ordered list of (group_name, [PipeRecord, ...]).
    `progress` is an optional callable(done, total, group_name) for a UI bar.
    Returns (rows, extras) where
      rows   - list of ComparisonRow, one per baseline pipe
      extras - dict group name -> list of PipeRecord that matched no model pipe
    """
    rows = [ComparisonRow(p) for p in baseline_pipes]
    extras = {}
    pad = cfg["axis_offset_tol_ft"]
    total = len(rows) * max(len(groups), 1)
    done = 0

    for group_name, group_pipes in groups:
        index = build_index(group_pipes, cfg["grid_cell_ft"])
        # uid -> how many model pipes claimed it, used for the SHARED flag and
        # to find the leftovers (false positives / pipes absent from the model).
        claim_count = {}

        for row in rows:
            done += 1
            if progress is not None and (done % 50 == 0 or done == total):
                progress(done, total, group_name)
            model_pipe = row.pipe
            result = GroupResult(group_name)
            for cand in index.query(model_pipe, pad):
                match = evaluate_pair(model_pipe, cand, cfg)
                if match is not None:
                    result.matches.append(match)
                    claim_count[cand.uid] = claim_count.get(cand.uid, 0) + 1
            row.results[group_name] = result

        # Second pass: now that all claims are known, flag shared pipes and
        # re-classify (status/coverage do not depend on sharing, but the flag
        # does, and callers want it on the row).
        for row in rows:
            result = row.results[group_name]
            for match in result.matches:
                if claim_count.get(match.found.uid, 0) > 1:
                    match.shared = True
            _classify(result, row.pipe.length, cfg)

        extras[group_name] = [p for p in group_pipes
                              if claim_count.get(p.uid, 0) == 0]

    return rows, extras


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
def summarise(rows, extras, groups, cfg):
    """Per-group totals: how many pipes were found, and do the lengths agree."""
    model_count = len(rows)
    model_length = sum([r.pipe.length for r in rows])
    summary = {
        "model_pipe_count": model_count,
        "model_total_length": model_length,
        "groups": [],
    }

    for group_name, group_pipes in groups:
        found = partial = missing = 0
        equal = shorter = longer = 0
        fragmented = 0
        shared = 0
        dia_mismatch = 0
        matched_length = 0.0
        covered_length = 0.0
        abs_delta_sum = 0.0
        offsets = []

        for row in rows:
            res = row.results.get(group_name)
            if res is None:
                continue
            if res.status == "FOUND":
                found += 1
            elif res.status == "PARTIAL":
                partial += 1
            else:
                missing += 1
            if res.matches:
                matched_length += res.found_total_length
                covered_length += res.covered_length
                abs_delta_sum += abs(res.length_delta)
                offsets.append(res.max_offset)
                if len(res.matches) > 1:
                    fragmented += 1
                if res.shared_match:
                    shared += 1
                if res.best_match is not None and \
                        abs(res.best_match.diameter_delta) > cfg["diameter_tol_ft"]:
                    dia_mismatch += 1
            if res.length_status == "EQUAL":
                equal += 1
            elif res.length_status == "SHORTER":
                shorter += 1
            elif res.length_status == "LONGER":
                longer += 1

        detected = found + partial
        group_total_length = sum([p.length for p in group_pipes])
        extra_list = extras.get(group_name, [])
        summary["groups"].append({
            "group": group_name,
            "group_pipe_count": len(group_pipes),
            "group_total_length": group_total_length,
            "found": found,
            "partial": partial,
            "not_found": missing,
            "detected": detected,
            "detection_rate": (float(detected) / model_count) if model_count else 0.0,
            "length_equal": equal,
            "length_shorter": shorter,
            "length_longer": longer,
            "length_equal_rate": (float(equal) / detected) if detected else 0.0,
            "matched_length": matched_length,
            "covered_length": covered_length,
            "coverage_rate": (covered_length / model_length) if model_length else 0.0,
            "mean_abs_length_delta": (abs_delta_sum / detected) if detected else 0.0,
            "mean_max_offset": (sum(offsets) / len(offsets)) if offsets else 0.0,
            "fragmented": fragmented,
            "shared_matches": shared,
            "diameter_mismatch": dia_mismatch,
            "extra_pipes": len(extra_list),
            "extra_length": sum([p.length for p in extra_list]),
        })

    return summary
