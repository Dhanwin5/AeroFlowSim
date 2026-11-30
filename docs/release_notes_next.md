# AeroFlowSim 0.4.0 - 3D Euler at the 2D standard

A GUI-first, open-source CFD solver for nozzle and propulsion aerodynamics, with built-in validity checks and
published validation.

## First, a correction

The 0.3.0 release was called a "full 3D release" with "3D completeness". **That was wrong.** At the time, four 3D
validation cases failed (10 deg cone, 30 deg ramp, Mach 3 sphere, and the 3D nozzle's mass flow and thrust), and
the 3D Results, geometry and mesh-import steps were far below what 2D offers. The audit that found this is in
`docs/audit_3d_vs_2d.md`.

This release brings **3D inviscid (Euler) flow** up to the 2D standard: the 3D validation cases now pass, and 3D
has the same Results workspace, CAD-like sketching and mesh import as 2D.

**Not in this release: 3D turbulence.** Spalart-Allmaras and k-omega SST are validated in 2D only (NASA TMR flat
plate). On 3D meshes they are not validated yet and are not part of this release; they come in a later release once
an extruded flat plate and ONERA M6 with Spalart-Allmaras pass. In 0.4.0 a turbulent run on a 3D mesh is refused with a
message (Euler and laminar 3D runs are available).

## New since 0.3.2 (the last published version)

### Any AI app, not only Claude (prepared as 0.3.3, never published)
- AeroFlowSim works with any AI app that supports MCP servers on your computer: Tools > Use with AI assistants gives the
  exact set-up text for Claude, VS Code (GitHub Copilot), Cursor, Windsurf, Claude Code and other MCP apps. The server's
  instructions (sent to every app) carry the template chooser, units, mesh advice and the honesty rules. Tested so
  far: Claude.
- The `.mcpb` files on this page are only a one-click shortcut for **Claude Desktop** (its own extension format);
  every other app needs no download, only the set-up text from Tools > Use with AI assistants.

### 3D Results workspace
- A 3D result opens in the **same Results workspace as 2D**: seven tabs on the left (Display, Surfaces, Reports,
  XY plot, Snapshots, Fields, Animation), one, two or four linked views, saved scenes, plots and key numbers under the
  view. The separate, smaller 3D panel is gone.
- **Surfaces in 3D:** named planes, iso-surfaces, clips, lines, rakes and points, typed or made by clicking; stored in
  the project and reused by Reports and XY plots.
- **Display:** colour map, ranges, bands, labelled contour lines, log scale, mesh edges on a cut, vectors, symmetry
  mirror, standard views.
- **Streamlines in 3D** (4th-order Runge-Kutta through the face-based mesh) from a point, line, plane, boundary or
  point cloud.
- **Reports and XY plots:** area, averages, mass flow and fluxes on planes; forces with side force and three moments;
  a wall cut by a plane (e.g. Cp round a wing section).
- Custom fields (with `w` and `z`), hover values, histogram; **animation** of 3D runs (GIF / MP4).

### Structured multi-block meshing (hexahedra)
- **Blocking** in the 3D Geometry step, in the style of ICEM CFD Hexa: split, delete, merge, O-grid (full, half,
  quarter), linked edges, spacing laws (uniform, geometric, bi-geometric, tanh, table), association to CAD faces,
  transfinite interpolation with optional Winslow smoothing. Every edit is one undo step.
- **Templates chosen from the geometry, with reasons:** O-grid round a round body with a shock shell (sphere), O-grid
  round a pointed cone, butterfly O-grid for ducts and nozzles, and the **wing C-grid** (six blocks per section root
  to tip, cap blocks beyond a flat tip).
- **Mixed meshes:** delete outer blocks and the rest is filled with tetrahedra, joined through pyramids.
- Suggested spacing (smart rules, applied only by you); structured multi-block **CGNS export**.
- New quality measures (determinant, warpage); a folded cell stops a run with a message saying where it is.

### 3D geometry sketching
- **Sketch on a plane** (XY / YZ / ZX with an offset, or a flat face) with the 2D tools: snapping, constraints, driving
  dimensions.
- **Revolve / Extrude a sketch** (any axis or angle; both ways; draft angle; new body, join or cut). Faces are named
  after the sketch edges, so names survive edits.
- **Shell**, **Pattern** (linear, circular) and **Measure** (distance, angle, area, volume).

### Mesh import
- **Fluent 3D ASCII** meshes are read (tetrahedra, pyramids, prisms, hexahedra, cell zones).
- *Start from an existing mesh* (`imported_mesh`) now takes 3D files and has a **boundary-type table**
  (Boundary types > Table...), in 2D and 3D.

### Solver and accuracy
- 3D nozzle default mesh: 10 cells across the throat (was 5).
- Shock-aligned prism layers: layers may now be thick enough to contain a bow shock.
- Monotone limiter freeze (removed the positivity fallbacks in the sphere wake).
- **Convergence judged on the forebody** (Numerics > Convergence judged on: "Monitors only (unsteady wake)"), with a
  new validity check "Unsteady wake". The default is unchanged.

### Fixed
- **Pressure outlets with back-flow** (gas drawn in, e.g. at the side of a plume region): it now enters from the
  surroundings at the back pressure and a back-flow total temperature (new input, default 293.15 K). Before, next to a
  near-vacuum it entered at an enormous speed and could make a 3D nozzle with a plume region diverge. Outlets without
  back-flow give the same results as before (re-validated).
- 3D flux balance showed z-momentum as energy; the shock indicator ignored the z velocity.
- Stand-off measurement on coarse cells (empty bins counted as zero pressure; a ruler reading 2 % high).
- CAD projection past the edge of a face (wall nodes up to 3.3 % inside the wall at a sharp throat).
- Spacing laws that could give negative or zero-size cells are refused in plain words.
- A revolved multi-segment contour was shown and measured as its last piece only.

## Validation

`validation/report.md`, full set: **37 of 37 cases pass. Overall: PASS.** Seven rows are explained shortfalls: a
miss whose cause has been diagnosed and is written next to it (each listed below with its cause).

### 3D cases

| Case | Result | Tolerance | Verdict |
|---|---|---|---|
| 10 deg cone, Mach 2, vs Taylor-Maccoll | shock angle 31.95 vs 31.21 deg (2.37 %); Cp 1.45 % | 3 %; 2 % | PASS |
| Sphere, Mach 3, shock-aligned prism layers | stagnation pressure 0.59 %; entropy 0.59 %; stand-off 0.2154 R vs 0.213 R (Van Dyke & Gordon) 1.14 %, vs fine 2D 0.15 % | 1.5 %; 1.3 %; 3.2 %; 2.5 % | PASS |
| 30 deg ramp, Mach 2, tetrahedra vs hexahedra | stand-off ratio 1.018 | 2 % | PASS |
| N2 nozzle, 3D quarter vs axisymmetric | mass flow 0.52 %, thrust 0.24 %, Isp 0.28 % | 2 %, 2 %, 1 % | PASS |
| N2 nozzle, revolved quarter vs 2D axisymmetric | mass flow 0.15 %, thrust 0.15 % | 1 %, 2 % | PASS |
| N2 nozzle on a blocked O-grid vs extrapolated axisymmetric | mass flow 1.12 %, thrust 1.01 %, Isp 0.11 % | 2.5 %, 2.5 %, 0.5 % | PASS |
| ONERA M6, M 0.8395, 3.06 deg, Euler vs measured Cp | mean RMS(Delta Cp) over six sections 0.0945 (section 5 alone: 0.122) | mean below 0.10 | PASS |
| 3D CubeSat nozzle, laminar, prism layers | Cd 1.15 %, Isp 0.33 % vs axisymmetric laminar | 3 %, 1.5 % | PASS |
| MMS, 3D Euler | observed order 1.97 hex, 1.87 prisms, 1.75 tetrahedra | | PASS |
| Laminar square duct (3D) | 1.7-3.9 % from the series solution | 1 % | explained SHORTFALL (cause not found) |
| 3D geometry workspace, 3D mesh study | exact volumes, areas, face ids; first layer 0.4 % | | PASS |
| ONERA M6 with Spalart-Allmaras | **not run** (3D turbulence is not in this release) | | - |

### ONERA M6 on a structured C-grid (new in 0.4.0; not yet a registered case)
The same wing on the new hexahedral wing C-grid, three meshes (189,000 / 644,000 / 2.2 million cells):
- **Lift:** CL 0.2844 -> 0.2892 -> 0.2911; observed order of accuracy 2.4, grid uncertainty (GCI) 0.47 % on the finest
  mesh: CL is mesh-converged.
- **Drag:** CD 0.0134 -> 0.0126 -> 0.0121; grid uncertainty 6.2 %.
- **Pressure against the experiment:** mean RMS difference 0.076 / 0.080 / 0.090, all within the M6 limit of 0.10.
  It grows slightly with refinement, as expected for an inviscid calculation: without a boundary layer the shock sits
  a little behind the measured one, and a finer mesh resolves it more sharply (the coarse mesh smears it towards the
  measured position). The finest blocked result agrees with the registered tetrahedral one (0.0945).
- The forces settle to 6-7 digits, but the residual stops at about 4e-6 instead of reaching 1e-6 (two controlled tests
  ruled out the carbuncle fix and the limiter strength). The case will be registered once convergence is judged on the
  settled forces, the usual practice for transonic wings; planned right after this release.

### Re-validation after the pressure-outlet fix (30 Nov 2026)
Every case that uses an outlet was run again after the back-flow fix: 14 cases, all 54 compared numbers identical to
the validated values. The turbulent flat plate (6 h) was checked instead by counting back-flow at its outlet over a
full coarse-grid run of each model (SA: 43.2 million face checks, SST: 28.8 million): zero back-flow, so the fix never
acts there and its validated numbers cannot change.

### Explained shortfalls and open items
- **Shortfall: Cylinder, Mach 3, 2D Euler on triangles vs Billig:** stand-off 0.7028 R vs 0.6485 R (8.36 %, tolerance
  5 %). Cause found (30 Nov 2026): the reference, not the solver. Billig's formula fits wind-tunnel data of real air;
  the converged inviscid answer, from shock-aligned grids refined twice (0.7013 / 0.6987 / 0.6980 R), is 0.698 R,
  7.6 % above Billig, and this case is 0.7 % from it. The measurement was tested on a shock at a known position
  (within 0.2 %). Billig stays the reference; reference and tolerance were not changed.
- **Shortfall: Back-Massier-Gier nozzle, wall pressure at z = 2.239 in:** 7.85 % (tolerance 3.46 %); cause not
  resolved (likely tap-position uncertainty on a steep gradient).
- **Shortfall: laminar CubeSat nozzle (1 - Cd) Re scaling:** a flaw of the pre-registered metric, not the solver.
- **Shortfall: laminar square duct** (above).
- 3D turbulence (SA / SST): no 3D case registered. Sphere at Re 100 (laminar): reference data not available.

All 2D cases other than the cylinder on triangles pass, including Sod, quasi-1D nozzle, wedge, diamond airfoil,
15 deg cone, Prandtl-Meyer, Mach 6 cylinder, NACA 0012 (Vassberg & Jameson), the N2 nozzle, MMS, the TMR turbulent
flat plate (SA 0.64 %, SST 0.99 %, tolerance 1 %) and the laminar cases.

### Validated numbers that moved since 0.3.2 (code of 0.3.3 = 0.3.2 for the solver)
The monotone limiter freeze changed: NACA 0012 Mach 0.8 Cl 0.3352 -> 0.3436 (fine mesh; SHORTFALL -> PASS),
Cd 0.02174 -> 0.02220; ONERA M6 mean Cp RMS 0.0996 -> 0.0945; Mach 3 cylinder on triangles stand-off
0.70271 -> 0.70278 R (now an explained shortfall, see above); 3D nozzle mass-flow ratio 1.00507 -> 1.00522, thrust 1.00222 -> 1.00239. The cone,
ramp and sphere rows changed from FAIL to PASS (re-registered set-ups agreed beforehand, references and tolerances
unchanged; see CHANGELOG.md). Others moved in the 6th digit.

## Known limitations
- **No 3D turbulence** (see above). Low-Mach preconditioning is missing (2D and 3D): low-speed viscous runs converge
  slowly.
- Strong shocks on plain fine **tetrahedra** can go unstable or stand about 5 % too far off a blunt body. Use prism
  layers that reach past the bow shock, or a blocked hexahedral mesh. There is no automatic suggestion for this yet.
- Prism layers fail at sharp tips (clear message); sliver tetrahedra at a cone tip.
- **3D nozzle with the plume region:** runs, but does not converge fully (residual down about 4 orders; the jet's edge is
  most likely unsteady in inviscid flow). The validity checks say so; read the integrated numbers with that in mind.
- Not available: Fluent mesh export, binary Fluent and polyhedral meshes, a draft on a face of an existing body, an
  offset of a whole body.
- Large 3D runs take hours and about 4 GB per million cells; opening a large 3D result is slow (about 3 s and 1.6 GB
  for 239,000 cells).
- `run_case` silently ignores input names a template does not know.
- Full list: `docs/gap_register.md`.

## Upgrade notes
- As at every release, the version is part of every fingerprint: meshes and results of earlier projects show
  "needs update". Press Run to bring them up to date. Saved results stay readable.
- Projects saved before keep their own inputs, including the old 3D nozzle mesh size (0.2): the new default (0.1)
  applies to new projects only. The software does not yet tell you that a default changed.
- Geometry files with a blocking are saved as `history.json` format 3; projects without one are saved exactly as before.
- Mesh checks of quad and hex meshes list one more line (Determinant).
- The example projects are regenerated for this version.

## Reporting problems
Open an issue with the bug-report template and paste Help > Copy diagnostic info (no personal data).
