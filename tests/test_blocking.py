# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Structured blocking (aeroflowsim/blocking/): the model and its edits, spacing laws, association and projection,
the block mesher and the quality measures.

Every measurement is first tried on a case with a known answer: the unit cube (exact nodes and volume), a cylinder
whose mesh volume is the volume of the inscribed prism, a sphere whose nodes must lie on it, a cell that is folded on
purpose."""

import math

import numpy as np
import pytest

from aeroflowsim import checks, mesh_quality
from aeroflowsim.blocking import Blocking, association, shapes, spacing
from aeroflowsim.blocking.mesher import mesh_blocking, tfi_2d, tfi_3d, winslow
from aeroflowsim.blocking.operations import BlockingHistory
from aeroflowsim.blocking.templates import sphere_ogrid, structured_mesh_from_blocks
from aeroflowsim.geometry_model.document import GeometryDocument, open_cad
from aeroflowsim.geometry_model.operations3d import Sphere
from aeroflowsim.mesh import HEXAHEDRON, QUAD, TRIANGLE, WEDGE, Mesh
from aeroflowsim.simple_meshes import box_mesh_3d
from aeroflowsim.structured_mesh import structured_mesh


def cube(n=4):
    b = Blocking(3)
    block = b.add_block((0, 0, 0), (1, 1, 1))
    v = b.blocks[block]
    for other in (v[1], v[3], v[4]):
        b.set_count(v[0], other, n)
    return b, block


def sorted_nodes(mesh):
    return mesh.nodes[np.lexsort((mesh.nodes[:, 2], mesh.nodes[:, 1], mesh.nodes[:, 0]))]


# ---- model -------------------------------------------------------------------------------------

def test_unit_cube_is_exact():
    b, _ = cube(4)
    mesh, ref = mesh_blocking(b), box_mesh_3d(4)
    assert mesh.n_cells == 64 and np.all(mesh.cell_types == HEXAHEDRON)
    assert np.abs(sorted_nodes(mesh) - sorted_nodes(ref)).max() == 0.0
    assert abs(mesh.cell_volumes.sum() - 1.0) < 1e-14 and mesh.cell_volumes.min() > 0.0
    assert [p.name for p in mesh.patches] == ["unnamed"]          # nobody named the sides yet
    assert any("no boundary name" in text for _, text in association.report(b))


def test_split_keeps_ids_counts_and_names():
    b, block = cube(4)
    v = b.blocks[block]
    b.associate(b.block_sides(block)[(1, 0)], None, "floor", "wall")
    b.set_law(v[0], v[4], {"kind": "geometric", "h1": 0.05})
    made = b.split(v[0], v[1], 0.25, op="k2")
    assert sorted(made["vertices"].values()) == ["k2.v1", "k2.v2", "k2.v3", "k2.v4"] and made["blocks"] == ["k2.b1"]
    assert set(v) <= set(b.vertices) and block in b.blocks          # old ids are untouched
    assert b.count(v[0], "k2.v1") == 1 and b.count("k2.v1", v[1]) == 3 and b.cell_count() == 64
    assert sum(1 for a in b.side_assoc.values() if a["patch"] == "floor") == 2     # both pieces keep the name
    assert ("k2.v1", "k2.v3") in b.laws                              # the new edge across the cut keeps the law
    mesh = mesh_blocking(b)
    assert mesh.n_cells == 64 and abs(mesh.cell_volumes.sum() - 1.0) < 1e-14
    assert abs(mesh.face_areas[mesh.patch("floor").faces].sum() - 1.0) < 1e-14
    dz = np.unique(np.round(mesh.nodes[:, 2], 12))
    assert abs(dz[1] - 0.05) < 1e-12                                 # exact first cell on every linked edge


def test_delete_merge_and_refusals():
    b, block = cube(2)
    v = b.blocks[block]
    b.split(v[0], v[1], 0.5, op="k2")
    b.delete(["k2.b1"])
    assert len(b.blocks) == 1 and len(b.vertices) == 8
    with pytest.raises(ValueError, match="squeezed"):
        b.merge([(v[0], v[3])])                                      # one pair only: not a wedge
    with pytest.raises(ValueError, match="not the two ends"):
        b.merge([(v[0], v[6])])
    with pytest.raises(ValueError, match="no block edge"):
        b.set_count(v[0], v[6], 3)


def test_wedge_block_gives_prisms_with_the_exact_volume():
    b, block = cube(4)
    v = b.blocks[block]
    b.merge([(v[0], v[3]), (v[4], v[7])])                            # the face i = 0 collapses to the edge v0 - v4
    mesh = mesh_blocking(b)
    assert set(np.unique(mesh.cell_types)) == {HEXAHEDRON, WEDGE}
    assert np.count_nonzero(mesh.cell_types == WEDGE) == 16
    assert abs(mesh.cell_volumes.sum() - 0.5) < 1e-14 and mesh.cell_volumes.min() > 0.0
    assert np.nanmin(mesh_quality.determinant(mesh)) > 0.0


def test_triangle_block_in_2d():
    b = Blocking(2)
    block = b.add_block((0, 0), (1, 1))
    v = b.blocks[block]
    b.merge([(v[0], v[3])])
    mesh = mesh_blocking(b)
    assert set(np.unique(mesh.cell_types)) == {QUAD, TRIANGLE} and abs(mesh.cell_volumes.sum() - 0.5) < 1e-14


def test_ogrid_full_half_and_quarter():
    for through_sides, ring in (((), 6), (((1, 0),), 5), (((1, 0), (2, 0)), 4)):
        b, block = cube(4)
        sides = b.block_sides(block)
        for ds in through_sides:
            b.associate(sides[ds], None, "symmetry", "symmetry")
        made = b.ogrid([block], through=[sides[ds] for ds in through_sides], offset=0.25, n_radial=3, op="k2")
        assert len(made["blocks"]) == ring and len(b.blocks) == ring + 1 and not b.check()
        mesh = mesh_blocking(b)
        assert abs(mesh.cell_volumes.sum() - 1.0) < 1e-13 and mesh.cell_volumes.min() > 0.0
        assert np.nanmin(mesh_quality.determinant(mesh)) > 0.0
        if through_sides:                                             # the whole plane keeps its boundary name
            area = mesh.face_areas[mesh.patch("symmetry").faces].sum()
            assert abs(area - len(through_sides)) < 1e-13
    with pytest.raises(ValueError, match="offset"):
        b.ogrid([block], offset=0.7)


def test_ogrid_in_2d_and_edge_classes():
    b = Blocking(2)
    block = b.add_block((0, 0), (2, 1))
    v = b.blocks[block]
    b.ogrid([block], offset=0.2, n_radial=2, op="k2")
    assert len(b.blocks) == 5
    assert len(b.edge_class(v[0], "k2.v1")) == 4                     # the four radial edges are linked
    b.set_count(v[0], v[1], 6)
    assert b.count("k2.v1", "k2.v2") == 6                            # ... and the inner edge follows the outer one
    mesh = mesh_blocking(b)
    assert abs(mesh.cell_volumes.sum() - 2.0) < 1e-13 and mesh.n_cells == b.cell_count()


def test_history_replay_undo_redo_and_stable_ids():
    history = BlockingHistory(dim=3)
    history.add("block", lo=[0, 0, 0], hi=[1, 1, 1])
    history.add("split", edge=["k1.v1", "k1.v2"], fraction=0.5)
    before = history.copy()
    history.add("ogrid", blocks=["k1.b1"], offset=0.25, n_radial=2)
    after = history.copy()
    first, messages, failed = after.replay()
    assert not messages and not failed and len(first.blocks) == 8
    assert after.replay()[0] == first                                 # replay is exact
    assert before.replay()[0] == BlockingHistory.from_dict(before.to_dict()).replay()[0]     # undo, across a save
    # changing an earlier step keeps every id of the later ones
    after.change("k2", fraction=0.3)
    moved = after.replay()[0]
    assert set(moved.blocks) == set(first.blocks) and set(moved.vertices) == set(first.vertices)
    assert abs(moved.vertices["k2.v1"][0] - 0.3) < 1e-15
    # an unrelated step inserted before does not rename anything
    after.add("count", index=1, edge=["k1.v1", "k1.v4"], n=5)
    assert set(after.replay()[0].blocks) == set(first.blocks)
    # a step that cannot run becomes a message, not a crash
    after.add("delete", blocks=["nothing"])
    _, messages, failed = after.replay()
    assert failed and messages[0][0] == "error" and "nothing" in messages[0][1]
    with pytest.raises(ValueError, match="unknown setting"):
        history.add("split", edg=[])


def test_document_saves_the_blocking_only_when_there_is_one():
    doc = GeometryDocument([Sphere("op1", radius=0.05)], dimension=3)
    assert doc.to_dict()["format"] == 2 and "blocking" not in doc.to_dict()      # old files are unchanged
    doc.blocking.add("block", lo=[0, 0, 0], hi=[1, 1, 1])
    data = doc.to_dict()
    assert data["format"] == 3 and GeometryDocument.from_dict(data) == doc
    assert doc.copy().blocking.replay()[0] == doc.blocking.replay()[0]


def test_check_finds_a_folded_block():
    b, block = cube(2)
    v = b.blocks[block]
    b.move_vertex(v[0], (2.0, 2.0, 2.0))
    assert any("folded" in text for _, text in b.check())
    with pytest.raises(ValueError, match="folded"):
        mesh_blocking(b)


# ---- spacing laws ------------------------------------------------------------------------------

LAWS = [{"kind": "geometric", "h1": 0.01}, {"kind": "geometric", "h1": 0.01, "h2": 0.02},
        {"kind": "bigeometric", "h1": 0.01, "r1": 1.2, "h2": 0.02, "r2": 1.3}, {"kind": "tanh", "h1": 0.01},
        {"kind": "tanh", "h1": 0.01, "h2": 0.03}, {"kind": "tanh", "h1": 0.2}, {"kind": "geometric", "ratio": 1.1},
        {"kind": "table", "t": [0.0, 0.1, 0.5, 1.0]}]


@pytest.mark.parametrize("law", LAWS, ids=lambda law: "-".join(law))
def test_laws_are_monotone_and_meet_their_end_spacings_exactly(law):
    length = 2.5
    t = spacing.fractions(law, 30, length)
    sizes = np.diff(t) * length
    assert len(t) == 31 and t[0] == 0.0 and t[-1] == 1.0 and sizes.min() > 0.0
    if "h1" in law:
        assert abs(sizes[0] - law["h1"]) < 1e-13
    if "h2" in law:
        assert abs(sizes[-1] - law["h2"]) < 1e-13


def test_geometric_ratio_is_constant_and_bigeometric_has_a_uniform_middle():
    sizes = np.diff(spacing.fractions({"kind": "geometric", "h1": 0.01}, 20, 1.0))
    ratios = sizes[2:-1] / sizes[1:-2]
    assert np.ptp(ratios) < 1e-9 and ratios[0] > 1.0
    sizes = np.diff(spacing.fractions(LAWS[2], 40, 1.0))
    assert abs(sizes[1] / sizes[0] - 1.2) < 1e-9 and abs(sizes[-2] / sizes[-1] - 1.3) < 1e-9
    assert np.count_nonzero(np.abs(sizes - sizes.max()) < 1e-12) > 5       # the equal cells in the middle
    assert spacing.describe({"kind": "tanh", "h1": 0.01, "h2": 0.01}, 40, 1.0)["max_ratio"] < \
        spacing.describe({"kind": "geometric", "h1": 0.01, "h2": 0.01}, 40, 1.0)["max_ratio"] + 0.2


def test_law_messages():
    with pytest.raises(ValueError, match="too thick"):
        spacing.fractions({"kind": "geometric", "h1": 0.1, "h2": 0.1}, 30, 1.0)
    with pytest.raises(ValueError, match="unknown spacing law"):
        spacing.check_law({"kind": "cubic"})
    with pytest.raises(ValueError, match="needs h1"):
        spacing.check_law({"kind": "bigeometric", "h1": 1.0})


# ---- transfinite interpolation -----------------------------------------------------------------

def test_tfi_reproduces_an_affine_block_with_any_clustering():
    t = spacing.fractions({"kind": "geometric", "h1": 0.02}, 8, 1.0)
    u = np.linspace(0.0, 1.0, 6)
    a = np.array([[1.0, 0.2, 0.1], [0.3, 1.5, 0.2], [0.1, 0.4, 2.0]])
    grid = np.stack(np.meshgrid(t, u, t, indexing="ij"), axis=-1) @ a.T
    filled = grid.copy()
    filled[1:-1, 1:-1, 1:-1] = 0.0
    assert np.abs(tfi_3d(filled) - grid).max() < 1e-13
    face = grid[:, :, 0]
    assert np.abs(tfi_2d(face[:, 0], face[:, -1], face[0, :], face[-1, :]) - face).max() < 1e-13
    smooth = winslow(grid, 20)                                         # a uniform-in-each-direction... stays valid
    assert np.all(np.isfinite(smooth)) and np.abs(smooth[0] - grid[0]).max() == 0.0


# ---- association and projection ----------------------------------------------------------------

def test_sphere_in_a_box_nodes_lie_on_the_sphere():
    b = Blocking(3)
    block = b.add_block((-1.2, -1.2, -1.2), (1.2, 1.2, 1.2))
    b.ogrid([block], offset=0.3, n_radial=6, op="k2")
    b.delete([block])
    g = shapes.Geometry()
    g.add("sphere", shapes.Sphere((0, 0, 0), 0.5), "wall", "wall")
    for axis in range(3):
        for sign in (-1.0, 1.0):
            normal = np.eye(3)[axis] * sign
            g.add(f"box{axis}{sign:+.0f}", shapes.Plane(1.2 * normal, normal), "farfield", "farfield")
    rows = association.associate_automatically(b, g)
    assert len(rows) == 12 and all(row["surface"] for row in rows) and not association.report(b)
    assert sum(row["surface"] == "sphere" for row in rows) == 6
    errors = []
    for n in (4, 8, 16):
        for a, c in b.edges():
            if b.count(a, c) != 6 or "k2" not in a + c:
                pass
        v = sorted(b.vertices)
        for a, c in b.edges():
            if not (a.startswith("k2") ^ c.startswith("k2")):
                b.set_count(a, c, n)
        mesh = mesh_blocking(b, g)
        assert association.boundary_distance(mesh, g, {"wall": "sphere"}) < 1e-9 * 0.5
        assert mesh.cell_volumes.min() > 0.0 and np.nanmin(mesh_quality.determinant(mesh)) > 0.2
        errors.append(abs(mesh.cell_volumes.sum() - (2.4**3 - 4.0 / 3.0 * math.pi * 0.5**3)))
    assert errors[1] < errors[0] / 3.0 and errors[2] < errors[1] / 3.0        # second order towards the CAD volume
    assert v


def test_cylinder_ogrid_has_the_volume_of_the_inscribed_prism():
    """A pipe: the butterfly O-grid in the cross-section. The mesh has straight edges, so its volume is that of the
    regular polygon through the wall nodes times the length (exact to round-off), and that polygon tends to the
    circle at second order."""
    radius, length = 0.5, 2.0
    g = shapes.Geometry()
    g.add("pipe", shapes.Cylinder((0, 0, 0), (0, 0, 1), radius), "wall", "wall")
    g.add("in", shapes.Plane((0, 0, 0), (0, 0, 1)), "inlet", "inlet")
    g.add("out", shapes.Plane((0, 0, length), (0, 0, 1)), "outlet", "outlet")
    errors = []
    for n in (4, 8, 16):
        b = Blocking(3)
        half = radius / math.sqrt(2.0)
        block = b.add_block((-half, -half, 0.0), (half, half, length))
        sides = b.block_sides(block)
        v = b.blocks[block]
        b.set_count(v[0], v[1], n)
        b.set_count(v[0], v[3], n)
        b.set_count(v[0], v[4], 3)
        b.ogrid([block], through=[sides[(2, 0)], sides[(2, 1)]], offset=0.25, n_radial=3, op="k2")
        rows = association.associate_automatically(b, g)
        assert {row["surface"] for row in rows} == {"pipe", "in", "out"}
        mesh = mesh_blocking(b, g)
        sides_n = 4 * n
        polygon = 0.5 * sides_n * radius**2 * math.sin(2.0 * math.pi / sides_n) * length
        assert abs(mesh.cell_volumes.sum() / polygon - 1.0) < 1e-10
        assert association.boundary_distance(mesh, g, {"wall": "pipe"}) < 1e-9 * radius
        assert np.nanmin(mesh_quality.determinant(mesh)) > 0.0
        errors.append(abs(mesh.cell_volumes.sum() - math.pi * radius**2 * length))
    assert 3.5 < errors[0] / errors[1] < 4.5 and 3.5 < errors[1] / errors[2] < 4.5


def test_cone_and_wing_section_surfaces():
    cone = shapes.Cone((0, 0, 0), (1, 0, 0), 20.0)
    points = np.random.default_rng(1).uniform(-1.0, 1.0, (200, 3)) + [2.0, 0.0, 0.0]
    on = cone.project(points)
    r, x = np.hypot(on[:, 1], on[:, 2]), on[:, 0]
    assert np.abs(r - x * math.tan(math.radians(20.0))).max() < 1e-12
    assert np.abs(cone.project(on) - on).max() < 1e-12                 # a point on the cone stays
    # the closest point: the step is along the cone's normal
    step = points - on
    generator = on / np.linalg.norm(on, axis=1, keepdims=True)
    assert np.abs(np.einsum("ij,ij->i", step, generator)).max() < 1e-10
    # a NACA 0012 section swept along z
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, 200)))
    y = 0.6 * (0.2969 * np.sqrt(x) - 0.126 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4)
    upper = shapes.Polyline(np.column_stack([x, y]))
    wing = shapes.Extruded(upper)
    probe = np.array([[0.3, 0.2, 0.7], [0.8, 0.1, -0.2]])
    on = wing.project(probe)
    assert np.abs(on[:, 2] - probe[:, 2]).max() == 0.0
    assert np.abs(upper.project(np.column_stack([on[:, :2], [0.0, 0.0]])) - np.column_stack([on[:, :2], [0, 0]])).max() \
        < 1e-14
    assert abs(upper.locate(upper.evaluate(np.array([0.37]))[0]) - 0.37) < 1e-12


def test_block_on_a_naca_section_follows_it():
    """A block whose lower side is the upper surface of a NACA 0012 (extruded): the wall nodes lie on the section."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, 400)))
    y = 0.6 * (0.2969 * np.sqrt(x) - 0.126 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4)
    g = shapes.Geometry()
    g.add("wing", shapes.Extruded(shapes.Polyline(np.column_stack([x, y]))), "wall", "wall")
    b = Blocking(3)
    block = b.add_block((0.1, 0.05, 0.0), (0.9, 0.5, 0.3))
    v = b.blocks[block]
    b.associate(b.block_sides(block)[(1, 0)], "wing", "wall", "wall")
    b.set_count(v[0], v[1], 20)
    b.set_law(v[0], v[3], {"kind": "tanh", "h1": 1e-3})
    mesh = mesh_blocking(b, g)
    assert association.boundary_distance(mesh, g, {"wall": "wing"}) < 1e-9
    assert mesh.cell_volumes.min() > 0.0 and np.nanmin(mesh_quality.determinant(mesh)) > 0.0
    wall_cells = mesh.owner[mesh.patch("wall").faces]
    height = mesh.cell_volumes[wall_cells] / mesh.face_areas[mesh.patch("wall").faces]
    assert abs(np.median(height) - 1e-3) < 5e-5                         # the first layer the law asked for


def test_blocks_on_a_cad_sphere():
    """The same through the CAD kernel: block faces tied to an OpenCASCADE face (the path a STEP body takes)."""
    doc = GeometryDocument([Sphere("op1", radius=0.05)], dimension=3)
    b = Blocking(3)
    block = b.add_block((-0.2, -0.2, -0.2), (0.2, 0.2, 0.2))
    made = b.ogrid([block], offset=0.3, n_radial=3, op="k2")
    b.delete([block])
    for v, inner in made["vertices"].items():
        b.move_vertex(inner, b.vertices[v] * 0.15)
    for a, c in b.edges():
        if a.startswith("k2") == c.startswith("k2"):
            b.set_count(a, c, 4)
    with open_cad(doc) as cad:
        assert cad.surfaces() == {"op1:surface": ("wall", "wall")}
        rows = association.associate_automatically(b, cad, tolerance=0.5)
        assert sum(row["surface"] == "op1:surface" for row in rows) == 6
        mesh = mesh_blocking(b, cad)
        assert association.boundary_distance(mesh, cad, {"wall": "op1:surface"}) < 1e-9 * 0.05
    radius = np.linalg.norm(mesh.nodes[np.unique(mesh.face_nodes[mesh.patch("wall").faces])], axis=1)
    assert np.abs(radius - 0.05).max() < 1e-9 * 0.05 and mesh.cell_volumes.min() > 0.0


def test_blocks_on_a_step_body(tmp_path):
    """A STEP file (a cylinder written by the CAD kernel, read back as an imported solid): blocks tied to its faces."""
    from aeroflowsim.geometry_model.document import ReplayContext
    from aeroflowsim.geometry_model.kernel import gmsh_session
    from aeroflowsim.geometry_model.operations3d import ImportSolid
    path = tmp_path / "pin.step"
    with gmsh_session() as gmsh:
        gmsh.model.occ.addCylinder(0, 0, 0, 0, 0, 0.2, 0.05)
        gmsh.model.occ.synchronize()
        gmsh.write(str(path))
    doc = GeometryDocument([ImportSolid("op1", file=str(path), unit="m")], dimension=3)
    b = Blocking(3)
    half = 0.05 / math.sqrt(2.0)
    block = b.add_block((-half, -half, 0.0), (half, half, 0.2))
    sides = b.block_sides(block)
    b.ogrid([block], through=[sides[(2, 0)], sides[(2, 1)]], offset=0.25, n_radial=2, op="k2")
    with open_cad(doc, ReplayContext(folder=tmp_path)) as cad:
        assert len(cad.surfaces()) == 3
        rows = association.associate_automatically(b, cad)
        assert all(row["surface"] for row in rows)
        mesh = mesh_blocking(b, cad)
    # every face of the imported solid is a wall: the nodes between the two ends lie on the cylinder, to round-off
    nodes = mesh.nodes[np.unique(mesh.face_nodes[mesh.patch("wall").faces])]
    between = (nodes[:, 2] > 1e-9) & (nodes[:, 2] < 0.2 - 1e-9)
    on_ends = np.minimum(np.abs(nodes[:, 2]), np.abs(nodes[:, 2] - 0.2)) < 1e-12
    assert np.all(between | on_ends) and between.sum() > 50
    assert np.abs(np.hypot(nodes[between, 0], nodes[between, 1]) - 0.05).max() < 1e-9 * 0.05
    assert abs(mesh.cell_volumes.sum() / (0.5 * 32 * 0.05**2 * math.sin(2 * math.pi / 32) * 0.2) - 1.0) < 1e-9


# ---- 2D regression: the O-grid and C-grid as blocks ----------------------------------------------

def _body(name, **changes):
    from aeroflowsim.parameters import defaults
    from aeroflowsim.shapes import SHAPE_KEY, find_shapes, make_profile, shape_parameters
    key = next(s.key for s in find_shapes().values() if s.name == name)
    return make_profile({**defaults(shape_parameters()), SHAPE_KEY: name,
                         **{f"{key}.{k}": v for k, v in changes.items()}})


def _settings(**changes):
    from aeroflowsim.structured_mesh import StructuredSettings
    values = dict(n_body=160, n_normal=60, n_wake=50, first_height=1e-3, max_growth=1.35, far_distance=20.0)
    return StructuredSettings(**{**values, **changes})


BODIES = {"NACA": ("NACA 4-digit airfoil", {}), "CYLINDER": ("Circular cylinder", {"diameter": 1.0}),
          "SPHERE": ("Sphere", {"diameter": 1.0})}


@pytest.mark.parametrize("which, changes", [("NACA", {}), ("NACA", {"half": True}), ("CYLINDER", {}),
                                            ("CYLINDER", {"half": True}), ("SPHERE", {}),
                                            ("NACA", {"n_body": 82, "n_wake": 7, "n_normal": 33})])
def test_2d_templates_give_the_same_mesh_as_before(which, changes):
    from scipy.spatial import cKDTree
    name, shape_changes = BODIES[which]
    profile, settings = _body(name, **shape_changes), _settings(**changes)
    old, new = structured_mesh(profile, settings), structured_mesh_from_blocks(profile, settings)
    assert (old.n_cells, old.n_nodes, old.n_faces) == (new.n_cells, new.n_nodes, new.n_faces)
    distance, index = cKDTree(old.nodes).query(new.nodes)
    assert distance.max() < 1e-12 and len(set(index.tolist())) == old.n_nodes       # the same nodes, each once
    assert {p.name: (p.type, p.count) for p in old.patches} == {p.name: (p.type, p.count) for p in new.patches}
    assert np.abs(np.sort(old.cell_volumes) - np.sort(new.cell_volumes)).max() < 1e-11
    assert old.axisymmetric == new.axisymmetric and old.info["grid"] == new.info["grid"]


# ---- sphere template, quality, checks ----------------------------------------------------------

@pytest.mark.parametrize("domain, rings", [("quarter", 4), ("half", 5), ("full", 6)])
def test_sphere_template(domain, rings):
    radius, far = 0.05, 0.25
    b, g = sphere_ogrid(radius=radius, far_radius=far, domain=domain, n_around=4, n_radial=12,
                        law={"kind": "geometric", "h1": 5e-4})
    assert len(b.blocks) == rings and not b.check() and not association.report(b)
    mesh = mesh_blocking(b, g)
    assert np.all(mesh.cell_types == HEXAHEDRON) and mesh.n_cells == b.cell_count()
    assert association.boundary_distance(mesh, g, {"wall": "sphere", "farfield": "far"}) < 1e-9 * radius
    assert mesh.cell_volumes.min() > 0.0 and np.nanmin(mesh_quality.determinant(mesh)) > 0.3
    wall = mesh.patch("wall").faces
    height = mesh.cell_volumes[mesh.owner[wall]] / mesh.face_areas[wall]
    assert np.abs(height / 5e-4 - 1.0).max() < 0.02                     # first layer (chord vs arc: within 2 %)
    share = {"quarter": 0.25, "half": 0.5, "full": 1.0}[domain]
    assert abs(mesh.face_areas[wall].sum() / (share * 4.0 * math.pi * radius**2) - 1.0) < 0.02
    results = {r.name: r.level for r in checks.run_mesh_checks(None, {}, mesh)}
    assert results["Determinant"] == "info" and results["Cell volumes"] == "info" and "Warpage" in results


def test_determinant_and_warpage_on_known_cells():
    mesh = box_mesh_3d(2)
    assert np.abs(mesh_quality.determinant(mesh) - 1.0).max() < 1e-13 and mesh_quality.warpage(mesh).max() < 1e-9
    # one corner of one hexahedron pushed through the opposite side: positive volume, negative determinant
    nodes = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
    cell = np.arange(8)[None, :]
    faces = np.array([[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]])
    bent = nodes.copy()
    bent[0] = [1.2, 1.2, 0.3]
    folded = Mesh.from_cells(bent, HEXAHEDRON, cell, {"all": ("wall", faces)})
    assert folded.cell_volumes[0] > 0.0 and mesh_quality.determinant(folded)[0] < 0.0
    result = {r.name: r for r in checks.run_mesh_checks(None, {}, folded)}["Determinant"]
    assert result.level == "error" and "folded" in result.message
    # a face with one corner lifted by its own side length: the two triangles meet at a known angle
    lifted = nodes.copy()
    lifted[6] = [1, 1, 2]
    warped = Mesh.from_cells(lifted, HEXAHEDRON, cell, {"all": ("wall", faces)})
    assert abs(mesh_quality.warpage(warped)[0] - 60.0) < 1e-9          # normals (0,0,1) and (-1,-1,1)/sqrt3 ...
    # a trapezium: determinant = short side / long side
    quad = Mesh.from_cells(np.array([[0, 0], [2, 0], [1.5, 1], [0.5, 1.0]]), QUAD, [[0, 1, 2, 3]],
                           {"all": ("wall", [[0, 1], [1, 2], [2, 3], [3, 0]])})
    assert abs(mesh_quality.determinant(quad)[0] - 0.5) < 1e-13


# ---- re-meshing only the changed blocks (mesher.MeshCache) ------------------------------------------

def _same_mesh(a, b):
    return (np.array_equal(a.nodes, b.nodes) and np.array_equal(a.cell_types, b.cell_types)
            and np.array_equal(a.cell_nodes, b.cell_nodes) and np.array_equal(a.owner, b.owner)
            and [p.name for p in a.patches] == [p.name for p in b.patches]
            and all(np.array_equal(p.faces, q.faces) for p, q in zip(a.patches, b.patches)))


def test_remesh_reuses_unchanged_pieces_and_gives_the_identical_mesh():
    """After an edit the cached re-mesh is bit for bit the mesh made from scratch; only the touched pieces are
    recomputed (a re-mesh without an edit recomputes nothing)."""
    from aeroflowsim.blocking.mesher import MeshCache
    b, g = sphere_ogrid(radius=0.05, far_radius=0.25, domain="quarter", n_around=4, n_radial=8,
                        law={"kind": "geometric", "h1": 5e-4})
    cache = MeshCache()
    first = mesh_blocking(b, g, cache=cache, geometry_key="sphere")
    assert first.info["pieces_reused"] == 0 and _same_mesh(first, mesh_blocking(b, g))
    again = mesh_blocking(b, g, cache=cache, geometry_key="sphere")
    assert again.info["pieces_computed"] == 0 and _same_mesh(again, first)
    total = again.info["pieces_reused"]
    # move one far-field vertex: the pieces that touch it change, the rest is reused
    v = max(b.vertices, key=lambda k: np.linalg.norm(b.vertices[k]))
    b.move_vertex(v, np.asarray(b.vertices[v]) * 1.05)
    edited = mesh_blocking(b, g, cache=cache, geometry_key="sphere")
    assert _same_mesh(edited, mesh_blocking(b, g)) and not np.array_equal(edited.nodes, first.nodes)
    assert 0 < edited.info["pieces_computed"] < total / 2
    # a different geometry key (the CAD changed) recomputes everything projected
    other = mesh_blocking(b, g, cache=cache, geometry_key="sphere, edited")
    assert other.info["pieces_computed"] > total / 2 and _same_mesh(other, edited)
    # with a geometry but no key nothing is reused (never a stale projection)
    assert "pieces_reused" not in mesh_blocking(b, g, cache=cache).info


def test_no_law_ever_gives_a_negative_cell():
    """Random laws, cell numbers and lengths: the nodes always increase strictly, or the law is refused in plain words
    (a two-sided geometric law with end cells 2.0 and 0.3 on 10 m once gave a cell of -0.5 m)."""
    rng = np.random.default_rng(7)
    refused = 0
    for _ in range(3000):
        n, length = int(rng.integers(2, 60)), float(rng.uniform(0.1, 10.0))
        a, c = (float(x) for x in length * 10.0 ** rng.uniform(-4, 0, 2))
        kind = rng.choice(["geometric1", "geometric2", "bigeometric", "tanh1", "tanh2"])
        law = {"geometric1": {"kind": "geometric", "h1": a}, "geometric2": {"kind": "geometric", "h1": a, "h2": c},
               "bigeometric": {"kind": "bigeometric", "h1": a, "r1": 1.2, "h2": c, "r2": 1.1},
               "tanh1": {"kind": "tanh", "h1": a}, "tanh2": {"kind": "tanh", "h1": a, "h2": c}}[kind]
        try:
            t = spacing.fractions(law, n, length)
        except ValueError as error:
            assert "cell" in str(error)
            refused += 1
            continue
        assert np.all(np.diff(t) > 0.0), (law, n, length)
        assert t[0] == 0.0 and t[-1] == 1.0
    assert 0 < refused < 3000
    with pytest.raises(ValueError, match="too different"):
        spacing.fractions({"kind": "geometric", "h1": 2.0, "h2": 0.3}, 20, 10.0)


# ---- cone O-grid template ---------------------------------------------------------------------------

@pytest.mark.parametrize("box, rings, open_end", [
    (([-0.5, 0, 0], [1.2, 0.5, 0.5]), 4, False),           # quarter domain, the base is a wall
    (([-0.5, 0, 0], [0.2, 0.5, 0.5]), 3, True),            # quarter domain ending at the base (supersonic cone)
    (([-0.5, 0, -0.5], [1.2, 0.5, 0.5]), 8, False),        # half domain (cut at z = 0 first)
    (([-0.5, -0.5, -0.5], [1.2, 0.5, 0.5]), 16, False),    # full domain (cut at y = 0 and z = 0 first)
])
def test_cone_template(box, rings, open_end):
    """Hexahedra only, no folded or squashed cell (determinant > 0.2), the tip a block corner in every domain, wall
    nodes on the cone or the base, and the volume converging at second order to box - cone (exact)."""
    from aeroflowsim.blocking.templates import cone_geometry
    length, rb = 0.2, 0.05
    lo, hi = (np.array(c, dtype=float) for c in box)
    errors = []
    for n in (8, 16, 32):
        b, g = cone_geometry({"box": [lo.tolist(), hi.tolist()], "n_around": n, "n_axial": 2 * n,
                              "n_radial": 2 * n, "law": {"kind": "geometric", "h1": 1e-3 * 8 / n}})
        assert len(b.blocks) == rings and not b.check() and not association.report(b)
        assert any(np.allclose(p, 0.0) for p in b.vertices.values())              # the tip is a vertex
        mesh = mesh_blocking(b, g)
        assert np.all(mesh.cell_types == HEXAHEDRON) and mesh.cell_volumes.min() > 0.0
        assert np.nanmin(mesh_quality.determinant(mesh)) > 0.2
        wall = np.unique(mesh.face_nodes[mesh.patch("wall").faces])
        p = mesh.nodes[wall[wall >= 0]]
        r = np.hypot(p[:, 1], p[:, 2])
        on_base = (np.abs(p[:, 0] - length) < 1e-12) & (r < rb * (1 - 1e-9))     # inside the base disk (not its rim)
        assert np.abs(r - rb * p[:, 0] / length)[~on_base].max() < 1e-9 * length  # every other wall node: on the cone
        assert open_end == (not on_base.any())                                    # an open end has no base wall
        share = np.prod([0.5 if lo[a] == 0.0 else 1.0 for a in (1, 2)])
        cone = share * np.pi * rb**2 * length / 3.0
        exact = np.prod(hi - lo) - cone
        errors.append(abs(mesh.cell_volumes.sum() - exact) / exact)
        names = {pt.name for pt in mesh.patches}
        assert names == ({"wall", "farfield", "symmetry"} if share < 1 else {"wall", "farfield"})
    assert errors[1] < errors[0] / 3.0 and errors[2] < errors[1] / 3.0


def test_copied_edge_is_the_source_moved():
    """An edge that copies another (Blocking.copy_edge) gets the source's nodes moved by the same offset, exactly,
    also when the source edge is curved by its spacing law; the copy survives a copy of the blocking and a split of
    the copied edge drops it (the halves are ordinary edges again)."""
    b = Blocking(3)
    block = b.add_block((0.0, 0.0, 0.0), (1.0, 2.0, 0.5))
    v = b.blocks[block]
    b.set_count(v[0], v[1], 7)
    b.set_law(v[0], v[1], {"kind": "geometric", "h1": 0.02}, linked=False)
    b.copy_edge(v[3], v[2], v[0], v[1])                       # the edge at y = 2 copies the edge at y = 0
    mesh = mesh_blocking(b)
    xs = lambda y: np.sort(mesh.nodes[(np.abs(mesh.nodes[:, 1] - y) < 1e-12) & (mesh.nodes[:, 2] == 0.0), 0])  # noqa: E731
    assert np.array_equal(xs(0.0), xs(2.0)) and abs(xs(0.0)[1] - 0.02) < 1e-12
    assert b.copy().edge_copies == b.edge_copies and "edge_copies" in b.to_dict()
    b.split(v[3], v[2], 0.5)
    assert not b.edge_copies
