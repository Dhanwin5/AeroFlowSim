# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The 3D run from the GUI: mesh, run, the Results workspace on the 3D result (the same workspace as 2D; its tools are
tested in test_post3d_gui.py), continue the run (numbering carries on), reopen the project (results still current),
export .vtu / CSV."""

import pytest

pytest.importorskip("gmsh")

from aeroflowsim.project import Project  # noqa: E402

from .test_geometry3d_gui import COARSE, _wait_job, window  # noqa: E402,F401

RUN = {**COARSE, "half_domain": True, "quarter_domain": True, "mach": 3.0, "max_iter": 25}


def test_3d_run_results_continue_and_reopen(qtbot, window, tmp_path):  # noqa: F811
    project = Project.create("external_3d", tmp_path / "sphere.afsproj", values=RUN)
    window.load_project(project)
    window.run_case()
    _wait_job(qtbot, window)                       # the mesh
    _wait_job(qtbot, window)                       # the run that follows it
    assert window.results is not None and window.mesh.dim == 3
    first = window.results["result"].iterations
    assert first == 25
    window.go_to("results")
    page = window.pages["results"]
    page.refresh()
    assert page.post_area.isVisible() and not hasattr(page, "panel3d")       # the 2D workspace, not a 3D panel
    sol = page.solution()
    view = page.grid.views[0]
    assert sol is not None and sol.mesh.dim == 3
    if view.plotter.ren_win.GetSize()[0]:                    # with OpenGL: the walls are drawn, coloured by Mach number
        assert view.three_d and [p.kind for p in view.data.parts] == ["boundary"]
    page.probe(-0.08, 0.02, 0.02)
    # continue: Run again carries on from iteration 25 up to the raised maximum
    project.values["max_iter"] = 40
    window.run_case()
    _wait_job(qtbot, window)
    assert window.results["result"].iterations == 40
    assert window.results["result"].info["continued_from"] == 25
    page.refresh()
    assert page.solution() is not sol                        # the workspace shows the new result
    sol = page.solution()
    # export
    from aeroflowsim.post.export import fields_csv, fields_vtu
    fields_vtu(sol, tmp_path / "r.vtu")
    text = fields_csv(sol, tmp_path / "r.csv").read_text(encoding="utf-8")
    assert "z [m]" in text and "w [" in text
    # reopen: the result is still current
    window.save_project() if hasattr(window, "save_project") else project.save()
    again = Project.open(tmp_path / "sphere.afsproj")
    assert again.status("results") == "ok"
    # report definitions on the 3D result: a force report equals the solver's own drag coefficient
    project.set_post("report_definitions", [{"name": "drag", "kind": "force", "walls": ["wall"], "force": "Cd"}])
    values = page.reports.evaluate_definitions()
    assert values["drag"][0] == pytest.approx(sol.key_numbers["Cd"][0], rel=1e-9)
