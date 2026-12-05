# AeroFlowSim developer guide: the desktop GUI

This guide explains how the desktop GUI is built, for anyone who wants to change or extend it.
It assumes Python, not Qt. Physics and numerics are in `docs/theory_manual.md`.

## 1. The big picture

```
                 ┌──────────────────────── aeroflowsim/gui/  (the ONLY place with Qt / VTK) ───────────────┐
 python -m       │  app.py ── MainWindow (main_window.py)                                                  │
 aeroflowsim gui │            ├─ pages: steps/geometry.py, mesh.py, setup.py, run.py, results.py, welcome  │
                 │            ├─ InputPanel (panel.py)  ◀── PanelModel (panel_model.py, no Qt)             │
                 │            ├─ WorkflowStrip (workflow_strip.py)                                         │
                 │            ├─ MeshView (vtk_view.py), PlotCanvas (figures.py)                           │
                 │            └─ JobRunner (jobs.py) ── QTimer polls ──┐                                   │
                 └──────────────────────────────────────────────────────│───────────────────────────────────┘
                                                                        ▼
   no GUI code:  project.py (Project, fingerprints)   tasks.py (Worker: warm helper process)
                 result_io.py (run.npz)               engine.run_case  ◀── also used by cli.py and scripts
                 geometry_preview.py                  cases/<template>/schema.toml + case.py
```

Rules that keep this healthy (all tested):

- Only `aeroflowsim/gui/` (and the old `app.py`) may import PySide6, PyVista, VTK or streamlit
  (`tests/test_no_gui_in_solver.py`). The command line works with Qt not installed.
- The GUI has no network code and opens only local files (`tests/test_gui_privacy.py`).
- Decisions are kept out of widgets where possible (`panel_model.py`, `gui/logic.py`,
  `project.py`), so they are unit-tested without a window.

## 2. Qt in five ideas

1. **QApplication and the event loop.** `app.py` creates one `QApplication`, shows the window
   and calls `app.exec()`. From then on Qt waits for events (clicks, keys, timers) and calls
   your functions. Never block in a function called by Qt: long work goes to the background worker.
2. **Widgets** are the visible pieces (`QPushButton`, `QComboBox`, `QDockWidget`, ...). They sit in
   layouts (`QVBoxLayout`, `QHBoxLayout`, `QGridLayout`) that size them automatically.
3. **Signals and slots.** A widget *emits a signal* when something happens; any function
   *connected* to it (a slot) is then called:
   ```python
   button.clicked.connect(window.generate_mesh)       # click -> generate_mesh()
   panel.value_changed.connect(window.on_panel_edit)   # our own signal: (name, value)
   ```
   Prefer connecting methods over lambdas for long-lived connections: Qt disconnects a method by
   itself when its object is deleted (a lambda can call a deleted window, which we hit in testing).
4. **QMainWindow** gives the menu bar, toolbars, a central widget and dockable panels
   (`QDockWidget`). Each dock has an `objectName`, so `saveState()`/`restoreState()` remember the
   layout between sessions (stored with the theme and recent projects in an INI file via `QSettings`).
5. **Actions** (`QAction`) are commands with a text, shortcut and tooltip, shared by menus and
   toolbars (`MainWindow.build_actions`).

## 3. The main window and the workflow

`MainWindow` owns the state: `project` (a `Project`), `mesh`, `mesh_checks`, `results` (the run
payload), the `JobRunner` and the undo stack. Pages only display this state and call window
methods (`generate_mesh`, `run_case`, `cancel_job`, `reset_inputs`, `show_properties`, `log`).

- **Pages** (`gui/steps/`): one per workflow step. Each has `refresh()`, called after anything changed.
- **Workflow strip** (`workflow_strip.py`): a chip per step coloured by `Project.status(step)`;
  clicking a chip calls `MainWindow.go_to(step)`. A running job shows its progress and a ✕ (Cancel)
  inside its own chip. It replaces a status bar and a step tree.
- **Docks:** Inputs (the panel of the current step), Properties (clicked cell/boundary), Messages
  (log), Validity checks.

### Adding a step page

1. Write `gui/steps/<name>.py` with a `QWidget` subclass taking `window`, with `refresh()`.
2. Add it to `MainWindow.pages` and to `WORKFLOW` in `project.py` (with its status rule in
   `Project.status`) and `TITLES`/`SHORTCUTS` in `workflow_strip.py`.

## 4. The input panel (zero GUI code per template)

`PanelModel(param_list, step)` turns every `Parameter` of a template into a `WidgetSpec` (kind,
label with unit, tooltip with range, options and which need a missing package, file filter) and
answers `visible(values)` (show_if, nested) and `problems(values)` (the usual value checks).
`InputPanel` draws the specs: number boxes keep exactly what was typed (no silent clamping; the
red message explains), arrow keys/wheel step a value, groups collapse, "?" shows the help.

Each input has a `step` in `schema.toml` (`geometry`, `mesh` or `setup`, default `setup`); the window
makes one panel per step. Changing a value: panel emits `value_changed` → `MainWindow.on_panel_edit`
pushes a `SetInputs` undo command → its `redo()` calls `apply_values`, which updates the project,
every panel, the statuses, and schedules the geometry redraw / automatic re-mesh.

### Units

The window keeps the user's display units (`MainWindow.units`, a `UnitPreferences` of
`aeroflowsim/units.py`, saved in QSettings, chosen in View > Units). `PanelModel(param_list, step,
units)` gives every float input whose SI unit has a quantity (m, Pa, K, kg/s, N, m², m/s) a display
unit: label, range and problem messages are in that unit, `text_to_value` turns typed text into SI and
`display_text` turns SI into text. The panel keeps the exact SI value of an unchanged box, so pressing
Enter or switching units never counts as an edit. Result pages convert only for display
(`logic.readable(..., prefs=...)`, `logic.display_field`, `field_figure(..., prefs)`, the CSV export);
project files, `run.npz`, the command line and the validation report stay SI. Changing units rebuilds
the panels (`MainWindow.set_units`).

Check messages: a check puts its dimensional numbers into the message as `Quantity` objects
(`aeroflowsim/units.py`) with placeholders `{0}`, `{1}` in the text. `CheckResult.message` is the SI text
(command line, `summary.yaml`); `CheckResult.text(prefs)` is what the Validity checks panel shows. The
Geometry Dimensions table and Properties use `geometry_logic.Shown(prefs)` (lengths, areas, volumes in
the length unit cubed); the mesh table and cell Properties use `readable(..., prefs=...)`.

### Gas inputs

An input of type `gas` is drawn as a dropdown (`gui/gas_logic.gas_choices`: built-in gases, the
project's custom gas, "My gases" from the user's library, "New custom gas..."), with a "Custom..." button
for a variant of the chosen gas. The panel asks its `GasHandler` (`MainWindow`'s `ProjectGases`) to copy
a library gas into `<project>/gases/` and to run the custom-gas form (`gui/gas_dialog.py`; checks in
`gas_logic.form_to_toml`). The Details area shows `gas_detail_rows`: every value with its source.
Tools > Gas library shows all gases and makes custom ones without a project.

### Boundary-condition table

An input of type `boundaries` (added to every template with `euler_solver = true`, see
`aeroflowsim/euler/setup.py`, `solver_parameters`) is drawn by `BoundaryTable` in `panel.py`: one framed row per
named boundary (patch) of the current mesh, with a type dropdown, a Default button and the inputs of the
chosen type (`BC_TYPES` in `aeroflowsim/euler/boundary.py`, each input a `Parameter`, so units, ranges and
show_if work as everywhere). The rows are decided without Qt in `gui/boundary_logic.py` (`rows`,
`with_type`, `with_value`, `without`, unit-tested). The panel gets them from its `BoundaryHandler`
(`MainWindow`'s `ProjectBoundaries`), which knows the mesh and the template's `boundary_defaults(params)`.
The stored value holds only the boundaries the user changed; the others follow the defaults, which follow
inputs such as p0 or the free stream (`panel.refresh_boundaries()` after every input change and new mesh).
Every edit is one undoable input change.

## 5. The VTK view

`MeshView` (`vtk_view.py`) holds a `pyvistaqt.QtInteractor`: a VTK render window inside a Qt widget.

- `mesh_to_grid(mesh)` re-packs our face-based `Mesh` (already VTK cell types and node order)
  into a `pv.UnstructuredGrid`; `patch_lines(mesh)` makes the boundary faces lines with patch data.
- 2D view: parallel projection, "2D style" (left drag pans, wheel zooms), `fit()` fits width *and*
  height, `zoom_to_body()` for bodies in a large far field.
- Picking: a click is a press + release without moving. Cells: the cell *containing* the clicked
  point (exact; VTK's cell picker uses a tolerance and returned neighbours on small cells). Boundary
  edges: the edge with the smallest exact distance, within 8 pixels.
- The view needs OpenGL; Qt's "offscreen" platform has none, so GUI tests use a real (or virtual,
  Xvfb) display - see `tests/gui/conftest.py` and the CI workflow.
- Closing a view: always `close_plotter(plotter)` (`vtk_view.py`), never only `plotter.close()`. pyvistaqt keeps
  Python handles to the widget's OpenGL context and its surface; when the window is deleted, PySide does not
  notice that the surface died, and a widget made later at the same address comes back as the old
  `QOffscreenSurface` object, or the program crashes (access violation, e.g. in `app.setStyleSheet`).
  `close_plotter` drops those handles. Every view class needs a `close_view()` (or `close_views()`) that the
  main window's `closeEvent` calls. Test: `tests/gui/test_view_cleanup.py`.

2D results (Results step): the same `MeshView` shows a field per cell (`show_mesh(mesh, values, title,
cmap=..., clim=..., keep_camera=True)`), with room under the drawing for the horizontal colour bar; a click
shows every field of that cell in Properties (`logic.cell_value_rows`). Under it, `figures.wall_figure`
(wall p/p0 against quasi-1D theory, or Cp) and the convergence history.

1D results and plots use matplotlib: `PlotCanvas` (`figures.py`) embeds a `Figure` with its standard
toolbar (zoom, pan, save). `visualise.py` figures (contour, shape view, x-t diagram) are reused unchanged.

## 6. Background jobs

`aeroflowsim/tasks.py` (no GUI code):

- `Worker` starts **one helper process** (`multiprocessing`, "spawn") and keeps it warm, because
  starting Python with numpy/scipy costs ~1.4 s on Windows while a small mesh takes 0.04 s.
- `Worker.submit(Job("mesh" | "run", case_folder, params, out_dir, mesh))` sends a job; the helper
  loads the template itself and calls the same functions as the command line (`case.build_mesh`,
  `engine.run_case`), so GUI, command line and scripts give identical results (tested).
- Messages come back through a queue: stage text, residual batches (every 0.1 s), done/stopped/error.
  A 2D solver calls `progress(iteration, residual, info)`; the batches then also carry the residual of every
  equation, the monitors (thrust, mass flow, Cd, Cl, Cm) and the positivity count, which the Run page plots
  live (`figures.residual_figure`, one small plot per monitor unit). `Job.restart` names the
  `results/run.npz` to carry on from: Run continues the current solution on the same mesh by default
  (`MainWindow.continuation`, `Project.continuation`, mesh fingerprint in `Result.info`), with the iteration
  numbers, residual normalisation, histories and frozen limiter carried on (`euler/solver.py`, `Continuation`);
  *Start from scratch* (`run_from_scratch`) sends no restart.
- **Stop** of a run: a shared flag is seen by the progress callback between two iterations. A 2D run
  (its solver passes `info`) gets `True` back, ends after that iteration and finishes normally with the
  flow of that moment (status "stopped", restartable); the helper then reports the stage "Stopped: saving
  the results ..." and is never terminated while it saves. A 1D run raises `StopRequested` (no results). **Cancel** of a mesh (Gmsh cannot be interrupted) or a run that does not stop
  within 3 s: the helper process is terminated and a new one started.
- `__main__.py` must keep its `if __name__ == "__main__":` guard: "spawn" imports it again in the helper.

`gui/jobs.py` (`JobRunner`) polls the worker with a `QTimer` and emits `started/updated/ended`.
The window takes the project fingerprint when a job is *sent* (the user may keep editing).

## 7. The project file

```
My Nozzle.afsproj/
    project.yaml   format_version, aeroflowsim_version, template, template_fingerprint,
                   created, modified, inputs {name: value}, steps {mesh: {...}, run: {...}}
    geometry/      copied input files (relative paths in inputs)
    mesh/          mesh.npz (exact), mesh.vtu (ParaView), mesh1d.npz (1D templates)
    results/       run.npz (exact results, reopened by the GUI) + fields.csv, residuals.csv,
                   summary.yaml, PNG plots (as the command line writes them)
```

**Status by fingerprints.** A fingerprint is a SHA-256 of everything a product depends on: the
inputs of the relevant steps (geometry → mesh → run), the contents of input files, the template's
`schema.toml` and `case.py` and the AeroFlowSim version. `Project.status(step)` compares the stored
fingerprint of the mesh or run with the current one: ok (green), outdated (amber), none (grey),
error (red, until the inputs change), disabled (mesh-only templates). Undoing a change brings the
old fingerprint back, so the status turns green again without recomputing.

Making a mesh or a run saves the project (the files on disk always match `project.yaml`).

## 8. The geometry workspace

The Geometry step of 2D templates (those whose `case.py` has `workspace_settings`) is a small CAD
program. Its parts, from the bottom up:

| Layer | Module | Qt? |
|---|---|---|
| History, operations, replay | `geometry_model/document.py`, `operations.py` | no |
| CAD kernel (only place calling `gmsh.model.occ`), stable edge ids | `geometry_model/kernel.py` | no |
| Replayed geometry as plain data (vertices, edges, faces, names, regions) | `geometry_model/built.py` | no |
| Import, healing, export; picking; snapping; boundary types and suggestions | `geometry_model/*.py` | no |
| Page logic: fields of each operation, prefilled operations, boundary table, handles | `gui/geometry_logic.py` | no |
| Drawing, picking clicks, drag modes | `gui/geometry_view.py` | yes |
| Forms and dialogs (generated from `FIELDS`) | `gui/geometry_forms.py` | yes |
| The page (tool bar, History / Boundaries / Dimensions tabs, sketch bar) | `gui/steps/geometry.py` | yes |
| Mesher for edited geometry | `workspace_mesh.py` | no |

**Data flow.** The project holds the history in memory (`Project.edited_geometry`, written to
`geometry/history.json` by Save; `None` = not edited, the template's own geometry). The page replays
it (`replay(document, project.replay_context())`) only when the history or the geometry inputs
changed, draws the result and keeps the selection as `(kind, id)` pairs. Every edit builds a NEW
document and calls `window.edit_geometry(document, text)`, which pushes one `SetGeometry` undo
command (old and new history); undo/redo call `window.apply_geometry`.

**Adding an operation.** One class in `geometry_model/operations.py` (`type`, `title`, `DEFAULTS`,
`apply(kernel, context)`), listed in `OPERATIONS`; one `FIELDS` entry in `gui/geometry_logic.py` for
its settings form; a branch in `operation_for()` if it is pre-filled from the selection; a tool bar
entry in `TOOLS`. Name new curves with `kernel.name_edge` (or let `kernel.relabel` match them after a
boolean).

**Templates.** A template joins the workspace with `workspace_settings(params, built)` (its Gmsh
settings) and, for the suggested sizes, `size_inputs(params, built)`. Its own geometry is the
`TemplateShape` operation (and `TemplateEnclosure` for a far field), whose parameters are the
template's geometry inputs. `workspace_mesh.mesh_for()` uses the template's own `build_mesh` while
the history is unedited, so validated meshes never change by accident.

**Meshing jobs.** `Job.geometry` carries the edited history (a dict) to the helper process;
`tasks._mesh_job` calls `mesh_for(case, params, document, folder)` like the command line.

## The 3D geometry workspace and 3D meshes (3D geometry and meshing stage)

**Model (no Qt):** a 3D geometry is a `GeometryDocument` with `dimension = 3` (saved as format 2; 2D documents are
still written exactly as before, format 1). Its operations are in `geometry_model/operations3d.py` (each has
`dimension = 3`; a document refuses operations of the other dimension). `replay()` picks the kernel by the dimension:
`kernel3d.Kernel3D` builds solids in OpenCASCADE (only `kernel.py` and `kernel3d.py` call `gmsh.model.occ` for the
geometry) and `extract()` returns a `built3d.BuiltGeometry3D` (bodies, faces with stable ids and a coarse
triangulation for drawing and picking, edges, names, regions). The face lineage (theory manual 13e) is
`Kernel3D.snapshot()` / `relabel()`; transformations go through `Kernel3D.transformed()`, which moves the lineage
copies too, because OCC renumbers the faces of a moved body.

**Adding a 3D operation** = one class in `operations3d.py` (type, title, DEFAULTS, apply(kernel, context), label the
faces it makes with `kernel.name_face`, the bodies with `kernel.name_body`), listed in `OPERATIONS_3D`, plus a `FIELDS`
entry in `gui/geometry_logic.py` (the dialog and the History form are generated from it) and, for the tool bar, a row
in `BODIES_3D` or `TOOLS_3D`.

**A 3D template** defines `workspace_settings_3d(params, built) -> MeshSettings3D` in its case.py, and its own geometry
with `body_3d(params)` (one 3D operation) and `domain_3d(params)` (an `Enclosure3D`): `template_document(case)` makes
them the steps "Template body" and "Template far field". `workspace_mesh.mesh_for()` sends every mesh of such a
template, edited or not, to `workspace_mesh3d.mesh_3d()`, so the GUI's helper process, the command line and scripts
use the same mesher. See `cases/external_3d`.

**The mesher** (`workspace_mesh3d.py`) runs under the Gmsh lock: replay, `check_3d`, size fields, `generate(2)`, prism
layers (`prism_layers.grow_prisms`, then the walls' surface mesh is replaced by the top of the layers and flat
neighbouring boundaries are meshed again in a temporary Gmsh model), `generate(3)` (Delaunay, one thread: the same
mesh every time), `_arrays` (node tags -> rows; `Mesh.Renumber = 0` keeps Gmsh's node tags valid). The result is the
usual face-based `Mesh` (dim 3, VTK cell types 10 and 13), saved and exported like any mesh (`mesh_io.write_mesh`).

**GUI:** the Geometry step page (`gui/steps/geometry.py`) holds the 2D workspace and, in a `QStackedWidget`, the 3D
page `gui/steps/geometry3d.py` (`Geometry3DPage`); `GeometryPage.refresh()` shows the 3D page for templates with
`workspace_settings_3d`, and `GeometryPage.built` is then the 3D geometry (the window's geometry checks and cell
estimate use it). The 3D view `gui/geometry3d_view.py` (`Geometry3DView`, PyVista trackball) draws the faces from their
triangulation, one PolyData with the cell data "face"; a click uses `vtkCellPicker`, box selection projects the
triangle corners with the camera's composite matrix and asks `geometry_logic.faces_in_rectangle`. Hide / isolate
(`geometry_logic.Visibility`) and the section plane (`geometry_logic.section_plane`, a PyVista clip of the drawing)
are view settings, not history. The Mesh step's `MeshView.show_mesh_3d` draws the boundary faces (`patch_surface`) or,
with a cut, the cells the plane passes through (`gui/logic.cells_cut_by_plane`); `MeshPage` adds the cut controls,
the quality histogram (`figures.quality_histogram_figure`) and *Worst cell* (`gui/logic.worst_cell`).

**Tests:** `tests/test_geometry_3d.py` (model), `tests/test_workspace_mesh3d.py` (mesher, quality, export),
`tests/test_geometry_logic_3d.py` (page logic without Qt), `tests/gui/test_geometry3d_gui.py` (the window: picking, box
selection, hide / isolate / section, booleans, names, undo / redo, reopen, mesh with prism layers, cancel, theme, a 2D
project afterwards), `cases/external_3d/test_case.py`; validation `validation/geometry_3d/`, `validation/mesh_3d/`.

### Sketching on a plane in 3D (3D geometry sketching and mesh import stage)

A 3D sketch is the history step `Sketch3D` (plane + the 2D sketch groups). It is edited in the **2D page itself**, not
in a copy of it: `GeometryPage.start_session(op_id)` sets `self.session = geometry_logic.SketchSession(op_id)`; while
it is set, `refresh()` shows the 2D page with `session.document2d(...)` (a `ReferenceCurves` step "ref" with the
model's edges projected on the plane, ids `ref:r1` ..., drawn grey by `GeometryView`, then one `SketchGroup` per drawn
shape, ids `s1`, `s2` ...), and `commit()` turns the edited 2D history back into the 3D history
(`session.to_3d`) before `window.edit_geometry`, so every sketch edit is one undo step of the 3D geometry. The tool bar
entries that make no sense on a plane are hidden (`_not_in_session`), Del removes sketch curves
(`geometry_logic.delete_sketch_entities`, which renumbers points and constraints), and `model_built` gives the
window's checks the 3D model while the page shows the sketch. Undoing past the sketch's creation ends the session.
The 3D page creates sketches (`Geometry3DPage.new_sketch`: the selected flat face or a principal plane),
opens them again (`edit_sketch`, the History button) and makes solids from them (`add_sketch_solid`). The 3D view draws
`built.sketches` (red lines; construction lines thin).

**Boundary-type table:** an input of type `tag_map` (text `name: type, ...`, checked by `mesh_io.parse_tag_map`) is a
line edit plus *Table...*; the panel asks `tag_handler(name, text)` (the window: the template's
`boundary_tags(params, text)`, rows from `mesh_io.tag_rows`) and shows `dialogs.TagMapDialog`; only the rows the user
changes are written. The 2D and 3D imported meshes share it.

## 3D results (3D Euler solver stage)

- The solver is dimension-generic (`mesh.dim == 3`: 5 equations); `euler/setup.py` builds 3D problems
  (`external_problem` with sideslip, `nozzle_problem_3d`), `euler/forces.py` has `body_forces_3d` and
  `symmetry_planes`. Test meshes without Gmsh: `simple_meshes.box_mesh_3d` (hexahedra, prisms, Kuhn tetrahedra,
  hex-prism, pyramids), `extrude_2d` (one layer, the 2D-consistency check), `revolve_axisymmetric` (3D twin of a 2D
  axisymmetric mesh).
- `post/view3d.py` (no Qt / VTK) makes the triangles of every 3D picture: slices and iso-surfaces by marching
  tetrahedra on the straddling cells only, clips, the mesh edges on a cut.
- 3D results are shown by the SAME Results workspace as 2D results (section "One Results workspace for 2D and 3D"
  below; 3D Results workspace stage). The separate panel `gui/results3d.py` was deleted (15 Nov 2026). The Run
  step needs no 3D code (residual names from `info["equations"]`).
- Autosave: `setup.solve` writes `results/autosave/run.npz` when `extras["autosave"]` is set (Project.run_extras does
  it for 3D meshes); `Project.continuation` prefers it when newer. Memory: `compute.run_memory_estimate`,
  `compute.free_memory_bytes`, check `checks.run_memory` (3D only).

## Robust second order (robust-second-order stage)

- Gradient methods are sparse matrices (`euler/gradients.py`): least squares and face-average Green-Gauss also have
  slot-coefficient Numba kernels (`kernels.gradients`); the vertex-stencil "Green-Gauss (node values)" uses the generic
  CSR kernel `kernels.gradients_csr` (any linear gradient operator works with it).
- `EulerSolver._limit_update` is the per-cell update limit (`Numerics.update_limit`), counted in `limited_updates`.
- `parameters.FINGERPRINT_NEUTRAL`: an input added after projects existed is left out of the fingerprint while it holds
  its old-behaviour value; add every such new solver input there.
- Reproduction set for robustness work: `python tools/robustness_cases.py [cases] '{numerics JSON}'` (worst-cell
  diagnosis); the developer knob `AEROFLOWSIM_NUMERICS` sets Numerics fields that are not inputs.

## Multiple cell zones (full 3D release stage)

- **Data.** `Mesh.cell_zones` = {name: sorted cell ids}; `{}` for one zone (every mesh before this stage), so a one-zone
  mesh keeps the old arrays and writes the old `.npz` (no `zone_names` / `cell_zone` arrays). Helpers: `zone_names`,
  `zone_cells`, `cell_zone_index`, `interfaces`, `interface_faces`; `mesh.remove_zones` drops excluded zones (their
  interface becomes the wall `<zone>_wall`). An interface is just interior faces with owner and neighbour in different
  zones: the solver never looks at zones, so a two-zone mesh solves exactly like the same mesh as one zone (tested).
- **Where zones come from.** Geometry: the Fluid zones operation (`operations.FluidZones`, `operations3d.FluidZones3D`)
  calls `Kernel.fragment` / `Kernel3D.fragment` (OCC Fragment; the LAST body wins on overlaps) and stores the zone name
  in `FaceMeta.zone` / `BodyMeta.zone` (booleans keep it). The meshers give each Gmsh entity's cells its zone
  (`workspace_mesh3d.with_zones`; layers take the zone they touch). Without any zone name set the old code path runs
  (same cell order). Files: Gmsh physical surfaces / volumes, SU2 NZONE / IZONE (points merged at the interface by
  `mesh_io._merge_zones`), CGNS one Zone_t per zone, Fluent cell zones (sections 12 / 45).
- **Results.** Multi-zone runs store `series["interface_faces"]` and `series["interface_flux"]` (flux x area,
  owner -> neighbour, from `EulerSolver.face_flux` of the final residual evaluation); `post.integrals.zone_balance`,
  the region type `{"type": "zone", "name": ...}` (volume integrals and start patches), the derived field `zone`.
- **Per-zone settings now:** name, cell size (Gmsh Constant field), excluded, initial condition. Per-zone physics
  (porous media, sources, frames) is later: it would be a per-cell source term selected by `cell_zone_index()`.
- **Hidden inputs.** A template may define `hidden_inputs(params, mesh) -> set` (e.g. external_3d hides the free stream
  of an internal flow); `case.get_hidden_inputs` and `PanelModel.hidden`; values stay, only the rows hide.

## 9. Tests

- `tests/test_panel_model.py`, `tests/test_gui_logic.py`, `tests/test_project.py`,
  `tests/test_tasks.py`, `tests/test_geometry_*.py`, `tests/test_workspace_mesh.py`: no window.
- `tests/gui/` (pytest-qt): the panel, the job runner and the main window driven like a user
  (mesh, click a cell, automatic re-mesh, undo/redo, run and reopen, cancel, theme; geometry
  workspace: click, name, undo, sketch, every tool, import -> name -> refine -> mesh).
  Preferences go to a temporary INI file, never the user's own.
  pytest-qt only calls `deleteLater()` on a test's windows; the autouse fixture `delete_closed_widgets` in
  `tests/gui/conftest.py` really deletes them at the end of the test, so no window lives on into later tests.

Run them all: `.venv\Scripts\python.exe -m pytest` (test windows appear briefly on Windows).

## Solver speed: Numba kernels and threads (Speed stage (Numba))

- `aeroflowsim/compute.py` holds two settings: backend (`auto` / `numba` / `numpy`; env `AEROFLOWSIM_BACKEND`) and
  threads (`None` = physical cores - 1, at most 16; env `AEROFLOWSIM_THREADS`). The CLI sets them with `--backend`
  and `--threads`; the GUI stores the thread count under `solver/threads` (Tools > Preferences,
  `gui/preferences_dialog.py`) and sends it with every run `Job` (`tasks.py`), so the helper process uses it from the
  next run on. It is a computer setting, not a project input: it never changes a fingerprint.
- `EulerSolver._choose_backend()` imports `euler/kernels.py` (and so Numba) only when the first solver is built;
  `_residual_numba()` is the kernel version of `residual()`. Missing Numba or a gas model without kernels: the NumPy
  path runs and `solver.backend_note` says why (shown by the command line, stored in the run info).
- Run info records `backend`, `threads`, `backend_note` (Run banner, report, `print_report`).
- **Kernel rules (GPU-ready):** a kernel is a pure function of flat arrays and numbers; outputs are passed in
  (allocated once in `KernelData`); no allocation, Python objects or global state inside loops; each `prange`
  iteration writes only its own cell or face (face sums by gather), so results never depend on the thread count.
- Compilation: `cache=True`, compiled at first use (about 20-40 s once per machine), then loaded from
  `__pycache__`. If no cache folder is writable, `kernels.CACHE` is False and the kernels compile in memory at each
  start. The installer collects `numba` and `llvmlite` (`tools/build_installer.py`).
- Timing: `python tools/timing.py` (table), `--profile`, `--threads-table`; results in `validation/timing.md`.

## Post-processing (`aeroflowsim/post/`, post-processing and alpha release stage)

All post-processing logic lives in `aeroflowsim/post/` and imports neither Qt nor VTK, so the command line
(`report`, `export`, `snapshot`), scripts, the automatic report and the GUI share it. The GUI only draws.

| Module | Role |
|---|---|
| `solution.py` | `Solution`: mesh + cell fields + gas + boundary conditions of one result; geometry, gradients, boundary face values and the solver's stored boundary fluxes, all computed once (cached) |
| `fields.py` | derived fields (`_DERIVED` table + `_compute`), custom formulas (ast whitelist, unit algebra), node values |
| `sampling.py` | point location, linear reconstruction, line cutting (one piece per cell), interpolation onto another mesh |
| `surfaces.py` | `Surface` (stored definition) -> `SurfaceData` (segments on the current mesh) |
| `surfaces3d.py` | 3D: `Surface` -> `SurfaceData3D` (triangles), seed points, the cut of a surface by a plane |
| `view3d.py` | 3D: marching tetrahedra, clipping, mesh edges of a cut (`EdgeSurface`) |
| `streamlines.py` | 3D: streamlines by RK4 through the face-based mesh |
| `integrals.py` | surface / volume operations, flux balance, forces and moments |
| `definitions.py` | report definitions, `MonitorEvaluator` (during the run), `ReportFileWriter` (CSV) |
| `xy.py`, `pictures.py` | matplotlib figures (paper style) |
| `snapshots.py`, `compare.py`, `export.py`, `report.py` | snapshots, differences, files, HTML / PDF report |
| `animation.py` | flow animation: `FrameRecorder` (used by the solver), `Animation`, `results/animation.npz`, `Playback` (play / step / loop logic), GIF / MP4 export |

### One Results workspace for 2D and 3D (3D Results workspace stage)

There is one page (`gui/steps/results.py`), one set of panels (`gui/post_panels.py`), one view class
(`gui/flow_view.py`) and one `Scene` (`gui/results_logic.py`). The dimension is decided in four places only:

| Layer | 2D | 3D | Where the switch is |
|---|---|---|---|
| surface on a mesh | `SurfaceData` (segments) | `surfaces3d.SurfaceData3D` (triangles with cell, normal, area) | `surfaces.evaluate_surface` (`sol.mesh.dim`) |
| numbers | 2-point Gauss on segments, `cut_line`, `locate` | one-point rule on triangles, `cut_line_3d`, `locate_3d`, `streamlines.trace` | `integrals.surface_integral`, `sampling.locate / cut_line / values_at`, `xy.curves` |
| what a picture is | `SceneData`: the whole mesh | `SceneData3D`: a list of `Part`s (boundaries + visible planes / iso-surfaces / clips), outline, markers, arrows, streamlines, mirror planes | `results_logic.prepare` -> `prepare_3d` |
| drawing and mouse | `FlowView.draw` (flat camera, world x-y under the cursor) | `FlowView._draw_3d` (trackball, `pick_point` = the point on the surface under the cursor, signal `picked3d(what, payload)`) | `FlowView.three_d` |

Rules that keep it one workspace:

* A panel never has a 3D twin. It shows or hides rows (`QFormLayout.setRowVisible`) in its `fill()` from
  `_Base.three_d`: Display (boundaries shown, opacity, cloud radius; no revolved view), Surfaces (3D types, third
  coordinate, normal, "Plane by one click"), Reports (z-momentum, sphere region, 3D forces), XY plot (cut plane).
* A 3D-only Scene key (`patches`, `opacity`, `stream_radius`) lives in the same dataclass and is ignored in 2D, so
  saved scenes of both kinds use one format. `patches = None` means "the walls" and follows a re-mesh.
* A surface is stored as GEOMETRY (`Surface.to_dict`), never as cells: it is evaluated again on every solution
  (cache per `Solution`), so a new run and a new mesh need no extra code.
* A point of a 3D surface is a blend of two mesh nodes (`view3d.EdgeSurface`), so recolouring by another field or
  another animation frame costs one array operation. `Solution.with_fields` (frames, differences) shares everything
  that depends only on the mesh; never build per-frame geometry.
* A click in a 3D view is a point ON a drawn surface (`FlowView.pick_point`, `vtkCellPicker` over `part_actors`); the
  page turns it into a probe, point, line, plane or seed in `ResultsPage._picked3d`. Hover uses the same pick, after
  the mouse has rested 150 ms (a pick per mouse move would slow rotating a large model).
* 3D animations are saved from the live view (`AnimationPanel.view_images`); `post.animation.export_animation`
  (command line, no VTK) draws the plane through the middle of the walls.

Adding a 3D surface type: a constructor and `to_dict` keys in `surfaces.Surface`, a branch in
`surfaces3d.evaluate_surface_3d` returning a `SurfaceData3D`, a label in `TYPE_LABELS_3D`, the rows in
`SurfaceDialog._shape`. Reports, XY plots, seeds and the view then work without further code.

Tests: `tests/test_post3d.py` (numbers on box meshes of every cell type), `tests/gui/test_post3d_gui.py` (one test
per row of the audit's section 2, plus reopen / run again / re-mesh).

GUI side: `gui/results_logic.py` (Scene and the arrays to draw, no Qt), `gui/flow_view.py` (VTK drawing, linked
views), `gui/post_panels.py` (the six panels), `gui/steps/results.py` (the page that owns the Solution).
Project settings are stored in `project.yaml` under `surfaces`, `report_definitions`, `custom_fields`, `scenes`,
`xy_plots`, `init_patches`, `interpolate_new_mesh` (`Project.post`, `Project.set_post`). A run receives them
through `run_case(..., extras=project.run_extras(mesh))`; `aeroflowsim/euler/setup.py` reads them from the context
variable `RUN_EXTRAS` (monitors, patches, interpolation).

**Flow animation:** `EulerSolver.solve(..., recorder=)` hands a `post.animation.FrameRecorder` the initial state,
every accepted state it asks for (`due(it)`; the state is already computed, so recording costs only a float32 copy)
and the final state; a CFL back-off calls `rewind(good_it)`. `euler/setup.solve` builds the recorder from
`extras["animation"]` (the project's `post["animation"]` = `{"record", "every"}`; no extras = no recording, so scripts
and the validation suite are unchanged) and the earlier frames of a continued run (`Continuation.animation`, loaded by
`result_io.continuation_data`). The frames travel as `Result.animation`; `result_io.save_run` writes
`results/animation.npz` or removes a stale one, so the frames share the run's fingerprint (out of date together). The
settings are post-processing settings, not template inputs, so changing them never marks results out of date. GUI:
`gui/animation_panel.py` (`PlaybackBar` with a QTimer driving `Playback`; `AnimationPanel`); `ResultsPage.view_solution`
returns the frame's Solution while the Animation tab is open, and `draw_view` swaps in the range over all frames.

**How to add a derived field:** add a line to `_DERIVED` in `post/fields.py` (label, unit, group) and its formula
in `_compute`; add a test with a field whose value is known (e.g. a linear or solid-body field). It then appears in
every field list, the report, the exports and the formulas.

**How to add a surface type:** add it to `TYPES` / `TYPE_LABELS` in `post/surfaces.py`, store its parameters in
`Surface` (`to_dict` / `from_dict`), build its segments in `evaluate_surface`, and add its inputs to
`SurfaceDialog` in `gui/post_panels.py`. Integrals, XY plots and report definitions then work on it unchanged.

**How to add a report section:** in `post/report.py` add the title to `SECTIONS` and a block in `build()` using
`d.section`, `d.text`, `d.table`, `d.figure`; `tests/test_report.py` checks that every section is present.

**Validation sets:** a `validate.py` calls `validation.common.is_quick()` to choose its coarse meshes for the quick
set (CI on every push, under 10 minutes); a reference may have `tolerance_percent_quick`. `run_all.py --quick` writes
`report_quick.md`; the full set writes `report.md`.

## The AI connector (`aeroflowsim/api.py`, `aeroflowsim/connector/`, AI connector stage)

**Layers.** `api.Api` holds the tools: each is a method marked `@tool`, takes JSON-able arguments and returns a dict.
`Api.call(name, **arguments)` is the only entry the server uses: it turns refusals (`ToolError`, `SandboxError`,
`ValueError`, ...) into `{"ok": false, "error": ...}` and appends the call to the project's `ai_log.jsonl`.
`connector/server.py` registers every name in `api.TOOLS` with the method's docstring as the description the AI reads
(no per-tool code there), plus three read-only resources. `gui/connector_page.py` only stores settings and shows
snippets; its Test button runs `connector/selftest.py` in another process, so the GUI never imports `mcp`.

**Adding a tool.**
1. Write a method on `Api` with `@tool`, type hints on every argument (they become the JSON schema) and a docstring
   that tells an AI what it does and when to use it. Return a small dict (result lines, not logs).
2. Go through the rules in the module docstring: paths only via `self.workspace` (`path`, `existing_project`), inputs
   only via `set_inputs`, never delete or overwrite (`_unique` for new files), refuse while the project runs
   (`_not_running`), wrap text read from files in `untrusted(...)`, and add it to `server.READ_ONLY` if it changes
   nothing.
3. Add it to the tool table of `integrations/claude/skills/aeroflowsim/reference.md` (a test checks that every tool is
   there) and, if it changes the workflow, to `SKILL.md`.
4. Tests: a call in `tests/test_api.py` (including a refusal), and the per-template flow in `tests/test_mcp_server.py`
   if every template should use it.

**New templates and inputs** need nothing here: tools read `schema.toml` through `find_cases` / `Case.parameters()`;
`tests/test_mcp_server.py` discovers templates from `cases/`, and `tests/test_integrations.py` fails until the new
template has a row in the skill's chooser table.

## The AI chat (`aeroflowsim/chat/`, `gui/chat_window.py`, AI chat stage)

**Layers.** `chat/` has no Qt. `ChatSession` (session.py) is the conversation: `send(text)` and `act(name, args)` (a
button) return the new `Message`s (role, kind, data), which `store.ChatLog` appends to `<project>/chat.jsonl`. The
session never touches Qt, files of the GUI or the job runner directly: it calls a **Host** (`create_project`,
`apply_inputs`, `start_run`, `stop`, `cancel`, `show_workbench`, `new_chat`, `open_path`, `read_intent`).
`HeadlessHost` (session.py) runs everything synchronously for tests and scripts; `GuiHost` (gui/chat_window.py) is
the main window: the SAME `Project`, `JobRunner` and undo stack as the workbench, so a chat and the workbench never
need synchronising. Each message passes through a brain (`brains.py`) into one intent form (`intent.py`), which
`intent.review` checks (theory manual 15c) before anything is used. Answers are built by `answers.py` and `trust.py`
from the results only.

**Drawing.** `gui/chat_logic.py` turns a Message into a `CardView` (title, lines, table rows, buttons, picture path,
level) with one function per kind in `_MAKERS` (`text`, `question`, `plan`, `progress`, `result`, `trust`,
`picture`, `compare`, `file`, `docs`, `series`, `validation`; unknown kinds are drawn as text) and builds the sidebar rows; `ChatPage` only draws CardViews (`Card.fit` gives a card
a fixed width and the height its wrapped text needs). A new card kind = one view function + a test in
`tests/test_chat.py::test_every_card_of_a_chat_has_a_view`.

**A new template in the chat needs no code.** Add `cases/<t>/chat.toml`:

```toml
[chat]
words = ["nozzle", "thruster", "quick"]   # lower-case words that name the template in a message
note = "Quick estimate in seconds: ..."  # one line under its button
```

Everything else comes from `schema.toml` and the template's results: the inputs the chat asks for
(`catalogue.key_inputs`: shown setup inputs of type float/int/gas/choice outside technical groups and the mesh step;
geometry numbers stay defaults and are listed on the plan), the form widgets (`panel_model`), units, the pictures
(`answers.available_pictures`: what the result holds), the key numbers and their words (`catalogue.NUMBER_WORDS`,
generic prefixes such as "thrust" -> `F_`), the finer mesh (`session.finer_mesh_inputs`: a size preset, a cell count
or cell sizes of the mesh step) and the validation rows (sections of `validation/report.md` naming the template).
`chat.toml` is deliberately NOT part of `schema.toml`: schema.toml is in the template fingerprint, so editing chat
words there would mark every project of the template out of date. Test: `test_a_new_template_with_a_chat_file_reaches_the_chat_without_code`
writes a temporary template with a chat.toml and a new input and runs a chat on it.

**The brain in the GUI.** `GuiHost.read_intent` reads a local model's answer in a thread with a local event loop, so
the window stays live and the "Reading..." card has Cancel (raises `BrainCancelled`; the session reads the message in
guided mode instead). The brain is warmed up in a thread when the chat opens. `brains.make_brain(settings)` picks it
from the assistant settings (Tools > Set up local AI, `gui/local_ai_dialog.py`, writes them).

**Series** (`ChatSession._series_next`, `answers.series_table`). `self.series` = {field, label, values, texts, runs,
active}, restored from the last plan card's `series` on `open()`. Run on a series plan applies nothing new (the first
value is already set), marks it active and starts run 1 (`fresh`). `job_ended` -> `_finished` (result card, the
record gets `series`) -> `_series_next`: apply the next value, then `host.later(go)` starts the next run once the job
has fully ended (`HeadlessHost` at once, recursively; `GuiHost` with `QTimer.singleShot(0)`). A stopped 2D run, a
cancel or a failure ends the series (`_series_ended`, button "Continue the series"); a reopened chat never resumes a
series by itself. After the last run: one `series` card, a picture per run, one trust panel.

**Plan = run.** `_plan` stores the card's values in `plan_values`; `_run` compares them with the project's values and
shows a new card when they differ. `_wall_layers()` runs after every input change: a viscous model without inflation
layers gets `smart_rules.wall_layers` (rows with source "smart rule").

**Pictures and the Results panel.** A contour card carries `scene` (a `results_logic.Scene` dict) and `zoom`;
`answers.picture(..., scene, zoom)` draws it off-screen framed by `post_commands.zoom_box`, and `Host.post(command)`
shows it live. `post_commands.parse(text, fields)` turns words into a command, `apply(scene, cmd)` gives the new Scene
(the next picture keeps the last card's settings, as the workbench does). In the GUI `ChatPage.show_post` puts the
Scene in view 1 of the chat's **Results panel**, which is a second `ResultsPage(window)` made on first use
(`results_panel()`): the same panels, views, plots, export and report as the workbench, reading the same
`window.results`; it is refreshed when a job ends and follows the theme in `rebuild()`. Do not reparent the
workbench's own Results page into the chat: VTK views do not survive a change of parent window reliably.

**Part 2 pieces.** `chat/attach.py` (files: mesh boundary rows, enclosure, edge rows preset by position;
`geometry_model/project_import.py` is the import shared with `api.import_geometry`), `chat/explain.py` (explanation
templates), `brains.OnlineBrain` (the assistant's online provider through `OnlineProvider.ask`: network code stays in
`assistant/`), `plan.estimate` (dim, memory, `costly`), `answers.series_points` / `xy_picture` (the sweep plot),
`answers._picture_3d`. GUI: `ChatPage.pick_file`, `dragEnterEvent` / `dropEvent`, `attach`; `gui/app.wants_local_ai_setup`
reads the installer's first-start flag (`[first_start] setup_local_ai` in the settings INI).

**Rules.** No numbers from a model in any answer (tested with a fake model). No network code here: the local brain
uses `assistant/local.py`, Set up local AI uses `assistant/local_setup.py`, both through `assistant/net.py`
(CLAUDE.md rule 12, `tests/test_assistant.py`). The workbench start imports neither `chat` nor `assistant`
(tested).
