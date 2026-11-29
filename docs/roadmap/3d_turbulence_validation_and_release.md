# 3D turbulence validation and release - 3D at the 2D standard, finished and shipped

**Model: Opus.** New validation of turbulence models in 3D (references to agree with the user, mesh studies, long runs
to diagnose one change at a time) and the decision of what may be claimed in the release. Switch to Sonnet only for the
README / release notes / screenshots once the validation report is read.

Fifth and last of the five stages that bring 3D to the 2D Euler solver standard (see `docs/audit_3d_vs_2d.md`):
1. 3D accuracy on tetrahedra (done) - 2. 3D shock stability (done, see its ledger) - 3. 3D Results workspace (done) -
4. 3D geometry sketching and 3D mesh import (done 29 Nov 2026) - **5. 3D turbulence validation and release** (this
file). Nothing about 3D is announced before this stage's "Done when" is met.

Paste everything below the line into ONE new Claude Code session.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder `C:\Projects\CFD software`, GitHub `Dhanwin5/AeroFlowSim`). I am a beginner
programmer who knows aerospace engineering and CFD theory. **Quality is the only goal; there is no time box.**

1. Start: read `CLAUDE.md`, `docs/gap_register.md`, `docs/audit_3d_vs_2d.md` (sections 1, 5, 7 and "What 3D at the 2D
   standard needs", items 5 and 6, are this stage), this file (create the ledger at the bottom), the ledgers of
   `docs/roadmap/laminar_viscous.md` (SA / SST, TMR flat plate shortfall), `full_3d_release.md` (ONERA M6, 3D nozzle
   laminar), `3d_shock_stability.md` and `3d_geometry_sketching_and_mesh_import.md` (check it says done: if not, STOP
   and tell me), `validation/report.md` (READ it: which cases fail today and why), `aeroflowsim/euler/turbulence.py`,
   `validation/onera_m6/`, `validation/nozzle_3d_laminar/`. Write a short plan in plain words, then start.
2. CLAUDE.md rule 20 (validation discipline) governs everything: "done" = report PASS read after the run; every new
   measurement tested on a known answer first; a refinement study (three meshes, observed order) before registering
   a mesh; a failing case diagnosed with controlled experiments, never explained away; ask me before changing any
   reference, tolerance or set-up.
3. Long runs (hours) run in the background, one at a time, with their logs and histories saved; never claim a number
   from a partial log.
4. Never change validated results without saying so (rule 4). Commit after every working step; a ledger entry after
   every part (done, how verified, next).

## What exists (measured, 29 Nov 2026)

* SA (SA-noft2) and SST (SST-V) with exact wall distance, 2D, axisymmetric and 3D (`euler/turbulence.py`, loosely
  coupled implicit SGS). Transport MMS order 0.93-1.00. TMR flat plate: PASS in the full validation (0.64 % / 0.99 %,
  tol 1 %) but ~6 h; the finest SA grids stop at 150,000 iterations (residual ~1e-5).
* 3D turbulent cases: none registered. ONERA M6 is registered as EULER only (tetrahedra, mean Cp RMS 0.0945, limit
  0.10); SA M6 never run. 3D cube-sat nozzle registered LAMINAR (prism layers).
* ONERA M6 on the blocked wing C-grid (wing tip blocking stage): coarse 189,440 / medium 644,256 / fine 2,184,624 hex
  cells, all valid. Euler runs: coarse and medium stall at a residual floor of 4-6e-6 (tolerance 1e-6), the same on both
  meshes, so it is not shock resolution: a limiter test is the next controlled experiment (see that stage's file and
  the gap register). Coarse mean Cp RMS 0.0759, medium 0.0796 (tetrahedra 0.0945). The fine run's result is in that
  stage's log. A blocked hexahedral mesh with wall clustering is the natural mesh for SA on the M6 (y+ ~ 1 needs
  hexahedral / prism cells at the wall).
* README and the 0.3.0 release notes describe 3D as complete; they must be corrected (audit section 7).
* 3D walk-through GUI tests exist for geometry (incl. sketching), mesh, results; Setup / Run 3D walk-throughs are fewer
  (audit section 5).

## Decisions already made

* The 3D turbulent validation is (a) ONERA M6 with Spalart-Allmaras (M 0.8395, alpha 3.06 deg, Re 11.72e6 on the mean
  aerodynamic chord; NPARC / Schmitt & Charpin experimental Cp at the six sections, already in
  `validation/onera_m6/data`), and (b) a 3D check of the turbulence implementation on a case with a known answer: the
  TMR flat plate EXTRUDED in z (a few cells deep, symmetry sides) must give the 2D answer (Cf, velocity profile) to the
  2D tolerance: this is the "test the measurement on a known answer first" step before the M6.
* Mesh for SA M6: the blocked wing C-grid with first-cell height for y+ ~ 1 (smart spacing rule) and a refinement study
  of three levels; tetrahedra + prism layers only as a comparison. The tolerance on the M6 SA Cp is AGREED WITH ME
  before any registration (propose one from the study and the scatter of published SA results, e.g. NASA / AIAA DPW
  style comparisons, with sources).
* Release: version number and the wording of the release notes are mine to approve; nothing is published without my
  yes.

## Parts (in this order)

1. **Read the report and the open M6 Euler question.** Finish the blocked M6 Euler diagnosis first if the residual
   floor still blocks a converged answer (one change at a time: limiter freeze threshold, a smooth limiter, CFL); the
   SA run on the same grid inherits the answer.
2. **Extruded flat plate (SA and SST)**: 3D mesh = the 2D TMR grid extruded (prisms / hexahedra), symmetry on the two
   z sides; Cf at the TMR stations and the u+ / y+ profile against the 2D results and TMR's CFL3D / FUN3D values; the
   3D wall distance and turbulence source terms verified this way. Speed: report iterations and wall time (rule 14).
3. **ONERA M6 SA**: three blocked levels with y+ ~ 1; Cp at the six sections vs experiment and vs published SA results;
   CL, CD; observed order and GCI (`aeroflowsim/gci.py`); propose the tolerance to me; register only after my yes.
4. **3D walk-through tests of every step** (audit section 5): open, geometry, mesh, setup (boundary table, turbulence
   model), run (stop, continue, change an input, re-mesh, reopen), results, report - as a user would, light and dark.
5. **Corrected documentation**: README (what 3D can do and what is not at the 2D standard), user guide 3D chapters,
   release notes of the next version, screenshots (`tools/screenshots.py`).
6. **The release**: only after parts 1-5 pass and I approve the wording; installer built and smoke-tested; tag and
   GitHub release only on my explicit yes.

## Findings of earlier stages that belong here

* (3D sketching stage) Fluent 3D import is tested against AeroFlowSim's own test writer only; if a 3D Fluent mesh of a
  validation case is at hand (written by Fluent itself), read it once and note the result. The user's Das & Prasad
  Fluent work must NOT be used for AeroFlowSim (memory rule; only a read-only copy of its 2D mesh was allowed once).
* (3D sketching stage) The validation report's overall line says SOME cases fail (pre-existing: the cylinder on
  triangles vs Billig, the sphere Mach 3 items in the gap register); the release notes must name every failing case.
* (Wing tip blocking) A wing imported in mm is not recognised by the wing template (gap register P3): the M6 STEP must be
  imported in metres for the blocked study.
* (3D Results stage) Opening a 3D result builds a full solver object (1.6 GB for 239k cells): an SA M6 result of a
  few million cells needs the lighter path first or a clear memory warning.

## Quality gates

* `validation/report.md` read after the runs: the new 3D turbulent rows PASS with tolerances I approved; no existing
  validated number changed without saying so.
* Every new measurement (Cf in 3D, sectional Cp on the blocked grid) tested on a known answer first.
* Fast tests, GUI tests and the validation set pass on Windows (and CI on Ubuntu / macOS).

## Done when

1. Extruded flat plate (SA, SST) gives the 2D answers in 3D; ONERA M6 SA registered after a three-level study and my
   approval of the tolerance.
2. 3D walk-through tests of every step exist and pass; README, user guide and release notes say exactly what 3D does
   and what it does not.
3. The release is built and, after my yes, published; the audit's list "What 3D at the 2D standard needs" is complete.

## Ledger (progress log)
