# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Ahmed body, side view: the standard simplified car of road-vehicle aerodynamics.

Published dimensions (Ahmed, Ramm & Faltin, "Some salient features of the time-averaged ground vehicle wake",
SAE 840300, 1984): length 1044 mm, height 288 mm, width 389 mm, front corners rounded with radius 100 mm, a rear slant
of 222 mm length at the slant angle phi (25 deg here by default; the paper varies it from 0 to 40 deg), ground
clearance 50 mm. The 2D side view: the rectangle L x H with the two front corners rounded (R = 100 mm) and the top
rear corner cut by the slant, which ends at (L, H - 222 sin phi) and starts at (L - 222 cos phi, H). Width, legs and
ground clearance are not part of a 2D body in a free stream (the shape's warning says so). `scale` multiplies every
length (1 = the published size). Reference length = L; reference area = H x 1 m (per metre of width).
"""

import math

import numpy as np

from aeroflowsim.shapes.profile import ShapeProfile
from aeroflowsim.shapes.rounding import rounded_polygon

LENGTH, HEIGHT, WIDTH = 1.044, 0.288, 0.389            # [m] Ahmed et al. 1984
FRONT_RADIUS, SLANT_LENGTH = 0.100, 0.222              # [m]
NOTE = ("The Ahmed body in 2D (side view, free stream): its width, legs and the 50 mm ground clearance of the "
        "experiment are not modelled, so its drag is not the published 3D value.")


def profile(inputs):
    s = float(inputs["scale"])
    phi = math.radians(float(inputs["slant_angle"]))
    L, H, R, S = LENGTH * s, HEIGHT * s, FRONT_RADIUS * s, SLANT_LENGTH * s
    if S * math.sin(phi) >= H - R:
        raise ValueError("The slant would cut into the rounded nose: choose a smaller slant angle.")
    points = [(0.0, 0.0), (L, 0.0)]
    if phi > 0.0:
        points += [(L, H - S * math.sin(phi)), (L - S * math.cos(phi), H)]
    else:
        points += [(L, H)]
    points += [(0.0, H)]
    radii = [R, 0.0] + ([0.0, 0.0] if phi > 0.0 else [0.0]) + [R]
    outline, corners = rounded_polygon(np.asarray(points), radii)
    return ShapeProfile(outline, reference_length=L, reference_area=H * 1.0, corners=corners,
                        name=f"Ahmed body, {inputs['slant_angle']:g}° slant", warnings=[NOTE])
