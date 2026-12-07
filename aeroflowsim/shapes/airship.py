# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Airship hull: a parametric streamlined body of revolution.

Length L, fineness ratio f = L / D (D the maximum diameter, R = D / 2) and the position of the maximum diameter
x_m = m L. In front of x_m the profile is an ellipse, r = R sqrt(1 - ((x_m - x) / x_m)^2) (a round nose); behind it a
parabola, r = R (1 - ((x - x_m) / (L - x_m))^2), which meets the ellipse with zero slope at x_m and closes to a point
at the tail. Typical airship hulls have f = 3.5 to 6 and m = 0.35 to 0.45. Reference length = L; reference area =
pi R^2 (the maximum cross-section).
"""

import math

import numpy as np

from aeroflowsim.shapes.revolution import silhouette


def profile(inputs):
    L, f, m = float(inputs["length"]), float(inputs["fineness_ratio"]), float(inputs["max_position"])
    n = int(inputs["points"])
    R = 0.5 * L / f                                            # [m] maximum radius
    xm = m * L
    front = xm * (1.0 - np.cos(np.linspace(0.0, 0.5 * math.pi, n // 2)))  # clustered at the nose
    rear = xm + (L - xm) * np.linspace(0.0, 1.0, n - n // 2 + 1)[1:]
    x = np.concatenate([front, rear])
    r = np.where(x <= xm, R * np.sqrt(np.clip(1.0 - ((xm - x) / xm) ** 2, 0.0, 1.0)),
                 R * (1.0 - ((x - xm) / (L - xm)) ** 2))
    r[0], r[-1] = 0.0, 0.0
    chain = np.column_stack([x, np.maximum(r, 0.0)])
    return silhouette(chain, close_on_axis=True, reference_length=L, reference_area=math.pi * R**2,
                      name=f"Airship hull, fineness {f:g}")
