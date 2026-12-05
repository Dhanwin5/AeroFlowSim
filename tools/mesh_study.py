# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Mesh refinement study of the external_2d defaults (CLAUDE.md rule 20): is the default mesh fine enough for Cd?

    python tools/mesh_study.py [factor ...]     writes validation/results/mesh_study_external_2d.md (+ .json)

For the five first-hour bodies at Mach 2 and 3 (as tools/smoke_check.py) the template is run with its defaults on
five meshes: the surface and far-field cell sizes are multiplied by FACTORS (2, sqrt 2, 1 = the default, 1/sqrt 2,
1/2), everything else (growth rate, domain, numerics: the triangle-mesh settings) unchanged, so the meshes are a
systematic refinement with h = (1 / cells)^(1/2). The Grid Convergence Index (gci.py, Roache 1998 / Celik et al.
2008) of the three finest meshes gives the observed order and the extrapolated Cd; the table shows how far each
mesh's Cd is from it, and the run time of each mesh.
"""

import json
import math
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.smoke_check import MACHS, SHAPES  # noqa: E402

FACTORS = (2.0, math.sqrt(2.0), 1.0, 1.0 / math.sqrt(2.0), 0.5)     # x the default cell sizes


def run(values) -> dict:
    from aeroflowsim.checks import run_verdict
    from aeroflowsim.project import Project, run_project
    project = Project.create(str(ROOT / "cases" / "external_2d"), Path(tempfile.mkdtemp()) / "study.afsproj")
    for key, value in values.items():
        project.set_value(key, value)
    project.save()
    t0 = time.perf_counter()
    run_project(project, fresh=True)
    payload = project.load_results()
    status, _t = run_verdict(payload["result"], payload.get("checks", []))
    numbers = payload["result"].key_numbers
    return {"status": status, "iterations": int(payload["result"].iterations), "seconds": time.perf_counter() - t0,
            "cells": int((project.steps.get("mesh") or {}).get("cells") or 0),
            "Cd": (numbers.get("Cd") or [None])[0] if status != "diverged" else None}


def main(argv):
    from aeroflowsim.discovery import load_case
    from aeroflowsim.gci import three_mesh
    from aeroflowsim.parameters import defaults
    factors = tuple(float(a) for a in argv) or FACTORS
    base = defaults(load_case(str(ROOT / "cases" / "external_2d")).parameters())
    out = []
    for name, shape in SHAPES:
        for mach in MACHS:
            rows = []
            for f in factors:
                values = {**shape, "mach": mach, "surface_size": base["surface_size"] * f,
                          "farfield_size": base["farfield_size"] * f}
                r = run(values)
                r["factor"] = f
                rows.append(r)
                print(f"{name} M{mach:g} x{f:.3g}: {r['status']} {r['cells']} cells {r['iterations']} it "
                      f"{r['seconds']:.0f} s Cd {r['Cd']}", flush=True)
            ok = [r for r in rows if r["status"] == "converged" and r["Cd"] is not None]
            finest = sorted(ok, key=lambda r: -r["cells"])[:3]
            study = {"body": name, "mach": mach, "rows": rows}
            if len(finest) == 3:
                h = [(1.0 / r["cells"]) ** 0.5 for r in finest]
                try:
                    g = three_mesh(h, [r["Cd"] for r in finest])
                    study.update(p=g.p, extrapolated=g.extrapolated, gci_fine=g.gci_fine,
                                 asymptotic=g.asymptotic_ratio, oscillatory=g.oscillatory)
                except (ValueError, ZeroDivisionError, FloatingPointError) as error:
                    study["gci_error"] = str(error)
            out.append(study)
    folder = ROOT / "validation" / "results"
    (folder / "mesh_study_external_2d.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    lines = ["# Mesh refinement study of the external_2d defaults", "",
             "Made by tools/mesh_study.py: surface and far-field cell sizes x factor (1 = the template default), "
             "everything else the default (Euler, triangle-mesh settings). GCI of the three finest meshes "
             "(gci.three_mesh, h = (1/cells)^(1/2)); 'from extrapolated' = (Cd - Cd_ext) / Cd_ext.", ""]
    for s in out:
        head = f"## {s['body']}, Mach {s['mach']:g}"
        if "extrapolated" in s:
            head += (f" - Cd extrapolated {s['extrapolated']:.5g}, observed order {s['p']:.2g}, GCI fine "
                     f"{100 * s['gci_fine']:.2g} %" + (" (oscillating)" if s["oscillatory"] else ""))
        lines += [head, "", "| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |",
                  "|---:|---:|---|---:|---:|---:|---:|"]
        for r in s["rows"]:
            diff = (f"{100 * (r['Cd'] - s['extrapolated']) / s['extrapolated']:+.2f} %"
                    if r["Cd"] is not None and "extrapolated" in s else "-")
            lines.append(f"| {r['factor']:.3g} | {r['cells']:,} | {r['status']} | {r['iterations']:,} | "
                         f"{r['seconds']:.0f} | {r['Cd'] if r['Cd'] is None else f'{r['Cd']:.5f}'} | {diff} |")
        lines.append("")
    (folder / "mesh_study_external_2d.md").write_text("\n".join(lines), encoding="utf-8")
    print("Written", folder / "mesh_study_external_2d.md")


if __name__ == "__main__":
    main(sys.argv[1:])
