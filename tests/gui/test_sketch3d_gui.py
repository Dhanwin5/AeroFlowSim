# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""GUI tests of sketching on a plane in the 3D workspace (3D geometry sketching stage), walking through what a user
does: start a sketch on the XY plane, draw a rectangle with the mouse tools of the 2D workspace (the same tools,
snaps and constraints), undo / redo it, finish and extrude, edit the sketch later (the solid follows), sketch on a
flat face of the new body, delete a curve, save and reopen."""

import pytest

pytest.importorskip("gmsh")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox  # noqa: E402

from aeroflowsim.gui import geometry_forms  # noqa: E402
from aeroflowsim.gui.main_window import MainWindow  # noqa: E402
from aeroflowsim.project import Project  # noqa: E402

COARSE = {"surface_size": 0.15, "farfield_size": 2.0, "curvature_cells": 12, "upstream": 2.0, "downstream": 3.0,
          "lateral": 2.0}


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.show()
    for name in ("question", "warning", "information"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("XY plane (z = offset)", True))
    monkeypatch.setattr(QInputDialog, "getDouble", lambda *a, **k: (0.0, True))
    # every operation dialog is accepted with its pre-filled settings
    monkeypatch.setattr(geometry_forms.OperationDialog, "exec", _accept)
    yield w
    w.runner.shutdown()


def _accept(dialog):
    dialog.result_op = dialog.form.operation()
    return QDialog.Accepted


def _open(window, tmp_path):
    project = Project.create("external_3d", tmp_path / "s.afsproj", values=COARSE)
    window.load_project(project)
    window.go_to("geometry")
    return window.pages["geometry"]


def _rectangle(page, a, b):
    """Draw a rectangle with the 2D rectangle tool (two corner clicks), as the mouse would."""
    page.start_sketch("rectangle")
    tol = 1e-6
    page.on_sketch_click(*a, tol)
    page.on_sketch_click(*b, tol)


def test_sketch_extrude_edit_undo_and_reopen(qtbot, window, tmp_path):
    page = _open(window, tmp_path)
    page3d = page.page3d
    before = len(page3d.document.operations)
    page3d.add_operation("sketch_3d")                     # Bodies > Sketch on a plane > XY
    assert page.session is not None and not page.is_3d    # the 2D workspace, on the plane
    assert page.session_bar.isVisible() and not page.act_import.isVisible()
    op_id = page.session.op_id
    assert any(e.startswith("ref:") for e in page.built.edges)     # the sphere seen on the plane, to snap to
    _rectangle(page, (2.0, 0.5), (3.0, 1.0))
    sketch = window.project.geometry_document().find(op_id)
    assert len(sketch.params["groups"]) == 1 and sketch.params["groups"][0]["id"] == "s1"
    assert len(sketch.params["groups"][0]["entities"]) == 4
    window.undo.undo()                              # one undo step per shape
    assert window.project.geometry_document().find(op_id).params["groups"] == []
    assert page.session is not None                       # still sketching
    window.undo.redo()
    assert len(window.project.geometry_document().find(op_id).params["groups"]) == 1
    page.end_session("extrude_sketch")                    # Finish and extrude…
    assert page.is_3d and page.session is None
    document = window.project.geometry_document()
    assert len(document.operations) == before + 2 and document.operations[-1].type == "extrude_sketch"
    built = page3d.built
    new = document.operations[-1].id
    assert new in built.bodies
    assert built.bodies[new].volume == pytest.approx(1.0 * 0.5 * float(document.operations[-1].params["distance"]),
                                                     rel=1e-9)
    # edit the sketch again: the solid follows
    page3d.edit_sketch(op_id)
    assert page.session is not None
    edge = next(e for e in page.built.edges if e.startswith("s1:"))
    page.set_selection([("edge", edge)])
    page.add_operation("delete")                          # Del removes the sketch curve (the outline opens)
    assert len(window.project.geometry_document().find(op_id).params["groups"][0]["entities"]) == 3
    assert any(level == "error" for level, _ in page3d.built.messages)   # the extrusion now says why it failed
    window.undo.undo()
    page.end_session()
    assert new in page3d.built.bodies
    # save and reopen: the sketch and the solid come back
    window.project.save()
    reopened = Project.open(tmp_path / "s.afsproj")
    assert reopened.geometry_document() == window.project.geometry_document()


def test_sketch_on_a_flat_face_and_undo_past_it(qtbot, window, tmp_path):
    page = _open(window, tmp_path)
    page3d = page.page3d
    page3d.add_operation("sketch_3d")
    _rectangle(page, (2.0, 0.5), (3.0, 1.0))
    page.end_session("extrude_sketch")
    body = page3d.document.operations[-1].id
    top = f"{body}:top"
    page3d.set_selection([("face", top)])
    page3d.add_operation("sketch_3d")                     # on the selected flat face
    sketch = window.project.geometry_document().operations[-1]
    assert sketch.params["plane"]["kind"] == "face" and sketch.params["plane"]["face"] == top
    assert page.session.op_id == sketch.id
    window.undo.undo()                              # undo the new sketch itself: back to the 3D workspace
    assert page.session is None and page.is_3d
