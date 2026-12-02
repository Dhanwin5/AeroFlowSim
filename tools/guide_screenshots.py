# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later
"""Extra pictures for the illustrated user guide (docs/manual/user_guide_images/), taken from the real program with
the helpers of tools/manual_screenshots.py: the AI-assistants dialog, a structured C-grid, the 3D nozzle with its
plume region, and the Sod shock tube.

    python tools/guide_screenshots.py
"""

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import manual_screenshots as M  # noqa: E402

M.OUT = ROOT / "docs" / "manual" / "user_guide_images"


def main():
    os.environ.setdefault("QT_SCALE_FACTOR", "1")
    os.environ["AEROFLOWSIM_CONNECTOR_SETTINGS"] = str(M.WORK / "connector.json")   # never the real settings
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    from aeroflowsim.gui.main_window import MainWindow
    from aeroflowsim.project import Project
    M.OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(["AeroFlowSim"])
    for n in ("question", "information", "warning"):
        setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Discard))
    w = MainWindow(QSettings(str(M.WORK / "s.ini"), QSettings.IniFormat))
    w.resize(1600, 980)
    w.show()

    from aeroflowsim.gui.connector_page import ConnectorDialog
    d = ConnectorDialog(w)
    d.resize(760, 640)
    # no user name of this computer in a picture for other people, and no app shown first: the generic tab
    d.workspace.setText("C:\\Users\\<you>\\Documents\\AeroFlowSim Projects")
    d.tabs.setCurrentIndex(d.tabs.count() - 1)
    from PySide6.QtWidgets import QPlainTextEdit
    exe = "C:\\\\Users\\\\<you>\\\\AppData\\\\Local\\\\Programs\\\\AeroFlowSim\\\\AeroFlowSim.exe"
    d.findChild(QPlainTextEdit, "snippet_Other MCP apps").setPlainText(
        '{\n  "mcpServers": {\n    "aeroflowsim": {\n      "command": "' + exe + '",\n      "args": ["mcp"]\n    }\n  }\n}')
    M.dialog_shot(d, "g01_ai_assistants")

    # structured C-grid round a NACA 0012
    project = Project.create("external_2d", M.WORK / "C-grid.afsproj",
                             {"shape": "NACA 4-digit airfoil", "mesh_type": "Structured C/O-grid"})
    w.load_project(project)
    M.mesh_and_wait(w)
    w.go_to("mesh")
    page = w.pages["mesh"]
    view = getattr(page, "view", None)
    if view is not None and hasattr(view, "plotter"):
        M.look_at(view, 0.5, 0.0, 0.6)
    M.grab(w, "g02_structured_c_grid")

    # the 3D nozzle with its plume region (geometry and mesh)
    src = ROOT / "examples" / "N2 nozzle 3D with plume.afsproj"
    dst = M.WORK / "Plume.afsproj"
    shutil.copytree(src, dst)
    w.load_project(Project.open(dst))
    w.go_to("geometry")
    M.grab(w, "g03_nozzle_3d_plume_geometry", 2500)
    w.go_to("mesh")
    M.grab(w, "g04_nozzle_3d_plume_mesh", 2500)

    # Sod shock tube (1D unsteady) results
    src = ROOT / "examples" / "Sod shock tube.afsproj"
    dst = M.WORK / "Sod.afsproj"
    shutil.copytree(src, dst)
    w.load_project(Project.open(dst))
    w.go_to("results")
    M.grab(w, "g05_sod_results", 2500)

    w.runner.shutdown()
    w.close()
    shutil.rmtree(M.WORK, ignore_errors=True)


if __name__ == "__main__":
    main()
