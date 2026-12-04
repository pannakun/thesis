# -*- coding: utf-8 -*-
"""Minimal 3D vector maths on plain (x, y, z) tuples.

Revit XYZ objects are converted to tuples as early as possible: the matching
loop touches millions of coordinates and plain tuples are far cheaper than
round-tripping through the Revit API. Nothing here imports Revit, so the
geometry can be unit-tested outside of Revit.
"""

import math


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def scale(a, f):
    return (a[0] * f, a[1] * f, a[2] * f)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def norm(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def unit(a):
    n = norm(a)
    if n < 1.0e-12:
        return (0.0, 0.0, 0.0)
    return (a[0] / n, a[1] / n, a[2] / n)


def distance(a, b):
    return norm(sub(a, b))


def point_to_axis_distance(p, origin, direction_unit):
    """Perpendicular distance from point p to the infinite axis (origin, dir)."""
    w = sub(p, origin)
    t = dot(w, direction_unit)
    foot = add(origin, scale(direction_unit, t))
    return distance(p, foot)


def angle_between_axes_deg(u, v):
    """Angle between two *undirected* axes, so always in [0, 90] degrees."""
    c = abs(dot(u, v))
    if c > 1.0:
        c = 1.0
    elif c < -1.0:
        c = -1.0
    return math.degrees(math.acos(c))


def union_length(intervals):
    """Total length covered by a list of (start, end) 1D intervals."""
    if not intervals:
        return 0.0
    ordered = sorted(intervals)
    total = 0.0
    cur_s, cur_e = ordered[0]
    for s, e in ordered[1:]:
        if s > cur_e:
            total += cur_e - cur_s
            cur_s, cur_e = s, e
        elif e > cur_e:
            cur_e = e
    total += cur_e - cur_s
    return total
