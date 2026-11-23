# Structured blocking - multi-block hexahedral meshes (ICEM CFD Hexa level) with a beginner-friendly workflow

**Model: Opus** (a new mesher with many design decisions: block topology, association, edge laws, a 3D editor for it,
quality tools, mixed meshes; the GUI parts can be built by Sonnet once the model and its tests exist).

Asked for by the user on 13 Nov 2026 while the Mach 3 sphere was being diagnosed: "people testing 3D will need
sophisticated mesh"; "the full functionality of ICEM with a more user-friendly interface, as ICEM is not for beginners".
The user is fine with large stages as long as the result is right ("let it take more time"). Where it sits in the
roadmap is the user's decision; suggested: after the 3D Results workspace, before the 3D release.

Paste everything below the line into ONE new Claude Code session. It is a large stage: if the session cannot finish all
parts, it stops after a complete part (model + tests + GUI + docs of that part) and writes the ledger; it never leaves
a half-built part.

---

## Before you start Session B (written 16 Nov 2026, read this first)

**Session A is done** (parts 1-5, commits 613215f ... bc39d6e; ledger entries 0-9 below). `aeroflowsim/blocking/`
(model, spacing, shapes, association, mesher, operations, templates), determinant / warpage checks,
`tests/test_blocking.py` (37 tests), theory manual 13o, `tools/blocked_sphere_study.py`. Fast tests pass; GUI tests pass.

**Session B = parts 6-9: GUI, mixed meshes, validation, docs.** Which model for what:
* **Opus:** part 8 validation (the blocked sphere does not converge on medium / fine meshes: 200-470 positivity
  fallbacks per iteration behind the shoulder, x 0.66-0.95 R; find out why with one change at a time before registering
  anything); part 7 mixed meshes (prisms / pyramids where blocks meet unstructured zones); new 3D templates (cone, wing
  C-grid, nozzle butterfly).
* **Sonnet:** part 6 GUI building once the design below is fixed, part 9 docs and tutorials.

**What Session A left for Session B (from the ledger):**
1. **Tie split faces.** Splitting an O-grid ring leaves the new interior faces flat; they sagged 0.3 R on the sphere and
   made every first flow result wrong (ledger 8). The GUI must offer "tie the new faces to a sphere / cylinder / offset
   of the body" on split and show sagging faces (largest distance of a face's middle from its surface) before meshing.
   Consider a check in `mesh_blocking` that warns about them for script users too.
2. Show associations in colour and let the user change them (automatic association can pick the wrong surface when two
   are about equally near).
3. Mesher in the helper process (`tasks.py`, Stop / Cancel); only the affected blocks re-meshed after an edit (today
   everything is rebuilt: 472k cells in about a minute).
4. CGNS structured multi-block export; smart-rule spacing suggestions (first cell from y+, cells at the shock).
5. Done 16 Nov 2026 (user's yes): `external_2d` makes its structured grids through `templates.structured_mesh_from_blocks`
   (same nodes to 1.7e-14 m on 24 grids, numbered differently); `field_choices_3d` deleted.
7. Blocked sphere numbers to beat (13o.7): stand-off 0.2164 R on 472k cells, extrapolated 0.213-0.214 R; nose p 0.991
   of pitot; nose entropy 1.007 and falling with refinement. The stand-off ruler reads within 1.1 % on these meshes.

## Before Session A (written 15 Nov 2026; kept for the record)

**State of the repository.** `validation/report.md` (full set, 14 Nov): 35 of 36 cases pass; the only FAIL is
`euler2d_cylinder_triangles` (Billig row; a reference question, not this stage). Stages done since this file was
written: 3D shock stability (sphere PASS on shock-aligned prism layers, `8801edf`) and the 3D Results workspace
(`3b86615`, `e0ac2fd`): a 3D result opens in the shared Results workspace; planes, iso-surfaces, clips, streamlines and
point location already work on hexahedra (cells split into tetrahedra by marching tetrahedra), so blocked meshes are
viewable from day one. `3d_geometry_sketching_and_mesh_import.md` is the other open stage; it does not depend on this
one and this one does not depend on it (the user chooses the order).

**Run it in two sessions** (it is the largest stage so far; each session ends after complete parts, with the ledger):
* **Session A - the mesher without a GUI:** parts 1-5 (model, association, spacing, mesher, quality) plus their
  theory-manual sections. Done when: the sphere, cylinder, cone, NACA-section and STEP tests of parts 2-4 pass, the 2D
  C/O-grid regression is identical to 1e-12, and a blocked sphere O-grid made from a script runs in the 3D solver
  (stand-off read with the calibrated ruler; not yet registered).
* **Session B - the GUI and the proof:** parts 6-9 (GUI, mixed meshes, validation, docs). Starts by reading Session A's
  ledger.

**What already exists for quads and hexahedra (reuse, do not rebuild):**
* 2D: structured C/O-grids of quads (`structured_mesh.py`, exact first layer, wake cut), the structured nozzle mesh
  (`nozzle_mesh.py`), Gmsh quad-dominant meshes (cell type "Quad-dominant (recombined)"). Part 1 turns the C/O-grids into
  templates of the blocking model with identical nodes; `nozzle_mesh.py` may stay as it is (say so in the ledger).
* 3D: the solver runs hexahedra (ramp validation) and mixed cells; `simple_meshes.box_mesh_3d` makes hexahedral boxes
  (use as the exact unit-cube test); mesh import reads hexahedra from Gmsh / SU2; export writes them (CGNS unstructured
  sections today: part 9's "CGNS structured multi-block" is NEW work).
* Quality: `mesh_quality.py` (aspect ratio, non-orthogonality, volume ratio, size) on every cell type; part 5 adds the
  determinant / angle / warpage measures next to them.

**Gap-register items this stage should close or re-check (with the rows' current text):**
* Smart rule "blunt body at supersonic Mach -> shock-aligned cells" (open, P1): the blunt-body template with the bow
  shock inside the O-grid is the blocking answer; keep the prism-layer suggestion for tetrahedral users too.
* Prism layers: 50 layers / one growth rate / no clustering at the shock (P2); layers cannot end at a three-boundary
  corner (P3); layers fail at sharp tips and slivers at a cone tip (P2): blocked cone and forebody templates avoid all
  three; say in the gap register which ones are closed for blocked meshes only.
* Sphere: nose entropy rises with refinement on prism meshes (1.0016 -> 1.0059, not understood) and 153 positivity
  fallbacks per iteration (location never looked at): measure both on the blocked O-grid (known-field tests first).
* Least-squares gradients diverged on the thick prism mesh: check least squares and Green-Gauss on the blocked meshes.

**Small housekeeping to do first (one commit):** add `post/surfaces3d.py` and `post/streamlines.py` (3D Results stage)
and the new `aeroflowsim/blocking/` package to the layout in `CLAUDE.md`; `post/fields.field_choices_3d` is dead code
(ask the user before deleting it).

**Practical:** one heavy job at a time; another program (PostEngine, ~12 GB) has held memory before - check free memory
before a large run. The 3D workspace works in mm. Run_case ignores unknown input names: check names against
`schema.toml`.

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder `C:\Projects\CFD software`, GitHub `Dhanwin5/AeroFlowSim`). I am a beginner
programmer who knows aerospace engineering and CFD theory. **Quality is the only goal; there is no time box.** The
standard is ICEM CFD Hexa for what can be meshed, and the 2D geometry workspace of this software for how it feels to
use: every action one undoable command, plain-word messages, suggestions with reasons, own look (not an ANSYS clone).

1. Start: read `CLAUDE.md`, `docs/gap_register.md`, this file (create the ledger at the bottom),
   `docs/theory_manual.md` sections 7 (mesh), 8, 13e-13g (3D geometry, prism layers, 3D quality), **13m** (why this
   stage exists), 14 (structured C/O-grids in 2D), and `aeroflowsim/mesh.py`, `structured_mesh.py`,
   `workspace_mesh3d.py`, `prism_layers.py`, `geometry_model/document.py`, `operations3d.py`, `kernel3d.py`,
   `gui/geometry3d_view.py`, `gui/steps/geometry3d.py`, `gui/steps/mesh.py`, `mesh_quality.py`. Write a short plan in
   plain words, then start.
2. Process rules: every new measurement is tested on a known field; "done" for a validation case means
   `validation/report.md` says PASS after a run you read; ask before changing any reference, tolerance or set-up;
   ledger entry + commit after every part; one heavy job at a time (32 GB).
3. Solver code must not depend on the GUI. The blocking model, its mesher and its quality measures are plain Python /
   NumPy in `aeroflowsim/blocking/` (no Qt, no VTK); only `aeroflowsim/gui/` draws. OpenCASCADE stays in `kernel.py` /
   `kernel3d.py`.
4. One mesh format: the result is the face-based `Mesh` of `aeroflowsim/mesh.py` (hexahedra, optionally with prisms /
   tetrahedra in other zones). The solver is face-based and already runs hexahedra (ramp validation) and mixed cells.

## What ICEM Hexa does (the functionality to match)

1. **Blocking, top down.** One block around the geometry; split it with planes (through a point, by ratio, at a
   prescribed vertex); delete blocks inside solid bodies; merge vertices to collapse a block edge (wedge / degenerate
   blocks). The blocks are a topology separate from the CAD.
2. **Association.** Vertices to CAD points, edges to curves, faces to surfaces; the block edges are projected onto the
   geometry so the mesh follows the real shape. Unassociated edges stay straight (or follow a spline through added
   edge points).
3. **O-grid.** A selected set of blocks is wrapped by a ring of blocks (with an offset factor); with selected faces the
   O-grid passes through them (C-grid, half O-grid, quarter O-grid). This is what gives good cells around round bodies,
   inside pipes, and at a blunt nose.
4. **Edge parameters.** Node count and a spacing law per edge (uniform, geometric from one or both ends, hyperbolic
   tangent, bi-geometric, with first spacing and ratio); parallel edges linked ("copy to parallel"); matching of the
   spacing across block faces.
5. **Pre-mesh and quality.** Transfinite interpolation of every block from its projected edges and faces, then
   smoothing; quality histograms (determinant 3x3x3, minimum angle, warpage, aspect ratio, volume change); the worst
   cells shown in the view; vertices moved (along their association) to repair.
6. **Output.** Multi-block structured or unstructured hexahedra, boundary names from the associated surfaces.
ICEM's other meshers (octree tetrahedra, prism layers, hexa-dominant, Cartesian) are covered here by the existing Gmsh
tetrahedra + prism layers; a blocking zone and a tetrahedral zone may meet at a conformal or a zone interface
(`Mesh.cell_zones`, interface fluxes: Full 3D release, zones part 1).

## Where beginners struggle in ICEM, and what to do instead (design decisions)

| ICEM | Here |
|---|---|
| The block layout must be planned in the head before starting | **Blocking templates with reasons** (smart rules): blunt body in a free stream (O-grid around the body + wake block; the bow shock inside the O-grid layers), slender body / cone, wing section extruded (C-grid), nozzle / duct (butterfly O-grid in the cross-section), pipe. The user picks one, sees the blocks, edits. Free blocking stays available. |
| Association is manual, edge by edge, and easy to get wrong | **Automatic association** (nearest CAD entity by topology and distance) shown in colour: green = tied to a surface / curve / point, grey = free; one click to change. A check lists every boundary face that is not associated and what that will do. |
| O-grid options are a dialog of cryptic toggles | **One action "Wrap with an O-grid"** on selected blocks, with a live preview and the offset as a draggable handle; faces picked in the view become "passes through". |
| Edge parameters edge by edge | **Suggested spacings** from the smart rules (first height from y+ or from the estimated shock stand-off, growth, cells per curvature), applied only by the user; linked parallel edges by default; a counter of the cell number while editing. |
| Errors without advice (negative determinants) | **Messages in plain words with a fix**: which block, which vertex, what to move; the worst cells highlighted; "Repair" suggestions that the user accepts or not. |
| No undo for many operations | Every blocking edit is **one undoable command** in the geometry history (`geometry/history.json`, format bump), replayed like every other operation; block, edge and vertex ids are stable across edits (lineage, as edges and faces are today). |

## Parts (each part: model + tests + GUI + docs; in this order)

1. **Blocking model** (`aeroflowsim/blocking/model.py`): vertices, edges, faces, blocks with stable ids; operations
   split, delete, merge vertices, O-grid (full / through faces); history operations in `operations3d.py`; replay tests
   (ids stable, undo / redo exact). 2D first inside the same model (a block is a quad) so the 2D C/O-grids of
   `structured_mesh.py` become two templates of it, with identical meshes (regression: same nodes to 1e-12).
2. **Association and projection** (`blocking/association.py`, OCC calls only through `kernel3d.py`): automatic, shown,
   editable; projection of edge nodes onto curves and of face nodes onto surfaces; tests on a sphere, a cylinder, a
   cone, a NACA section and a STEP body (maximum distance of boundary nodes from the CAD < 1e-9 x size).
3. **Edge laws and linking** (`blocking/spacing.py`): uniform, geometric (one / both ends), tanh, bi-geometric; exact
   first spacing (test); linked parallel edges; node counts consistent around every block (checked, with a message).
4. **Block mesher** (`blocking/mesher.py`): transfinite interpolation in 2D and 3D, elliptic smoothing as an option;
   output `Mesh` with hexahedra, patches from the association, zones per block group; degenerate (wedge) blocks give
   prisms. Tests: unit cube (exact), cylinder O-grid (positive determinants, volume to 1e-10 of the CAD volume as the
   mesh is refined), sphere in a box.
5. **Quality** (`mesh_quality.py`): determinant (3x3x3), minimum angle, warpage, volume change, added to the existing
   measures; histograms and "show the worst cells" in the Mesh step; error-level check for a negative determinant.
6. **GUI** (`gui/blocking_logic.py` without Qt, drawing in `gui/steps/geometry3d.py` / `geometry3d_view.py`): blocks as
   a wireframe over the geometry, pick vertex / edge / face / block, the actions above, the templates, live cell
   count, association colours. pytest-qt walk-throughs: sphere O-grid from the template to a mesh in under ten clicks;
   undo of every action; reopen a project and continue.
7. **Mixed meshes:** a blocking zone next to a Gmsh tetrahedral zone (conformal where the face meshes agree: quads
   split into two triangles through a pyramid layer, or a zone interface); solver run across the interface (zone
   balance test).
8. **Validation targets** (pre-register tolerances with the recipe of theory manual 13m: reference uncertainty + GCI of
   a three-mesh study, fixed before the runs):
   * **Mach 3 sphere on a blocked O-grid** (the motivating case). Today (prism layers, 231k cells): stand-off 0.2154 R,
     nose pressure 0.994 of pitot, entropy +0.6 %; the three-mesh study gave an observed order of only 0.54 for the
     stand-off, so its numerical uncertainty is 2.2 %. Target: a hexahedral O-grid whose three-mesh study is in the
     asymptotic range (observed order near 1 for the stand-off, GCI below 0.5 %), so the stand-off row against Van Dyke
     & Gordon (0.2130 R, 1 %) can be tightened by the same recipe. Use the known-shock test of the stand-off ruler on
     every mesh. Also read Van Dyke & Gordon's table of surface pressure and shock shape (NASA TR R-1; the scan is on
     NTRS, pages are images) and add them as rows.
   * ONERA M6 on a blocked C-O grid vs the tetrahedral result (Cp RMS 0.0996 today, limit 0.10).
   * The 3D nozzle with a butterfly O-grid vs the axisymmetric nozzle (mass flow, thrust).
9. **Docs:** theory manual section (transfinite interpolation, projection, spacing laws, quality measures, with
   references: Thompson, Soni & Weatherill, Handbook of Grid Generation; Gordon & Hall 1973), user guide chapter with
   pictures, one tutorial (sphere O-grid), developer guide, gap register, CHANGELOG, parity notes vs ICEM (what is
   there, what is not).

## User actions to walk through for every feature

Stop a mesh job and start it again; change a spacing and re-mesh (only the affected blocks recomputed, status chips
correct); change the geometry upstream (association re-run, blocking kept, "needs update" shown); undo / redo across a
save; reopen the project; export the mesh (CGNS structured multi-block as well as unstructured); a project made before
this stage opens unchanged.

## Findings of the shock-stability stage that belong here

* A blunt body's bow shock must sit in shock-aligned cells; on plain tetrahedra the stand-off is ~5 % too large and the
  shock layer carries +0.75 % false entropy (aligned cells: +0.02 %). Fine tetrahedra over a wide shock go unstable.
* Prism layers thick enough to contain the shock work today (`_drop_buried` in `workspace_mesh3d.py`), but the template
  allows at most 50 layers and uniform growth only; a blocked O-grid can cluster cells AT the shock (bi-geometric law)
  instead of filling the whole layer with thin cells.
* Prism layers cannot end where a wall meets three flat boundaries at one corner (forebody-only domain): "no direction
  for the inflation layers". A blocked forebody would not have this limit.
* The outer box of `external_3d` is one boundary ("farfield"); separate inlet / outlet / side names are wanted for
  users who prefer explicit conditions (measured: the same stand-off, 0.2154 R, with pressure outlets).
* Least-squares gradients diverged on the thick prism mesh (iteration 1,700); Green-Gauss node values is the stable
  3D default. Check both on hexahedra.
* 2D structured grids finer than Fine diverge with the 2D default numerics but run with the 3D numerics (node
  Green-Gauss, K = 1, update limit 0.2); they stop at the iteration limit although the forebody is settled to
  round-off (the wake stalls the residual).

## Quality gates

* Every operation undoable, ids stable; 2D C/O-grid regression identical; no negative determinant can reach the solver.
* The three validation targets PASS in `validation/report.md` (read by you); no case goes from PASS to FAIL.
* Full fast and GUI tests pass; the GUI makes no network connection (privacy test).

## Done when

1. A beginner can mesh a sphere, a wing section and a nozzle with blocks from a template and get a mesh that passes
   the quality checks, without reading a manual.
2. An ICEM user finds split, delete, merge, O-grid (all variants), association, edge laws with linking, pre-mesh
   quality and smoothing.
3. Ledger, theory manual, user guide, tutorial, gap register, CHANGELOG written. Nothing released or announced.

## Ledger (progress log)

### Session A (started 15 Nov 2026): the mesher without a GUI, parts 1-5

* **0. Housekeeping.** CLAUDE.md layout: `post/surfaces3d.py`, `post/streamlines.py` and the new `aeroflowsim/blocking/`
  package added. `post/fields.field_choices_3d` left in place (the user has not been asked yet).
* **1-5. The mesher without a GUI** (commit 613215f, 15 Nov 2026; `tests/test_blocking.py`, 37 tests pass).
  * **Model** (`blocking/model.py`): vertices, blocks (VTK corner order), edges and sides derived from vertex ids;
    split, delete, merge (wedge / triangle blocks), O-grid with `through` faces (full / half / quarter), edge classes
    (linked parallel edges: one cell count per class, laws copied to the class by default). Ids: `<operation>.v<n>`,
    `<operation>.b<n>`; tested: changing or inserting an earlier step renames nothing.
  * **History** (`blocking/operations.py`): plain-dict operations replayed to a Blocking; stored in
    `geometry/history.json` under `"blocking"` with `"format": 3` ONLY when a blocking exists (old files identical).
    DECISION: the blocking operations are NOT in `operations3d.py` as the stage file said, because they never touch
    OpenCASCADE; they live in `blocking/operations.py` and the document holds them as `GeometryDocument.blocking`.
  * **Association** (`blocking/association.py`, `shapes.py`): SIDES are tied to surfaces; edges and vertices follow
    from their sides (one surface: projected; two or three: alternating projections onto the intersection). So no
    edge-by-edge work. Automatic association picks the surface nearest to the side's CORNERS (the first rule, nearest
    to probe points in the face, tied a far-field box face to the body). CAD faces: `kernel3d.CadGeometry` +
    `document.open_cad` (same three methods as `shapes.Geometry`). Measured: boundary nodes on a sphere 5e-16 m,
    on an OCC sphere and an imported STEP cylinder < 1e-9 x size.
  * **Spacing** (`blocking/spacing.py`): uniform, geometric (h1 / ratio / h1 + h2), bi-geometric (ICEM), tanh
    (one-sided; two-sided Vinokur corrected to exact ends), table. First and last cell exact to 1e-13.
  * **Mesher** (`blocking/mesher.py`): vertices -> edges (law on the ARC LENGTH of the projected path) -> faces
    (TFI + projection) -> blocks (TFI, Soni arc-length blending); shared pieces made once, so blocks fit node for
    node; prisms / triangles next to merged edges; Winslow smoothing as an option (off by default). Unit cube: nodes
    identical to `box_mesh_3d`, volume exact.
  * **2D regression**: `templates.o_grid_blocking` / `c_grid_blocking` (1 or 3 blocks; 6 or 2 blocks, the wake cut is
    a shared edge) give the nodes of `structured_mesh.py` to 2e-14 m on six cases (limit 1e-12). For this the layout
    part of `o_grid` / `c_grid` moved into `_o_layout` / `_c_layout` (a pure extraction: SHA-256 of nodes and
    connectivity of six meshes identical before and after). `external_2d` STILL USES `structured_mesh.py`; switching
    it to the block path would change validated numbers at the 1e-14 level, so it is the user's decision.
    `nozzle_mesh.py` stays as it is.
  * **Quality** (`mesh_quality.py`, `checks.py`): determinant 3 x 3 x 3 (hexahedra, quads, prisms) and warpage, both
    offered as 3D colourings (Mesh step histogram / worst cell pick them up from `colorings()`: not looked at in the
    GUI yet); checks `Determinant` (ERROR if <= 0: stops the run) and `Warpage`. Known-answer tests: a hexahedron
    folded at one corner has a positive volume and a negative determinant; a trapezium gives short / long side.
  * **Deviation from the stage file**: "cylinder volume to 1e-10 of the CAD volume as the mesh is refined" cannot be
    met by any mesh with straight edges (the error is the polygon-vs-circle difference, O(h^2)). Tested instead: the
    mesh volume equals the inscribed prism's exact volume to 1e-10, and tends to the CAD volume at second order
    (error ratio 4 per halving).
  * **NOT DONE in Session A (next, in this order)**:
    1. Read the result of the full fast test run started after the commit (`pytest -q --ignore=tests/gui`); then the
       GUI tests (`tests/gui`): the new colourings and the new `Determinant` check may change lists a GUI test expects.
    2. Blocked sphere O-grid in the 3D solver (`templates.sphere_ogrid`, quarter domain; build the problem as
       `validation/euler3d_sphere/validate.py` does but with the blocked Mesh; stand-off with `standoff_3d` AFTER the
       known-shock test of that ruler on this mesh, theory manual 13m; three meshes; least squares AND Green-Gauss;
       nose entropy; where the positivity fallbacks are). Not registered as validation. Check free memory first.
    3. Theory manual section (TFI, Soni blending, projection, spacing laws, determinant / warpage; references Gordon
       & Hall 1973, Soni 1985, Vinokur 1983, Winslow 1966, Thompson-Soni-Weatherill handbook), gap register, CHANGELOG.
    4. Not built yet inside parts 1-5: "only the affected blocks recomputed" after a spacing change (the mesher
       always rebuilds everything; fast enough so far: 2,300 cells in 0.02 s), CGNS structured multi-block export,
       mesher run through `tasks.py` (Stop / Cancel), the smart-rule suggestions for spacings, more 3D templates
       (cone, wing C-grid, nozzle butterfly). All belong to Session B with the GUI.
* **6. Tests after parts 1-5** (16 Nov 2026): fast suite 1,362 passed, 2 failed, both only the number of mesh checks
  in `cases/nozzle_axi/test_case.py` (the new `Determinant` check adds one info line on quad meshes): counts raised
  6 -> 7 and 7 -> 8, no numbers moved (a09bba4). GUI tests: 105 passed, 1 skipped.
* **7. Blocked sphere: the ruler on a known shock** (`tools/blocked_sphere_study.py ruler`; theory manual 13o.7): the
  stand-off ruler `standoff_3d` reads +7.9 / +4.8 / +3.1 % high on the coarse / medium / fine blocked meshes (41k /
  140k / 472k hexahedra), first order in the cell size. Cause: the cells on the stagnation line are thin shells
  ~0.13 R wide whose centroids lie off the axis, so node values on the axis carry off-axis pressure. A flat known shock
  instead of the curved one (radius R / 0.634) changes the bias by < 1 %: the calibrated reading is robust.
* **8. Blocked sphere, first run: NOT consistent** (coarse, Green-Gauss, 20,000 iterations, 403 s): residual stuck at
  ~2e-2, nose p / pitot 0.955, nose entropy / exact 0.943, calibrated stand-off 0.2272 R, no positivity fallbacks
  (prism coarse mesh of the shock-stability stage: 0.989 / 1.0016 / 0.2175 R). Diagnosis, one experiment at a time:
  * E1 (continue 1,000 iterations, change per cell): forebody steady (mean change of p 1e-4, Cd steady to 5 digits);
    the unsteady cells are at the shoulder and in the wake (x ~ +0.77 R), as on the prism meshes.
  * E2: cells close to round-off (sum of face area vectors 5e-15), but the TOTAL TEMPERATURE varies by -8 / +12 % in
    the forebody (it must be constant in steady Euler). Low pitot pressure WITH low entropy = gas too dense and cold:
    total enthalpy is not conserved. The worst cells lie along the diagonal y = z (where two ring blocks meet at an
    angle: skewed cells) at the shock (r ~ 1.2 R) and next to the wall.
  * E3 (first order, coarse): converged in 1,082 iterations, nose p 0.938, entropy 1.058, stand-off 0.253 R: the low
    pressure is not caused by the second-order reconstruction alone.
  * E4 (least squares, coarse): 20,000 iterations, nose p 0.951, entropy 0.973, stand-off 0.230 R; 66 positivity
    fallbacks per iteration, 95 % of them BEHIND the sphere (x > 0, r = 1.0-1.1 R: the expansion round the shoulder),
    none at the shock (Green-Gauss: none at all). First located answer to the open "153 fallbacks" question.
  * E5 (medium, Green-Gauss): nose p 0.967 but entropy 0.941 UNCHANGED with refinement, total temperature off by up
    to 64 %, 296 fallbacks per iteration: not a resolution error. Along the stagnation line the free stream is exact
    and T0 drops 5.5 % at the shock. Boundary fluxes checked: symmetry and wall carry no mass or energy (1e-10),
    the domain balances: conservative.
  * CAUSE (found while setting up E6, a half domain, whose mesh had inverted cells): the study script split the ring
    at 1.5 R and moved the new VERTICES onto that sphere, but the interior FACES between them were tied to nothing
    and stayed flat, sagging up to 0.3 R inside the shell in the middle of each block face (the nose lies in the
    middle of one): an uneven, dented inner shell. Fix: the interior shell faces tied to the sphere of radius 1.5 R
    (association works for interior faces). The mesher was right; the set-up was wrong.
  * E7 (quarter, coarse, corrected mesh): CONVERGED in 1,900 iterations (the whole flow, wake included; the prism
    meshes never converged in the wake), nose p 0.982, entropy 1.012, stand-off 0.2186 R (calibrated), T0 error
    mean 0.16 %, max 3.2 %, no fallbacks. E6 (half domain, coarse): converged in 2,480, 0.989 / 1.0055 / 0.2153 R:
    the corner of two symmetry planes on the stagnation line is NOT a problem.
  * The runs on the dented mesh are kept as `*_dented_shell.json`. The three-mesh study (GG and LSQ) restarted on the
    corrected meshes.
  * FOR SESSION B: splitting an O-grid ring leaves flat interior faces unless they are tied to a surface. The GUI must
    offer "tie the new faces to a sphere / cylinder / offset of the body" when a ring is split, and show sagging
    faces (largest distance of a face's middle from its tied or implied surface) before meshing.
* **9. Blocked sphere study on the corrected meshes** (16 Nov 2026; numbers read from
  `validation/results/blocked_sphere/*.json`, table in theory manual 13o.7; NOT registered, no reference or tolerance
  changed):
  * Ruler on the known shock, rerun on the corrected meshes: bias -0.14 to +1.08 %, readings in steps of about one
    radial cell. ENTRY 7 WAS WRONG: its +3 to 8 % bias and its "off-axis shell centroid" explanation came from the
    dented shell too.
  * Coarse GG converged (1,900 it, 38 s); coarse LSQ and all medium / fine runs stopped at 20,000 iterations. Calibrated
    stand-off GG 0.2186 / 0.2173 / 0.2164 R (order 0.81, extrapolated 0.2141 R, GCI fine 1.3 %), LSQ 0.2183 / 0.2172 /
    0.2164 R (order 0.62, 0.2134 R, 1.7 %). Nose p / pitot GG 0.982 / 0.987 / 0.990 (order 0.60, extrap. 1.004), LSQ
    0.982 / 0.987 / 0.991 (0.80, 1.001). Nose entropy GG 1.012 / 1.010 / 1.007, LSQ 1.015 / 1.011 / 1.008: falls with
    refinement (it rose on prism meshes), no clean order.
  * Positivity fallbacks: all behind the sphere (x 0.66-0.95 R, r 1.0-1.19 R), <= 0.9 % on the wall, none in the
    forebody; 0 / 200-250 / 460 per iteration at the last iteration on coarse / medium / fine. They are why the finer runs
    do not converge. Least squares works on blocked meshes and agrees with GG to 0.1 %.
  * Not checked: whether the forebody of the unconverged medium / fine runs is steady (E1 checked it only on the dented
    mesh). Fine runs: 7,968 s (GG), 5,200 s (LSQ).
  * FOR SESSION B (part 8): before registering a blocked sphere, make the wake converge (look at the cells behind the
    shoulder, the limiter, the fallback) and check the forebody is steady; target a reference with the 13m recipe.

* **10. external_2d switched to the blocking path; field_choices_3d deleted** (16 Nov 2026, user's yes): same nodes to
  1.7e-14 m on 24 grids (4 shapes x 3 presets x full/half), only the node numbering differs; 150 tests pass.
  NOT YET DONE: rerun `validation/run_all.py viscous_cylinder_re40 euler3d_sphere` (both build structured external_2d
  grids; numbers may move at round-off) and report any change to the user (rule 4). The first rerun was stopped
  when the user shut down; `validation/report.md` is unchanged.
* **11. Plan agreed with the user (19 Nov 2026) for the sphere wake; target Monday 23 Nov.** The wake behind the
  sphere has never converged on ANY 3D mesh (prism meshes too): positivity fallbacks in the expansion round the
  shoulder (x 0.66-0.95 R). Fix it at its cause, one change at a time, each with a written prediction. NO time box, NO
  set-up change (no cut domain), NO "record as a gap and move on" (the user's explicit rule):
  1. Rerun `validation/run_all.py viscous_cylinder_re40 euler3d_sphere` (entry 10) and report changes.
  2. Control: the same flow 2D axisymmetric with the same numerics (2D converges and 3D not -> 3D-specific).
  3. Record per fallback cell: rho or p negative, in reconstruction or update, local pressure ratio and Mach.
  4. Remedies one at a time: positivity-preserving limiting (Zhang & Shu 2010), HLLE near vacuum (Einfeldt et al.
     1991); each first on Toro's near-vacuum double rarefaction (exact solution).
  5. Sphere, full domain, blocked AND prism meshes. Done when the fine meshes converge everywhere, wake included, the
     nose values are inside the existing tolerances, and the full validation report (read) says PASS; tell the user
     any validated number that moved.
* **12. Sphere wake: CAUSE FOUND - the frozen limiter** (19 Nov 2026, 2D axisymmetric control first, as planned;
  2D sphere, external_2d structured O-grid, the 3D numerics: node Green-Gauss, K = 1, update limit 0.2, LU-SGS):
  * EA: none of Medium / Fine / Finer converges (20,000 it); the forebody is steady (1e-6 .. 1e-9) but cells in the
    wake at x = 1.7 R, r = 0.75 R change by factors of 1,000 - 65,000 over 500 iterations; fallback faces sit there and
    do NOT flicker on Fine / Finer (prediction "flicker" was wrong).
  * EB (one change: the freeze): limiter frozen on a stall at iteration 1,176 (implicit stall rule: 2 orders, 200
    iterations without a new lowest residual). 0 fallbacks BEFORE the freeze, 19 per iteration after it; the wake
    drifts to T = 0.5 K, Mach 82. Never frozen: converges in 4,815 iterations, no fallback, wake T >= 153 K, Mach 4.6.
    A frozen psi with live gradients is an unbounded reconstruction.
  * FIX: monotone freeze (`EulerSolver`, both the NumPy and the Numba path): after the freeze the live limiter is still
    computed and psi_frozen <- min(psi_frozen, psi_live): it can only fall (no chatter) and is never above the live
    limiter (bounded). Fine 2,944 it, Finer 3,683 it, both converged, ZERO fallbacks. Test
    `test_frozen_limiter_keeps_the_sphere_wake_physical`; 223 solver tests pass; theory manual 13c.
  * Second, separate effect on 2D Medium only (4,800 cells): still no convergence, with or without freeze. One change
    at a time: K = 5, least squares, update limit 0 alone or in pairs: none converge; the full 2D default set does
    (2,355 it, 0 fallbacks; before the fix 3,062 it with 404 fallbacks). EC: the HLLC/HLLE shock weight flickered
    0 <-> 0.70 on 16 faces at the bow shock near the axis (its compression test flips with the sign of a tiny normal
    velocity): the weight is now frozen monotonically too (may only rise once the limiter is frozen). Medium still
    stalls: nothing switches any more, the residual oscillates 8e-5 .. 4.4e-4. Explicit SSP-RK3: also stalls (6.7e-4
    at 60,000 it) -> not the CFL ramp. First order: converges. Planar cylinder, same grid and numerics: converges.
    Pure HLLE (diagnostic): stalls (6.9e-5) -> not a carbuncle. EF: it is the BOW SHOCK NEAR THE AXIS moving by about
    one cell (pressure amplitude up to 26 % in the shock cells, x = -0.22 R, r < 0.35 R), period ~61 iterations.
    OPEN: a shock-position limit cycle of the second-order axisymmetric scheme near the axis on the coarse grid
    (K = 1); Fine / Finer / K = 5 / 2D defaults converge. To be fixed after the 3D test (the 3D quarter sphere has
    symmetry planes, no axis).
* **13. 3D after the fix** (medium blocked sphere, 140k hexahedra, Green-Gauss): positivity fallbacks 0 (before:
  4.5 million in total, ~240 per iteration); nose p / pitot 0.98666, entropy 1.00982, stand-off 0.2173 R: the same
  to 6 digits as before; still NOT converged in 20,000 iterations. EG (pressure over the last 1,000 iterations): the
  forebody is steady to 1e-13 and the shoulder to 1e-9; all of the unsteadiness is in the WAKE (14,413 cells), the
  largest on the rear surface at x ~ 0.75 R (pressure swings above twice its mean), period ~250 iterations, and the
  worst cells lie next to the two symmetry planes. Open question, answered by experiment: physical (an unsteady
  separated inviscid wake) or numerical (symmetry-plane treatment)? EH: the same mesh as a HALF domain (one plane).
  NOT DONE: the full validation run with the monotone freeze (it may move validated numbers: report every change).
* **14. Entry 10 closed** (19 Nov 2026): `run_all.py viscous_cylinder_re40 euler3d_sphere` after the external_2d switch
  (run with the solver as it was before entry 12): every number in both sections identical, iteration counts
  identical; only wall-clock times differed (the machine was shared with the diagnosis runs, e.g. Mach 6 9,997 s vs
  3,085 s), so `validation/report.md` was left as it was.
* **15. EH, half domain** (medium, 280k hexahedra): forebody steady to 2e-13; the wake still pulsates (largest swing
  0.7 x mean pressure instead of 2.3, period ~200 iterations instead of ~250, residual ~8e-5 in a steady band), the
  worst cells now spread round the rear surface and lie AWAY from the plane. The symmetry planes are not the cause.
  The evidence points to an unsteady separated inviscid wake; NOT yet proven. Next: (a) a time-accurate run (global
  time step) of the wake: a definite physical frequency (Strouhal number) would prove it physical; (b) the 2D
  axisymmetric coarse-grid shock limit cycle near the axis (entry 12) is still open. Full validation started 19 Nov
  20:05 with the monotone freeze.
* **16. Time-accurate wake** (19-20 Nov 2026; quarter domain, steady start of 3,000 iterations, then SSP-RK3 with ONE
  global time step, CFL 0.8, limiter never frozen, 3 ms = 30.6 D/U; pressure recorded at the nose, on the rear
  surface and one diameter behind the sphere; script `$TEMP/ta3d_lvl.py`, spectra after the first 30 %):
  | mesh | nose p rms / mean | rear-surface p rms / mean | 1 D behind | strongest Strouhal numbers f D / U |
  |---|---|---|---|---|
  | coarse (41k) | 1e-8 | 0.002 | 0.001 | 0.373 (98 % of the energy) |
  | medium (140k) | 2e-8 | 0.119 | 0.038 | rear 0.373 + 0.187; 1 D behind 0.187 + 0.373 |
  (frequency resolution 0.047 in St over the window). The wake is UNSTEADY IN PHYSICAL TIME, not only under local time
  steps, with the SAME frequency (St ~0.37 and its half, 0.19) on both meshes, and an amplitude that grows when the
  mesh is refined (less numerical dissipation), which is how a physical instability behaves. The forebody (nose,
  shock, stand-off) is steady to 1e-8. The fine mesh (472k) time-accurate run is the third point (running).
  Consequence: a steady run of this case CANNOT converge in the wake at medium and fine resolution, whatever the
  numerics; no added dissipation or "fix" is wanted. What the validated numbers need is the FOREBODY, which is
  converged. To decide with the user (rule 20: set-up changes are asked): how the sphere case is judged converged
  (monitors of the forebody quantities, as commercial codes do, plus a validity check "unsteady wake: forebody
  converged, wake periodic at St = ..."), or a time-accurate run with time-averaged wake results.
* **17. Part 6, first slices** (20 Nov 2026, commits 7ee4aff, 1134ced, 64c23ff): Blocking tab of the 3D workspace
  (`gui/blocking_logic.py` without Qt; page + view). "O-grid around the body" (coarse / medium / fine = the study's
  cell numbers) suggested from the geometry with reasons (centre, radius, symmetry planes found from where the wall
  touches the domain), shell split TIED to a helper sphere (Session A item 1 solved for the template: new history
  ops `helper` and `split ... onto`), every outer side tied to the CAD faces automatically; block edges drawn green /
  grey / purple (tied / inside / untied outer), picked by clicking; cells, spacing law, split, block list with
  highlight, Wrap with an O-grid (passes through symmetry planes by itself), Delete blocks, Remove blocking, each one
  undoable step; blocks made for an older geometry flagged with a one-click remake. The Mesh step meshes a document
  with a blocking by the block mesher (helper process, Stop / Cancel as before). FOUND AND FIXED: OpenCASCADE's
  closest-point search (Newton) could return the far side of the quarter sphere (0.1 m off), leaving the nose face
  untied and cells inside the body; `CadGeometry.project` now checks every answer against a sampled grid of the face
  and refines from the nearest sample (test with 200 points incl. the seam and the symmetry planes). Coarse template
  mesh on the CAD: 41,472 hexahedra, all positive, fluid volume within 1.4e-7 of the exact value, wall nodes on the
  sphere to 1e-6 R. Tests: 11 logic + 5 GUI walk-through.
  Not yet in part 6: changing a tie by clicking (the automatic ties are used), the sagging-face display for user
  splits that are not tied, CGNS structured export, re-meshing only the changed blocks, smart spacing from y+.
* **18. Part 8 template for the nozzle; part 7 spike** (20 Nov 2026, commits 60f8a59, e8fe0d4):
  * Butterfly O-grid for ducts and nozzles (`templates.duct_butterfly`, quarter or full; square core + ring to the
    wall in every cross-section; cuts at the inlet, the start of the convergence, the THROAT and the exit, found from
    the wall triangles by `blocking_logic.suggest_duct`; the template button picks the layout that fits). Analytic
    test: the volume tends to the exact duct exactly by the faceting factor of the circle (n = 4, 8, 16). On
    `nozzle_3d` (coarse): 6,656 hexahedra, all positive, volume / exact = polygon factor to 3e-3, patches inlet /
    outlet / wall / symmetry from the CAD names.
  * FOUND AND FIXED (kernel3d.extract): a revolved contour of several segments gives one OpenCASCADE face per
    segment, all with the stable id `op1:wall`; the built geometry kept only the LAST one, so the 3D nozzle's wall
    was drawn, picked and measured as its divergent part only, and the CAD projection saw only that part. Pieces with
    one id are now one face (areas added, boxes and triangles joined; projection onto the nearest piece). The
    tetrahedral mesher works per OCC face, so no mesh or validated number depends on it.
  * Sagging faces: inner faces on a sphere round the body that are not tied are reported with their sag and the fix;
    "Split here" on a radial edge of the sphere O-grid adds a helper sphere and ties the split to it by itself.
  * Part 7 spike (`spikes/pyramid_interface.py`): a cube of hexahedra inside a box; on each outer quad a pyramid
    (apex 0.3 x the quad size out along the normal); the pyramid caps and the box surface go to Gmsh as DISCRETE
    surfaces (their triangles kept), the volume between them is a geo volume of the two surface loops, meshed with
    tetrahedra. Result: 64 hexahedra + 96 pyramids + 11,000 tetrahedra, all 384 cap triangles matched by
    tetrahedron faces (by coordinates: Gmsh renumbers the nodes), every tetrahedron positive, total volume = box to
    round-off. DESIGN for part 7 (agreed by the spike, not built): the blocked zone's outer quads get pyramids
    (apex height chosen so no two caps cross, checked); the CAD domain outside is meshed by the existing tetrahedral
    mesher with the caps as an inner discrete boundary; nodes joined by coordinates (1e-9 x size); zones "blocked" and
    "tetrahedra" in `Mesh.cell_zones` (conformal interface: the solver needs no change); zone mass-balance test.
  * Part 7, open design point found while planning (to settle first in the part 7 session): where the interface
    meets a SYMMETRY PLANE (every quarter / half domain) the outer quads that touch the plane have one edge in it; a
    pyramid with its apex off the plane leaves a wedge-shaped gap between its cap and the plane, and the plane's own
    surface mesh outside the blocked footprint must end exactly on the quad edges and apices. Options: (a) apices of
    those pyramids projected into the plane (degenerate if the quad is normal to the plane: then (b)); (b) a row of
    prisms along the plane; (c) the symmetry plane's tetrahedral part meshed as a discrete surface built from the
    footprint edges. Test cases: the quarter-sphere O-grid inside a larger tetrahedral far field, and the butterfly
    nozzle joined to a tetrahedral plume region (both with symmetry planes).
* **19. Fine time-accurate point and the nozzle pre-study** (20 Nov 2026):
  * Fine (472k) time-accurate, 2 ms = 20 D/U (window after the first 30 %: 14 D/U, St resolution 0.07): rear-surface
    p rms / mean 0.188 (coarse 0.002, medium 0.119): the amplitude grows monotonically with refinement; peaks at St
    0.28-0.35 and lower (0.07-0.21), a broader spectrum; the mean 1 D behind still drifted 4 % between the halves, so
    the record is NOT yet statistically stationary. Nose steady (rms 1.8e-4 of a slow drift). Honest reading: the
    wake is unsteady on every mesh finer than coarse and the forebody is steady; the dominant frequency agrees within
    the resolution on coarse / medium (0.37), and on fine only roughly (0.28-0.35). A longer fine record (> 40 D/U)
    would be needed to claim a mesh-independent Strouhal number; it is not needed for the forebody quantities.
  * Butterfly nozzle pre-study (NOT a validation; quarter `nozzle_3d` defaults, blocks from the template, all three
    converged; reference `nozzle_axi` Medium, 8,000 cells): mass flow ratio 3D / axi = 1.0056 (coarse 6,656 cells),
    0.9988 (medium 24,180), 0.9905 (fine 81,783); thrust ratio 1.0012, 0.9959, 0.9887. The ratio moves AWAY from 1
    with refinement: not explained yet. First controlled check running: the axisymmetric reference on four grids
    (100x20 ... 800x160), to see whether the reference itself is mesh-dependent (sharp throat, Rcu = Rcd = 0).
* **20. Nozzle pre-study explained** (20 Nov 2026): the axisymmetric reference itself depends on the mesh. nozzle_axi
  mass flow 6.7631e-5 (2,000 cells), 6.7213e-5 (8,000), 6.7002e-5 (32,000), 6.6893e-5 kg/s (128,000): differences
  halve with each refinement (observed order 1.0: the sharp throat, Rcu = Rcd = 0), Richardson extrapolation
  6.678e-5. Against the EXTRAPOLATED value the butterfly results are +1.21 % (coarse), +0.53 % (medium), -0.31 %
  (fine): the error closes in on zero; of the fine -0.31 %, -0.13 % is the faceting of the circle (18 cells per
  quarter: polygon / circle 0.99873). The apparent drift of ledger 19 came from comparing with the 8,000-cell
  reference. For registration (part 8) the comparison must be against the extrapolated axisymmetric value, with a
  three-mesh study of the 3D blocks by a constant refinement factor (here the levels were not geometric: 8 / 12 / 18
  round, axial counts from the cell length), and the faceting factor stated. Tolerances to be agreed with the user
  before the runs.
* **21. Sphere convergence decided; Part B: re-meshing, smart spacing, cone template** (20 Nov 2026):
  * USER DECISION: the sphere is judged converged on the FOREBODY ("Monitors only": Cd_front + Cp_max settled and
    the residual down 2 orders) with the new "Unsteady wake" validity check; the wake (not physical in Euler) is
    validated later with viscous unsteady runs (gap register, unsteady-flow row). Check on the coarse mesh: stopped at
    998 iterations, stand-off 0.2174690 R = the fully converged run (3,329 iterations, residual 1e-6) to 7 digits;
    Cd_front 0.84661723 vs 0.84661722; Cp_max 1.754009 vs 1.754011. The sphere's registered (fine) run with the new
    rule is still to be made and read (after the full validation run ends).
  * Re-meshing only what changed (MeshCache): identical to a fresh mesh, bit for bit (tests); repeated nozzle mesh
    2.4 -> 0.4 s.
  * Smart spacing (three rules) found two defects of the butterfly template (axial jump 7, core jump 2), fixed in the
    template; a random test of 3000 laws found two defects of spacing.py (negative / vanishing cells), fixed. The
    templates now pass their own rules at every level (tested).
  * Cone O-grid template (tip a block corner; half / full domains cut at the axis first; diagonal front corner 30 %
    further along): determinant 0.24 - 0.45 on the real CAD at every level and domain; volume converges at second
    order on the analytic cone. Found on the way: the 3D workspace drew nothing for a cone (drawing triangulation
    without a smallest size failed at the tip), fixed.
  * Open in Part B: mixed meshes (part 7, design at symmetry planes, see entry 18), wing C-grid template, part 8
    registrations (tolerances with the user; the butterfly levels are now graded, so the pre-study must be redone).
* **22. Mixed meshes done; wing C-grid tip unsolved; overnight studies** (20 Nov 2026):
  * Full validation read (monotone freeze, run started before the forebody rule): 35 of 36 pass, cylinder on triangles
    fails as before. Moved: NACA 0012 Mach 0.8 Cl 0.3352 -> 0.3436 fine (SHORTFALL -> PASS, all three meshes converge
    now), ONERA M6 Cp RMS 0.0996 -> 0.0945; details in the CHANGELOG. Sphere rerun with the forebody rule: Mach 3
    converged in 1,366 iterations (was 20,000 not converged), stand-off 0.215423 R, PASS.
  * Part 7 mixed meshes DONE (`aeroflowsim/mixed_mesh.py`, theory manual 13o.15). The symmetry-plane design point of
    entry 18 is settled as option (c): the plane outside the footprint is meshed again from an outline of its own
    edges (outside the footprint) and the footprint's interface edges (inside or on it); a quad touching the plane
    gets its apex turned parallel to it. The same rule handles a nozzle exit on its base wall at another spacing.
    Pyramid height study (0.15 / 0.3 / 0.5 / 0.7 of the quad edge): 0.5 best. Tetrahedra graded from the interface
    (h0 + 0.2 d): worst neighbour volume ratio 8.1 -> 5.6. Solver check: Mach 3 sphere coarse, mixed (24k hexahedra +
    0.9k pyramids + 17.6k tetrahedra) vs all-hexahedra: stand-off 0.22140935 vs 0.22140934 R, both converged (~780
    iterations): test `test_solver_across_the_interface_gives_the_all_hexahedra_answer`.
  * Wing C-grid template NOT done (branch `wip/wing-cgrid`, not merged). Root -> tip: six blocks per section (front /
    rear / wake, upper and lower; leading edge a corner of two blocks, the trailing edge of four; the front blocks end
    where the wall normal points at the box's front corner), ONERA M6 coarse 46,080 hexahedra, all positive,
    non-orthogonality 47 deg, volume ratio 5.5. Beyond the flat tip, measured failures: (1) tetrahedra beyond the
    tip: the tip plane cuts the wall-clustered C-grid cells (quads 14 x 0.3 mm): tetrahedra up to 90 deg
    non-orthogonal, volume ratio 1,189: mixed meshes must not cut wall clustering; (2) one cap block (LE, UP, TE,
    LO): opposite sides front / rear force n_front = n_rear: 100 negative cells; (3) three caps (rear cap UP-TE-LO-X,
    nose caps with X, Z): consistent counts, but the rear cap is a thin triangle mapped as a quad (the short side near
    the nose paired with the whole upper surface): folds at the nose (114 negative cells). The mixed-mesh rim test
    also needed a second criterion there (a step across the edge into the face): the CAD drew the tip outline more
    coarsely than the blocks (chords 0.41 mm inside the leading edge); on the branch, to be merged with the tip work.
  * Overnight (20-21 Nov): `tools/blocked_nozzle_study.py` (axisymmetric 4 grids + butterfly 17,856 / 60,480 /
    204,120 hexahedra, one refinement family) and the blocked sphere study coarse / medium / fine with the forebody
    rule (`tools/blocked_sphere_study.py run LEVEL gg '{"convergence": ...}' monitors`). Read both tables before any
    registration; tolerances with the user first.
  * Next: `docs/roadmap/wing_tip_blocking.md` (the tip topology), then part 8 registrations.
* **23. Overnight studies read** (20 Nov 2026):
  * Axisymmetric reference converged on all four grids (400x80: 20,762 iterations, 800x160: 25,743; values equal to
    the unconverged ones to 1e-7): mdot extrapolated 6.6774e-5 kg/s (observed order 0.94, GCI fine 0.22 %).
  * Butterfly family (17,856 / 60,480 / 204,120, all converged): 3D / extrapolated axi mass flow 0.9955, 0.9921,
    0.9873 (extrapolated 0.975), thrust 0.9929, 0.9903, 0.9862, Isp 0.9973, 0.9982, 0.9988 (extrapolated 1.0003).
    Mass flow and thrust move AWAY from 1 with refinement; faceting explains 0.03 %. Contradicts ledger 20 (old
    template: +1.2, +0.5, -0.3 %). NOT explained: diagnose with controlled runs (one change at a time: axial law near
    the throat, core size, mass-flow measurement plane, the faceting of the throat section) before any registration.
  * Blocked sphere with the forebody rule: coarse / medium / fine converged in 845 / 1,126 / 1,478 iterations (21 /
    85 / 433 s; fine was 20,000 not converged, 7,968 s); stand-off and nose values unchanged (calibrated 0.21856 /
    0.21732 / 0.21643 R, order 0.81, GCI fine 1.3 %, extrapolated 0.2141). Not yet the target (order ~1, GCI < 0.5 %).
* **24. Butterfly nozzle drift explained and fixed** (22-23 Nov 2026): the cause of entry 23 was the CAD projection:
  OpenCASCADE's closest point lies on the UNTRIMMED surface, so wall nodes just past the sharp throat landed on the
  converging cone carried on inward (up to 3.3 % inside the wall: a dip below the throat on every level, more nodes
  in it on finer meshes). Fixed in kernel3d.CadGeometry.project (the parameters returned by getClosestPoint are
  checked against the face's bounds; commit 4081af9, regression test). After the fix all wall nodes lie on the
  contour to 2e-15. Study again (17,856 / 60,480 / 204,120 hexahedra, all converged), 3D / extrapolated axisymmetric:
  mass flow 1.0208 / 1.0155 / 1.0112 (monotone, asymptotic ratio 0.996, observed order 0.55, extrapolated 0.9940,
  GCI fine 2.1 %); thrust 1.0184 / 1.0138 / 1.0101 (extrapolated 0.9922, GCI 2.2 %); Isp 0.9976 / 0.9984 / 0.9989
  (order 1.02, extrapolated 0.99995, GCI 0.13 %). The extrapolated values agree with the axisymmetric ones within
  their numerical uncertainty. The low order of the mass flow (0.55; the axisymmetric reference shows 0.94) is
  noted, not explained. Next: propose tolerances to the user, then register. Old (buggy) runs kept in
  validation/results/blocked_nozzle/before_fix/.
* **25. Butterfly nozzle registered** (23 Nov 2026): tolerances agreed with the user (mass flow and thrust 2.5 %, Isp
  0.5 %); validation/blocked_nozzle (fine level 204,120 hexahedra vs the axisymmetric nozzle extrapolated from 200x40 /
  400x80 / 800x160): PASS, mass flow 1.01117, thrust 1.0101, Isp 0.998933 (report read). Report: 36 of 37 pass.
