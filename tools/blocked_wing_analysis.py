# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later
"""The three-level study of the ONERA M6 on the blocked wing C-grid (wing tip blocking stage), from the saved runs of
tools/blocked_wing_study.py: a table (cells, iterations, residual, CL, CD, Cp RMS per section), the observed order
and the Grid Convergence Index of CL, CD and the mean Cp RMS (aeroflowsim/gci.py, Celik et al. 2008), and pictures of
Cp along the six sections against Schmitt & Charpin's experiment.

Usage:  python tools/blocked_wing_analysis.py [coarse_name medium_name fine_name]
        (default: coarse_s medium fine_s, the files validation/results/blocked_wing/<name>.json)
"""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aeroflowsim import gci  # noqa: E402
from validation.onera_m6 import validate as V  # noqa: E402

OUT = ROOT / "validation" / "results" / "blocked_wing"


def load(name):
    row = json.loads((OUT / f"{name}.json").read_text())
    history = np.load(OUT / f"{name}_history.npz")
    row["final_residual"] = float(np.asarray(history["residuals"])[-1])
    return row


def main(names=("coarse_s", "medium", "fine_s")):
    rows = [load(n) for n in names]
    print(f"{'level':8s} {'cells':>10s} {'iter':>6s} {'stop':>6s} {'residual':>9s} {'CL':>8s} {'CD':>8s} "
          f"{'Cp RMS':>7s}  " + "  ".join(f"s{k}" for k in V.SECTIONS))
    for r in rows:
        stop = str(r.get("settled_at") or "max")
        print(f"{r['level']:8s} {r['cells']:10,d} {r['iterations']:6d} {stop:>6s} {r['final_residual']:9.2e} "
              f"{r['CL']:8.5f} {r['CD']:8.5f} {r['cp_rms']:7.4f}  " + "  ".join(f"{v:.4f}" for v in r["rms"].values()))
    # cell size h ~ (1 / cells)^(1/3) in 3D; gci.three_mesh wants fine, medium, coarse
    h = [r["cells"] ** (-1.0 / 3.0) for r in rows[::-1]]
    print("\nGrid study (Celik et al. 2008; fine -> medium -> coarse, h = cells^(-1/3)):")
    for key, label in (("CL", "CL"), ("CD", "CD"), ("cp_rms", "mean Cp RMS")):
        phi = [r[key] for r in rows[::-1]]
        try:
            res = gci.three_mesh(h, phi)
            print(f"  {label:12s} fine {phi[0]:.5f}  observed order {res.p:.2f}  extrapolated {res.extrapolated:.5f}  "
                  f"GCI fine {100 * res.gci_fine:.2f} %  asymptotic ratio {res.asymptotic_ratio:.2f}  {'(oscillatory)' if res.oscillatory else ''}")
        except (ValueError, ZeroDivisionError) as error:
            print(f"  {label:12s} {error}")
    pictures(names)


def pictures(names):
    """Cp along the six sections: each level against the experiment (validation/results/blocked_wing/sections.png)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 3, figsize=(15, 8.5))
    styles = {0: ("tab:blue", ":"), 1: ("tab:orange", "--"), 2: ("tab:red", "-")}
    for ax, (k, eta) in zip(axes.ravel(), V.SECTIONS.items()):
        for side in ("u", "l"):
            exp = np.loadtxt(V.DATA / f"cp{k}{side}.ex")
            ax.plot(exp[:, 0], -exp[:, 1], "ko", ms=3.5, label="experiment" if side == "u" else None)
        for n, name in enumerate(names):
            path = OUT / f"{name}_sections.npz"
            if not path.exists():
                continue
            data = np.load(path)
            colour, line = styles[n]
            for side in ("u", "l"):
                xy = data[f"s{k}{side}"]
                ax.plot(xy[:, 0], xy[:, 1], color=colour, ls=line, lw=1.4, label=name if side == "u" else None)
        ax.invert_yaxis()
        ax.set_title(f"section {k}: y/b = {eta}")
        ax.set_xlabel("x/c")
        ax.set_ylabel("Cp")
        ax.grid(alpha=0.3)
    axes[0, 0].legend(fontsize=8)
    fig.suptitle("ONERA M6, Euler, M 0.8395, 3.06 deg: blocked C-grid vs Schmitt & Charpin")
    fig.tight_layout()
    path = OUT / "sections.png"
    fig.savefig(path, dpi=120)
    print(f"\nPictures: {path}")


if __name__ == "__main__":
    main(tuple(sys.argv[1:4]) if len(sys.argv) >= 4 else ("coarse_s", "medium", "fine_s"))
