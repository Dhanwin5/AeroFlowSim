# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Streamlines of a 3D result, integrated on the face-based mesh (no Qt, no VTK; 3D Results workspace stage).

A streamline is the path x(s) that is everywhere along the velocity:   dx/ds = V(x).

Velocity at a point: the cell that contains the point, and the solver's own linear reconstruction inside it,
    V(x) = V_c + grad(V)_c . (x - x_c)
(least-squares gradients, post.Solution.gradients). A velocity field that is linear in space - uniform flow, a
solid-body rotation V = omega x r - is therefore reproduced exactly, and only the time integration makes an error.

Integration: classical 4th-order Runge-Kutta. Each step is `step` cell sizes long (default half a cell: dt = step h
/ |V|), so a line takes about two steps per cell whatever the cell size. For the rotation the radius changes by
(omega dt)^6 / 144 per step: with half-cell steps on a circle 20 cells round, 1e-9 of the radius per turn.

Which cell: after every (sub)step the point is followed from its old cell through the faces it has crossed
(sampling.walk: the face it lies farthest beyond, then the next, ...). This is exact on any mix of tetrahedra, prisms,
pyramids and hexahedra, also in thin prism layers, and costs a few face tests per step. A line ends where it leaves
through a boundary face (inlet, outlet, far field or a wall), where the speed is zero, or after max_steps.

All lines are advanced together (one NumPy operation per sub-step for every line still running), so a few hundred
streamlines of a few thousand steps take about a second.
"""

from dataclasses import dataclass

import numpy as np

from aeroflowsim.post.sampling import locate_3d, walk


@dataclass
class Streamline:
    points: np.ndarray       # (n, 3) [m], in the direction of the flow
    cells: np.ndarray        # (n,) the cell of every point
    seed: int                # index of the seed point in points


def _velocity(sol):
    """(V (C, 3), G (C, 3, 3)) cell velocities and their gradients: G[c, i, j] = d V_i / d x_j."""
    W = sol.W
    V = np.ascontiguousarray(W[1:4].T)
    G = np.ascontiguousarray(sol.gradients[1:4].transpose(2, 0, 1))
    return V, G


def trace(sol, seeds, direction="both", max_steps=2000, step=0.5, velocity=None) -> list:
    """Streamlines from seed points (k, 3) [m] of a 3D Solution: a list of Streamline (seeds outside the mesh give
    none). direction: "forward" (downstream), "backward" (upstream) or "both". velocity: (V (C, 3), G (C, 3, 3)) to
    trace another vector field than the solution's velocity (used by the tests: fields with a known answer)."""
    if sol.mesh.dim != 3:
        raise ValueError("post.streamlines.trace is for 3D results (2D streamlines are drawn by the view).")
    g = sol.geom
    V, G = _velocity(sol) if velocity is None else velocity
    seeds = np.atleast_2d(np.asarray(seeds, dtype=float))[:, :3]
    start = locate_3d(sol, seeds)
    inside = np.flatnonzero(start >= 0)
    if not len(inside):
        return []
    x0, c0 = seeds[inside], start[inside]
    centres, size = g.cell_centres, g.cell_size
    v_ref = float(np.linalg.norm(V, axis=1).max()) or 1.0

    def at(x, c):
        return V[c] + np.einsum("nij,nj->ni", G[c], x - centres[c])

    def run(sign):
        """Advance every line in one direction: (points (n, steps + 1, 3), cells, number of points of each line)."""
        n = len(x0)
        pts = np.empty((n, max_steps + 1, 3))
        cls = np.empty((n, max_steps + 1), dtype=np.int64)
        pts[:, 0], cls[:, 0] = x0, c0
        count = np.ones(n, dtype=np.int64)
        alive = np.arange(n)
        x, c = x0.copy(), c0.copy()
        for k in range(1, max_steps + 1):
            if not len(alive):
                break
            xa, ca = x[alive], c[alive]
            k1 = at(xa, ca)
            speed = np.linalg.norm(k1, axis=1)
            moving = speed > 1e-9 * v_ref
            dt = sign * step * size[ca] / np.where(moving, speed, 1.0)

            def stage(kv, frac):
                xs = xa + (frac * dt)[:, None] * kv
                cs = walk(g, xs, ca)
                cs = np.where(cs >= 0, cs, ca)           # a sub-step just outside: extend the last cell's field
                return at(xs, cs)
            k2 = stage(k1, 0.5)
            k3 = stage(k2, 0.5)
            k4 = stage(k3, 1.0)
            xn = xa + (dt / 6.0)[:, None] * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            cn = walk(g, xn, ca)
            ok = moving & (cn >= 0)
            go = alive[ok]
            x[go], c[go] = xn[ok], cn[ok]
            pts[go, k], cls[go, k] = xn[ok], cn[ok]
            count[go] = k + 1
            out = np.flatnonzero(moving & (cn < 0))      # these leave the mesh in this step: end ON the boundary
            if len(out):
                lo, hi = np.zeros(len(out)), np.ones(len(out))
                chord = xn[out] - xa[out]
                last = ca[out].copy()
                for _ in range(8):                       # halve the step until the last point inside is found
                    mid = 0.5 * (lo + hi)
                    cm = walk(g, xa[out] + mid[:, None] * chord, ca[out])
                    inside_mid = cm >= 0
                    lo, hi = np.where(inside_mid, mid, lo), np.where(inside_mid, hi, mid)
                    last = np.where(inside_mid, cm, last)
                end = alive[out]
                pts[end, k], cls[end, k] = xa[out] + lo[:, None] * chord, last
                count[end] = k + 1
            alive = go
        return pts, cls, count

    parts = {}
    if direction in ("both", "forward"):
        parts["forward"] = run(1.0)
    if direction in ("both", "backward"):
        parts["backward"] = run(-1.0)
    lines = []
    for i in range(len(x0)):
        P, C, seed = [x0[i:i + 1]], [c0[i:i + 1]], 0
        if "backward" in parts:
            pts, cls, count = parts["backward"]
            P.insert(0, pts[i, 1:count[i]][::-1])
            C.insert(0, cls[i, 1:count[i]][::-1])
            seed = int(count[i]) - 1
        if "forward" in parts:
            pts, cls, count = parts["forward"]
            P.append(pts[i, 1:count[i]])
            C.append(cls[i, 1:count[i]])
        lines.append(Streamline(np.vstack(P), np.concatenate(C), seed))
    return lines


def line_values(sol, name, line) -> np.ndarray:
    """(n,) a field along a streamline (the cells' linear reconstruction at its points), e.g. to colour it."""
    from aeroflowsim.post.sampling import values_at
    return values_at(sol, name, line.points, line.cells)
