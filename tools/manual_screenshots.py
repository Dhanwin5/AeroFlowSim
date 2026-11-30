# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later
"""The pictures of the user manual (docs/manual/): the real program driven step by step, every picture saved as
docs/manual/images/<nn>_<name>.png. The projects are made fresh in a temporary folder with this version, so no
"needs update" marks appear.

    python tools/manual_screenshots.py            all pictures
    python tools/manual_screenshots.py 2d 3d      only some groups (start, 2d, workspace, 3d, sketch, blocking,
                                                  imported, dialogs)
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "manual" / "images"
WORK = Path(tempfile.mkdtemp(prefix="afs_manual_"))


def settle(ms=1200):
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def grab(widget, name, ms=1500):
    """A picture of a window or dialog, with the VTK (OpenGL) views pasted on top (they are not in QWidget.grab)."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage, QPainter
    from pyvistaqt import QtInteractor
    settle(ms)
    window = widget.window()
    if hasattr(window, "messages"):          # no file paths (user names) in pictures meant for other people
        window.messages.setPlainText("Opened the project.")
    shot = widget.grab()
    painter = QPainter(shot)
    ratio = shot.devicePixelRatio()
    for view in widget.findChildren(QtInteractor):
        if not view.isVisible() or view.width() < 10:
            continue
        image = view.screenshot(return_img=True)
        h, wd = image.shape[:2]
        qimg = QImage(image.copy().data, wd, h, 3 * wd, QImage.Format_RGB888).copy()
        qimg.setDevicePixelRatio(ratio)
        painter.drawImage(view.mapTo(widget, QPoint(0, 0)), qimg.scaled(int(view.width() * ratio),
                                                                         int(view.height() * ratio)))
    painter.end()
    path = OUT / f"{name}.png"
    shot.save(str(path))
    print(path, flush=True)


def look_at(view, cx, cy, half):
    """Centre a flat 2D view on (cx, cy) [m], showing about +-half [m] vertically."""
    cam = view.plotter.camera
    fp, pos = cam.focal_point, cam.position
    cam.focal_point = (cx, cy, fp[2])
    cam.position = (cx, cy, pos[2])
    cam.parallel_scale = half
    view.plotter.render()
    if hasattr(view, "_update_grid"):
        view._grid_box = None
        view._update_grid()


def mesh_and_wait(window, timeout_ms=300000):
    """Generate the mesh in the window (its helper process) and wait until the job has ended."""
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    window.runner.ended.connect(lambda *_: loop.quit())
    QTimer.singleShot(timeout_ms, loop.quit)
    window.generate_mesh()
    if window.runner.busy:
        loop.exec()
    settle(1500)


def dialog_shot(dialog, name):
    dialog.show()
    grab(dialog, name, 800)
    dialog.close()


def solved(template, name, values, iterations=None):
    """A project made and solved here (current version)."""
    from aeroflowsim.project import Project, run_project
    folder = WORK / f"{name}.afsproj"
    if iterations:
        values = {**values, "max_iter": iterations}
    project = Project.create(template, folder, values)
    print(f"solving {name} ...", flush=True)
    run_project(project)
    return Project.open(folder)


def main(groups):
    os.environ.setdefault("QT_SCALE_FACTOR", "1")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMessageBox
    from aeroflowsim.gui import geometry_forms
    from aeroflowsim.gui.main_window import MainWindow
    from aeroflowsim.project import Project
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(["AeroFlowSim"])
    for n in ("question", "information", "warning"):
        setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Discard))
    w = MainWindow(QSettings(str(WORK / "s.ini"), QSettings.IniFormat))
    w.resize(1600, 980)
    w.show()
    all_groups = not groups

    if all_groups or "start" in groups:
        grab(w, "01_start_page")
        from aeroflowsim.gui.dialogs import ProjectPlaceDialog
        dialog_shot(ProjectPlaceDialog("New project", parent=w, templates=w.templates(), template="nozzle_axi"),
                    "02_new_project_dialog")

    if all_groups or "2d" in groups:
        project = solved("nozzle_axi", "N2 nozzle", {"mesh_preset": "Coarse"})
        w.load_project(project)
        for k, page in enumerate(("geometry", "mesh", "setup", "run", "results"), start=3):
            w.go_to(page)
            grab(w, f"{k:02d}_nozzle_{page}")
        page = w.pages["results"]
        if page.post_area.isVisible():
            for k, tab in enumerate(("Display", "Surfaces", "Reports", "XY plot", "Snapshots", "Fields",
                                     "Animation"), start=8):
                page.post_tabs.setCurrentIndex(k - 8)
                grab(w, f"{k:02d}_results_{tab.lower().replace(' ', '_')}")
        w.docks["checks"].raise_() if "checks" in w.docks else None
        page.post_tabs.setCurrentIndex(0)
        w.set_dark(True, save=False)
        grab(w, "15_dark_theme")
        w.set_dark(False, save=False)
        from aeroflowsim.gui.units_dialog import UnitsDialog
        dialog_shot(UnitsDialog(w.units, w) if UnitsDialog.__init__.__code__.co_argcount > 2 else UnitsDialog(w),
                    "16_units_dialog")

    if all_groups or "workspace" in groups:
        from aeroflowsim.project import Project as P
        project = P.create("external_2d", WORK / "NACA 0012.afsproj",
                           {"shape": "NACA 4-digit airfoil", "mach": 0.8, "alpha": 1.25, "surface_size": 0.01,
                            "farfield_size": 2.0})
        w.load_project(project)
        w.go_to("geometry")
        grab(w, "20_workspace_2d")
        g = w.pages["geometry"]
        g.tabs.setCurrentIndex(1)
        grab(w, "21_workspace_boundaries")
        g.tabs.setCurrentIndex(0)
        look_at(g.view, 0.45, 0.15, 0.45)
        g.start_sketch("polyline")
        for xy in ((0.2, 0.25), (0.6, 0.25), (0.6, 0.4)):
            g.on_tool_moved(*xy, 1e-3)
            g.on_sketch_click(*xy, 1e-3)
        g.on_tool_moved(0.35, 0.45, 1e-3)
        grab(w, "22_workspace_sketching")
        g.cancel_sketch()
        mesh_and_wait(w)
        w.go_to("mesh")
        grab(w, "23_mesh_2d")

    if all_groups or "3d" in groups:
        project = solved("external_3d", "Sphere 3D", {"surface_size": 0.06, "farfield_size": 1.0, "upstream": 2.0,
                                                      "downstream": 3.0, "lateral": 2.5, "half_domain": True,
                                                      "quarter_domain": True, "mach": 3.0}, 1500)
        w.load_project(project)
        w.go_to("geometry")
        grab(w, "30_geometry_3d")
        w.go_to("mesh")
        mp = w.pages["mesh"]
        grab(w, "31_mesh_3d")
        if hasattr(mp, "cut"):
            mp.cut.setCurrentIndex(3)
            grab(w, "32_mesh_3d_cut")
            mp.cut.setCurrentIndex(0)
        w.go_to("setup")
        grab(w, "33_setup_3d")
        sys.path.insert(0, str(ROOT / "tools"))
        from screenshots import setup_3d
        setup_3d(w)
        grab(w, "34_results_3d")

    if all_groups or "sketch" in groups:
        project = Project.create("external_3d", WORK / "Sketch.afsproj", {"surface_size": 0.15, "farfield_size": 2.0})
        w.load_project(project)
        QInputDialog.getItem = staticmethod(lambda *a, **k: ("XY plane (z = offset)", True))
        QInputDialog.getDouble = staticmethod(lambda *a, **k: (0.0, True))

        def accept(dialog):
            dialog.result_op = dialog.form.operation()
            return QDialog.Accepted
        geometry_forms.OperationDialog.exec = accept
        w.go_to("geometry")
        g = w.pages["geometry"]
        g.page3d.add_operation("sketch_3d")
        g.start_sketch("polyline")
        for xy in ((0.10, 0.0), (0.10, 0.08), (0.22, 0.08), (0.28, 0.03), (0.45, 0.09), (0.45, 0.0)):
            g.on_tool_moved(*xy, 1e-4)
            g.on_sketch_click(*xy, 1e-4)
        g.on_tool_moved(0.12, 0.0, 1e-4)
        look_at(g.view, 0.27, 0.04, 0.12)
        grab(w, "40_sketch_on_plane")
        g.on_sketch_click(0.10, 0.0, 1e-4)          # click the first point again: the outline is closed and kept
        g.cancel_sketch()
        g.end_session("revolve_sketch")
        p3 = g.page3d
        body = p3.document.operations[-1].id
        faces = [f for f in p3.built.faces if f.startswith(body + ":")]
        p3.visibility.isolate(faces, p3.built)
        p3.redraw(keep_camera=False)
        p3.view.set_view("iso")
        p3.view.fit()
        grab(w, "41_sketch_revolved")

    if all_groups or "blocking" in groups:
        from aeroflowsim.gui import blocking_logic as BL
        project = Project.create("external_3d", WORK / "Blocks.afsproj", {"half_domain": True, "quarter_domain": True})
        w.load_project(project)
        w.go_to("geometry")
        p3 = w.pages["geometry"].page3d
        try:
            new = BL.with_template(p3.document, BL.suggest(p3.built, "coarse"))
            w.edit_geometry(new, "blocks from a template")
        except ValueError as error:
            print("blocking:", error)
        p3.tabs.setCurrentIndex(3)
        grab(w, "45_blocking_tab", 2500)

    if all_groups or "imported" in groups:
        project = Project.create("imported_mesh", WORK / "Imported.afsproj")
        w.load_project(project)
        w.go_to("geometry")
        grab(w, "50_imported_mesh_inputs")
        from aeroflowsim.gui.dialogs import TagMapDialog
        rows = project.case.module.boundary_tags(project.resolved_values())
        dialog_shot(TagMapDialog(rows, "Boundary types", w), "51_boundary_type_table")
        mesh_and_wait(w)
        w.go_to("mesh")
        grab(w, "52_imported_mesh_view")

    if all_groups or "dialogs" in groups:
        from aeroflowsim.gui.connector_page import ConnectorDialog
        from aeroflowsim.gui.gas_dialog import GasLibraryDialog
        from aeroflowsim.gui.preferences_dialog import PreferencesDialog
        dialog_shot(PreferencesDialog(0, w), "61_preferences")
        for cls, name in ((GasLibraryDialog, "60_gas_library"), (ConnectorDialog, "62_ai_assistants")):
            try:
                dialog_shot(cls(parent=w) if "parent" in cls.__init__.__code__.co_varnames else cls(w), name)
            except TypeError as error:
                print(name, "skipped:", error)

    w.runner.shutdown()
    w.close()
    shutil.rmtree(WORK, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
