# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""GUI walk-through of the Blocking tab of the 3D geometry workspace (structured blocking stage, part 6): a sphere in
a quarter domain, O-grid template in a few clicks, pick a block edge in the view, change its cells / spacing, split,
undo / redo, save and reopen, mesh (hexahedra only), remove the blocking (back to tetrahedra)."""

import numpy as np
import pytest

pytest.importorskip("gmsh")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from aeroflowsim.gui.main_window import MainWindow  # noqa: E402
from aeroflowsim.mesh import HEXAHEDRON  # noqa: E402
from aeroflowsim.project import Project  # noqa: E402

from .conftest import needs_rendering  # noqa: E402

JOB_MS = 180_000
QUARTER = {"body_shape": "Sphere", "half_domain": True, "quarter_domain": True}


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.show()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
    yield w
    w.runner.shutdown()


def _page(window, tmp_path):
    project = Project.create("external_3d", tmp_path / "sphere.afsproj", values=QUARTER)
    window.load_project(project)
    window.go_to("geometry")
    page = window.pages["geometry"].page3d
    page.tabs.setCurrentWidget(page.blocking_tab)
    return page


def _pixel(view, xyz):
    from vtkmodules.vtkRenderingCore import vtkCoordinate
    c = vtkCoordinate()
    c.SetCoordinateSystemToWorld()
    c.SetValue(*xyz)
    x, y = c.GetComputedDisplayValue(view.plotter.renderer)
    return int(x), int(y)


def _wait_job(qtbot, window):
    if window.runner.busy:
        with qtbot.waitSignal(window.runner.ended, timeout=JOB_MS):
            pass


def test_template_edit_undo_reopen(qtbot, window, tmp_path):
    page = _page(window, tmp_path)
    assert page.view.pick_kind == "block"                 # clicks pick block edges while the tab is open
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()                        # click 1: the template
    bv = page.block_view
    assert bv is not None and len(bv.blocking.blocks) == 8 and bv.cell_count() == 41_472
    assert "symmetry plane" in page.block_reasons.text()
    assert not [t for level, t in bv.check_rows() if level == "error"]
    # pick an edge by its index (the click itself is tested below with rendering)
    page.on_picked("block", "0", False)
    edge = page.block_edge
    assert edge == bv.edges[0] and page.block_edge_rows.rowCount() >= 4
    page.block_cells.setValue(5)
    page.set_block_cells()                                # one undoable step
    assert page.block_view.blocking.count(*edge) == 5
    window.undo.undo()
    assert page.block_view.blocking.count(*edge) != 5
    window.undo.redo()
    assert page.block_view.blocking.count(*edge) == 5
    page.block_law.setCurrentText("geometric")
    page.block_first.setValue(0.5)
    page.set_block_law()
    assert page.block_view.blocking.laws
    n_blocks = len(page.block_view.blocking.blocks)
    page.block_fraction.setValue(0.5)
    page.split_blocks()
    assert len(page.block_view.blocking.blocks) > n_blocks
    # save and reopen: the blocking comes back exactly
    saved = page.document.blocking.to_dict()
    window.save()
    window.load_project(Project.open(tmp_path / "sphere.afsproj"))
    window.go_to("geometry")
    page = window.pages["geometry"].page3d
    assert page.document.blocking.to_dict() == saved
    page.remove_blocking()
    assert page.block_view is None
    window.undo.undo()
    assert page.block_view is not None


def test_template_to_hexahedral_mesh(qtbot, window, tmp_path):
    page = _page(window, tmp_path)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    assert window.project.status("mesh") != "ok"
    window.go_to("mesh")
    window.generate_mesh()
    _wait_job(qtbot, window)
    mesh = window.mesh
    assert mesh is not None and mesh.n_cells == 41_472
    assert np.all(mesh.cell_types == HEXAHEDRON) and mesh.cell_volumes.min() > 0.0
    assert {p.name for p in mesh.patches} == {"wall", "farfield", "symmetry"}
    assert window.project.status("mesh") == "ok"


def test_click_picks_a_block_edge(qtbot, window, tmp_path):
    page = _page(window, tmp_path)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    needs_rendering(page.view)
    bv = page.block_view
    page.view.set_view("iso")
    k = bv.states.index("tied")
    a, c = bv.lines[k]
    middle = 0.5 * (bv.points[a] + bv.points[c])
    x, y = _pixel(page.view, middle)
    page.view.pick_at(x, y)
    assert page.block_edge is not None


def test_changed_body_offers_to_remake_the_blocks(qtbot, window, tmp_path):
    page = _page(window, tmp_path)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    assert page.block_remake.isHidden()
    window.project.set_value("diameter", 0.12) if hasattr(window.project, "set_value") else \
        window.project.params.__setitem__("diameter", 0.12)
    page.refresh()
    assert not page.block_remake.isHidden() and "changed" in page.block_checks.text()
    page.remake_blocking()
    assert page.block_remake.isHidden()
    assert page.block_view.cell_count() == 41_472


def test_select_blocks_delete_and_undo(qtbot, window, tmp_path):
    page = _page(window, tmp_path)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    assert page.block_list.count() == 8
    page.block_list.item(0).setSelected(True)
    page.delete_blocks()
    assert page.block_list.count() == 7
    window.undo.undo()
    assert page.block_list.count() == 8


def test_nozzle_gets_the_butterfly_template(qtbot, window, tmp_path):
    project = Project.create("nozzle_3d", tmp_path / "nozzle.afsproj")
    window.load_project(project)
    window.go_to("geometry")
    page = window.pages["geometry"].page3d
    page.tabs.setCurrentWidget(page.blocking_tab)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    assert page.document.blocking.operations[0]["name"] == "duct_butterfly"
    assert "throat" in page.block_reasons.text()
    assert page.block_list.count() == 9                    # 3 segments x (core + 2 ring blocks)


def test_structured_cgns_export(qtbot, window, tmp_path):
    pytest.importorskip("h5py")
    from aeroflowsim.blocking.cgns import read_structured_zones
    page = _page(window, tmp_path)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    window.go_to("mesh")
    window.generate_mesh()
    _wait_job(qtbot, window)
    out = tmp_path / "blocks.cgns"
    window.pages["mesh"].export_to(str(out), structured=True)
    zones = read_structured_zones(out)
    assert len(zones) == 8
    assert sum(np.prod([n - 1 for n in z["xyz"].shape[:-1]]) for z in zones.values()) == window.mesh.n_cells


def test_tie_a_block_face_by_hand_and_undo(qtbot, window, tmp_path):
    page = _page(window, tmp_path)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    assert page.block_ties.rowCount() == len(page.block_view.blocking.boundary_sides())
    assert page.block_ties.item(0, 2).text() == "automatic"
    page.block_ties.selectRow(0)
    k = page.block_surface.findData("op1:surface")
    page.block_surface.setCurrentIndex(k)
    page.tie_block_face()
    assert page.block_ties.item(0, 2).text() == "op1:surface" and page.block_ties.item(0, 3).text() == "wall"
    window.undo.undo()
    assert page.block_ties.item(0, 2).text() == "automatic"


def test_spacing_suggestion_apply_and_undo(qtbot, window, tmp_path):
    """The Suggested spacing list: empty for the template; a hand-made size jump appears with its reason; Apply
    removes it in one undo step; Undo brings the jump back."""
    from aeroflowsim.gui import blocking_logic as blocks
    page = _page(window, tmp_path)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    assert page._spacing == [] and "No suggestions" in page.block_spacing.item(0).text()
    assert not page.block_spacing_apply.isEnabled()
    b = page.block_view.blocking
    s = blocks.suggest(page.built, "coarse")
    r = {v: np.linalg.norm(np.asarray(p) - s.settings["centre"]) for v, p in b.vertices.items()}
    edge = next(e for e in sorted(b.edges()) if min(abs(r[e[0]] - s.shell_radius), abs(r[e[1]] - s.shell_radius))
                < 1e-6 * s.shell_radius and max(r[e[0]], r[e[1]]) > 1.2 * s.shell_radius)
    page._block_commit(lambda: blocks.with_law(page.document, edge, None), "uniform spacing")
    assert page._spacing and page._spacing[0].rule == "smooth_transitions"
    assert "times the size" in page.block_spacing.item(0).text()
    page.block_spacing.setCurrentRow(0)
    assert page.block_spacing_apply.isEnabled()
    page.block_spacing_apply.click()
    assert page._spacing == []
    window.undo.undo()
    assert page._spacing and page._spacing[0].rule == "smooth_transitions"


def test_wing_gets_the_cgrid_template_in_one_undo_step(qtbot, window, tmp_path):
    """A wing imported from STEP into a half domain: Blocks from a template gives the wing C-grid with its open tip
    (the cap blocks beyond the tip), in one undo step; undo removes it, redo brings it back."""
    from validation.onera_m6 import validate as m6
    step = m6.write_step((tmp_path / "onera_m6.step").resolve())
    project = Project.create("external_3d", tmp_path / "wing.afsproj", values={"half_domain": True})
    window.load_project(project)
    window.go_to("geometry")
    page = window.pages["geometry"].page3d
    from aeroflowsim.geometry_model.operations3d import ImportSolid
    document = page.document.copy()
    body = next(o for o in document.operations if o.type == "template_body")
    body.suppressed = True                                # the imported wing replaces the template body
    document.add(ImportSolid(file=page.project.import_file(str(step)), unit="m"), document.index(body.id) + 1)
    page.commit(document, "Import onera_m6.step")
    page.tabs.setCurrentWidget(page.blocking_tab)
    page.block_level.setCurrentText("coarse")
    page.block_make_button.click()
    assert page.document.blocking.operations[0]["name"] == "wing_cgrid"
    assert "tip" in page.block_reasons.text()
    names = set(page.block_view.blocking.blocks)
    assert any(".cu" in n for n in names) and any(".ru_cap" in n for n in names)    # the open tip's cap blocks
    window.undo.undo()
    assert page.block_view is None
    window.undo.redo()
    assert page.block_view is not None and set(page.block_view.blocking.blocks) == names
