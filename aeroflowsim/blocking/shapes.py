# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Analytic surfaces and curves a blocking can be tied to, and the Geometry that holds them.

A Geometry is all the mesher needs to know about the real shape:
    surfaces()                 {id: (boundary name, boundary type)} of everything a block side can be tied to
    project(id, points)        the closest points on that surface (or curve), for points (n, 3) [m]
    curve(id)                  a curve with parameters, or None: evaluate(s), locate(point), length
The CAD geometry of the 3D workspace offers the same three methods (kernel3d.CadGeometry), so the mesher does not
know or care whether a sphere is the formula below or an OpenCASCADE face.

In 2D the "surfaces" are curves in the x-y plane (z = 0): Polyline, Arc, and Plane used as a straight line.
Curves with parameters (Polyline, Arc) run from s = 0 to s = 1 in proportion to their arc length, so "a node at the
fraction s" is an exact statement and node positions along them do not depend on any projection.
"""

import numpy as np


def _unit(v):
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


class Plane:
    """The plane through `point` with normal `normal` (in 2D: the straight line through point, normal in-plane)."""

    def __init__(self, point, normal):
        self.point, self.normal = np.asarray(point, dtype=float), _unit(normal)

    def project(self, points):
        points = np.asarray(points, dtype=float)
        return points - ((points - self.point) @ self.normal)[:, None] * self.normal


class BoxSurface:
    """The six faces of the box from corner lo to corner hi [m]: the closest point on its surface (a point outside is
    clamped onto the box; a point inside moves to the nearest face)."""

    def __init__(self, lo, hi):
        self.lo, self.hi = np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)

    def project(self, points):
        q = np.clip(np.asarray(points, dtype=float), self.lo, self.hi)
        gaps = np.concatenate([q - self.lo, self.hi - q], axis=1)          # distance to each face (inside)
        inside = np.all(gaps > 0.0, axis=1)
        if np.any(inside):
            k = np.argmin(gaps[inside], axis=1)
            rows = q[inside]
            axis = k % 3
            rows[np.arange(len(rows)), axis] = np.where(k < 3, self.lo[axis], self.hi[axis])
            q[inside] = rows
        return q


class Sphere:
    def __init__(self, centre, radius):
        self.centre, self.radius = np.asarray(centre, dtype=float), float(radius)

    def project(self, points):
        d = np.asarray(points, dtype=float) - self.centre
        r = np.linalg.norm(d, axis=1, keepdims=True)
        d = np.where(r > 0.0, d / np.where(r > 0.0, r, 1.0), np.array([1.0, 0.0, 0.0]))
        return self.centre + self.radius * d


class Cylinder:
    """The infinite cylinder of radius `radius` about the line through `point` along `axis`."""

    def __init__(self, point, axis, radius):
        self.point, self.axis, self.radius = np.asarray(point, dtype=float), _unit(axis), float(radius)

    def project(self, points):
        rel = np.asarray(points, dtype=float) - self.point
        along = (rel @ self.axis)[:, None] * self.axis
        radial = rel - along
        r = np.linalg.norm(radial, axis=1, keepdims=True)
        return self.point + along + self.radius * radial / np.where(r > 0.0, r, 1.0)


class Cone:
    """The cone with its tip at `apex`, opening along `axis` with the half angle `half_angle` [deg]."""

    def __init__(self, apex, axis, half_angle):
        self.apex, self.axis = np.asarray(apex, dtype=float), _unit(axis)
        a = np.radians(float(half_angle))
        self.cos, self.sin = np.cos(a), np.sin(a)

    def project(self, points):
        rel = np.asarray(points, dtype=float) - self.apex
        x = rel @ self.axis
        radial = rel - x[:, None] * self.axis
        r = np.linalg.norm(radial, axis=1)
        e_r = radial / np.where(r > 0.0, r, 1.0)[:, None]
        along = np.maximum(x * self.cos + r * self.sin, 0.0)        # distance from the tip along the cone's generator
        return self.apex + (along * self.cos)[:, None] * self.axis + (along * self.sin)[:, None] * e_r


class Polyline:
    """A chain of straight segments through `points` (n, 2 or 3) [m]; s = arc length / total length."""

    def __init__(self, points):
        p = np.asarray(points, dtype=float)
        self.points = np.column_stack([p, np.zeros(len(p))]) if p.shape[1] == 2 else p.copy()
        seg = np.linalg.norm(np.diff(self.points, axis=0), axis=1)
        self.arc = np.r_[0.0, np.cumsum(seg)]
        self.length = float(self.arc[-1])

    def evaluate(self, s):
        """Points at the arc-length fractions s (the same arithmetic as structured_mesh._resample)."""
        at = np.asarray(s, dtype=float) * self.arc[-1]
        return np.column_stack([np.interp(at, self.arc, self.points[:, k]) for k in range(3)])

    def _closest(self, points):
        points = np.asarray(points, dtype=float)
        a, b = self.points[:-1], self.points[1:]
        ab = b - a
        denom = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-300)
        best = np.full(len(points), np.inf)
        out, s_out = np.zeros_like(points), np.zeros(len(points))
        for start in range(0, len(points), 2000):                  # in pieces, to keep the memory small
            p = points[start:start + 2000]
            w = np.clip(np.einsum("pij,ij->pi", p[:, None, :] - a[None], ab) / denom, 0.0, 1.0)
            foot = a[None] + w[..., None] * ab[None]
            dist = np.linalg.norm(foot - p[:, None, :], axis=2)
            k = np.argmin(dist, axis=1)
            rows = np.arange(len(p))
            out[start:start + 2000] = foot[rows, k]
            s_out[start:start + 2000] = (self.arc[k] + w[rows, k] * (self.arc[k + 1] - self.arc[k])) / self.arc[-1]
            best[start:start + 2000] = dist[rows, k]
        return out, s_out

    def project(self, points):
        return self._closest(points)[0]

    def locate(self, point) -> float:
        """The parameter s of the closest point of the curve."""
        return float(self._closest(np.atleast_2d(point))[1][0])


class Arc:
    """A circular arc in the x-y plane: centre, radius, from the angle a0 to a1 [rad]; s runs linearly in the angle."""

    def __init__(self, centre, radius, a0, a1):
        c = np.asarray(centre, dtype=float)
        self.centre = np.r_[c, 0.0] if len(c) == 2 else c
        self.radius, self.a0, self.a1 = float(radius), float(a0), float(a1)
        self.length = abs(self.a1 - self.a0) * self.radius

    def evaluate(self, s):
        a = self.a0 + (self.a1 - self.a0) * np.asarray(s, dtype=float)
        return np.column_stack([self.centre[0] + self.radius * np.cos(a), self.centre[1] + self.radius * np.sin(a),
                                np.full(len(a), self.centre[2])])

    def locate(self, point) -> float:
        d = np.asarray(point, dtype=float)[:2] - self.centre[:2]
        angle = np.arctan2(d[1], d[0])
        span = self.a1 - self.a0
        turns = np.round((self.a0 + 0.5 * span - angle) / (2.0 * np.pi))     # the copy of the angle nearest the arc
        return float(np.clip((angle + 2.0 * np.pi * turns - self.a0) / span, 0.0, 1.0))

    def project(self, points):
        points = np.asarray(points, dtype=float)
        return self.evaluate(np.array([self.locate(p) for p in points]))


class Extruded:
    """A curve of the x-y plane (Polyline or Arc) swept along z: the surface of a wing section, a duct wall ..."""

    def __init__(self, curve):
        self.curve = curve

    def project(self, points):
        points = np.asarray(points, dtype=float)
        flat = self.curve.project(np.column_stack([points[:, :2], np.zeros(len(points))]))
        return np.column_stack([flat[:, :2], points[:, 2]])


class Revolved:
    """The surface made by turning a profile r(x) (points (n, 2): x, r [m]) about the x axis: a nozzle or duct wall.
    The closest point keeps the angle round the axis and is the closest point of the profile in that meridian plane
    (exact for a surface of revolution)."""

    def __init__(self, profile):
        self.profile = Polyline(np.asarray(profile, dtype=float)[:, :2])

    def project(self, points):
        p = np.atleast_2d(np.asarray(points, dtype=float))
        rho = np.hypot(p[:, 1], p[:, 2])
        foot = self.profile.project(np.column_stack([p[:, 0], rho, np.zeros(len(p))]))
        safe = np.where(rho > 0.0, rho, 1.0)
        cy, cz = np.where(rho > 0.0, p[:, 1] / safe, 1.0), np.where(rho > 0.0, p[:, 2] / safe, 0.0)
        return np.column_stack([foot[:, 0], foot[:, 1] * cy, foot[:, 1] * cz])


class Geometry:
    """Named analytic shapes: {id: shape}, with the boundary name and type each one gives to the sides tied to it."""

    def __init__(self):
        self.shapes = {}
        self.names = {}

    def add(self, shape_id, shape, patch=None, patch_type="wall", is_surface=True):
        """is_surface=False: a curve used only for edges (not offered to the automatic association of sides)."""
        self.shapes[shape_id] = shape
        if is_surface:
            self.names[shape_id] = (patch or shape_id, patch_type)
        return shape_id

    def surfaces(self) -> dict:
        return dict(self.names)

    def project(self, shape_id, points):
        return self.shapes[shape_id].project(np.atleast_2d(np.asarray(points, dtype=float)))

    def curve(self, shape_id):
        shape = self.shapes.get(shape_id)
        return shape if hasattr(shape, "evaluate") else None


# =============================================================================================
# Helper surfaces of a blocking (not part of the CAD) and a geometry that layers them over the CAD
# =============================================================================================
HELPER_SHAPES = ("sphere", "cylinder", "plane")


def from_spec(spec):
    """The shape of a helper spec: {"shape": "sphere", "centre": [..], "radius": r} [m],
    {"shape": "cylinder", "point": [..], "axis": [..], "radius": r} or {"shape": "plane", "point": [..], "normal": [..]}."""
    kind = spec.get("shape")
    if kind == "sphere":
        if not float(spec["radius"]) > 0.0:
            raise ValueError("a helper sphere needs a radius > 0")
        return Sphere(spec["centre"], spec["radius"])
    if kind == "cylinder":
        return Cylinder(spec["point"], spec["axis"], spec["radius"])
    if kind == "plane":
        return Plane(spec["point"], spec["normal"])
    raise ValueError(f"unknown helper surface '{kind}'; use one of {', '.join(HELPER_SHAPES)}")


class Layered:
    """The blocking's helper surfaces on top of a geometry (CAD or analytic; None = helpers only). Helpers are not
    offered to the automatic association (they are not boundaries); everything else is passed to the geometry."""

    def __init__(self, base, helpers):
        self.base = base
        self.helpers = {k: from_spec(v) for k, v in helpers.items()}

    def surfaces(self) -> dict:
        return self.base.surfaces() if self.base is not None else {}

    def project(self, shape_id, points):
        if shape_id in self.helpers:
            return self.helpers[shape_id].project(np.atleast_2d(np.asarray(points, dtype=float)))
        if self.base is None:
            raise ValueError(f"surface '{shape_id}' is not available here")
        return self.base.project(shape_id, points)

    def curve(self, shape_id):
        if shape_id in self.helpers:
            shape = self.helpers[shape_id]
            return shape if hasattr(shape, "evaluate") else None
        return self.base.curve(shape_id) if self.base is not None else None
