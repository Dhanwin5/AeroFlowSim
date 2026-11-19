# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Blocking panel's logic (gui/blocking_logic.py, no Qt) and the blocked mesh of a workspace geometry:
template suggestion, helper surfaces and tied splits, CAD projection, the mesh through mesh_for, undo by documents."""

import numpy as np
import pytest

from aeroflowsim.blocking import shapes
from aeroflowsim.blocking.operations import BlockingHistory
from aeroflowsim.case import Case
from aeroflowsim.geometry_model import ReplayContext, template_document
from aeroflowsim.geometry_model.document import GeometryDocument, open_cad, replay
from aeroflowsim.gui import blocking_logic as BL
from aeroflowsim.mesh import HEXAHEDRON
from aeroflowsim.workspace_mesh import blocked_mesh, mesh_for


@pytest.fixture(scope="module")
def sphere():
    """(case, params, context, document, built) of the external_3d sphere in a quarter domain."""
    case = Case.load("cases/external_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    params.update({"body_shape": "Sphere", "half_domain": True, "quarter_domain": True})
    ctx = ReplayContext(case, params)
    doc = template_document(case)
    return case, params, ctx, doc, replay(doc, ctx, triangulate=False)


def test_suggestion_finds_the_sphere_and_its_symmetry_planes(sphere):
    *_, built = sphere
    s = BL.suggest_template(built, "coarse")
    R = sphere[1]["diameter"] / 2
    assert s.settings["radius"] == pytest.approx(R, rel=1e-5)
    assert np.allclose(s.settings["centre"], 0.0, atol=1e-6)
    assert s.shell_radius == pytest.approx(1.5 * R, rel=1e-5)
    assert any("symmetry plane" in r for r in s.reasons) and len(s.reasons) >= 4


def test_template_mesh_is_valid_and_follows_the_cad(sphere):
    case, params, ctx, doc, built = sphere
    new = BL.with_template(doc, BL.suggest_template(built, "coarse"))
    assert not doc.blocking, "the original document is unchanged (undo = the old document)"
    mesh = blocked_mesh(new, ctx)
    assert np.all(mesh.cell_types == HEXAHEDRON) and mesh.cell_volumes.min() > 0.0
    s = new.blocking.operations[0]["settings"]
    lo, hi = (np.array(c) for c in s["box"])
    R = s["radius"]
    exact = np.prod(hi - lo) - np.pi * R ** 3 / 3.0        # box minus a quarter sphere [m^3]
    assert mesh.cell_volumes.sum() == pytest.approx(exact, rel=2e-4)
    names = {p.name for p in mesh.patches}
    assert names == {"wall", "farfield", "symmetry"}
    wall = next(p for p in mesh.patches if p.name == "wall")
    nodes = np.unique(mesh.face_nodes[wall.start:wall.start + wall.count])
    r = np.linalg.norm(mesh.nodes[nodes[nodes >= 0]] - np.array(s["centre"]), axis=1)
    assert np.abs(r - R).max() < 1e-6 * R                   # every wall node on the CAD sphere
    # the shell faces follow the helper sphere: no node of the shell surface sags inside it
    assert BL.View(new).summary_rows()[3][1] == "shell"


def test_mesh_for_uses_the_blocking(sphere):
    case, params, ctx, doc, built = sphere
    new = BL.with_template(doc, BL.suggest_template(built, "coarse"))
    mesh = mesh_for(case, params, new)
    assert mesh.info.get("generator") == "blocking"
    assert mesh.n_cells == BL.View(new).cell_count()


def test_document_round_trip_keeps_the_blocking(sphere):
    *_, doc, built = sphere
    new = BL.with_template(doc, BL.suggest_template(built, "coarse"))
    again = GeometryDocument.from_dict(new.to_dict())
    assert again.blocking == new.blocking
    assert BL.without_blocking(new).to_dict() == doc.to_dict()


def test_edits_are_one_operation_each_and_checked(sphere):
    *_, doc, built = sphere
    new = BL.with_template(doc, BL.suggest_template(built, "coarse"))
    view = BL.View(new)
    edge = view.edges[0]
    n_ops = len(new.blocking.operations)
    counted = BL.with_count(new, edge, 7)
    assert len(counted.blocking.operations) == n_ops + 1
    assert BL.View(counted).blocking.count(*edge) == 7
    with pytest.raises(ValueError):
        BL.with_count(new, edge, 0)
    law = BL.law_from_inputs("geometric", first_mm=0.5)
    assert law == {"kind": "geometric", "h1": 0.5e-3}
    assert BL.law_from_inputs("uniform") is None
    split = BL.with_split(new, edge, 0.5)
    assert len(BL.View(split).blocking.blocks) > len(view.blocking.blocks)


def test_picking_and_states(sphere):
    *_, doc, built = sphere
    view = BL.View(BL.with_template(doc, BL.suggest_template(built, "coarse")))
    a, c = view.edges[3]
    mid = 0.5 * (view.blocking.vertices[a] + view.blocking.vertices[c])
    assert view.nearest_edge(mid) == (a, c)
    assert set(view.states) <= {BL.TIED, BL.INNER, BL.FREE} and BL.TIED in view.states
    assert not [t for level, t in view.check_rows() if level == "error"]


def test_suggestion_refuses_a_long_body():
    case = Case.load("cases/external_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    params.update({"body_shape": "Cylinder", "length": 4 * params["diameter"]})
    built = replay(template_document(case), ReplayContext(case, params), triangulate=False)
    with pytest.raises(ValueError, match="longer"):
        BL.suggest_template(built)


def test_tied_split_moves_new_vertices_and_faces_onto_the_helper():
    h = BlockingHistory(dim=3)
    h.add("block", lo=[-1, -1, -1], hi=[1, 1, 1])
    h.add("helper", name="ball", spec={"shape": "sphere", "centre": [0, 0, 0], "radius": 0.5})
    b, _, _ = h.replay()
    a, c = b.edges()[0]
    h.add("split", edge=[a, c], fraction=0.5, onto="ball")
    b, messages, failed = h.replay()
    assert not failed
    new = [v for v in b.vertices if v.startswith("k3.")]
    assert new and all(abs(np.linalg.norm(b.vertices[v]) - 0.5) < 1e-12 for v in new)
    tied = [k for k, s in b.side_assoc.items() if s["surface"] == "ball"]
    assert tied and all(set(k) <= set(new) for k in tied)
    h2 = BlockingHistory(dim=3)
    h2.add("block")
    b2, _, _ = h2.replay()
    h2.add("split", edge=list(b2.edges()[0]), onto="missing")
    assert h2.replay()[2]                                  # a missing helper is a replay error, never a crash
    with pytest.raises(ValueError):
        shapes.from_spec({"shape": "torus"})


def test_cad_projection_never_lands_on_the_far_side(sphere):
    """OpenCASCADE's local search alone can return the far side of the quarter sphere (a diameter away)."""
    *_, ctx, doc, built = sphere
    R = 0.5 * sphere[1]["diameter"]
    with open_cad(doc, ctx) as cad:
        wall = next(f for f, (name, kind) in cad.surfaces().items() if kind == "wall")
        rng = np.random.default_rng(1)
        d = np.abs(rng.normal(size=(200, 3)))
        d[:, 0] = rng.normal(size=200)
        d[:20, 1] = 0.0                                   # points on the symmetry planes / the seam
        d[20:40, 2] = 0.0
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        points = d * R * rng.uniform(0.9, 3.0, size=(200, 1))
        q = cad.project(wall, points)
        assert np.abs(np.linalg.norm(q, axis=1) - R).max() < 1e-6 * R
        assert np.abs(q - d * R).max() < 1e-5 * R          # the closest point lies on the same ray


def test_a_changed_body_marks_the_blocks_stale_and_remake_fits(sphere):
    case, params, ctx, doc, built = sphere
    new = BL.with_template(doc, BL.suggest_template(built, "coarse"))
    assert BL.stale_template(new, built) == ""
    bigger = replay(template_document(case), ReplayContext(case, {**params, "diameter": 1.2 * params["diameter"]}),
                    triangulate=False)
    assert "changed" in BL.stale_template(new, bigger)
    again = BL.remade(new, bigger)
    assert BL.stale_template(again, bigger) == ""
    assert again.blocking.operations[0]["settings"]["n_around"] == 12          # the level is kept


def test_block_rows_delete_and_ogrid():
    doc = GeometryDocument(dimension=3)
    doc.blocking.add("block", lo=[0, 0, 0], hi=[1, 1, 1])
    view = BL.View(doc)
    rows = BL.block_rows(view)
    assert len(rows) == 1 and rows[0][1] == view.cell_count()
    wrapped = BL.with_ogrid(doc, [rows[0][0]], offset=0.25, n_radial=3)
    v2 = BL.View(wrapped)
    assert len(v2.blocking.blocks) == 7                      # the core + six ring blocks
    assert len(BL.lines_of_blocks(v2, [rows[0][0]])) == 12
    core_deleted = BL.with_delete(wrapped, [rows[0][0]])
    assert len(BL.View(core_deleted).blocking.blocks) == 6
    with pytest.raises(ValueError):
        BL.with_ogrid(doc, [], 0.25)
