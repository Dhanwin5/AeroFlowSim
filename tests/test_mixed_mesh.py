# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Mixed meshes (aeroflowsim/mixed_mesh.py): hexahedra near the body, pyramids on the interface, tetrahedra outside,
joined node for node, including where the interface meets a symmetry plane (quarter domains) and where the blocks end
on a flat wall at a different node spacing (a nozzle exit on its base)."""

import numpy as np
import pytest

from aeroflowsim.blocking import shapes, templates
from aeroflowsim.blocking.mesher import mesh_blocking
from aeroflowsim.blocking.model import Blocking
from aeroflowsim.mesh import HEXAHEDRON, PYRAMID, TETRA, Mesh
from aeroflowsim.mixed_mesh import OuterSurface, join_tetrahedra


def _rect(axis, value, lo, hi, h, keep=None):
    """A flat rectangle (axis = value) of right triangles of spacing h, without the cells where keep() is False."""
    o = [a for a in range(3) if a != axis]
    u = np.arange(lo[0], hi[0] + 1e-12, h)
    v = np.arange(lo[1], hi[1] + 1e-12, h)
    U, V = np.meshgrid(u, v, indexing="ij")
    P = np.zeros((U.size, 3))
    P[:, axis], P[:, o[0]], P[:, o[1]] = value, U.ravel(), V.ravel()
    ii = np.arange(U.size).reshape(U.shape)
    T = []
    for i in range(len(u) - 1):
        for j in range(len(v) - 1):
            if keep and not keep(0.5 * (u[i] + u[i + 1]), 0.5 * (v[j] + v[j + 1])):
                continue
            T += [[ii[i, j], ii[i + 1, j], ii[i + 1, j + 1]], [ii[i, j], ii[i + 1, j + 1], ii[i, j + 1]]]
    return P, np.array(T)


def _conformal(mesh):
    """The zones meet face to face through the pyramids: no hexahedron shares a face with a tetrahedron (that every
    face is shared by two cells or lies on a patch is checked by Mesh.from_cells itself)."""
    nI = mesh.n_interior_faces
    t = mesh.cell_types
    o, n = mesh.owner[:nI], mesh.neighbour[:nI]
    pair = {(int(a), int(b)) for a, b in zip(t[o], t[n])}
    return (HEXAHEDRON, TETRA) not in pair and (TETRA, HEXAHEDRON) not in pair


@pytest.fixture(scope="module")
def quarter_sphere():
    """A quarter-sphere O-grid in a small box (outer sides = the interface) inside a large quarter box."""
    R = 0.05
    lo, hi = np.array([-0.1, 0, 0]), np.array([0.1, 0.1, 0.1])
    g = shapes.Geometry()
    g.add("sphere", shapes.Sphere((0, 0, 0), R), "wall", "wall")
    g.add("far", shapes.BoxSurface(lo, hi), "unnamed", "farfield")
    g.add("symmetry_y", shapes.Plane((0, 0, 0), (0, 1, 0)), "symmetry", "symmetry")
    g.add("symmetry_z", shapes.Plane((0, 0, 0), (0, 0, 1)), "symmetry", "symmetry")
    b = Blocking(3)
    templates.sphere_blocks(b, op="t", radius=R, far_radius=0.2, box=[lo.tolist(), hi.tolist()], n_around=8,
                            n_radial=10, far_patch="unnamed")
    blocked = mesh_blocking(b, g)
    L, H = (-0.4, 0, 0), (0.4, 0.4, 0.4)
    outer = []
    for axis, value in ((0, L[0]), (0, H[0]), (1, H[1]), (2, H[2])):
        o = [a for a in range(3) if a != axis]
        outer.append(OuterSurface("farfield", "farfield", *_rect(axis, value, [L[o[0]], L[o[1]]],
                                                                  [H[o[0]], H[o[1]]], 0.8 / 12)))
    for axis in (1, 2):
        o = [a for a in range(3) if a != axis]
        outer.append(OuterSurface("symmetry", "symmetry", *_rect(axis, 0.0, [L[o[0]], L[o[1]]],
                                                                 [H[o[0]], H[o[1]]], 0.8 / 12), flat=True))
    return blocked, outer, R, 0.8 * 0.4 * 0.4 - np.pi * R ** 3 / 3


def test_quarter_sphere_joined_at_the_symmetry_planes(quarter_sphere):
    blocked, outer, R, exact = quarter_sphere
    mesh = join_tetrahedra(blocked, outer)
    n_hex = int(np.count_nonzero(mesh.cell_types == HEXAHEDRON))
    n_pyr = int(np.count_nonzero(mesh.cell_types == PYRAMID))
    assert n_hex == blocked.n_cells and n_pyr == 384 and np.count_nonzero(mesh.cell_types == TETRA) > 1000
    assert mesh.cell_volumes.min() > 0.0
    # the faceted sphere is a little smaller than the sphere: the fluid a little larger (polyhedron error only)
    assert mesh.cell_volumes.sum() == pytest.approx(exact, rel=1e-5)
    assert {p.name for p in mesh.patches} == {"wall", "symmetry", "farfield"}
    assert set(mesh.cell_zones) == {"blocked", "tetrahedra"} and len(mesh.cell_zones["blocked"]) == n_hex
    assert _conformal(mesh)
    # closed: the outward area vectors of the boundary add up to zero
    total = sum((mesh.face_normals[p.faces] * mesh.face_areas[p.faces][:, None]).sum(axis=0) for p in mesh.patches)
    assert np.abs(total).max() < 1e-12
    # the symmetry patch lies in the two planes y = 0 and z = 0 and nowhere else
    sym = next(p for p in mesh.patches if p.name == "symmetry")
    c = mesh.face_centres[sym.faces]
    assert np.all(np.minimum(np.abs(c[:, 1]), np.abs(c[:, 2])) < 1e-12)


def test_an_open_outer_boundary_is_refused(quarter_sphere):
    blocked, outer, *_ = quarter_sphere
    with pytest.raises(ValueError, match="not closed"):
        join_tetrahedra(blocked, outer[1:])                 # one far-field side left out


def test_no_interface_is_refused_in_plain_words(quarter_sphere):
    blocked, outer, *_ = quarter_sphere
    with pytest.raises(ValueError, match="no interface"):
        join_tetrahedra(blocked, outer, interface="exit")


@pytest.fixture(scope="module")
def nozzle_and_plume():
    """A square duct of hexahedra (quarter domain) whose exit is the interface, and a plume box of tetrahedra; the
    base wall round the exit is drawn at twice the duct's node spacing."""
    nx, ny = 10, 4
    X, Y = np.linspace(0, 1, nx + 1), np.linspace(0, 0.2, ny + 1)
    G = np.array(np.meshgrid(X, Y, Y, indexing="ij")).reshape(3, -1).T
    idx = np.arange(len(G)).reshape(nx + 1, ny + 1, ny + 1)
    hexes = [[idx[i, j, k], idx[i + 1, j, k], idx[i + 1, j + 1, k], idx[i, j + 1, k], idx[i, j, k + 1],
              idx[i + 1, j, k + 1], idx[i + 1, j + 1, k + 1], idx[i, j + 1, k + 1]]
             for i in range(nx) for j in range(ny) for k in range(ny)]

    def side(axis, i):
        sl = [slice(None)] * 3
        sl[axis] = i
        A = idx[tuple(sl)]
        return np.array([[A[a, b], A[a + 1, b], A[a + 1, b + 1], A[a, b + 1]]
                         for a in range(A.shape[0] - 1) for b in range(A.shape[1] - 1)])
    duct = Mesh.from_cells(G, HEXAHEDRON, np.array(hexes), {
        "inlet": ("inlet", side(0, 0)), "unnamed": ("farfield", side(0, nx)),
        "wall": ("wall", np.vstack([side(1, ny), side(2, ny)])),
        "symmetry": ("symmetry", np.vstack([side(1, 0), side(2, 0)]))}, dim=3)
    h = 0.1
    outer = [OuterSurface("base", "wall", *_rect(0, 1.0, [0, 0], [1, 1], h, lambda a, b: not (a < 0.2 and b < 0.2)),
                          flat=True),
             OuterSurface("outlet", "farfield", *_rect(0, 3.0, [0, 0], [1, 1], h)),
             OuterSurface("far", "farfield", *_rect(1, 1.0, [1, 0], [3, 1], h)),
             OuterSurface("far", "farfield", *_rect(2, 1.0, [1, 0], [3, 1], h))]

    def duct_or_plume(a, b):                                # the L-shaped symmetry planes
        return a >= 1 or b < 0.2
    for axis in (1, 2):
        outer.append(OuterSurface("symmetry", "symmetry", *_rect(axis, 0.0, [0, 0], [3, 1], h, duct_or_plume),
                                  flat=True))
    return duct, outer


def test_nozzle_exit_joined_to_a_plume(nozzle_and_plume):
    duct, outer = nozzle_and_plume
    mesh = join_tetrahedra(duct, outer)
    assert mesh.cell_volumes.min() > 0.0
    assert mesh.cell_volumes.sum() == pytest.approx(0.2 * 0.2 * 1 + 2 * 1 * 1, rel=1e-12)
    assert np.count_nonzero(mesh.cell_types == PYRAMID) == 16
    assert {p.name for p in mesh.patches} == {"inlet", "wall", "symmetry", "base", "outlet", "far"}
    assert _conformal(mesh)
    # the base wall ends exactly at the duct's lip nodes (spacing 0.05; the base's own spacing is 0.1)
    base = next(p for p in mesh.patches if p.name == "base")
    nodes = mesh.nodes[np.unique(mesh.face_nodes[base.faces][:, :3])]
    lip = nodes[(np.abs(nodes[:, 1] - 0.2) < 1e-12) & (nodes[:, 2] < 0.2 + 1e-12)]
    assert np.allclose(np.sort(lip[:, 2]), [0.0, 0.05, 0.1, 0.15, 0.2])


def test_workspace_blocks_near_the_sphere_and_tetrahedra_outside():
    """external_3d sphere (quarter domain): the template's blocks with the outer ring deleted; mesh_for fills the
    rest of the fluid with tetrahedra (the GUI's Mesh step and the command line go through mesh_for)."""
    from aeroflowsim.case import Case
    from aeroflowsim.geometry_model.document import open_cad, replay
    from aeroflowsim.gui import blocking_logic as BL
    from aeroflowsim.workspace_mesh import ReplayContext, mesh_for, template_document
    case = Case.load("cases/external_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    params.update({"body_shape": "Sphere", "half_domain": True, "quarter_domain": True})
    ctx = ReplayContext(case, params)
    doc = template_document(case)
    s = BL.suggest_template(replay(doc, ctx, triangulate=False), "coarse")
    new = BL.with_template(doc, s)
    with open_cad(new, ctx) as cad:
        blocking, _, failed = new.blocking.replay(cad)
    assert not failed
    R, c = s.settings["radius"], np.array(s.settings["centre"])
    outer = [b for b, verts in blocking.blocks.items()
             if max(np.linalg.norm(np.asarray(blocking.vertices[v]) - c) for v in verts) > 2.2 * R]
    mesh = mesh_for(case, params, BL.with_delete(new, outer))
    assert mesh.info["generator"] == "blocked + tetrahedra (mixed)"
    assert mesh.cell_volumes.min() > 0.0
    assert mesh.cell_volumes.sum() == pytest.approx(mesh.info["fluid_volume_exact"], rel=1e-5)
    assert {p.name for p in mesh.patches} == {"wall", "symmetry", "farfield"}
    assert _conformal(mesh)
    wall = next(p for p in mesh.patches if p.name == "wall")
    assert np.all(mesh.face_nodes[wall.faces][:, 3] >= 0)        # the wall is all hexahedral quads


def test_solver_across_the_interface_gives_the_all_hexahedra_answer():
    """Mach 3 sphere, coarse quarter O-grid: the shock layer lies in the blocks; the mixed mesh (outer ring of blocks
    replaced by tetrahedra) and the all-hexahedra mesh give the same stand-off distance (measured 20 Nov 2026:
    0.22140935 vs 0.22140934 R, both converged in about 780 iterations): nothing is reflected from the interface and
    the flow crosses it cleanly. ~40 s."""
    import aeroflowsim
    from aeroflowsim.case import Case
    from aeroflowsim.geometry_model.document import open_cad, replay
    from aeroflowsim.gui import blocking_logic as BL
    from aeroflowsim.workspace_mesh import ReplayContext, mesh_for, template_document
    from validation.euler3d_sphere import validate as V
    case = Case.load("cases/external_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    params.update({**V.SPHERE_3D, "mach": 3.0})
    ctx = ReplayContext(case, params)
    doc = template_document(case)
    s = BL.suggest_template(replay(doc, ctx, triangulate=False), "coarse", 3.0)
    new = BL.with_template(doc, s)
    with open_cad(new, ctx) as cad:
        blocking, _, _ = new.blocking.replay(cad)
    R, c = s.settings["radius"], np.array(s.settings["centre"])
    outer = [b for b, verts in blocking.blocks.items()
             if max(np.linalg.norm(np.asarray(blocking.vertices[v]) - c) for v in verts) > 2.2 * R]
    standoff = {}
    for name, document in (("mixed", BL.with_delete(new, outer)), ("hexahedra", new)):
        mesh = mesh_for(case, params, document)
        out = aeroflowsim.run_case("cases/external_3d", params, mesh=mesh)
        assert out.result.converged, name
        standoff[name] = V.standoff_3d(out, 3.0)
    assert standoff["mixed"] == pytest.approx(standoff["hexahedra"], rel=1e-5)
