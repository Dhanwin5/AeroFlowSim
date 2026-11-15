# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""3D post-processing without Qt or VTK: slice planes, iso-surfaces, wall surfaces, probes and 3D streamlines.

Every picture is a triangle surface: points (P, 3) [m], triangles (T, 3) and one value per point. The GUI draws it with
PyVista; the report and the command line can draw or export it without VTK.

Slices and iso-surfaces use MARCHING TETRAHEDRA: every cell is split into tetrahedra (a hexahedron into 6, a prism into
3, a pyramid into 2); in a tetrahedron the scalar s (the signed distance to the plane, or field - level) is linear, so
where s changes sign along an edge the surface crosses it at  t = s_a / (s_a - s_b)  and the surface piece in the
tetrahedron is a triangle (one node on the other side) or a quadrilateral (two and two). Only the cells whose node
values straddle zero are split: the work is proportional to the cells on the surface, not to the whole volume (a slice
of a 719k-cell mesh touches a few thousand cells). Node values come from the cell values by the inverse-distance mean of
post.fields.node_values.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from aeroflowsim.mesh import HEXAHEDRON, PYRAMID, TETRA, WEDGE

TET_SPLIT = {
    TETRA: [(0, 1, 2, 3)],
    PYRAMID: [(0, 1, 2, 4), (0, 2, 3, 4)],
    WEDGE: [(0, 1, 2, 5), (0, 1, 5, 4), (0, 4, 5, 3)],
    HEXAHEDRON: [(0, 1, 2, 6), (0, 2, 3, 6), (0, 3, 7, 6), (0, 7, 4, 6), (0, 4, 5, 6), (0, 5, 1, 6)],
}
EDGES = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))


@dataclass
class Surface:
    """A triangle surface with one value per point."""

    points: np.ndarray       # (P, 3) [m]
    triangles: np.ndarray    # (T, 3) point numbers
    values: np.ndarray       # (P,)

    @property
    def n_triangles(self) -> int:
        return len(self.triangles)


def _empty():
    return Surface(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), np.zeros(0))


def tetrahedra_of(mesh, cells) -> np.ndarray:
    """(n, 4) node numbers of the tetrahedra of the given cells."""
    out = []
    types = mesh.cell_types[cells]
    for t, split in TET_SPLIT.items():
        sel = cells[types == t]
        if len(sel):
            conn = mesh.cell_nodes[sel]
            out += [conn[:, list(tet)] for tet in split]
    return np.vstack(out) if out else np.zeros((0, 4), dtype=np.int64)


def tetrahedra_with_cells(mesh, cells):
    """((n, 4) node numbers of the tetrahedra of the given cells, (n,) the cell of each tetrahedron)."""
    tets, owners = [], []
    types = mesh.cell_types[cells]
    for t, split in TET_SPLIT.items():
        sel = cells[types == t]
        if len(sel):
            conn = mesh.cell_nodes[sel]
            for tet in split:
                tets.append(conn[:, list(tet)])
                owners.append(sel)
    if not tets:
        return np.zeros((0, 4), dtype=np.int64), np.zeros(0, dtype=np.int64)
    return np.vstack(tets), np.concatenate(owners)


@dataclass
class EdgeSurface:
    """A triangle surface whose points lie on straight lines between two mesh nodes:

        point = x[node_a] + t (x[node_b] - x[node_a]),      value = v[node_a] + t (v[node_b] - v[node_a])

    (a point that IS a mesh node has node_a = node_b and t = 0). Stored this way the surface does not depend on the
    field that colours it: a plane or a wall is cut once and recoloured for any field, any frame of an animation."""

    node_a: np.ndarray       # (P,)
    node_b: np.ndarray       # (P,)
    t: np.ndarray            # (P,) in [0, 1]
    triangles: np.ndarray    # (T, 3) point numbers
    source: np.ndarray       # (T,) what each triangle came from (a cell, or the caller's triangle number)

    def points(self, mesh) -> np.ndarray:
        a, b = mesh.nodes[self.node_a, :3], mesh.nodes[self.node_b, :3]
        return a + self.t[:, None] * (b - a)

    def values(self, node_values) -> np.ndarray:
        v = np.asarray(node_values, dtype=float)
        return v[self.node_a] + self.t * (v[self.node_b] - v[self.node_a])


def _no_surface() -> EdgeSurface:
    empty = np.zeros(0, dtype=np.int64)
    return EdgeSurface(empty, empty, np.zeros(0), np.zeros((0, 3), dtype=np.int64), empty)


def _merge(na, nb, t, tris, source, n_nodes) -> EdgeSurface:
    """Give points on the same mesh edge at the same place ONE number (so neighbouring triangles share points:
    smooth shading, and the edges between triangles can be found)."""
    swap = na > nb
    lo, hi = np.where(swap, nb, na), np.where(swap, na, nb)
    tc = np.where(swap, 1.0 - t, t)
    # the same edge is cut at the same t by every tetrahedron round it (the same two node values), up to round-off
    key = (lo.astype(np.int64) * int(n_nodes) + hi) * 4096 + np.round(tc * 4095.0).astype(np.int64)
    _, first, inverse = np.unique(key, return_index=True, return_inverse=True)
    return EdgeSurface(lo[first], hi[first], tc[first], inverse.reshape(-1)[tris], source)


def march(mesh, cells, s_node) -> EdgeSurface:
    """Zero surface of the node scalar s inside the given cells (marching tetrahedra); source = the cell of each
    triangle."""
    tets, owners = tetrahedra_with_cells(mesh, cells)
    if not len(tets):
        return _no_surface()
    s = s_node[tets]
    mask = ((s > 0.0) * np.array([1, 2, 4, 8])).sum(axis=1)
    NA, NB, TT, tris, src = [], [], [], [], []
    count = 0
    for m in range(1, 15):
        rows = np.flatnonzero(mask == m)
        if not len(rows):
            continue
        inside = [i for i in range(4) if m & (1 << i)]
        outside = [i for i in range(4) if not m & (1 << i)]
        if len(inside) in (1, 3):
            odd = inside if len(inside) == 1 else outside
            rest = outside if len(inside) == 1 else inside
            edges = [(odd[0], r) for r in rest]
            local = [(0, 1, 2)]
        else:
            a, b = inside
            c, d = outside
            edges = [(a, c), (a, d), (b, d), (b, c)]
            local = [(0, 1, 2), (0, 2, 3)]
        n = len(rows)
        for e0, e1 in edges:
            na, nb = tets[rows, e0], tets[rows, e1]
            sa, sb = s_node[na], s_node[nb]
            NA.append(na)
            NB.append(nb)
            TT.append(sa / np.where(sa != sb, sa - sb, 1.0))
        base = count + np.arange(n)
        for tri in local:
            tris.append(np.column_stack([base + tri[0] * n, base + tri[1] * n, base + tri[2] * n]))
            src.append(owners[rows])
        count += n * len(edges)
    if not tris:
        return _no_surface()
    return _merge(np.concatenate(NA), np.concatenate(NB), np.concatenate(TT), np.vstack(tris), np.concatenate(src),
                  len(mesh.nodes))


def clip_triangles(tri_nodes, s_node, n_nodes) -> EdgeSurface:
    """The part of a triangle surface on the positive side of the node scalar s. tri_nodes: (T, 3) MESH node numbers
    of the triangles; source = the number of the triangle each piece came from.

    A triangle with all three corners inside is kept, with none dropped; with one corner inside, the corner and the
    two cut points make one triangle; with two inside, the quadrilateral left over is split into two triangles. The
    corners are rotated (never mirrored), so every piece keeps the orientation of its triangle."""
    tri = np.asarray(tri_nodes, dtype=np.int64)
    inside = s_node[tri] > 0.0
    n_in = inside.sum(axis=1)
    NA, NB, TT, tris, src = [], [], [], [], []
    count = 0

    def add(points, local, rows):
        nonlocal count
        n = len(rows)
        for na, nb in points:
            sa, sb = s_node[na], s_node[nb]
            NA.append(na)
            NB.append(nb)
            TT.append(np.where(na == nb, 0.0, sa / np.where(sa != sb, sa - sb, 1.0)))
        base = count + np.arange(n)
        for a, b, c in local:
            tris.append(np.column_stack([base + a * n, base + b * n, base + c * n]))
            src.append(rows)
        count += n * len(points)

    rows = np.flatnonzero(n_in == 3)
    if len(rows):
        r = tri[rows]
        add([(r[:, 0], r[:, 0]), (r[:, 1], r[:, 1]), (r[:, 2], r[:, 2])], [(0, 1, 2)], rows)
    rows = np.flatnonzero(n_in == 1)
    if len(rows):
        k = np.argmax(inside[rows], axis=1)                       # the corner inside comes first
        r = np.take_along_axis(tri[rows], (k[:, None] + np.arange(3)) % 3, axis=1)
        add([(r[:, 0], r[:, 0]), (r[:, 0], r[:, 1]), (r[:, 0], r[:, 2])], [(0, 1, 2)], rows)
    rows = np.flatnonzero(n_in == 2)
    if len(rows):
        k = np.argmin(inside[rows], axis=1)                       # the corner outside comes first
        r = np.take_along_axis(tri[rows], (k[:, None] + np.arange(3)) % 3, axis=1)
        add([(r[:, 1], r[:, 1]), (r[:, 2], r[:, 2]), (r[:, 2], r[:, 0]), (r[:, 1], r[:, 0])],
            [(0, 1, 2), (0, 2, 3)], rows)
    if not tris:
        return _no_surface()
    return _merge(np.concatenate(NA), np.concatenate(NB), np.concatenate(TT), np.vstack(tris), np.concatenate(src),
                  n_nodes)


def cell_edges(triangles, cells) -> np.ndarray:
    """(m, 2) point pairs: the triangle edges that lie between two CELLS (or on the rim of the surface). On a plane
    cut these are the outlines of the cut cells: the mesh as it looks on the plane, without the diagonals of the
    triangles a cell's cut is made of."""
    tri = np.asarray(triangles, dtype=np.int64)
    if not len(tri):
        return np.zeros((0, 2), dtype=np.int64)
    a = np.concatenate([tri[:, 0], tri[:, 1], tri[:, 2]])
    b = np.concatenate([tri[:, 1], tri[:, 2], tri[:, 0]])
    c = np.concatenate([cells, cells, cells])
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    keep = lo != hi                                              # zero-length edges of degenerate triangles
    lo, hi, c = lo[keep], hi[keep], c[keep]
    key = lo * (int(tri.max()) + 1) + hi
    uniq, first, inverse, counts = np.unique(key, return_index=True, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    cmin = np.full(len(uniq), np.iinfo(np.int64).max)
    cmax = np.full(len(uniq), np.iinfo(np.int64).min)
    np.minimum.at(cmin, inverse, c)
    np.maximum.at(cmax, inverse, c)
    edge = (counts == 1) | (cmin != cmax)
    return np.column_stack([lo[first][edge], hi[first][edge]])


def _march(mesh, cells, s_node, colour_node) -> Surface:
    """Zero surface of the node scalar s inside the given cells, as points with values (see march())."""
    es = march(mesh, cells, s_node)
    if not len(es.triangles):
        return _empty()
    return Surface(es.points(mesh), es.triangles, es.values(colour_node))


def slice_plane(mesh, colour_node, origin, normal) -> Surface:
    """The plane through `origin` with `normal`, coloured by the node values colour_node (N,)."""
    normal = np.asarray(normal, dtype=float)
    normal = normal / np.linalg.norm(normal)
    s_node = off_the_nodes(mesh, (mesh.nodes - np.asarray(origin, dtype=float)) @ normal)
    return _march(mesh, _straddling(mesh, s_node), s_node, np.asarray(colour_node, dtype=float))


def iso_surface(mesh, field_node, level, colour_node=None) -> Surface:
    """The surface field = level, coloured by colour_node (default: the field itself)."""
    s_node = off_the_nodes(mesh, np.asarray(field_node, dtype=float) - float(level))
    colour = field_node if colour_node is None else colour_node
    return _march(mesh, _straddling(mesh, s_node), s_node, np.asarray(colour, dtype=float))


def off_the_nodes(mesh, s_node) -> np.ndarray:
    """The node scalar with its exact zeros moved a hair to one side. A plane typed at a round position often passes
    exactly THROUGH mesh nodes (x = 0.5 of a regular mesh, z = 0 of a symmetric one); a node that is neither inside
    nor outside would leave holes, or no surface at all. Counting such nodes as just inside gives the cells on the
    outer side their face in the plane: the whole plane, once. If the plane is the domain's own boundary on that
    side (no cells there), the nodes are counted as just outside instead."""
    # "exactly" includes round-off: the nodes of a symmetry plane z = 0 are stored as z = 1e-17 or -1e-15, and a
    # plane through them would otherwise come out as a few slivers (found on the quarter sphere, 15 Nov 2026)
    zero = np.abs(s_node) <= 1e-9 * float(np.abs(s_node).max() if len(s_node) else 0.0)
    if not zero.any():
        return s_node
    tiny = 1e-300
    s = np.where(zero, tiny, s_node)
    if not len(_straddling(mesh, s)):
        s = np.where(zero, -tiny, s_node)
    return s


def _straddling(mesh, s_node) -> np.ndarray:
    """Cells whose node values have both signs (only these can contain the surface)."""
    cn = mesh.cell_nodes
    v = np.where(cn >= 0, s_node[np.maximum(cn, 0)], np.nan)
    return np.flatnonzero((np.nanmin(v, axis=1) < 0.0) & (np.nanmax(v, axis=1) > 0.0))


def patch_surface(mesh, names, colour_node) -> Surface:
    """The boundary faces of the named patches (quads split into two triangles), coloured by node values."""
    faces = [mesh.patch(n).faces for n in names]
    if not faces:
        return _empty()
    fn = mesh.face_nodes[np.concatenate(faces)]
    tri = np.vstack([fn[:, [0, 1, 2]], fn[fn[:, 3] >= 0][:, [0, 2, 3]]])
    used, inverse = np.unique(tri, return_inverse=True)
    return Surface(mesh.nodes[used], inverse.reshape(-1, 3), np.asarray(colour_node, dtype=float)[used])


def probe(mesh, point, fields) -> dict:
    """{name: value} of the cell whose centre is nearest to the point (and "cell": its number)."""
    cell = int(cKDTree(mesh.cell_centres).query(np.asarray(point, dtype=float))[1])
    return {"cell": cell, **{k: float(np.asarray(v)[cell]) for k, v in fields.items()}}


def streamlines(mesh, velocity, seeds, max_steps=2000, k=4):
    """3D streamlines from seed points: [(n, 3) polyline] by second-order Runge-Kutta (Heun) through the cell-centre
    velocity (3, C), interpolated by inverse distance of the k nearest centres. The step is half the local cell size; a
    line stops where it leaves the mesh (farther than two cell sizes from every centre) or the speed is ~0."""
    centres = mesh.cell_centres
    tree = cKDTree(centres)
    h = np.abs(mesh.cell_volumes) ** (1.0 / 3.0)
    vel = np.asarray(velocity, dtype=float).T

    def at(x):
        d, i = tree.query(x, k=k)
        w = 1.0 / np.maximum(d, 1e-300)
        return (vel[i] * w[:, None]).sum(axis=0) / w.sum(), d[0], h[i[0]]

    lines = []
    for x in np.asarray(seeds, dtype=float):
        line = [x.copy()]
        for _ in range(max_steps):
            u, dist, size = at(x)
            speed = np.linalg.norm(u)
            if dist > 2.0 * size or speed < 1e-12:
                break
            dt = 0.5 * size / speed
            u2, _, _ = at(x + dt * u)
            x = x + 0.5 * dt * (u + u2)
            line.append(x.copy())
        lines.append(np.array(line))
    return lines


def wall_cut(surface, origin, normal, along=0):
    """Where a plane cuts a triangle surface (e.g. patch_surface of the walls): the cut as points with values, sorted
    along the coordinate `along` (0 = x), for an XY plot such as Cp along a wing section (full 3D release stage).

    Every triangle whose corners lie on both sides of the plane gives one segment; its two ends are found on the edges
    by linear interpolation (exact for the linear node values on the triangle). Returns (points (n, 3) [m], values
    (n,)); duplicates (a point shared by two neighbouring segments) are kept once."""
    origin, normal = np.asarray(origin, float), np.asarray(normal, float)
    normal = normal / np.linalg.norm(normal)
    if not surface.n_triangles:
        return np.zeros((0, 3)), np.zeros(0)
    s = (surface.points - origin) @ normal                       # signed distance of every point [m]
    tri = surface.triangles
    pts, vals = [], []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        i, j = tri[:, a], tri[:, b]
        cross = (s[i] > 0.0) != (s[j] > 0.0)
        i, j = i[cross], j[cross]
        t = s[i] / (s[i] - s[j])
        pts.append(surface.points[i] + t[:, None] * (surface.points[j] - surface.points[i]))
        vals.append(surface.values[i] + t * (surface.values[j] - surface.values[i]))
    points, values = np.vstack(pts), np.concatenate(vals)
    if not len(points):
        return points, values
    scale = max(float(np.ptp(surface.points, axis=0).max()), 1e-300)
    _, keep = np.unique(np.round(points / (1e-9 * scale)).astype(np.int64), axis=0, return_index=True)
    points, values = points[keep], values[keep]
    order = np.argsort(points[:, along], kind="stable")
    return points[order], values[order]
