# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Mach 3 sphere on a BLOCKED hexahedral O-grid (structured blocking stage, Session A): a study, not a validation case.

The mesh comes from aeroflowsim.blocking.templates.sphere_ogrid (quarter domain, R = 0.05 m, far-field sphere 5 R), with
the ring of blocks split radially at 1.5 R: an inner shell (the shock layer, the bow shock stands ~0.21 R ahead of the
nose) with equal radial cells, and an outer shell whose cells grow geometrically from the same size. Every radial grid
line is straight and every layer is a sphere, so the bow shock near the nose lies inside rows of shock-aligned cells.

Three levels with refinement ratio 1.5 in every direction (cells along a quarter of the equator n, inner shell n1,
outer shell n2):  coarse 12 / 28 / 20, medium 18 / 42 / 30, fine 27 / 63 / 45.

Flow set-up as validation/euler3d_sphere/validate.py (template external_3d, its 3D numerics, Mach 3, max 20,000
iterations); the mesh is passed to run_case, so the template's own mesher is not used.

What is measured, per run:
  * stand-off / R with validate.standoff_3d (node values on the slice just inside z = 0), and the same reading turned
    into a CALIBRATED value with the known-shock test below;
  * nose pressure / pitot and nose entropy / exact (validate.nose_values, the fit a + b r^2 on the wall cells);
  * positivity fallbacks: how many per iteration at the end, and WHERE (the faces, recorded during the last
    iterations by wrapping the solver's residual);
  * iterations, converged, wall time, Cd.

KNOWN-SHOCK TEST of the ruler (theory manual 13m): on each mesh an exact pressure jump with its nose point at
x = -R - Delta (p_inf ahead, the pressure behind a normal shock behind it; the jump is curved like the real bow shock,
radius R / 0.634, see known_shock_field) is averaged over every cell (5 x 5 x 5 points per hexahedron, by its
trilinear map), put into the result of a 1-iteration run in place of the pressure, and measured by the same
standoff_3d. Read minus exact = the ruler's bias on that mesh. The calibrated stand-off of a run is the reading minus
the bias at that position (the bias is found by bisection: the exact Delta whose reading equals the run's reading).

Usage:  python tools/blocked_sphere_study.py ruler            the known-shock test on the three meshes (fast)
        python tools/blocked_sphere_study.py run LEVEL GRAD [INPUTS_JSON TAG]
                                                              one run (LEVEL coarse / medium / fine; GRAD gg / lsq;
                                                              optional extra template inputs and a file-name tag)
        python tools/blocked_sphere_study.py table            the table of all finished runs
Results are written to validation/results/blocked_sphere/ (JSON, one file per run).
"""

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import aeroflowsim  # noqa: E402
from aeroflowsim.blocking.mesher import mesh_blocking  # noqa: E402
from aeroflowsim.blocking.templates import sphere_ogrid  # noqa: E402
from aeroflowsim.euler.gradients import GREEN_GAUSS_NODES, LEAST_SQUARES  # noqa: E402
from aeroflowsim.gasdynamics import normal_shock  # noqa: E402
from aeroflowsim.mesh import HEXAHEDRON  # noqa: E402
from validation.euler3d_sphere import validate as V  # noqa: E402

R = 0.05                      # sphere radius [m]
FAR = 5.0 * R                 # far-field sphere radius [m]
SPLIT = 1.5 * R               # radius of the split between the inner and outer shell [m]
MACH = 3.0
LEVELS = {"coarse": (12, 28, 20), "medium": (18, 42, 30), "fine": (27, 63, 45)}
GRADIENTS = {"gg": GREEN_GAUSS_NODES, "lsq": LEAST_SQUARES}
OUT = ROOT / "validation" / "results" / "blocked_sphere"
INPUTS = {"body_shape": "Sphere", "diameter": 2.0 * R, "half_domain": True, "quarter_domain": True, "mach": MACH,
          "max_iter": 20000}


def blocked_mesh(level, domain="quarter"):
    """The blocked O-grid of one level (see the module docstring); domain "half" for the half-domain experiment."""
    n, n1, n2 = LEVELS[level]
    b, g = sphere_ogrid(radius=R, far_radius=FAR, domain=domain, n_around=n, n_radial=n1 + n2)
    # a radial edge: from an inner (sphere) vertex to its outer copy
    radial = next((a, c) for a, c in b.edges() if
                  abs(np.linalg.norm(b.vertices[a]) - R) < 1e-12 and abs(np.linalg.norm(b.vertices[c]) - FAR) < 1e-12
                  or abs(np.linalg.norm(b.vertices[c]) - R) < 1e-12 and abs(np.linalg.norm(b.vertices[a]) - FAR) < 1e-12)
    a, c = radial if np.linalg.norm(b.vertices[radial[0]]) < np.linalg.norm(b.vertices[radial[1]]) else radial[::-1]
    made = b.split(a, c, (SPLIT - R) / (FAR - R), op="shell")
    mid = made["vertices"][tuple(sorted((a, c)))]
    for v in made["vertices"].values():                 # the split vertices onto the sphere of radius SPLIT
        b.move_vertex(v, b.vertices[v] / np.linalg.norm(b.vertices[v]) * SPLIT)
    # ... and the interior faces between them too: without this they stay flat and sag inside the sphere of radius
    # SPLIT by up to 0.3 R in the middle of each block face (an uneven shell; in the half domain inverted cells)
    from aeroflowsim.blocking import shapes
    g.add("shell", shapes.Sphere((0.0, 0.0, 0.0), SPLIT), is_surface=False)
    split_vertices = set(made["vertices"].values())
    for key in b.sides():
        if set(key) <= split_vertices:
            b.side_assoc[key] = {"surface": "shell", "patch": "", "type": "wall"}
    b.set_count(a, mid, n1)
    b.set_count(mid, c, n2)
    b.set_law(mid, c, {"kind": "geometric", "h1": (SPLIT - R) / n1})
    mesh = mesh_blocking(b, g, info={"study": "blocked sphere", "level": level})
    assert np.all(mesh.cell_types == HEXAHEDRON)
    return mesh


def _p_levels(p_inf):
    return p_inf, normal_shock(MACH, 1.4)["p2_p1"] * p_inf


SHOCK_RADIUS = R / 0.634       # radius of curvature of the bow shock at the axis: Van Dyke & Gordon R_b / R_s = 0.634 [m]


def known_shock_field(mesh, delta, p_inf):
    """Cell averages (C,) of a pressure jump whose nose point is at x = -R - delta (p_inf ahead, p2 behind), 5 x 5 x 5
    points per cell. The jump is a sphere of radius SHOCK_RADIUS (the curvature of the real bow shock at the axis), not
    a plane: on cells that are thin spherical shells a PLANE cuts every shell at an angle away from the axis and the
    test then measures that angle, not the ruler (found 16 Nov 2026: a plane read +8 % on the coarse blocked mesh)."""
    p1, p2 = _p_levels(p_inf)
    corners = mesh.nodes[mesh.cell_nodes[:, :8]]                    # (C, 8, 3)
    t = (np.arange(5) + 0.5) / 5.0
    behind = np.zeros(mesh.n_cells)
    signs = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))
    vertex = -R - delta                                            # the shock's nose point on the axis [m]
    centre = np.array([vertex + SHOCK_RADIUS, 0.0, 0.0])           # centre of the curved (spherical) shock [m]
    for u in t:
        for v in t:
            for w in t:
                weights = np.array([(u if a else 1 - u) * (v if b else 1 - v) * (w if c else 1 - w) for a, b, c in signs])
                point = np.einsum("ckj,k->cj", corners, weights)
                if SHOCK_RADIUS == np.inf:
                    behind += point[:, 0] >= vertex
                else:
                    behind += np.linalg.norm(point - centre, axis=1) <= SHOCK_RADIUS
    share = behind / t.size**3
    return p1 + share * (p2 - p1)


def ruler_reading(out, field):
    """standoff_3d of `out` with its pressure replaced by `field`."""
    saved = out.result.fields["p"].values
    out.result.fields["p"].values = field
    try:
        return V.standoff_3d(out, MACH)
    finally:
        out.result.fields["p"].values = saved


def calibrate(out, reading, p_inf):
    """The exact stand-off whose known-shock field the ruler reads as `reading` (bisection)."""
    lo, hi = reading - 0.05, reading + 0.05
    f = lambda d: ruler_reading(out, known_shock_field(out.mesh, d * R, p_inf)) - reading      # noqa: E731
    f_lo, f_hi = f(lo), f(hi)
    if not f_lo < 0.0 < f_hi:
        return float("nan")
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if f(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def ruler(levels=LEVELS):
    rows = {}
    for level in levels:
        mesh = blocked_mesh(level)
        out = aeroflowsim.run_case("cases/external_3d", {**INPUTS, "max_iter": 1}, mesh=mesh)
        p_inf = out.params["p_inf"]
        rows[level] = {"cells": mesh.n_cells}
        for exact in (0.2130, 0.2139, 0.2154, 0.2175):
            read = ruler_reading(out, known_shock_field(mesh, exact * R, p_inf))
            rows[level][f"{exact:.4f}"] = read
            print(f"{level:7s} {mesh.n_cells:8,d} cells  exact {exact:.4f} R  read {read:.5f} R  "
                  f"bias {100 * (read / exact - 1):+.3f} %", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ruler.json").write_text(json.dumps(rows, indent=1))


class FallbackRecorder:
    """Counts, per mesh face, how often it fell back to first order during the last `window` residuals."""

    def __init__(self, window=200):
        from aeroflowsim.euler.solver import EulerSolver
        self.window, self.calls, self.history = window, 0, []
        original = EulerSolver._residual_numba
        recorder = self

        def wrapped(solver, U, second_order, W):
            out = original(solver, U, second_order, W)
            recorder.history.append(np.flatnonzero(solver.kernels.bad).copy())
            recorder.history = recorder.history[-recorder.window:]
            recorder.calls += 1
            return out
        EulerSolver._residual_numba = wrapped

    def faces(self):
        if not self.history:
            return np.zeros(0, dtype=np.int64), np.zeros(0)
        allf = np.concatenate(self.history)
        faces, counts = np.unique(allf, return_counts=True)
        return faces, counts / len(self.history)


def _free_memory_gb():
    """Available physical memory [GB] (Windows: GlobalMemoryStatusEx; elsewhere /proc/meminfo)."""
    if sys.platform == "win32":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        status = Status()
        status.dwLength = ctypes.sizeof(Status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.ullAvailPhys / 2**30
    text = Path("/proc/meminfo").read_text()
    return int(text.split("MemAvailable:")[1].split()[0]) / 2**20


def run(level, grad, extra=None, tag=""):
    """One run; extra = more template inputs (one change at a time), tag = suffix of the result file."""
    free = _free_memory_gb()
    print(f"free memory {free:.1f} GB", flush=True)
    if free < 6.0:
        raise SystemExit("less than 6 GB free: close other programs first")
    extra = dict(extra or {})
    domain = extra.pop("domain", "quarter")
    mesh = blocked_mesh(level, domain)
    if domain == "half":
        extra["quarter_domain"] = False
    recorder = FallbackRecorder()
    t0 = time.time()
    last = [0.0]

    def progress(it, res, info=None):
        if time.time() - last[0] > 60.0:
            last[0] = time.time()
            print(f"  it {it:6d}  residual {res:.3e}", flush=True)
    out = aeroflowsim.run_case("cases/external_3d", {**INPUTS, "gradient": GRADIENTS[grad], **(extra or {})}, mesh=mesh,
                               progress=progress)
    r = out.result
    p_inf = out.params["p_inf"]
    row = {"level": level, "gradient": GRADIENTS[grad], "extra": extra or {}, "cells": mesh.n_cells, "status": r.info["status"],
           "iterations": r.iterations, "converged": bool(r.converged), "time": time.time() - t0,
           "positivity_total": r.info["positivity_events"], "positivity_last": r.info.get("positivity_last")}
    if r.info["status"] != "diverged":
        from aeroflowsim.gases import gas_model
        gamma = float(gas_model(out.params["gas"]).gamma(out.params["T_inf"]))
        rho = r.fields["rho"].values
        rho_inf = float(rho[np.argmin(mesh.cell_centres[:, 0])])
        p_fit, s_fit = V.nose_values(mesh, r.fields["p"].values, rho, p_inf, rho_inf, gamma)
        pitot, s_exact = V.exact_nose(MACH, gamma)
        reading = V.standoff_3d(out, MACH)
        T0 = r.fields["T0"].values
        T0_inf = float(T0[np.argmin(mesh.cell_centres[:, 0])])
        fore = mesh.cell_centres[:, 0] < -0.3 * R                  # total temperature must be constant (steady Euler)
        row["T0_error_forebody_max"] = float(np.abs(T0[fore] / T0_inf - 1.0).max())
        row["T0_error_forebody_mean"] = float(np.abs(T0[fore] / T0_inf - 1.0).mean())
        row.update({"standoff_read": reading, "standoff_calibrated": calibrate(out, reading, p_inf),
                    "p_nose": p_fit / pitot, "s_nose": s_fit / s_exact, "Cd": r.key_numbers["Cd"][0]})
        faces, rate = recorder.faces()
        if len(faces) and faces.max() < mesh.n_faces:
            fc = mesh.face_centres[faces]
            radius = np.linalg.norm(fc, axis=1)
            row["fallback_faces"] = int(len(faces))
            row["fallback_per_iteration"] = float(rate.sum())
            row["fallback_where"] = {
                "radius_over_R_min_max": [float(radius.min() / R), float(radius.max() / R)],
                "x_over_R_min_max": [float(fc[:, 0].min() / R), float(fc[:, 0].max() / R)],
                "share_behind_the_sphere_x_gt_0": float(np.mean(fc[:, 0] > 0.0)),
                "share_on_the_wall": float(np.mean(radius < R * 1.0001)),
                "worst": [[float(v) for v in fc[k] / R] + [float(rate[k])] for k in np.argsort(-rate)[:5]]}
    print(json.dumps(row, indent=1), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{level}_{grad}{tag}.json").write_text(json.dumps(row, indent=1))


def table():
    from aeroflowsim.gci import three_mesh
    rows = {p.stem: json.loads(p.read_text()) for p in sorted(OUT.glob("*_*.json"))}
    print("| run | cells | status | iterations | converged | time [s] | stand-off read | calibrated | nose p / pitot |"
          " nose entropy / exact | Cd | fallbacks / it (last) |")
    for name, r in rows.items():
        print(f"| {name} | {r['cells']:,} | {r['status']} | {r['iterations']:,} | {r['converged']} | {r['time']:.0f} | "
              f"{r.get('standoff_read', float('nan')):.5f} | {r.get('standoff_calibrated', float('nan')):.5f} | "
              f"{r.get('p_nose', float('nan')):.5f} | {r.get('s_nose', float('nan')):.5f} | {r.get('Cd', float('nan')):.5f} "
              f"| {r.get('positivity_last')} |")
    for grad in GRADIENTS:
        trio = [rows.get(f"{lv}_{grad}") for lv in ("fine", "medium", "coarse")]
        if all(trio):
            for key in ("standoff_calibrated", "p_nose", "s_nose"):
                f1, f2, f3 = (t[key] for t in trio)
                print(grad, key, three_mesh((1.0, 1.5, 2.25), (f1, f2, f3)))


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "ruler"
    if command == "ruler":
        ruler(sys.argv[2:] or LEVELS)
    elif command == "run":
        run(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]) if len(sys.argv) > 4 else None,
            sys.argv[5] if len(sys.argv) > 5 else "")
    elif command == "table":
        table()
    else:
        raise SystemExit(__doc__)
