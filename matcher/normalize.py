"""Shared normalization helpers used by both the Excel extractor and the comparator.

Size handling is deliberately forgiving. Revit writes sizes in two styles, e.g.
    "100 mmo-100 mmo"      (same bore both ends)
    "250 mmo-200 mm"       (reducer / transition)
    "150 mm"               (single)
plus assorted diameter glyphs after "mm". The Excel side is plain numbers in one
or two columns. We reduce everything to a canonical tuple of integer bores in mm.
"""
import re


def parse_sizes(text):
    """Extract all millimetre bore numbers from a free-form size string.

    Returns a tuple of ints. Examples:
        "100"                 -> (100,)
        "150 mmo-125 mmo"     -> (150, 125)
        "250 mmo-250 mm"      -> (250, 250)
        ""                    -> ()
    """
    if text is None:
        return ()
    s = str(text)
    # Grab every integer that is immediately followed (allowing a glyph) by "mm",
    # OR every integer if no "mm" markers are present (plain Excel numbers).
    nums = re.findall(r"(\d+)\s*(?:mm|мм)", s, flags=re.IGNORECASE)
    if not nums:
        nums = re.findall(r"\d+", s)
    return tuple(int(n) for n in nums)


def canonical_size(*parts):
    """Build a canonical, order-insensitive size key from one or more inputs.

    Each input may itself contain several numbers. All discovered bores are
    collected and sorted descending so that a reducer 200->150 compares equal
    to 150->200. A single-bore item like "100" becomes (100, 100) so that it
    lines up with Revit's "100 mmo-100 mmo".
    """
    bores = []
    for p in parts:
        bores.extend(parse_sizes(p))
    if not bores:
        return ()
    if len(bores) == 1:
        bores = [bores[0], bores[0]]
    return tuple(sorted(bores, reverse=True))


def size_label(canon):
    """Human-readable label for a canonical size tuple."""
    if not canon:
        return "(no size)"
    if len(canon) == 2 and canon[0] == canon[1]:
        return "%d" % canon[0]
    return "x".join(str(n) for n in canon)


def strip_dash(tag):
    """Equipment tag normalizer: remove hyphens and surrounding whitespace.

    B-0222 -> B0222 ; P-0242 -> P0242
    """
    return re.sub(r"[-\s]", "", str(tag or "")).upper()
