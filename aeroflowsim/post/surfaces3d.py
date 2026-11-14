# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Named surfaces on a 3D mesh (3D Results workspace stage): the 3D half of post/surfaces.py.

The definitions are the same `Surface` objects as in 2D, stored in the same place of the project. What differs is
what a surface becomes on the mesh: in 2D a list of straight segments, in 3D a list of TRIANGLES (SurfaceData3D):

    boundary   the faces of the named boundaries (a quadrilateral face = two triangles)
    plane      the plane through a point with a normal, cut through the cells by marching tetrahedra (view3d.march)
    iso        the surface where a field has a value (the same marching tetrahedra on field - value)
    clip       what is left of the domain on the normal's side of a plane, seen from outside: the boundary faces on
               that side (cut where they cross the plane) and the plane cut itself as a lid
    line, rake a straight line cut cell by cell (sampling.cut_line_3d): segments, as in 2D
    point      one point

Every triangle knows the cell it lies in (on a boundary: the cell behind the face). That one piece of information
gives the cell-value colouring, the mesh edges on a plane (drawn where two triangles belong to different cells),
vectors on a surface and the integrals (integrals.py: the cell's linear reconstruction at the triangle's centre).

The points of a surface lie on straight lines between two mesh nodes (view3d.EdgeSurface), so the value of ANY field
at a point is a fixed blend of two node values: a surface is cut once and then coloured by any field.

Normals: a boundary's normal points OUT of the domain; a plane's is the normal it was given (flow along the normal
counts positive); an iso-surface's points towards larger values of its field; a clip's lid faces away from the part
that is kept.
"""

from dataclasses import dataclass

import numpy as np

from aeroflowsim.post import view3d
from aeroflowsim.post.sampling import cut_line_3d, locate_3d


def p3(values) -> np.ndarray:
    """A point or vector with three numbers (a 2-number one gets z = 0)."""
    v = np.zeros(3)
    values = np.asarray(values, dtype=float).ravel()[:3]
    v[:len(values)] = values
    return v


@dataclass
class SurfaceData3D:
    """A surface evaluated on a 3D mesh: triangles, each in one cell or on one boundary face."""

    surface: object          # the Surface definition
    edge: view3d.EdgeSurface  # the points as blends of two mesh nodes, and the triangles
    points: np.ndarray       # (P, 3) [m]
    cells: np.ndarray        # (T,) cell of each triangle (boundary: the cell behind the face)
    normals: np.ndarray      # (T, 3) unit normals
    areas: np.ndarray        # (T,) [m²]
    faces: np.ndarray        # (T,) boundary-local face index, or -1 for a triangle inside the domain
    seeds: np.ndarray = None

    @property
    def triangles(self) -> np.ndarray:
        return self.edge.triangles

    @property
    def n(self) -> int:
        return len(self.cells)

    @property
    def on_boundary(self) -> bool:
        return self.n > 0 and bool(np.all(self.faces >= 0))

    @property
    def centres(self) -> np.ndarray:
        """(T, 3) centre of every triangle [m]."""
        return self.points[self.triangles].mean(axis=1)

    def values(self, node_values) -> np.ndarray:
        """(P,) value at every point of the surface, from the (N,) node values of a field."""
        return self.edge.values(node_values)

    def cell_edges(self) -> np.ndarray:
        """(m, 2) point pairs of the mesh edges on the surface: the outlines of the cut cells (plane, iso-surface)
        or of the boundary faces (the diagonal of a quadrilateral face is left out)."""
        if getattr(self, "_edges", None) is None:
            group = np.where(self.faces >= 0, -1 - self.faces, self.cells)     # faces and cells never share a number
            self._edges = view3d.cell_edges(self.triangles, group)
        return self._edges


def _triangle_geometry(points, triangles):
    """(unit normals (T, 3), areas (T,)) of triangles."""
    p = points[triangles]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    twice = np.linalg.norm(n, axis=1)
    return n / np.where(twice > 0.0, twice, 1.0)[:, None], 0.5 * twice


def _empty(surface) -> SurfaceData3D:
    e = view3d._no_surface()
    return SurfaceData3D(surface, e, np.zeros((0, 3)), e.source, np.zeros((0, 3)), np.zeros(0), e.source)


def _boundary_triangles(sol, names):
    """(tri (T, 3) mesh nodes, local (T,) boundary-local face of each triangle) of the named patches."""
    mesh = sol.mesh
    local = np.concatenate([sol.patch_faces(n) for n in names]) if names else np.zeros(0, dtype=np.int64)
    fn = mesh.face_nodes[sol.geom.boundary_faces[local]]
    quad = fn[:, 3] >= 0 if fn.shape[1] > 3 else np.zeros(len(fn), dtype=bool)
    tri = np.vstack([fn[:, :3], fn[quad][:, [0, 2, 3]]]) if quad.any() else fn[:, :3]
    return tri, np.concatenate([local, local[quad]])


def _on_faces(sol, surface, es, local) -> SurfaceData3D:
    """SurfaceData3D of triangles that lie on boundary faces (local = the face of each triangle). The triangle areas
    of a face are scaled to add up to the solver's own face area (a warped quadrilateral has no unique area)."""
    g = sol.geom
    points = es.points(sol.mesh)
    _, areas = _triangle_geometry(points, es.triangles)
    return SurfaceData3D(surface, es, points, g.boundary_owner[local], g.normals[g.boundary_faces[local]].copy(),
                         areas, local)


def _boundary_data(sol, surface) -> SurfaceData3D:
    tri, local = _boundary_triangles(sol, surface.patches)
    if not len(tri):
        return _empty(surface)
    used, inverse = np.unique(tri, return_inverse=True)
    es = view3d.EdgeSurface(used, used, np.zeros(len(used)), inverse.reshape(-1, 3), local)
    data = _on_faces(sol, surface, es, local)
    g = sol.geom
    total = np.zeros(g.n_boundary)
    np.add.at(total, local, data.areas)
    data.areas = data.areas * g.planar_areas[g.boundary_faces[local]] / np.where(total[local] > 0, total[local], 1.0)
    return data


def _plane_scalar(sol, surface) -> tuple:
    normal = p3(surface.normal)
    normal = normal / np.linalg.norm(normal)
    return view3d.off_the_nodes(sol.mesh, (sol.mesh.nodes[:, :3] - p3(surface.start)) @ normal), normal


def _cut_data(sol, surface, s_node, normal=None) -> SurfaceData3D:
    """The zero surface of a node scalar; normals along `normal`, or (None) along +grad of the surface's field."""
    mesh = sol.mesh
    es = view3d.march(mesh, view3d._straddling(mesh, s_node), s_node)
    if not len(es.triangles):
        return _empty(surface)
    points = es.points(mesh)
    n, areas = _triangle_geometry(points, es.triangles)
    if normal is None:
        from aeroflowsim.post.sampling import field_gradient
        towards = field_gradient(sol, surface.field)[:, es.source].T
    else:
        towards = np.broadcast_to(normal, n.shape)
    flip = np.einsum("ij,ij->i", n, towards) < 0.0
    es.triangles[flip] = es.triangles[flip][:, ::-1]           # the winding follows the normal (lighting, fluxes)
    n = np.where(flip[:, None], -n, n)
    if normal is not None:
        n = np.where(areas[:, None] > 0.0, normal[None, :], n)   # a plane's normal is exact
    return SurfaceData3D(surface, es, points, es.source, n, areas, np.full(len(areas), -1, dtype=np.int64))


def _clip_data(sol, surface) -> SurfaceData3D:
    s_node, normal = _plane_scalar(sol, surface)
    tri, local = _boundary_triangles(sol, [p.name for p in sol.mesh.patches])
    es = view3d.clip_triangles(tri, s_node, len(sol.mesh.nodes))
    kept = _on_faces(sol, surface, es, local[es.source]) if len(es.triangles) else _empty(surface)
    lid = _cut_data(sol, surface, s_node, -normal)
    if not kept.n or not lid.n:
        return kept if kept.n else lid
    shift = len(kept.points)
    edge = view3d.EdgeSurface(np.concatenate([kept.edge.node_a, lid.edge.node_a]),
                              np.concatenate([kept.edge.node_b, lid.edge.node_b]),
                              np.concatenate([kept.edge.t, lid.edge.t]),
                              np.vstack([kept.triangles, lid.triangles + shift]),
                              np.concatenate([kept.edge.source, lid.edge.source]))
    return SurfaceData3D(surface, edge, np.vstack([kept.points, lid.points]), np.concatenate([kept.cells, lid.cells]),
                         np.vstack([kept.normals, lid.normals]), np.concatenate([kept.areas, lid.areas]),
                         np.concatenate([kept.faces, lid.faces]))


def _line_data(sol, surface, seeds=None):
    from aeroflowsim.post.surfaces import SurfaceData
    pieces = cut_line_3d(sol, p3(surface.start), p3(surface.end))
    a, b = pieces.points(pieces.t0), pieces.points(pieces.t1)
    return SurfaceData(surface, a, b, pieces.cells, np.zeros((len(a), 3)), np.full(len(a), -1), seeds)


def evaluate_surface_3d(sol, surface):
    """The surface on a 3D mesh: SurfaceData3D (triangles), or SurfaceData (segments) for a line, rake or point."""
    from aeroflowsim.post.surfaces import SurfaceData
    kind = surface.type
    if kind == "boundary":
        return _boundary_data(sol, surface)
    if kind == "plane":
        s_node, normal = _plane_scalar(sol, surface)
        return _cut_data(sol, surface, s_node, normal)
    if kind == "iso":
        from aeroflowsim.post.fields import node_values
        return _cut_data(sol, surface, view3d.off_the_nodes(sol.mesh, node_values(sol, surface.field)
                                                            - float(surface.value)))
    if kind == "clip":
        return _clip_data(sol, surface)
    if kind in ("line", "rake"):
        seeds = None
        if kind == "rake":
            t = np.linspace(0.0, 1.0, surface.n_points) if surface.n_points > 1 else np.array([0.5])
            seeds = p3(surface.start)[None, :] + t[:, None] * (p3(surface.end) - p3(surface.start))[None, :]
        return _line_data(sol, surface, seeds)
    p = p3(surface.start)[None, :]
    return SurfaceData(surface, p.copy(), p.copy(), locate_3d(sol, p, exhaustive=True), np.zeros((1, 3)),
                       np.full(1, -1), p.copy())


# ---- points on a surface: streamline seeds, the cut of a surface by a plane ------------------------------

def spread_points(data, n) -> np.ndarray:
    """(<= n, 3) points spread evenly BY AREA over a triangle surface: the triangle centres at n equal steps of the
    running area (always the same points for the same surface: no random numbers)."""
    if data.n == 0 or n < 1:
        return np.zeros((0, 3))
    running = np.cumsum(data.areas)
    if running[-1] <= 0.0:
        return np.zeros((0, 3))
    pick = np.searchsorted(running, (np.arange(n) + 0.5) / n * running[-1])
    return data.centres[np.unique(np.minimum(pick, data.n - 1))]


def point_cloud(centre, radius, n) -> np.ndarray:
    """(n, 3) points filling a ball evenly (a Fibonacci spiral on shells of equal volume): the "point cloud" seed of
    streamlines round a point. n = 1 or radius = 0: the point itself."""
    centre = p3(centre)
    if n <= 1 or radius <= 0.0:
        return centre[None, :]
    i = np.arange(n) + 0.5
    r = radius * (i / n) ** (1.0 / 3.0)                  # equal volume per point
    polar = np.arccos(1.0 - 2.0 * i / n)
    turn = np.pi * (1.0 + 5.0 ** 0.5) * i                # the golden angle
    return centre + r[:, None] * np.column_stack([np.sin(polar) * np.cos(turn), np.sin(polar) * np.sin(turn),
                                                  np.cos(polar)])


def seed_points(sol, surface, n=20, radius=0.0) -> np.ndarray:
    """(k, 3) streamline seed points of a surface: n along a line (a rake: its own number), a point (or a cloud of n
    points within `radius` of it), or n spread by area over a plane, iso-surface, clip or boundary."""
    from aeroflowsim.post.surfaces import evaluate_surface
    if surface.type in ("line", "rake"):
        k = surface.n_points if surface.type == "rake" else n
        t = np.linspace(0.02, 0.98, max(int(k), 1))
        return p3(surface.start)[None, :] + t[:, None] * (p3(surface.end) - p3(surface.start))[None, :]
    if surface.type == "point":
        return point_cloud(surface.start, radius, n if radius > 0.0 else 1)
    return spread_points(evaluate_surface(sol, surface), n)


@dataclass
class CutCurve:
    """Where a plane cuts a triangle surface: points, each a blend of two points of the surface, and the segments
    (one per cut triangle) that join them into the curve."""

    points: np.ndarray       # (n, 3) [m]
    i: np.ndarray            # (n,) surface point numbers
    j: np.ndarray
    s: np.ndarray            # (n,) point = points[i] + s (points[j] - points[i])
    segments: np.ndarray     # (m, 2) curve point numbers

    def values(self, point_values) -> np.ndarray:
        v = np.asarray(point_values, dtype=float)
        return v[self.i] + self.s * (v[self.j] - v[self.i])


def cut_by_plane(data, origin, normal) -> CutCurve:
    """The curve where the plane (origin, normal) cuts a triangle surface, e.g. a wing section at one span position
    for a plot of Cp against x. A triangle with corners on both sides of the plane is crossed on exactly two of its
    edges: the two crossing points (linear interpolation along the edge: exact for the linear values on a triangle)
    are joined by one segment. A point on an edge shared by two triangles is kept once, so the segments form
    connected curves."""
    normal = p3(normal)
    normal = normal / np.linalg.norm(normal)
    s = (data.points - p3(origin)) @ normal
    tri = data.triangles
    ea, eb = tri, tri[:, [1, 2, 0]]                        # the three edges of every triangle
    side = s[tri] > 0.0
    cross = side != side[:, [1, 2, 0]]                     # per triangle: none, or exactly two edges
    a, b = ea[cross], eb[cross]
    if not len(a):
        none = np.zeros(0, dtype=np.int64)
        return CutCurve(np.zeros((0, 3)), none, none, np.zeros(0), np.zeros((0, 2), dtype=np.int64))
    key = np.minimum(a, b) * (len(data.points) + 1) + np.maximum(a, b)
    _, first, inverse = np.unique(key, return_index=True, return_inverse=True)
    i, j = a[first], b[first]
    t = s[i] / np.where(s[i] != s[j], s[i] - s[j], 1.0)
    return CutCurve(data.points[i] + t[:, None] * (data.points[j] - data.points[i]), i, j, t,
                    inverse.reshape(-1, 2))
