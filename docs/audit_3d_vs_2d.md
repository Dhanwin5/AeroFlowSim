# Audit: 3D against the 2D Euler solver standard (10 November 2026)

Read-only audit of version 0.3.3 (code, tests, validation/report.md, docs). The bar is the 2D Euler solver stage and
its 2D Results workspace. Everything below is BELOW that bar and blocks announcing 3D.

## 1. Validation (most serious)

**Update 12 November 2026 (3D accuracy on tetrahedra stage, full `validation/report.md`):** three of the four failing
rows now pass; the sphere does not. Causes in `docs/theory_manual.md` section 13l.

| Case | Result (10 Nov) | Now (12 Nov) | Cause |
|---|---|---|---|
| 10 deg cone, Mach 2 (3D Euler) vs Taylor-Maccoll | **FAIL**: 33.39 vs 31.21 deg (7.0 %, tol 3 %) | **PASS**: 31.95 deg (2.37 %), Cp 1.45 % | resolution (first order in h) + base wake; shock box and domain ending at the base (user approved) |
| 30 deg ramp, tetrahedra vs hexahedra | **FAIL**: stand-off ratio 1.83 (tol 2 %) | **PASS**: 1.018 | measurement bug (empty bins = zero pressure) + 2-cell stand-off; scored on 32 cells (user approved) |
| Sphere Mach 3, 3D tetrahedra vs Billig | **FAIL**: 0.2269 vs 0.2050 R (10.7 %) | **FAIL** (unchanged) | bow-shock instability of the 3D scheme on fine tetrahedra; 2D triangles of the same size pass. New numerics needed: `docs/roadmap/3d_shock_stability.md` |
| 3D quarter nozzle vs axisymmetric | **FAIL**: mass flow +2.8 %, thrust +2.3 % | **PASS**: +0.5 %, +0.2 % | 5 cells across the throat; default now 10 |
| ONERA M6 (Euler) | pass, at the limit (Cp RMS 0.0996 vs 0.10) | unchanged | Spalart-Allmaras M6 not run |
| 3D turbulent (SA / SST) | **not validated** in 3D | unchanged in 3D; TMR 2D flat plate now run: PASS (SA 0.64 %, SST 0.99 %) | |
| 3D laminar | square duct SHORTFALL (3.9 % / 3.4 %); CubeSat nozzle pass | unchanged | |

The earlier "common thread" (shocks too far out and too much mass flow on tetrahedra) was mostly coarse meshes and one
measurement bug, not the scheme. What remains is one real scheme problem: a strong bow shock on fine tetrahedra does
not settle (sphere).

Correction: I said on 8 Nov that "the cone, ramp and nozzle validation cases pass". That was wrong at the time: cone,
ramp, sphere and the 3D nozzle mass flow / thrust FAILED in validation/report.md (they pass since 12 Nov, except the
sphere).

## 2. Results step (the gap the user found)

2D: one workspace with left-hand tabs Display / Surfaces / Reports / XY plot / Snapshots / Fields / Animation, 1-2-4
linked views, plots under the view, key-result cards. 3D: a separate, smaller panel (`gui/results3d.py`).

| 2D feature | 3D |
|---|---|
| Left-hand tab layout, same look as 2D | missing (5 tabs on the right: View, Patches, XY plot, Reports, Snapshots) |
| Display: colour map, automatic / fixed range, bands, contour lines with labels, log scale, number format, colour-bar position, mesh edges, boundaries, vectors | missing (field, slice or iso, one "show walls" box) |
| Streamlines | missing |
| Surfaces: named planes, lines, points made by clicking; reused by reports and plots | missing (one slice at a time, not named or saved) |
| Fields: custom formulas | missing |
| Animation: play back the run, GIF / MP4 | missing (no player; whether 3D runs record frames, and their memory cost, is unchecked) |
| 1 / 2 / 4 linked views, saved scenes | missing |
| Plots under the view (wall pressure vs theory, residuals, monitors) | missing (key-numbers table only) |
| Hover values, histogram | missing (right-click probe only) |
| Reports, flux / zone balance, forces, snapshots, XY wall cut, key-result cards, export VTU / CSV | present |

## 3. Geometry step

2D workspace: sketch with the mouse (line, arc, spline) with snapping, constraints and driving dimensions; point
table; drag points; edit tools (split, trim, extend, offset, chamfer, pattern, fill, merge); transforms.
3D workspace: primitives (box, cylinder, sphere, cone), revolve and extrude, STEP / IGES import, transform, booleans,
roles, zones, nozzle region, edge size, fillet, chamfer, split by a plane, enclosure, face names, refinement.

| 2D feature | 3D |
|---|---|
| Sketch a profile with the mouse (on a plane) for revolve / extrude | missing (revolve / extrude profiles are typed in a dialog) |
| Constraints, driving dimensions | missing |
| Shell, pattern, draft, offset of faces | missing (gap register) |
| Measure (distance, angle, area) | to check |

## 4. Mesh step and mesh files

| 2D feature | 3D |
|---|---|
| Mesh import: Gmsh, SU2, CGNS, Fluent ASCII | Fluent 3D refused ("reads only 2D meshes now"); the `imported_mesh` template is 2D |
| Mesh export: Gmsh, SU2, CGNS (+ zones) | present for 3D |
| Inspect the volume mesh (cut / clip through the cells) | to check (quality colouring and histogram present) |
| Structured meshes (O / C-grid) | none in 3D (tetrahedra + prism layers only) |

## 5. Setup and Run steps

Shared code with 2D (boundary table, numerics, initialisation with zones, monitors, Stop / Continue): no 3D-specific
gap found in the code. To verify by use, as the user would (walk-through tests exist for 2D; 3D walk-throughs are fewer).

## 6. Speed and size

About 4 GB per million cells. No low-Mach preconditioning (also 2D). Large 3D runs take hours.

## 7. Documentation

3D user-guide chapter, developer guide, one 3D tutorial (nozzle with plume). The README and release notes of 0.3.0
describe 3D as complete: they must be corrected to say what is not at the 2D standard.

## What "3D at the 2D standard" needs (order)

1. Solver accuracy on tetrahedra: cone, ramp and throat mass flow done (12 Nov); the sphere's bow-shock instability
   remains (stage `3d_shock_stability.md`).
2. 3D Results = the 2D Results workspace (every row of section 2), with tests and walk-throughs.
3. 3D geometry sketching (mouse sketch on a plane, constraints) for revolve / extrude.
4. Fluent 3D import and a 3D `imported_mesh`.
5. 3D turbulent validation (SA / SST: ONERA M6 with SA, or a 3D flat plate / extruded NACA).
6. Corrected README / release notes / user guide, and 3D walk-through tests of every step.
