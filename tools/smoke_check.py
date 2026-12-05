# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Smoke check of the first-hour requests: does a new user's first run of the body template work with its defaults?

    python tools/smoke_check.py          writes validation/results/smoke_check.md (about 10 runs, minutes)

Each run is the external_2d template with ITS DEFAULTS exactly as the chat sets them (Euler, the default unstructured
triangle mesh, the triangle update limit, maximum iterations 20,000), only the shape and the Mach number changed. The
chat's self-repair is NOT used here: the table shows the raw default behaviour. Rerun it before every release.

This is not a validation (no reference values) and not the full robustness sweep (every shape x Mach 0.5-6 x mesh
type x flow model, gap register): it covers the five bodies testers try first, at Mach 2 and 3.
"""

import sys
import tempfile
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SHAPES = (("Nose cone (Von Karman, flat base)", {"shape": "Nose cone (ogive, Haack, power series)",
                                                  "nose_cone.kind": "Von Karman (LD-Haack)"}),
          ("Wedge 10 deg", {"shape": "Wedge", "wedge.half_angle": 10.0}),
          ("Cone 15 deg", {"shape": "Conical nose cone", "cone.half_angle": 15.0}),
          ("NACA 0012", {"shape": "NACA 4-digit airfoil", "naca4.digits": "0012"}),
          ("Cylinder", {"shape": "Circular cylinder"}))
MACHS = (2.0, 3.0)


def run_one(values) -> dict:
    """One project from the template defaults + `values`, run from scratch; the software's own verdict."""
    from aeroflowsim.checks import run_verdict
    from aeroflowsim.project import Project, run_project
    folder = Path(tempfile.mkdtemp()) / "smoke.afsproj"
    project = Project.create(str(ROOT / "cases" / "external_2d"), folder)
    for key, value in values.items():
        project.set_value(key, value)
    project.save()
    t0 = time.perf_counter()
    try:
        run_project(project, fresh=True)
    except Exception as error:      # noqa: BLE001 - a failure is a row of the table, not a crash of the check
        return {"status": f"error: {type(error).__name__}: {str(error)[:80]}", "seconds": time.perf_counter() - t0}
    payload = project.load_results()
    result = payload["result"]
    status, _text = run_verdict(result, payload.get("checks", []))
    cd = (result.key_numbers.get("Cd") or [None])[0] if status != "diverged" else None
    return {"status": status, "iterations": int(result.iterations), "seconds": time.perf_counter() - t0,
            "cells": (project.steps.get("mesh") or {}).get("cells"), "Cd": cd}


def main():
    rows = []
    for name, values in SHAPES:
        for mach in MACHS:
            out = run_one({**values, "mach": mach})
            rows.append((name, mach, out))
            print(f"{name:36s} M {mach:g}: {out['status']} {out.get('iterations', '')} it, {out['seconds']:.0f} s, "
                  f"Cd {out.get('Cd')}", flush=True)
    lines = [f"# Smoke check of the first-hour requests ({date.today().isoformat()})", "",
             "external_2d with its defaults (Euler, default triangle mesh, triangle update limit, self-repair off); "
             "made by tools/smoke_check.py. Not a validation: no reference values.", "",
             "| Body | Mach | Result | Iterations | Cells | Time [s] | Cd |", "|---|---:|---|---:|---:|---:|---:|"]
    for name, mach, out in rows:
        cd = f"{out['Cd']:.4f}" if out.get("Cd") is not None else "-"
        lines.append(f"| {name} | {mach:g} | {out['status']} | {out.get('iterations', '-'):,} | "
                     f"{out.get('cells') or '-'} | {out['seconds']:.0f} | {cd} |"
                     if isinstance(out.get("iterations"), int) else
                     f"| {name} | {mach:g} | {out['status']} | - | - | {out['seconds']:.0f} | - |")
    bad = [r for r in rows if r[2]["status"] != "converged"]
    lines += ["", f"**{len(rows) - len(bad)} of {len(rows)} converged.**"]
    path = ROOT / "validation" / "results" / "smoke_check.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Written", path)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
