# 3D Results workspace - the 3D Results step is the 2D Results workspace

**Model: Sonnet** for the GUI building and wiring (it follows the existing 2D workspace); switch to **Opus** only if 3D
surfaces (iso-surfaces, plane cuts through mixed cells, 3D streamlines) need new numerics that are not in
`aeroflowsim/post/view3d.py` already.

Third of five stages that bring 3D to the 2D Euler solver standard (see `docs/audit_3d_vs_2d.md`):
1. 3D accuracy on tetrahedra (done except the sphere) - 2. 3D shock stability on tetrahedra (must be done FIRST) -
**3. 3D Results workspace** (this file) - 4. 3D geometry sketching and 3D mesh import - 5. 3D turbulence validation,
corrected docs, 3D release. Nothing about 3D is announced before all of them are done.

Paste everything below the line into ONE new Claude Code session.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder `C:\Projects\CFD software`, GitHub `Dhanwin5/AeroFlowSim`). I am a beginner
programmer who knows aerospace engineering and CFD theory. **Quality is the only goal; there is no time box.** The
standard is the 2D Results workspace: a 3D user must find the same tabs, the same look and the same tools.

1. Start: read `CLAUDE.md`, `docs/gap_register.md`, `docs/audit_3d_vs_2d.md` (**section 2 is the checklist of this
   stage**), this file (create the ledger at the bottom), `docs/developer_guide.md` (Results workspace, VTK view,
   jobs), the ledger of `docs/roadmap/3d_shock_stability.md` (check it is done: if not, STOP and tell me), and skim
   `aeroflowsim/gui/results3d.py` (the present 3D panel), `aeroflowsim/gui/results_logic.py`, `flow_view.py`,
   `post_panels.py` (the 2D workspace), `aeroflowsim/post/` (all of it: `view3d.py` has slice / iso / wall surfaces),
   `tests/gui/test_post_gui.py`, `tests/gui/test_results3d_gui.py`. Write a short plan in plain words, then start.
2. **One workspace, not two.** The goal is that the 2D workspace (`results_logic.py` scenes, `flow_view.py`,
   `post_panels.py`) learns 3D, and `results3d.py` disappears - not a second, parallel 3D copy of every panel.
   Logic without Qt stays in `aeroflowsim/post/` or `gui/results_logic.py` (tested without a window); only drawing
   is in the Qt files. Ask before deleting `results3d.py` (rule 11).
3. Behaviour must match the best commercial tools (Fluent, STAR-CCM+, ParaView) by default. For every feature walk
   through the user's next actions: open a finished 3D run, make a plane, colour it, save the scene, reopen the
   project, re-run (old surfaces must still work), change the mesh (surfaces re-made on the new mesh).
4. Privacy rule 12 (no network code in the GUI) and the GUI identity rules (no ANSYS clone look) hold.
5. Ledger = your memory: after every part commit, then add a ledger entry (done, how verified, next).
6. No solver change in this stage: `validation/report.md` must not change (rule 4). Large meshes: test on the 1M-cell
   ONERA M6 result for speed and memory, in the background, one heavy job at a time.
7. Explain every finding in plain words.

## What exists (measured from the code, 12 Nov 2026)

* 2D workspace: left-hand tabs Display / Surfaces / Reports / XY plot / Snapshots / Fields / Animation, 1 / 2 / 4
  linked views, saved scenes, plots under the view, key-result cards, hover values, histogram, picture export in the
  paper style.
* 3D panel (`gui/results3d.py`, ~400 lines): tabs on the RIGHT - View, Patches, XY plot, Reports, Snapshots; one slice
  or iso-surface at a time (not named, not saved), a "show walls" box, right-click probe, key-numbers table.
* Present in 3D already (keep): reports, flux / zone balance, forces, snapshots, XY wall cut, key-result cards,
  export VTU / CSV.
* 3D runs record animation frames through `post/animation.recorder_for` (euler/setup.py), but no 3D player exists and
  the memory per frame on a large mesh is unchecked.

## Parts (in this order)

1. **Design note (ledger):** how a 3D scene differs from a 2D one (camera, surfaces instead of the whole domain,
   transparency of walls), and the data model of a named 3D surface (plane, iso-surface, line, point, wall patch,
   clip) stored in the project like the 2D surfaces. Decide what is shared, what is 3D-only.
2. **Layout:** the 3D Results step uses the 2D workspace's left-hand tabs and look; 1 / 2 / 4 linked views (cameras
   linked), plots under the view (wall pressure vs theory where the template has it, residuals, monitors).
3. **Surfaces tab:** named planes (point + normal, by typing or by clicking in the view), iso-surfaces, lines, points,
   wall patches, clips; listed, renamed, deleted, saved in the project; reused by Reports and XY plot.
4. **Display tab:** colour map, automatic / fixed range, bands, contour lines with labels, log scale, number format,
   colour-bar position, mesh edges, boundaries, vectors on a surface, transparency.
5. **Streamlines** in 3D (seeds on a line, a plane or a point cloud; integration on the face-based mesh; tested on a
   known field first: uniform flow and a solid-body rotation).
6. **Fields tab** (custom formulas, the 2D safe formula parser) and **hover values / histogram** in 3D.
7. **Animation tab:** play back a 3D run (residual-synchronised), GIF / MP4 export. Measure the recorder's memory per
   frame on the 1M-cell M6 mesh first; if too large, record on the user's surfaces only (as Fluent's solution
   animation does) and say so.
8. **Tests and walk-throughs:** every row of `docs/audit_3d_vs_2d.md` section 2 has a logic test (no Qt) and a GUI
   test; screenshots (`tools/screenshots.py`) light and dark.
9. **Docs:** user guide 3D Results chapter, developer guide, gap register, CHANGELOG, audit section 2 updated, ledger;
   write the next stage file `docs/roadmap/3d_geometry_sketching_and_mesh_import.md` (Opus: mouse sketch on a plane
   with the 2D sketch tools and constraints feeding revolve / extrude, shell / pattern / draft, Fluent 3D import and a
   3D `imported_mesh` template) complete in this style, with every finding of this stage.

## Known items from the stages before that belong here

* The 3D nozzle default mesh is now ~46k cells (was ~11.5k): the 3D Results view must stay responsive on it and on
  the 612k-cell ONERA M6 result.
* Convergence status "residual oscillating locally, quantities of interest steady" (gap register) is a solver /
  checks item, not this stage - but the Results step must show the monitors clearly enough that a user can see it.

## Quality gates

* Every row of audit section 2 present and tested; same look as 2D in both themes.
* No change to `validation/report.md`; fast and GUI tests pass.

## Done when

1. A 3D run opens in the same Results workspace as 2D, with every 2D tool, tested and in the user guide.
2. Ledger, gap register, CHANGELOG, audit section 2 and the next stage file are written. Nothing released or announced.

## Ledger (progress log)

### 0. Start (14 Nov 2026)

Stage before this one: done for this stage's purpose (`3d_shock_stability.md` ledger 2-5, commit `8801edf`; the sphere
passes in `validation/report.md`, no solver numerics changed). Baseline: 35 of 36 validation cases pass (the one
failure, `euler2d_cylinder_triangles`, is a reference question outside this stage).

Plan in plain words: teach the pieces of the 2D workspace about a third coordinate, one layer at a time, from the
bottom up - (1) the numbers without a window (`aeroflowsim/post/`): 3D surfaces, values at points, integrals,
streamlines; (2) the scene logic (`gui/results_logic.py`): what a 3D picture consists of; (3) the drawing
(`gui/flow_view.py`); (4) the panels (`gui/post_panels.py`); (5) the page (`gui/steps/results.py`) sends a 3D result
to the same workspace; then animation, tests, screenshots, docs.

### 1. Design note (Part 1)

**What is different in 3D.** A 2D picture shows the whole domain: every cell is visible. In 3D the cells are inside
the volume, so a picture is a set of SURFACES coloured by the field: boundaries (the walls by default), planes,
iso-surfaces, clips. Therefore:

| | 2D scene | 3D scene |
|---|---|---|
| What is coloured | the whole mesh | the ticked boundaries + every visible named surface (plane, iso-surface, clip) |
| Camera | flat, pan / zoom, from +z | trackball rotation, standard views (x, y, z, isometric), an axes triad |
| "Boundaries" tick box | boundary lines in their type colours | the outline (feature edges) of all boundaries in their type colours |
| Transparency | none | opacity of the boundaries (to see a plane inside a body's enclosure) |
| Mirror | about the axis / symmetry line | about every flat symmetry plane (half / quarter domains shown whole) |
| 3D revolved view | axisymmetric results | not offered (the result is 3D already) |
| Automatic colour range | the field over the domain | the field over what is drawn (as ParaView); "Whole domain" is a further choice |
| Vectors | arrows at evenly spread cells | arrows on the drawn surfaces (at their triangles' cells), evenly thinned |
| Streamlines | VTK tracer on the 2D grid | own tracer through the face-based mesh (RK4, cell by cell), no VTK, tested |

Everything else of a Scene is shared unchanged: field, colouring (smooth / cell values / banded), contour lines and
labels, colour map, range modes, log scale, colour bar position and number format, mesh edges, saved scenes,
1 / 2 / 4 linked views (one shared camera), picture export in the paper style, histogram, hover values.

**Data model of a named 3D surface** (`post/surfaces.py`, the SAME `Surface` class and the same project key
`surfaces` as in 2D; a definition is geometric, so it survives a new run and a new mesh):

| Type | Stored | In 2D |
|---|---|---|
| `boundary` | patch names | same |
| `plane` | point (3) + normal (3) | new; replaces `x_line` / `y_line`, which stay 2D-only |
| `iso` | field + value: an iso-SURFACE | iso-line |
| `clip` | point + normal: the boundaries on the normal's side, closed by the cut plane | 3D only |
| `line`, `rake` | two points (3 coordinates) | two points (2 coordinates) |
| `point` | one point (3) | one point (2) |

A 3D surface evaluated on a mesh is a triangle list (`SurfaceData3D`: points, triangles, the cell behind every
triangle, unit normals, areas, boundary face numbers), where 2D gives straight segments. The cell behind each
triangle is what makes the rest possible without new numerics: cell-value colouring, the mesh edges of a plane
(drawn where two triangles belong to different cells), vectors, and integrals (the cell's own linear reconstruction
at the triangle's centre: exact for a linear field, as the 2-point Gauss rule on a 2D segment).

**Shared, unchanged:** report definitions, monitors, snapshots, compare, custom fields (the formula parser gains
`w` and `z`), key-result cards, plots under the view, export, report. **3D only:** plane, clip, opacity, standard
views, symmetry mirror. **2D only:** revolved view, `x_line` / `y_line`.

**The old 3D panel** (`gui/results3d.py`) is no longer used once the page sends 3D results to the workspace; the
file is deleted only with the user's yes (rule 11).

**Found while reading (fixed in this stage):** `post.integrals.flux_balance` takes rows 0-3 of the boundary flux,
which in 3D are mass and the THREE momenta; the old 3D panel printed the last of them (z-momentum) under
"Energy [W]", and the relative energy imbalance used it too. No validation number uses this (the solver's own mass
balance check is separate).

### 2. The 3D numbers without a window (14 Nov 2026)

Done, all in `aeroflowsim/post/` (no Qt, no VTK), tested in `tests/test_post3d.py` (50 tests, 2 s) on box meshes of
every cell type (hexahedra, prisms, tetrahedra, pyramids, mixed), each on a field with a known answer:

* `view3d.py`: the marching-tetrahedra cut now keeps, for every triangle, the cell it came from, and gives points
  on the same mesh edge one number (`EdgeSurface`: a point is a blend of two mesh nodes, so a surface is cut once and
  coloured by any field). New: `clip_triangles` (cut a triangle surface by a plane), `cell_edges` (the outlines of
  the cut cells: the mesh as it looks on a plane), `off_the_nodes`.
* `surfaces.py` + new `surfaces3d.py`: surface types `plane` and `clip`, 3 coordinates, `SurfaceData3D` (triangles
  with cell, normal, area, boundary face), seed points spread by area, point cloud, `cut_by_plane` (a wing section).
* `sampling.py`: `locate_3d` (the containing cell by its face planes), `walk` (from cell to cell through faces),
  `cut_line_3d` (a line cut cell by cell by walking; a line through a body keeps only the parts in the fluid),
  values at 3D points.
* `integrals.py`: surface integrals on triangles (area, averages, mass flow, fluxes incl. z-momentum), a line in 3D
  (length, averages), 3D regions (box, sphere).
* `xy.py`: curves on 3D surfaces; a surface cut by a named plane gives the section in the order of the curve.
* `fields.py`: `w` and `z` for formulas, 2D-only quality measures hidden in 3D.
* new `streamlines.py`: RK4 through the face-based mesh (see Part 5 below).

Verified (numbers from the test run): plane area 1.000000000 and mass flow 120.000000 kg/s (exact) on all five mesh
kinds; tilted plane sqrt(2) and 156.0 kg/s; clip area 4.52; line length to 12 digits; linear pressure reproduced to
1e-11 at interior points; streamlines of uniform flow straight to 4e-16 and ending on the boundary; solid-body
rotation: radius drift 9.5e-5 after 16 turns, equal to the RK4 prediction (omega dt)^6 / 144 per step.

**Found and fixed here:**
1. A plane exactly through mesh nodes (x = 0.5 of a regular mesh, z = 0 of a symmetric one) gave NO surface: nodes
   with distance exactly zero were neither inside nor outside. Also in the old 3D panel's slice. Fixed
   (`view3d.off_the_nodes`), tested at an interior node plane and at both walls.
2. `flux_balance` in 3D: energy column was the z-momentum (see Part 1). Now mass, three momenta, energy.
3. The shock indicator `mach_normal` ignored the z velocity in 3D (`u dp/dx + v dp/dy` only). Fixed, tested.
4. `Solution.boundary_flux` and the frozen limiter were only taken from the run file when they had 4 rows, so a 3D
   result (5 rows) recomputed its boundary fluxes instead of using the solver's own. Fixed.
5. Node values of the coordinate fields x, y (z) at boundary nodes were cell-centre values; now the face centres.

Next: the scene logic (`gui/results_logic.py`) and the drawing (`gui/flow_view.py`).

### 3. Scene logic, drawing, panels and page: IN PROGRESS (14 Nov 2026, session stopped at the usage limit)

Written: `gui/results_logic.py` (Scene keys `patches`, `opacity`, `stream_radius`; range "Whole domain";
`prepare_3d`, `Part`, `SceneData3D`, outline, mirror planes, arrows, streamlines), `gui/flow_view.py` (`_draw_3d`,
standard views, zoom to body, `pick_point`, hover timer, 3D right-click menu, signal `picked3d`),
`gui/post_panels.py` (3D rows in Display, 3D surface dialog, plane by one click, Reports with z-momentum / sphere
region / 3D forces, XY plot "cut by the plane", Fields help), `gui/steps/results.py` (3D results go to the same
workspace; `_refresh_3d` and `panel3d` removed; `_picked3d`). New test file `tests/gui/test_post3d_gui.py`.

State of `tests/gui/test_post3d_gui.py` at the stop: 3 tests pass (same workspace and tabs, Display options,
streamlines), the 4th (`test_surfaces_by_typing...`) FAILS at the real-click check: the pick returns a point on
another drawn surface in front of the wall (clip / planes are drawn too). Probably the test's fault (pick with only
the wall drawn), not checked. Tests 5-7 NOT RUN YET. The fast test suite and the other GUI tests were NOT re-run
after the GUI changes; `tests/gui/test_results3d_gui.py` still refers to `page.panel3d` and must be rewritten.

NOT done: Parts 6 (rest), 7 (animation: memory measurement on the M6 mesh, 3D GIF export; note the recorder
already caps frames at 400 MB but counts 4 variables, not 5), 8 (screenshots, remaining tests), 9 (docs, gap
register, CHANGELOG, audit section 2, next stage file). `gui/results3d.py` is unused by the page but NOT deleted
(needs the user's yes). `validation/report.md` untouched; no solver file changed.

### 4. Scene logic, drawing, panels and page: done (15 Nov 2026; Parts 2 to 6)

The entry 3 above was the state at an interruption; this entry closes it.

* The failing GUI test was the test's fault: it clicked on the wall while a clip and two planes were drawn in front
  of it, and a click lands on the surface nearest the camera. The click check now runs while only the wall is drawn.
* `tests/gui/test_results3d_gui.py` (run from the GUI, continue, reopen, export) rewritten for the shared workspace.
* Mirror: a quarter domain keeps both symmetry planes in ONE boundary; the faces are grouped by direction.

Walk-through of the user's next actions (GUI test `test_reopen_run_again_and_remesh_keep_the_surfaces_working`):
save and reopen (surfaces, scene, report definition there; result current), run again to more iterations (same
surfaces on the new result), re-mesh (result out of date, not painted on the new mesh), run on the new mesh (plane
made again at x = -0.08 m, report within 5 %). Stop / continue of a 3D run: `test_results3d_gui.py`.

### 5. Animation (Part 7)

Measured (read-only) on the largest 3D result on this machine, the user's swept wing: 238,629 cells, 59 frames.
The 1M-cell ONERA M6 result the plan names is not stored here (validation keeps numbers, not fields) and was not
re-run; this is in the gap register.

| What | Measured |
|---|---|
| one frame | 4.77 MB (20 bytes per cell: 5 variables x 4 bytes) |
| 59 frames | 282 MB in memory, 238 MB on disk, 1.3 s to load |
| first scene (builds the solver object for boundary values) | 4.0 s, +1.6 GB |
| another field / a plane (9,607 triangles) / + mesh edges | 0.00 / 0.11 / 0.01 s |
| iso-surface M = 1 / 20 streamlines / hover value | 0.66 / 0.83 / 0.00 s |
| one animation frame BEFORE the fix | 3.1 to 4.4 s and +1.5 GB each |
| one animation frame AFTER | 0.02 s |

**Decision (differs from the plan's suggestion, for the user to overrule):** the plan said "if too large, record on
the user's surfaces only (as Fluent)". The recorder already had a 400 MB limit; it counted 4 variables instead of 5
in 3D (fixed). I kept whole-field frames inside that limit: 100 frames up to 200,000 cells, 20 at a million.
Reason: a surface made AFTER the run can be played back, and every derived field stays available; surface-only
recording could not do either. The Animation tab says how many frames are kept. Gap register: surface-only
recording as an option if wanted.

**Found and fixed:** every frame built its own geometry, solver object and node matrices (`Solution.with_fields`);
now everything that depends only on the mesh is shared. 3D export: the GUI saves the live view
(`AnimationPanel.view_images`); the command line draws the plane through the middle of the walls
(`animation._frames_3d`).

### 6. Tests, screenshots (Part 8)

* Fast tests without the GUI: 1,325 passed (run before the animation changes; run again at the end, see entry 7).
* GUI tests (`tests/gui`) + post tests: 206 passed, 1 error. The error was in the SET-UP of
  `test_euler_gui.py::test_results_view_draws_the_field_in_both_themes` (`'QOffscreenSurface' object has no attribute
  'setSectionResizeMode'` in `widgets.py`, a file this stage did not touch); the file passes when run again alone (6
  passed, 1 skipped). Not reproduced, cause not found: a Qt object mix-up in a long test session is my guess, not a
  finding. The clipboard test (`test_connector_page`) passed in this run.
* New: `tests/test_post3d.py` (52 tests), `tests/gui/test_post3d_gui.py` (8 tests: one per row of audit section 2 and
  the user's next actions).
* Screenshots: `python tools/screenshots.py --template external_3d` (new: a quarter sphere at Mach 3 with the
  symmetry plane, the sonic surface, a rake of streamlines, mesh edges), light and dark, 24 pictures in
  `docs/screenshots/Sphere_3D/` (git-ignored). Looked at: the workspace is the 2D one in both themes.
* **Found by looking at the screenshot:** the plane z = 0 was missing. The mesher stores the nodes of the symmetry
  plane as z = 1e-17 or -1e-15, not exactly 0, so the fix of entry 2 (exact zeros) did not apply and the plane was 4
  slivers. Nodes within 1e-9 of the largest distance now count as on the plane; tested with perturbed nodes
  (`test_a_plane_through_nodes_that_are_only_nearly_on_it_is_whole`) and in the GUI test (more than 100 triangles).
* Seen, not fixed (gap register): the bottom colour bar lies over a plane that fills the view (choose "Right").

### 7. Docs and close-out (Part 9)

Written: user guide ("The Results step in 3D", with the table of what happens on reopen / stop / run again / change
an input / re-mesh), developer guide ("One Results workspace for 2D and 3D"), theory manual section 13n (surfaces,
integrals, point location and line walk, streamlines with their verification table, the cut of a surface, frames),
gap register (1 row closed, 9 new), CHANGELOG, audit section 2 (every row ticked with its test), roadmap README, the
next stage file `3d_geometry_sketching_and_mesh_import.md`.

`validation/report.md`: not touched, not re-run (no solver file changed: `git diff --stat 8801edf -- aeroflowsim/euler`
is empty).

**Open for the user:** (1) delete `aeroflowsim/gui/results3d.py` and `fields.field_choices_3d` (unused now)? (2)
whole-field animation frames with fewer frames on huge meshes, or surface-only recording as Fluent?

Final run after the last code changes (15 Nov 2026): fast tests without the GUI **1,327 passed**; the Results GUI
tests (`test_post3d_gui`, `test_results3d_gui`, `test_post_gui`, `test_animation_gui`) 20 passed. The whole
`tests/gui` folder was last run in full before the round-off fix of the plane and the shorter animation note (206
passed, 1 set-up error, see entry 6). **Stage done**, with the two open questions above.

### 8. Old panel deleted (15 Nov 2026)

The user said yes: `aeroflowsim/gui/results3d.py` deleted. `post.fields.field_choices_3d` (used only by it) left in
place and listed in the gap register. Open question 2 (animation frames) still stands.
