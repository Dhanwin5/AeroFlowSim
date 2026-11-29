# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The boundary-type table of "Start from an existing mesh": Boundary types > Table... lists every boundary name of
the mesh file with a drop-down; a change becomes the input's text (one undoable input edit)."""

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog, QMessageBox

from aeroflowsim.gui import dialogs
from aeroflowsim.gui.main_window import MainWindow
from aeroflowsim.project import Project


def test_table_lists_the_names_and_writes_the_choice(qtbot, tmp_path, monkeypatch):
    # closing a changed project asks "save?": answered here, as in the other GUI tests (else the test waits forever)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    for name in ("warning", "information"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: QMessageBox.Ok)
    w = MainWindow(QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    qtbot.addWidget(w)
    w.show()
    w.load_project(Project.create("imported_mesh", tmp_path / "m.afsproj"))
    seen = {}

    def choose(dialog):
        seen["names"] = [row["name"] for row in dialog.rows]
        top = seen["names"].index("top")
        dialog.combos[top].setCurrentIndex(dialog.combos[top].findData("symmetry"))
        return QDialog.Accepted

    monkeypatch.setattr(dialogs.TagMapDialog, "exec", choose)
    row = next(panel.rows["boundary_map"] for panel in w.panels.values() if "boundary_map" in panel.rows)
    row.edit_tag_map()
    assert sorted(seen["names"]) == ["bottom", "left", "right", "top"]
    assert "top: symmetry" in w.project.values["boundary_map"]
    w.undo.undo()
    assert "top: wall" in w.project.values["boundary_map"]
    w.runner.shutdown()
