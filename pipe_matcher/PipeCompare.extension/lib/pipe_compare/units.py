# -*- coding: utf-8 -*-
"""Length conversion out of Revit internal units (decimal feet).

Done by hand rather than through UnitUtils: the unit API changed in Revit 2021
(DisplayUnitType -> ForgeTypeId) and the conversion factors for plain lengths
are exact constants anyway, so this works on every version from 2015 up.
"""

FT_TO_MM = 304.8
FT_TO_M = 0.3048
FT_TO_IN = 12.0

_FACTORS = {
    "mm": FT_TO_MM,
    "millimeters": FT_TO_MM,
    "m": FT_TO_M,
    "meters": FT_TO_M,
    "ft": 1.0,
    "feet": 1.0,
    "in": FT_TO_IN,
    "inches": FT_TO_IN,
}

_SUFFIX = {
    "mm": "mm", "millimeters": "mm",
    "m": "m", "meters": "m",
    "ft": "ft", "feet": "ft",
    "in": "in", "inches": "in",
}


def factor(unit_name):
    return _FACTORS.get(str(unit_name).lower().strip(), FT_TO_MM)


def suffix(unit_name):
    return _SUFFIX.get(str(unit_name).lower().strip(), "mm")


def from_feet(value_ft, unit_name="mm", digits=1):
    """Convert and round a length for display."""
    if value_ft is None:
        return None
    return round(float(value_ft) * factor(unit_name), digits)


def mm_to_feet(value_mm):
    return float(value_mm) / FT_TO_MM
