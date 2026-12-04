# -*- coding: utf-8 -*-
"""All user-tunable settings live here.

Every distance is given in MILLIMETRES, every angle in DEGREES. The code
converts to Revit internal units (decimal feet) on its own.
"""

MM_PER_FT = 304.8


# ---------------------------------------------------------------------------
# 1. The three groups
# ---------------------------------------------------------------------------
# BASELINE is the "truth" you compare against; every other group is compared
# to it. Spelling does not have to be exact: matching ignores case, spaces,
# underscores and dashes, so "edge wise 19" still lands in "EdgeWise19".
BASELINE_GROUP = "Model"
COMPARE_GROUPS = ["EdgeWise19", "EdgeWise26"]

# Extra spellings that should map onto a group. Keep the group name itself in
# the list - it is checked as a substring of the parameter value.
GROUP_ALIASES = {
    "Model": ["Model", "Design", "AsDesigned"],
    "EdgeWise19": ["EdgeWise19", "EW19", "EdgeWise2019"],
    "EdgeWise26": ["EdgeWise26", "EW26", "EdgeWise2026"],
}

# Where the group name is written in your model.
#   "auto"  -> scan all sources below and use the one that best separates the
#              three groups (recommended for the first run; the log tells you
#              which source won, so you can pin it afterwards).
# Pin it to any single source for speed and predictability, e.g.
#   GROUP_SOURCE = "workset"
#   GROUP_SOURCE = "system_type"
#   GROUP_SOURCE = "param:Pipe Source"      <- any instance/type parameter
GROUP_SOURCE = "auto"

# Candidate sources, in priority order (used by "auto", and shown in the
# diagnostics when nothing matches).
GROUP_SOURCE_CANDIDATES = [
    "workset",
    "system_type",
    "system_name",
    "system_classification",
    "design_option",
    "link_name",
    "phase_created",
    "comments",
    "mark",
    "type_name",
    "family_name",
    "level",
    # "param:Pipe Source",
]


# ---------------------------------------------------------------------------
# 2. What to collect
# ---------------------------------------------------------------------------
INCLUDE_LINKS = True        # also read pipes from loaded Revit links
INCLUDE_FLEX_PIPES = False  # flex pipes are approximated by their chord
MIN_PIPE_LENGTH_MM = 10.0   # ignore slivers shorter than this


# ---------------------------------------------------------------------------
# 3. Matching tolerances - this is what you will actually tune
# ---------------------------------------------------------------------------
# Two pipes are a candidate pair when they are near-parallel, their axes are
# close, and they overlap when projected on each other.
ANGLE_TOL_DEG = 7.0          # max angle between the two pipe axes
AXIS_OFFSET_TOL_MM = 150.0   # max perpendicular distance between the axes
OVERLAP_MIN_MM = 50.0        # min absolute overlap along the model axis
OVERLAP_MIN_RATIO = 0.25     # min overlap / min(model length, found length)

# Diameter: reported always. Set REQUIRE_DIAMETER_MATCH = True to also reject
# pairs whose diameters differ by more than the tolerance.
DIAMETER_TOL_MM = 25.0
REQUIRE_DIAMETER_MATCH = False

# How much of a model pipe must be covered before it counts as "found".
FOUND_COVERAGE_MIN = 0.50    # >= 50 % covered  -> FOUND
PARTIAL_COVERAGE_MIN = 0.05  # >=  5 % covered  -> PARTIAL, below that NOT_FOUND

# When is a length "the same"? The larger of the two tolerances wins.
LENGTH_TOL_MM = 50.0
LENGTH_TOL_RATIO = 0.02      # 2 %

# Spatial index cell size in FEET. Bigger = fewer cells but more candidates.
GRID_CELL_FT = 10.0


# ---------------------------------------------------------------------------
# 4. Output
# ---------------------------------------------------------------------------
OUTPUT_UNIT = "mm"           # "mm", "m", "ft" or "in" - used for every length
ROUND_DIGITS = 1
OUTPUT_FOLDER = ""           # "" -> next to the .rvt file, else the Desktop
CSV_DELIMITER = ","          # use ";" if your Excel is on a comma-decimal locale
WRITE_CSV = True
MAX_TABLE_ROWS = 300         # rows printed in the pyRevit output window


def as_dict():
    """Snapshot of the settings, converted to internal units where useful."""
    mm = 1.0 / MM_PER_FT
    return {
        "baseline_group": BASELINE_GROUP,
        "compare_groups": list(COMPARE_GROUPS),
        "group_aliases": dict(GROUP_ALIASES),
        "group_source": GROUP_SOURCE,
        "group_source_candidates": list(GROUP_SOURCE_CANDIDATES),
        "include_links": INCLUDE_LINKS,
        "include_flex_pipes": INCLUDE_FLEX_PIPES,
        "min_pipe_length_ft": MIN_PIPE_LENGTH_MM * mm,
        "angle_tol_deg": ANGLE_TOL_DEG,
        "axis_offset_tol_ft": AXIS_OFFSET_TOL_MM * mm,
        "overlap_min_ft": OVERLAP_MIN_MM * mm,
        "overlap_min_ratio": OVERLAP_MIN_RATIO,
        "diameter_tol_ft": DIAMETER_TOL_MM * mm,
        "require_diameter_match": REQUIRE_DIAMETER_MATCH,
        "found_coverage_min": FOUND_COVERAGE_MIN,
        "partial_coverage_min": PARTIAL_COVERAGE_MIN,
        "length_tol_ft": LENGTH_TOL_MM * mm,
        "length_tol_ratio": LENGTH_TOL_RATIO,
        "grid_cell_ft": GRID_CELL_FT,
        "output_unit": OUTPUT_UNIT,
        "round_digits": ROUND_DIGITS,
        "output_folder": OUTPUT_FOLDER,
        "csv_delimiter": CSV_DELIMITER,
        "write_csv": WRITE_CSV,
        "max_table_rows": MAX_TABLE_ROWS,
    }
