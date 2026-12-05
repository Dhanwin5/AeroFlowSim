# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Nozzle with a plenum: settling chamber + conical contraction + rounded throat + conical divergence (a composite).

The wall r(x) (radius, or half-height for a planar nozzle), x from the plenum's inlet:
    plenum        r = R_p for 0 <= x <= L_p
    contraction   a straight line at the half-angle theta_c down to the upstream throat arc
    throat        two circle arcs tangent to the cones and to each other at the throat (x_t, R_t): upstream radius
                  r_u R_t, downstream radius r_d R_t (as the bell nozzle's throat, Rao 1960)
    divergence    a straight line at the half-angle theta_d to the exit radius R_e
Arc geometry: a circle of radius rho tangent to the throat line r = R_t at x_t has its centre at (x_t, R_t + rho); it
meets a cone of half-angle theta where the wall slope is tan(theta), at x_t -/+ rho sin(theta), r = R_t + rho (1 -
cos(theta)). Reference length = the total length; reference area = the throat area.
"""

import math

import numpy as np

from aeroflowsim.shapes.revolution import channel_outline

ARC_POINTS = 16


def wall(inputs):
    """(x, r) of the wall [m] and the indices of its corners (plenum end, the two arc ends)."""
    Rp, Rt, Re = (0.5 * inputs[k] for k in ("plenum_diameter", "throat_diameter", "exit_diameter"))
    Lp = inputs["plenum_length"]
    tc, td = math.radians(inputs["contraction_angle"]), math.radians(inputs["divergence_angle"])
    ru, rd = inputs["upstream_ratio"] * Rt, inputs["downstream_ratio"] * Rt
    if not Rp > Rt or not Re > Rt:
        raise ValueError("The plenum and the exit must be wider than the throat.")
    # where the upstream arc meets the contraction cone, measured from the throat
    du, hu = ru * math.sin(tc), ru * (1.0 - math.cos(tc))
    dd, hd = rd * math.sin(td), rd * (1.0 - math.cos(td))
    if Rp - Rt <= hu or Re - Rt <= hd:
        raise ValueError("The throat radii of curvature are too large for these diameters and angles.")
    x_cone_start = Lp
    x_t = x_cone_start + (Rp - Rt - hu) / math.tan(tc) + du          # throat position [m]
    x_exit = x_t + dd + (Re - Rt - hd) / math.tan(td)
    xs, rs = [0.0, Lp], [Rp, Rp]
    corners = [1]
    a = np.linspace(-tc, 0.0, ARC_POINTS) if ru > 0 else np.array([0.0])
    xs += list(x_t + ru * np.sin(a)) if ru > 0 else [x_t]
    rs += list(Rt + ru * (1.0 - np.cos(a))) if ru > 0 else [Rt]
    if ru <= 0:
        corners.append(len(xs) - 1)
    b = np.linspace(0.0, td, ARC_POINTS)[1:] if rd > 0 else np.array([])
    xs += list(x_t + rd * np.sin(b))
    rs += list(Rt + rd * (1.0 - np.cos(b)))
    xs.append(x_exit)
    rs.append(Re)
    return np.array(xs), np.array(rs), corners


def profile(inputs):
    x, r, corners = wall(inputs)
    axisymmetric = inputs["body_type"] == "Axisymmetric"
    rt = 0.5 * inputs["throat_diameter"]
    area = math.pi * rt**2 if axisymmetric else 2.0 * rt * 1.0
    return channel_outline(x, r, axisymmetric, area, corners_at=corners, name="Nozzle with plenum")
