# 3D geometry sketching and 3D mesh import - the 3D Geometry and Mesh steps at the 2D standard

**Model: Opus.** Many design decisions (a sketch plane in 3D with the 2D tools and constraint solver feeding revolve
and extrude, three new solid operations on the OpenCASCADE kernel with stable face ids) and one new file reader with
its own cell-ordering rules (Fluent 3D). Switch to Sonnet only for the template, the dialogs and the docs once the
design note is written.

Fourth of five stages that bring 3D to the 2D Euler solver standard (see `docs/audit_3d_vs_2d.md`):
1. 3D accuracy on tetrahedra (done) - 2. 3D shock stability (done) - 3. 3D Results workspace (done, see its ledger) -
**4. 3D geometry sketching and 3D mesh import** (this file) - 5. 3D turbulence validation, corrected docs, 3D
release. Nothing about 3D is announced before all of them are done.

Paste everything below the line into ONE new Claude Code session.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder `C:\Projects\CFD software`, GitHub `Dhanwin5/AeroFlowSim`). I am a beginner
programmer who knows aerospace engineering and CFD theory. **Quality is the only goal; there is no time box.** The
standard is the 2D geometry workspace and the 2D "Start from an existing mesh" template: a 3D user must be able to do
the same things in the same way.

1. Start: read `CLAUDE.md`, `docs/gap_register.md`, `docs/audit_3d_vs_2d.md` (**sections 3 and 4 are the checklist of
   this stage**), this file (create the ledger at the bottom), `docs/developer_guide.md` (sections 8 "The geometry
   workspace", "The 3D geometry workspace and 3D meshes", "One Results workspace for 2D and 3D"), the ledger of
   `docs/roadmap/3d_results_workspace.md` (check it says done: if not, STOP and tell me), and skim
   `aeroflowsim/geometry_model/` (`operations3d.py`: `Revolve`, `Extrude`; `kernel3d.py`; `constraints.py`;
   `inference.py`; `document.py`), `aeroflowsim/gui/sketch_tools.py`, `gui/geometry_view.py`,
   `gui/geometry3d_view.py`, `gui/steps/geometry3d.py`, `gui/geometry_logic.py`, `aeroflowsim/mesh_io.py`
   (`read_fluent`, `_read_gmsh_3d`, `_mesh_from_raw_3d`), `cases/imported_mesh/`, and the tests
   `tests/test_sketch_tools.py`, `tests/test_constraints.py`, `tests/test_geometry_3d.py`, `tests/test_mesh_io.py`,
   `tests/gui/test_geometry3d_gui.py`. Write a short plan in plain words, then start.
2. **One workspace, not two** - the lesson of the stage before: the 3D Results step became the 2D workspace by
   switching on the dimension in four places, not by a parallel copy. Do the same here: the 2D sketch tools
   (`gui/sketch_tools.py`, one state machine per tool, no Qt), the inference snapping and the constraint solver work
   in the two coordinates (u, v) of a sketch plane and must be REUSED unchanged; only the mapping (u, v) <-> (x, y, z)
   and the drawing on the plane are new. Logic without Qt stays in `geometry_model/` or `gui/geometry_logic.py`
   (tested without a window).
3. Behaviour must match the best commercial tools (SpaceClaim, Fusion 360, SolidWorks for sketching; ICEM CFD,
   Fluent Meshing and Pointwise for mesh import) by default. For every feature walk through the user's next
   actions: undo, redo, edit the sketch later (the revolve follows), save and reopen, re-mesh, a face name given to a
   face that the edit removes.
4. Privacy rule 12 (no network code in the GUI) and the GUI identity rules (workflow strip, no ANSYS clone) hold.
5. Ledger = your memory: after every part commit, then add a ledger entry (done, how verified, next).
6. **No solver change:** `validation/report.md` must not change (rule 4). The 24 exact references of
   `validation/geometry_3d/` and those of `validation/mesh_3d/` must stay exact; new operations get their own
   references (volume, area, face counts from a formula).
7. Rule 20: test every new measurement on a known answer first (a revolved sketch has a volume from Pappus' theorem;
   an imported mesh has a known cell count, volume and patch areas); ask before changing any reference or tolerance.
8. Rule 11: ask before deleting files.
9. Explain every finding in plain words.

## What exists (measured from the code, 15 Nov 2026)

* **2D workspace** (`geometry_model/`, `gui/geometry_view.py`, `gui/sketch_tools.py`): mouse sketch (line, tangent
  arc, 3-point arc, spline, rectangle, circle) with live rubber band, inference snapping (end, intersection, centre,
  midpoint, tangent, perpendicular, on curve, angle steps, alignment), typed points, constraints (coincident,
  horizontal / vertical, parallel, perpendicular, equal, tangent, point on, fix) and driving dimensions (distance,
  length, radius, angle) solved by Levenberg-Marquardt (`constraints.py`, 285 lines), degrees-of-freedom status;
  point table, drag points; split, trim, extend, offset, chamfer, pattern, fill, merge.
* **3D workspace** (`operations3d.py`, `kernel3d.py` 493 lines, `gui/steps/geometry3d.py` 557 lines,
  `gui/geometry3d_view.py` 370 lines): Box, Cylinder, Cone, Sphere, ImportSolid (STEP / IGES), **Revolve** and
  **Extrude** whose profiles are TYPED in a dialog (or a nozzle wall CSV), Transform3D, Boolean3D, SetRole3D,
  FluidZones3D, Delete3D, Enclosure3D, NozzleRegion3D, EdgeSize3D, Fillet3D, Chamfer3D, SplitBody3D, NameFaces,
  Refinement3D; stable FACE ids by lineage; history format 2 (`"dimension": 3`).
* **Mesh import** (`mesh_io.py`): 3D Gmsh v2 / v4, SU2 (NDIME 3), CGNS 3D incl. multi-zone are read
  (`_read_gmsh_3d`, `_mesh_from_raw_3d`: orientation fix, every face tagged). **Fluent**: `read_fluent` refuses 3D
  ("AeroFlowSim reads only 2D meshes now", line 328); ASCII only. Export: Gmsh, SU2, CGNS in 3D; no Fluent export.
* **Template** `cases/imported_mesh` is 2D ("Start from an existing mesh (2D Euler)": Planar / Axisymmetric, a text
  map `name: type, ...`); there is no 3D template that starts from a mesh file, although the readers exist.
  `external_3d` is the only 3D template (bodies and nozzles from the 3D workspace).

## Decisions already made

* The sketch plane is one of: a principal plane (xy, yz, zx, with an offset), or a planar FACE of a body picked in
  the view (its stable face id is stored, so the sketch follows the body). Plane = origin, u axis, v axis.
* A sketch is ONE history operation of the 3D document (`Sketch3D`: plane + the 2D sketch entities, constraints and
  dimensions in (u, v)), exactly as a 2D sketch is one operation of a 2D document; Revolve and Extrude take a
  profile from a sketch by its operation id (typed profiles and the nozzle CSV stay). Editing the sketch replays the
  operations after it (the history already does this).
* While sketching, the view looks along the plane's normal with a flat camera and the 2D tools get plane
  coordinates; everything else of the model is drawn dimmed and can be snapped to through its silhouette edges
  projected on the plane (decide in the design note how far: at least vertices and edge end points).
* Fluent 3D import supports ASCII case / mesh files with tetrahedra, hexahedra, pyramids, wedges and mixed zones,
  face-based (Fluent's own format is face-based with owner / neighbour, like `aeroflowsim/mesh.py`: map it directly,
  do not go through cell-node lists unless needed for the VTK cell order). Polyhedral cells: refuse with a clear
  message. Binary: refuse with a clear message (say "save as ASCII" and how in Fluent).
* The 3D "start from a mesh" is the SAME template idea as 2D: decide in the design note whether `imported_mesh`
  learns 3D (a "Mesh type" choice Planar / Axisymmetric / 3D, found from the file) or a second folder
  `cases/imported_mesh_3d` is cleaner for the schema; rule 6 (never edit another case's folder) does not forbid
  extending `imported_mesh` itself. One reader, one boundary-type table.

## Parts (in this order)

1. **Design note (ledger):** the sketch plane (data model, how a face-attached plane survives edits), the mapping
   (u, v) <-> (x, y, z), what of the 2D workspace is reused unchanged and what is new, how a sketch feeds Revolve /
   Extrude (closed loops -> faces; several loops; inner loops = holes; the axis of a revolve as a sketch line), and
   the three new solids (shell, pattern, draft) with their stable face ids.
2. **Sketch on a plane:** `Sketch3D` operation, enter / leave sketch mode in the 3D Geometry step, the 2D tools with
   inference snapping, constraints and driving dimensions on the plane; undo / redo per edit; DOF status.
3. **Revolve and Extrude from a sketch:** profile by operation id; angle / distance; cut (subtract) and join (union)
   variants as SpaceClaim's "pull"; edit the sketch -> the solid and everything after it update; face names survive
   where the face survives (lineage), and a clear message where it does not.
4. **Shell, pattern (linear, circular), draft, offset of faces:** OpenCASCADE (`BRepOffsetAPI` thick solid, draft
   angle, offset through Gmsh `occ` where it offers them; otherwise say exactly what is missing and ask), each with a
   reference in `validation/geometry_3d/` (volume and area from a formula).
5. **Measure** (distance, angle, area, volume) in the 3D workspace (audit section 3: "to check": check it first; build
   it only if missing).
6. **Fluent 3D import:** reader, orientation, zones (cell zones kept as in the other readers), boundary types guessed
   from the zone types (wall, pressure-outlet, velocity-inlet, symmetry, interior, ...), tests by round trip through
   our own 3D meshes written in Fluent's format by a small test writer (decide: a test-only writer, or a real
   "Fluent export" closing that gap-register item too) and one real file from Fluent / Gmsh-to-Fluent if I can attach
   one (ask me early; without it say plainly that it was tested against our own writer only).
7. **3D imported-mesh template:** mesh file + unit + boundary-type map -> checks -> boundary table -> the 3D Euler
   solver; the Mesh step shows it (the volume cut and quality tools of `MeshView.show_mesh_3d`); **boundary-type
   TABLE dialog** (one row per tag with a drop-down) instead of the text map - an open gap-register item for 2D too:
   build it once for both.
8. **Mesh step checks from the audit, section 4:** "inspect the volume mesh (cut / clip through the cells)": check
   what exists (`show_mesh_3d` with `cut`), bring it to the 2D standard where it falls short.
9. **Tests and walk-throughs:** every row of audit sections 3 and 4 has a logic test (no Qt) and a GUI test;
   screenshots light and dark (`tools/screenshots.py`).
10. **Docs:** user guide (3D geometry chapter, a tutorial "sketch a nozzle profile and revolve it" and "start from a
    Fluent mesh"), developer guide, theory manual (plane mapping, Pappus check, Fluent face format), gap register,
    CHANGELOG, audit sections 3 and 4 ticked, ledger; write the next stage file
    `docs/roadmap/3d_turbulence_validation_and_release.md` (3D SA / SST validation: ONERA M6 with Spalart-Allmaras or
    a 3D flat plate / extruded NACA 0012; corrected README, release notes and user guide; 3D walk-through tests of
    every step; the release) complete in this style, with every finding of this stage.

## Findings of the 3D Results workspace stage that belong here

* **Opening a 3D result builds a full solver object** to get the boundary values for node colouring
  (`post.Solution._solver`): 3 s and about 1.6 GB for 239,000 cells (measured on a swept wing). An imported mesh of a
  million cells would need about 13 s and 6 GB before the first picture. Not this stage's job to fix (gap register),
  but the 3D imported-mesh template must run the *Run memory* check and say so before the user waits.
* **A plane exactly through mesh nodes** gave no surface before the fix (`view3d.off_the_nodes`). Imported structured
  meshes have whole planes of nodes at round positions: the fix is tested on hexahedra, prisms and tetrahedra; test it
  once on an imported hexahedral mesh too.
* **Quadrilateral faces of imported hexahedral meshes may be warped.** The point-in-cell test of the Results step
  (`sampling.cell_violation`) treats faces as planes and accepts a point that two neighbours each send to the other.
  It was tested on warped box meshes (3 % of the cell size); a strongly warped imported mesh may show streamlines
  ending early. Add a test with an imported, visibly warped hexahedral mesh.
* **Fluent's flux balance / report conventions:** the Results step's flux balance now lists mass, three momenta and
  energy per boundary; a user who imports a Fluent mesh will compare these numbers with Fluent's "Flux Reports". Name
  the boundary types so that the same boundaries appear (Fluent zone names kept exactly).
* **Boundary names with several flat pieces:** `external_3d` puts both symmetry planes of a quarter domain into ONE
  boundary called "symmetry"; the Results step's mirror had to group its faces by direction. An imported mesh may do
  the same or name each plane: both must work in Setup (symmetry) and Results (mirror).
* **GUI tests:** a real mouse click in a 3D view lands on the surface NEAREST the camera; a test that clicks on a
  body must first make sure nothing else is drawn in front (found in `tests/gui/test_post3d_gui.py`). The same holds
  for picking faces in the 3D geometry view.
* **Pattern from 2D that worked:** put the dimension switch into the lowest function that needs it
  (`evaluate_surface`, `locate`, `cut_line`, `prepare`), keep one class per concept with optional 3D keys, show or
  hide form rows with `QFormLayout.setRowVisible` instead of making a second dialog.

## Open gap-register items that belong here

* "3D: fillet / chamfer of solid edges, shell, split body by a plane, pattern, draft" (partial: shell, pattern, draft).
* "3D workspace: pick EDGES" (done for sizes and fillets in the full 3D release; check edge picking while sketching).
* "3D workspace follows the length-unit preference in its dialogs" (later, P3): the new sketch dialogs should follow
  View > Units from the start; say what you decided.
* "Revolve of a CSV wall profile uses straight segments between the points" (the 2D workspace uses splines): with
  sketches, a spline through the CSV points becomes possible; decide.
* "Import dialog with a boundary-type TABLE" (later, P2) - part 7.
* "Mesh import: CGNS 3D, higher-order elements, binary Fluent, multi-zone CGNS, Fluent export" (partial).
* "CGNS export checked with an external CGNS reader" (later): if ParaView or SU2 is at hand, do it once.

## Quality gates

* Every row of audit sections 3 and 4 present and tested; same look and same mouse handling as the 2D workspace in
  both themes.
* Every geometry reference of `validation/geometry_3d/` and `validation/mesh_3d/` unchanged; new operations have their
  own exact references.
* No change to `validation/report.md` other than new geometry / mesh rows; fast and GUI tests pass.

## Done when

1. A profile is sketched with the mouse on a plane with snapping, constraints and driving dimensions, and revolved or
   extruded; editing the sketch updates the solid; shell, pattern and draft work; all undoable, saved and reopened.
2. A Fluent 3D ASCII mesh (and Gmsh / SU2 / CGNS 3D) starts a project through a 3D "existing mesh" template with a
   boundary-type table, and runs the 3D Euler solver.
3. Ledger, gap register, CHANGELOG, audit sections 3 and 4 and the next stage file are written. Nothing released or
   announced.

## Ledger (progress log)

### Design note (29 Nov 2026)

* **One workspace, not two.** A 3D sketch (`Sketch3D`) stores exactly what 2D sketches store: one sketch group per drawn
  shape (points, entities, constraints) in plane coordinates (s, t), plus its plane. It is EDITED in the 2D page itself:
  `GeometryPage.session` (`geometry_logic.SketchSession`) shows a 2D history made from the 3D step (a `ReferenceCurves`
  step with the model's edges projected onto the plane, then the groups `s1`, `s2` ...), and every commit turns the 2D
  history back into the 3D one. So the sketch tools, inference snapping and the constraint solver are reused without a
  single change, and each edit is one undo step of the 3D geometry.
* **Plane**: o, u, v (n = u x v); principal planes XY / YZ / ZX moved by an offset, or a flat face by its stable id with
  the o, u of creation, moved onto the face at each replay (`sketch_plane.plane_from_spec`); a face that is gone or no
  longer flat is a plain message.
* **Building**: `SketchGroup.make_curves` (split out of its apply, behaviour unchanged) with `PlaneBuilder`, a kernel
  adapter that puts the points on the plane and gives full circles the plane's normal; faces by the 2D rule
  (`healing.build_faces`, holes included, across all groups).
* **Revolve / Extrude** are new step types (`revolve_sketch`, `extrude_sketch`) so the saved typed-profile steps stay
  byte-identical (no fingerprint of an old project changes). Faces named after their sketch edge (`<op>:s1.e3`) by
  mapping face points back into the sketch.
* **Shell / pattern / draft**: thick solid (shell), `transformed(copy=True)` per copy (pattern), offset curve + ruled
  loft (draft on an extrusion). Draft of an existing face and offset of a body: not in Gmsh's OCC API (measured).
* **Fluent**: cells rebuilt from faces (partner nodes for prisms / hexahedra), orientation fixed afterwards, so the
  c0 / c1 convention does not matter for reading. Test-only writer (no export: the 3D convention is not confirmed).
* **3D imported mesh**: `imported_mesh` learns 3D (a 3D file is solved in 3D; Planar / Axisymmetric apply to 2D files),
  one reader and one boundary-type table (`tag_map` input) for both. Length units of the sketch dialogs: mm, like the
  2D workspace (one rule; they change together when the workspace follows View > Units).

### Ledger

1. **Kernel** (4b97621): `sketch_plane.py`, `Sketch3D`, `RevolveSketch`, `ExtrudeSketch`, `Shell3D`, `Pattern3D`;
   two-item Measure. 20 tests (`tests/test_sketch_plane.py`) against Pappus, prism, prismatoid, box walls.
2. **GUI** (52646de): sketch session in the 2D page, Finish / Finish and revolve / Finish and extrude, Edit sketch,
   Delete of sketch curves, sketches drawn in 3D, Shell / Pattern in Edit, checks on the 3D model while sketching.
   Walk-through tests: new sketch, draw, undo / redo, finish and extrude, edit (delete a curve: the extrusion says why
   it failed; undo), save and reopen; sketch on a flat face; undo past the sketch ends the session. Screenshot checked.
3. **Fluent 3D** (c5a04b1): reader; 14 tests (every cell type, both c0 / c1 conventions, mixed face sections, cell
   zones, units, hints, binary / polyhedral refused, a real mesher mesh). The user allowed a read-only COPY of a 2D
   Fluent mesh of their own work: read correctly (83,398 cells, 5 boundaries); the original is unchanged (checksum).
   That file showed c0 on the left of each face in 2D (20,000 of 20,000).
4. **3D imported mesh + table** (f132ed6): 3D files solved in 3D, sideslip input, Run memory check; `tag_map` input
   and `TagMapDialog`; 3D uniform-stream test stays uniform to 1e-9; GUI test of the table (choice, undo).
5. **Validation** (2e4bc4d, e6606df): 7 new exact rows in `validation/geometry_3d`, all PASS to round-off; the report
   changed only by those rows and its date.
6. **Docs**: user guide (sketching, measure, 3D import + table), tutorials `sketch_and_revolve_3d.md`,
   `start_from_a_fluent_mesh.md`, theory manual 14b / 14c, developer guide, gap register, audit sections 3 and 4,
   CHANGELOG.

Open (gap register): a 3D Fluent file written by Fluent itself; draft of an existing face / offset of a body (kernel);
the 2D edit tools (trim, extend, offset) on a 3D sketch plane; units of the sketch dialogs.
