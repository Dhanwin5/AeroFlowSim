# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The user's next actions on a 3D project after the 3D-accuracy-on-tetrahedra stage (Part 4).

Walks through what a user does: a new project gets the new defaults, change an input and re-mesh, run, stop and
continue, and reopen a project saved by AeroFlowSim 0.3 (it must show "needs update", keep the user's inputs and
run). The meshes use surface_size = 0.2 (the old default, ~11,500 cells) so the tests stay quick.
"""

import time

import pytest
import yaml

from aeroflowsim.api import Api
from aeroflowsim.connector.settings import ConnectorSettings
from aeroflowsim.discovery import load_case
from aeroflowsim.parameters import defaults, validate
from aeroflowsim.project import PROJECT_FILE, Project, run_project

QUICK = {"surface_size": 0.2, "max_iter": 10}      # coarse mesh, a few iterations


def test_a_new_project_gets_the_new_3d_defaults(tmp_path):
    nozzle = Project.create("nozzle_3d", tmp_path / "N.afsproj")
    assert nozzle.values["surface_size"] == 0.1                  # 10 cells across the throat (was 0.2: 5 cells)
    ext = load_case("cases/external_3d")
    p = validate(ext.parameters(), {**defaults(ext.parameters()), "downstream": 0.0})
    assert p["downstream"] == 0.0                                # the domain may end at the body's back (cone base)


def test_change_an_input_re_mesh_and_run(tmp_path):
    project = Project.create("nozzle_3d", tmp_path / "N.afsproj", values=QUICK)
    first = run_project(project)
    assert project.statuses()["mesh"] == "ok" and project.status("run") == "ok"
    cells = first.mesh.n_cells
    project.set_value("surface_size", 0.25)                      # a mesh input: mesh, run and results need update
    assert [project.status(s) for s in ("mesh", "run", "results")] == ["outdated"] * 3
    second = run_project(project)                                # re-meshes, then starts from scratch on the new mesh
    assert second.mesh.n_cells != cells
    assert not second.result.info.get("continued_from")            # a new mesh: the run starts from scratch
    assert project.status("mesh") == "ok" and project.status("run") == "ok"


def test_stop_and_continue_a_3d_run(tmp_path):
    api = Api(ConnectorSettings(allow=True), workspace=tmp_path)
    api.call("create_project", template="nozzle_3d", name="n")
    api.call("set_inputs", project="n", inputs={"surface_size": 0.2, "max_iter": 100000})
    job = api.call("run", project="n", confirm=True)["job_id"]
    t0 = time.time()
    while len(api.jobs.get(job).iterations) < 15 and time.time() - t0 < 600:
        time.sleep(0.1)
    api.call("stop_job", job_id=job)
    api.jobs.wait(job, 300)
    res = api.call("get_results", project="n")
    assert res["verdict"].startswith("stopped") and res["key_numbers"]
    done = res["iterations"]
    api.call("set_inputs", project="n", inputs={"max_iter": done + 5})
    job2 = api.call("continue_run", project="n")["job_id"]
    api.jobs.wait(job2, 300)
    assert api.call("get_results", project="n")["iterations"] == done + 5    # carried on, did not restart


def test_reopening_a_0_3_project_shows_needs_update_and_runs(tmp_path):
    project = Project.create("nozzle_3d", tmp_path / "Old.afsproj", values=QUICK)
    run_project(project)
    # make it look like AeroFlowSim 0.3 saved it: older version, older template, fingerprints of that version
    path = project.folder / PROJECT_FILE
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["aeroflowsim_version"] = "0.3.0"
    data["template_fingerprint"] = "0.3-template"
    for record in (data.get("steps") or {}).values():
        if isinstance(record, dict) and record.get("fingerprint"):
            record["fingerprint"] = "0.3-" + record["fingerprint"][:8]
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    old = Project.open(project.folder)
    assert any("has changed" in w for w in old.warnings)          # the user is told the template changed
    assert old.status("mesh") == "outdated" and old.status("run") == "outdated"    # old results never shown as current
    assert old.values["surface_size"] == 0.2                      # the user's saved inputs are kept (reproducible)
    # Run re-meshes (same inputs: the same mesh) and carries on from the old result, as Run does in 2D; the old run
    # used all its 10 iterations, so the user raises Maximum iterations (or chooses Start from scratch, below)
    with pytest.raises(ValueError, match="raise Maximum iterations"):
        run_project(old)
    assert old.status("mesh") == "ok" and old.status("run") == "outdated"
    old.set_value("max_iter", 15)
    carried_on = run_project(old)
    assert carried_on.result.info["continued_from"] == 10 and carried_on.result.iterations == 15
    assert old.status("run") == "ok"
    fresh = run_project(old, fresh=True)                          # Start from scratch with this version
    assert not fresh.result.info.get("continued_from") and fresh.result.iterations == 15
