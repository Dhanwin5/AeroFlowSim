# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The 3D quarter nozzle on a blocked butterfly O-grid (fine level of tools/blocked_nozzle_study.py) against the
axisymmetric nozzle on the same contour, Richardson-extrapolated from three structured grids (see reference.toml).
The quick set runs the coarse blocked level and the 100x20 / 200x40 / 400x80 axisymmetric grids (same tolerances)."""

import sys
from pathlib import Path

import aeroflowsim
from aeroflowsim.gci import three_mesh
from validation.common import is_quick

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import blocked_nozzle_study as study_tool  # noqa: E402

RUNS = {}
EXTRAPOLATED = {}


def _numbers(out):
    k, r = out.result.key_numbers, out.result
    return {"cells": out.mesh.n_cells, "iterations": r.iterations, "converged": r.converged, "mdot": k["mdot"][0],
            "F": k["F_vacuum"][0], "Isp": k["Isp_vacuum"][0], "time": k["wall_time"][0]}


def measure():
    from aeroflowsim.workspace_mesh import mesh_for
    grids = [(100, 20), (200, 40), (400, 80)] if is_quick() else [(200, 40), (400, 80), (800, 160)]
    axi = []
    for nx, nr in grids:
        out = aeroflowsim.run_case("cases/nozzle_axi", {"mesh_preset": "Custom", "nx": nx, "nr": nr, "max_iter": 100000})
        RUNS[f"axisymmetric {nx} x {nr}"] = _numbers(out)
        axi.append(RUNS[f"axisymmetric {nx} x {nr}"])
    for key in ("mdot", "F", "Isp"):
        fine, medium, coarse = (a[key] for a in axi[::-1])
        EXTRAPOLATED[key] = three_mesh((1.0, 2.0, 4.0), (fine, medium, coarse)).extrapolated
    level = "coarse" if is_quick() else "fine"
    case, params, doc = study_tool.blocked_document(level)
    mesh = mesh_for(case, params, doc)
    out = aeroflowsim.run_case(ROOT / "cases" / "nozzle_3d", params, mesh=mesh)
    three = RUNS[f"blocked 3D quarter ({level})"] = _numbers(out)
    return {"mdot_ratio": three["mdot"] / EXTRAPOLATED["mdot"], "thrust_ratio": three["F"] / EXTRAPOLATED["F"],
            "isp_ratio": three["Isp"] / EXTRAPOLATED["Isp"]}


def study():
    rows = [[name, f"{m['cells']:,}", f"{m['iterations']:,}", "yes" if m["converged"] else "NO", f"{m['time']:.0f}",
             f"{m['mdot']:.6e}", f"{m['F']:.6e}", f"{m['Isp']:.3f}"] for name, m in RUNS.items()]
    rows.append(["axisymmetric, Richardson-extrapolated", "", "", "", "", f"{EXTRAPOLATED.get('mdot', 0):.6e}",
                 f"{EXTRAPOLATED.get('F', 0):.6e}", f"{EXTRAPOLATED.get('Isp', 0):.3f}"])
    return {"title": "Runs", "columns": ["Run", "Cells", "Iterations", "Converged", "Time [s]", "Mass flow [kg/s]",
                                         "Vacuum thrust, exit [N]", "Isp vacuum [s]"],
            "rows": rows, "notes": ["Inviscid, N2, the templates' default chamber state and contour. Blocked mesh: "
                                    "butterfly O-grid, 36 cells round a quarter, 18 core to wall (ledger 24)."]}
