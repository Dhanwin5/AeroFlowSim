# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where does the residual of the blocked ONERA M6 run stall? (wing tip blocking stage, diagnosis tool)

Runs one level of tools/blocked_wing_study.py for ITER iterations (past the point where the residual stops falling),
dU/dt of every cell. Each cell's share is its part of the sum of R^2 that the solver's RMS residual is made of (per
equation, normalised by its RMS). dU/dt of every cell. Each cell's share is (normalised residual sums it): the cell's share of the sum of R^2 that the solver's RMS residual is made of. Prints where the largest shares are (position, cell type, volume ratio,
non-orthogonality, block region) and what fraction of the total the worst 100 / 1,000 cells carry.

Usage:  python tools/blocked_wing_residual_map.py LEVEL ITER [SETTINGS_JSON TAG FLOW_JSON]   (template / flow-input experiments)
"""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import aeroflowsim  # noqa: E402
from aeroflowsim import mesh_quality as Q  # noqa: E402
from aeroflowsim.euler.state import primitive_to_conserved  # noqa: E402
from aeroflowsim.post.solution import Solution  # noqa: E402
from tools.blocked_wing_study import blocked_mesh  # noqa: E402
from validation.onera_m6 import validate as V  # noqa: E402


def main(level, iterations, extra=None, tag="", flow=None):
    mesh, quality = blocked_mesh(level, extra)
    print(quality, flush=True)
    area = 0.5 * (V.C_ROOT + V.chord_at(V.B)) * V.B
    params = {"mach": V.MACH, "alpha": 0.0, "beta": V.INCIDENCE, "half_domain": True, "reference_area": 2.0 * area,
              "reference_length": 0.64607, "max_iter": int(iterations), **(flow or {})}
    out = aeroflowsim.run_case("cases/external_3d", params, mesh=mesh)
    print("iterations", out.result.iterations, "last residual", out.result.residuals[-1], flush=True)
    res = np.asarray(out.result.residuals, float)
    print("residual at 2000 / 4000 / 6000 / 8000:", [float(res[i]) for i in (1999, 3999, 5999, 7999) if i < len(res)])
    sol = Solution.from_result(out.mesh, out.result, out.params)
    solver = sol._solver
    W = sol.W
    U = primitive_to_conserved(W, solver.gas)
    R, _ = solver.residual(U, second_order=True, W=W)
    dt = solver.time_steps(W, 1.0)                          # local time step at CFL 1 [s]
    # the solver's measure: RMS over the cells of dU/dt per equation, divided by its value in the first iterations;
    # a cell's share = its R^2 / the sum, summed over the equations with the solver's weights (1 / norm^2)
    norm = np.sqrt(np.mean(R ** 2, axis=1, keepdims=True))
    share = (R / np.maximum(norm, 1e-300)) ** 2 / R.shape[1]
    total = share.sum(axis=0)
    print("per-equation RMS of dU/dt now:", norm.ravel())
    order = np.argsort(total)[::-1]
    vr, no = Q.volume_ratio(mesh), Q.non_orthogonality(mesh)
    c = mesh.cell_centres
    y_tip = V.B
    print("share of the worst 100 / 1000 cells:", total[order[:100]].sum() / total.sum(),
          total[order[:1000]].sum() / total.sum())
    for i in order[:25]:
        print(f"{total[i]:.3e} type {mesh.cell_types[i]} at {np.round(c[i], 4)} vr {vr[i]:.1f} no {no[i]:.1f} "
              f"{'beyond tip' if c[i, 1] > y_tip else 'root-tip'}")
    np.savez(ROOT / "validation" / "results" / "blocked_wing" / f"{level}{tag}_residual_map.npz", share=share, R=R, dt=dt,
             centres=c, types=mesh.cell_types, vr=vr, no=no)


if __name__ == "__main__":
    import json
    main(sys.argv[1], int(sys.argv[2]), json.loads(sys.argv[3]) if len(sys.argv) > 3 else None,
         sys.argv[4] if len(sys.argv) > 4 else "", json.loads(sys.argv[5]) if len(sys.argv) > 5 else None)
