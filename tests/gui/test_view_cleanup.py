# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Closing a window must leave no dangling Qt handles in its VTK views.

pyvistaqt keeps Python handles to the OpenGL context of a view and to that context's surface. Both
belong to the C++ widget. When the window was deleted, the surface handle still looked valid although
its memory was free; a widget made later at the same address then came back as that old object
("'QOffscreenSurface' object has no attribute 'setDefaultSectionSize'"), or the program crashed with an
access violation inside app.setStyleSheet (the GUI test run of 4 Dec 2026). vtk_view.close_plotter
drops the handles when a view is closed."""

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtWidgets import QHeaderView, QMessageBox
from pyvistaqt import QtInteractor

from aeroflowsim.gui.main_window import MainWindow
from aeroflowsim.gui.widgets import ValueTable
from aeroflowsim.project import Project

from .conftest import needs_rendering

pytest.importorskip("gmsh")

COARSE = {"surface_size": 0.15, "farfield_size": 2.0, "curvature_cells": 12, "upstream": 2.0, "downstream": 3.0,
          "lateral": 2.0}


def _window(qtbot, tmp_path, name, register=True):
    w = MainWindow(QSettings(str(tmp_path / f"{name}.ini"), QSettings.IniFormat))
    if register:                      # pytest-qt closes it after the test
        qtbot.addWidget(w)
    w.show()
    return w


def test_closing_the_window_leaves_no_dangling_qt_handles_in_its_views(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    w = _window(qtbot, tmp_path, "first", register=False)           # closed and deleted by this test itself
    w.load_project(Project.create("external_3d", tmp_path / "body.afsproj", values=COARSE))
    w.go_to("geometry")
    view = w.pages["geometry"].page3d.view
    needs_rendering(view)
    qtbot.waitUntil(lambda: getattr(view.plotter, "_surface", None) is not None, timeout=10_000)   # drawn once

    plotters = w.findChildren(QtInteractor)
    assert plotters
    w.close()                                                   # what the user does (File > Exit, or the X)
    w.runner.shutdown()
    for p in plotters:
        assert p._closed
        assert getattr(p, "_ctx", None) is None, "the view still holds the GL context of the widget"
        assert getattr(p, "_surface", None) is None, "the view still holds the GL surface of the widget"

    # The window is now really deleted (not only closed); then a new window switches the theme, which re-styles
    # every widget there is, and new widgets are made: they must come back as themselves.
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not shiboken6.isValid(w)
    again = _window(qtbot, tmp_path, "second")
    for dark in (True, False, True, False):
        again.set_dark(dark, save=False)
    for _ in range(50):
        assert isinstance(ValueTable(["a", "b"]).verticalHeader(), QHeaderView)
    again.runner.shutdown()
