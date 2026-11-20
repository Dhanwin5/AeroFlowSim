# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The 3D quarter nozzle on a BLOCKED butterfly O-grid against the axisymmetric nozzle (structured blocking stage,
part 8): a refinement study, not a validation case. It provides the numbers for registering the butterfly nozzle as a
validation case (tolerances are agreed with the user BEFORE that).

Why a separate study (ledger 19 / 20 of docs/roadmap/structured_blocking.md): the axisymmetric reference itself
depends on the mesh (sharp throat, observed order 1), so the 3D blocks are compared with the RICHARDSON-EXTRAPOLATED
axisymmetric value, and the three 3D meshes must be one refinement family (a constant factor in every direction).

3D meshes: the template's butterfly for cases/nozzle_3d defaults (stations, radii, core size and axial laws of the
medium suggestion, so the geometry of the blocks is the same on every level), with the cell counts scaled by exactly
1.5 per direction: round a quarter 16 / 24 / 36, core to wall 8 / 12 / 18 (core half-width 0.5 R on every level, so the
core cells equal the ring cells), axial counts x 4/3, 2, 3 of the medium suggestion's (rounded; the
first axial cell scaled the same way). The faceting of the circle (cells round a quarter n: polygon / circle area
4 n sin(pi / (2 n)) / (2 pi)) is stated with every run.

Axisymmetric reference: cases/nozzle_axi, structured, nx x nr = 100 x 20, 200 x 40, 400 x 80, 800 x 160; Richardson
extrapolation of the three finest (aeroflowsim/gci.py).

Usage:  python tools/blocked_nozzle_study.py axi            the four axisymmetric runs
        python tools/blocked_nozzle_study.py run LEVEL      one 3D run (coarse / medium / fine)
        python tools/blocked_nozzle_study.py table          the table of all finished runs and the GCI
Results: validation/results/blocked_nozzle/ (one JSON file per run).
"""

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "validation" / "results" / "blocked_nozzle"
SCALE = {"coarse": 4.0 / 3.0, "medium": 2.0, "fine": 3.0}     # axial counts / the medium suggestion's
COUNTS = {"coarse": (16, 8), "medium": (24, 12), "fine": (36, 18)}       # round a quarter (even), core to wall
AXI = [(100, 20), (200, 40), (400, 80), (800, 160)]


def _numbers(out):
    k, r = out.result.key_numbers, out.result
    return {"cells": int(out.mesh.n_cells), "iterations": int(r.iterations), "converged": bool(r.converged),
            "mdot": float(k["mdot"][0]), "F": float(k["F_vacuum"][0]), "Isp": float(k["Isp_vacuum"][0]),
            "time": float(k["wall_time"][0])}


def axi():
    import aeroflowsim
    OUT.mkdir(parents=True, exist_ok=True)
    for nx, nr in AXI:
        out = aeroflowsim.run_case("cases/nozzle_axi", {"mesh_preset": "Custom", "nx": nx, "nr": nr})
        row = _numbers(out)
        (OUT / f"axi_{nx}x{nr}.json").write_text(json.dumps(row, indent=1))
        print(f"axi {nx} x {nr}: {row}")


def blocked_document(level):
    """(case, params, document) of the nozzle_3d defaults with the butterfly blocks of this study level."""
    from aeroflowsim.case import Case
    from aeroflowsim.geometry_model.document import replay
    from aeroflowsim.gui import blocking_logic as BL
    from aeroflowsim.workspace_mesh import ReplayContext, template_document
    case = Case.load(ROOT / "cases" / "nozzle_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    doc = template_document(case)
    built = replay(doc, ReplayContext(case, params))
    base = BL.suggest_duct(built, "medium")
    s = dict(base.settings)
    f = SCALE[level]
    s["n_around"], s["n_radial"] = COUNTS[level]
    s["core"] = 0.5                          # = half / (half + n_radial) on every level: no size jump at the core
    s["n_axial"] = [max(2, int(round(n * f))) for n in base.settings["n_axial"]]
    laws = []
    for entry in base.settings["axial_laws"]:
        if entry:
            law = dict(entry["law"])
            law["h1"] = float(law["h1"]) / f
            entry = {**entry, "law": law}
        laws.append(entry)
    s["axial_laws"] = laws
    new = BL.with_template(doc, BL.Suggestion(base.name, s, 0.0, 0, 0, base.reasons))
    return case, params, new


def run(level):
    import aeroflowsim
    from aeroflowsim.workspace_mesh import mesh_for
    OUT.mkdir(parents=True, exist_ok=True)
    case, params, doc = blocked_document(level)
    t = time.time()
    mesh = mesh_for(case, params, doc)
    mesh_time = time.time() - t
    out = aeroflowsim.run_case(ROOT / "cases" / "nozzle_3d", params, mesh=mesh)
    row = _numbers(out)
    n = COUNTS[level][0]
    row.update({"level": level, "n_around": n, "n_radial": COUNTS[level][1],
                "faceting": 4 * n * math.sin(math.pi / (2 * n)) / (2 * math.pi), "mesh_time": mesh_time})
    (OUT / f"{level}.json").write_text(json.dumps(row, indent=1))
    print(f"{level}: {row}")


def table():
    from aeroflowsim.gci import three_mesh
    rows = {p.stem: json.loads(p.read_text()) for p in sorted(OUT.glob("*.json"))}
    print("| run | cells | converged | iterations | time [s] | mdot [kg/s] | F vacuum [N] | Isp vacuum [s] | faceting |")
    print("|---|---:|---|---:|---:|---:|---:|---:|---:|")
    for name, r in rows.items():
        print(f"| {name} | {r['cells']:,} | {r['converged']} | {r['iterations']:,} | {r['time']:.0f} | {r['mdot']:.6e} | "
              f"{r['F']:.6e} | {r['Isp']:.3f} | {r.get('faceting', float('nan')):.5f} |")
    axi_rows = [rows.get(f"axi_{nx}x{nr}") for nx, nr in AXI[1:]]
    ext = {}
    if all(axi_rows):
        for key in ("mdot", "F", "Isp"):
            fine, medium, coarse = (r[key] for r in axi_rows[::-1])
            g = three_mesh((1.0, 2.0, 4.0), (fine, medium, coarse))
            ext[key] = g.extrapolated
            print(f"axisymmetric {key}: {g}")
    three = [rows.get(level) for level in ("fine", "medium", "coarse")]
    if all(three):
        for key in ("mdot", "F", "Isp"):
            h = [r["cells"] ** (-1.0 / 3.0) for r in three]               # cell size ~ cells^(-1/3)
            g = three_mesh(h, [r[key] for r in three])
            print(f"3D blocked {key}: {g}")
            if key in ext:
                for level, r in zip(("fine", "medium", "coarse"), three):
                    print(f"   {level}: 3D / extrapolated axi = {r[key] / ext[key]:.5f} "
                          f"(faceting {r['faceting']:.5f})")
                print(f"   extrapolated 3D / extrapolated axi = {g.extrapolated / ext[key]:.5f}")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "table"
    if command == "axi":
        axi()
    elif command == "run":
        run(sys.argv[2])
    else:
        table()
