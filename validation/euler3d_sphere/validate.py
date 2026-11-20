# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sphere at Mach 3 in 3D (external_3d, quarter domain): the stagnation point against exact theory (pitot pressure,
normal-shock entropy) and the bow-shock stand-off against inviscid theory (Van Dyke & Gordon 1959) and against this
code's fine-grid 2D axisymmetric value; the same sphere as a 2D axisymmetric run (external_2d, structured O-grid) and a
Mach 6 run for the positivity fallback and carbuncle behaviour (both reported). Billig's correlation (a fit to
experiments, ~5 % below inviscid theory at Mach 3) is reported in the table, not scored (user decision 13 Nov 2026).
The template's 3D defaults (LU-SGS, Green-Gauss, K = 1).

Mesh: tetrahedra with PRISM LAYERS on the sphere thick enough to contain the bow shock (50 layers of 0.6 mm = 0.6 R).
Near the nose the shock is almost parallel to the wall, so these layers are shock-aligned cells (Gnoffo 2009: on plain
tetrahedra every cell has a face skewed to the shock, which creates false entropy and moves the shock out; measured
here: stand-off 0.2264 R on 4.5 mm tetrahedra, 0.2154 R on these layers). Theory manual 13k / 13m.

Stand-off: in the 3D run the cells within 0.1 R of the x axis upstream of the nose, in the 2D run the cells along the
axis; the shock is where their pressure, ordered by x, crosses half-way between p_inf and the pressure behind a normal
shock (linear interpolation), and Delta = (x of the nose) - (x of that crossing).
Carbuncle indicator: the spread of the shock position over the cells near the axis (a carbuncle shows as a bulge that
moves the shock forward on the axis); and whether the run converged (on the forebody monitors: the inviscid wake is
unsteady, theory manual 13o.9 / 13o.9a; user decision 20 Nov 2026).
"""

import math

import numpy as np

import aeroflowsim
from aeroflowsim.gasdynamics import normal_shock
from validation.common import is_quick

D = 0.1                      # sphere diameter [m]
R = 0.5 * D
SPHERE_3D = {"body_shape": "Sphere", "diameter": D, "half_domain": True, "quarter_domain": True, "upstream": 1.0,
             "downstream": 1.5, "lateral": 1.5, "max_iter": 20000,
             # the inviscid wake behind the sphere is unsteady (theory manual 13o.9), so a steady run cannot converge
             # there; convergence is judged on the forebody monitors (Cd_front, Cp_max; 13o.9a) - user decision
             # 20 Nov 2026. The scored quantities are all on the forebody.
             "convergence": "Monitors only (unsteady wake)"}
RUNS = {}


def _sizes_3d():
    """The fine mesh of the three-mesh study (ledger of docs/roadmap/3d_shock_stability.md, entry 4); quick set: its
    coarse mesh. Layer heights are in reference lengths (D): 0.006 D = 0.6 mm."""
    if is_quick():
        return {"surface_size": 0.045, "farfield_size": 0.12, "inflation": True, "first_layer_height": 0.0135,
                "n_layers": 22, "growth_rate": 1.0}
    return {"surface_size": 0.02, "farfield_size": 0.12, "inflation": True, "first_layer_height": 0.006,
            "n_layers": 50, "growth_rate": 1.0}


def billig(mach):
    """Billig (1967) stand-off distance of a sphere / R."""
    return 0.143 * math.exp(3.24 / mach**2)


def _level(mach, p_inf):
    return 0.5 * (p_inf + normal_shock(mach, 1.4)["p2_p1"] * p_inf)


def _crossing(x, p, level):
    o = np.argsort(x)
    x, p = x[o], p[o]
    i = np.flatnonzero((p[:-1] < level) & (p[1:] >= level))
    if not len(i):
        return float("nan")
    k = i[-1]                                  # the last rise before the nose
    return float(x[k] + (level - p[k]) * (x[k + 1] - x[k]) / (p[k + 1] - p[k]))


def standoff_3d(out, mach):
    """Stand-off / R from the pressure field on a slice just inside the symmetry plane z = 0, sampled along the
    stagnation line y = 0+ (node values, linear interpolation, 4,000 points). (Until the robust-second-order stage only
    the cells within 0.1 R of the axis were used; on the coarse cells ahead of the shock that interpolated across gaps
    of several cells: the same flaw as found in the 2D cylinder-on-triangles case. `standoff_3d_cells` keeps the old
    method for the record.)"""
    from scipy.interpolate import LinearNDInterpolator
    from aeroflowsim.post.fields import node_values
    from aeroflowsim.post.solution import Solution
    from aeroflowsim.post.view3d import slice_plane
    mesh, r = out.mesh, out.result
    sol = Solution.from_result(mesh, r, out.params)
    s = slice_plane(mesh, node_values(sol, "p"), (0.0, 0.0, 1e-6 * D), (0.0, 0.0, 1.0))
    near = (s.points[:, 0] < 0.0) & (s.points[:, 1] < 0.5 * D)
    interp = LinearNDInterpolator(s.points[near, :2], s.values[near])
    x = np.linspace(-R - 1.5 * D, -R - 1e-6, 4000)
    p = interp(x, np.full_like(x, 1e-6 * D))
    level = _level(mach, out.params["p_inf"])
    ok = np.isfinite(p)
    i = np.flatnonzero(ok[:-1] & ok[1:] & (p[:-1] < level) & (p[1:] >= level))
    if not len(i):
        return float("nan")
    k = i[-1]
    return (-R - float(x[k] + (level - p[k]) * (x[k + 1] - x[k]) / (p[k + 1] - p[k]))) / R


def standoff_3d_cells(out, mach):
    """The first method (cells within 0.1 R of the axis), kept to report what it gave."""
    mesh, r = out.mesh, out.result
    c = mesh.cell_centres
    near = (np.hypot(c[:, 1], c[:, 2]) < 0.1 * R) & (c[:, 0] < -R)
    x_shock = _crossing(c[near, 0], r.fields["p"].values[near], _level(mach, out.params["p_inf"]))
    return (-R - x_shock) / R


def standoff_2d(out, mach):
    mesh, r = out.mesh, out.result
    cells = mesh.owner[mesh.patch("axis").faces] if any(p.name == "axis" for p in mesh.patches) else \
        np.flatnonzero(mesh.cell_centres[:, 1] < 0.02 * D)
    nose = float(min(mesh.face_centres[mesh.patch(p.name).faces, 0].min() for p in mesh.patches if p.type == "wall"))
    c = mesh.cell_centres[cells]
    up = c[:, 0] < nose
    x_shock = _crossing(c[up, 0], r.fields["p"].values[cells][up], _level(mach, out.params["p_inf"]))
    return (nose - x_shock) / R


def exact_nose(mach, gamma=1.4):
    """(pitot pressure / p_inf, entropy p / rho^gamma behind a normal shock / the free-stream value): both exact."""
    ns = normal_shock(mach, gamma)
    pitot = (1.0 + 0.5 * (gamma - 1.0) * mach**2) ** (gamma / (gamma - 1.0)) * ns["p02_p01"]
    return pitot, ns["p2_p1"] / ns["rho2_rho1"] ** gamma


def nose_values(mesh, p, rho, p_inf, rho_inf, gamma=1.4, radius=0.3):
    """(pressure / p_inf, entropy p / rho^gamma / free-stream value) AT THE STAGNATION POINT of the sphere.

    The cells on the wall within `radius` R of the stagnation line are used; pressure and entropy are even functions of
    the distance r from that line, so a least-squares fit a + b r^2 gives the value on the line (a) without the bias of
    taking the nearest cell or the largest value. Works for the 3D mesh (r from y, z) and the 2D axisymmetric one."""
    faces = np.concatenate([mesh.patch(q.name).faces for q in mesh.patches if q.type == "wall"])
    fc = mesh.face_centres[faces]
    nose = float(fc[:, 0].min())
    r = np.hypot(fc[:, 1], fc[:, 2]) if mesh.dim == 3 else np.abs(fc[:, 1])
    sel = (r < radius * R) & (fc[:, 0] < nose + R)
    cells, r = mesh.owner[faces[sel]], r[sel] / R
    A = np.column_stack([np.ones_like(r), r**2])
    s = (p[cells] / p_inf) / (rho[cells] / rho_inf) ** gamma
    return (float(np.linalg.lstsq(A, p[cells] / p_inf, rcond=None)[0][0]),
            float(np.linalg.lstsq(A, s, rcond=None)[0][0]))


def _run3d(mach, extra=None):
    out = aeroflowsim.run_case("cases/external_3d", {**SPHERE_3D, **_sizes_3d(), "mach": mach, **(extra or {})})
    r = out.result
    # a diverged run has no valid flow: no stand-off is read from it (it fails instead of passing by chance)
    standoff = float("nan") if r.info["status"] == "diverged" else standoff_3d(out, mach)
    old = float("nan") if r.info["status"] == "diverged" else standoff_3d_cells(out, mach)
    p_nose = s_nose = float("nan")
    if r.info["status"] != "diverged":
        from aeroflowsim.gases import gas_model
        gamma = float(gas_model(out.params["gas"]).gamma(out.params["T_inf"]))
        rho = r.fields["rho"].values
        rho_inf = float(rho[np.argmin(out.mesh.cell_centres[:, 0])])          # the most upstream cell: free stream
        p_fit, s_fit = nose_values(out.mesh, r.fields["p"].values, rho, out.params["p_inf"], rho_inf, gamma)
        pitot, s_exact = exact_nose(mach, gamma)
        p_nose, s_nose = p_fit / pitot, s_fit / s_exact
    return {"standoff": standoff, "standoff_cells": old, "p_nose": p_nose, "s_nose": s_nose,
            "cells": out.mesh.n_cells, "iterations": r.iterations,
            "converged": r.converged, "time": r.key_numbers["wall_time"][0], "Cd": r.key_numbers["Cd"][0],
            "positivity": r.info["positivity_events"], "cfl_reductions": r.info["cfl_reductions"]}


def _run2d(mach):
    inputs = {"shape": "Sphere", "sphere.diameter": D, "mesh_type": "Structured C/O-grid", "mach": mach,
              "first_order_iterations": 200, "max_iter": 20000}
    out = aeroflowsim.run_case("cases/external_2d", inputs)
    r = out.result
    return {"standoff": standoff_2d(out, mach), "cells": out.mesh.n_cells, "iterations": r.iterations,
            "converged": r.converged, "time": r.key_numbers["wall_time"][0], "Cd": r.key_numbers["Cd"][0],
            "positivity": r.info["positivity_events"], "cfl_reductions": r.info["cfl_reductions"]}


def measure():
    RUNS["3D Mach 3"] = _run3d(3.0)
    RUNS["2D axisymmetric Mach 3"] = _run2d(3.0)
    if not is_quick():
        RUNS["3D Mach 6"] = _run3d(6.0)
    m3 = RUNS["3D Mach 3"]
    return {"nose_pressure": m3["p_nose"], "nose_entropy": m3["s_nose"], "standoff_theory": m3["standoff"],
            "standoff_euler": m3["standoff"]}


def study():
    rows = []
    for name, m in RUNS.items():
        mach = 6.0 if "6" in name else 3.0
        rows.append([name, f"{m['cells']:,}", f"{m['iterations']:,}", "yes" if m["converged"] else "NO",
                     f"{m['time']:.0f}", f"{m['standoff']:.4f}", f"{m.get('standoff_cells', float('nan')):.4f}",
                     f"{billig(mach):.4f}", f"{100.0 * (m['standoff'] / billig(mach) - 1.0):+.1f}",
                     f"{m.get('p_nose', float('nan')):.4f}", f"{m.get('s_nose', float('nan')):.4f}", f"{m['Cd']:.4f}",
                     f"{m['positivity']:,}", f"{m['cfl_reductions']}"])
    return {"title": "Runs", "columns": ["Run", "Cells", "Iterations", "Converged", "Time [s]", "Stand-off / R",
                                         "Stand-off / R (old cell method)", "Billig", "vs Billig %",
                                         "Nose p / pitot", "Nose entropy / exact", "Cd", "Positivity fallbacks",
                                         "CFL reductions"],
            "rows": rows,
            "notes": ["Billig (1967) is a correlation of experiments (photographs: several percent of scatter) and lies "
                      "about 5 % below inviscid theory at Mach 3 (Van Dyke & Gordon 0.2130 R; this code's mesh-converged "
                      "Euler value ~0.215 R in 2D and in 3D). It is therefore reported here and not scored.",
                      "The 2D axisymmetric run (structured O-grid, Medium) is reported: its stand-off ruler (cell values "
                      "on the axis) reads up to 0.001 R low on that grid (known-shock test, theory manual 13m).",
                      "Mach 6 (full set): reported for the positivity fallback and the carbuncle; a converged run with "
                      "a stand-off near Billig means no carbuncle bulge on the stagnation line."]}
