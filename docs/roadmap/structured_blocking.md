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

(empty: created by the session that starts this stage)
