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
