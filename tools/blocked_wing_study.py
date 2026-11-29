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
        python tools/blocked_wing_study.py run2 LEVEL MAX_ITER TAG [START_FROM] [FLOW_JSON]
                    a run that (1) starts from the final flow of another run (START_FROM, e.g. "coarse_s", interpolated
                    onto this mesh) instead of the free stream, (2) saves a checkpoint every 15 minutes and carries on
                    from it if it is started again, (3) STOPS when the forces have settled (CL and CD vary by less
                    than SETTLE_RELATIVE of their value over the last SETTLE_WINDOW iterations, at least SETTLE_MIN
                    iterations done: on the medium run of 24 Nov this rule stops at 16,250 iterations with CL and CD
                    equal to the final values to 7 digits), and (4) saves its final flow for the next run.
                    FLOW_JSON: solver inputs to change, e.g. {"limiter": "..."} for a controlled experiment.
                    The number of threads: environment variable AEROFLOWSIM_THREADS.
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


# the stopping rule; the environment variables AFS_SETTLE_WINDOW / _RELATIVE / _MIN change it for one run (the run's
# JSON records what was used)
SETTLE_WINDOW = int(__import__("os").environ.get("AFS_SETTLE_WINDOW", 2000))        # iterations, forces steady [-]
SETTLE_RELATIVE = float(__import__("os").environ.get("AFS_SETTLE_RELATIVE", 2e-5))  # largest change of CL, CD [-]
SETTLE_MIN = int(__import__("os").environ.get("AFS_SETTLE_MIN", 3000))              # iterations of this run first


class Progress:
    """Prints a progress line to the log every `every` iterations while a run goes on: the iteration, the residual,
    the force monitors the solver passes (CL, CD ...), the time so far and an estimate of the time left (from the
    speed of the last block of iterations), so a long run can be followed with  tail -f  on its log."""

    def __init__(self, max_iter, every=250, settle=False, first=0):
        self.max_iter, self.every = int(max_iter), int(every)
        self.start = self.last_time = time.time()
        self.last_iter = self.first = int(first)
        self.settle = settle
        self.forces = {}                # {iteration: (CL, CD)} every `every` iterations (for the settle rule)
        self.settled_at = None

    def settled(self, iteration) -> bool:
        """True when CL and CD have both varied by less than SETTLE_RELATIVE of their value over the last
        SETTLE_WINDOW iterations (and at least SETTLE_MIN iterations of this run are done)."""
        if iteration - self.first < SETTLE_MIN:
            return False
        window = [v for it, v in self.forces.items() if it >= iteration - SETTLE_WINDOW]
        if len(window) < SETTLE_WINDOW // self.every:
            return False
        cl, cd = np.array(window).T
        return bool(np.ptp(cl) < SETTLE_RELATIVE * abs(cl[-1]) and np.ptp(cd) < SETTLE_RELATIVE * abs(cd[-1]))

    def __call__(self, iteration, residual, info=None):
        if iteration % self.every and iteration != 1:
            return False
        if isinstance(info, dict):
            values = info.get("monitors", {})
            if "Cy" in values and "Cd" in values:
                self.forces[iteration] = (float(values["Cy"]), float(values["Cd"]))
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
              f"{monitors}  elapsed {(now - self.start) / 3600:.2f} h  left at most {left / 3600:.2f} h", flush=True)
        if self.settle and self.settled(iteration):
            self.settled_at = iteration
            print(f"[progress] the forces have settled at iteration {iteration} (CL and CD changed by less than "
                  f"{SETTLE_RELATIVE:g} of their value over the last {SETTLE_WINDOW} iterations): stopping", flush=True)
            return True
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


def run2(level, max_iter, tag, start_from=None, flow=None):
    """See the module docstring (run2): interpolated start, checkpoints, stop when the forces have settled."""
    from aeroflowsim.euler.initial import PRIMITIVE_KEYS
    from aeroflowsim.result_io import continuation_data
    name = f"{level}{tag}"
    autosave = OUT / f"{name}_autosave"
    OUT.mkdir(parents=True, exist_ok=True)
    mesh, quality = blocked_mesh(level)
    print(json.dumps(quality), flush=True)
    area = 0.5 * (V.C_ROOT + V.chord_at(V.B)) * V.B
    params = {"mach": V.MACH, "alpha": 0.0, "beta": V.INCIDENCE, "half_domain": True, "reference_area": 2.0 * area,
              "reference_length": 0.64607, "max_iter": int(max_iter), **(flow or {})}
    extras = {"autosave": {"path": str(autosave), "every_s": float(__import__("os").environ.get("AFS_AUTOSAVE_S", 900))}}
    restart, first = None, 0
    if (autosave / "run.npz").is_file():
        restart = continuation_data(autosave / "run.npz")
        first = int(restart["iterations"])
        print(f"[progress] carrying on from the checkpoint at iteration {first}", flush=True)
    elif start_from:
        source = np.load(OUT / f"{start_from}_flow.npz")
        extras["interpolate"] = {"centres": source["centres"], "W": source["W"], "norm": None}
        print(f"[progress] starting from the flow of {start_from}, interpolated onto this mesh", flush=True)
    progress = Progress(int(max_iter), settle=True, first=first)
    out = aeroflowsim.run_case("cases/external_3d", params, mesh=mesh, progress=progress, restart=restart,
                               extras=extras)
    r = out.result
    keys = PRIMITIVE_KEYS[3]
    np.savez(OUT / f"{name}_flow.npz", centres=mesh.cell_centres, W=np.array([r.fields[k].values for k in keys]))
    rms, curves = {}, {}
    for k, eta in V.SECTIONS.items():
        comp = V.section_cp(out, eta)
        diffs = []
        for side in ("u", "l"):
            exp = np.loadtxt(V.DATA / f"cp{k}{side}.ex")
            x, cp = comp[side]
            o = np.argsort(x)
            curves[f"s{k}{side}"] = np.column_stack([x[o], cp[o]])          # computed Cp along the section
            diffs.append(np.interp(exp[:, 0], x[o], cp[o]) + exp[:, 1])
        d = np.concatenate(diffs)
        rms[str(k)] = float(np.sqrt(np.mean(d * d)))
    np.savez(OUT / f"{name}_sections.npz", **curves)
    row = {"level": level, "tag": tag, "start_from": start_from, "flow": flow or {}, **quality,
           "iterations": int(r.iterations), "settled_at": progress.settled_at, "converged": bool(r.converged),
           "settle_rule": {"window": SETTLE_WINDOW, "relative": SETTLE_RELATIVE, "min": SETTLE_MIN},
           "threads": __import__("aeroflowsim.compute", fromlist=["threads"]).threads(),
           "time": float(r.key_numbers["wall_time"][0]), "rms": rms, "cp_rms": float(np.mean(list(rms.values()))),
           "CL": float(r.key_numbers.get("Cy", (float("nan"),))[0]), "CD": float(r.key_numbers["Cd"][0])}
    np.savez(OUT / f"{name}_history.npz", residuals=np.asarray(r.residuals, float),
             **{k: np.asarray(v) for k, v in r.series.items()})
    row["info"] = {k: v for k, v in r.info.items() if isinstance(v, (int, float, str, bool))}
    (OUT / f"{name}.json").write_text(json.dumps(row, indent=1))
    print(json.dumps(row), flush=True)
    print("[progress] FINISHED", flush=True)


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
    elif command == "run2":
        run2(sys.argv[2], int(sys.argv[3]), sys.argv[4], (sys.argv[5] or None) if len(sys.argv) > 5 else None,
             json.loads(sys.argv[6]) if len(sys.argv) > 6 else None)
    elif command == "run":
        run(sys.argv[2], *(sys.argv[3:5]), *([json.loads(sys.argv[5])] if len(sys.argv) > 5 else []))
    else:
        table()
