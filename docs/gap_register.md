# AeroFlowSim gap register

A living checklist of everything AeroFlowSim needs to reach its goal: a GUI-first, open-source CFD
tool for nozzle and propulsion aerodynamics that students can install, use, trust and build on.

**How to use it (CLAUDE.md rule):** read this file at the start of every prompt; at the end, update
the status of the items that moved, add any new gaps found, and report both to the user.

**Status:** `done` · `partial` · `planned geometry workspace` (planned in that prompt) · `later` · `out of scope`
**Priority:** **P1** needed for the 2D alpha release · **P2** needed for version 1.0 · **P3** nice to have

Last updated: 3D Results workspace (2026-11-15).

## 1. Platform and GUI

| Item | Status | Priority | Notes |
|---|---|---|---|
| Desktop GUI (Qt + PyVista/VTK), started with `python -m aeroflowsim gui` | done | P1 | Desktop GUI stage |
| Auto-generated input panel from `schema.toml` (all types, units, ranges, help, groups, show_if, files) | done | P1 | logic in `gui/panel_model.py`, tested without a window |
| Workflow steps Geometry → Mesh → Setup → Run → Results with status colours | done | P1 | workflow strip at the bottom (own design, not a Workbench clone) |
| Out-of-date tracking (fingerprints) and clearly labelled old results | done | P1 | `project.py` |
| Background jobs with progress and Cancel, GUI never freezes | done | P1 | warm helper process, `tasks.py` |
| Undo / redo of input changes | done | P1 | QUndoStack; geometry workspace edits are undoable too (geometry workspace: one command per history change) |
| Light / dark theme, remembered | done | P2 | one app-wide style sheet per theme; plots follow the theme, saved pictures keep the light "paper" style |
| Dockable panels, menus, toolbar, shortcuts | done | P1 | |
| Right-click (context) menus in the views | done | P2 | geometry workspace (21 Oct); mesh and results views (post-processing and alpha release): zoom to fit, reset view, save picture; results also probe, pin probe, line surface, streamline seed |
| Boundary-condition table in the Setup step (one row per named boundary: type, values, Default) | done | P1 | 2D Euler solver stage: input type `boundaries`, logic in `gui/boundary_logic.py`, drawn by `panel.py`; defaults follow the template inputs; undoable |
| Live monitors in the Run step (residual per equation, thrust / mass flow / Cl, Cd, Cm, positivity) | done | P1 | 2D Euler solver stage (`figures.residual_figure`, `tasks.py` batches) |
| Run step: suggested numerics and 'What to try' after a failed run | done | P2 | 2D Euler solver stage (smart rules, applied only by the user) |
| Results step for 2D flows: field view (field, colour map, range, edges, cell values), wall p/p0 or Cp, convergence, .vtu | done | P1 | 2D Euler solver stage |
| Results view: picture export in the paper style, mirror about the axis, streamlines | done | P2 | post-processing and alpha release: Display panel (gui/post_panels.py, gui/flow_view.py); PNG 1-8 x resolution, transparent, paper style in both themes, copy to clipboard |
| Results workspace (Fluent-level post-processing): contours (smooth / cell / banded), lines with labels, vectors, streamlines, 3D revolve, 1/2/4 linked views, saved scenes, surfaces, integrals, fluxes, forces, report definitions, XY plots, snapshots and differences, custom fields, histogram, hover values | done | P1 | post-processing and alpha release: logic in aeroflowsim/post (no Qt), tests/test_post*.py, tests/gui/test_post_gui.py |
| **Bug: input values hidden when the Inputs dock is narrow** (external_2d: right-aligned numbers scrolled out of view) | done | P1 | fixed after geometry workspace: long labels wrap, boxes keep a minimum width, no sideways scrolling; the dock cannot be made narrower than about 320 px (`tests/gui/test_panel_qt.py`) |
| Rubber-band (box) selection in the geometry view | done | P2 | 21 Oct: drag a box (left to right: inside only), with a pick filter for points / edges / faces (`tests/gui/test_view_aids.py`) |
| Workspace view aids: own icon set (both themes), adaptive grid, xyz axes triad, cursor position, 2D/3D switch, revolve preview of axisymmetric geometry | done | P2 | 21 Oct (`gui/icons.py`, `gui/geometry_view.py`; `tests/gui/test_view_aids.py`) |
| CAD-style mouse handling in the workspace (zoom about the cursor, Shift/middle drag to pan) | done | P2 | 21 Oct (`tests/gui/test_view_aids.py`) |
| Parity check of the desktop GUI against Streamlit by the user | partial | P1 | user checks every template; then remove `app.py` + streamlit (ask first). The Streamlit GUI cannot edit the boundary-condition table (it uses the defaults) |
| Remove the Streamlit GUI (`app.py`, `streamlit_panel.py`, `job.py`, `plots.py`, `settings.py`) | later | P2 | only after the parity check, with the user's OK |
| Windows installer + Start-menu shortcut | done | P1 | post-processing and alpha release: PyInstaller one-folder + Inno Setup (tools/build_installer.py), per user, .afsproj association (project.afsproj in each project), uninstaller, smoke test; GitHub workflow on tags. NOT code-signed (SmartScreen warning documented) |
| Code signing of the installer | later | P2 | needs a certificate; until then SmartScreen warns |
| Linux and macOS: installers and pip package | partial | P1 | 2026-10-31: `pip install aeroflowsim` (templates, examples, icons and docs installed as data files in `share/aeroflowsim`, found by `discovery.DATA_DIR`); macOS (Apple silicon) in the test matrix; per tag: macOS .dmg (arm64 + Intel) and Linux AppImage (x86_64, built on Ubuntu 22.04), smoke-tested in CI and attached to the release. PyPI publishing waits for the owner's PyPI account (trusted publisher, `PUBLISH_PYPI` variable). Not yet: Apple signing / notarisation (Gatekeeper warning documented), Linux ARM, file association on macOS / Linux, a test on a real Mac by a person |
| Quick validation set in CI: Mach 6 cylinder carbuncle check and MMS memory | partial | P2 | Found 2026-10-31 when the full CI ran on all systems: (1) the quick-set cylinder check `off > 100 x on` fails on Windows, Linux and macOS alike (CI: on 0.075, off 0.0013; this PC's report_quick.md: on 3.6e-4, off 9.0e-7) - with implicit LU-SGS both coarse runs settle, so the metric no longer separates fix on / off; the full set and the stand-off distance are unaffected. Needs a quick-set run that stays unsteady without the fix (explicit scheme or more iterations for the OFF run). (2) the MMS study's worker processes run out of memory on the 7 GB Linux CI machine: fewer workers when memory is small |
| Help > Copy diagnostic info, log file, error dialog | done | P1 | post-processing and alpha release: aeroflowsim/diagnostics.py, %APPDATA%/AeroFlowSim/aeroflowsim.log |
| Example projects on the start page | done | P1 | post-processing and alpha release: examples/ (N2 nozzle with result, NACA 0012, wedge, Sod), tools/make_examples.py |
| Shipped example projects open with their mesh and result marked out of date | partial | P2 | found 2026-11-03 (also with the code before the 3D stage): N2 nozzle and Sod show outdated, because the fingerprints include the version and template code; regenerate them with tools/make_examples.py before each release (and test that they open up to date) |
| 3D view rotation, 3D picking | done | P2 | 3D geometry and meshing: `gui/geometry3d_view.py` (trackball rotation, standard views, face picking, box selection left-to-right / right-to-left, hide / isolate / show all, section plane) and `MeshView.show_mesh_3d` (boundary faces, cut through the volume, cell / face picking, worst cell); `tests/gui/test_geometry3d_gui.py` |
| 3D workspace: pick EDGES (e.g. for a local edge size) | later | P2 | edges have stable ids (`E(face a|face b)`) and are drawn, but cannot be clicked or given a size yet; sizes come from walls, curvature and refinement regions |
| 3D workspace follows the length-unit preference in its dialogs | later | P3 | 3D dialogs take mm like the 2D workspace; Properties and Dimensions follow View > Units |
| Units system in the GUI (SI, mm, imperial; SI inside) | done | P2 | gas library and units: View > Units (length, pressure, temperature, mass flow, force, area, velocity; presets small propulsion / SI / imperial); inputs, Setup table, key numbers, card, plots, colour pictures, CSV/PNG export follow it; projects, command line, summary.yaml and the validation report stay SI. The geometry workspace stays in mm |
| Geometry workspace follows the length-unit preference | later | P3 | the workspace still shows and accepts mm only |
| Units in the Geometry summary, mesh Properties and validity-check messages | done | P2 | gas library and units close-out: check messages carry their numbers as quantities (SI text for the command line and summary.yaml, the user's units in the GUI); Geometry Dimensions and Properties, mesh table and cell/boundary Properties follow View > Units; plot ticks at round values of the chosen unit |
| Properties panel too narrow for long values by default | later | P3 | the dock can be widened by hand; values are cut off at first |
| Gmsh "save .msh" writes into the template folder, not the project | partial | P2 | case code uses `CASE_DIR/mesh`; move to the project's `mesh/` (needs a case-contract change) |
| GUI usable at 125-150 % display scaling, keyboard-only use | partial | P2 | post-processing and alpha release: screenshots at 100 % and 150 % (tools/screenshots.py --scale 1.5) looked at; keyboard-only use not checked |

## 2. Projects and reproducibility

| Item | Status | Priority | Notes |
|---|---|---|---|
| Templates (`cases/`) separate from projects (`*.afsproj` folders) | done | P1 | |
| New / open / save / save as / duplicate / recent / ask to save on exit | done | P1 | |
| Input files copied into the project, relative paths (zip and share) | done | P1 | |
| Exact saved results reopened without re-running (`results/run.npz`, no pickle) | done | P1 | |
| Command line runs projects (`python -m aeroflowsim run "<folder>.afsproj"`) | done | P1 | same engine, identical results (tested) |
| Import of old Streamlit settings files | done | P2 | old files are left untouched |
| Template change detection on open (warning) | done | P2 | fingerprint of `schema.toml` + `case.py` |
| Project archive export/import as one `.zip` from the GUI | later | P3 | a zipped folder already works |
| Automatic report (HTML/PDF) of a project | done | P1 | post-processing and alpha release: aeroflowsim/post/report.py (self-contained HTML, matplotlib PDF), GUI and `python -m aeroflowsim report` |
| Solution snapshots, interpolation onto a new mesh, patch regions | done | P1 | post-processing and alpha release; interpolated start saves only ~8 % of the iterations on the N2 nozzle because the residual is normalised by the first iterations (already small for a good start): normalise by the previous run's level, as a continued run does (Speed stage) |

## 3. Geometry

| Item | Status | Priority | Notes |
|---|---|---|---|
| Parametric nozzle, CSV wall profile, rounded throat | done | P1 | |
| Shape library (wedge, diamond, NACA 4-digit, cylinder, cone, coordinates file) | done | P1 | |
| Geometry step shows boundaries named and coloured | done | P1 | now the clickable workspace for 2D templates; 1D templates keep the read-only drawing |
| Geometry workspace: history of operations, replay, stable edge ids, `geometry/history.json` | done | P1 | Geometry workspace stage (`geometry_model/`) |
| Import CSV/DAT, nozzle wall CSV, DXF, 2D STEP/IGES, 3D solid cut by a plane, unit choice, healing | done | P1 | geometry workspace; checked with the user's IGES nozzle domain |
| Edit (move, rotate, scale, mirror, point table, drag points, delete, fillet), sketch (line, arcs, spline, rectangle, circle), snapping | done | P1 | geometry workspace |
| Sketch constraint solver (coincident, horizontal/vertical, parallel, perpendicular, equal, tangent, point on, fix) and driving dimensions (distance, length, radius, angle), degrees-of-freedom status, conflict/redundancy detection | done | P2 | 21 Oct (`geometry_model/constraints.py`, Levenberg-Marquardt; `tests/test_constraints.py`) |
| Draw with the mouse: live rubber band, inference snapping (end, intersection, centre, midpoint, tangent, perpendicular, on curve, angle steps, alignment), typed points while drawing | done | P1 | 21 Oct (`geometry_model/inference.py`, `gui/sketch_tools.py`; `tests/test_sketch_tools.py`) |
| Edit tools: split face / edge, trim, extend, offset, chamfer, pattern (linear, circular), fill, merge faces | done | P1 | 21 Oct (`geometry_model/edit_operations.py`; `tests/test_geometry_edit.py`, `tests/gui/test_main_window.py`) |
| Enclosure tool (circle, rectangle, C-domain, full/half; nozzle plume region and inlet plenum), drag handles | done | P1 | geometry workspace |
| Booleans (OpenCASCADE), name boundaries by clicking (suggestions, rename, types, inflation), refinement regions (box, circle, wake) | done | P1 | geometry workspace; boundary types in one table, extended in the 2D Euler solver stage |
| Geometry validity checks, export STEP / DXF / CSV | done | P1 | geometry workspace |
| Remaining shapes: bell nozzle (Rao), planar MOC nozzle, ramp intake (1-3 ramps), spike intake, biconvex, NACA 5-digit (standard + reflex), nose cones (tangent/secant ogive, von Karman, LV-Haack, power, parabolic, ellipse, blunt nose, afterbody), sphere, hemisphere-cylinder, sphere-cone capsule, blunted cone | done | P2 | shapes, grids and mesh import part 1: `aeroflowsim/shapes/`, `nozzle_contours.py`, `intake_theory.py`; each tested against its equation (`tests/test_shapes_new.py`); theory manual section 14 |
| Smart rule "shock on lip" (cowl lip on the ramp / cone shocks) | done | P2 | shapes, grids and mesh import: `smart_rules.shock_on_lip`, shown with reason and Apply, never automatic |
| Rao bell angles are chart readings (digitised Huzel-Huang plot 4-16, about +-0.5 deg), range eps 5.2-50.3, Lf 60-100 % | partial | P2 | primary chart/paper not reachable; outside the range the user types theta_n and theta_e. Replace by a sourced table when the book is at hand |
| Axisymmetric (and bell-contour) Method-of-Characteristics nozzle | later | P3 | shapes, grids and mesh import implemented the planar minimum-length nozzle only (stretch goal not done) |
| Shapes with two bodies (intake centre body + separate cowl, open through-duct) | later | P2 | `ShapeProfile` is one closed outline: the intake shapes join cowl and centre body with a rear block, so the duct is a dead-end pocket (shock system and capture only) |
| NACA 5-digit constants: tabulated for L = 2 only (x10-x51); other L scale k1 linearly; 210 line is 2.8 % off its design lift (3-digit r) | partial | P3 | constants from Wikipedia (NASA TM X-3284 not reachable) |
| Unsourced default dimensions (capsule, intake angles, MOC characteristics count) | partial | P3 | illustrative inputs, labelled as such in the help text |
| 3D geometry workspace: STEP/IGES solids (closed shells sewn), box / cylinder / cone / sphere, revolve (profile or nozzle wall CSV), extrude, transform (copy), union / subtract / intersect, fluid / solid, delete, enclosure box / cylinder / sphere (half domain with symmetry plane), face names with prism-layer tick, refinement box / sphere / cylinder, stable face ids (lineage), STEP export, undo / redo | done | P2 | 3D geometry and meshing: `geometry_model/kernel3d.py`, `operations3d.py`, `built3d.py`; history format 2 (`"dimension": 3`), 2D histories unchanged; `tests/test_geometry_3d.py`, `validation/geometry_3d/` (24 exact references) |
| 3D: fillet / chamfer of solid edges, shell, split body by a plane, pattern, draft | partial | P2 | full 3D release: fillet, chamfer, split by a plane and a local edge size done (Edges selection filter); shell, pattern and draft later |
| 3D nozzle helpers: plume region and inlet plenum round an imported nozzle | done | P2 | full 3D release: Plume / plenum operation (own zone, quarter or full nozzle on the x axis); a half nozzle is not supported (message) |
| Revolve of a CSV wall profile uses straight segments between the points | partial | P3 | the 2D workspace uses splines; fine CSV points make the difference small (1e-6 of the volume for 400 points) |

## 4. Meshing

| Item | Status | Priority | Notes |
|---|---|---|---|
| Face-based mesh format, `.vtu` export | done | P1 | |
| Structured nozzle mesh, Gmsh triangles / quad-dominant, inflation layers | done | P1 | |
| Mesh quality fields and validity checks, click a cell to see its values | done | P1 | |
| **Bug: quasi-1D mesh fails for n_cells ≥ about 450** (`OverflowError` in throat grading) | done | P1 | fixed in gas library and units: the growth-factor search had an upper end of 10, and 10^450 overflows; tested from 300 to 20 000 cells, runs at 300 / 450 / 1 000 / 5 000 cells |
| Quasi-1D residual stalls on fine meshes (minmod limit cycle in the smallest throat cells: near 1e-7 from 450 cells, near 1e-2 at 5 000 cells) | partial | P2 | the solution is steady (mass balance 0.001 %, exit Mach to 1e-5); use tol 1e-6 or CFL 0.1; a smoother limiter (van Albada) or implicit time stepping (Speed stage) should fix it |
| Structured C-grid (airfoils, sharp trailing edge, wake cut) and O-grid (cylinder, sphere, smooth closed bodies), exact first-layer height, Coarse / Medium / Fine presets, same patch names as the Gmsh mesh | done | P2 | shapes, grids and mesh import part 2: `aeroflowsim/structured_mesh.py` (NumPy, not Gmsh transfinite: exact first layer, tested), input *Mesh type* in `external_2d`; `tests/test_structured_mesh.py`; theory manual section 14 |
| C-grid for blunt trailing edges, and for outlines with interior corners (diamond, wedge, flat-base bodies) | later | P2 | refused with a message; needs a base block / multi-block grid (a block of cells behind the base, corners as block edges) |
| Structured grid for edited workspace geometry | later | P3 | refused with a message; edited geometry is meshed with Gmsh |
| Structured grid far-field cells in the wake are very flat (aspect ratio about 1,300-4,800 along the wake, first layer 1e-3 c) | partial | P3 | normal for a C-grid with a thin first layer; irrelevant for Euler flow, revisit for viscous flow (Phase 4) |
| Mesh import (Gmsh .msh v2/v4, SU2, CGNS unstructured 2D, Fluent ASCII 2D) with unit, planar / axisymmetric choice and boundary-type map; export to Gmsh 2.2 / 4.1, SU2, CGNS; template "Start from an existing mesh"; `mesh-info` / `mesh-convert` | done | P2 | shapes, grids and mesh import part 3: `aeroflowsim/mesh_io.py`, `cases/imported_mesh`; round trips exact for all four writers (`tests/test_mesh_io.py`) |
| Import dialog with a boundary-type TABLE (one row per tag, drop-down) in the GUI | later | P2 | now the map is a text input (`name: type, ...`) with the list of found names and their types shown under the inputs; a Qt table dialog and Tools > Convert mesh are not built |
| Mesh import: 3D meshes (Gmsh v2/v4, SU2: tetrahedra, pyramids, prisms, hexahedra) | done | P2 | 3D Euler solver part 2: `mesh_io._read_gmsh_3d`, `read_su2` NDIME 3, `_mesh_from_raw_3d` (orientation fix, every face tagged); round trips on every cell type |
| Mesh import: CGNS 3D, higher-order elements, binary Fluent, multi-zone CGNS, Fluent export | partial | P2 | full 3D release: CGNS 3D and multi-zone CGNS / SU2 / Gmsh / Fluent cell zones done; higher-order elements, binary and 3D Fluent, Fluent export later |
| 3D mesh export: Gmsh 2.2 / 4.1, SU2, CGNS (TETRA / PENTA / sections per patch), .vtu; GUI *Export mesh…* and `export <project> --mesh FILE` | done | P2 | 3D geometry and meshing: `mesh_io.write_mesh` and the 3D writers (VTK -> Gmsh / CGNS prism order); Gmsh reads the files back with positive Jacobians (`tests/test_workspace_mesh3d.py`); not yet opened in SU2 itself |
| CGNS export checked with an external CGNS reader | later | P2 | only our own reader was available; open an exported file in SU2 / ParaView once |
| Planar nozzle template (for the MOC nozzle) | later | P2 | `tools/nozzle_flow_checks.py moc` solves the planar nozzle directly; no template runs planar internal flow of a wall profile |
| MOC nozzle flow check: exit Mach 2.23 mean / 2.28 centre line vs design 2.4 on a 2,560-cell mesh (wall cell 1.88) | partial | P2 | contour verified exactly by the area ratio; the CFD deficit comes from the coarse mesh, the throat-corner limit cycle (residual stalls near 1e-3, speed stage) and the sonic line that is not straight; needs a finer mesh and the implicit solver |
| NACA 0012 C-grid vs triangles (Mach 0.5, alpha 1.25): Cl 0.1751 vs 0.1681 (reference 0.1800), neither converged in 8,000 iterations (C-grid 945 s, triangles 348 s) | partial | P2 | C-grid 2.7 % below the reference, triangles 6.6 %; a converged comparison needs the speed stage |
| Mesh of an edited geometry with named boundaries as patches (`workspace_mesh.py`), inflation on marked walls | done | P1 | geometry workspace; layers must end on straight boundaries |
| Structured mesh of an edited nozzle geometry | later | P3 | edited geometry uses Gmsh triangles / quads (clear message) |
| Gmsh .msh export of workspace meshes | done | P3 | 3D geometry and meshing: *Export mesh…* in the Mesh step writes .msh, .su2, .cgns or .vtu for any face-based mesh |
| Smart rule: suggested enclosure and mesh sizes | done | P2 | geometry workspace (`smart_rules.py`), shown with reasons, applied only by the user |
| Adaptive mesh refinement | planned adaptive mesh refinement | P2 | |
| 3D meshes: Gmsh tetrahedra + prism layers grown from named walls (ending on flat neighbouring boundaries), size fields from walls / curvature / refinement regions, minimum size, cell estimate and limit (3 million), template `external_3d` (mesh only) | done | P2 | 3D geometry and meshing: `workspace_mesh3d.py`, `prism_layers.py`; `tests/test_workspace_mesh3d.py`, `validation/mesh_3d/` (volume 0.000 %, first layer 0.4 %, three levels, 30 s for 0.72 million cells) |
| 3D mesh quality: equivolume skewness, dihedral angle, first-layer height reached, volume ratio for tetrahedra; checks before any run (negative volume = error) | done | P2 | 3D geometry and meshing: `mesh_quality.py`, `checks.py`; Mesh step histogram and Worst cell |
| Prism layers next to a CURVED boundary that is not a wall (e.g. a curved symmetry or inlet surface) | later | P2 | refused with a message; needs the layer columns projected onto the curved surface and that surface remeshed on the OCC geometry |
| Prism layers: collision of layers from facing walls (narrow gaps), layer-height reduction at sharp concave corners, pyramid caps | partial | P2 | inverted prisms are found and refused with a message (smoothing first); no automatic local thinning yet (Fluent / Pointwise shrink the layers in a gap) |
| Faster 3D meshing (HXT, parallel) and meshes above 3 million cells | later | P2 | serial Delaunay keeps meshes reproducible; HXT is parallel but its result can depend on the thread count |

## 5. Physics and solvers

| Item | Status | Priority | Notes |
|---|---|---|---|
| 1D Euler (HLLC, MUSCL, SSP-RK2), quasi-1D nozzle, local time stepping | done | P1 | validated |
| Gas library + custom gas (designed for mixtures) | done | P1 | gas library and units: `GasModel` interface (`aeroflowsim/gases/`), calorically perfect gas with Sutherland / power laws; N2, air, O2, Ar, He, Kr, Xe, CO2, H2, H2O, R-236fa with a source for every value (NIST WebBook fits, US Std Atmosphere 1976, GRI-Mech 3.0); gas dropdown in the quasi-1D Setup, custom gases in the user library and copied into projects; Tools > Gas library |
| Thermally perfect gas (cp(T) from the stored NASA 7-coefficient polynomials) | later | P2 | polynomials stored for N2, O2, Ar, CO2, H2, H2O; needed for hot gases (CO2 and R-236fa are constant-cp only within about 15 K of room temperature) |
| Custom-gas form: critical point and acentric factor | done | P3 | gas library and units close-out: optional fields (temperature and pressure in the user's units; all three or none); without them the ideal-gas check says it cannot run and why |
| Custom-gas form: saturation curve | later | P3 | without it the condensation check reports 'cannot be estimated' for custom gases |
| Gas mixtures (mole fractions of library gases), humid air | later | P2 | the data model keeps molar mass and critical constants per gas, ready for mixing rules |
| 2D / axisymmetric Euler with local time stepping, carbuncle fix | done | P1 | 2D Euler solver stage: `aeroflowsim/euler/` (rotated HLLC + HLLE blend at compressions, least-squares gradients, Venkatakrishnan / Barth limiters with freezing, positivity fallback, well-balanced axisymmetric source, SSP-RK3 / Jameson, CFL back-off); 3D-ready (flux and gradients tested on 3D cells) |
| Residual stall on triangle meshes of the sharp-throat nozzle (about 1e-4, a few cells at the throat corner; slow with a rounded throat) | partial | P2 | 2D Euler solver stage finding: structured meshes converge to 1e-6; on triangles the thrust and Isp settle to about 0.1 % but the residual criterion is not met. Implicit LU-SGS (Speed stage) is the planned cure. The fine wedge mesh (11,958 triangles) stalled near 4e-4 after the local limiter scaling and the compression-only sensor (together, not either alone: limiter chatter in the base wake); fixed by also freezing the limiter when the residual stalls (no new lowest value for 1,000 iterations after 3 orders): it converges in 4,478 iterations, every converged validation number unchanged |
| Slow convergence at low Mach number (Mach < 0.3, e.g. the nozzle inlet at Mach 0.01) | partial | P2 | explicit density-based solver; the smart rule warns; preconditioning in low-Mach preconditioning, implicit in 8 |
| Full boundary-condition set from named boundaries | done | P1 | 2D Euler solver stage: total-pressure (direction normal or at an angle) and mass-flow inlets, pressure outlet (automatic supersonic switch), supersonic in/out, characteristic far field, slip wall, symmetry, axis; tested one by one |
| Initialisation options, restart from a saved solution, live monitors | done | P1 | 2D Euler solver stage: uniform, quasi-1D (axisymmetric nozzles, from the mesh's wall profile), previous result (same mesh) |
| Thrust / Isp / Cf, Cp / Cl / Cd / Cm | done | P1 | 2D Euler solver stage: thrust two ways (exit plane; wall + inlet), Isp, Cf, discharge coefficient, ideal quasi-1D Isp; Cl, Cd, Cm in body and wind axes, Cp along the wall |
| Time-accurate 2D runs in the GUI (end time input, snapshots, animation) | later | P2 | the solver supports a global time step and an end time (2D shock tube validation); no template exposes it yet (unsteady flow). The frame recorder already stores physical times (frame label "t = ..."); unsteady flow adds a "frame every dt" option |
| Thermally perfect gas in the 2D solver | later | P2 | the solver uses only the GasModel (T(e), c(T)); the far-field and isentropic-inlet relations use gamma at a reference temperature and need generalising with a thermally perfect gas |
| Numba kernels and multi-core residual | done | P2 | speed (Numba): 9-17 x on one core, 31-70 x with 16 threads (validation/timing.md); bit-identical for any thread count; NumPy kept as reference (1e-12) |
| Implicit time stepping (LU-SGS) | done | P2 | speed (LU-SGS): default for steady runs; subsonic inlet/outlet still explicit in the implicit operator (an implicit boundary Jacobian would speed up the nozzle further) |
| Venkatakrishnan K = 5 loses order on smooth flows (MMS triangles 0.71 at 64-128); K = 20 keeps 2.0 but overshoots more at shocks | partial | P2 | speed (LU-SGS): table in theory 13d; next: Michalak & Ollivier-Gooch (2009) accuracy-preserving limiter as an option |
| One-core speed-up on the MMS quads 8.8 x (target 10 x) | partial | P3 | speed (Numba): gradient and limiter kernels are compute-bound; a fused gradient + limiter kernel could gain more |
| PyInstaller build with Numba not tested | partial | P1 | speed (Numba): `--collect-all numba llvmlite` added; check the installer and its first-run compile (kernels.CACHE) before the speed (LU-SGS) release |
| NACA 0012 Mach 0.8 Cl 4.8 % low, flat over 14.5k-137k cells | partial | P2 | speed (LU-SGS): suspected far-field size (30 c, no vortex correction); do a domain study 30/100/300 c or add the far-field point-vortex correction |
| Diamond residual stall | done | P2 | speed (LU-SGS): converges with both schemes (LU-SGS to 5e-12 in 975 iterations) |
| BMG point z = 2.24 in, planar MOC nozzle finer mesh, quasi-1D fine-mesh stall, triangle-nozzle stall (~1e-4) | planned | P2 | speed (LU-SGS) parts 2, 7, 8 not reached in the session: next prompt |
| Ghost states (boundary conditions) still NumPy | later | P3 | speed (Numba): boundary faces only, ~0 % of the time now; port when the GPU kernels come |
| Low-Mach preconditioning | planned low-Mach preconditioning | P2 | |
| Parametric studies and batch runs | planned parametric studies | P2 | |
| Unsteady flow (dual time stepping) | planned unsteady flow | P2 | |
| 3D Euler solver (5 equations, every BC through the face normal, LU-SGS, forces with symmetry planes, 3D nozzles, 3D Results, autosave, memory check) | done | P1 | 3D Euler solver stage: free stream 1e-13 on every cell type, MMS order 1.75-1.97, validation/euler3d_* (see report.md); docs/roadmap/3d_euler_solver.md ledger |
| Multiple fluid zones (Fragment / shared topology, cell zones, per-zone settings) | done | P2 | full 3D release: conformal zones (2D and 3D), per-zone name / size / exclude / start state, zone balance; per-zone physics (porous media, sources, moving frames) and non-conformal interfaces later |
| Second-order robustness on triangles / tetrahedra at strong shocks | partial | P1 | 3D accuracy on tetrahedra: cone, ramp, 3D nozzle now PASS (causes: resolution, a measurement bug, 5 cells across the throat; theory manual 13l). Sphere Mach 3 still FAIL (0.2269 R, limit 0.2152): a bow-shock instability on fine tetrahedra (18 cells at the shock never settle; 2D triangles of the same size pass). Needs new numerics: stage `3d_shock_stability.md` |
| Inviscid blunt-body wake on unstructured meshes not steady to round-off (126k sphere timing target cannot be met as defined) | partial | P2 | viscous stage: with viscosity the cylinder wake at Re 40 is a steady recirculation (validation/viscous_cylinder_re40, converged check); inviscid case unchanged. Earlier: robust-second-order stage: residual ~1e-4 held by ~1 % of the cells behind sphere / cylinder (implicit and explicit alike) while Cd settles to 5 digits; forebody results judged with the monitors. Expected to disappear with viscosity (laminar stage) |
| Far-field near-sonic outflow blend in 2D | later | P2 | not adopted in the robust stage either: it would change 2D numbers |
| Far-field near-sonic outflow blend (normal Mach 0.9-1.1) in 2D | later | P2 | 3D only (2D bit for bit); adopt in 2D with a re-validation |
| 3D Results = the 2D Results workspace (same page, seven left-hand tabs, 1 / 2 / 4 linked views, saved scenes, plots under the view, named planes / iso-surfaces / clips / lines / points, Display options, streamlines, custom fields, hover, histogram, animation) | done | P1 | 3D Results workspace stage (15 Nov 2026): every row of `docs/audit_3d_vs_2d.md` section 2; logic in `post/surfaces3d.py`, `post/streamlines.py`, `post/sampling.py`, `gui/results_logic.prepare_3d`; `tests/test_post3d.py`, `tests/gui/test_post3d_gui.py` |
| Free-stream inputs shown for nozzle projects of external_3d | later | P3 | they do nothing for an internal flow; hide them when the mesh has an inlet |
| Low-Mach preconditioning | planned | P1 | next stage: docs/roadmap/low_mach_preconditioning.md |
| Laminar Navier-Stokes (2D, axisymmetric, 3D), no-slip adiabatic / isothermal / sliding walls, wall heat flux | done | P1 | viscous-flow stage: `euler/viscous.py`, NS MMS order 1.74-2.06 on 8 mesh kinds; Couette, Poiseuille, Blasius, Mach 2 plate heat transfer PASS (validation/report.md) |
| Spalart-Allmaras (SA-noft2) and k-omega SST (SST-V), exact wall distance | done | P1 | viscous-flow stage: `euler/turbulence.py`, loosely coupled implicit SGS; transport MMS order 0.93-1.00 (expected 1); TMR flat plate on 136 x 96 / 272 x 192: SHORTFALL - did not finish inside the 2.5 h limit (no result; only the coarse 60 x 48 SA check, Cf 1.3 % off) |
| Slip-wall (rarefied) boundary condition for micro-nozzles (Maxwell slip, temperature jump) | later | P2 | not in the viscous stage; the N2 cube-sat nozzle at 1 bar has Kn ~ 1e-3 at the throat (continuum) |
| Square duct (3D laminar) 2.3 % / 1.7 % off the series | partial | P2 | full 3D release: NOT resolution - 24 x 24 per half side (converged 1e-9, 36,864 cells, 707 s) gives -3.2 % (u_max/u_mean) and +2.9 % (fRe), larger than at 12 x 12; next hypotheses: flow not fully developed at the station (8 D duct), compressibility (Mach / density change along the duct); test with the 20 D duct and at lower Mach (low-Mach stage) |
| Cylinder Re 40 and sphere Re 100 references (Coutanceau & Bouard, Dennis & Chang, Johnson & Patel) | open | P1 | PENDING REFERENCE: papers not reachable (paywall); attach PDFs. Sphere Re 100 3D not run |
| NACA 0012 Re 6e6 (SA, SST) and 3D extrusion; 3D quarter cube-sat nozzle with prism layers; ONERA M6 (3D turbulent) | partial | P1 | full 3D release: 3D cube-sat nozzle laminar with prism layers pre-registered (validation/nozzle_3d_laminar); ONERA M6 Euler PASS (mean Cp RMS 0.0996, limit 0.10; NASA NPARC data in validation/onera_m6/data), Spalart-Allmaras M6 not run; sphere Re 100 laminar PENDING REFERENCE (Johnson & Patel data not attached) |
| TMR flat plate finest grid (544 x 384) | planned | P2 | ~20 h at current cost; after preconditioning / line-implicit |
| Low-Mach stiffness of viscous runs (acoustic pseudo-time step of the Rusanov LU-SGS) | open | P1 | measured in the viscous stage (Couette at 1 atm does not converge in 40k iterations); validation cases run at low pressure; cure: low-Mach preconditioning (next stage) |
| Constant-density liquids (preconditioned) | later | P3 | Phase 4 |
| Real gas (Peng-Robinson), multi-species, combustion, high-temperature gas | partial | P3 | Phase 5; gas library and units: Peng-Robinson Z used by the ideal-gas check (about 1 % at 50 bar N2, but |Z - 1| 9 % instead of 14 % at 300 bar: a better EOS is needed for computing) |
| Two-phase / condensation, cavitation, conjugate heat transfer | later | P3 | Phase 5 "later" list; gas library and units: condensation risk check (margin to the saturation / frost temperature) |
| Sourced sublimation (frost) curves below the triple point | later | P3 | now Clausius-Clapeyron continuation of the vapour-pressure curve: an upper limit of the margin (N2 at 3.4 kPa: 0.6 K too warm); air has no dew line |
| Rotating machinery, free-surface flows, structures | out of scope | - | |

## 6. Post-processing

| Item | Status | Priority | Notes |
|---|---|---|---|
| 1D field plots vs reference, key numbers, shape view, x-t diagram, CSV/PNG export | done | P1 | matplotlib embedded |
| 2D/3D field contours in the VTK view | done | P1 | 2D Euler solver stage: field, colour map, range, mesh edges, click a cell for all its values (smooth contour lines and isolines: post-processing and alpha release) |
| Streamlines, line probes, surface plots (Cp vs x) | done | P1 | post-processing and alpha release |
| Flow animation (play back how the flow developed; GIF / MP4) | done | P2 | 2026-10-31: frames recorded during 2D runs (automatic 50-100 frames or every N iterations; appended on continue), Animation tab (play, step, slider, speed, loop, fixed / per-frame range, every Display setting), 1D snapshots of Sod, GIF export (MP4 when ffmpeg is installed), `export --animation`. Not yet: recording by physical time step for time-accurate 2D runs (no 2D template is time-accurate yet, see section 5), animation in the HTML report. 3D runs: done in the 3D Results workspace stage (playback, GIF / MP4 of the live view) |
| Image / CSV / VTK export of solution fields | done | P1 | post-processing and alpha release: CSV (cells / nodes), VTU with node data, Tecplot ASCII, surface CSV, report-definition CSV; GUI and `export` command |
| Order-preserving limiter | later | P2 | post-processing and alpha release MMS finding: Venkatakrishnan with a constant K loses order under refinement on smooth flows (triangles 0.7-1.0 at 64->128, 1.1-1.3 at 32->64); e.g. Michalak and Ollivier-Gooch (2008) or a K that scales with h |

## 7. Verification, validation, trust

| Item | Status | Priority | Notes |
|---|---|---|---|
| Validity checks (convergence, mass balance, mesh quality) | done | P1 | gas library and units: + ideal-gas validity, condensation risk, temperature range of the gas data |
| Validation report (quasi-1D, Sod, nozzle geometry, external geometry, geometry workspace) | done | P1 | numbers of the old cases unchanged in the 2D Euler solver stage; gas library and units added the quasi-1D mesh-refinement study |
| 2D Euler verification and first validation (free stream, well-balanced, gradients, BCs, 2D Sod along x and diagonal, Mach 2 wedge, Mach 6 cylinder + carbuncle test, N2 nozzle on 6 meshes) | done | P1 | 2D Euler solver stage: `tests/test_euler_*.py`, `validation/euler2d_*` |
| Run the validation suite from the GUI (Tools menu) | done | P2 | |
| MMS order-of-accuracy verification (structured and triangle meshes) | done | P1 | post-processing and alpha release: aeroflowsim/mms.py, validation/mms_euler2d: L2 order 1.98-2.02 on quads, distorted quads, triangles, mixed, planar and axisymmetric |
| 2D validation cases (wedge, diamond, cone, cylinder stand-off, BMG nozzle, NACA 0012, Prandtl-Meyer) | done | P1 | post-processing and alpha release: all added; BMG point z = 2.24 in is a documented SHORTFALL (0.80 vs 0.87, mesh-converged; cause not settled: steep gradient, position and tap-size uncertainty); NACA 0012: the three meshes were not refined systematically (only the wall size was halved: 7k / 9k / 13k cells), Cl 0.338 vs 0.352 is a documented SHORTFALL; a proper study needs the speed stage |
| BMG nozzle: tabulated measurements and a position-uncertainty band | later | P2 | the data are digitized from the report's Fig. 4; a z-uncertainty band (slope x dz) would judge the steep throat region fairly |
| Diamond-airfoil residual stall | partial | P2 | post-processing and alpha release: ~4e-3 in a few cells at the lower leading-edge shock foot (limiter limit cycle, found with the per-cell residual field); Cl, Cd steady to 1e-6. Speed stage (implicit) |
| Quick validation set on every push, full set weekly / on tags | done | P1 | post-processing and alpha release: AEROFLOWSIM_VALIDATION_SET=quick, run_all.py --quick, workflows tests.yml / validation.yml |
| Structured O-grid for smooth blunt bodies in the GUI | done | P2 | shapes, grids and mesh import: sphere / cylinder O-grid in `external_2d`; the capsule, blunted cone and hemisphere-cylinder have a base corner, so they need the unstructured mesh (see the C-grid / flat-base gap) |
| Cross-code comparison with SU2 / OpenFOAM | later | P2 | Phase 4 |
| GCI mesh-independence tool | done | P2 | post-processing and alpha release: aeroflowsim/gci.py (Roache / Celik et al. 2008), used by the MMS, nozzle and NACA 0012 studies; a GUI dialog for it is later |

## 8. Intelligence

| Item | Status | Priority | Notes |
|---|---|---|---|
| Smart rules: setup suggestions (mesh size, first layer from Re and y+, CFL) | done | P2 | geometry workspace: sizes and enclosure; 2D Euler solver stage: first layer for y+ = 1 from the flow's Reynolds number (inflation on), CFL / first-order start / quasi-1D start from the flow inputs |
| Smart rules: failure diagnosis with suggested fixes | done | P2 | 2D Euler solver stage: after a diverged run or CFL reductions: lower CFL, first-order start, quasi-1D start, boundary values, throat refinement, where it failed |
| Smart rules: result sanity checks against theory (e.g. Isp vs quasi-1D, Cd vs Newtonian) | partial | P2 | 2D Euler solver stage: total-pressure loss and thrust-two-ways checks; Isp shown next to the ideal quasi-1D Isp |
| AI assistant plugin v1 (opt-in, fills schema inputs only, local-model option) | done | P3 | AI assistant: `aeroflowsim/assistant/`, Setup-step panel, Tools > Assistant settings, `assist` command. Off by default; providers Rules (no AI), Local model (localhost only), Online (own key, own opt-in); every proposal checked against schema.toml; Apply = one undo step; a model's numbers must appear in the user's text. Tests use a fake provider (no network, no model) |
| Assistant tried against a real local model server and a real online service | later | P2 | AI assistant had no model server, no `keyring` package and no key at hand: the Local and Online providers are tested only with a fake server answer (request and answer format, localhost check, https check, strict JSON). Try Ollama once (`--provider local --model NAME`) and one online service before relying on them |
| Assistant: online provider speaks only the common "chat completions" JSON format; no built-in provider address | later | P3 | a native provider for another API format would be a new small class in `assistant/` |
| AI connector: MCP server for Claude and any MCP app (`aeroflowsim mcp`) | done | P2 | AI connector stage: `aeroflowsim/api.py` (25 tools), `connector/` (settings off by default, workspace sandbox, one background run, stdio server), skill + Claude Code plugin + marketplace + Desktop / generic snippets in `integrations/claude/`, Tools > Use with AI assistants. Every template tested through a real MCP client; safety rules tested (sandbox incl. junctions, no overwrite, schema-only inputs, confirmation, honest verdict, provenance, untrusted text) |
| AI connector: boundary-condition tables and unnamed edges | later | P2 | the AI cannot set a `boundaries` input (template defaults are used) and cannot name workspace edges the software does not suggest (e.g. inlet / outlet of a planar duct): the user does it in the GUI. A validated `set_boundaries` tool would close it |
| AI connector: not tried in Claude Desktop / Claude Code by hand; `claude plugin validate` not run | later | P2 | formats written from the official docs (Nov 2026) and tested structurally; the Claude Code CLI was not installed here. Install the plugin once and run `claude plugin validate .` and `./integrations/claude` |
| AI connector: Claude Desktop extension (.mcpb) | later | P3 | not made: the server needs the user's own Python install; the documented config entry is used. An .mcpb bundling Python would make setup one click |
| AI connector: run estimate is a rough upper bound | partial | P3 | max iterations x cells x measured cost per cell-iteration (1D / 2D / 3D, x 2.5 viscous); converged runs stop earlier. A per-template measured cost table would sharpen it |
| AI connector evals: 8 of 25 run (6 / 8 pass), 17 left as a checklist | partial | P2 | docs/ai_evals/: run on Sonnet agents through the command-line bridge (no `claude` CLI or API key here); the other 17 (longer runs, every 2D / 3D template) with `tools/run_ai_evals.py claude` |
| Quasi-1D nozzle at p_back = 2.5 bar (shock in the nozzle) does not converge in the default 200 000 iterations | later | P2 | residual drop 2.9 orders; found by the AI evals; shock position agrees with theory |
| Assistant: explaining results, filling the boundary-condition table, files, mesh and numerics choices | later | P3 | v1 fills schema inputs only (numbers, choices, gas); it does not read results |
| Assistant (rules): shapes must be named in full ("conical nose cone"), no number words ("two"), no radius to diameter, English only | partial | P3 | listed in the user guide; a model provider covers more phrasings (its numbers must still be in the text) |
| Surrogate models + shape optimisation | later | P2 | Phase 5 headline feature |

## 9. Documentation, community, release

| Item | Status | Priority | Notes |
|---|---|---|---|
| Theory manual | partial | P1 | updated every prompt |
| Developer guide (GUI architecture) | done | P1 | `docs/developer_guide.md` |
| User tutorials | done | P1 | post-processing and alpha release adds post-processing a nozzle, NACA 0012 transonic, experimental nozzle; user guide docs/user_guide.md |
| CI on Windows and Ubuntu incl. GUI tests | done | P1 | headless display action |
| 2D alpha release on GitHub | done | P1 | post-processing and alpha release: v0.2.0a1 pre-release on the PRIVATE repository; before the installer is shared with anyone, the repository must be public or the source attached (GPL) |
| Zenodo DOI, JOSS paper | later | P2 | Phase 5 |
| Contributing guide, code of conduct, issue templates, security policy | done | P2 | post-processing and alpha release |
| Repository pre-public check | done | P1 | post-processing and alpha release: no secrets, personal paths or large binaries in history; CAD test files are generated; commit e-mail becomes public |
| Optional web demo | later | P3 | |
| 3D nozzle vs axisymmetric on the default tetrahedral mesh: mass flow +2.8 %, thrust +2.3 % (Isp 0.49 %) | done | P2 | 3D accuracy on tetrahedra: cause 5 cells across the throat (order 2.5 on halving h); default surface_size 0.1: mass flow 1.005, thrust 1.002, Isp 0.997, PASS. Still 'not converged' at 20,000 iterations (monitors settled) |
| Axisymmetric O-grid 640 x 180 with far field 10 D diverged at iteration 225 (sphere Mach 3) | later | P3 | found in the full 3D release shock study; Medium / Fine converge |
| Validation references that are correlations (Billig) vs mesh-converged Euler | partial | P2 | sphere done (shock-stability stage: Billig reported, inviscid theory and exact rows scored; the earlier "+4.4 %" was a ruler error, the true difference is ~+5 %). Cylinder: open, see the row on `euler2d_cylinder_triangles` |
| Mach 3 sphere stand-off on tetrahedra (was: "3D bow-shock instability on fine tetrahedra") | done (cause) | P1 | shock-stability stage, ledger 2-5, theory manual 13m: NOT a flux defect. Cause: ~2 cells in the shock layer (sizes are in reference lengths: "0.02" = 2 mm wall, ~4.5 mm at the shock) + a stand-off ruler that read 2 % high on coarse cells. Cure in the mesh: prism layers that contain the bow shock (0.2264 -> 0.2154 R, entropy +0.75 % -> +0.02 %). Validation rows since 14 Nov 2026: nose pressure and entropy (exact), stand-off vs Van Dyke & Gordon and vs fine-grid 2D, tolerances from the recipe; Billig reported (user decision). `validation/report.md` 14 Nov 2026: PASS (nose pressure 0.595 %, entropy 0.593 %, stand-off 1.137 % / 0.150 %) |
| Fine tetrahedra over a wide stretch of strong shock go unstable (carbuncle: sphere, 1.25 mm over the whole subsonic layer: dp 170 %, bulge on the axis) | open | P2 | shock-stability stage ledger 2: stable in a narrow box and on prism layers. Users get shock-aligned cells instead (prism layers now, structured blocking later); a flux cure on tetrahedra is research (rotated hybrid tried: overshoot / unsteady, removed) |
| Stand-off rulers of the other shock cases never tested on a known shock (2D cylinder on triangles and structured: "converged Euler 0.698", 3D ramp, cone angle) | open | P1 | shock-stability stage: the sphere's 2D ruler read 0.6 % low on the Fine grid and the 3D node ruler 2.2 % high on coarse tetrahedra. Apply the known-shock test of theory manual 13m to each; the cylinder's "+7.6 % from Billig" may move |
| `euler2d_cylinder_triangles` fails vs Billig at 5 % (0.7027 vs 0.6485) | open | P1 | a reference question like the sphere's: needs the known-shock ruler test, an inviscid reference and the user's decision on the Billig row |
| Smart rule: blunt body at supersonic Mach -> suggest prism layers that reach past the estimated bow-shock stand-off | open | P1 | shock-stability stage: plain tetrahedra give ~5 % too large a stand-off; today the user must know this (user guide note added) |
| Prism layers: at most 50 layers and one growth rate; no clustering at a distance from the wall (at the shock) | open | P2 | shock-stability stage: 50 x 0.6 mm fills the whole shock layer with thin cells; a bi-geometric law or structured blocking would put the cells at the shock |
| Prism layers cannot end where a wall meets three flat boundaries at one corner (forebody-only quarter domain) | open | P3 | shock-stability stage: "no direction for the inflation layers to grow" |
| `external_3d`: the outer box is one boundary "farfield"; separate inlet / outlet / side names for users who want explicit conditions | open | P3 | user's request 13 Nov 2026; measured with a script: pressure outlets give the same stand-off (0.2154 R) |
| Least-squares gradients diverge on the thick prism mesh of the sphere (iteration 1,700) | open | P2 | shock-stability stage: Green-Gauss node values (the 3D default) is stable there |
| Structured multi-block (ICEM CFD Hexa level) meshing with a beginner-friendly workflow | open | P1 | asked for by the user 13 Nov 2026: `docs/roadmap/structured_blocking.md` |
| Sphere validation: Van Dyke & Gordon surface pressure and shock shape as further rows | later | P2 | NASA TR R-1 tables (scanned pages); stand-off row uses the table value quoted in the brief (Delta/R_s 0.13505, R_b/R_s 0.634), not re-read from the scan in this stage |
| Prism layers at sharp tips and edges (cone tip): layer tops cross, meshing fails | open | P2 | 3D accuracy on tetrahedra: now a clear error message (`workspace_mesh3d._inflate`); commercial meshers thin or stop the layers at sharp tips automatically |
| Sliver tetrahedra at a cone tip (equivolume skewness 1.0, dihedral 1.1 deg) | open | P2 | 3D accuracy on tetrahedra: did not cause the cone's stall, but a quality problem of its own (tip size field / local optimisation) |
| Convergence status 'residual oscillating locally, quantities of interest steady' | open | P2 | 3D accuracy on tetrahedra: inviscid base / wake regions oscillate while the measured shock is fixed to 14 digits; needed for viscous and hypersonic flows too (monitor-based convergence, as Fluent / STAR-CCM+) |
| run_case silently ignores input names unknown to the template | open | P1 | 3D accuracy on tetrahedra: an experiment used `freeze_limiter_orders` (the input is `freeze_limiter`) without any error. Unknown inputs should be refused with the list of valid names (CLI, scripts, connector) |
| 2D fine triangles (sphere 5 / 2.5 mm) diverge at the switch to second order with the 2D defaults | open | P2 | 3D accuracy on tetrahedra, ledger 1g: first order converges; 3D numerics (node GG, K = 1, update limit) do not diverge but stall in the wake |
| Domain cut through a body (outflow plane at x = 0) loses the far-field size: Gmsh fills it with wall-size cells | open | P3 | 3D accuracy on tetrahedra: forebody-only sphere gave 163k ~3 mm cells instead of a graded mesh |
| Reopened old project keeps an old template default silently (nozzle_3d surface_size 0.2 vs the new 0.1) | open | P2 | 3D accuracy on tetrahedra, Part 4: keeping it is right (reproducibility), but the user should be told 'the default changed'; needs the template defaults stored in project.yaml |
| Run on an older version's result continues it instead of offering a fresh start; a run that used all its iterations stops with 'raise Maximum iterations' | open | P2 | 3D accuracy on tetrahedra, Part 4 (same in 2D). Also cosmetic: a fresh run records continued_from = None or 0 depending on the path |
| Turbulent flat plate (TMR, SA + SST) takes ~6 h in the full validation; finest SA grids stop at 150,000 iterations (residual ~1e-5) | open | P2 | 3D accuracy on tetrahedra, first full run: PASS (0.64 % / 0.99 %, tol 1 %); speed of RANS convergence (implicit turbulence source terms) |
| GitHub releases v0.3.1 and v0.3.2 ('Latest') have no installer assets; only v0.3.0 has AeroFlowSim-0.3.0-setup.exe | open | P2 | found 2026-11-11; users opening 'Latest' find no download |
| Plume region of a half nozzle (y >= 0 only) | later | P3 | Revolve sectors start at +y; quarter and full nozzles work |
| Sphere Mach 3 run: residual "not converged" at 20,000 iterations (wake stalls it; forebody settled to round-off) and 153 positivity fallbacks per iteration on the prism mesh | open | P2 | shock-stability stage ledger 5: where the fallbacks occur was not looked at |
| Sphere: nose entropy rises with refinement (1.0016 -> 1.0059 on the three prism meshes) | open | P2 | shock-stability stage ledger 4: inside its tolerance, not understood; check on the blocked O-grid |
| `tests/gui/test_connector_page.py::test_snippets_and_copy` fails when the Windows clipboard cannot be opened (unattended session) | open | P3 | shock-stability stage: the test should skip, or use a fake clipboard |
| Opening a 3D result builds a full solver object to get the boundary values for node colouring (`post.Solution._solver`) | open | P2 | 3D Results workspace stage, measured on a 239,000-cell wing: 3 s and about 1.6 GB before the first picture (about 13 s and 6 GB expected for a million cells). Boundary values need only the boundary conditions, not the whole solver: compute the ghost states without building it |
| 3D Results measured on 239,000 cells only | open | P2 | 3D Results workspace stage: the stage file asked for the 1M-cell ONERA M6 result; it is not stored on this machine (validation keeps numbers, not fields) and was not re-run (hours). Measured instead: first scene 4 s, a plane 0.1 s, an iso-surface 0.7 s, 20 streamlines 0.8 s, an animation frame 0.02 s. Repeat on a mesh of a million cells or more |
| Animation of very large 3D meshes keeps fewer frames (400 MB limit: 100 frames up to 200,000 cells, 20 at a million) | partial | P3 | 3D Results workspace stage: a frame is the whole field (20 bytes per cell), so a surface made after the run plays back too. Recording on the user's surfaces only (as Fluent's solution animation) would keep 100 frames on any mesh but could not show a surface made later: user's decision if wanted |
| `post.fields.field_choices_3d` is no longer used (it served the old 3D panel) | open | P3 | the panel file `gui/results3d.py` was deleted on 15 Nov 2026 with the user's yes; this small function was left in place (not asked about) |
| 3D clip shows the cut as a smooth lid; no "whole cells" (crinkle) clip in the Results step | later | P3 | the Mesh step's volume cut shows whole cells |
| 3D contour-line labels are placed on the last drawn surface only; the 3D hover value appears after the mouse rests 150 ms | later | P3 | 3D Results workspace stage |
| Command-line animation export of a 3D run draws one plane (through the middle of the walls) | later | P3 | the GUI saves the live 3D view; a scriptable 3D picture without VTK would need an own renderer |
| 2D-only mesh-quality fields (aspect ratio, non-orthogonality, volume ratio) are not offered as fields of a 3D result | later | P3 | 3D has cell size, minimum angle, skewness; the 3D measures of the Mesh step (equivolume skewness, dihedral angle) are not Results fields yet |
| The bottom colour bar of a 3D view lies over a surface that fills the view (labels hard to read on a coloured plane) | open | P3 | 3D Results workspace stage, seen in the screenshots: choose Colour bar = Right; a 3D default with its own margin would be better |
| One GUI test errored once in the set-up of a long test session (`test_euler_gui.py`: a Qt header call landed on a `QOffscreenSurface`); passes when run again | open | P3 | 3D Results workspace stage: not reproduced, cause not found |
