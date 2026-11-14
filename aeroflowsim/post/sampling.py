# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Values at points, along lines (exact per cell) and on another mesh.

Point value: the cell that contains the point, and the solver's own linear reconstruction inside it,
    phi(x) = phi_c + grad(phi)_c . (x - x_c)
(least-squares gradient, no limiter: smooth regions are second-order accurate; at a shock the value may
overshoot by the size of the jump across one cell, as any unlimited reconstruction).
"Cell values" mode returns phi_c itself (honest inspection), "node" mode the inverse-distance node values
interpolated inside the cell.

Line sampling: the line is cut at every mesh face it crosses; each piece lies in exactly one cell, so the
value along the piece is that cell's linear reconstruction. The samples are the two ends of every piece:
where two cells meet there are two values at the same position (the jump between the cells' reconstructions
is shown, not hidden). Integrals along the line use these pieces with 2-point Gauss quadrature, which is exact
for the linear value times the linear radius of an axisymmetric surface.

Interpolation onto a new mesh: inverse-distance weighting from the k nearest old cell centres (scipy cKDTree),
k = 4 by default; an old cell centre that coincides with a new one is copied exactly.

3D meshes (3D Results workspace stage): the same functions take points with three coordinates. The containing cell is
found with the cells' face planes (locate_3d), and a line is cut by walking from cell to cell through the faces it
crosses (cut_line_3d), see the end of this file.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from aeroflowsim.post.fields import boundary_face_values, field_values, node_values

LINEAR, CELL, NODE = "linear", "cell", "node"


def _tree(sol):
    if "_tree" not in sol._cache:
        sol._cache["_tree"] = cKDTree(sol.geom.cell_centres)       # (C, 2) or, for a 3D mesh, (C, 3)
    return sol._cache["_tree"]


def _cell_polygons(sol):
    """(C, k, 2) corner coordinates of every 2D cell (padded with the first corner) and the corner counts."""
    if "_polygons" not in sol._cache:
        cn = sol.mesh.cell_nodes
        counts = (cn >= 0).sum(axis=1)
        safe = np.where(cn >= 0, cn, cn[:, :1])
        sol._cache["_polygons"] = (sol.mesh.nodes[safe, :2], counts)
    return sol._cache["_polygons"]


def _inside(points, polys, counts):
    """True where the point lies inside (or on the edge of) its polygon (winding by edge cross products)."""
    k = polys.shape[1]
    sign_pos = np.ones(len(points), dtype=bool)
    sign_neg = np.ones(len(points), dtype=bool)
    for i in range(k):
        a = polys[:, i]
        b = np.where((i + 1 < counts)[:, None], polys[:, (i + 1) % k], polys[:, 0])
        valid = i < counts
        cross = (b[:, 0] - a[:, 0]) * (points[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (points[:, 0] - a[:, 0])
        tol = 1e-12 * np.maximum(np.abs(b - a).sum(axis=1), 1e-300) ** 2
        sign_pos &= ~valid | (cross >= -tol)
        sign_neg &= ~valid | (cross <= tol)
    return sign_pos | sign_neg


def locate(sol, points, candidates=12) -> np.ndarray:
    """(n,) index of the cell containing each point (x, y) - 3D meshes: (x, y, z) - or -1 outside the mesh."""
    if sol.mesh.dim == 3:
        return locate_3d(sol, points, max(candidates, 16))
    pts = np.atleast_2d(np.asarray(points, dtype=float))[:, :2]
    polys, counts = _cell_polygons(sol)
    k = min(candidates, sol.mesh.n_cells)
    _, idx = _tree(sol).query(pts, k=k)
    idx = idx.reshape(len(pts), k)
    out = np.full(len(pts), -1, dtype=np.int64)
    todo = np.ones(len(pts), dtype=bool)
    for j in range(k):
        c = idx[:, j]
        hit = todo & _inside(pts, polys[c], counts[c])
        out[hit] = c[hit]
        todo &= ~hit
        if not todo.any():
            break
    if todo.any():                                  # rare: a long thin cell whose centre is far away
        for i in np.flatnonzero(todo):
            hit = np.flatnonzero(_inside(np.repeat(pts[i:i + 1], len(polys), 0), polys, counts))
            if len(hit):
                out[i] = hit[0]
    return out


def field_gradient(sol, name):
    """Least-squares gradient (2, C) - 3D: (3, C) - of a field (boundary values from the boundary condition)."""
    cache = sol._cache.setdefault("gradients_of", {})
    if name not in cache:
        values = field_values(sol, name)
        cache[name] = sol.gradient_of(values, boundary_face_values(sol, name))
    return cache[name]


def values_at(sol, name, points, cells=None, mode=LINEAR) -> np.ndarray:
    """(n,) field values at points (NaN outside the mesh). cells: the containing cells if known."""
    dim = 3 if sol.mesh.dim == 3 else 2
    pts = np.atleast_2d(np.asarray(points, dtype=float))[:, :dim]
    cells = locate(sol, pts) if cells is None else np.asarray(cells)
    out = np.full(len(pts), np.nan)
    ok = cells >= 0
    c = cells[ok]
    values = field_values(sol, name)
    if mode == CELL:
        out[ok] = values[c]
    elif mode == NODE:
        out[ok] = _node_interpolation(sol, name, pts[ok], c)
    else:
        g = field_gradient(sol, name)
        d = pts[ok] - sol.geom.cell_centres[c, :dim]
        out[ok] = values[c] + sum(g[i, c] * d[:, i] for i in range(dim))
    return out


def _node_interpolation(sol, name, pts, cells):
    """Inverse-distance mean of the cell's node values at the points (smooth across cells)."""
    nv = node_values(sol, name)
    cn = sol.mesh.cell_nodes[cells]
    if sol.mesh.dim == 3:
        corners = sol.mesh.nodes[np.where(cn >= 0, cn, cn[:, :1]), :3]
    else:
        corners = _cell_polygons(sol)[0][cells]
    d = np.linalg.norm(corners - pts[:, None, :], axis=2)
    w = np.where(cn >= 0, 1.0 / np.maximum(d, 1e-300), 0.0)
    exact = d < 1e-14
    w = np.where(exact.any(axis=1)[:, None], exact.astype(float), w)
    return np.sum(w * nv[np.where(cn >= 0, cn, 0)], axis=1) / np.sum(w, axis=1)


# ---- lines ------------------------------------------------------------------------------------------

@dataclass
class LinePieces:
    """A straight line cut into pieces, one per cell it crosses (pieces outside the mesh are left out)."""

    start: np.ndarray        # (2,) [m]; (3,) on a 3D mesh
    end: np.ndarray          # (2,) [m]
    t0: np.ndarray           # (n,) start of each piece as a fraction of the line [0, 1]
    t1: np.ndarray           # (n,) end of each piece
    cells: np.ndarray        # (n,) cell of each piece

    @property
    def length(self) -> float:
        return float(np.linalg.norm(self.end - self.start))

    def points(self, t) -> np.ndarray:
        t = np.asarray(t, dtype=float)
        return self.start[None, :] + t[:, None] * (self.end - self.start)[None, :]

    @property
    def normal(self) -> np.ndarray:
        """Unit normal of the line: the direction vector turned 90 deg clockwise ((dy, -dx) / L). 2D only."""
        d = (self.end - self.start) / max(self.length, 1e-300)
        return np.array([d[1], -d[0]])


def cut_line(sol, start, end) -> LinePieces:
    """Cut the segment start -> end at every face it crosses (3D meshes: cut_line_3d)."""
    if sol.mesh.dim == 3:
        return cut_line_3d(sol, start, end)
    p0, p1 = np.asarray(start, dtype=float)[:2], np.asarray(end, dtype=float)[:2]
    d = p1 - p0
    mesh = sol.mesh
    fn = mesh.face_nodes[:, :2]
    a, b = mesh.nodes[fn[:, 0], :2], mesh.nodes[fn[:, 1], :2]
    e = b - a
    denom = d[0] * e[:, 1] - d[1] * e[:, 0]
    ok = np.abs(denom) > 1e-300
    w = a - p0
    t = np.where(ok, (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / np.where(ok, denom, 1.0), np.nan)
    s = np.where(ok, (w[:, 0] * d[1] - w[:, 1] * d[0]) / np.where(ok, denom, 1.0), np.nan)
    hit = ok & (t > 0.0) & (t < 1.0) & (s >= -1e-12) & (s <= 1.0 + 1e-12)
    ts = np.unique(np.concatenate([[0.0, 1.0], t[hit]]))
    keep = np.concatenate([[True], np.diff(ts) > 1e-12])
    ts = ts[keep]
    if ts[-1] < 1.0:
        ts[-1] = 1.0
    mids = 0.5 * (ts[:-1] + ts[1:])
    cells = locate(sol, p0[None, :] + mids[:, None] * d[None, :])
    inside = cells >= 0
    return LinePieces(p0, p1, ts[:-1][inside], ts[1:][inside], cells[inside])


def sample_line(sol, name, start, end, mode=LINEAR):
    """Values along a line: (t, points (n, 2), values) with t the fraction along the line; two samples per piece
    (its ends), so the result is exact per cell. NaN-free: parts outside the mesh are left out."""
    pieces = cut_line(sol, start, end)
    t = np.column_stack([pieces.t0, pieces.t1]).ravel()
    cells = np.repeat(pieces.cells, 2)
    pts = pieces.points(t)
    return t, pts, values_at(sol, name, pts, cells, mode)


def interpolate_cells(old_centres, old_values, new_centres, k=4) -> np.ndarray:
    """Cell values (n_vars, C_old) moved onto new cell centres (n_vars, C_new) by inverse-distance weighting of the
    k nearest old centres (Shepard). Used to start a run on a refined mesh from the old solution."""
    old_values = np.atleast_2d(np.asarray(old_values, dtype=float))
    old_centres = np.asarray(old_centres, dtype=float)
    d = 3 if old_centres.shape[1] == 3 and np.asarray(new_centres).shape[1] == 3 else 2    # 3D meshes: x, y, z
    tree = cKDTree(old_centres[:, :d])
    k = min(k, len(old_centres))
    dist, idx = tree.query(np.asarray(new_centres, dtype=float)[:, :d], k=k)
    dist, idx = dist.reshape(len(new_centres), k), idx.reshape(len(new_centres), k)
    exact = dist[:, 0] < 1e-14
    w = 1.0 / np.maximum(dist, 1e-300)
    w[exact] = 0.0
    w[exact, 0] = 1.0
    w /= w.sum(axis=1, keepdims=True)
    return np.einsum("vck,ck->vc", old_values[:, idx], w)


# ---- 3D: the cell that contains a point, a line cut cell by cell --------------------------------------
# A 3D cell is a convex polyhedron: a point is inside when it lies behind every face plane,
#     (x - x_face) . n_out <= 0        for all the faces of the cell.
# FVGeometry already stores every cell's faces with their outward normals (slot_normal) and centres (slot_offset).

INSIDE_TOL = 1e-9          # x the cell size: round-off allowance of the inside test
NEAR_TOL = 1e-3            # x the cell size: a point picked ON a boundary (a hair outside) still belongs to its cell


def cell_violation(g, pts, cells):
    """How far each point lies OUTSIDE its cell [m]: the largest distance beyond one of the cell's face planes
    (<= 0: inside), and the slot of that face. pts (n, 3), cells (n,)."""
    d = np.einsum("nkd,nkd->nk", pts[:, None, :] - g.cell_centres[cells][:, None, :] - g.slot_offset[cells],
                  g.slot_normal[cells])
    d = np.where(g.slot_used[cells], d, -np.inf)
    worst = d.argmax(axis=1)
    return d[np.arange(len(cells)), worst], worst


def walk(g, pts, cells, max_hops=200) -> np.ndarray:
    """From a start cell, step through the face each point lies farthest beyond, until the cell that contains the
    point is reached; -1 where the way leads out through a boundary face (the point is outside the mesh, or behind
    a wall). The streamline tracer uses this after every step (the next cell is one or two faces away)."""
    pts = np.asarray(pts, dtype=float)
    out = np.array(cells, dtype=np.int64)
    prev = np.full(len(out), -1, dtype=np.int64)
    todo = np.flatnonzero(out >= 0)
    for _ in range(max_hops):
        if not len(todo):
            break
        c = out[todo]
        v, slot = cell_violation(g, pts[todo], c)
        nxt = g.slot_other[c, slot]
        # inside; or two neighbours each send the point to the other (it lies in the sliver of a warped face)
        done = (v <= INSIDE_TOL * g.cell_size[c]) | (nxt == prev[todo])
        leave = ~done & (nxt >= g.n_cells)
        move = ~done & ~leave
        out[todo[leave]] = -1
        prev[todo[move]] = c[move]
        out[todo[move]] = nxt[move]
        todo = todo[move]
    out[todo] = -1
    return out


def locate_3d(sol, points, candidates=16, exhaustive=False) -> np.ndarray:
    """(n,) the cell containing each point (x, y, z), or -1 outside the mesh. First the cells with the nearest
    centres are tested, then a walk from the nearest one; a point a hair outside a boundary face (picked on a wall)
    goes to that wall's cell. exhaustive: test every cell for the points still not found (slow on large meshes)."""
    g = sol.geom
    pts = np.atleast_2d(np.asarray(points, dtype=float))[:, :3]
    k = min(candidates, g.n_cells)
    _, idx = _tree(sol).query(pts, k=k)
    idx = idx.reshape(len(pts), k)
    out = np.full(len(pts), -1, dtype=np.int64)
    best_v = np.full(len(pts), np.inf)                 # smallest violation / cell size seen, and its cell
    best_c = np.full(len(pts), -1, dtype=np.int64)
    todo = np.arange(len(pts))
    for j in range(k):
        if not len(todo):
            break
        c = idx[todo, j]
        v, _ = cell_violation(g, pts[todo], c)
        rel = v / g.cell_size[c]
        better = rel < best_v[todo]
        best_v[todo[better]], best_c[todo[better]] = rel[better], c[better]
        hit = rel <= INSIDE_TOL
        out[todo[hit]] = c[hit]
        todo = todo[~hit]
    if len(todo):
        found = walk(g, pts[todo], idx[todo, 0])
        out[todo] = found
        todo = todo[found < 0]
    if len(todo):
        near = best_v[todo] <= NEAR_TOL
        out[todo[near]] = best_c[todo[near]]
        todo = todo[~near]
    if len(todo) and exhaustive:
        every = np.arange(g.n_cells)
        for i in todo:
            for start in range(0, g.n_cells, 200_000):
                c = every[start:start + 200_000]
                v, _ = cell_violation(g, np.repeat(pts[i:i + 1], len(c), axis=0), c)
                hit = np.flatnonzero(v <= INSIDE_TOL * g.cell_size[c])
                if len(hit):
                    out[i] = c[hit[0]]
                    break
    return out


def _segment_triangles(p0, d, A, B, C) -> np.ndarray:
    """t in (0, 1) where the segment p0 + t d crosses each triangle A, B, C (n, 3), NaN where it does not
    (Moeller & Trumbore 1997, "Fast, minimum storage ray / triangle intersection")."""
    e1, e2 = B - A, C - A
    h = np.cross(d, e2)
    a = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(a) > 1e-300
    f = 1.0 / np.where(ok, a, 1.0)
    s = p0 - A
    u = f * np.einsum("ij,ij->i", s, h)
    q = np.cross(s, e1)
    v = f * (q @ d)
    t = f * np.einsum("ij,ij->i", e2, q)
    eps = 1e-9
    hit = ok & (u >= -eps) & (v >= -eps) & (u + v <= 1.0 + eps) & (t > 0.0) & (t < 1.0)
    return np.where(hit, t, np.nan)


def _ray_walk(g, p0, d, t0, t1, cell) -> list:
    """Pieces [(t_in, t_out, cell)] of the line x(t) = p0 + t d from t0 to t1 (either direction), starting inside
    `cell` at t0: in each cell the line leaves through the nearest face plane ahead, into the cell behind that face.
    The work is one small step per cell crossed, whatever the size of the mesh."""
    sign = 1.0 if t1 >= t0 else -1.0
    t, c, out = float(t0), int(cell), []
    for _ in range(4 * g.n_cells + 100):
        n = g.slot_normal[c]
        nd = n @ d
        ahead = g.slot_used[c] & (sign * nd > 1e-14 * np.linalg.norm(d))
        if not ahead.any():
            out.append((t, float(t1), c))
            break
        with np.errstate(divide="ignore", invalid="ignore"):
            tt = np.where(ahead, ((g.cell_centres[c] + g.slot_offset[c] - p0) * n).sum(axis=1) / np.where(ahead, nd, 1.0),
                          sign * np.inf)
        k = int(np.argmin(sign * tt))
        t_exit = float(tt[k])
        if sign * (t_exit - t) < 0.0:            # already a hair beyond that plane (warped face): pass through
            t_exit = t
        if sign * (t_exit - t1) >= 0.0:
            out.append((t, float(t1), c))
            break
        out.append((t, t_exit, c))
        other = int(g.slot_other[c, k])
        if other >= g.n_cells:                   # a boundary face: the line leaves the mesh here
            break
        c, t = other, t_exit
    return [(min(a, b), max(a, b), cell) for a, b, cell in out]


def cut_line_3d(sol, start, end) -> LinePieces:
    """Cut the 3D segment start -> end into pieces, one per cell it crosses. The boundary faces it crosses divide it
    into stretches inside and outside the mesh (a line through a body leaves at one wall and comes back at
    another); each stretch inside is walked cell by cell from its middle (_ray_walk)."""
    g, mesh = sol.geom, sol.mesh
    p0, p1 = np.asarray(start, dtype=float)[:3], np.asarray(end, dtype=float)[:3]
    d = p1 - p0
    fn = mesh.face_nodes[g.boundary_faces]
    quad = fn[:, 3] >= 0 if fn.shape[1] > 3 else np.zeros(len(fn), dtype=bool)
    tri = np.vstack([fn[:, :3], fn[quad][:, [0, 2, 3]]]) if quad.any() else fn[:, :3]
    x = mesh.nodes[:, :3]
    t = _segment_triangles(p0, d, x[tri[:, 0]], x[tri[:, 1]], x[tri[:, 2]])
    ts = np.unique(np.concatenate([[0.0, 1.0], t[~np.isnan(t)]]))
    ts = ts[np.concatenate([[True], np.diff(ts) > 1e-12])]
    if ts[-1] < 1.0:
        ts[-1] = 1.0
    mids = 0.5 * (ts[:-1] + ts[1:])
    cells = locate_3d(sol, p0[None, :] + mids[:, None] * d[None, :], exhaustive=True)
    pieces = []
    for a, b, m, c in zip(ts[:-1], ts[1:], mids, cells):
        if c >= 0:
            pieces += _ray_walk(g, p0, d, m, a, c) + _ray_walk(g, p0, d, m, b, c)
    pieces = sorted(p for p in pieces if p[1] - p[0] > 1e-13)
    merged = []
    for a, b, c in pieces:                       # the two half pieces of the middle cell become one
        if merged and merged[-1][2] == c and abs(merged[-1][1] - a) < 1e-13:
            merged[-1] = (merged[-1][0], b, c)
        else:
            merged.append((a, b, c))
    t0 = np.array([p[0] for p in merged], dtype=float)
    t1 = np.array([p[1] for p in merged], dtype=float)
    return LinePieces(p0, p1, t0, t1, np.array([p[2] for p in merged], dtype=np.int64))
