# 3D shock stability on tetrahedra - a strong bow shock that settles on fine tetrahedra

**Model: Opus** (new numerics: shock-capturing dissipation on simplex meshes, its verification and full 2D / 3D
re-validation; many design decisions).

Second of five stages that bring 3D to the 2D Euler solver standard (see `docs/audit_3d_vs_2d.md`):
1. 3D accuracy on tetrahedra (done except the sphere) - **2. 3D shock stability on tetrahedra** (this file) -
3. 3D Results workspace = 2D Results workspace - 4. 3D geometry sketching and 3D mesh import - 5. 3D turbulence
validation, corrected docs, 3D release. Nothing about 3D is announced before all of them are done.

Paste everything below the line into ONE new Claude Code session.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder `C:\Projects\CFD software`, GitHub `Dhanwin5/AeroFlowSim`). I am a beginner
programmer who knows aerospace engineering and CFD theory. **Quality is the only goal; there is no time box.** The
standard is the 2D Euler solver: results that pass their pre-registered validation, explained in plain words.

1. Start: read `CLAUDE.md`, `docs/gap_register.md`, `docs/audit_3d_vs_2d.md`, this file (create the ledger at the
   bottom), the ledger of `docs/roadmap/3d_accuracy_on_tetrahedra.md` (entries 1e and **1g**: everything already
   ruled out), `docs/theory_manual.md` sections 12.2 (HLLC / HLLE hybrid, carbuncle), 13i, 13k and **13l**,
   `validation/report.md` (euler3d_sphere, euler2d_cylinder_triangles), and `aeroflowsim/euler/flux.py`,
   `kernels.py` (the Numba face loop), `solver.py`, `tools/tet_accuracy_study.py`. Write a short plan in plain words,
   then start.
2. **No SHORTFALL is acceptable as the end state.** Never retune a tolerance or reference to pass; ASK before any
   reference, tolerance or set-up change.
3. **Process rules (learned in the stage before):** "done" means `validation/report.md` says PASS after a run you
   read; test every new measurement on a known field first; a refinement study before registering any mesh; failures
   are diagnosed, not rationalised; no claim without reading the report. Input names: check them against
   `schema.toml` (run_case silently ignores unknown names - a known gap).
4. Ledger = your memory: after every part commit, then add a ledger entry (done, how verified, numbers, next).
5. Long jobs in the background, ONE heavy job at a time (32 GB machine, ~4 GB per million 3D cells). The solver
   process is `python3.13.exe`. A full `validation/run_all.py` takes ~13 h now (the turbulent flat plate alone ~6 h):
   run it once, at the end, when the solver code is final; use single cases (`run_all.py <case>`) before that.
6. Rule 4 of CLAUDE.md: a flux change WILL touch 2D. Every 2D number that moves is listed old -> new and shown to be
   at least as good (no 2D case may go from PASS to FAIL). Prefer a design where the change is inactive on 2D cases
   that already pass, but only if that is also what serious codes do; never a 3D-only hack.
7. NumPy reference = Numba kernels to 1e-12; kernels stay GPU-ready (pure functions of flat arrays, no allocation in
   loops, each iteration writes only its own face / cell).
8. Explain every finding in plain words, with the equation or the plot that shows it.

## The problem (measured, 3d_accuracy_on_tetrahedra ledger 1g, 11 Nov 2026)

`euler3d_sphere`: Mach 3, quarter domain, tetrahedra, 20 mm wall cells, ~60k cells: stand-off **0.2269 R**; Billig
0.2050 R, tolerance 5 % (limit 0.2152 R); structured axisymmetric mesh-converged Euler 0.2139 R. Status FAIL,
"not converged" at 20,000 iterations.

What is already ruled out (do NOT re-measure):
* Wall facets: prism layers on the wall give 0.22694 R.
* Cell shape: 2D axisymmetric TRIANGLES, 20 mm: 0.2142 R (= structured). Fine 2D triangles 5 / 2.5 mm with 3D
  numerics: 0.2153 / 0.2124 R (pass, but stall in the wake).
* Quarter-domain axis: half domain 0.2297 R.
* Measurement: cell values 0.2230 vs node values 0.2269 R (+0.004 only).
* Field resolution: farfield 0.06 moves the shock FURTHER out (0.2342 R, 307k cells).
* Wake: forebody only (domain ends at x = 0) 0.2327 R, NOT converged: 18 cells AT THE BOW SHOCK (x/R -1.25..-1.07,
  r/R 0.1-0.7) change by up to 9e-3 between iterations 10 apart; behind the shock converged to ~1e-15.
* Nose refinement (ball r = 0.8 R): 5 mm 0.2238 R, 2.5 mm **0.2721 R** with a bulge on the axis (45-deg plane:
  0.273 R at 0 deg, 0.225 R at 10-20 deg) - a carbuncle signature. Neither converged.
* HLLE on every face (experiment): no bulge (0.223 / 0.221 R) but the error stays - so the excess is NOT only the
  carbuncle; the smeared 3D shock also sits out.
* Widening the HLLE band by 1 / 2 cell layers ("SENSOR_SPREAD"): bulge 0.233 / 0.229 R, but the 20 mm mesh stops
  converging. Reverted.

The present cure (`flux.py`): per face sensor s_f = |p_R - p_L| / min(p_L, p_R) on compressions, per cell the max of
its faces, per face the larger of its two cells, w = clip((s - 0.5) / 0.5, 0, 1), F = (1 - w) HLLC + w HLLE. 3D
defaults: LU-SGS, Green-Gauss node gradients, Venkatakrishnan K = 1, update limit 0.2, limiter freeze.

## Parts (in this order)

1. **Reproduce cheaply and pick the test bed.** The forebody-only sphere on a mid-size mesh is the cleanest
   instability (no wake). First fix its far-field sizing (gap: a domain cut through the body loses the far-field
   size) or build the forebody mesh in the study tool, so a run takes minutes. Record: oscillating-cell count, the
   stand-off, a picture of the pressure along the axis and across the shock at 3 rays. Also add the 2D Mach 3
   cylinder on triangles (`euler2d_cylinder_triangles`, FAIL before this stage) as a second test bed: same family?
2. **Diagnose which part of the face flux feeds the instability**, one experiment at a time, each written in the
   ledger: HLLC vs HLLE on faces nearly parallel to the shock (angle between the face normal and the pressure
   gradient); the sensor (pressure jump per face vs a cell-based sensor using all faces; Ducros-type); the
   reconstruction (first order at the shock vs limited second order: does the limiter "chatter" at 18 cells?); the
   LU-SGS update limit and CFL at the shock (explicit RK with small CFL on the same mesh: does it settle?).
   Exactly one hypothesis at a time; a cheap test that can tell them apart.
3. **Design the cure the way serious codes do** and explain the choice with its source. Candidates:
   * Rotated-hybrid Riemann solver (Nishikawa & Kitamura 2008): HLLE in the direction of the velocity-difference
     vector n1, HLLC (or Roe) in the perpendicular n2; F = alpha1 F_HLLE(n1) + alpha2 F_HLLC(n2). Carbuncle-free by
     construction, no tuned sensor, works on any cell type. Watch: contact / boundary-layer resolution (it is
     designed to keep it) and the viscous cases.
   * Shock-aligned blend: weight from the angle between the face normal and the local pressure gradient
     (faces ALONG a shock get HLLE), as in several unstructured codes.
   * Entropy-consistent / matrix dissipation tuned for simplices.
   Whatever is chosen: one function in `flux.py` + the matching Numba kernel, NumPy = Numba to 1e-12, GPU-ready.
4. **Verify:** MMS order >= 1.9 on quads, triangles, hexahedra, prisms, tetrahedra (smooth flow: the cure must be
   inactive); Sod 1D / 2D diagonal and contact sharpness unchanged or better; the Mach 6 cylinder (12.9) stays
   carbuncle-free; the 18-cell test bed settles to round-off.
5. **Re-validate:** first the single cases (sphere, cylinder triangles, cone, ramp, nozzle, ONERA M6, viscous
   cases that use the flux), then the FULL set once, in the background. euler3d_sphere must PASS at its existing
   tolerance; every 2D change listed old -> new and explained.
6. **User actions** (tests): a project made before the change shows "needs update" (template / version fingerprint)
   and runs; Stop / Continue across the change; the numerics input (if a choice is exposed) round-trips through
   the GUI and the connector.
7. **Docs:** theory manual section (equations, references, where in the code), gap register (the sphere row and the
   2D cylinder-triangles row), CHANGELOG, audit section 1, ledger; write `docs/roadmap/3d_results_workspace.md`'s
   "Before you start" note if anything from here changes it.

## Quality gates

* euler3d_sphere PASS; no case goes from PASS to FAIL; no new SHORTFALL.
* MMS order >= 1.9 on every cell type; NumPy = Numba to 1e-12; results independent of the thread count.
* Full fast and GUI tests pass.

## Done when

1. `validation/report.md` (full set, read by you) shows euler3d_sphere PASS, with the cause and the cure in the theory
   manual.
2. Ledger, gap register, CHANGELOG, audit written. Nothing released or announced.

## Ledger (progress log)
