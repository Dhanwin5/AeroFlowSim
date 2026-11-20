# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Mixed meshes: a blocked zone of hexahedra (near the body) joined to tetrahedra (further out), node for node.

The blocked mesh ends on an INTERFACE: its outer quads that no geometry surface claims (patch "unnamed" by
default). The space between the interface and the outer boundary of the domain is filled with tetrahedra:

1. **Pyramids.** On every interface quad a pyramid is built, its apex outside the quad along the quad's normal
   (height 0.5 x the mean edge, at most 0.8 x the shortest edge). The pyramid's base is the quad (shared with the
   hexahedron); its four triangles ("caps") are what the tetrahedra see. A quad with an edge in a symmetry plane
   gets its apex direction turned parallel to that plane, so the apex never crosses it.
2. **Symmetry planes.** Where the blocked zone lies on a flat outer boundary (every quarter / half domain), its quads
   cover part of the plane (the FOOTPRINT). The rest of the plane is meshed again in its plane with triangles whose
   boundary is exactly: the plane's own outer edges outside the footprint, plus the footprint's outline where the
   interface meets the plane (those edges are the bottom edges of the caps). Plane edges inside or on the footprint
   are dropped (within a quarter of their length: chords of a curved wall drawn at different spacings differ by
   less), and a plane edge on which the outline ends is split there. This is design option (c) of the structured
   blocking roadmap (ledger 18): options (a) (apex projected into the plane) degenerates exactly where O-grids are
   best (quads at right angles to the plane), and (b) (a row of prisms) adds cells for no gain.
3. **Tetrahedra.** The caps, the re-meshed planes and the untouched outer surfaces form a closed, watertight
   triangle surface (checked: every edge used by exactly two triangles). Gmsh gets it as a DISCRETE surface (its
   triangles are kept) and fills the volume inside with tetrahedra sized from the boundary triangles.

Nodes are joined by coordinates. The result is checked before it is returned: every cap triangle and every boundary
triangle is a face of exactly one tetrahedron (conformal; Gmsh added no point on the boundary), every cell has a
positive volume, and the volumes add up. Zones "blocked" (the hexahedra) and "tetrahedra" (pyramids + tetrahedra)
go into Mesh.cell_zones; the interface is an ordinary interior face set, so the solver needs no change and
conservation across it is exact.

No Qt and no CAD here: the caller gives the blocked Mesh and the outer surfaces as triangles (workspace_mesh3d
gets them from the CAD; tests build them directly).
"""

from dataclasses import dataclass, field

import numpy as np

from aeroflowsim.mesh import HEXAHEDRON, PYRAMID, TETRA, WEDGE, Mesh

APEX_HEIGHT = 0.5            # pyramid apex height / mean edge of its quad (study: theory manual 13o.15)
APEX_LIMIT = 0.8             # ... at most this times the shortest edge
PLANE_TOLERANCE = 1e-7       # a node lies in a plane within this times the domain size
GMSH_TRIANGLE, GMSH_TETRA = 2, 4


@dataclass(eq=False)
class OuterSurface:
    """A boundary surface of the tetrahedral zone, as triangles.

    name, type: the patch name and type (e.g. "farfield", "farfield"; "symmetry", "symmetry").
    nodes (N, 3) [m] and triangles (T, 3) row numbers into nodes. A FLAT surface that the blocked zone partly covers
    (a symmetry plane) is given whole: only its outer edges matter, its inside is meshed again."""

    name: str
    type: str
    nodes: np.ndarray
    triangles: np.ndarray
    flat: bool = False           # True: a plane the blocked zone may lie on (re-meshed around the footprint)
    normal: np.ndarray = field(default=None)


class _Nodes:
    """All nodes of the mixed mesh, joined by coordinates (a key on a grid of `tol`)."""

    def __init__(self, tol):
        self.tol = tol
        self.xyz = []
        self.index = {}

    def key(self, p):
        return tuple(np.round(np.asarray(p, dtype=float) / self.tol).astype(np.int64).tolist())

    def add(self, p):
        k = self.key(p)
        n = self.index.get(k)
        if n is None:
            n = len(self.xyz)
            self.index[k] = n
            self.xyz.append(np.asarray(p, dtype=float))
        return n

    def find(self, p):
        return self.index.get(self.key(p))

    def array(self):
        return np.array(self.xyz, dtype=float).reshape(-1, 3)


def join_tetrahedra(blocked: Mesh, outer, interface="unnamed", max_size=None, growth=1.2, info=None) -> Mesh:
    """The mixed mesh: the blocked Mesh (hexahedra), pyramids on its `interface` patch and tetrahedra out to the
    outer surfaces (list of OuterSurface). The tetrahedra start at the size of the interface quads and grow by at
    most `growth` per cell away from them, up to max_size [m] (None: the size of the domain).
    ValueError in plain words when the pieces do not fit together."""
    if blocked.dim != 3:
        raise ValueError("Mixed meshes are 3D: the blocked mesh must be 3D.")
    names = {p.name: p for p in blocked.patches}
    if interface not in names:
        raise ValueError(f"The blocked mesh has no interface (no outer faces named '{interface}'): the blocks must "
                         "end inside the domain where the tetrahedra take over.")
    lo = np.min([blocked.nodes.min(axis=0)] + [s.nodes.min(axis=0) for s in outer], axis=0)
    hi = np.max([blocked.nodes.max(axis=0)] + [s.nodes.max(axis=0) for s in outer], axis=0)
    size = float(np.linalg.norm(hi - lo))
    tol = 1e-9 * size
    nodes = _Nodes(tol)
    block_ids = np.array([nodes.add(p) for p in blocked.nodes], dtype=np.int64)

    # ---- 1. interface quads (outward) and their pyramids -----------------------------------------------------
    patch = names[interface]
    faces = blocked.face_nodes[patch.faces]
    if np.any(faces[:, 3] < 0):
        raise ValueError("The interface of the blocked zone must be made of quads (hexahedral blocks).")
    out = blocked.face_centres[patch.faces] - blocked.cell_centres[blocked.owner[patch.faces]]
    quads = np.where((np.einsum("ij,ij->i", blocked.face_normals[patch.faces], out) < 0)[:, None],
                     faces[:, ::-1], faces)
    planes = [s for s in outer if s.flat]
    plane_normals = []
    for s in planes:
        normal = s.normal if s.normal is not None else _plane_of(s)
        plane_normals.append(np.asarray(normal, dtype=float) / np.linalg.norm(normal))
    xyz_b = blocked.nodes
    p = xyz_b[quads]
    centre = p.mean(axis=1)
    normal = np.cross(p[:, 2] - p[:, 0], p[:, 3] - p[:, 1])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    for s, m in zip(planes, plane_normals):
        origin = s.nodes[0]
        on = np.abs((p - origin) @ m) < PLANE_TOLERANCE * size        # (Q, 4) corners in the plane
        touch = (on.sum(axis=1) >= 2) & (on.sum(axis=1) < 4)    # (a quad IN the plane keeps its normal)
        normal[touch] -= np.outer(normal[touch] @ m, m)               # apex direction parallel to the plane
    length = np.linalg.norm(normal, axis=1)
    if np.any(length < 0.2):
        raise ValueError("An interface quad of the blocked zone lies almost in a symmetry plane: the interface "
                         "must leave the plane at an angle (end the blocks inside the domain, not on the plane).")
    normal /= length[:, None]
    edges = np.linalg.norm(p - np.roll(p, -1, axis=1), axis=2)
    height = np.minimum(APEX_HEIGHT * edges.mean(axis=1), APEX_LIMIT * edges.min(axis=1))
    apex_xyz = centre + height[:, None] * normal
    apex = np.array([nodes.add(a) for a in apex_xyz], dtype=np.int64)
    gq = block_ids[quads]
    pyramids = np.column_stack([gq, apex])
    caps = np.vstack([np.column_stack([gq[:, k], gq[:, (k + 1) % 4], apex]) for k in range(4)])

    # ---- 2. outer surfaces: untouched ones as they are, flat ones meshed again round the footprint ---------
    outline = _outline(blocked, block_ids, patch)          # undirected interface edges on the blocked boundary
    owned_tree, owned_size = _owned_index(blocked, interface)
    surface_tris = {}                                      # {(name, type): [triangles (global ids)]}
    for s in outer:
        ids = np.array([nodes.add(q) for q in s.nodes], dtype=np.int64)
        tris = ids[np.asarray(s.triangles, dtype=np.int64)]
        if s.flat:
            m = plane_normals[planes.index(s)]
            tris = _remesh_plane(s, m, ids, tris, blocked, block_ids, outline, nodes, size)
        elif _owned(s, owned_tree, owned_size):
            continue                                       # a curved surface the blocks lie on (a wall)
        surface_tris.setdefault((s.name, s.type), []).append(tris)
    for (name, kind), parts in list(surface_tris.items()):
        surface_tris[(name, kind)] = np.vstack(parts) if parts else np.zeros((0, 3), dtype=np.int64)

    # ---- 3. tetrahedra in the closed surface -----------------------------------------------------------------
    boundary = np.vstack([caps] + list(surface_tris.values()))
    _check_watertight(boundary, nodes.array())
    xyz = nodes.array()
    edge0 = float(np.linalg.norm(p - np.roll(p, -1, axis=1), axis=2).mean())    # interface cell size [m]
    tets, xyz = _fill(xyz, caps, np.vstack(list(surface_tris.values())), edge0, growth,
                      float(max_size) if max_size else size)

    # ---- 4. the mesh, checked --------------------------------------------------------------------------------
    n_block = blocked.n_cells if hasattr(blocked, "n_cells") else len(blocked.cell_types)
    block_cells = np.where(blocked.cell_nodes >= 0, block_ids[np.maximum(blocked.cell_nodes, 0)], -1)
    cell_nodes = np.full((n_block + len(pyramids) + len(tets), 8), -1, dtype=np.int64)
    cell_nodes[:n_block] = block_cells
    cell_nodes[n_block:n_block + len(pyramids), :5] = pyramids
    cell_nodes[n_block + len(pyramids):, :4] = tets
    types = np.concatenate([blocked.cell_types, np.full(len(pyramids), PYRAMID), np.full(len(tets), TETRA)])
    bnd = {}
    for q in blocked.patches:
        if q.name == interface:
            continue
        f = blocked.face_nodes[q.faces]
        f = np.where(f >= 0, block_ids[np.maximum(f, 0)], -1)
        bnd.setdefault(q.name, (q.type, []))[1].append(f)
    for (name, kind), tris in surface_tris.items():
        if name in bnd and bnd[name][0] != kind:
            raise ValueError(f"The boundary '{name}' is a {bnd[name][0]} in the blocked zone and a {kind} outside it.")
        pad = np.column_stack([tris, np.full(len(tris), -1)])
        bnd.setdefault(name, (kind, []))[1].append(pad)
    boundary_faces = {name: (kind, np.vstack(parts)) for name, (kind, parts) in bnd.items()}
    _check_conformal(tets, caps, np.vstack(list(surface_tris.values())))
    zones = {"blocked": np.arange(n_block), "tetrahedra": np.arange(n_block, len(cell_nodes))}
    mesh_info = dict(blocked.info or {})
    mesh_info.update(info or {})
    mesh_info.update({"generator": "blocked + tetrahedra (mixed)", "hexahedra": int(n_block),
                      "pyramids": int(len(pyramids)), "tetrahedra": int(len(tets))})
    mesh = Mesh.from_cells(xyz, types, cell_nodes, boundary_faces, dim=3, info=mesh_info, cell_zones=zones)
    if np.any(mesh.cell_volumes <= 0.0):
        bad = int(np.argmin(mesh.cell_volumes))
        raise ValueError(f"The mixed mesh has a cell with no volume (cell {bad}): the pyramids on the interface "
                         "cross each other or the boundary. Make the interface cells smaller or move it away from "
                         "the outer boundary.")
    return mesh


def _owned_index(blocked, interface):
    """A KD-tree of the nodes of the blocked zone's boundary (the interface left out) and its mean face edge [m]."""
    from scipy.spatial import cKDTree
    faces = np.vstack([blocked.face_nodes[q.faces] for q in blocked.patches if q.name != interface] or
                      [np.zeros((0, 4), dtype=np.int64)])
    if not len(faces):
        return None, 0.0
    used = np.unique(faces[faces >= 0])
    edge = np.linalg.norm(blocked.nodes[faces[:, 0]] - blocked.nodes[faces[:, 1]], axis=1).mean()
    return cKDTree(blocked.nodes[used]), float(edge)


def _owned(s, tree, edge) -> bool:
    """True if the blocked zone lies on the whole (curved) surface s, False if it does not touch it; ValueError if
    it covers only part of it (only flat surfaces can be shared with the tetrahedra)."""
    if tree is None:
        return False
    tri = np.asarray(s.triangles, dtype=np.int64)
    centres = s.nodes[tri].mean(axis=1)
    size = np.maximum(np.linalg.norm(s.nodes[tri[:, 0]] - s.nodes[tri[:, 1]], axis=1), edge)
    near = tree.query(centres)[0] < size
    if near.all():
        return True
    if not near.any():
        return False
    raise ValueError(f"The blocks cover part of the curved boundary '{s.name}'. The blocks and the tetrahedra can "
                     "share only flat boundaries (symmetry planes, a base wall): let the blocks cover the whole "
                     "surface, or none of it.")


def _plane_of(s) -> np.ndarray:
    a, b, c = (s.nodes[s.triangles[:, k]] for k in range(3))
    n = np.cross(b - a, c - a).sum(axis=0)
    return n / np.linalg.norm(n)


def _outline(blocked, block_ids, patch):
    """{frozenset(a, b)} of the edges of the interface quads (global node ids)."""
    f = block_ids[blocked.face_nodes[patch.faces]]
    return {frozenset((int(q[k]), int(q[(k + 1) % 4]))) for q in f for k in range(4)}


def _remesh_plane(s, m, ids, tris, blocked, block_ids, outline, nodes, size):
    """Triangles (global ids) of a flat outer surface without the blocked zone's footprint (see the module text).

    The region kept is the surface minus the footprint (the blocked boundary faces lying in this plane, interface
    quads included). Its outline is made of
      * the surface's own boundary edges whose midpoint is outside the footprint (by more than a quarter of the
        edge: the chords of a curved wall drawn at two spacings differ by less), split where an end of the
        interface outline lies on them;
      * the footprint's boundary edges that belong to an interface quad and lie inside the surface or on its edge
        (the edge of a symmetry plane where the interface meets it; the lip of a nozzle exit on the base wall)."""
    from aeroflowsim.prism_layers import boundary_edges
    xyz = nodes.array()
    origin = xyz[ids[0]]
    tol = PLANE_TOLERANCE * size
    foot = []
    for q in blocked.patches:
        f = blocked.face_nodes[q.faces]
        f = f[np.all(f >= 0, axis=1)]
        if not len(f):
            continue
        d = np.abs((blocked.nodes[f] - origin) @ m)
        foot.append(block_ids[f[np.all(d < tol, axis=1)]])
    foot = np.vstack(foot) if foot else np.zeros((0, 4), dtype=np.int64)
    if not len(foot):
        return tris                                      # the blocked zone does not touch this plane
    e1 = xyz[ids[1]] - origin
    e1 = e1 - (e1 @ m) * m
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(m, e1)
    uv = lambda r: np.column_stack([(xyz[r] - origin) @ e1, (xyz[r] - origin) @ e2])      # noqa: E731
    own = [tuple(int(v) for v in e) for e in boundary_edges(tris)]
    # the footprint's boundary edges (used by one footprint face) that are interface edges
    count, face_of = {}, {}
    for i, q in enumerate(foot):
        for k in range(4):
            e = frozenset((int(q[k]), int(q[(k + 1) % 4])))
            count[e] = count.get(e, 0) + 1
            face_of[e] = i
    rim = [tuple(e) for e, c in count.items() if c == 1 and e in outline]
    if rim:
        # a rim edge is kept if it lies inside the surface or on its edge: its midpoint within a quarter of its
        # length of the surface, OR a point half its length across it (away from its block face) inside the
        # surface. The second test is needed where the CAD drew the surface's edge more coarsely than the blocks
        # (its chords cut inside a curved edge, e.g. round a wing tip's leading edge); the first where the surface
        # is too thin for the step (a sharp trailing edge). Edges of the footprint off the surface fail both.
        r = np.array(rim)
        a, b = uv(r[:, 0]), uv(r[:, 1])
        mid = 0.5 * (a + b)
        length = np.linalg.norm(b - a, axis=1)
        across = np.column_stack([-(b - a)[:, 1], (b - a)[:, 0]]) / np.maximum(length, 1e-300)[:, None]
        centre = uv(foot[[face_of[frozenset(e)] for e in rim]].ravel()).reshape(-1, 4, 2).mean(axis=1)
        across *= np.sign(np.einsum("ij,ij->i", across, mid - centre))[:, None]       # away from its block face
        own_tri = uv(tris.ravel()).reshape(-1, 3, 2)
        near = _distance_to_triangles(mid, own_tri) <= 0.25 * length
        inside = _distance_to_triangles(mid + 0.5 * length[:, None] * across, own_tri) == 0.0
        rim = [e for e, keep in zip(rim, near | inside) if keep]
    if not rim:                                          # no interface here: the blocks cover the whole surface
        foot_tri = uv(foot[:, [0, 1, 2, 0, 2, 3]].ravel()).reshape(-1, 3, 2)
        centres = uv(tris.ravel()).reshape(-1, 3, 2).mean(axis=1)
        edge = np.linalg.norm(xyz[tris[:, 0]] - xyz[tris[:, 1]], axis=1)
        if np.all(_distance_to_triangles(centres, foot_tri) <= 0.25 * edge):
            return np.zeros((0, 3), dtype=np.int64)
        raise ValueError(f"The blocks cover part of the boundary '{s.name}' but their interface does not meet it: "
                         "end the blocks on its edge, or cover it completely.")
    # split own edges where an end of the outline lies on them
    degree = {}
    for e in rim:
        for v in e:
            degree[v] = degree.get(v, 0) + 1
    for v in [v for v, k in degree.items() if k == 1]:
        if any(v in e for e in own):
            continue
        pv = xyz[v]
        for i, (a, b) in enumerate(own):
            pa, pb = xyz[a], xyz[b]
            t = float((pv - pa) @ (pb - pa)) / float((pb - pa) @ (pb - pa))
            if 0.0 < t < 1.0 and np.linalg.norm(pa + t * (pb - pa) - pv) < tol:
                own[i:i + 1] = [(a, v), (v, b)]
                break
        else:
            raise ValueError(f"The interface of the blocked zone ends inside the boundary '{s.name}' instead of on "
                             "its edge.")
    # drop own edges inside or on the footprint
    o = np.array(own)
    mid = 0.5 * (uv(o[:, 0]) + uv(o[:, 1]))
    length = np.linalg.norm(xyz[o[:, 0]] - xyz[o[:, 1]], axis=1)
    foot_tri = uv(foot[:, [0, 1, 2, 0, 2, 3]].ravel()).reshape(-1, 3, 2)
    kept = [e for e, d, h in zip(own, _distance_to_triangles(mid, foot_tri), length) if d > 0.25 * h]
    return _mesh_loops(_loops(kept + rim), xyz, uv, origin, e1, e2, nodes, s.name)


def _distance_to_triangles(pts, tri, chunk=256) -> np.ndarray:
    """(P,) distances [m] from 2D points to a union of 2D triangles (T, 3, 2); 0 inside one."""
    out = np.empty(len(pts))
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    for s in range(0, len(pts), chunk):
        p = pts[s:s + chunk, None, :]                                  # (P, 1, 2)

        def cross(u, v, w):
            return (v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (w[..., 0] - u[..., 0])
        d1, d2, d3 = cross(a, b, p), cross(b, c, p), cross(c, a, p)
        inside = ((d1 >= 0) & (d2 >= 0) & (d3 >= 0)) | ((d1 <= 0) & (d2 <= 0) & (d3 <= 0))
        best = np.full(p.shape[0], np.inf)
        for u, v in ((a, b), (b, c), (c, a)):
            uv_ = v - u
            t = np.clip(np.einsum("ptk,tk->pt", p - u, uv_) / np.maximum(np.einsum("tk,tk->t", uv_, uv_), 1e-300),
                        0.0, 1.0)
            d = np.linalg.norm(u + t[..., None] * uv_ - p, axis=2)
            best = np.minimum(best, d.min(axis=1))
        out[s:s + chunk] = np.where(inside.any(axis=1), 0.0, best)
    return out


def _loops(edges) -> list:
    """Closed loops (lists of node ids) from undirected edges; ValueError when they do not close."""
    nbr = {}
    for a, b in edges:
        nbr.setdefault(a, []).append(b)
        nbr.setdefault(b, []).append(a)
    if any(len(v) != 2 for v in nbr.values()):
        raise ValueError("The symmetry plane outside the blocked zone has no closed outline (the interface must "
                         "end on the plane's edges, and the blocks may touch only walls and symmetry planes).")
    loops, seen = [], set()
    for start in nbr:
        if start in seen:
            continue
        loop, prev, n = [start], None, start
        seen.add(start)
        while True:
            nxt = nbr[n][0] if nbr[n][0] != prev else nbr[n][1]
            if nxt == start:
                break
            loop.append(nxt)
            seen.add(nxt)
            prev, n = n, nxt
        loops.append(loop)
    return loops


def _area(pts) -> float:
    x, y = pts[:, 0], pts[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _mesh_loops(loops, xyz, uv, origin, e1, e2, nodes, name):
    """Triangles (global ids) of the plane region bounded by the loops (the largest outside, the others holes),
    meshed by Gmsh with exactly the loop nodes on its boundary."""
    from aeroflowsim.geometry_model.kernel import gmsh_session
    pts = [uv(np.array(loop)) for loop in loops]
    order = sorted(range(len(loops)), key=lambda i: -abs(_area(pts[i])))
    outer = pts[order[0]]
    for i in order[1:]:
        if not _inside(pts[i][0], outer):
            raise ValueError(f"The boundary '{name}' outside the blocked zone falls into separate pieces; the blocked "
                             "zone may not cut a symmetry plane in two.")
    with gmsh_session() as gmsh:
        geo = gmsh.model.geo
        point_of, curve_loops = {}, []
        for i in order:
            loop, q = loops[i], pts[i]
            seg = np.linalg.norm(np.roll(q, -1, axis=0) - q, axis=1)
            for k, r in enumerate(loop):
                if r not in point_of:
                    point_of[r] = geo.addPoint(q[k, 0], q[k, 1], 0.0, 0.5 * (seg[k] + seg[k - 1]))
            lines = [geo.addLine(point_of[a], point_of[b]) for a, b in zip(loop, loop[1:] + loop[:1])]
            curve_loops.append((geo.addCurveLoop(lines), lines))
        geo.addPlaneSurface([c for c, _ in curve_loops])
        geo.synchronize()
        for _, lines in curve_loops:
            for line in lines:
                gmsh.model.mesh.setTransfiniteCurve(line, 2)
        gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 1)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 1)
        try:
            gmsh.model.mesh.generate(2)
        finally:
            gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
            gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        tags, coords, _ = gmsh.model.mesh.getNodes()
        local = np.asarray(coords, dtype=float).reshape(-1, 3)
        of_point = {}
        for r, ptag in point_of.items():
            t, _, _ = gmsh.model.mesh.getNodes(0, ptag)
            of_point[int(t[0])] = r
        mapping = {}
        for t, (u, v, _) in zip(np.asarray(tags, dtype=np.int64).tolist(), local):
            mapping[t] = of_point[t] if t in of_point else nodes.add(origin + u * e1 + v * e2)
        _, conn = gmsh.model.mesh.getElementsByType(GMSH_TRIANGLE)
    return np.array([mapping[t] for t in np.asarray(conn, dtype=np.int64).tolist()], dtype=np.int64).reshape(-1, 3)


def _inside(pt, poly) -> bool:
    x, y = pt
    inside = False
    for k in range(len(poly)):
        (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % len(poly)]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _check_watertight(tris, xyz):
    e = np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    _, counts = np.unique(e, axis=0, return_counts=True)
    if np.any(counts != 2):
        raise ValueError(f"The surface round the tetrahedral zone is not closed ({int(np.sum(counts != 2))} edges "
                         "are not shared by exactly two triangles): the interface, the symmetry planes and the outer "
                         "boundary do not fit together.")


def _fill(xyz, caps, outer_tris, h0, growth, h_max):
    """Tetrahedra (global ids) inside the closed surface of the caps and the outer triangles, and the nodes with
    Gmsh's new ones appended. Cell size: h(d) = min(h_max, h0 + (growth - 1) d), d = distance from the caps (the
    same rule as the tetrahedra round a wall), so the cells grow smoothly away from the interface."""
    from aeroflowsim.geometry_model.kernel import gmsh_session
    boundary = np.vstack([caps, outer_tris])
    used = np.unique(boundary)
    size = h_max
    with gmsh_session() as gmsh:
        gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
        gmsh.option.setNumber("Mesh.Renumber", 0)              # keep our node numbers
        try:
            mesh = gmsh.model.mesh
            s1 = gmsh.model.addDiscreteEntity(2)
            cap_nodes = np.unique(caps)
            mesh.addNodes(2, s1, (cap_nodes + 1).tolist(), xyz[cap_nodes].ravel().tolist())
            mesh.addElementsByType(s1, GMSH_TRIANGLE, [], (caps + 1).ravel().tolist())
            surfaces = [s1]
            if len(outer_tris):
                s2 = gmsh.model.addDiscreteEntity(2)
                rest = np.setdiff1d(np.unique(outer_tris), cap_nodes)
                mesh.addNodes(2, s2, (rest + 1).tolist(), xyz[rest].ravel().tolist())
                mesh.addElementsByType(s2, GMSH_TRIANGLE, [], (outer_tris + 1).ravel().tolist())
                surfaces.append(s2)
            loop = gmsh.model.geo.addSurfaceLoop(surfaces)
            gmsh.model.geo.addVolume([loop])
            gmsh.model.geo.synchronize()
            field = mesh.field
            d = field.add("Distance")
            field.setNumbers(d, "SurfacesList", [s1])
            f = field.add("MathEval")
            field.setString(f, "F", f"Min({h_max!r}, {h0!r} + {growth - 1.0!r} * F{d})")
            field.setAsBackgroundMesh(f)
            try:
                mesh.generate(3)
            except Exception as error:
                raise ValueError("Gmsh could not fill the space outside the blocked zone with tetrahedra (the "
                                 f"pyramids may cross the outer boundary): {error}") from None
            tags, coords, _ = mesh.getNodes()
            _, conn = mesh.getElementsByType(GMSH_TETRA)
        finally:
            for option in ("Mesh.MeshSizeFromPoints", "Mesh.MeshSizeExtendFromBoundary", "Mesh.MeshSizeFromCurvature",
                           "Mesh.Renumber"):
                gmsh.option.setNumber(option, 1)
            gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
    tags = np.asarray(tags, dtype=np.int64)
    coords = np.asarray(coords, dtype=float).reshape(-1, 3)
    index = np.full(int(tags.max()) + 1, -1, dtype=np.int64)
    known = used + 1
    index[known] = used                                   # our own nodes keep their numbers (tags + 1)
    new = np.setdiff1d(tags, known)
    row = np.full(int(tags.max()) + 1, -1, dtype=np.int64)
    row[tags] = np.arange(len(tags))
    index[new] = len(xyz) + np.arange(len(new))
    moved = np.abs(coords[row[known]] - xyz[used]).max(initial=0.0)
    if moved > 1e-12 * size:
        raise ValueError("Gmsh renumbered the boundary nodes of the tetrahedral zone (internal error).")
    xyz = np.vstack([xyz, coords[row[new]]])
    tets = index[np.asarray(conn, dtype=np.int64).reshape(-1, 4)]
    return tets, xyz


def _check_conformal(tets, caps, outer_tris):
    """Every cap and outer triangle is a face of exactly one tetrahedron."""
    faces = np.sort(np.vstack([tets[:, [0, 1, 2]], tets[:, [0, 1, 3]], tets[:, [0, 2, 3]], tets[:, [1, 2, 3]]]),
                    axis=1)
    have = {tuple(f) for f in faces.tolist()}
    want = np.sort(np.vstack([caps, outer_tris]), axis=1)
    missing = sum(tuple(f) not in have for f in want.tolist())
    if missing:
        raise ValueError(f"{missing} boundary triangles of the tetrahedral zone are not faces of a tetrahedron (Gmsh "
                         "split them): the mesh would not be conformal.")
