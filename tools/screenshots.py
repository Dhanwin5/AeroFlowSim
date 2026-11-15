# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Screenshots of every GUI page, in the light and the dark theme, at a chosen display scaling.

    python tools/screenshots.py                          the N2 nozzle example (made and run if needed)
    python tools/screenshots.py --project "path/My.afsproj" --scale 1.5 --theme dark
    python tools/screenshots.py --template external_2d   a NACA 0012 C-domain-free quick external case
    python tools/screenshots.py --template external_3d   a quarter sphere at Mach 3: the 3D Results workspace, with a
                                                         plane, the sonic surface, streamlines and mesh edges

Pictures go to docs/screenshots/<project>/<page>_<theme>_<scale>.png (or --out). The window is grabbed from the
screen, so the VTK views (OpenGL) appear as they are drawn. Used to look at every page after a GUI change
(Post-processing and alpha release stage quality gate: light and dark, 100 % and 150 % scaling).
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PAGES = ["geometry", "mesh", "setup", "run", "results"]
RESULT_TABS = ["Display", "Surfaces", "Reports", "XY plot", "Snapshots", "Fields", "Animation"]
FOLDERS = {"nozzle_axi": "N2 nozzle.afsproj", "external_2d": "NACA 0012.afsproj", "external_3d": "Sphere 3D.afsproj"}


def make_example(template, folder):
    """A small example project with a result (made and solved here)."""
    from aeroflowsim.project import Project, run_project
    if (folder / "project.yaml").is_file():
        project = Project.open(folder)
    elif template == "nozzle_axi":
        project = Project.create("nozzle_axi", folder, {"mesh_preset": "Coarse"})
    elif template == "external_3d":
        project = Project.create("external_3d", folder, {"surface_size": 0.06, "farfield_size": 1.0, "upstream": 2.0,
                                                         "downstream": 3.0, "lateral": 2.5, "half_domain": True,
                                                         "quarter_domain": True, "mach": 3.0, "max_iter": 600})
    else:
        project = Project.create("external_2d", folder, {"shape": "NACA 4-digit airfoil", "mach": 0.8, "alpha": 1.25,
                                                         "surface_size": 0.01, "farfield_size": 2.0,
                                                         "max_iter": 4000})
    if project.load_results() is None:
        print(f"Solving {folder.name} ...", flush=True)
        run_project(project)
    return project.folder


def setup_3d(w):
    """A 3D picture worth looking at: the symmetry plane z = 0 and the sonic surface next to the wall, mesh edges,
    streamlines from a rake upstream, the quarter domain mirrored to a half body."""
    from aeroflowsim.post.surfaces import Surface
    w.go_to("results")
    page = w.pages["results"]
    if page.solution() is None or page.solution().mesh.dim != 3:
        return
    if not page.surfaces(project_only=True):
        for s in (Surface.plane((0.0, 0.0, 0.0), (0, 0, 1), "z = 0"), Surface.iso("M", 1.0, "sonic surface"),
                  Surface.rake((-0.12, 0.005, 0.02), (-0.12, 0.09, 0.02), 9, "rake")):
            page.surfaces_panel.add(s)
    d = page.display
    d.edges.setChecked(True)
    d.stream_seeds.setCurrentIndex(d.stream_seeds.findData("rake"))
    d.streams.setChecked(True)
    page.grid.views[0].look_along((0.45, -0.35, -0.82), (0, 1, 0))
    page.grid.views[0].zoom_to_body()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=None)
    parser.add_argument("--template", default="nozzle_axi", choices=tuple(FOLDERS))
    parser.add_argument("--scale", type=float, default=1.0, help="display scaling (1.0, 1.25, 1.5)")
    parser.add_argument("--theme", default="both", choices=("light", "dark", "both"))
    parser.add_argument("--out", default=None)
    parser.add_argument("--setup", default=None, help="python file with a function setup(window) run before grabbing")
    args = parser.parse_args(argv)
    os.environ["QT_SCALE_FACTOR"] = f"{args.scale:g}"
    folder = Path(args.project) if args.project else ROOT / "docs" / "screenshots" / "_projects" / FOLDERS[args.template]
    folder = make_example(args.template, folder) if not args.project else folder

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox
    from aeroflowsim.gui.main_window import MainWindow
    from aeroflowsim.project import Project
    app = QApplication.instance() or QApplication(["aeroflowsim"])
    for name in ("question", "information", "warning"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Yes))
    settings = QSettings(str(Path(tempfile.mkdtemp()) / "s.ini"), QSettings.IniFormat)
    w = MainWindow(settings)
    w.resize(1600, 1000)
    w.show()
    w.load_project(Project.open(folder))
    out = Path(args.out) if args.out else ROOT / "docs" / "screenshots" / folder.stem.replace(" ", "_")
    out.mkdir(parents=True, exist_ok=True)
    if args.setup:
        namespace = {}
        exec(Path(args.setup).read_text(encoding="utf-8"), namespace)      # developer tool: a local script
        namespace["setup"](w)
    elif w.mesh is not None and getattr(w.mesh, "dim", 2) == 3:
        setup_3d(w)

    def settle(ms=1500):
        from PySide6.QtCore import QEventLoop, QTimer
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def grab(name):
        """Render the window's widgets, then paste every visible VTK view's own picture on top (OpenGL views are
        not part of QWidget.grab)."""
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QImage, QPainter
        from pyvistaqt import QtInteractor
        settle()
        shot = w.grab()
        painter = QPainter(shot)
        ratio = shot.devicePixelRatio()
        for view in w.findChildren(QtInteractor):
            if not view.isVisible() or view.width() < 10:
                continue
            image = view.screenshot(return_img=True)
            h, wd = image.shape[:2]
            qimg = QImage(image.copy().data, wd, h, 3 * wd, QImage.Format_RGB888).copy()
            qimg.setDevicePixelRatio(ratio)
            top_left = view.mapTo(w, QPoint(0, 0))
            painter.drawImage(top_left, qimg.scaled(int(view.width() * ratio), int(view.height() * ratio)))
        painter.end()
        path = out / f"{name}_{theme}_{int(round(args.scale * 100))}.png"
        shot.save(str(path))
        print(path)

    themes = ["light", "dark"] if args.theme == "both" else [args.theme]
    for theme in themes:
        w.set_dark(theme == "dark", save=False)
        for page in PAGES:
            w.go_to(page)
            grab(page)
        if w.pages["results"].post_area.isVisible():
            tabs = w.pages["results"].post_tabs
            for i, tab in enumerate(RESULT_TABS):
                tabs.setCurrentIndex(i)
                grab("results_" + tab.lower().replace(" ", "_"))
    w.runner.shutdown()
    w.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
