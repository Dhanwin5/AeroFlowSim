# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Results workspace on a 3D result (3D Results workspace stage): the SAME page, tabs and tools as in 2D
(tests/gui/test_post_gui.py), on a small quarter sphere at Mach 3. One test per row of section 2 of
docs/audit_3d_vs_2d.md, then the user's next actions: save and reopen, run again, re-mesh.

    layout                 the 2D workspace with its seven left-hand tabs; the old 3D panel is gone
    Display                colour map, range, bands, contour lines + labels, log scale, number format, colour bar,
                           mesh edges, outline, vectors, opacity, boundaries shown, mirror
    streamlines            from a clicked point, a rake, a plane, a point cloud
    Surfaces               plane / iso-surface / clip / line / point by typing and by clicking; rename, delete;
                           reused by Reports and the XY plot
    Fields                 custom formulas with w and z
    Animation              the frames of the 3D run played back, GIF export
    views and scenes       1 / 2 / 4 views with one camera; a saved scene comes back after reopening
    plots under the view   wall Cp, residuals, monitors, key numbers, result card
    hover and histogram    value under the cursor on a surface; histogram of the field
"""

import shutil

import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog, QInputDialog, QMenu, QMessageBox

pytest.importorskip("gmsh")

from aeroflowsim.gui.main_window import MainWindow  # noqa: E402
from aeroflowsim.post.surfaces import Surface  # noqa: E402
from aeroflowsim.project import Project, run_project  # noqa: E402

from .conftest import needs_rendering  # noqa: E402

RUN = {"surface_size": 0.15, "farfield_size": 2.0, "curvature_cells": 12, "upstream": 2.0, "downstream": 3.0,
       "lateral": 2.0, "half_domain": True, "quarter_domain": True, "mach": 3.0, "max_iter": 60}
R = 0.05          # radius of the sphere [m] (the template's default diameter 0.1 m)


@pytest.fixture(scope="module")
def solved(tmp_path_factory):
    folder = tmp_path_factory.mktemp("solved3d") / "sphere.afsproj"
    run_project(Project.create("external_3d", folder, values=RUN))
    return folder


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch, solved):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.show()
    for name in ("question", "warning", "information"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: QMessageBox.Yes)
    copy = tmp_path / "sphere.afsproj"
    shutil.copytree(solved, copy)
    w.load_project(Project.open(copy))
    w.go_to("results")
    yield w
    w.runner.shutdown()


def _page(w):
    return w.pages["results"]


def _add(page, surface):
    return page.surfaces_panel.add(surface)


# ---- layout -------------------------------------------------------------------------------------------------

def test_a_3d_result_opens_in_the_same_workspace_as_2d(window):
    page = _page(window)
    assert window.mesh.dim == 3
    assert page.post_area.isVisible() and not page.splitter.isVisible()
    assert not hasattr(page, "panel3d")                       # one workspace, not two
    assert [page.post_tabs.tabText(i) for i in range(page.post_tabs.count())] == [
        "Display", "Surfaces", "Reports", "XY plot", "Snapshots", "Fields", "Animation"]
    from PySide6.QtWidgets import QTabWidget
    assert page.post_tabs.tabPosition() == QTabWidget.West    # the tabs on the left, as in 2D
    sol = page.solution()
    assert sol is not None and sol.mesh.dim == 3
    view = page.grid.views[0]
    needs_rendering(view)
    assert view.three_d and view.data.three_d and view.data.title.startswith("Mach number")
    assert [p.kind for p in view.data.parts] == ["boundary"]  # a new scene shows the walls
    assert view.body_button.isVisible()                       # "Zoom to body": the far field is far away
    # result card, key numbers and plots under the view, as in 2D
    assert page.card.isVisible() and page.numbers2d.rowCount() > 5
    plots = [page.plots2d_choice.itemText(i) for i in range(page.plots2d_choice.count())]
    assert "Convergence history" in plots and any("Cp" in p for p in plots)
    for name in plots:
        page.plots2d_choice.setCurrentText(name)
        assert page.plots2d.figure is not None


# ---- Display ------------------------------------------------------------------------------------------------

def test_display_options_in_3d(window):
    page = _page(window)
    d, view = page.display, page.grid.views[0]
    needs_rendering(view)
    scene = d.scenes[0]
    # what is 3D-only is shown, what is 2D-only hidden
    assert d.form.isRowVisible(d.patch_list) and d.form.isRowVisible(d.opacity)
    assert not d.form.isRowVisible(d.revolve) and not d.form.isRowVisible(d.revolve_angle)
    names = [d.patch_list.item(i).data(0x0100) for i in range(d.patch_list.count())]
    assert names == ["farfield", "symmetry", "wall"]
    from PySide6.QtCore import Qt
    assert [d.patch_list.item(i).checkState() == Qt.Checked for i in range(3)] == [False, False, True]
    # colour map, bands, contour lines with labels, number format, colour bar position
    d.cmap.setCurrentText("viridis")
    d.colouring.setCurrentText("Banded")
    d.n_bands.setValue(8)
    d.colouring.setCurrentText("Cell values")
    d.colouring.setCurrentText("Smooth (node values)")
    d.lines.setChecked(True)
    d.labels.setChecked(True)
    d.n_levels.setValue(6)
    assert len(view.data.levels) == 6
    d.bar.setCurrentText("Right")
    d.bar_format.setText("%.2f")
    d.bar_format.editingFinished.emit()
    assert scene.bar_format == "%.2f" and scene.bar_position == "Right"
    # automatic range = over what is drawn; typed range; whole domain; log scale
    auto = (view.data.vmin, view.data.vmax)
    d.range_mode.setCurrentText("Whole domain")
    whole = (view.data.vmin, view.data.vmax)
    assert whole[0] <= auto[0] and whole[1] >= auto[1] and whole != auto
    d.range_mode.setCurrentText("Typed")
    d.vmin.setText("0.5")
    d.vmax.setText("2.5")
    d.vmax.editingFinished.emit()
    assert (view.data.vmin, view.data.vmax) == (0.5, 2.5)
    d.range_mode.setCurrentText("Automatic")
    d.field.setCurrentIndex(d.field.findData("p"))
    d.log.setChecked(True)                                    # pressure is positive: a log scale is fine
    assert scene.log_scale and d.problem.text() == ""
    d.log.setChecked(False)
    # mesh edges, outline, opacity, more boundaries
    d.edges.setChecked(True)
    assert len(view.data.parts[0].edges) > 50
    d.boundaries.setChecked(False)
    assert view.data.outline == []
    d.boundaries.setChecked(True)
    assert {kind for kind, _, _ in view.data.outline} == {"farfield", "symmetry", "wall"}
    d.opacity.setValue(0.4)
    assert view.data.parts[0].opacity == pytest.approx(0.4)
    d.patch_list.item(1).setCheckState(Qt.Checked)            # the symmetry planes too
    assert scene.patches == ["symmetry", "wall"]
    wall_only = 92
    assert len(view.data.parts[0].triangles) > wall_only
    d.patch_list.item(1).setCheckState(Qt.Unchecked)
    assert scene.patches is None                              # back to "the walls" (follows a re-mesh)
    # vectors on the drawn surfaces, coloured by a field, same length
    _add(page, Surface.plane((0.0, 0.0, 0.0), (0, 0, 1), "z = 0"))
    d.vectors.setChecked(True)
    points, vectors, colour = view.data.arrows
    assert len(points) > 20 and vectors.shape == (len(points), 3) and colour is None
    d.vector_colour.setCurrentIndex(d.vector_colour.findData("M"))
    d.vector_fixed.setChecked(True)
    assert view.data.arrows[2] is not None
    d.vector_field.setCurrentIndex(d.vector_field.findData("grad_p"))
    d.vectors.setChecked(False)
    # mirror: the quarter sphere becomes a whole one (two flat symmetry planes)
    d.mirror.setChecked(True)
    assert len(view.data.mirrors) == 2
    assert len(view.part_actors) == 4 * len(view.data.parts)
    d.mirror.setChecked(False)
    # standard views, isometric, zoom to body, fit
    view.look_along((0, 0, 1), (0, 1, 0))
    cam = view.plotter.camera
    direction = np.subtract(cam.focal_point, cam.position)
    assert np.allclose(direction / np.linalg.norm(direction), (0, 0, 1))
    view.reset_view()
    view.zoom_to_body()
    view.fit()


def test_streamlines_in_3d_from_a_point_a_rake_a_plane_and_a_cloud(window):
    page = _page(window)
    d, view = page.display, page.grid.views[0]
    needs_rendering(view)
    page._picked3d("seed", (-0.1, 0.03, 0.03))                 # right-click > Seed a streamline here
    scene = d.scenes[0]
    assert scene.streamlines and scene.stream_points == [[-0.1, 0.03, 0.03]]
    (line, colour), = view.data.streamlines
    assert len(line) > 10 and colour is None
    assert np.all(np.linalg.norm(line, axis=1) > R * 0.999)   # never inside the sphere
    assert line[:, 0].min() < -0.15 and line[:, 0].max() > 0.05   # from upstream to past the body
    d.clear_seeds()
    _add(page, Surface.rake((-0.12, 0.01, 0.01), (-0.12, 0.08, 0.08), 5, "rake"))
    _add(page, Surface.plane((-0.11, 0.0, 0.0), (1, 0, 0), "x = -0.11"))
    _add(page, Surface.point((-0.1, 0.04, 0.04), "cloud centre"))
    d.stream_seeds.setCurrentIndex(d.stream_seeds.findData("rake"))
    d.streams.setChecked(True)
    assert len(view.data.streamlines) == 5
    d.stream_colour.setCurrentIndex(d.stream_colour.findData("M"))
    assert all(c is not None and len(c) == len(p) for p, c in view.data.streamlines)
    d.stream_seeds.setCurrentIndex(d.stream_seeds.findData("x = -0.11"))
    d.stream_n.setValue(12)
    assert 6 <= len(view.data.streamlines) <= 12              # spread by area over the plane
    d.stream_seeds.setCurrentIndex(d.stream_seeds.findData("cloud centre"))
    assert len(view.data.streamlines) == 1
    d.stream_radius.setText("20")                             # [mm]: a cloud of 12 seeds within 20 mm
    d.stream_radius.editingFinished.emit()
    assert scene.stream_radius == pytest.approx(0.02) and len(view.data.streamlines) == 12
    d.stream_seeds.setCurrentIndex(d.stream_seeds.findData("farfield"))    # a boundary seeds too
    assert len(view.data.streamlines) >= 1


# ---- Surfaces -----------------------------------------------------------------------------------------------

def test_surfaces_by_typing_and_clicking_feed_reports_and_xy_plots(window, monkeypatch):
    page = _page(window)
    panel, view = page.surfaces_panel, page.grid.views[0]
    needs_rendering(view)
    from aeroflowsim.gui.post_panels import SurfaceDialog
    # a real click in the view lands on the surface under the cursor (only the wall is drawn so far)
    on_wall = (-R * np.cos(0.6), R * np.sin(0.6) * np.cos(0.5), R * np.sin(0.6) * np.sin(0.5))
    view.look_along((1, 0.3, 0.2), (0, 0, 1))                 # from upstream, towards the nose
    view.zoom_to_body()
    x, y = view.display_point3d(on_wall)[:2]
    hit = view.pick_point(x, y)
    assert hit is not None and np.linalg.norm(np.subtract(hit, on_wall)) < 0.2 * R
    # by typing: the dialog offers the 3D types, a third coordinate and a normal
    dialog = SurfaceDialog(panel, panel)
    assert [dialog.type.itemData(i) for i in range(dialog.type.count())] == [
        "boundary", "plane", "iso", "clip", "line", "rake", "point"]
    assert dialog.type.currentData() == "plane"
    dialog.name.setText("station")
    dialog.x1.setText("-80")                                  # [mm]
    dialog.y1.setText("0")
    dialog.z1.setText("0")
    dialog.normal_axis.setCurrentIndex(0)
    dialog.try_accept()
    assert dialog.result() == QDialog.Accepted
    plane = panel.add(dialog.result_surface)
    assert plane.type == "plane" and plane.start == pytest.approx((-0.08, 0, 0)) and plane.normal == (1, 0, 0)
    dialog = SurfaceDialog(panel, panel)
    dialog.type.setCurrentIndex(dialog.type.findData("iso"))
    dialog.name.setText("sonic")
    dialog.field.setCurrentIndex(dialog.field.findData("M"))
    dialog.value.setText("1")
    dialog.try_accept()
    panel.add(dialog.result_surface)
    dialog = SurfaceDialog(panel, panel)
    dialog.type.setCurrentIndex(dialog.type.findData("clip"))
    dialog.name.setText("open")
    dialog.normal_axis.setCurrentIndex(3)
    dialog.normal.setText("0, 1, 1")
    dialog.x1.setText("0"), dialog.y1.setText("30"), dialog.z1.setText("30")
    dialog.try_accept()
    clip = panel.add(dialog.result_surface)
    assert clip.normal == (0, 1, 1)
    kinds = [p.kind for p in view.data.parts]
    assert kinds == ["boundary", "plane", "iso", "clip"]      # drawn and coloured by the field
    # by clicking: a point, a line by two clicks, a plane through a clicked point
    on_wall = (-R * np.cos(0.6), R * np.sin(0.6) * np.cos(0.5), R * np.sin(0.6) * np.sin(0.5))
    panel.start_point()
    page._picked3d("click", on_wall)
    panel.start_line()
    page._picked3d("click", (-0.08, 0.02, 0.01))
    page._picked3d("click", (-0.08, 0.08, 0.04))
    panel.plane_normal.setCurrentIndex(1)
    panel.start_plane()
    page._picked3d("click", on_wall)
    page._picked3d("plane", (on_wall, (0.0, 0.0, 1.0)))       # right-click > Plane through this point
    surfaces = {s.name: s for s in page.surfaces(project_only=True)}
    assert list(surfaces) == ["station", "sonic", "open", "probe", "line", "plane", "plane 2"]
    assert surfaces["plane"].normal == (0, 1, 0) and surfaces["plane"].start == pytest.approx(on_wall)
    assert surfaces["line"].start == (-0.08, 0.02, 0.01) and page.awaiting is None
    assert window.project.dirty
    markers = [m[0] for m in view.data.markers]
    assert markers == ["points", "line"]
    # hide, rename (the report definition follows), delete
    r = page.reports
    r.fill()
    r.s_surface.setCurrentText("station")
    r.s_operation.setCurrentIndex(r.s_operation.findData("mass_flow"))
    mdot, unit = r.compute_surface()
    sol = page.solution()
    rho_u = sol.params["p_inf"] / (sol.gas.R * sol.params["T_inf"]) * 3.0 * float(sol.gas.sound_speed(sol.params["T_inf"]))
    from aeroflowsim.post.surfaces import evaluate_surface
    area = evaluate_surface(sol, surfaces["station"]).areas.sum()
    assert unit == "kg/s" and mdot == pytest.approx(rho_u * area, rel=0.02)    # free stream through the plane
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("mdot station", True))
    r.keep_definition("surface")
    assert r.evaluate_definitions()["mdot station"][0] == pytest.approx(mdot)
    panel.list.setCurrentRow(0)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("inflow plane", True))
    panel.rename()
    assert window.project.post["report_definitions"][0]["surface"] == "inflow plane"
    assert r.evaluate_definitions()["mdot station"][0] == pytest.approx(mdot)
    panel.list.item(1).setCheckState(Qt_unchecked())           # hide the iso-surface
    assert [p.kind for p in view.data.parts] == ["boundary", "plane", "clip", "plane", "plane"]
    panel.list.setCurrentRow(2)
    panel.delete()
    assert "open" not in [s.name for s in page.surfaces(project_only=True)]
    # Reports on 3D surfaces: area-weighted average on the plane, flux balance with three momenta, forces, volume
    r.fill()
    r.s_surface.setCurrentText("inflow plane")
    r.s_operation.setCurrentIndex(r.s_operation.findData("area_weighted"))
    r.s_field.setCurrentIndex(r.s_field.findData("M"))
    assert r.compute_surface()[0] == pytest.approx(3.0, rel=0.02)
    assert [r.s_quantity.itemData(i) for i in range(r.s_quantity.count())] == [
        "mass", "x_momentum", "y_momentum", "z_momentum", "energy"]
    fb = r.compute_fluxes()
    assert r.flux_table.columnCount() == 7
    assert [r.flux_table.horizontalHeaderItem(i).text() for i in range(7)][-2:] == ["z-momentum", "Energy"]
    assert len(fb["net"]) == 5
    forces = r.compute_forces()
    assert forces["Cd"] == pytest.approx(sol.key_numbers["Cd"][0], rel=1e-9)   # = the solver's own drag coefficient
    assert any(row[0] == "Force z" for row in r.f_table.rows())
    r.v_region.setCurrentIndex(2)
    assert r.v_region.currentText() == "Sphere"
    r.v_values.setText("0, 0, 0, 100")                        # [mm]
    r.v_operation.setCurrentIndex(r.v_operation.findData("volume"))
    volume, unit = r.compute_volume()
    assert unit == "m³" and 0 < volume < (4 / 3 * np.pi * 0.1 ** 3) / 4
    # XY plot: the wall cut by a plane (Cp round the section), a line through the volume, a surface's own points
    xy = page.xy
    xy.fill()
    assert [xy.x_axis.itemData(i) for i in range(4)] == ["x", "y", "z", "s"]
    assert xy.form.isRowVisible(xy.cut) and xy.cut.findData("plane 2") >= 0

    def choose(widget, wanted, role=None):
        for i in range(widget.count()):
            item = widget.item(i)
            item.setSelected((item.data(role) if role else item.text()) in wanted)
    choose(xy.fields, ["Cp"], 0x0100)
    choose(xy.surfaces, ["wall"])
    xy.cut.setCurrentIndex(xy.cut.findData("plane 2"))
    xy.plot()
    (curve,) = xy.curves
    assert curve.style == "line" and len(curve.x) > 5
    assert curve.y.max() > 1.0                                # the stagnation region of a Mach 3 sphere: Cp ~ 1.7
    xy.cut.setCurrentIndex(0)
    choose(xy.surfaces, ["line"])
    xy.plot()
    assert xy.curves[0].style == "line" and len(xy.curves[0].x) > 2
    choose(xy.surfaces, ["wall"])
    xy.plot()
    assert xy.curves[0].style == "points"
    assert page.plots2d_choice.currentText() == "XY plot"     # drawn under the view, as in 2D


def Qt_unchecked():
    from PySide6.QtCore import Qt
    return Qt.Unchecked


# ---- Fields, hover, histogram, probe --------------------------------------------------------------------------

def test_custom_fields_hover_histogram_and_probe_in_3d(window):
    page = _page(window)
    view = page.grid.views[0]
    needs_rendering(view)
    f = page.fields_panel
    assert "w" in f.help_text.text() and "z" in f.help_text.text()
    f.name.setText("q_dyn")
    f.formula.setText("0.5 * rho * (u**2 + v**2 + w**2)")
    assert f.check() == ""
    f.add()
    f.name.setText("height")
    f.formula.setText("z * 1000")
    f.add()
    assert {"q_dyn", "height"} <= set(window.project.custom_fields)
    f.name.setText("bad")
    f.formula.setText("w + z")
    assert "different units" in f.check()
    d = page.display
    d.field.setCurrentIndex(d.field.findData("q_dyn"))
    assert view.data.title.startswith("q_dyn") and view.data.unit == "kPa"
    # hover: the value of the shown field at the point of the surface under the cursor
    on_wall = (-R * np.cos(0.5), R * np.sin(0.5) * np.cos(0.6), R * np.sin(0.5) * np.sin(0.6))
    text = view.hover(*on_wall)
    assert text.startswith("q_dyn:") and text.endswith("kPa")
    assert view.hover(5.0, 5.0, 5.0) == ""                    # outside the mesh
    view.zoom_to_body()
    x, y = view.display_point3d(on_wall)[:2]
    view._hover_at = (x, y)
    view._hover_3d()                                          # what the timer does when the mouse rests
    # histogram of the shown field
    from aeroflowsim.gui.post_panels import HistogramDialog
    hist = HistogramDialog(d, page.solution(), "M", window.units)
    counts, edges, stats = hist.data
    assert counts.sum() == page.solution().mesh.n_cells and stats["max"] > 2.5
    # probe: a click on a surface shows every field at that point; the right-click menu
    page._picked3d("click", on_wall)
    title = window.properties_title.text() if hasattr(window, "properties_title") else ""
    assert title == "" or "Probe" in title
    from aeroflowsim.gui.results_logic import probe_rows
    labels = [row[0] for row in probe_rows(page.solution(), on_wall, window.units)]
    assert "Velocity z" in labels and "Mach number" in labels
    menu = QMenu()
    view.context_actions(menu, on_wall)
    titles = [a.text() for a in menu.actions() if a.text()]
    for t in ("Probe here", "Pin a probe here (point surface)", "Start a line surface here (click the end point)",
              "Plane through this point", "Seed a streamline here", "Look along", "Isometric view", "Zoom to fit",
              "Zoom to body", "Save picture..."):
        assert t in titles
    menu = QMenu()
    view.context_actions(menu, None)                          # a right-click on the background
    assert "Probe here" not in [a.text() for a in menu.actions()]


# ---- views, scenes, snapshots, pictures -----------------------------------------------------------------------

def test_linked_views_saved_scenes_snapshots_and_pictures_in_3d(window, monkeypatch, tmp_path):
    page = _page(window)
    d = page.display
    needs_rendering(page.grid.views[0])
    _add(page, Surface.plane((0.0, 0.0, 0.0), (0, 0, 1), "z = 0"))
    d.layout_choice.setCurrentText("Two views")
    assert page.grid.count == 2
    d.view_choice.setCurrentIndex(1)
    d.field.setCurrentIndex(d.field.findData("p"))
    assert d.scenes[0].field == "M" and d.scenes[1].field == "p"
    a, b = page.grid.active()
    assert a.plotter.renderer.GetActiveCamera() is b.plotter.renderer.GetActiveCamera()
    assert b.data.title.startswith("Pressure") and b.three_d
    # save a scene with its camera, change everything, restore it
    d.view_choice.setCurrentIndex(0)
    page.grid.views[0].look_along((0, 0, 1), (0, 1, 0))
    d.cmap.setCurrentText("coolwarm")
    d.opacity.setValue(0.5)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("front view", True))
    d.save_scene()
    saved = window.project.post["scenes"]["front view"]
    assert saved["cmap"] == "coolwarm" and saved["opacity"] == 0.5 and len(saved["camera"]) == 3
    d.cmap.setCurrentText("turbo")
    d.opacity.setValue(1.0)
    page.grid.views[0].reset_view()
    d.restore_scene("front view")
    assert d.scenes[0].cmap == "coolwarm" and d.opacity.value() == pytest.approx(0.5)
    cam = page.grid.views[0].plotter.camera
    direction = np.subtract(cam.focal_point, cam.position)
    assert np.allclose(direction / np.linalg.norm(direction), (0, 0, 1), atol=1e-6)
    # snapshot and compare: four linked views with the difference
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("baseline", True))
    page.snapshots_panel.save()
    page.snapshots_panel.table.selectRow(0)
    page.snapshots_panel.compare()
    assert page.grid.count == 4 and page.display.sources[2].startswith("Difference")
    diff = page.view_solution(2)
    assert np.allclose(diff.fields[diff._difference_of[1]], 0.0)
    assert any(row[0] == "Cd" for row in page.snapshots_panel.numbers.rows())
    # pictures: paper style in the dark theme, transparent, higher resolution
    window.set_dark(True, save=False)
    path = tmp_path / "pic.png"
    page.save_view_picture(0, path, scale=2, transparent=True, paper=True)
    assert path.stat().st_size > 2000
    assert page.grid.views[0].dark is True
    window.set_dark(False, save=False)
    # export for ParaView and as CSV carries the third component
    from aeroflowsim.post.export import fields_csv, fields_vtu
    fields_vtu(page.solution(), tmp_path / "r.vtu")
    text = fields_csv(page.solution(), tmp_path / "r.csv").read_text(encoding="utf-8")
    assert "z [m]" in text and "w [" in text


# ---- the user's next actions ----------------------------------------------------------------------------------

def test_reopen_run_again_and_remesh_keep_the_surfaces_working(qtbot, window, monkeypatch):
    page = _page(window)
    d, view = page.display, page.grid.views[0]
    needs_rendering(view)
    project = window.project
    _add(page, Surface.plane((-0.08, 0.0, 0.0), (1, 0, 0), "station"))
    _add(page, Surface.iso("M", 1.0, "sonic"))
    d.lines.setChecked(True)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("my scene", True))
    d.save_scene()
    project.set_post("report_definitions", [{"name": "mdot", "kind": "surface", "surface": "station",
                                             "operation": "mass_flow"}])
    before = page.reports.evaluate_definitions()["mdot"][0]
    window.save()
    # 1. reopen: surfaces, scene and report definition are in the project; the result is still current
    again = Project.open(project.folder)
    assert [s["name"] for s in again.post["surfaces"]] == ["station", "sonic"]
    assert "my scene" in again.post["scenes"] and again.status("results") == "ok"
    window.load_project(again)
    window.go_to("results")
    page = _page(window)
    view = page.grid.views[0]
    assert [p.kind for p in view.data.parts] == ["boundary", "plane", "iso"]
    page.display.restore_scene("my scene")
    assert page.display.scenes[0].contour_lines
    assert page.reports.evaluate_definitions()["mdot"][0] == pytest.approx(before)
    # 2. run again (continue to more iterations): the same surfaces show the new result
    from .test_geometry3d_gui import _wait_job
    again.values["max_iter"] = 80
    window.run_case()
    _wait_job(qtbot, window)
    assert window.results["result"].iterations == 80
    window.go_to("results")
    page.refresh()
    assert [p.kind for p in page.grid.views[0].data.parts] == ["boundary", "plane", "iso"]
    assert page.reports.evaluate_definitions()["mdot"][0] == pytest.approx(before, rel=0.05)
    # 3. change the mesh: the old result is out of date and never painted on the new mesh ...
    again.values["surface_size"] = 0.2
    window.generate_mesh()
    _wait_job(qtbot, window)
    window.go_to("results")
    page.refresh()
    assert again.status("results") in ("outdated", "none")
    # ... and after the new run the surfaces are made again on the new mesh (they are geometric definitions)
    window.run_case()
    _wait_job(qtbot, window)
    window.go_to("results")
    page.refresh()
    assert again.status("results") == "ok"
    parts = page.grid.views[0].data.parts
    assert [p.kind for p in parts] == ["boundary", "plane", "iso"]
    assert np.allclose(parts[1].points[:, 0], -0.08)
    assert page.reports.evaluate_definitions()["mdot"][0] == pytest.approx(before, rel=0.05)


# ---- Animation ------------------------------------------------------------------------------------------------

def test_animation_of_a_3d_run_plays_back_and_saves(window, tmp_path):
    page = _page(window)
    view = page.grid.views[0]
    needs_rendering(view)
    anim = page.animation()
    assert anim is not None and anim.n >= 10 and set(anim.fields) == {"rho", "u", "v", "w", "p"}
    panel = page.animation_panel
    page.post_tabs.setCurrentWidget(panel)
    note = panel.note.text()
    assert f"{anim.n} frames recorded" in note and "MB" in note and "frames are kept" in note
    assert "every surface" in panel.note.toolTip()
    bar = panel.bar
    bar.seek(0)                                               # the start of the run: uniform Mach 3 everywhere
    assert page.showing_frame() and "Iteration 0" in view.data.title
    assert view.data.parts[0].cell == pytest.approx(3.0, rel=1e-5)
    fixed = (view.data.vmin, view.data.vmax)
    bar.seek(anim.n // 2)
    assert (view.data.vmin, view.data.vmax) == fixed          # one colour range over all frames
    assert view.data.parts[0].cell.min() < 2.0                # the flow has slowed down at the wall
    _add(page, Surface.plane((0.0, 0.0, 0.0), (0, 0, 1), "made after the run"))
    bar.seek(2)
    assert [p.kind for p in view.data.parts] == ["boundary", "plane"]    # a surface made later plays back too
    assert len(view.data.parts[1].triangles) > 100           # the whole symmetry plane (its nodes are z = 1e-17)
    bar.seek(anim.n - 1)
    assert not page.showing_frame() and "Iteration" not in view.data.title   # the last frame is the final result
    images = panel.view_images()
    assert len(images) == anim.n and images[0].ndim == 3 and images[0].shape[2] == 3
    assert np.abs(images[0].astype(int) - images[anim.n // 2].astype(int)).max() > 30    # the picture changes
    assert bar.index == anim.n - 1
    from aeroflowsim.post.animation import export_animation, write_frames
    gif = write_frames(images[::4], tmp_path / "view.gif", fps=5)
    assert gif.stat().st_size > 5000
    # without a window (command line, scripts): the plane through the middle of the walls
    path = export_animation(tmp_path / "slice.gif", anim, page.solution(), "M", size=(4.0, 2.4))
    assert path.stat().st_size > 5000
