# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later
"""ONERA M6 on the BLOCKED wing C-grid (wing tip blocking stage): a refinement study, not (yet) a validation case.

The mesh comes from the Blocking tab's wing template (gui/blocking_logic.suggest_wing + with_template) on the STEP file
of validation/onera_m6 (validate.write_step) in the same Enclosure3D box (upstream 5, downstream 8, lateral 5 L, half
domain): coarse / medium / fine are one refinement family (1.5 times the cells per direction). The flow is the
validation case's: external_3d, Euler, M 0.8395, incidence 3.06 deg given as the sideslip beta (the span is +y), max
12,000 iterations; measured the same way: Cp at the six sections y/b = 0.20 ... 0.95 against Schmitt & Charpin
(validate.section_cp), RMS per section and the mean of the six (the tetrahedral mesh of the validation case: 0.0945).

Usage:  python tools/blocked_wing_study.py mesh LEVEL     the mesh only: cells and quality numbers
        python tools/blocked_wing_study.py run LEVEL [MAX_ITER TAG SETTINGS_JSON]   one flow run (JSON + convergence history in
                                                          validation/results/blocked_wing/)
        python tools/blocked_wing_study.py table          the table of all finished runs
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import aeroflowsim  # noqa: E402
from validation.onera_m6 import validate as V  # noqa: E402

OUT = ROOT / "validation" / "results" / "blocked_wing"


def blocked_mesh(level, extra=None):
    """The blocked mesh of one level and its quality numbers."""
    from aeroflowsim import mesh_quality as Q
    from aeroflowsim.geometry_model import GeometryDocument, ReplayContext
    from aeroflowsim.geometry_model.document import replay
    from aeroflowsim.geometry_model.operations3d import Enclosure3D, ImportSolid
    from aeroflowsim.gui import blocking_logic as BL
    from aeroflowsim.workspace_mesh import blocked_mesh as make
    import tempfile
    out_dir = Path(tempfile.gettempdir()) / "aeroflowsim_blocked_wing"     # its own copy: the tracked file stays
    out_dir.mkdir(exist_ok=True)
    step = V.write_step((out_dir / "onera_m6.step").resolve())
    doc = GeometryDocument([ImportSolid("wing", file=str(step), unit="m", role="solid"),
                            Enclosure3D("domain", kind="box", upstream=5.0, downstream=8.0, lateral=5.0, half=True)],
                           dimension=3)
    ctx = ReplayContext(folder=out_dir)
    suggestion = BL.suggest(replay(doc, ctx), level)
    suggestion.settings.update(extra or {})                  # template settings of an experiment
    new = BL.with_template(doc, suggestion)
    t0 = time.time()
    mesh = make(new, ctx)
    det, no, vr = Q.determinant(mesh), Q.non_orthogonality(mesh), Q.volume_ratio(mesh)
    quality = {"cells": int(mesh.n_cells), "hexahedra": int((mesh.cell_types == 12).sum()),
               "prisms": int((mesh.cell_types == 13).sum()), "negative": int((mesh.cell_volumes <= 0).sum()),
               "det_min": float(np.nanmin(det)), "nonorth_max": float(no.max()), "volratio_max": float(vr.max()),
               "volratio_above_10": int((vr > 10).sum()), "mesh_time": time.time() - t0}
    return mesh, quality


class Progress:
    """Prints a progress line to the log every `every` iterations while a run goes on: the iteration, the residual,
    the force monitors the solver passes (CL, CD ...), the time so far and an estimate of the time left (from the
    speed of the last block of iterations), so a long run can be followed with  tail -f  on its log."""

    def __init__(self, max_iter, every=250):
        self.max_iter, self.every = int(max_iter), int(every)
        self.start = self.last_time = time.time()
        self.last_iter = 0

    def __call__(self, iteration, residual, info=None):
        if iteration % self.every and iteration != 1:
            return False
        now = time.time()
        rate = (now - self.last_time) / max(iteration - self.last_iter, 1)        # [s per iteration]
        self.last_time, self.last_iter = now, iteration
        left = rate * max(self.max_iter - iteration, 0)
        monitors = ""
        if isinstance(info, dict):
            values = info.get("monitors", info)
            monitors = "  ".join(f"{k} {float(v):.6g}" for k, v in values.items()
                                 if isinstance(v, (int, float)) and not isinstance(v, bool))[:200]
        print(f"[progress] iteration {iteration:6d} / {self.max_iter}  residual {float(residual):.3e}  "
              f"{monitors}  elapsed {(now - self.start) / 3600:.2f} h  left about {left / 3600:.2f} h", flush=True)
        return False


def run(level, max_iter=12000, tag="", extra=None):
    mesh, quality = blocked_mesh(level, extra)
    print(json.dumps(quality), flush=True)
    area = 0.5 * (V.C_ROOT + V.chord_at(V.B)) * V.B
    params = {"mach": V.MACH, "alpha": 0.0, "beta": V.INCIDENCE, "half_domain": True, "reference_area": 2.0 * area,
              "reference_length": 0.64607, "max_iter": int(max_iter)}
    out = aeroflowsim.run_case("cases/external_3d", params, mesh=mesh, progress=Progress(int(max_iter)))
    r = out.result
    rms = {}
    for k, eta in V.SECTIONS.items():
        comp = V.section_cp(out, eta)
        diffs = []
        for side in ("u", "l"):
            exp = np.loadtxt(V.DATA / f"cp{k}{side}.ex")
            x, cp = comp[side]
            o = np.argsort(x)
            diffs.append(np.interp(exp[:, 0], x[o], cp[o]) + exp[:, 1])      # the .ex files list -Cp
        d = np.concatenate(diffs)
        rms[str(k)] = float(np.sqrt(np.mean(d * d)))
    row = {"level": level, **quality, "iterations": int(r.iterations), "converged": bool(r.converged),
           "time": float(r.key_numbers["wall_time"][0]), "rms": rms, "cp_rms": float(np.mean(list(rms.values()))),
           "CL": float(r.key_numbers.get("Cy", (float("nan"),))[0]), "CD": float(r.key_numbers["Cd"][0])}
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / f"{level}{tag}_history.npz", residuals=np.asarray(r.residuals, float),
             **{k: np.asarray(v) for k, v in r.series.items()})                  # convergence history, monitors
    row["info"] = {k: v for k, v in r.info.items() if isinstance(v, (int, float, str, bool))}
    (OUT / f"{level}{tag}.json").write_text(json.dumps(row, indent=1))
    print(json.dumps(row), flush=True)


def table():
    rows = [json.loads((OUT / f"{lv}.json").read_text()) for lv in ("coarse", "medium", "fine")
            if (OUT / f"{lv}.json").exists()]
    print("level   cells      iter  conv  time[s]  CL      CD      mean Cp RMS  " + "  ".join(f"s{k}" for k in V.SECTIONS))
    for r in rows:
        print(f"{r['level']:7s} {r['cells']:9,d} {r['iterations']:6d} {str(r['converged']):5s} {r['time']:8.0f} "
              f"{r['CL']:.4f}  {r['CD']:.4f}  {r['cp_rms']:.4f}       " + "  ".join(f"{v:.4f}" for v in r["rms"].values()))


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "table"
    if command == "mesh":
        print(json.dumps(blocked_mesh(sys.argv[2])[1]))
    elif command == "run":
        run(sys.argv[2], *(sys.argv[3:5]), *([json.loads(sys.argv[5])] if len(sys.argv) > 5 else []))
    else:
        table()
