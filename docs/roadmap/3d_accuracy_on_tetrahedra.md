# 3D accuracy on tetrahedra - make 3D Euler results as trustworthy as 2D

**Model: Opus** (numerics: shock position and mass conservation on simplex meshes, diagnosis by controlled
experiments, possibly a new default 3D mesh type).

First of four stages that bring 3D to the 2D Euler solver standard (see `docs/audit_3d_vs_2d.md`):
1. **3D accuracy on tetrahedra** (this file) - 2. 3D Results workspace = 2D Results workspace -
3. 3D geometry sketching and 3D mesh import - 4. 3D turbulence validation, corrected docs, 3D release.
Nothing about 3D is announced (LinkedIn, release notes "3D is ready") before all four are done.

Paste everything below the line into ONE new Claude Code session.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder `C:\Projects\CFD software`, GitHub `Dhanwin5/AeroFlowSim`). I am a beginner
programmer who knows aerospace engineering and CFD theory. **Quality is the only goal; there is no time box.** The
standard is the 2D Euler solver: results that pass their pre-registered validation, explained in plain words.

1. Start: read `CLAUDE.md`, `docs/gap_register.md`, `docs/audit_3d_vs_2d.md`, this file (create the ledger at the
   bottom), the ledgers of `docs/roadmap/full_3d_release.md` and `docs/roadmap/robust_second_order.md`,
   `docs/theory_manual.md` sections 12-13 (13k: shock position), `validation/report.md` (the four 3D FAIL cases), and
   skim `aeroflowsim/euler/` (flux.py, gradients.py, limiters.py, solver.py, boundary.py, setup.py),
   `aeroflowsim/workspace_mesh3d.py`, `aeroflowsim/prism_layers.py`, `tools/shock_position_study.py`.
   Write a short plan in plain words, then start.
2. **No SHORTFALL is acceptable as the end state of this stage.** A failing case is a problem to diagnose and fix. If
   after real diagnosis a reference itself is shown to be the wrong yardstick (e.g. a correlation), say so with
   evidence and ASK me before changing any reference or tolerance. Never retune a tolerance to pass.
3. If the session gets long, stop at a clean point, write the ledger and tell me exactly what is left. Never release,
   tag or suggest a post from this stage.
4. Ledger = your memory: after every part commit, then add a ledger entry (done, how verified, numbers, next).
5. Long jobs in the background, ONE heavy job at a time (32 GB machine, about 4 GB per million 3D cells). The solver
   process is `python3.13.exe` (the venv `python.exe` is a launcher).
6. Rule 4 of CLAUDE.md: every 2D number in `validation/report.md` stays bit for bit unless a change is deliberate,
   explained and shown to make 2D at least as good. 3D numbers are expected to change: list old -> new.
7. NumPy reference = Numba kernels to 1e-12; kernels stay GPU-ready (pure functions of flat arrays).
8. Explain every finding in plain words, with the equation or the plot that shows it.

## The problem (measured, validation/report.md, 9 Nov 2026)

| Case | Measured | Reference | Tolerance |
|---|---|---|---|
| `euler3d_cone`: 10 deg cone, Mach 2, quarter domain, shock angle (z = 0+ plane, 6 stations) | 33.39 deg | 31.21 deg (Taylor-Maccoll) | 3 % (miss 7.0 %) |
| `euler3d_ramp`: 30 deg ramp, Mach 2, detached-shock stand-off, tetrahedra / hexahedra | 1.83 | 1 | 2 % |
| `euler3d_sphere`: Mach 3, stand-off / R (tetrahedra) | 0.2269 | 0.2050 (Billig) | 5 % (miss 10.7 %) |
| `nozzle_3d`: 3D quarter vs axisymmetric, mass flow / thrust | 1.028 / 1.023 | 1 | 2 % |

Already known (do not re-measure, build on it):
* 2D triangles are fine: the Mach 3 cylinder on triangles is within 0.7 % of the structured polar grid (0.698 R).
  Same solver, same gradient ("Green-Gauss (node values)"), so the 3D problem is specific to tetrahedra / 3D.
* Sphere: axisymmetric 2D structured converges to 0.2139 R; tetrahedra 60k / 144k / 359k cells give 0.2269 / 0.2236 /
  0.2230 R: it levels off about 3.5 % above the structured value - NOT resolution alone.
* Cone: the surface Cp passes (1.7 %) while the shock angle fails: the shock sits too far out but the wall pressure
  is right - points at shock smearing / position, at the measurement plane z = 0+ (a symmetry plane), or both.
* Ramp: hexahedra vs tetrahedra on the same geometry differ by 83 % in stand-off.
* nozzle_3d: Isp passes (0.49 %) while mass flow and thrust are both ~2.5 % high: a mass-flow (throat) problem,
  default mesh has ~5 cells across the throat.
* 3D defaults: LU-SGS, Green-Gauss (node values), Venkatakrishnan K = 1 (external_3d solver_defaults); 2D defaults:
  least squares, K = 5. The 3D far field blends Riemann / extrapolation over normal Mach 0.9-1.1 (2D: sharp switch).
  MMS order on tetrahedra 1.86.

## Parts (in this order)

1. **Controlled diagnosis.** Separate the possible causes with the cheapest experiments that can tell them apart,
   and write each result in the ledger before the next:
   * Mesh type alone: the same 3D case on hexahedra / prisms (extruded 2D grid, revolved structured grid) vs
     tetrahedra, same cell size at the shock.
   * Scheme pieces on tetrahedra: gradient (node-value GG, least squares, cell GG), limiter (Venkatakrishnan K,
     Barth, none at first order), HLLC / HLLE blend at strong compressions (does the blend widen the shock on tets?),
     LU-SGS vs explicit RK at the same steady state.
   * Boundaries: symmetry-plane treatment (quarter vs half vs full domain of the cone: is the shock angle at z = 0+
     different from the angle at 45 deg?), the far-field blend, the wall (mirror state) on faceted surfaces.
   * Measurement: is the shock located the same way in 2D and 3D (pressure-jump midpoint, same threshold)? Check on
     a 3D case with an exact answer first: a planar oblique shock (2D wedge extruded in z, structured AND tetrahedra).
   * Mass flow: integrate the mass flux through several planes along the 3D nozzle (should be constant to round-off
     if conservative), compare throat area of the faceted 3D wall with the true circle, and the inlet / outlet BC.
2. **Fix the cause(s)** found in Part 1 the way serious codes do (explain the choice; cite the source). Possible
   outcomes: a scheme change that applies on simplex meshes, a corrected boundary treatment, a corrected
   measurement, or a better default 3D mesh (prism / hexahedral-dominant boundary-layer and shock regions, as Fluent
   and SU2 users do). MMS order 2 on every 3D cell type must hold after the change.
3. **Re-validate** the four FAIL cases and every other 3D case (euler3d_nozzle, mms_euler3d, nozzle_3d_laminar,
   onera_m6, geometry_3d, mesh_3d) on the full set, in the background. All four must PASS their existing,
   pre-registered tolerances. 2D numbers bit for bit (or explained). Iterations and wall-clock time in the report.
4. **Walk through the user's actions** for a 3D case (new project from external_3d and nozzle_3d with the new
   defaults, re-mesh, run, stop / continue, reopen an old 0.3 project: does it show "needs update" and run with the
   new defaults?) and write them as tests.
5. **Docs:** theory manual section on what was wrong and what was changed (equations, references, where in the
   code); gap register; CHANGELOG; `docs/audit_3d_vs_2d.md` section 1 updated; write the next stage file
   (`docs/roadmap/3d_results_workspace.md`, below) complete in this same style, with every finding of this stage.

## Quality gates

* The four FAIL cases PASS at their existing tolerances; no new SHORTFALL anywhere in 3D.
* MMS order >= 1.9 on tetrahedra, prisms and hexahedra; NumPy = Numba to 1e-12; thread-count independent.
* 2D validation unchanged (bit for bit) or deliberately improved with evidence.
* Full fast tests and GUI tests pass.

## Done when

1. `validation/report.md` shows every 3D Euler case PASS, with the cause of each former failure explained in the
   theory manual.
2. Ledger, gap register, CHANGELOG and the next stage file are written. Nothing is released or announced.

## The stages after this one (write each file at the end of the stage before it)

* **3D Results workspace** (Sonnet for the GUI building, Opus if 3D surfaces need new numerics): the 3D Results step
  uses the 2D Results workspace itself - left-hand tabs Display / Surfaces / Reports / XY plot / Snapshots / Fields /
  Animation, 1 / 2 / 4 linked views, plots under the view, hover values - with 3D surfaces (named planes, iso-surfaces,
  lines, points, wall patches), streamlines, custom fields and animation of 3D runs (check the recorder's memory per
  frame on a 1M-cell mesh first). Every row of `docs/audit_3d_vs_2d.md` section 2 present and tested, same look as 2D.
* **3D geometry sketching and 3D mesh import** (Opus): mouse sketch on a plane (the 2D sketch tools and constraints)
  feeding revolve / extrude, shell / pattern / draft; Fluent 3D import and a 3D `imported_mesh` template.
* **3D turbulence and the 3D release** (Opus): SA / SST validated in 3D (ONERA M6 with SA against the NASA data; a 3D
  flat plate or extruded NACA 0012), the square-duct shortfall solved; README, user guide and the 0.3.0 notes
  corrected; a 3D parity audit against 2D shows no gap; only then a release and an announcement.

## Ledger (progress log)


### Plan (2026-11-10, start of the session)
- Part 1, one cause at a time, cheapest case first. Every experiment is one line of
  `tools/tet_accuracy_study.py` (results appended to `validation/results/tet_study.jsonl`).
  1. Ramp box (seconds per run): the same box on hexahedra / prisms / tetrahedra at 16, 24, 32, 48 cells per side.
     If all cell types converge to one stand-off, the 16-cell "hexahedral reference" is itself a coarse-mesh error.
  2. Nozzle: cells across the throat (5, 10, 15), mass flow in = out, faceted throat area vs the circle.
  3. Cone: mesh size at the shock, z = 0+ vs 45 deg measurement plane, the measurement on an extruded wedge.
  4. Sphere: faceted wall (mirror state on flat facets) vs scheme pieces at a fixed mesh.
- Part 2 only after the causes are written down here.

### 1a. Ramp: mesh type and resolution (done, 2026-11-10)
Stand-off [m] ahead of the corner, 3D defaults, all converged to 1e-8 except prisms 48 (2.5e-7 at 20,000 it):

| cells/side | hexahedra | prisms | tetrahedra | tet/hex |
|---|---|---|---|---|
| 16 | 0.0809 | - | 0.1478 | 1.83 |
| 24 | 0.1164 | 0.1480 | 0.1441 | 1.24 |
| 32 | 0.1276 | 0.1337 | 0.1369 | 1.07 |
| 48 | 0.1248 | 0.1411 | 0.1449 | 1.16 |

Finding: most of the 83 % is the 16-cell HEXAHEDRAL run (0.081, far from every finer mesh). But the series are not
monotone and a ~10-15 % tet/hex gap remains at 48 cells. Next: scheme pieces at n = 32 (same change on tet and hex).

### 1b. Ramp: scheme pieces and the measurement (done, 2026-11-10) - CAUSE FOUND
Scheme pieces at n = 32 (stand-off, old measurement): tetrahedra default 0.1369, first order 0.1364, HLLE blend off
0.1369, no limiter 0.1372; hexahedra default 0.1276, first order 0.1269, blend off 0.1277, no limiter 0.1279.
Nothing in the scheme moves the shock by more than 0.5 % on either cell type (least squares on tets: stalls at 0.08,
stand-off 0.1367). Same solutions, pressure interpolated on the same lines (y = 0.02 / 0.04 / 0.08):
hexahedra 0.1416 / 0.1413 / 0.1397, tetrahedra 0.1427 / 0.1432 / 0.1404 (within 1.3 %).

**Cause: a measurement bug.** `_standoff` averages the first-row cells into 3n x-bins; an EMPTY bin gave p = 0
(bincount / max(count, 1)), and the half-level search paired it with the next filled bin. Hexahedra have one cell
centre per 3 bins, so their crossing snapped to empty-bin positions; scattered tetrahedral centres fill most bins.
Fix: skip empty bins (validate.py). Tet / hex with the fix: n = 16: 0.1508 / 0.1340 = 1.125; n = 32:
0.1426 / 0.1401 = 1.018. The remaining 12.5 % at n = 16 is coarse-mesh error (stand-off = 2 cells), converging
away with refinement. Decision for the user: the case is pre-registered at n = 16 (ASKED, not changed).

### 1c. Nozzle: throat resolution (done, 2026-11-10) - CAUSE FOUND
cases/nozzle_3d defaults, 20,000 iterations (neither run reaches the residual target; monitors settled):

| cells across throat | cells | mdot 3D/axi | mdot in/out | faceted throat area / circle | thrust 3D/axi |
|---|---|---|---|---|---|
| 5 (default, surface_size 0.2) | 11,532 | 1.0280 | 1.00001 | 0.9886 | 1.0230 |
| 10 (surface_size 0.1) | 46,464 | 1.0051 | 0.9994 | 0.9936 | 1.0022 |

Mass is conserved (in = out); the faceted throat is SMALLER than the circle (cannot raise mdot). The 2.8 % excess falls
to 0.5 % when h is halved (observed order ln(0.0280/0.0051)/ln 2 = 2.5): discretisation error of a 5-cell throat.
Planned fix (Part 2): default surface_size 0.1 (10 cells across the throat), as the revolved euler3d_nozzle (0.15 %).

### 1d. Cone: plane and resolution (done, 2026-11-10) - CAUSE: resolution (first order in h)
Validation sizes scaled by 16/n (n = 16 is the validation mesh). beta [deg], Taylor-Maccoll 31.206:

| n | cells | beta z = 0+ | beta 45 deg plane | Cp (TM 0.1045) | time |
|---|---|---|---|---|---|
| 16 | 30,825 | 33.392 | 34.018 | 0.1063 | 23 s |
| 23 | 75,636 | 33.052 | 33.119 | 0.1057 | 50 s |
| 32 | 181,613 | 32.376 | 32.500 | 0.1055 | 5 min |
| 45 | 467,627 | 32.088 (not converged) | 32.051 | 0.1053 | 2.7 h |

The symmetry plane is NOT the cause (45 deg plane gives the same or larger). The error 2.19 -> 1.85 -> 1.17 -> 0.88
deg falls at about first order in h (p ~ 0.8-1); Richardson with p = 1 of the two finest: ~31.4 deg (0.6 % from TM).
The tetrahedral solution converges to Taylor-Maccoll; the validation mesh (16) has ~1-2 cells across the shock layer
near the tip region and is simply too coarse for a 3 % shock angle. Fix options (Part 2): refinement at the shock
(size field from the conical shock / a shock-adapted default) or finer pre-registered sizes (ASK the user).

### 1e. Sphere: wall cell type (done, 2026-11-10)
60k tets 0.22689 R; same mesh with prism layers on the wall (81,629 cells) 0.22694 R (8,000 it each). The faceted
tetrahedral wall is NOT the cause. Next: field size at the shock (farfield_size 0.06 / 0.03, wall size unchanged).
Field size at the shock (wall size 0.02 unchanged, 8,000 it): farfield 0.12: 0.2269 R (60k); farfield 0.06:
**0.2342 R** (307,605 cells, 41 min) - finer field cells move the shock FURTHER out; farfield 0.03 refused (4.4M
cells > 3M limit). So the sphere gap is not field resolution either. Note the wall size 0.02 m is TWICE the stand-off
(0.0107 m): the stagnation region has about one wall cell. Open candidates for the next session:
 1. measurement on a shock layer thinner than a cell: the half-level crossing between p_inf and p2 while the pressure
    keeps rising to p0' (Mach 3: p2/p1 = 10.33, p0'/p1 = 12.06) through the same cell - test on the 2D structured
    O-grid by coarsening only the stagnation region;
 2. the wall size near the nose (surface_size 0.01 / 0.005 with farfield 0.12, i.e. cells across the stand-off).

### 1f. Cone: shock-region refinement, base wake, re-registration (done, 2026-11-10) - PASSES

- **Whole-field refinement** (wall 15 mm, field 30 mm, 158k cells): 32.56 deg, converged. Not enough. The field
  15 mm run was stopped after 6 h (too slow ever to be a validation mesh; it would only have repeated the trend).
- **Prism layers** (asked by the user): cannot be grown on the cone. At the sharp tip the layer tops cross even at a
  first layer of 0.002 L; the mesher used to fail with a confusing "face with nodes []" patch error. It now says the
  layers are too thick near a sharp edge or tip (`workspace_mesh3d._inflate`). New gap: commercial meshers thin or stop
  the layers at sharp tips automatically.
- **Shock box** (5 mm cells, x 0.02-0.19 m, r up to 0.12 m, the whole quarter domain so every azimuthal plane gets the
  same cells): 31.87 / 31.93 deg (z=0 / 45 deg), 135k cells, but NOT converged: a 20-iteration residual oscillation
  from iteration ~800 at 2e-5 - 7e-4. A 7.5 mm box converged (1,145 it.) but gave 32.13 / 32.49 deg (too close / fails).
- **The stall, found step by step:** not the limiter (already frozen), not the CFL (pinned at cfl_max; CFL 20 oscillates
  the same), not the tip slivers (both meshes have the same ones: skewness up to 1.0, dihedral 1.1 deg - a new gap of
  their own). Comparing p at iterations 1,500 and 1,510: the median cell changes by 2e-14, 463 cells by more than 0.1 %,
  all just behind the flat base (x 0.285-0.288 m, r 0.037-0.049 m), up to 8 %. The inviscid dead-air region behind a
  blunt base has no unique steady Euler solution; in supersonic flow it cannot reach the measured shock (the angle was
  identical to 14 digits at 6,000 and 20,000 iterations).
- **Fix (user's choice of two, 10 Nov 2026):** the domain ends at the base plane (external_3d "downstream" now
  accepts 0, default unchanged at 10), the standard set-up for Taylor-Maccoll comparisons. Converged in 733
  iterations (87 s), residual 1e-9.
- **Re-registered** with the user's OK (finer meshes approved; domain choice approved): `validate.py` and a dated note
  in `reference.toml`; references and tolerances unchanged. `validation/run_all.py euler3d_cone`, report.md:
  **PASS** - beta 31.9458 vs 31.2061 deg, error 2.370 % (tol. 3 %); Cp 0.105983 vs 0.104471, error 1.448 % (tol. 2 %);
  129,757 cells, 733 iterations, converged. Finer (reported only, 333,598 cells): 31.636 deg, converged in 871.
- New gaps: (1) layers at sharp tips; (2) sliver tetrahedra at a cone tip; (3) a convergence verdict "residual
  oscillating locally, quantities of interest steady" as its own status (needed for viscous / hypersonic flow later).

### 1g. Sphere: what the stand-off error is NOT, and the wake (done, 2026-11-11) - NOT SOLVED

Validation mesh (20 mm wall, quarter domain): 0.2269 R (Billig 0.2050, limit 0.2152). Each suspect tested:
- **Nose refinement** (ball r = 0.8 R round the nose): 5 mm 0.2238, 2.5 mm 0.2721, neither converged. Finer = worse.
- **Carbuncle:** on the 2.5 mm mesh the shock bulges forward on the axis (45-deg plane: 0.273 R at 0 deg, 0.225 R at
  10-20 deg). HLLE on every face (experiment) removes the bulge (0.223 / 0.221) but not the error. Widening the HLLE band
  by 1 / 2 cell layers (SENSOR_SPREAD): bulge 0.233 / 0.229 R, but the 20 mm mesh stopped converging. Reverted (no solver
  change is left from this; 2D bit for bit).
- **Cell shape:** 2D axisymmetric on triangles, 20 mm wall: 0.2142 = the structured grid (0.2142). Not the cause.
- **Quarter-domain axis** (two symmetry planes): half domain 0.2297, not converged. Not the cause.
- **Measurement:** same 3D solution, cell values 0.2230 (0.2209 within 0.05 R) vs node values 0.2269: +0.004 from the
  node averaging, not the cause. The axis profile is a clean shock 2 cells wide at x/R = -1.22.
- **2D fine triangles** (5 / 2.5 mm): 2D defaults diverge at the switch to second order (it. 207 / 443); 3D numerics
  never converge (stall ~1e-3) but give 0.2153 / 0.2124 (pass). First order converges (8e-7). Limiter K = 5, freeze at
  2 orders, HLLE everywhere, no carbuncle fix: none converges. Comparing p 10 iterations apart: ALL 989 oscillating
  cells are in the WAKE (x/R 1.8-3.6, dp up to 51 %); the forebody is converged to 5e-9. As for the cone's base: the
  inviscid wake has no unique steady solution.
- **3D forebody only** (domain ends at x = 0; tried with a temporary negative "downstream", reverted): 163k cells
  (Gmsh fills the whole domain with ~3 mm cells: the far-field size is lost when the outflow plane cuts the sphere),
  NOT converged, 0.2327 R; the wake oscillation is gone, and what remains is 18 cells AT THE BOW SHOCK (x/R -1.25..-1.07,
  r/R 0.1-0.7, dp up to 9e-3).
- **Conclusion so far:** on fine tetrahedra the 3D bow shock itself is unsteady and sits further out (0.223-0.233 R)
  than on 2D triangles of the same size (0.212-0.215 R). This is a genuine shock-capturing problem of the 3D scheme on
  tetrahedra (a shock instability of the carbuncle family), not a mesh, measurement or set-up problem. Its cure is new
  numerics (e.g. a rotated / shock-aligned Riemann solver in 3D, or a dissipation model built for tetrahedra) and
  needs its own design work with 2D re-validation.
- Process slips found: input names unknown to a template are silently ignored by run_case (an experiment used
  `freeze_limiter_orders`; the input is `freeze_limiter`) - a gap; the 2D fine-triangle divergence at the switch to
  second order - a gap.

### Ledger 3 (2026-11-12): Part 3, full re-validation

`validation/run_all.py` (full set, solver unchanged since 9b4e329): **34 of 36 cases pass** (was 31 of 35).
- euler3d_ramp: stand-off tet / hex 1.826 -> 1.018 (tolerance 2 %): PASS.
- nozzle_3d: mass flow 1.028 -> 1.005, thrust 1.023 -> 1.002, Isp 0.9951 -> 0.9972: PASS (still "not converged"
  at 20,000 iterations; the numbers pass).
- euler3d_cone: unchanged, PASS (31.946 vs 31.206 deg, Cp 1.45 %).
- nozzle_3d_laminar (rule 4: moved because the nozzle_3d default mesh is now finer): Cd ratio 1.0083 -> 1.0115,
  Isp ratio 0.9957 -> 0.9967, still PASS; 3D run now ~80 min.
- turbulent_flat_plate (first ever run): SA 0.639 %, SST 0.987 % (tolerance 1 %): PASS; ~6 h, finest SA grids stop
  at 150,000 iterations (residual ~1e-5).
- Still FAIL: euler3d_sphere (0.2269 vs limit 0.2152; ledger 1g, needs new numerics) and euler2d_cylinder_triangles
  (unchanged, failing before this stage).
- 2D: every number in report.md identical, only wall-clock times differ. MMS orders unchanged (2nd order ~2.0).
- Tests: 1366 passed, 1 skipped. cases/nozzle_3d smoke test (40 iterations) pinned to surface_size 0.2: on the finer
  default mesh the exit-plane and wall thrust have not yet agreed after 40 iterations.

### Ledger 4 (2026-11-12): Part 4, the user's actions on a 3D project

`tests/test_user_actions_3d.py` (4 tests, all pass, ~16 s):
- New project: nozzle_3d gets surface_size 0.1 (10 cells across the throat); external_3d accepts downstream = 0.
- Change a mesh input: mesh, run and results show "needs update"; Run re-meshes and starts from scratch on the new mesh.
- Stop a 3D run after 15 iterations: results of that moment, "stopped"; continue: iteration count carries on.
- Reopen a project saved by 0.3: warning "the template has changed", mesh and run "needs update" (old results never
  shown as current), the user's saved inputs kept (surface_size 0.2 stays: reproducibility). Run re-meshes and carries
  on from the old result on the identical mesh; if that run had used all its iterations, Run stops with "raise
  Maximum iterations ... or start from scratch" (same as 2D). Both choices tested.
- Findings for the gap register: (a) a reopened old project keeps the OLD default mesh size silently: nothing tells
  the user the template's default changed (needs the defaults stored in project.yaml); (b) Run on an older version's
  result continues it rather than offering a fresh start; (c) a fresh run's info has continued_from = None or 0
  depending on the path (cosmetic).

### Where the stage stands (2026-11-12, end of the stage)
- Done: Parts 1-5. Cone, ramp, 3D nozzle PASS in the full report (34 of 36); 2D bit for bit; tests pass (+4 user-action
  tests); docs: theory manual 13l, gap register, CHANGELOG, audit section 1.
- NOT done: the sphere (quality gate "the four FAIL cases PASS" is not met). It needs new numerics and moved, with the
  user's choice "Part 3 now, sphere later" (11 Nov 2026), to its own stage `3d_shock_stability.md`, which comes BEFORE
  the 3D Results workspace (`3d_results_workspace.md`). Nothing released or announced.

### Where the stage stood (2026-11-10, end of session 1)
- Ramp: cause = measurement bug (fixed, committed) + coarse 16-cell box. ASKED the user whether to score on 32 cells.
- Nozzle: cause = 5 cells across the throat. Part 2: default surface_size 0.1 (10 cells: mdot 1.005, thrust 1.002).
- Cone: cause = resolution (first order in h, converges to TM). Part 2: shock refinement or finer sizes (ASK).
- Sphere: NOT yet explained (not wall cell type, not field size). Next: candidates 1-2 above.
- Parts 2-5 not started. No 2D number changed (only validation/euler3d_ramp/validate.py and the new tool changed).
