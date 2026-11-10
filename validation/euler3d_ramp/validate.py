# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""30 deg ramp at Mach 2 in a box (detached shock), tetrahedra against hexahedra on the same box, with the 3D defaults
of external_3d (node-value gradients, Venkatakrishnan K = 1, update limit 0.2, implicit LU-SGS, 100 first-order
iterations). Mesh and flow: tools/robustness_cases.py (ramp).

Stand-off: along the first row of cells over the bottom wall upstream of the corner (x = 0.3), the pressure (binned in
x, mean over the cells of a bin) crosses half-way between p_inf and the pressure behind a normal Mach 2 shock; the
stand-off is 0.3 - x of that crossing. Full and quick sets are the same (the box is small)."""

import importlib.util
from pathlib import Path

import numpy as np

from aeroflowsim.gasdynamics import normal_shock

ROOT = Path(__file__).resolve().parents[2]
DEFAULTS_3D = {"gradient": "Green-Gauss (node values)", "venkat_k": 1.0, "update_limit": 0.2,
               "first_order_iterations": 100, "max_iterations": 20000}
RUNS = {}


def _tool():
    spec = importlib.util.spec_from_file_location("robustness_cases", ROOT / "tools" / "robustness_cases.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


N_CELLS = 32     # cells per box side (re-registered 10 Nov 2026 with the user's OK; was 16, see reference.toml)


def _standoff(mesh, W):
    return _standoff_n(mesh, W, N_CELLS)


def _standoff_n(mesh, W, n):
    """The stand-off on a box of n cells per side (validation: n = 16; finer boxes: tools/tet_accuracy_study.py)."""
    c = mesh.cell_centres
    row = (c[:, 1] < 1.0 / n) & (c[:, 0] < 0.3)
    bins = 3 * n
    edges = np.linspace(0.0, 0.3, bins + 1)
    which = np.clip(np.digitize(c[row, 0], edges) - 1, 0, bins - 1)
    p = np.bincount(which, W[-1, row], minlength=bins) / np.maximum(np.bincount(which, minlength=bins), 1)
    x = 0.5 * (edges[:-1] + edges[1:])
    filled = np.bincount(which, minlength=bins) > 0      # an empty bin has no pressure (it is NOT p = 0)
    p, x = p[filled], x[filled]
    level = 0.5 * (1e5 + normal_shock(2.0, 1.4)["p2_p1"] * 1e5)
    i = np.flatnonzero((p[:-1] < level) & (p[1:] >= level))
    if not len(i):
        return float("nan")
    k = i[0]
    return float(0.3 - (x[k] + (level - p[k]) * (x[k + 1] - x[k]) / (p[k + 1] - p[k])))


def measure():
    tool = _tool()
    for kind in ("tetrahedra", "hexahedra"):
        mesh, r, _p, _n = tool.ramp(kind, DEFAULTS_3D, N_CELLS)
        RUNS[kind] = {"cells": mesh.n_cells, "iterations": r.iterations, "converged": r.converged,
                      "time": r.key_numbers["wall_time"][0], "standoff": _standoff(mesh, r.W),
                      "limited": r.info.get("limited_updates", 0)}
    t, h = RUNS["tetrahedra"], RUNS["hexahedra"]
    return {"standoff_ratio": t["standoff"] / h["standoff"], "converged": 1.0 if t["converged"] else 0.0}


def study():
    rows = [[k, f"{m['cells']:,}", f"{m['iterations']:,}", "yes" if m["converged"] else "NO", f"{m['time']:.0f}",
             f"{m['standoff']:.4f}", f"{m['limited']:,}"] for k, m in RUNS.items()]
    return {"title": "Runs",
            "columns": ["Kind", "Cells", "Iterations", "Converged", "Time [s]", "Stand-off [m]", "Limited updates"],
            "rows": rows,
            "notes": ["Before the robust-second-order stage the tetrahedral run stalled at a residual of 0.26.",
                      "3D accuracy stage: empty x-bins of the stand-off measurement counted as p = 0 (biased the "
                      "hexahedra); fixed. The 16-cell box (stand-off = 2 cells) gave 1.125 after the fix; scored on "
                      "32 cells since 10 Nov 2026 (user's decision), the tolerance unchanged."]}
