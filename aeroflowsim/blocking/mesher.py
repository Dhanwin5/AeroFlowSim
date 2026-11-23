# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The block mesher: from a Blocking (model.py) to the face-based Mesh (aeroflowsim/mesh.py).

The mesh is built from the outside in, and every piece that two blocks share is made ONCE and used by both, so
neighbouring blocks fit node for node:

    1. vertices   moved onto what they are tied to (a point, a curve, or the surfaces of their sides).
    2. edges      n + 1 nodes each, placed by the edge's spacing law (spacing.py) along the edge's real path:
                  a curve with parameters, the projection of the straight edge onto its surface(s), or a straight
                  line. The law works on the ARC LENGTH of that path, so "first cell 1 mm" is 1 mm on the curve.
    3. faces      (3D) filled from their four edges by transfinite interpolation, then projected onto the surface
                  the side is tied to.
    4. blocks     filled from their boundary by transfinite interpolation (2D: from 4 edges, 3D: from 6 faces).

TRANSFINITE INTERPOLATION (Gordon & Hall 1973) fills a patch from its boundary curves. In 2D, with the boundary
points b(u) (bottom), t(u) (top), l(v) (left), r(v) (right) and the corners:

    X(u, v) = (1 - v) b + v t + (1 - u) l + u r
              - [(1 - u)(1 - v) X00 + u (1 - v) X10 + u v X11 + (1 - u) v X01]

(blend the two pairs of opposite sides, then take away the corners that were counted twice). In 3D the same with
6 faces, minus 12 edges, plus 8 corners (tfi_3d below). The blending coordinates u, v (, w) are not the node
numbers but ARC-LENGTH based (Soni 1985): where the grid line from the bottom node i to the top node i crosses the
line from the left node j to the right node j in the unit square of the edges' own arc-length fractions,

    u = (s1 + t1 (s2 - s1)) / (1 - (s2 - s1)(t2 - t1)),   v = (t1 + s1 (t2 - t1)) / (1 - (s2 - s1)(t2 - t1))

with s1(i), s2(i) the fractions along bottom and top and t1(j), t2(j) along left and right. With them a clustering
on one edge is carried smoothly to the opposite edge instead of folding the cells.

Blocks with merged vertices: the nodes of a collapsed edge are one node, so the cells next to it have repeated nodes
and become prisms (3D) or triangles (2D); everything else stays as it is.

Optional ELLIPTIC SMOOTHING (Winslow 1966; Thompson, Thames & Mastin 1974): the inside of each block is relaxed
towards the solution of  sum_ij G^ij X_(xi_i xi_j) = 0  (the "inverse Laplace" equations: the grid lines behave like
the level lines of two / three harmonic functions, so they cannot cross in the continuous problem). It evens out
kinks but also relaxes the clustering away from the walls, so it is off by default.

2D blocks may instead be filled "wall_normal" (the grid lines of structured_mesh.grid_lines: leaving the wall along
its normal with an exact first layer, bending to the far-field point): the 2D O-grid and C-grid templates use it,
which makes their meshes identical to the ones structured_mesh.py made before blocks existed.
"""

import hashlib
import json

import numpy as np

from aeroflowsim.blocking import association, spacing
from aeroflowsim.blocking.model import CORNERS, LOCAL_SIDES, edge_key, side_key
from aeroflowsim.mesh import HEXAHEDRON, PATCH_TYPES, QUAD, TRIANGLE, WEDGE, Mesh

CHORD_SAMPLES = 8            # a projected edge is traced with this many points per cell (at least 64) [-]
UNNAMED = "unnamed"          # boundary name of outer sides nobody named
MAX_CELLS = 20_000_000       # refuse meshes larger than this [-]


# =============================================================================================
# Transfinite interpolation (pure functions of point arrays)
# =============================================================================================

def arc_fractions(points) -> np.ndarray:
    """Arc-length fraction 0 ... 1 of every point of a polyline (m, 3); equal steps if its length is zero."""
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    total = seg.sum()
    if not total > 0.0:
        return np.linspace(0.0, 1.0, len(points))
    s = np.r_[0.0, np.cumsum(seg)] / total
    s[-1] = 1.0
    return s


def soni(s1, s2, t1, t2):
    """Blending coordinates (u, v), each (nu + 1, nv + 1), from the arc fractions of bottom (s1), top (s2), left (t1)
    and right (t2): see the module docstring."""
    s1, s2, t1, t2 = s1[:, None], s2[:, None], t1[None, :], t2[None, :]
    denom = 1.0 - (s2 - s1) * (t2 - t1)
    return (s1 + t1 * (s2 - s1)) / denom, (t1 + s1 * (t2 - t1)) / denom


def tfi_2d(bottom, top, left, right) -> np.ndarray:
    """Points (nu + 1, nv + 1, 3) of the patch between four boundary polylines: bottom / top (nu + 1, 3) from left
    to right, left / right (nv + 1, 3) from bottom to top."""
    u, v = soni(arc_fractions(bottom), arc_fractions(top), arc_fractions(left), arc_fractions(right))
    u, v = u[..., None], v[..., None]
    x = ((1.0 - v) * bottom[:, None] + v * top[:, None] + (1.0 - u) * left[None, :] + u * right[None, :]
         - ((1.0 - u) * (1.0 - v) * bottom[0] + u * (1.0 - v) * bottom[-1] + u * v * top[-1] + (1.0 - u) * v * top[0]))
    x[:, 0], x[:, -1], x[0, :], x[-1, :] = bottom, top, left, right
    return x


def tfi_3d(x) -> np.ndarray:
    """Fill the inside of a block: x (ni + 1, nj + 1, nk + 1, 3) with its six faces set; the inside is replaced.

    Gordon-Hall: X = U + V + W - UV - UW - VW + UVW, where U blends the two i-faces, UV the four edges along k, and
    UVW the eight corners. Blending coordinates: each direction's coordinate is the arc-length fraction along the
    four block edges of that direction, blended across the block by the node fractions of the other two."""
    ni, nj, nk = (n - 1 for n in x.shape[:3])
    fi, fj, fk = np.arange(ni + 1) / ni, np.arange(nj + 1) / nj, np.arange(nk + 1) / nk

    def blend(axis):
        """Arc fraction along `axis`, blended from that direction's 4 edges with the other two node fractions."""
        edges = np.moveaxis(x, axis, 0)                       # (n_axis + 1, na + 1, nb + 1, 3)
        s = {(a, b): arc_fractions(edges[:, a, b]) for a in (0, -1) for b in (0, -1)}
        fa, fb = [f for k, f in enumerate((fi, fj, fk)) if k != axis]
        fa, fb = fa[None, :, None], fb[None, None, :]
        out = ((1 - fa) * (1 - fb) * s[(0, 0)][:, None, None] + fa * (1 - fb) * s[(-1, 0)][:, None, None]
               + (1 - fa) * fb * s[(0, -1)][:, None, None] + fa * fb * s[(-1, -1)][:, None, None])
        return np.moveaxis(out, 0, axis)[..., None]

    u, v, w = blend(0), blend(1), blend(2)
    i0, i1 = x[:1], x[-1:]
    j0, j1 = x[:, :1], x[:, -1:]
    k0, k1 = x[:, :, :1], x[:, :, -1:]
    face = (1 - u) * i0 + u * i1 + (1 - v) * j0 + v * j1 + (1 - w) * k0 + w * k1
    edge = ((1 - u) * (1 - v) * x[:1, :1] + u * (1 - v) * x[-1:, :1] + (1 - u) * v * x[:1, -1:] + u * v * x[-1:, -1:]
            + (1 - u) * (1 - w) * x[:1, :, :1] + u * (1 - w) * x[-1:, :, :1] + (1 - u) * w * x[:1, :, -1:]
            + u * w * x[-1:, :, -1:]
            + (1 - v) * (1 - w) * x[:, :1, :1] + v * (1 - w) * x[:, -1:, :1] + (1 - v) * w * x[:, :1, -1:]
            + v * w * x[:, -1:, -1:])
    corner = 0.0
    for a, wa in ((0, 1 - u), (-1, u)):
        for b, wb in ((0, 1 - v), (-1, v)):
            for c, wc in ((0, 1 - w), (-1, w)):
                corner = corner + wa * wb * wc * x[a, b, c]
    out = x.copy()
    inner = face - edge + corner
    out[1:-1, 1:-1, 1:-1] = inner[1:-1, 1:-1, 1:-1]
    return out


def winslow(x, iterations, relax=0.8) -> np.ndarray:
    """Elliptic (Winslow) smoothing of the inside of one block; x (.., 3) with 2 or 3 grid directions (see the module
    docstring). The boundary nodes stay. Jacobi sweeps with under-relaxation."""
    x = x.copy()
    dims = x.ndim - 1
    if min(x.shape[:dims]) < 3:
        return x
    inner = (slice(1, -1),) * dims

    def shift(*steps):
        return x[tuple(slice(1 + s, x.shape[k] - 1 + s) for k, s in enumerate(steps))]

    for _ in range(int(iterations)):
        first = [0.5 * (shift(*[1 if k == d else 0 for k in range(dims)])
                        - shift(*[-1 if k == d else 0 for k in range(dims)])) for d in range(dims)]
        g = [[np.einsum("...i,...i->...", first[a], first[b]) for b in range(dims)] for a in range(dims)]
        if dims == 2:
            big = {(0, 0): g[1][1], (1, 1): g[0][0], (0, 1): -g[0][1]}
        else:
            big = {(0, 0): g[1][1] * g[2][2] - g[1][2] ** 2, (1, 1): g[0][0] * g[2][2] - g[0][2] ** 2,
                   (2, 2): g[0][0] * g[1][1] - g[0][1] ** 2, (0, 1): g[0][2] * g[1][2] - g[0][1] * g[2][2],
                   (0, 2): g[0][1] * g[1][2] - g[0][2] * g[1][1], (1, 2): g[0][1] * g[0][2] - g[1][2] * g[0][0]}
        total, weight = 0.0, 0.0
        for d in range(dims):
            plus, minus = [0] * dims, [0] * dims
            plus[d], minus[d] = 1, -1
            total = total + big[(d, d)][..., None] * (shift(*plus) + shift(*minus))
            weight = weight + 2.0 * big[(d, d)]
        for a in range(dims):
            for b in range(a + 1, dims):
                mixed = 0.0
                for sa in (1, -1):
                    for sb in (1, -1):
                        steps = [0] * dims
                        steps[a], steps[b] = sa, sb
                        mixed = mixed + sa * sb * shift(*steps)
                total = total + 2.0 * big[(a, b)][..., None] * 0.25 * mixed
        new = total / np.maximum(weight, 1e-300)[..., None]
        x[inner] = (1.0 - relax) * x[inner] + relax * new
    return x


# =============================================================================================
# The mesher
# =============================================================================================

class _Nodes:
    """Growing list of node coordinates."""

    def __init__(self):
        self.xyz = np.zeros((1024, 3))
        self.count = 0

    def new(self, points) -> np.ndarray:
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        need = self.count + len(points)
        if need > len(self.xyz):
            grown = np.zeros((max(need, 2 * len(self.xyz)), 3))
            grown[:self.count] = self.xyz[:self.count]
            self.xyz = grown
        self.xyz[self.count:need] = points
        ids = np.arange(self.count, need)
        self.count = need
        return ids


class MeshCache:
    """Points of the vertices, edges, faces and blocks of the last mesh, each stored under a FINGERPRINT of everything
    it depends on (its corner / boundary node coordinates, cell counts, spacing law, ties, smoothing and the geometry
    key). A re-mesh after an edit takes the points of every unchanged piece from here instead of projecting and
    interpolating them again, and visits the pieces in the same order, so the mesh is IDENTICAL (node numbers and
    coordinates, bit for bit) to a mesh made from scratch; only the pieces the edit touched are recomputed.
    Only the pieces of the latest mesh are kept (memory: about one mesh's nodes)."""

    def __init__(self):
        self.store = {}
        self.reused = self.computed = 0
        self._next = {}

    def begin(self):
        self.reused = self.computed = 0
        self._next = {}

    def get(self, key, make):
        """The points of the piece with fingerprint `key`; make() computes them when they are not stored."""
        points = self.store.get(key)
        if points is None:
            points = np.array(make(), dtype=float, copy=True)
            self.computed += 1
        else:
            self.reused += 1
        self._next[key] = points
        return points

    def end(self):
        self.store, self._next = self._next, {}


def _fingerprint(*parts) -> bytes:
    """Hash of numbers, arrays and plain data (arrays by their exact bytes)."""
    h = hashlib.blake2b(digest_size=20)
    for part in parts:
        if isinstance(part, np.ndarray):
            h.update(str(part.shape).encode())
            h.update(np.ascontiguousarray(part, dtype=float).tobytes())
        else:
            h.update(json.dumps(part, sort_keys=True, default=str).encode())
        h.update(b"|")
    return h.digest()


class _NoCache:
    """mesh_blocking without a cache: every piece is computed."""

    reused = computed = 0

    @staticmethod
    def get(key, make):
        return make()


def mesh_blocking(blocking, geometry=None, smooth=0, info=None, progress=None, grids=None, cache=None,
                  geometry_key=None) -> Mesh:
    """The mesh of a blocking (see the module docstring).

    geometry: a shapes.Geometry or the CAD geometry of the workspace (kernel3d.CadGeometry); None = no projection.
    smooth:   number of elliptic smoothing sweeps inside each block (0 = plain transfinite interpolation).
    progress: optional function(fraction 0 ... 1, text). ValueError in plain words when the blocking has an error.
    grids:    optional dict, filled with {block id: node numbers (ni, nj[, nk])} (structured CGNS export).
    cache:    optional MeshCache of the previous mesh: only the pieces an edit changed are recomputed (same result).
    geometry_key: text that changes whenever the geometry changes (needed for the cache when geometry is given;
              without it nothing projected is reused).
    """
    b = blocking
    errors = [text for level, text in b.check() if level == "error"]
    if errors:
        raise ValueError(" ".join(errors))
    cells_expected = b.cell_count()
    if cells_expected > MAX_CELLS:
        raise ValueError(f"This blocking would give {cells_expected:,} cells (limit {MAX_CELLS:,}): use fewer cells.")
    dim = b.dim
    if b.helpers:                                  # helper surfaces (e.g. the shell of a split O-grid) on top
        from aeroflowsim.blocking.shapes import Layered
        geometry = Layered(geometry, b.helpers)
    tell = progress or (lambda fraction, text: None)
    edge_targets, vertex_targets = association.targets(b) if geometry is not None else ({}, {})
    nodes = _Nodes()
    use = cache if cache is not None and (geometry is None or geometry_key is not None) else _NoCache()
    if use is cache:
        cache.begin()
    gkey = [geometry_key if geometry is not None else None, b.helpers]

    # ---- 1. vertices ---------------------------------------------------------------------------
    def vertex_point(v):
        p = np.asarray(b.vertices[v], dtype=float)
        tied = b.vertex_assoc.get(v)
        if tied and "point" in tied:
            p = np.asarray(tied["point"], dtype=float)
        elif geometry is not None and tied and "curve" in tied:
            curve = geometry.curve(tied["curve"])
            if curve is not None and tied.get("s") is not None:
                p = curve.evaluate(np.array([tied["s"]]))[0]
            else:
                p = association.project(geometry, [tied["curve"]], p)[0]
        elif geometry is not None and v in vertex_targets:
            p = association.project(geometry, vertex_targets[v], p)[0]
        return p

    vertex_node = {}
    for v in sorted(b.vertices):
        key = _fingerprint("v", gkey, list(b.vertices[v]), b.vertex_assoc.get(v), vertex_targets.get(v))
        vertex_node[v] = int(nodes.new(use.get(key, lambda: vertex_point(v)))[0])

    # ---- 2. edges ------------------------------------------------------------------------------
    counts = {}

    def count(a, b_):
        key = edge_key(a, b_)
        if key not in counts:
            counts[key] = b.count(a, b_)
        return counts[key]

    def law_fractions(key, n, length):
        record = b.laws.get(key)
        if record is None:
            return np.linspace(0.0, 1.0, n + 1)
        t = spacing.fractions(record["law"], n, length)
        return t if record["start"] == key[0] else (1.0 - t[::-1])

    def edge_points(key, n, pa, pc, tied, surfaces):
        curve = geometry.curve(surfaces[0]) if geometry is not None and len(surfaces) == 1 else None
        if curve is not None and (tied or dim == 2):          # a curve with parameters: nodes at exact fractions
            span = (tied or {}).get("span") or [curve.locate(pa), curve.locate(pc)]
            t = law_fractions(key, n, curve.length * abs(span[1] - span[0]))
            points = curve.evaluate(span[0] + t * (span[1] - span[0]))
        elif surfaces:                                         # the straight edge projected onto its surface(s)
            m = max(64, CHORD_SAMPLES * n)
            path = association.project(geometry, surfaces, pa + np.linspace(0.0, 1.0, m + 1)[:, None] * (pc - pa))
            path[0], path[-1] = pa, pc
            arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
            t = law_fractions(key, n, float(arc[-1]))
            points = np.column_stack([np.interp(t * arc[-1], arc, path[:, k]) for k in range(3)])
            points = association.project(geometry, surfaces, points)
        else:
            t = law_fractions(key, n, float(np.linalg.norm(pc - pa)))
            points = pa + t[:, None] * (pc - pa)
        return points[1:-1]

    copies = getattr(b, "edge_copies", {})
    for key, source in sorted(copies.items()):                # the ends of a copied edge follow their sources
        for v, sv in zip(key, source):
            shift = np.asarray(b.vertices[v], dtype=float) - np.asarray(b.vertices[sv], dtype=float)
            nodes.xyz[vertex_node[v]] = nodes.xyz[vertex_node[sv]] + shift
    edge_nodes = {}
    for key in b.edges():
        if key in copies:
            continue
        a, c = key
        n = count(a, c)
        pa, pc = nodes.xyz[vertex_node[a]].copy(), nodes.xyz[vertex_node[c]].copy()
        tied = b.edge_assoc.get(key) if geometry is not None else None
        surfaces = [tied["curve"]] if tied else edge_targets.get(key, [])
        fp = _fingerprint("e", gkey, dim, list(key), n, pa, pc, tied, surfaces, b.laws.get(key))
        ids = np.empty(n + 1, dtype=np.int64)
        ids[0], ids[-1] = vertex_node[a], vertex_node[c]
        ids[1:-1] = nodes.new(use.get(fp, lambda: edge_points(key, n, pa, pc, tied, surfaces)))
        edge_nodes[key] = ids

    for key, (sa, sc) in sorted(copies.items()):              # exact copies of other edges, moved
        n = count(*key)
        if n != count(sa, sc):
            raise ValueError(f"the edge {key[0]} - {key[1]} copies an edge with another number of cells")
        source = edge_nodes[edge_key(sa, sc)]
        source = source if edge_key(sa, sc) == (sa, sc) else source[::-1]
        shift = nodes.xyz[vertex_node[key[0]]] - nodes.xyz[vertex_node[sa]]
        ids = np.empty(n + 1, dtype=np.int64)
        ids[0], ids[-1] = vertex_node[key[0]], vertex_node[key[1]]
        ids[1:-1] = nodes.new(nodes.xyz[source[1:-1]] + shift)
        edge_nodes[key] = ids

    def edge_ids(p, q, n):
        """Node ids from vertex p to vertex q; a collapsed edge (p == q) is n + 1 times the one node."""
        if p == q:
            return np.full(n + 1, vertex_node[p], dtype=np.int64)
        ids = edge_nodes[edge_key(p, q)]
        return ids if edge_key(p, q) == (p, q) else ids[::-1]

    def block_counts(block):
        out = []
        for d in range(dim):
            p, q = next((p, q) for d2, p, q in b.block_edges(block) if d2 == d and p != q)
            out.append(count(p, q))
        return out

    # ---- 3. faces (3D) -------------------------------------------------------------------------
    face_nodes = {}

    def face_ids(corners, nu, nv):
        """Node ids (nu + 1, nv + 1) of the side with the corner vertices (u0 v0), (u1 v0), (u1 v1), (u0 v1)."""
        c00, c10, c11, c01 = corners
        grid = np.full((nu + 1, nv + 1), -1, dtype=np.int64)
        grid[:, 0], grid[:, -1] = edge_ids(c00, c10, nu), edge_ids(c01, c11, nu)
        grid[0, :], grid[-1, :] = edge_ids(c00, c01, nv), edge_ids(c10, c11, nv)
        if c00 == c10 and c01 == c11:                          # squeezed to a line along v
            grid[:, :] = grid[0, :][None, :]
            return grid
        if c00 == c01 and c10 == c11:
            grid[:, :] = grid[:, 0][:, None]
            return grid
        key = side_key(corners)
        if key in face_nodes:                                  # made by the neighbouring block: turn it to fit
            wanted = (grid[0, 0], grid[-1, 0], grid[-1, -1], grid[0, -1])
            for base in (face_nodes[key], face_nodes[key].T):
                for su in (1, -1):
                    for sv in (1, -1):
                        g = base[::su, ::sv]
                        if g.shape == grid.shape and (g[0, 0], g[-1, 0], g[-1, -1], g[0, -1]) == wanted and \
                                np.array_equal(g[:, 0], grid[:, 0]) and np.array_equal(g[0, :], grid[0, :]):
                            return g
            raise ValueError("two blocks do not fit together on a shared face (different cell counts)")
        rim = [nodes.xyz[grid[:, 0]], nodes.xyz[grid[:, -1]], nodes.xyz[grid[0, :]], nodes.xyz[grid[-1, :]]]
        surface = (b.side_assoc.get(key) or {}).get("surface")

        def face_points():
            inside = tfi_2d(*rim)[1:-1, 1:-1].reshape(-1, 3)
            if geometry is not None and surface is not None and len(inside):
                inside = association.project(geometry, [surface], inside)
            return inside

        fp = _fingerprint("f", gkey, surface if geometry is not None else None, *rim)
        grid[1:-1, 1:-1] = nodes.new(use.get(fp, face_points)).reshape(nu - 1, nv - 1)
        face_nodes[key] = grid
        return grid

    # ---- 4. blocks -----------------------------------------------------------------------------
    cell_rows, cell_kinds, cell_zone = [], [], []
    block_ids = {}
    order = sorted(b.blocks, key=lambda blk: (b.fills.get(blk, {}).get("kind") != "wall_normal", blk))
    for number, block in enumerate(order):
        tell(number / max(len(order), 1), f"Filling block {block}")
        n = block_counts(block)
        sides = b.block_sides(block)
        grid = np.full([m + 1 for m in n], -1, dtype=np.int64)
        for (d, s), corners in sides.items():
            where = [slice(None)] * dim
            where[d] = 0 if s == 0 else -1
            others = [a for a in range(dim) if a != d]
            if dim == 2:
                grid[tuple(where)] = edge_ids(corners[0], corners[1], n[others[0]])
            else:
                grid[tuple(where)] = face_ids(corners, n[others[0]], n[others[1]])
        fill = b.fills.get(block, {})
        inner = (slice(1, -1),) * dim
        if dim == 2 and fill.get("kind") == "wall_normal":
            _fill_wall_normal(b, block, grid, nodes, fill, geometry, edge_targets, n)
        else:
            x0 = nodes.xyz[np.maximum(grid, 0)]

            def block_points(x=x0):
                x = tfi_2d(x[:, 0], x[:, -1], x[0, :], x[-1, :]) if dim == 2 else tfi_3d(x)
                if smooth:
                    x = winslow(x, smooth)
                return x[inner].reshape(-1, 3)

            # the fingerprint: the block's boundary nodes (TFI and smoothing read nothing else)
            rim = x0.copy()
            rim[inner] = 0.0
            fp = _fingerprint("b", dim, int(smooth), rim)
            grid[inner] = nodes.new(use.get(fp, block_points)).reshape(grid[inner].shape)
        block_ids[block] = grid
        if grids is not None:
            grids[block] = grid.copy()
        rows, kinds = _cells(grid, nodes.xyz, dim, block)
        cell_rows.append(rows)
        cell_kinds.append(kinds)
        cell_zone += [b.zones.get(block, "fluid")] * len(rows)

    xyz = nodes.xyz[:nodes.count].copy()
    if b.axisymmetric:
        xyz[:, 1] = np.maximum(xyz[:, 1], 0.0)
    cells, kinds = np.vstack(cell_rows), np.concatenate(cell_kinds)

    # ---- boundary patches ----------------------------------------------------------------------
    boundary = {}
    for key, (block, (d, s)) in sorted(b.boundary_sides().items()):
        tied = b.side_assoc.get(key) or {}
        name, kind = tied.get("patch") or UNNAMED, tied.get("type") or "wall"
        if kind not in PATCH_TYPES:
            raise ValueError(f"Boundary '{name}': the type '{kind}' is not one of {', '.join(PATCH_TYPES)}.")
        if name in boundary and boundary[name][0] != kind:
            raise ValueError(f"Boundary '{name}' has two types ({boundary[name][0]} and {kind}): use one.")
        where = [slice(None)] * dim
        where[d] = 0 if s == 0 else -1
        faces = _faces(block_ids[block][tuple(where)], dim)
        boundary.setdefault(name, (kind, []))[1].append(faces)
    boundary = {name: (kind, np.vstack(parts)) for name, (kind, parts) in boundary.items()}

    zones = None
    if len(set(cell_zone)) > 1:
        zone = np.array(cell_zone)
        zones = {name: np.flatnonzero(zone == name) for name in sorted(set(cell_zone))}
    facts = {"generator": "blocking", "blocks": len(b.blocks), "smoothing_sweeps": int(smooth),
             "axisymmetric": b.axisymmetric, **(info or {})}
    if use is cache:
        cache.end()
        facts["pieces_reused"], facts["pieces_computed"] = cache.reused, cache.computed
    tell(1.0, "Building the mesh")
    return Mesh.from_cells(xyz, kinds, cells, boundary, dim=dim, axisymmetric=b.axisymmetric, info=facts,
                           cell_zones=zones)


def _fill_wall_normal(b, block, grid, nodes, fill, geometry, edge_targets, n):
    """Fill a 2D block whose j = 0 side is the wall with the grid lines of structured_mesh.grid_lines; the two
    side edges (i = 0 and i = last) take those lines too, so neighbouring blocks get the same nodes."""
    from aeroflowsim import structured_mesh
    wall, far = nodes.xyz[grid[:, 0], :2], nodes.xyz[grid[:, -1], :2]
    normals = fill.get("normals")
    normals = structured_mesh._normals(wall.copy(), False) if normals is None else np.asarray(normals, dtype=float)
    lines, _ = structured_mesh.grid_lines(wall, far, n[1], float(fill["first_height"]), normals)     # (j, i, 2)
    inside = np.transpose(lines[1:-1], (1, 0, 2))                                                    # (i, j, 2)
    fresh = grid[:, 1:-1] < 0
    ids = grid[:, 1:-1].copy()
    ids[fresh] = nodes.new(np.zeros((int(fresh.sum()), 3)))
    grid[:, 1:-1] = ids
    nodes.xyz[ids.ravel(), :2] = inside.reshape(-1, 2)
    nodes.xyz[ids.ravel(), 2] = 0.0
    verts = b.blocks[block]
    if geometry is not None:
        for column, (p, q) in ((0, (verts[0], verts[3])), (-1, (verts[1], verts[2]))):
            surfaces = edge_targets.get(edge_key(p, q))
            if surfaces and len(ids[column]):                   # e.g. a symmetry line: the nodes go back onto it
                nodes.xyz[ids[column]] = association.project(geometry, surfaces, nodes.xyz[ids[column]])


def _cells(grid, xyz, dim, block):
    """(cell node rows padded with -1 (c, 8), VTK cell types (c,)) of one block's node-id grid."""
    if dim == 2:
        quads = np.stack([grid[:-1, :-1], grid[1:, :-1], grid[1:, 1:], grid[:-1, 1:]], axis=-1).reshape(-1, 4)
        rows = np.full((len(quads), 8), -1, dtype=np.int64)
        kinds = np.full(len(quads), QUAD, dtype=np.int32)
        rows[:, :4] = quads
        for k in range(4):                                     # a repeated node: the quad is a triangle
            same = quads[:, k] == quads[:, (k + 1) % 4]
            if np.any(same):
                keep = [j for j in range(4) if j != (k + 1) % 4]
                rows[same, :3], rows[same, 3] = quads[same][:, keep], -1
                kinds[same] = TRIANGLE
        _refuse_degenerate(rows, kinds, block)
        return rows, kinds
    a, c = slice(None, -1), slice(1, None)
    hexes = np.stack([grid[a, a, a], grid[c, a, a], grid[c, c, a], grid[a, c, a],
                      grid[a, a, c], grid[c, a, c], grid[c, c, c], grid[a, c, c]], axis=-1).reshape(-1, 8)
    rows = hexes.copy()
    kinds = np.full(len(hexes), HEXAHEDRON, dtype=np.int32)
    unique = (np.diff(np.sort(hexes, axis=1), axis=1) != 0).sum(axis=1) + 1
    for index in np.flatnonzero(unique < 8):                   # few cells: those along a collapsed edge
        rows[index], kinds[index] = _wedge(hexes[index], xyz, block), WEDGE
    return rows, kinds


def _refuse_degenerate(rows, kinds, block):
    counts = np.array([len(set(r[r >= 0].tolist())) for r in rows[kinds == TRIANGLE]])
    if np.any(counts < 3):
        raise ValueError(f"Block {block} has cells squeezed to a line: two of its vertices lie on top of each other.")


def _wedge(hexa, xyz, block):
    """The prism (VTK wedge, padded to 8) of a hexahedron with two collapsed parallel edges on one face."""
    corners = CORNERS[3]
    collapsed = [(p, q) for p in range(8) for q in range(p + 1, 8) if hexa[p] == hexa[q]
                 and sum(x != y for x, y in zip(corners[p], corners[q])) == 1]
    if len(set(hexa.tolist())) != 6 or len(collapsed) != 2:
        raise ValueError(f"Block {block} has cells that are neither hexahedra nor prisms (vertices merged in a way "
                         "that cannot be meshed).")
    d = next(k for k in range(3) if corners[collapsed[0][0]][k] != corners[collapsed[0][1]][k])
    in_face = set(collapsed[0]) | set(collapsed[1])
    d2 = next(k for k in range(3) if k != d and len({corners[p][k] for p in in_face}) == 1)
    d3 = 3 - d - d2                                           # the triangles lie across this direction
    bottom = [p for p in LOCAL_SIDES[3][(d3, 0)]]
    keep = []
    for p in bottom:
        if hexa[p] not in [hexa[q] for q in keep]:
            keep.append(p)
    top = []
    for p in keep:
        other = list(corners[p])
        other[d3] = 1
        top.append(corners.index(tuple(other)))
    wedge = [hexa[p] for p in keep] + [hexa[p] for p in top]
    p0, p1, p2, p3 = (xyz[k] for k in (wedge[0], wedge[1], wedge[2], wedge[3]))
    if np.dot(np.cross(p1 - p0, p2 - p0), p3 - p0) > 0.0:     # VTK: the bottom triangle's normal points away from the top
        wedge = [wedge[0], wedge[2], wedge[1], wedge[3], wedge[5], wedge[4]]
    return np.array(wedge + [-1, -1], dtype=np.int64)


def _faces(ids, dim):
    """Boundary faces (rows padded with -1 to 4) of one block side's node ids; collapsed pieces are left out."""
    if dim == 2:
        pairs = np.column_stack([ids[:-1], ids[1:]])
        pairs = pairs[pairs[:, 0] != pairs[:, 1]]
        return np.column_stack([pairs, np.full((len(pairs), 2), -1, dtype=np.int64)])
    quads = np.stack([ids[:-1, :-1], ids[1:, :-1], ids[1:, 1:], ids[:-1, 1:]], axis=-1).reshape(-1, 4)
    repeated = np.any(quads == np.roll(quads, 1, axis=1), axis=1)
    out = [quads[~repeated]]
    for row in quads[repeated]:                                # next to a collapsed edge: a triangle, or nothing
        distinct = [row[k] for k in range(4) if row[k] != row[k - 1]]
        if len(distinct) == 3:
            out.append(np.array([distinct + [-1]], dtype=np.int64))
    return np.vstack(out)
