# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Rocket body of revolution: nose + cylindrical body + conical boat-tail (a composite of the library's pieces).

x runs from the tip (x = 0) to the base. The nose is the nose-cone shape's own profile (nose_cone.nose_chain:
Haack series, tangent ogive, power series, ellipse; Crowell 1996) of length L_n and base radius R; the body is the
cylinder y = R from x = L_n to L_n + L_b; the boat-tail is the straight line to (L_n + L_b + L_t, R_b) with
R_b <= R; the base is flat. Corners: the nose-body joint of a non-tangent profile, the body-boat-tail joint, the
boat-tail-base corner. Reference length = total length; reference area = pi R² (the body's cross-section).
Fins are not part of an axisymmetric body: a finned rocket needs the 3D template.
"""

import math

import numpy as np

from aeroflowsim.shapes.nose_cone import nose_chain
from aeroflowsim.shapes.revolution import silhouette


def profile(inputs):
    R = 0.5 * inputs["diameter"]                          # body radius [m]
    Rb = 0.5 * inputs["base_diameter"]                    # base radius [m]
    Ln, Lb, Lt = inputs["nose_length"], inputs["body_length"], inputs["boattail_length"]
    if Rb > R * (1.0 + 1e-12):
        raise ValueError("The base diameter must not be larger than the body diameter (a boat-tail narrows).")
    nose_inputs = {"power": inputs.get("power", 0.75), "ogive_ratio": 2.0, "parabola_k": 1.0}
    chain = nose_chain(inputs["kind"], Ln, R, nose_inputs, inputs["points"])
    tail = []
    if Lb > 0.0:
        tail.append([Ln + Lb, R])
    if Lt > 0.0:
        tail.append([Ln + Lb + Lt, Rb])
    elif Rb < R:
        raise ValueError("A base smaller than the body needs a boat-tail length above 0.")
    if tail:
        chain = np.vstack([chain, tail])
    total = float(chain[-1, 0])
    return silhouette(chain, reference_length=total, reference_area=math.pi * R**2,
                      name=f"Rocket body ({inputs['kind']} nose)")
