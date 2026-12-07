# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Car side profile: a simplified 2D side view of a car, in free air.

Kinds: the three rear shapes of the DrivAer generic car, the reference of current car aerodynamics (Heft, Indinger &
Adams, SAE 2012-01-0168, 2012; the same three in DrivAerNet++, Elrefaie et al. 2024, arXiv 2406.09624, section 3;
DrivAerML, Ashton et al. 2024, arXiv 2408.11969; DrivAerStar, arXiv 2510.16857, section 3.1): notchback (a saloon with
a boot), fastback (the roof slopes to the tail) and estateback (an estate car: a long roof, a near-vertical rear); plus
an SUV and a van, for which no published reference was read (typical class sizes).

The outline is a polygon of key points given as fractions of the overall length L and height H (x from the front
bumper, y from the underbody up), with rounded corners (shapes/rounding.py: a fillet of radius r tangent to both
sides), stretched back to exactly L x H. Length and height 0 (the defaults) mean "typical for the kind" (TYPICAL), so
changing the kind changes the size unless a size was typed. The DrivAer-type defaults are 4.6 m long, inside the range
of the DrivAerNet++ cars (4344 to 5210 mm, its appendix E.3.1), for a mid-size car whose wheelbase is 2.786 m
(DrivAerML); their height 1.42 m is a typical mid-size saloon's (the papers read give no overall height). These are
simplified profiles, not the DrivAer geometry itself: no wheels, no mirrors, no underbody detail, and no road (a 2D
body in free air; the shape's warning says so). Reference length = L; reference area = H x 1 m (per metre of width).
"""

import numpy as np

from aeroflowsim.shapes.profile import ShapeProfile
from aeroflowsim.shapes.rounding import rounded_polygon

# key points (x / L, y / H, corner radius / H), counter-clockwise from the front of the underbody
KINDS = {
    "Notchback": [(0.02, 0.0, 0.10), (0.98, 0.0, 0.10), (1.00, 0.42, 0.10), (0.97, 0.60, 0.06), (0.82, 0.66, 0.04),
                  (0.66, 0.98, 0.15), (0.45, 1.00, 0.15), (0.30, 0.68, 0.05), (0.04, 0.56, 0.12),
                  (0.00, 0.30, 0.10)],
    "Fastback": [(0.02, 0.0, 0.10), (0.98, 0.0, 0.10), (1.00, 0.42, 0.08), (0.98, 0.60, 0.05), (0.72, 0.94, 0.20),
                 (0.45, 1.00, 0.15), (0.30, 0.68, 0.05), (0.04, 0.56, 0.12), (0.00, 0.30, 0.10)],
    "Estateback": [(0.02, 0.0, 0.10), (0.98, 0.0, 0.10), (1.00, 0.42, 0.06), (0.99, 0.92, 0.05), (0.95, 0.99, 0.05),
                   (0.45, 1.00, 0.15), (0.30, 0.68, 0.05), (0.04, 0.56, 0.12), (0.00, 0.30, 0.10)],
    "SUV": [(0.02, 0.0, 0.08), (0.98, 0.0, 0.08), (1.00, 0.50, 0.05), (0.98, 0.93, 0.05), (0.92, 1.00, 0.06),
            (0.40, 1.00, 0.12), (0.27, 0.68, 0.05), (0.04, 0.62, 0.10), (0.00, 0.35, 0.08)],
    "Van": [(0.02, 0.0, 0.08), (0.98, 0.0, 0.08), (1.00, 0.45, 0.03), (1.00, 0.96, 0.04), (0.97, 1.00, 0.04),
            (0.22, 1.00, 0.10), (0.10, 0.72, 0.05), (0.03, 0.55, 0.08), (0.00, 0.30, 0.08)],
}
TYPICAL = {"Notchback": (4.6, 1.42), "Fastback": (4.6, 1.42), "Estateback": (4.6, 1.45),   # [m] length, height
           "SUV": (4.6, 1.70), "Van": (5.0, 1.95)}
# [m] typical ride height (underbody above the road): no published value read; typical class values
RIDE_HEIGHT = {"Notchback": 0.15, "Fastback": 0.15, "Estateback": 0.15, "SUV": 0.20, "Van": 0.17}
GROUND = ("No wheels (2D side view). On the road only with the body template's 'Half domain' (y = 0 is the road, a "
          "slip wall, the car at its ride height above it); otherwise in free air.")


def size(inputs):
    """(L, H) [m]: the typed sizes, or the kind's typical ones where 0."""
    L0, H0 = TYPICAL[inputs["kind"]]
    return (float(inputs["length"]) or L0), (float(inputs["height"]) or H0)


def profile(inputs):
    kind = inputs["kind"]
    if kind not in KINDS:
        raise ValueError(f"Unknown car kind {kind!r}: choose one of {', '.join(KINDS)}.")
    L, H = size(inputs)
    if H >= L:
        raise ValueError("A car is longer than it is tall: the height must be smaller than the length.")
    keys = KINDS[kind]
    points = [(fx * L, fy * H) for fx, fy, _r in keys]
    radii = [fr * H for _fx, _fy, fr in keys]
    outline, corners = rounded_polygon(np.asarray(points), radii)
    # the rounded corners pull the extreme points in a little: stretch back to exactly L x H (the size asked for)
    lo, hi = outline.min(axis=0), outline.max(axis=0)
    outline = (outline - lo) / (hi - lo) * [L, H]
    # the underbody sits at the ride height above y = 0: on the road (the body template's half domain: the cut at
    # y = 0 is the road, a slip wall) the gap under the car is resolved; in free air the offset changes nothing
    ride = float(inputs.get("ride_height", 0.0)) or RIDE_HEIGHT[kind]
    outline = outline + [0.0, ride]
    return ShapeProfile(outline, reference_length=L, reference_area=H * 1.0, corners=corners,
                        name=f"{kind} side profile", warnings=[GROUND])
