# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Controlled experiments of the 3D-accuracy-on-tetrahedra stage (developer tool, not packaged).

Each experiment changes ONE thing on a fixed case and prints one JSON line (also appended to
validation/results/tet_study.jsonl). Usage:
    python tools/tet_accuracy_study.py ramp <kind> <n> [key=value ...]     kind: hexahedra, prisms, tetrahedra
Numerics keys (key=value) override the 3D defaults (gradient, limiter, venkat_k, order, carbuncle_fix, time_scheme...).
"""

import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "validation" / "results" / "tet_study.jsonl"
DEFAULTS_3D = {"gradient": "Green-Gauss (node values)", "venkat_k": 1.0, "update_limit": 0.2,
               "first_order_iterations": 100, "max_iterations": 20000, "residual_drop": 8.0,
               "freeze_limiter_orders": 4.0}


def _value(text):
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            pass
    return {"True": True, "False": False}.get(text, text)


def ramp(kind, n, numerics):
    """The validation ramp (validation/euler3d_ramp) with n cells per box side (validation: n = 16)."""
    from aeroflowsim.euler.boundary import BoundaryCondition
    from aeroflowsim.euler.solver import EulerSolver, LUSGS, Numerics
    from aeroflowsim.euler.state import state_from_mach, uniform_state
    from aeroflowsim.gases import gas_model
    from aeroflowsim.mesh import Mesh
    from aeroflowsim.simple_meshes import box_mesh_3d
    from validation.euler3d_ramp.validate import _standoff_n
    gas = gas_model("air")
    m0 = box_mesh_3d(n, kind, nz=max(n // 4, 1), hi=(1.0, 1.0, 0.25),
                     kinds={"xmin": "farfield", "xmax": "farfield", "ymin": "wall", "ymax": "farfield",
                            "zmin": "symmetry", "zmax": "symmetry"})
    X = m0.nodes.copy()
    lift = np.maximum(X[:, 0] - 0.3, 0.0) * math.tan(math.radians(30.0))
    X[:, 1] = lift + (1.0 - lift) * X[:, 1]
    mesh = Mesh(X, m0.cell_types, m0.cell_nodes, m0.face_nodes, m0.owner, m0.neighbour, m0.patches, 3)
    fs = {"mach": 2.0, "p": 1e5, "T": 300.0}
    bcs = {p.name: BoundaryCondition("far_field", fs) if p.type == "farfield" else
           BoundaryCondition("slip_wall" if p.type == "wall" else "symmetry") for p in mesh.patches}
    rho, vel = state_from_mach(gas, 2.0, 1e5, 300.0, (1, 0, 0))
    opts = dict(DEFAULTS_3D, time_scheme=LUSGS)
    opts.update(numerics)
    s = EulerSolver(mesh, gas, bcs, Numerics(**opts), L_ref=1.0, scales=(rho, 700, 700, 700, 1e5))
    out = s.solve(uniform_state(mesh.n_cells, rho, vel, 1e5))
    return mesh, out, {"standoff": _standoff_n(mesh, out.W, n), **_standoff_lines(mesh, out.W)}


def _standoff_lines(mesh, W):
    """Cell-type-neutral stand-off: the pressure interpolated linearly (scipy, from the cell centres) along lines
    y = h at mid-depth z, for fixed heights h (the same lines on every mesh); half-level crossing as in validation."""
    from scipy.interpolate import LinearNDInterpolator
    from aeroflowsim.gasdynamics import normal_shock
    level = 0.5 * (1e5 + normal_shock(2.0, 1.4)["p2_p1"] * 1e5)
    c = mesh.cell_centres
    near = (c[:, 0] < 0.35) & (c[:, 1] < 0.2)
    f = LinearNDInterpolator(c[near], W[-1, near])
    x = np.linspace(0.0, 0.3, 3001)
    found = {}
    for h in (0.02, 0.04, 0.08):
        p = f(np.column_stack([x, np.full_like(x, h), np.full_like(x, 0.125)]))
        i = np.flatnonzero(np.isfinite(p[:-1]) & np.isfinite(p[1:]) & (p[:-1] < level) & (p[1:] >= level))
        found[f"standoff_y{h}"] = (float(0.3 - (x[i[0]] + (level - p[i[0]]) * (x[1] - x[0]) / (p[i[0] + 1] - p[i[0]])))
                                   if len(i) else float("nan"))
    return found


AXI_MDOT = 6.721310e-05      # [kg/s] cases/nozzle_axi defaults (validation/report.md, nozzle_3d)
AXI_F = 4.711156e-02         # [N]


def nozzle(kind, n, numerics):
    """cases/nozzle_3d with its defaults; n = cells across the throat (default mesh: 5 = surface_size 0.2).
    kind: the case's own mesh ("default"). Inputs as key=value (template inputs, e.g. max_iter=8000)."""
    import aeroflowsim
    from aeroflowsim.post.view3d import slice_plane
    out = aeroflowsim.run_case("cases/nozzle_3d", {"surface_size": 1.0 / n, **numerics})
    k, mesh = out.result.key_numbers, out.mesh
    # faceted throat: the area of the slice x = x_throat of the meshed quarter, x 4, against the circle
    wall = np.unique(np.concatenate([mesh.face_nodes[mesh.patch(p.name).faces].ravel() for p in mesh.patches
                                     if p.type == "wall"]))
    wall = wall[wall >= 0]
    r = np.hypot(mesh.nodes[wall, 1], mesh.nodes[wall, 2])
    x_t = float(mesh.nodes[wall[np.argmin(r)], 0])
    s = slice_plane(mesh, np.zeros(mesh.n_nodes), (x_t, 0, 0), (1, 0, 0))
    P = s.points[s.triangles]
    area = 4.0 * 0.5 * float(np.sum(np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)))

    class _O:
        status = "converged" if out.result.converged else "not converged"
        iterations = out.result.iterations
        residuals = np.asarray(out.result.residuals, dtype=float).reshape(-1, 1)
    return mesh, _O, {"mdot_ratio": k["mdot"][0] / AXI_MDOT, "mdot_in_ratio": k["mdot_inlet"][0] / AXI_MDOT,
                      "thrust_ratio": k["F_vacuum"][0] / AXI_F, "Cd": k["discharge_coefficient"][0],
                      "throat_area_ratio": area / (math.pi * float(r.min()) ** 2)}


def cone(kind, n, numerics):
    """validation/euler3d_cone at surface_size = 0.015 * 16 / n (validation: n = 16), shock angle measured in the
    plane z = 0+ (validation) and in the 45-degree plane (rotated copy of the same measurement)."""
    import aeroflowsim
    from validation.euler3d_cone import validate as v
    f = 16.0 / n
    numerics = dict(numerics)
    shock_box = numerics.pop("shock_box", None)     # cell size [m] in a box round the measured part of the shock
    if shock_box:
        # the box covers the whole quarter domain at the measured radii (x 0.02-0.19 m, r up to 0.12 m), so every
        # azimuthal plane gets the same cells: the refinement is not tuned to the measuring plane
        import aeroflowsim.geometry_model as gm
        from aeroflowsim.geometry_model.operations3d import Refinement3D
        plain = gm.template_document

        def with_box(case):
            doc = plain(case)
            doc.add(Refinement3D("op90", shape="box", x0=0.02, y0=0.0, z0=0.0, x1=0.19, y1=0.12, z1=0.12,
                                 size=float(shock_box)))
            return doc
        gm.template_document = with_box
    out = aeroflowsim.run_case("cases/external_3d", {**v.BASE, "surface_size": 0.015 * f, "farfield_size": 0.06 * f,
                                                     **numerics})
    if shock_box:
        gm.template_document = plain
    m0 = v._measure(out)
    c, s_ = math.cos(math.pi / 4), math.sin(math.pi / 4)
    X = out.mesh.nodes.copy()                       # rotate the 45-deg plane onto z = 0: y' = c y + s z, z' = -s y + c z
    out.mesh.nodes[:, 1], out.mesh.nodes[:, 2] = c * X[:, 1] + s_ * X[:, 2], -s_ * X[:, 1] + c * X[:, 2]
    for k in [k for k in vars(out.mesh) if k.startswith("_")]:
        if "centre" in k or "geom" in k:
            setattr(out.mesh, k, None)
    m45 = v._measure(out)
    out.mesh.nodes[:] = X

    class _O:
        status = "converged" if out.result.converged else "not converged"
        iterations = out.result.iterations
        residuals = np.asarray(out.result.residuals, dtype=float).reshape(-1, 1)
    return out.mesh, _O, {"beta_z0": m0["beta"], "beta_45": m45["beta"], "Cp": m0["Cp"], "stations_45": m45["stations"]}


def sphere(kind, n, numerics):
    """validation/euler3d_sphere Mach 3 with surface_size = 0.02 * 16 / n (validation: n = 16); extra template inputs
    as key=value (e.g. inflation=True, farfield_size=0.12, max_iter=8000). Stand-off / R."""
    import aeroflowsim
    from validation.euler3d_sphere import validate as v
    numerics = dict(numerics)
    nose_ball = numerics.pop("nose_ball", None)     # cell size [m] in a ball round the nose (shock + shock layer)
    inputs = {**v.SPHERE_3D, "surface_size": 0.02 * 16.0 / n, "farfield_size": 0.12, "mach": 3.0, "max_iter": 8000,
              **numerics}
    import aeroflowsim.geometry_model as gm
    plain = gm.template_document
    if nose_ball:
        from aeroflowsim.geometry_model.operations3d import Refinement3D

        def with_ball(case):                         # centre at the nose (x = -R), radius 0.8 R: shock at ~1.2 R
            doc = plain(case)
            doc.add(Refinement3D("op90", shape="sphere", xc=-v.R, yc=0.0, zc=0.0, radius=0.8 * v.R,
                                 size=float(nose_ball)))
            return doc
        gm.template_document = with_ball
    try:
        out = aeroflowsim.run_case("cases/external_3d", inputs)
    finally:
        gm.template_document = plain

    class _O:
        status = "converged" if out.result.converged else "not converged"
        iterations = out.result.iterations
        residuals = np.asarray(out.result.residuals, dtype=float).reshape(-1, 1)
    return out.mesh, _O, {"standoff_R": v.standoff_3d(out, 3.0), "structured_axi_R": 0.2139}


def main(argv):
    case, kind, n = argv[0], argv[1], int(argv[2])
    numerics = dict(a.split("=", 1) for a in argv[3:])
    numerics = {k: _value(v) for k, v in numerics.items()}
    t0 = time.perf_counter()
    mesh, out, values = {"ramp": ramp, "nozzle": nozzle, "cone": cone, "sphere": sphere}[case](kind, n, numerics)
    row = {"case": case, "kind": kind, "n": n, "cells": int(mesh.n_cells), "numerics": numerics,
           "status": out.status, "iterations": int(out.iterations),
           "residual": float(out.residuals.max(axis=1)[-1]) if len(out.residuals) else None,
           "time_s": round(time.perf_counter() - t0, 1), **values}
    print(json.dumps(row))
    history = os.environ.get("AFS_STUDY_HISTORY")   # optional: save the residual history (one row per iteration)
    if history and len(out.residuals):
        np.savetxt(history, np.asarray(out.residuals, dtype=float))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a") as f:
        f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
