# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Helper (no .toml): a closed polygon with rounded corners, for side profiles (cars, the Ahmed body).

Each corner i of the polygon gets a circular arc of radius r_i tangent to both of its sides (the fillet of a CAD
program): the arc's centre lies on the corner's bisector at r / sin(alpha / 2) from the corner and touches each side at
r / tan(alpha / 2) from it, alpha being the inner angle between the sides. A radius that does not fit (the tangent
points would pass the middle of a side) is reduced so that it fits. r_i = 0 keeps a sharp corner (marked as a corner
for the mesher).
"""

import math

import numpy as np

ARC_POINTS = 8                  # points on each rounded corner (the outline is a polyline)


def rounded_polygon(points, radii, arc_points=ARC_POINTS):
    """(outline points (N, 2), corner mask (N,)) of the closed polygon `points` with corner radii `radii` [m]."""
    pts = np.asarray(points, dtype=float)
    n = len(pts)
    out, corners = [], []
    for i in range(n):
        p, prev, nxt = pts[i], pts[i - 1], pts[(i + 1) % n]
        r = float(radii[i])
        a, b = prev - p, nxt - p
        la, lb = np.linalg.norm(a), np.linalg.norm(b)
        if r <= 0.0 or la == 0.0 or lb == 0.0:
            out.append(p)
            corners.append(True)
            continue
        ua, ub = a / la, b / lb
        alpha = math.acos(max(-1.0, min(1.0, float(ua @ ub))))      # inner angle between the sides [rad]
        if alpha < 1e-6 or abs(math.pi - alpha) < 1e-6:            # no corner (straight on)
            out.append(p)
            corners.append(False)
            continue
        t = r / math.tan(alpha / 2.0)                               # corner to tangent point
        t_max = 0.5 * min(la, lb)
        if t > t_max:                                               # the fillet must fit on both sides
            t = t_max
            r = t * math.tan(alpha / 2.0)
        start, end = p + ua * t, p + ub * t
        bis = ua + ub
        centre = p + bis / np.linalg.norm(bis) * (r / math.sin(alpha / 2.0))
        a0 = math.atan2(start[1] - centre[1], start[0] - centre[0])
        a1 = math.atan2(end[1] - centre[1], end[0] - centre[0])
        sweep = (a1 - a0 + math.pi) % (2.0 * math.pi) - math.pi    # the short way round
        for k in range(arc_points + 1):
            ang = a0 + sweep * k / arc_points
            out.append(centre + r * np.array([math.cos(ang), math.sin(ang)]))
            corners.append(False)
    return np.asarray(out), np.asarray(corners, dtype=bool)
