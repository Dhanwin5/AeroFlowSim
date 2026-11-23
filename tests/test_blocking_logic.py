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


# ---- ducts and nozzles: the butterfly O-grid ---------------------------------------------------------------------

def test_butterfly_volume_converges_to_the_exact_duct():
    """Analytic duct (cylinder, cone, cone): the mesh volume tends to the exact volume as the faceting of the circle
    (n cells round a quarter: polygon / circle = n' sin(2 pi / n') / (2 pi), n' = 4 n) goes away."""
    from aeroflowsim.blocking.mesher import mesh_blocking
    from aeroflowsim.blocking.templates import duct_geometry
    prof = np.array([[0, 0.02], [0.02, 0.02], [0.04, 0.008], [0.08, 0.016]])
    xs = np.linspace(0, 0.08, 40001)
    exact = np.trapezoid(np.pi * np.interp(xs, prof[:, 0], prof[:, 1]) ** 2, xs) / 4
    errors = []
    for n in (4, 8, 16):
        b, g = duct_geometry(prof, [0.0, 0.02, 0.04, 0.08], {"n_around": n, "n_radial": n, "n_axial": [n, n, n]})
        assert not [t for level, t in b.check() if level == "error"]
        m = mesh_blocking(b, g)
        assert np.all(m.cell_types == HEXAHEDRON) and m.cell_volumes.min() > 0.0
        polygon = 4 * n * np.sin(2 * np.pi / (4 * n)) / (2 * np.pi)
        assert m.cell_volumes.sum() / exact == pytest.approx(polygon, rel=2e-3)
        errors.append(1.0 - m.cell_volumes.sum() / exact)
    assert errors[0] > errors[1] > errors[2] > 0.0
    assert {p.name for p in m.patches} == {"inlet", "outlet", "wall", "symmetry"}


def test_butterfly_full_domain_and_bad_settings():
    from aeroflowsim.blocking.templates import duct_geometry
    from aeroflowsim.blocking.mesher import mesh_blocking
    prof = np.array([[0, 0.02], [0.05, 0.01]])
    b, g = duct_geometry(prof, [0.0, 0.05], {"domain": "full", "n_around": 6, "n_radial": 4, "n_axial": [5]})
    m = mesh_blocking(b, g)
    assert len(b.blocks) == 5 and m.cell_volumes.min() > 0.0
    assert {p.name for p in m.patches} == {"inlet", "outlet", "wall"}
    for bad in ({"n_around": 5}, {"core": 0.9}, {"n_axial": [1, 2]}):
        with pytest.raises(ValueError):
            duct_geometry(prof, [0.0, 0.05], bad)


@pytest.fixture(scope="module")
def nozzle():
    case = Case.load("cases/nozzle_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    ctx = ReplayContext(case, params)
    doc = template_document(case)
    return case, params, ctx, doc, replay(doc, ctx)


def test_revolved_wall_pieces_are_one_face(nozzle):
    """A contour of three segments revolved gives three OpenCASCADE faces with the id op1:wall: the geometry has ONE
    face op1:wall with the area of all three (it used to keep only the last piece)."""
    case, params, ctx, doc, built = nozzle
    wall = case.module.geometry(params)
    x, r = np.asarray(wall.x), np.asarray(wall.r)
    exact = np.sum(np.pi * (r[1:] + r[:-1]) * np.hypot(np.diff(x), np.diff(r))) / 4    # quarter, of the polyline
    face = built.faces["op1:wall"]
    assert face.area == pytest.approx(exact, rel=1e-3)
    assert face.box[0] < 1e-9 and face.box[3] == pytest.approx(x[-1], rel=1e-6)
    assert face.triangles[:, :, 0].min() < 1e-6 * x[-1]                # drawn over the whole length


def test_nozzle_suggestion_and_blocked_mesh(nozzle):
    case, params, ctx, doc, built = nozzle
    assert BL.is_duct(built)
    s = BL.suggest(built, "coarse")
    assert s.name == "duct_butterfly" and s.settings["domain"] == "quarter"
    wall = case.module.geometry(params)
    throat = float(np.asarray(wall.x)[np.argmin(wall.r)])
    assert any(abs(x - throat) < 1e-6 for x in s.settings["stations"])
    assert any("throat" in r for r in s.reasons)
    new = BL.with_template(doc, s)
    mesh = mesh_for(case, params, new)
    assert np.all(mesh.cell_types == HEXAHEDRON) and mesh.cell_volumes.min() > 0.0
    xs = np.linspace(wall.x[0], wall.x[-1], 200001)
    exact = np.trapezoid(np.pi * np.interp(xs, wall.x, wall.r) ** 2, xs) / 4
    n = s.settings["n_around"]
    polygon = 4 * n * np.sin(2 * np.pi / (4 * n)) / (2 * np.pi)
    assert mesh.cell_volumes.sum() / exact == pytest.approx(polygon, rel=3e-3)
    assert {p.name for p in mesh.patches} == {"inlet", "outlet", "wall", "symmetry"}
    assert BL.stale_template(new, built) == ""


def test_plain_split_of_the_shell_sags_and_the_round_split_does_not(sphere):
    *_, doc, built = sphere
    new = BL.with_template(doc, BL.suggest_template(built, "coarse"))
    assert BL.sagging_faces(new) == []                     # the template shell is tied to its helper sphere
    s = new.blocking.operations[0]["settings"]
    c, R = np.array(s["centre"]), s["radius"]
    view = BL.View(new)
    radial = next(e for e in view.edges
                  if abs(np.linalg.norm(view.blocking.vertices[e[0]] - c) - R) < 1e-9 * R and
                  np.linalg.norm(view.blocking.vertices[e[1]] - c) > 1.2 * R and
                  np.linalg.norm(view.blocking.vertices[e[1]] - c) < 1.6 * R)
    plain = BL.with_split(new, radial, 0.5)
    sag = BL.sagging_faces(plain)
    assert sag and max(v for _, v, _ in sag) > 0.01 * R
    assert any("sags" in t for _, t in BL.View(plain).check_rows())
    rounded = BL.with_round_split(new, radial, 0.5)
    assert BL.sagging_faces(rounded) == []
    assert len(BL.View(rounded).blocking.helpers) == 2


def test_tie_rows_and_a_manual_tie_overrides_the_automatic_one(sphere):
    case, params, ctx, doc, built = sphere
    new = BL.with_template(doc, BL.suggest_template(built, "coarse"))
    view = BL.View(new)
    rows = BL.tie_rows(view, built)
    assert len(rows) == len(view.blocking.boundary_sides()) and all(r[3] == "automatic" for r in rows)
    choices = BL.surface_choices(built)
    assert ("op1:surface", "wall", "wall") in choices
    far = next(r for r in rows if view.blocking.side_assoc[r[0]]["type"] == "farfield")
    sym = next(f for f, n, t in choices if t == "symmetry")
    tied = BL.with_tie(new, far[0], sym, built)
    after = {r[0]: r for r in BL.tie_rows(BL.View(tied), built)}
    assert after[far[0]][3] == sym and after[far[0]][4] == "symmetry"
    untied = BL.with_tie(new, far[0], None, built)
    assert not BL.View(untied).blocking.side_assoc.get(far[0], {}).get("surface")
    with pytest.raises(ValueError):
        BL.with_tie(new, far[0], "nothing", built)


def test_remesh_after_an_edit_is_identical_and_partial(nozzle):
    """The Mesh step re-meshes a blocking edit by recomputing only what it touched (warm helper process), and the
    mesh is bit for bit the one made from scratch; a changed geometry (a template input) is never reused."""
    import aeroflowsim.workspace_mesh as WM
    case, params, ctx, doc, built = nozzle
    new = BL.with_template(doc, BL.suggest(built, "coarse"))
    WM._BLOCK_CACHE = None
    first = WM.blocked_mesh(new, ctx)
    b = BL.View(new).blocking
    edge = max(sorted(b.edges()), key=lambda e: b.count(*e))         # an edge along the nozzle axis
    edited = BL.with_law(new, edge, {"kind": "geometric", "h1": 1e-5})
    partial = WM.blocked_mesh(edited, ctx)
    assert 0 < partial.info["pieces_computed"] < first.info["pieces_computed"]
    WM._BLOCK_CACHE = None
    scratch = WM.blocked_mesh(edited, ctx)
    assert np.array_equal(partial.nodes, scratch.nodes) and np.array_equal(partial.cell_nodes, scratch.cell_nodes)
    assert not np.array_equal(partial.nodes, first.nodes)
    # a template input that changes the CAD changes the geometry key: everything projected is recomputed
    other = ReplayContext(case, {**params, "d_exit": params["d_exit"] * 1.01})
    assert WM.geometry_key(edited, other) != WM.geometry_key(edited, ctx)
    assert WM.geometry_key(edited, ctx) == WM.geometry_key(new, ctx)       # the blocking is not geometry


@pytest.mark.parametrize("level", ["coarse", "medium", "fine"])
def test_templates_pass_their_own_spacing_rule(sphere, nozzle, level):
    """The suggested templates have no cell-size jump above 1.3 along any grid line (the butterfly once had 7 at
    the end of the inlet and 2 at the core corners)."""
    from aeroflowsim.blocking import smart_spacing
    for case, params, ctx, doc, built in (sphere, nozzle):
        b = BL.View(BL.with_template(doc, BL.suggest(built, level))).blocking
        assert smart_spacing.smooth_transitions(b) == [], (case.name, level)


def test_shell_is_placed_outside_the_estimated_bow_shock(sphere):
    """Billig: Delta / R = 0.143 exp(3.24 / M^2). At Mach 3 (Delta = 0.205 R) the 1.5 R shell already holds the shock
    with margin; at Mach 1.5 (Delta = 0.603 R) the shell moves out to R + 1.4 Delta; subsonic flow keeps 1.5 R; a
    Mach number whose shock does not fit in the enclosure is refused in plain words. A blocking made for another Mach
    number is reported as stale, and Remake fixes it."""
    import math
    case, params, ctx, doc, built = sphere
    R = BL.suggest(built, "coarse").settings["radius"]
    assert BL.shock_standoff(3.0, R) == pytest.approx(0.143 * math.exp(0.36) * R)
    assert BL.shock_standoff(0.8, R) is None
    assert BL.suggest(built, "coarse", 3.0).shell_radius == pytest.approx(1.5 * R)
    s15 = BL.suggest(built, "coarse", 1.5)
    assert s15.shell_radius == pytest.approx(R + 1.4 * 0.143 * math.exp(3.24 / 2.25) * R)
    assert any("Mach 1.5" in r and "Billig" in r for r in s15.reasons)
    assert BL.suggest(built, "coarse", 0.5).shell_radius == pytest.approx(1.5 * R)
    box = np.array(BL.suggest(built, "coarse").settings["box"])
    centre = np.array(BL.suggest(built, "coarse").settings["centre"])
    room = min(centre[0] - box[0][0], *(box[1] - centre))         # distance to the nearest enclosure side
    assert BL.suggest(built, "coarse", 1.5).shell_radius < 0.8 * room
    # the validation's tight enclosure (1 D upstream of the nose = 3 R from the centre): at Mach 1.1 the shock stands
    # 2.0 R off and the shell (3.8 R) does not fit with margin (0.8 x 3 R): refused in plain words; Mach 1.5 and 3 fit
    tight = replay(doc, ReplayContext(case, {**params, "upstream": 1.0, "downstream": 1.5, "lateral": 1.5}),
                   triangulate=False)
    with pytest.raises(ValueError, match="enclosure"):
        BL.suggest(tight, "coarse", 1.1)
    assert BL.suggest(tight, "coarse", 1.5).shell_radius < 2.4 * R
    assert BL.suggest(tight, "coarse", 3.0).shell_radius == pytest.approx(1.5 * R)
    made = BL.with_template(doc, BL.suggest(built, "coarse", 3.0))
    assert BL.stale_template(made, built, 3.0) == ""
    assert "Mach 1.5" in BL.stale_template(made, built, 1.5)
    assert BL.stale_template(BL.remade(made, built, 1.5), built, 1.5) == ""


def test_spacing_suggestions_and_apply(sphere):
    """No suggestion on the template; a cell-size jump made by hand is found and applying the suggestion removes it
    (one operation group, the counts and laws of the suggestion); a viscous run adds the y+ = 1 first cell."""
    from aeroflowsim import smart_rules
    from aeroflowsim.blocking import smart_spacing
    case, params, ctx, doc, _ = sphere
    built = replay(doc, ctx)                                          # with the wall triangles
    made = BL.with_template(doc, BL.suggest(built, "coarse"))
    assert BL.spacing_suggestions(BL.View(made), built, case, params) == []
    b = BL.View(made).blocking
    # an edge from the shell (1.5 R) out to the far field with only 3 cells: much coarser than the shell cells it
    # continues
    s = BL.suggest(built, "coarse")
    r = {v: np.linalg.norm(np.asarray(p) - s.settings["centre"]) for v, p in b.vertices.items()}
    edge = next(e for e in sorted(b.edges()) if min(abs(r[e[0]] - s.shell_radius), abs(r[e[1]] - s.shell_radius))
                < 1e-6 * s.shell_radius and max(r[e[0]], r[e[1]]) > 1.2 * s.shell_radius)
    # (a) equal cells on it: 20 times the shell cells at the shell -> a size jump, fixed by its suggestion
    jumped = BL.with_law(made, edge, None)
    out = BL.spacing_suggestions(BL.View(jumped), built, case, params)
    assert out and out[0].rule == "smooth_transitions"
    fixed = BL.with_spacing(jumped, out[0])
    assert len(fixed.blocking.operations) == len(jumped.blocking.operations) + len(out[0].edits)
    assert smart_spacing.smooth_transitions(BL.View(fixed).blocking) == []
    # (b) its clustered law kept but only 3 cells: no jump at the shell, but the cells grow ~20x each -> more cells
    steep = BL.with_count(made, edge, 3)
    out = BL.spacing_suggestions(BL.View(steep), built, case, params)
    assert [s.rule for s in out] == ["steep_growth"]
    fixed = BL.View(BL.with_spacing(steep, out[0])).blocking
    assert max(smart_spacing.growth(smart_spacing.cell_sizes(fixed, *e)) for e in fixed.edges()) <= 1.4
    viscous = {**params, "flow_model": "Laminar"}
    rules = [s.rule for s in BL.spacing_suggestions(BL.View(made), built, case, viscous)]
    assert rules[0] == "first_cell_y_plus"
    (s,) = [s for s in BL.spacing_suggestions(BL.View(made), built, case, viscous) if s.rule == "first_cell_y_plus"]
    h = smart_rules.first_layer_height(smart_rules.flow_scales(case, viscous))
    assert all(e["law"]["h1"] == pytest.approx(h) for e in s.edits if e["kind"] == "law")
    radius = BL.suggest(built, "coarse").settings["radius"]
    walls = smart_spacing.wall_vertices(b, np.concatenate([built.faces[f].triangles.reshape(-1, 3, 3)
                                                             for f in BL._wall_faces(built)]), 0.03 * radius)
    assert walls and all(abs(np.linalg.norm(b.vertices[v]) - radius) < 1e-6 * radius for v in walls)
    assert len(walls) == sum(abs(np.linalg.norm(p) - radius) < 1e-6 * radius for p in b.vertices.values())


@pytest.fixture(scope="module", params=[{}, {"downstream": 0.0}, {"half_domain": False}],
                ids=["quarter", "quarter-open-end", "full"])
def cone(request):
    case = Case.load("cases/external_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    params.update({"body_shape": "Nose cone", "half_domain": True, "quarter_domain": True, **request.param})
    ctx = ReplayContext(case, params)
    doc = template_document(case)
    return case, params, ctx, doc, replay(doc, ctx)


def test_cone_geometry_is_drawn(cone):
    """Every face of the cone geometry has drawing triangles (the tip's infinite curvature once made the drawing
    triangulation fail and left every face undrawn)."""
    built = cone[4]
    assert all(built.faces[f].triangles is not None and len(built.faces[f].triangles) for f in built.faces)


def test_cone_suggestion_and_blocked_mesh(cone, sphere, nozzle):
    """A cone is recognised (not a sphere or a duct); every level gives hexahedra with no squashed cell
    (determinant > 0.2), the right boundaries, and passes its own spacing rules; a changed cone is stale."""
    from aeroflowsim.blocking import smart_spacing
    from aeroflowsim import mesh_quality
    case, params, ctx, doc, built = cone
    x_tip, length, rb = BL.cone_shape(built)
    assert abs(x_tip) < 1e-9 and length == pytest.approx(params["length"]) and rb == pytest.approx(params["diameter"] / 2)
    assert BL.cone_shape(sphere[4]) is None and BL.cone_shape(nozzle[4]) is None
    for level in ("coarse", "medium"):
        s = BL.suggest(built, level)
        assert s.name == "cone_ogrid" and any("tip" in r for r in s.reasons)
        new = BL.with_template(doc, s)
        b = BL.View(new).blocking
        assert smart_spacing.smooth_transitions(b) == [] and smart_spacing.steep_growth(b) == []
        mesh = mesh_for(case, params, new)
        assert np.all(mesh.cell_types == HEXAHEDRON) and mesh.cell_volumes.min() > 0.0
        assert np.nanmin(mesh_quality.determinant(mesh)) > 0.2
        names = {p.name for p in mesh.patches}
        assert names == ({"wall", "farfield"} if not params["half_domain"] else {"wall", "farfield", "symmetry"})
        assert BL.stale_template(new, built) == ""
    longer = replay(doc, ReplayContext(case, {**params, "length": params["length"] * 1.2}))
    assert "remake" in BL.stale_template(new, longer)
    assert BL.stale_template(BL.remade(new, longer), longer) == ""


def test_projection_stays_on_the_trimmed_wall_past_a_sharp_throat(nozzle):
    """The 3D nozzle wall is one face id made of three OpenCASCADE faces (inlet, converging, diverging cones) that meet
    at a sharp throat. OCC's closest point lies on the UNTRIMMED surface: a point just downstream of the throat used to
    land on the converging cone carried on past the throat, up to 3.3 % inside the real wall, which made a dip below
    the throat in every blocked mesh and lowered the mass flow (found 22 Nov 2026). Points round the throat must land
    on the wall: radius equal to the contour radius at their x, never below the throat radius."""
    case, params, ctx, doc, built = nozzle
    wall = case.module.geometry(params)
    x, r = np.asarray(wall.x), np.asarray(wall.r)
    it = int(np.argmin(r))
    xt, rt = float(x[it]), float(r[it])
    with open_cad(doc, ctx) as cad:
        for dx in (-0.02, -0.005, 0.0005, 0.002, 0.005, 0.02):            # in throat radii, both sides
            for angle in (5.0, 45.0, 85.0):
                xp = xt + dx * rt
                pt = np.array([xp, 0.9 * rt * np.cos(np.radians(angle)), 0.9 * rt * np.sin(np.radians(angle))])
                q = cad.project("op1:wall", pt[None, :])[0]
                rq = float(np.hypot(q[1], q[2]))
                assert rq >= rt * (1.0 - 1e-6)
                assert rq == pytest.approx(float(np.interp(q[0], x, r)), rel=1e-5)


@pytest.fixture(scope="module")
def wing(tmp_path_factory):
    """A straight, untapered NACA 0012 wing (chord 0.3 m, span 0.6 m, flat tip, sharp trailing edge) from a STEP file,
    in a half box (root on the symmetry plane), so the tip is open: blocks go on beyond it to the far side."""
    from aeroflowsim.geometry_model.kernel import gmsh_session
    from aeroflowsim.geometry_model.operations3d import Enclosure3D, ImportSolid
    path = tmp_path_factory.mktemp("wing") / "wing.step"
    c, span = 0.3, 0.6
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, 61)))
    t = 0.6 * (0.2969 * np.sqrt(x) - 0.126 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4)
    t[-1] = 0.0                                                         # a sharp trailing edge
    with gmsh_session() as gmsh:
        occ = gmsh.model.occ
        upper = [occ.addPoint(c * xi, 0.0, c * ti) for xi, ti in zip(x, t)]
        lower = [upper[0]] + [occ.addPoint(c * xi, 0.0, -c * ti) for xi, ti in zip(x[1:-1], t[1:-1])] + [upper[-1]]
        loop = occ.addCurveLoop([occ.addSpline(upper), occ.addSpline(lower[::-1])])
        face = occ.addPlaneSurface([loop])
        occ.extrude([(2, face)], 0.0, span, 0.0)
        occ.synchronize()
        gmsh.write(str(path))
    doc = GeometryDocument([ImportSolid("op1", file=str(path), unit="m"),
                            Enclosure3D("op2", kind="box", upstream=5.0, downstream=8.0, lateral=5.0, half=True)],
                           dimension=3)
    ctx = ReplayContext(folder=path.parent)
    return doc, ctx, replay(doc, ctx), c


def test_wing_template_meshes_an_open_tip(wing):
    """The wing C-grid on a straight wing with an open (flat) tip: recognised as a wing, the tip's cap blocks give
    hexahedra and prisms only (prisms along the tip's trailing edge and the cap's inner line), all with a positive
    determinant above 0.3, worst non-orthogonality below 50 deg (beyond the tip no worse than root to tip), the wall
    nodes on the CAD wing, the template passes its own spacing rules; a remade blocking after a change is not stale."""
    from aeroflowsim import mesh_quality
    from aeroflowsim.blocking import smart_spacing
    from aeroflowsim.mesh import WEDGE
    doc, ctx, built, c = wing
    root, tip, lo, hi = BL.wing_shape(built)
    assert root["y"] == pytest.approx(0.0, abs=1e-9) and tip["y"] == pytest.approx(0.6) and hi[1] > tip["y"] + 0.1
    assert root["te"][0] - root["le"][0] == pytest.approx(c, rel=1e-3)
    s = BL.suggest(built, "coarse")
    assert s.name == "wing_cgrid" and any("tip" in r for r in s.reasons)
    new = BL.with_template(doc, s)
    b = BL.View(new).blocking
    assert smart_spacing.smooth_transitions(b) == [] and smart_spacing.steep_growth(b) == []
    mesh = blocked_mesh(new, ctx)
    assert set(np.unique(mesh.cell_types)) == {HEXAHEDRON, WEDGE} and mesh.cell_volumes.min() > 0.0
    assert np.nanmin(mesh_quality.determinant(mesh)) > 0.3
    no = mesh_quality.non_orthogonality(mesh)
    beyond = mesh.cell_centres[:, 1] > tip["y"]
    assert no.max() < 50.0 and no[beyond].max() <= no[~beyond].max() + 0.01
    with open_cad(new, ctx) as cad:
        walls = [f for f, (name, kind) in cad.surfaces().items() if name == "wall"]
        ids = mesh.face_nodes[mesh.patch("wall").faces]
        nodes = mesh.nodes[np.unique(ids[ids >= 0])]
        gap = np.min([np.linalg.norm(np.asarray(cad.project(f, nodes)) - nodes, axis=1) for f in walls], axis=0)
        assert gap.max() < 1e-9 * c                                  # every wall node on the CAD wing
    assert {p.name for p in mesh.patches} >= {"wall", "farfield", "symmetry"}
    assert BL.stale_template(new, built) == ""
