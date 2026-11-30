# -*- coding: utf-8 -*-
"""Maps Revit family names to the (category, type) used on the P&ID/Excel side.

Confirmed with the user from the Revit schedule screenshots. Matching is done on
a normalized (accent/case/space-folded) family name so small text differences in
the model don't break it.

If a family is added to the model later, add one line here.
"""
import unicodedata
import re


def _fold(s):
    """Lowercase, strip accents, collapse non-alphanumerics -> single spaces."""
    if s is None:
        return ""
    s = unicodedata.normalize("NFKD", unicode(s) if str is bytes else str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return s.strip()


# folded family name -> (category, type)
_RAW_MAP = {
    "Tavvezerlesu nyomasszabalyzo ulekes":      ("Control Valve", "Globe"),
    "Tawezerles_Pillangszelep_karimaval":       ("Control Valve", "Butterfly"),
    "Pillangoszelep karimaval":                 ("Hand Valve", "Butterfly"),
    "Leereszto":                                ("Hand Valve", "Ball"),
    "Rezgescsillapito - 25-1000 mm":            ("Compensator", "Compensator"),
    "Transition - Generic":                     ("Reducer", "Transition"),
}

FAMILY_MAP = {_fold(k): v for k, v in _RAW_MAP.items()}

# Families present in the model but intentionally NOT reconciled.
IGNORED_FAMILIES = {_fold(x) for x in [
    "Karima",                       # flanges - excluded per user
    "Aramlasmero - szerelveny nelkuli",  # flow meter (instrument) - no Excel geometric match
]}


def classify_family(family_name):
    """Return (category, type) for a Revit family, or None if unmapped/ignored."""
    f = _fold(family_name)
    if f in IGNORED_FAMILIES:
        return None
    # exact fold match first
    if f in FAMILY_MAP:
        return FAMILY_MAP[f]
    # tolerant contains-match (handles trailing size ranges etc. in the name)
    for key, val in FAMILY_MAP.items():
        if key and (key in f or f in key):
            return val
    return "UNMAPPED"
