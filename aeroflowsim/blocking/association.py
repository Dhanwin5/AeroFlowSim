# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Association: which surface of the real geometry each block side follows, and the projection onto it.

The blocks are straight-sided boxes; the mesh must follow the real shape. So a block SIDE is tied to a surface
(Blocking.side_assoc), and everything else follows from the sides - this is what makes the association nearly
automatic (in ICEM every edge and vertex is tied by hand):

    a side        nodes are projected onto its surface.
    an edge       lies on every surface its sides are tied to: one surface -> projected onto it; two surfaces ->
                  on their intersection curve; an edge tied to a curve by hand (edge_assoc) uses that curve.
    a vertex      the same, with up to three surfaces (a corner), or a point / curve given by hand.
    nothing tied  the edge stays straight, the side is filled between its edges.

Projection onto SEVERAL surfaces at once (an intersection curve or a corner) is done by projecting onto each in turn
until the point stops moving ("alternating projections", von Neumann): it needs nothing but the closest-point
function of each surface, so it works the same for formulas and for CAD faces, and no intersection curve has to be
computed or named.

associate_automatically() ties every outer side of the blocking to the nearest surface: the surface its CORNERS are
closest to (the corners are what the user places; the flat middle of a block face can be far from a curved surface),
with a few probe points inside the side to decide between equal candidates, and only if that distance is small
compared with the side itself. The result is a list the GUI shows in colour (tied / free) and the user can
change side by side; report() says for every free outer side what will happen to it.
"""

import numpy as np

from aeroflowsim.blocking.model import edge_key, multilinear, side_key

ITERATIONS = 200             # at most this many rounds of alternating projections [-]
CONVERGED = 1e-15            # ... stopped when a round moves the point by less than this x its distance scale [-]
AUTO_TOLERANCE = 0.75        # a side is tied to a surface nearer than this x the side's diagonal [-]
PROBES = ((0.5, 0.5), (0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75))    # probe points of a side (u, v)


def project(geometry, surfaces, points) -> np.ndarray:
    """Points (n, 3) moved onto the surface(s): one id -> closest points; several -> onto their intersection."""
    points = np.atleast_2d(np.asarray(points, dtype=float)).copy()
    surfaces = [s for s in surfaces if s is not None]
    if not surfaces or not len(points):
        return points
    if len(surfaces) == 1:
        return np.asarray(geometry.project(surfaces[0], points), dtype=float)
    scale = max(float(np.abs(points).max()), 1e-300)
    for _ in range(ITERATIONS):
        before = points
        for s in surfaces:
            points = np.asarray(geometry.project(s, points), dtype=float)
        if np.abs(points - before).max() < CONVERGED * scale:
            break
    return points


def targets(blocking) -> tuple:
    """({edge key: [surface ids]}, {vertex id: [surface ids]}): the surfaces every edge and vertex must lie on,
    from the sides tied to surfaces (see the module docstring). Order: sorted ids, each once."""
    edges, vertices = {}, {}
    for key, assoc in blocking.side_assoc.items():
        surface = assoc.get("surface")
        if surface is None:
            continue
        ids = sorted(set(key))
        for v in ids:
            vertices.setdefault(v, set()).add(surface)
        if blocking.dim == 3:
            ring = list(blocking.side_vertices(key))
            for a, b in zip(ring, ring[1:] + ring[:1]):
                if a != b:
                    edges.setdefault(edge_key(a, b), set()).add(surface)
        elif len(ids) == 2:
            edges.setdefault(edge_key(*ids), set()).add(surface)
    return ({k: sorted(v, key=str) for k, v in edges.items()}, {k: sorted(v, key=str) for k, v in vertices.items()})


def side_probes(blocking, key) -> np.ndarray:
    """A few points (k, 3) on the flat side between its vertices."""
    ids = blocking.side_vertices(key)
    corners = [blocking.vertices[v] for v in ids]
    if blocking.dim == 2:
        return np.array([(1.0 - u) * corners[0] + u * corners[1] for u in (0.5, 0.2, 0.8)])
    # side frame order (u0 v0), (u1 v0), (u1 v1), (u0 v1) = the corner order of a 2D block
    return np.array([multilinear(corners, uv) for uv in PROBES])


def side_size(blocking, key) -> float:
    """The diagonal of a side [m]."""
    points = np.array([blocking.vertices[v] for v in set(key)])
    return float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))


def associate_automatically(blocking, geometry, tolerance=AUTO_TOLERANCE, replace=False) -> list:
    """Tie every outer side to the nearest surface of the geometry (see the module docstring).

    replace=False keeps the sides that are already tied. Returns one row per outer side:
    {"side": key, "surface": id or None, "distance": largest probe distance [m], "size": side diagonal [m]}.
    """
    surfaces = geometry.surfaces()
    rows = []
    for key in sorted(blocking.boundary_sides()):
        current = blocking.side_assoc.get(key)
        if current and current.get("surface") is not None and not replace:
            rows.append({"side": key, "surface": current["surface"], "distance": None, "size": side_size(blocking, key)})
            continue
        probes = side_probes(blocking, key)
        corners = np.array([blocking.vertices[v] for v in sorted(set(key))])
        size = side_size(blocking, key)
        best, best_distance, best_score = None, np.inf, (np.inf, np.inf)
        for surface in sorted(surfaces, key=str):
            far = lambda pts: float(np.linalg.norm(np.asarray(geometry.project(surface, pts)) - pts, axis=1).max())  # noqa: E731
            score = (round(far(corners) / max(size, 1e-300), 9), far(probes))
            if score < best_score:
                best, best_distance, best_score = surface, score[0] * size, score
        if best is not None and best_distance <= tolerance * size:
            name, kind = surfaces[best]
            blocking.side_assoc[key] = {"surface": best, "patch": name, "type": kind}
            rows.append({"side": key, "surface": best, "distance": best_distance, "size": size})
        else:
            rows.append({"side": key, "surface": None, "distance": best_distance if best is not None else None,
                         "size": size})
    return rows


def report(blocking) -> list:
    """[(level, text)] about the association: every outer side that is not tied to a surface or has no boundary
    name, and what the mesher will do with it."""
    messages = []
    free, unnamed = [], []
    for key in sorted(blocking.boundary_sides()):
        assoc = blocking.side_assoc.get(key)
        if assoc is None or not assoc.get("patch"):
            unnamed.append(key)
        elif assoc.get("surface") is None:
            free.append((key, assoc["patch"]))
    if unnamed:
        messages.append(("warning", f"{len(unnamed)} outer block face(s) are tied to no surface and have no boundary "
                                    "name. If the blocks end inside the fluid, these faces are the INTERFACE: the "
                                    "rest of the fluid is filled with tetrahedra joined to them through pyramids (a "
                                    "mixed mesh). Otherwise they stay flat between their corners and become the "
                                    "boundary 'unnamed' (a wall): tie them to a surface or give them a name. First "
                                    "one: "
                                    + ", ".join(sorted(set(unnamed[0]))) + "."))
    if free:
        names = sorted({name for _, name in free})
        messages.append(("info", f"{len(free)} outer block face(s) of {', '.join(names)} follow no surface: they stay "
                                 "flat between their corners (right for a flat boundary)."))
    return messages


def boundary_distance(mesh, geometry, patch_surfaces) -> float:
    """Largest distance [m] of the boundary nodes of a mesh from the surfaces they belong to;
    patch_surfaces = {patch name: surface id}. Used by the tests ("the mesh lies on the geometry")."""
    worst = 0.0
    for patch in mesh.patches:
        surface = patch_surfaces.get(patch.name)
        if surface is None:
            continue
        ids = np.unique(mesh.face_nodes[patch.faces])
        points = mesh.nodes[ids[ids >= 0]]
        worst = max(worst, float(np.linalg.norm(np.asarray(geometry.project(surface, points)) - points, axis=1).max()))
    return worst


__all__ = ["project", "targets", "associate_automatically", "report", "boundary_distance", "side_key"]
