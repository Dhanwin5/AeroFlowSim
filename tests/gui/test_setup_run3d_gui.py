# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Walk-throughs of the Setup and Run steps on SMALL 3D projects, as a user does them (audit_3d_vs_2d.md, section 5):
open -> mesh -> Setup (boundary-condition table, free stream with sideslip, numerics) -> Run -> Stop (the flow of
that moment is kept) -> Run again (continues, the iteration count goes on) -> change an input (needs update, old
result labelled out of date) -> re-mesh -> run from the previous solution interpolated onto the new mesh -> save,
close, reopen -> undo / redo of a Setup input.

Two templates: external_3d (a sphere, half domain, coarse) and imported_mesh (a small 3D box written as a Fluent
ASCII file by the test-only writer of tests/test_fluent3d.py). Every assertion checks something the user sees:
the workflow strip's chips, the Run step's button and banner, the Results step's banner, iteration numbers,
messages, validity checks. Runs are tiny (a few thousand cells, at most a few hundred iterations)."""

import pytest

pytest.importorskip("gmsh")

from PySide6.QtWidgets import QMessageBox  # noqa: E402

from aeroflowsim.euler.setup import INTERPOLATED  # noqa: E402
from aeroflowsim.gui.boundary_logic import with_type, with_value  # noqa: E402
from aeroflowsim.project import Project  # noqa: E402

from .test_geometry3d_gui import COARSE, _wait_job, window  # noqa: E402,F401

# Only Stop may end these runs: no iteration limit, and a residual tolerance they never reach (the smallest allowed).
# With the default 1e-6 the coarse run could converge before a Stop pressed after 30 iterations arrived, when the GUI
# fell behind the helper process on a busy computer (full test run of 4 Dec 2026: status "converged", not "stopped").
SPHERE = {**COARSE, "half_domain": True, "mach": 3.0, "max_iter": 1_000_000, "tol": 1e-15}


def _chips(window):
    """What the workflow strip shows: {step: status colour name}."""
    return {step: chip.status for step, chip in window.strip.chips.items()}


def _messages(window):
    return window.messages.toPlainText()


def _row(table, name):
    return next(r for r in table.rows if r.name == name)


def _type_in(window, name, text):
    """Type a value into an input (whichever step's panel holds it) and press Enter (the GUI's default units)."""
    editor = next(panel.rows[name] for panel in window.panels.values() if name in panel.rows).editor
    editor.setText(text)
    editor.editingFinished.emit()


def _run_and_stop(qtbot, window, at_least):
    """Press Run, wait until the Run step shows `at_least` new iterations, press Stop; return the iterations seen."""
    window.run_case()
    qtbot.waitUntil(lambda: window.runner.task is not None and window.runner.task.job.kind == "run"
                    and len(window.runner.task.iterations) >= at_least, timeout=120_000)
    first = window.runner.task.iterations[0]
    window.cancel_job()                                  # the Stop button of the Run step
    _wait_job(qtbot, window)
    return first


def test_3d_external_setup_run_stop_continue_change_remesh_reopen_undo(qtbot, window, tmp_path):  # noqa: F811
    project = Project.create("external_3d", tmp_path / "sphere.afsproj", values=SPHERE)
    window.load_project(project)
    _wait_job(qtbot, window)
    window.generate_mesh()
    _wait_job(qtbot, window)
    assert window.mesh is not None and window.mesh.dim == 3
    assert _chips(window)["mesh"] == "ok" and _chips(window)["run"] == "none"
    cells = window.mesh.n_cells
    assert f"Mesh ready: {cells:,} cells" in _messages(window)

    # --- Setup: the boundary table lists the 3D mesh's patches with their defaults
    window.go_to("setup")
    table = window.panels["setup"].rows["boundaries"].editor
    assert sorted(r.name for r in table.rows) == ["farfield", "symmetry", "wall"]
    far = _row(table, "farfield")
    assert far.condition.type == "far_field" and far.condition.values["mach"] == 3.0 and not far.changed
    # the far-field default follows the free-stream Mach number until the user edits the row itself
    _type_in(window, "mach", "2.5")
    assert project.values["mach"] == 2.5 and _row(table, "farfield").condition.values["mach"] == 2.5
    # an edit in the table is marked as changed and is undoable
    table._edit(with_value(table.table, _row(table, "farfield"), "p", 80_000.0))
    assert project.values["boundaries"]["farfield"]["p"] == 80_000.0 and _row(table, "farfield").changed
    window.undo.undo()
    assert project.values["boundaries"] == {} and not _row(table, "farfield").changed
    table._edit(with_type(table.table, _row(table, "wall"), "symmetry"))       # a wrong type, then undone
    assert _row(table, "wall").condition.type == "symmetry"
    window.undo.undo()
    assert _row(table, "wall").condition.type == "slip_wall"
    # free stream with sideslip: the half domain (plane y = 0) allows it (flow towards +z stays in the plane) ...
    _type_in(window, "beta", "4")
    assert project.values["beta"] == 4.0
    assert not [c for c in window.setup_checks() if c.level == "error"]
    # ... but an angle of attack would cross the symmetry plane: refused before the run, with the reason
    _type_in(window, "alpha", "5")
    errors = [c for c in window.setup_checks() if c.level == "error"]
    assert [c.name for c in errors] == ["Free stream and symmetry plane"] and "'symmetry'" in errors[0].message
    window.run_case()
    assert not window.runner.busy and window.current_step == "setup" and window.results is None
    window.undo.undo()                                   # back to 0 degrees
    assert project.values["alpha"] == 0.0 and not [c for c in window.setup_checks() if c.level == "error"]
    # numerics
    _type_in(window, "cfl", "0.6")
    assert project.values["cfl"] == 0.6

    # --- Run, then Stop: the flow of that moment is kept, labelled "stopped" (not converged)
    assert _run_and_stop(qtbot, window, 30) == 1
    result = window.results["result"]
    stopped_at = result.iterations
    assert result.info["status"] == "stopped" and not result.converged and stopped_at >= 30
    assert result.info["boundaries"]["farfield"]["sideslip"] == 4.0               # the sideslip reached the solver
    assert _chips(window)["run"] == "ok" and _chips(window)["results"] == "ok"
    window.go_to("run")
    run = window.pages["run"]
    assert f"Stopped by you after {stopped_at:,} iterations" in run.banner.text()
    assert run.run_button.text() == f"Continue (from iteration {stopped_at + 1:,})" and run.fresh_button.isVisible()

    # --- Run again: it continues from the stopped result, the count goes on
    assert _run_and_stop(qtbot, window, 20) == stopped_at + 1
    again = window.results["result"]
    assert again.info["continued_from"] == stopped_at and again.iterations >= stopped_at + 20
    assert again.residuals[:stopped_at] == result.residuals
    assert f"Run continued from iteration {stopped_at + 1:,}" in _messages(window)
    done = again.iterations

    # --- Change a Setup input: run and results need update, the old result is labelled out of date
    _type_in(window, "mach", "2.8")
    assert _chips(window)["run"] == "outdated" and _chips(window)["results"] == "outdated"
    assert _chips(window)["mesh"] == "ok"                 # a free-stream input does not touch the mesh
    window.go_to("results")
    assert "OUT OF DATE" in window.pages["results"].banner.text()
    window.go_to("run")
    assert "The inputs changed since the last run" in run.banner.text()
    assert run.run_button.text() == f"Continue (from iteration {done + 1:,})"

    # --- Re-mesh (a finer surface): the mesh is rebuilt, the run offers the interpolated previous solution
    _type_in(window, "surface_size", "0.12")            # cell size on the body / reference length
    assert project.values["surface_size"] == pytest.approx(0.12)
    assert _chips(window)["mesh"] == "outdated"
    qtbot.waitUntil(lambda: window.runner.busy or _chips(window)["mesh"] == "ok", timeout=30_000)  # automatic re-mesh
    _wait_job(qtbot, window)
    if _chips(window)["mesh"] != "ok":
        window.generate_mesh()
        _wait_job(qtbot, window)
    assert _chips(window)["mesh"] == "ok" and window.mesh.n_cells != cells
    window.go_to("run")
    assert "The mesh has changed since the last run" in run.banner.text() and run.run_button.text() == "Run"
    _type_in(window, "max_iter", "60")
    window.run_case()
    _wait_job(qtbot, window)
    assert "interpolated onto the new mesh" in _messages(window)
    fresh = window.results["result"]
    assert not fresh.info["continued_from"] and fresh.info["first_iteration"] == 1 and fresh.iterations == 60
    assert fresh.info["initialisation"] == INTERPOLATED          # a new run on the new mesh, numbered from 1
    assert _chips(window)["run"] == "ok" and _chips(window)["results"] == "ok"
    window.go_to("results")
    assert "OUT OF DATE" not in window.pages["results"].banner.text()

    # --- Save, close, reopen: the result comes back, current, with the same iteration count
    window.save()
    window.close_project(ask=False)
    window.load_project(Project.open(tmp_path / "sphere.afsproj"))
    assert window.results is not None and window.results["result"].iterations == 60
    assert _chips(window) == {"geometry": "ok", "mesh": "ok", "setup": "ok", "run": "ok", "results": "ok"}
    assert window.project.values["beta"] == 4.0 and window.project.values["cfl"] == 0.6
    window.go_to("run")
    assert window.pages["run"].run_button.text() == "Continue (from iteration 61)"

    # --- Undo / redo of a Setup input after reopening: status follows
    _type_in(window, "beta", "0")
    assert _chips(window)["run"] == "outdated"
    window.undo.undo()
    assert window.project.values["beta"] == 4.0 and window.panels["setup"].rows["beta"].editor.text() == "4"
    assert _chips(window)["run"] == "ok" and _chips(window)["results"] == "ok"
    window.undo.redo()
    assert window.project.values["beta"] == 0.0 and _chips(window)["run"] == "outdated"


def test_quarter_domain_refuses_a_sideslip(qtbot, window, tmp_path, monkeypatch):  # noqa: F811
    """With a quarter domain (planes y = 0 and z = 0) a sideslip crosses the plane z = 0: refused with the reason."""
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]) or QMessageBox.Ok)
    project = Project.create("external_3d", tmp_path / "q.afsproj",
                             values={**SPHERE, "quarter_domain": True, "beta": 3.0})
    window.load_project(project)
    _wait_job(qtbot, window)
    window.run_case()                                    # makes the mesh first, then refuses to start the run
    _wait_job(qtbot, window)
    assert window.mesh is not None and window.results is None and not window.runner.busy
    assert window.current_step == "setup" and _chips(window)["run"] == "none"
    assert warnings and "crosses symmetry plane" in warnings[-1] and "sideslip 3°" in warnings[-1]
    assert "Free stream and symmetry plane" in _messages(window)


def test_3d_imported_fluent_mesh_setup_run_stop_continue_reopen(qtbot, window, tmp_path):  # noqa: F811
    from aeroflowsim.simple_meshes import box_mesh_3d

    from ..test_fluent3d import write_fluent_3d
    box = box_mesh_3d(4, "hexahedra", hi=(0.4, 0.1, 0.1),
                      kinds={"xmin": "inlet", "xmax": "outlet", "ymin": "wall", "ymax": "wall",
                             "zmin": "symmetry", "zmax": "symmetry"})
    path = write_fluent_3d(box, tmp_path / "duct.msh")
    project = Project.create("imported_mesh", tmp_path / "duct.afsproj",
                             values={"mesh_file": str(path), "length_unit": "m", "boundary_map": "",
                                     "mach": 2.0, "max_iter": 1_000_000})
    window.load_project(project)
    _wait_job(qtbot, window)
    window.generate_mesh()
    _wait_job(qtbot, window)
    assert window.mesh is not None and window.mesh.dim == 3 and window.mesh.n_cells == box.n_cells
    assert _chips(window)["mesh"] == "ok"

    # Setup: the table lists the file's zones with the types from the Fluent zone types
    table = window.panels["setup"].rows["boundaries"].editor
    kinds = {r.name: r.kind for r in table.rows}
    assert kinds == {"xmin": "inlet", "xmax": "outlet", "ymin": "wall", "ymax": "wall",
                     "zmin": "symmetry", "zmax": "symmetry"}
    # a supersonic duct: supersonic inlet and outlet (the user's choice in the table)
    table._edit(with_type(table.table, _row(table, "xmin"), "supersonic_inlet"))
    table._edit(with_type(table.table, _row(table, "xmax"), "supersonic_outlet"))
    assert _row(table, "xmin").condition.type == "supersonic_inlet" and _row(table, "xmin").changed
    assert _row(table, "xmax").condition.type == "supersonic_outlet"
    assert not [c for c in window.setup_checks() if c.level == "error"]

    # Run, Stop, Continue
    assert _run_and_stop(qtbot, window, 20) == 1
    stopped_at = window.results["result"].iterations
    assert window.results["result"].info["status"] == "stopped" and _chips(window)["results"] == "ok"
    window.go_to("run")
    assert window.pages["run"].run_button.text() == f"Continue (from iteration {stopped_at + 1:,})"
    assert _run_and_stop(qtbot, window, 10) == stopped_at + 1
    done = window.results["result"].iterations
    assert window.results["result"].info["continued_from"] == stopped_at

    # Change an input, then undo it: out of date, then current again
    _type_in(window, "mach", "2.2")
    assert _chips(window)["run"] == "outdated"
    window.go_to("results")
    assert "OUT OF DATE" in window.pages["results"].banner.text()
    window.undo.undo()
    assert project.values["mach"] == 2.0 and _chips(window)["run"] == "ok"
    window.go_to("results")
    assert "OUT OF DATE" not in window.pages["results"].banner.text()

    # Save, close, reopen
    window.save()
    window.close_project(ask=False)
    window.load_project(Project.open(tmp_path / "duct.afsproj"))
    assert window.results["result"].iterations == done and window.mesh.dim == 3
    assert _chips(window)["run"] == "ok" and _chips(window)["results"] == "ok"
    table = window.panels["setup"].rows["boundaries"].editor
    assert _row(table, "xmin").condition.type == "supersonic_inlet" and _row(table, "xmin").changed
