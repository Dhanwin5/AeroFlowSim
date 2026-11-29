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

**Update 15 November 2026 (3D Results workspace stage):** every row is covered. A 3D result opens in the same
workspace as a 2D one; the separate panel is no longer used. "Logic test" = `tests/test_post3d.py` (no window, fields
with known answers); "GUI test" = `tests/gui/test_post3d_gui.py` (a quarter sphere at Mach 3 in a real window).

| 2D feature | 3D on 10 Nov | 3D now | How verified |
|---|---|---|---|
| Left-hand tab layout, same look as 2D | missing (5 tabs on the right) | [x] the same page, the same seven tabs on the left | GUI test `test_a_3d_result_opens_in_the_same_workspace_as_2d`; screenshots light and dark |
| Display: colour map, automatic / fixed range, bands, contour lines with labels, log scale, number format, colour-bar position, mesh edges, boundaries, vectors | missing | [x] all of them, plus boundaries shown, opacity, whole-domain range, symmetry mirror, standard views | GUI test `test_display_options_in_3d`; logic tests of mesh edges on a cut, mirror planes |
| Streamlines | missing | [x] from a point, a rake, a plane or boundary (spread by area), a point cloud; coloured by a field | logic tests: uniform flow straight to 4e-16, rotation drift = the RK4 prediction; GUI test `test_streamlines_in_3d_...` |
| Surfaces: named planes, lines, points made by clicking; reused by reports and plots | missing | [x] plane, iso-surface, clip, line, rake, point; by typing and by clicking; rename, hide, delete; stored in the project | logic tests (exact areas, mass flow, plane through nodes); GUI test `test_surfaces_by_typing_and_clicking_feed_reports_and_xy_plots` |
| Fields: custom formulas | missing | [x] the same parser, with `w` and `z` | logic test `test_fields_of_a_3d_result`; GUI test `test_custom_fields_hover_histogram_and_probe_in_3d` |
| Animation: play back the run, GIF / MP4 | missing; memory unchecked | [x] playback, fixed range, GIF / MP4 of the live view; memory measured (20 bytes per cell and frame, at most 400 MB) | logic test of the recorder; GUI test `test_animation_of_a_3d_run_plays_back_and_saves`; measurement on a 239,000-cell wing (ledger 5) |
| 1 / 2 / 4 linked views, saved scenes | missing | [x] one shared camera; scenes with the camera, restored after reopening | GUI tests `test_linked_views_saved_scenes_snapshots_and_pictures_in_3d`, `test_reopen_run_again_and_remesh_...` |
| Plots under the view (wall pressure vs theory, residuals, monitors) | missing (key numbers only) | [x] the 2D plot area: wall Cp, convergence history with monitors, XY plots, key numbers, result card | GUI test `test_a_3d_result_opens_in_the_same_workspace_as_2d` |
| Hover values, histogram | missing (right-click probe only) | [x] value under the cursor on a surface, histogram, probe by click | GUI test `test_custom_fields_hover_histogram_and_probe_in_3d` |
| Reports, flux / zone balance, forces, snapshots, XY wall cut, key-result cards, export VTU / CSV | present | [x] kept, now in the shared panels (flux balance corrected: it showed z-momentum as energy) | GUI tests; logic test `test_flux_balance_in_3d_has_three_momenta_and_energy_last` |

Not at the level of the best commercial tools yet (gap register): opening a large 3D result builds a solver object
(3 s and 1.6 GB for 239,000 cells); a very large mesh keeps fewer animation frames.

## 3. Geometry step

2D workspace: sketch with the mouse (line, arc, spline) with snapping, constraints and driving dimensions; point
table; drag points; edit tools (split, trim, extend, offset, chamfer, pattern, fill, merge); transforms.
3D workspace: primitives (box, cylinder, sphere, cone), revolve and extrude, STEP / IGES import, transform, booleans,
roles, zones, nozzle region, edge size, fillet, chamfer, split by a plane, enclosure, face names, refinement.

| 2D feature | 3D |
|---|---|
| Sketch a profile with the mouse (on a plane) for revolve / extrude | **done** (3D sketching stage, 29 Nov 2026): Sketch on a plane (XY / YZ / ZX or a flat face) with the 2D tools; Revolve / Extrude a sketch (tests/gui/test_sketch3d_gui.py) |
| Constraints, driving dimensions | **done** (3D sketching stage, 29 Nov 2026): the 2D solver on the sketch plane |
| Shell, pattern, draft, offset of faces | **partly done** (3D sketching stage, 29 Nov 2026): shell, pattern, draft on an extrusion; draft of an existing face and offset of a body not available in the kernel (gap register) |
| Measure (distance, angle, area) | **done** (3D sketching stage, 29 Nov 2026): area / volume / length of one item; distance and angle between two |

## 4. Mesh step and mesh files

| 2D feature | 3D |
|---|---|
| Mesh import: Gmsh, SU2, CGNS, Fluent ASCII | **done** (3D sketching stage, 29 Nov 2026): Fluent 3D ASCII read; `imported_mesh` takes 2D and 3D files with a boundary-type table |
| Mesh export: Gmsh, SU2, CGNS (+ zones) | present for 3D |
| Inspect the volume mesh (cut / clip through the cells) | **present** (checked (3D sketching stage, 29 Nov 2026): *Cut* x / y / z shows the whole cells a plane passes through, `MeshView.show_mesh_3d`; quality colouring, histogram, worst cell) |
| Structured meshes (O / C-grid) | **done** (structured blocking stages: sphere / cone O-grids, nozzle butterfly, wing C-grid, mixed meshes) |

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
