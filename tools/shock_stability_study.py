# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Controlled experiments of the 3D-shock-stability stage (developer tool, not packaged).

Test bed: the Mach 3 sphere of validation/euler3d_sphere, FOREBODY ONLY (domain ends at x = 0, so there is no wake
that could oscillate), quarter domain, tetrahedra. Each run prints one JSON line (also appended to
validation/results/shock_study.jsonl) with
    standoff_R     stand-off / R (the validation measurement, validate.standoff_3d)
    osc_cells      cells whose pressure changes by more than 1e-6 (relative) between the last iteration and the one
                   10 iterations earlier: 0 = settled; their x/R, r/R range
    dp_max         the largest such relative change
and saves a picture of the pressure along the axis and along 3 rays through the nose (0, 30, 60 deg).
Usage:
    python tools/shock_stability_study.py sphere <surface_size_mm> [input=value ...] [num.<Numerics field>=value ...]
    python tools/shock_stability_study.py cylinder [input=value ...]      (validation/euler2d_cylinder_triangles)
"num.x=v" sets Numerics field x through AEROFLOWSIM_NUMERICS (experiments only).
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
OUT = ROOT / "validation" / "results" / "shock_study.jsonl"
PICS = ROOT / "validation" / "results" / "shock_study"
OSC_TOL = 1e-6           # relative pressure change over 10 iterations that counts as "still moving" [-]


def _value(text):
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            pass
    return {"True": True, "False": False}.get(text, text)


class Watcher:
    """progress hook: keeps the conserved state of the last 11 iterations (to compare p 10 iterations apart)."""

    def __init__(self):
        self.states = []

    def __call__(self, it, res, info=None):
        if info and "U" in info:
            self.states.append(np.array(info["U"], copy=True))
            del self.states[:-11]
        return False


def oscillation(mesh, gas, states, scale):
    """Cells still moving: |p_last - p_10_before| / p > OSC_TOL. scale: length to divide coordinates by."""
    from aeroflowsim.euler.state import conserved_to_primitive
    if len(states) < 11:
        return {"osc_cells": None}
    p1 = conserved_to_primitive(states[-1], gas)[-1]
    p0 = conserved_to_primitive(states[0], gas)[-1]
    d = np.abs(p1 - p0) / p1
    moving = np.flatnonzero(d > OSC_TOL)
    out = {"osc_cells": int(len(moving)), "dp_max": float(d.max())}
    if len(moving):
        c = mesh.cell_centres[moving]
        r = np.hypot(c[:, 1], c[:, 2]) if mesh.dim == 3 else c[:, 1]
        out["osc_x"] = [round(float(c[:, 0].min() / scale), 3), round(float(c[:, 0].max() / scale), 3)]
        out["osc_r"] = [round(float(r.min() / scale), 3), round(float(r.max() / scale), 3)]
    return out


def shock_layer(mesh, W, R, gamma=1.4, mach=3.0):
    """Stagnation-line shock layer, cells with r < 0.15 R between x = -1.15 R and the nose (-R):
    entropy_err = mean of (p / rho^gamma) / (the same behind a normal shock) - 1 (0 = no spurious entropy),
    p_nose = the largest wall-near pressure / Rayleigh pitot pressure p0' (1 = exact)."""
    from aeroflowsim.gasdynamics import normal_shock
    c = mesh.cell_centres
    r = np.hypot(c[:, 1], c[:, 2]) if mesh.dim == 3 else np.abs(c[:, 1])
    nose = float(min(mesh.face_centres[mesh.patch(q.name).faces, 0].min() for q in mesh.patches if q.type == "wall"))
    sel = (r < 0.15 * R) & (c[:, 0] > nose - 0.15 * R) & (c[:, 0] < nose)
    ns = normal_shock(mach, gamma)
    s_ratio_exact = ns["p2_p1"] / ns["rho2_rho1"] ** gamma
    W_inf = W[:, np.argmin(c[:, 0])]                       # a free-stream cell (most upstream)
    s_inf = W_inf[-1] / W_inf[0] ** gamma
    s = W[-1, sel] / W[0, sel] ** gamma / s_inf
    p0 = W_inf[-1] * (1.0 + 0.5 * (gamma - 1.0) * mach**2) ** (gamma / (gamma - 1.0)) * ns["p02_p01"]   # [Pa]
    return {"layer_cells": int(sel.sum()), "entropy_err": round(float(np.mean(s / s_ratio_exact - 1.0)), 5),
            "p_nose_ratio": round(float(W[-1, sel].max() / p0), 5)}


def rays_picture(out, R, name, title):
    """Pressure along rays from the sphere centre at 0 (axis), 30 and 60 deg, in the plane z = 0+ (node values)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.interpolate import LinearNDInterpolator
    from aeroflowsim.post.fields import node_values
    from aeroflowsim.post.solution import Solution
    from aeroflowsim.post.view3d import slice_plane
    mesh = out.mesh
    sol = Solution.from_result(mesh, out.result, out.params)
    s = slice_plane(mesh, node_values(sol, "p"), (0.0, 0.0, 1e-6 * R), (0.0, 0.0, 1.0))
    f = LinearNDInterpolator(s.points[:, :2], s.values)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    rays = {}
    for deg in (0, 30, 60):
        a = math.radians(deg)
        t = np.linspace(1.0, 2.2, 2400)                   # distance from the centre / R
        p = f(-t * R * math.cos(a), t * R * math.sin(a) + 1e-6 * R)
        ax.plot(t - 1.0, p / out.params["p_inf"], label=f"{deg} deg")
        rays[deg] = (t, p)
    ax.set_xlabel("distance from the wall along the ray / R")
    ax.set_ylabel("p / p_inf")
    ax.set_title(title, fontsize=9)
    ax.grid(alpha=0.3)
    ax.legend()
    PICS.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(PICS / f"{name}.png", dpi=110)
    plt.close(fig)
    return rays


def main(argv):
    case = argv[0]
    rest = argv[1:]
    size = None
    if case == "sphere":
        size, rest = float(rest[0]), rest[1:]
    inputs, num = {}, {}
    for a in rest:
        k, val = a.split("=", 1)
        (num if k.startswith("num.") else inputs)[k.removeprefix("num.")] = _value(val)
    from aeroflowsim.case import Case            # run_case ignores unknown input names: refuse them here
    known = {p.name for p in Case.load(ROOT / "cases" / ("external_3d" if case == "sphere" else "external_2d")).parameters()}
    unknown = set(inputs) - known
    if unknown:
        raise SystemExit(f"unknown input(s) {sorted(unknown)}")
    if num:
        os.environ["AEROFLOWSIM_NUMERICS"] = json.dumps(num)
    import aeroflowsim
    from aeroflowsim.gases import gas_model
    t0 = time.perf_counter()
    w = Watcher()
    if case == "sphere":
        from validation.euler3d_sphere import validate as v
        params = {**v.SPHERE_3D, "downstream": 0.0, "surface_size": size / 1000.0, "farfield_size": 0.12,
                  "mach": 3.0, "max_iter": 8000, **inputs}
        import aeroflowsim.geometry_model as gm
        plain = gm.template_document
        if os.environ.get("AFS_KEEP_BOX"):
            # cells of size AFS_KEEP_BOX [m] inside the validation domain (1 D upstream, 1.5 D lateral and downstream
            # of the body's box), so a bigger domain changes ONLY the domain, not the cells near the body
            from aeroflowsim.geometry_model.operations3d import Refinement3D
            k = float(os.environ["AFS_KEEP_BOX"])

            def with_box(c):
                doc = plain(c)
                doc.add(Refinement3D("op91", shape="box", x0=-0.15, y0=0.0, z0=0.0, x1=0.2, y1=0.2, z1=0.2, size=k))
                return doc
            gm.template_document = with_box
        try:
            out = aeroflowsim.run_case("cases/external_3d", params, progress=w)
        finally:
            gm.template_document = plain
        values = {"standoff_R": round(v.standoff_3d(out, 3.0), 5)}
        scale = v.R
    elif case.startswith("sphere2d"):
        from validation.euler3d_sphere import validate as v
        params = {"shape": "Sphere", "sphere.diameter": v.D, "mach": 3.0, "max_iter": 20000, "tol": 1e-14,
                  "first_order_iterations": 200, **inputs}
        if case == "sphere2d":
            params["mesh_type"] = "Structured C/O-grid"
        out = aeroflowsim.run_case("cases/external_2d", params, progress=w)
        values = {"standoff_R": round(v.standoff_2d(out, 3.0), 5)}
        scale = v.R
    else:
        from validation.euler2d_cylinder_triangles import validate as v
        out = aeroflowsim.run_case("cases/external_2d", {**v.INPUTS, **inputs}, progress=w)
        values = {"standoff_R": round(v._standoff(out), 5)}
        scale = 0.5
    gas = gas_model("air")                         # both test beds use air
    label = "_".join([case] + ([f"{size:g}mm"] if size else []) + [f"{k}-{val}" for k, val in {**inputs, **num}.items()])
    row = {"case": case, "size_mm": size, "inputs": inputs, "numerics": num, "cells": int(out.mesh.n_cells),
           "status": "converged" if out.result.converged else "not converged", "iterations": int(out.result.iterations),
           "time_s": round(time.perf_counter() - t0, 1), **values,
           **oscillation(out.mesh, gas, w.states, scale)}
    if case.startswith("sphere"):
        from aeroflowsim.euler.state import conserved_to_primitive
        row.update(shock_layer(out.mesh, conserved_to_primitive(w.states[-1], gas), scale))
    if case == "sphere":
        rays = rays_picture(out, scale, label, json.dumps({**values, "osc": row["osc_cells"], **num, **inputs}))
        for deg, (t, p) in rays.items():           # stand-off along each ray: half level, last rise before the wall
            level = 0.5 * (1.0 + 10.333) * out.params["p_inf"]
            ok = np.isfinite(p)
            i = np.flatnonzero(ok[:-1] & ok[1:] & (p[:-1] >= level) & (p[1:] < level))
            row[f"shock_{deg}deg_R"] = round(float(t[i[-1]] - 1.0), 4) if len(i) else None
    print(json.dumps(row))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a") as f:
        f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
