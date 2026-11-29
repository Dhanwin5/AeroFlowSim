# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sketches on a plane in 3D (no Qt): the plane, the mapping (u, v) <-> (x, y, z), and the faces a sketch makes.

A 3D sketch (operations3d.Sketch3D) is drawn with the SAME 2D tools, inference snapping and constraint solver as a
2D sketch: they work in the two plane coordinates (u, v) [m] and are reused unchanged. Only two things are new:

    Plane            origin o, unit axes u and v in the plane, normal n = u x v:
                         x = o + u_coord * u + v_coord * v          (to3d)
                         (u_coord, v_coord) = ((x - o) . u, (x - o) . v)   (to_uv; drops the part along n)
    PlaneBuilder     the kernel a 2D sketch group (operations.SketchGroup.make_curves) builds its curves with: every
                     point (u, v) is put at to3d(u, v) and a full circle gets the plane's normal as its axis, so the
                     curves are exact OpenCASCADE lines, arcs, circles and splines on the plane.

The plane is a principal plane ("xy", "yz", "zx", moved by `offset` along its normal) or a planar FACE of a body
("face": its stable id). A face plane stores the origin and axes it had when the sketch was started; on replay they
are moved onto the face as it is now (the origin is projected onto the face's plane, u is made perpendicular to the
face normal), so a sketch on the top of a box follows the box when the box gets taller.

Closed loops of a sketch become plane faces (inner loops are holes, healing.build_faces, the same rule as in 2D);
Revolve and Extrude turn them into solids (operations3d.py). The faces of those solids are named after the sketch
edge they come from ("<op>:s1.e3" for edge e3 of sketch group s1), so a face name survives editing the sketch as
long as the edge does.
"""

import math
from dataclasses import dataclass, field

import numpy as np

PRINCIPAL = {                           # kind: (u axis, v axis); the normal is u x v
    "xy": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "yz": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "zx": ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
}
PLANE_TITLES = {"xy": "XY plane (z = offset)", "yz": "YZ plane (x = offset)", "zx": "ZX plane (y = offset)"}


def _unit(v, what="a direction"):
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    if not n > 0.0:
        raise ValueError(f"{what} cannot be zero")
    return v / n


@dataclass
class Plane:
    origin: np.ndarray
    u: np.ndarray
    v: np.ndarray

    def __post_init__(self):
        self.origin = np.asarray(self.origin, dtype=float)
        self.u = _unit(self.u, "the plane's u axis")
        v = np.asarray(self.v, dtype=float)
        v = v - (v @ self.u) * self.u                  # (keeps the axes exactly at right angles)
        self.v = _unit(v, "the plane's v axis")

    @property
    def normal(self) -> np.ndarray:
        return np.cross(self.u, self.v)

    def to3d(self, uv) -> np.ndarray:
        """Points (n, 2) or (2,) in plane coordinates [m] -> (n, 3) or (3,) [m]."""
        uv = np.asarray(uv, dtype=float)
        return self.origin + uv[..., :1] * self.u + uv[..., 1:2] * self.v

    def to_uv(self, xyz) -> np.ndarray:
        """Points (n, 3) or (3,) [m] -> plane coordinates (n, 2) or (2,) [m] (the part along the normal dropped)."""
        d = np.asarray(xyz, dtype=float) - self.origin
        return np.stack([d @ self.u, d @ self.v], axis=-1)

    def height(self, xyz) -> np.ndarray:
        """Signed distance of points from the plane along its normal [m]."""
        return (np.asarray(xyz, dtype=float) - self.origin) @ self.normal

    def to_spec(self) -> dict:
        return {"origin": self.origin.tolist(), "u": self.u.tolist(), "v": self.v.tolist()}


def principal_plane(kind, offset=0.0) -> Plane:
    if kind not in PRINCIPAL:
        raise ValueError(f"unknown sketch plane '{kind}'; use one of {', '.join(PRINCIPAL)} or a planar face")
    u, v = (np.asarray(a) for a in PRINCIPAL[kind])
    return Plane(float(offset) * np.cross(u, v), u, v)


def plane_on_face(origin, u, normal, centre) -> Plane:
    """The plane of a planar face (its normal and a point `centre` on it), with the sketch's stored origin and u
    axis moved onto it: the origin projected onto the plane, u made perpendicular to the normal."""
    n = _unit(normal, "the face normal")
    o = np.asarray(origin, dtype=float)
    o = o - ((o - np.asarray(centre, dtype=float)) @ n) * n
    u = np.asarray(u, dtype=float) - (np.asarray(u, dtype=float) @ n) * n
    if np.linalg.norm(u) < 1e-9:                       # the face turned by 90 degrees: any direction in it
        trial = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        u = trial - (trial @ n) * n
    u = _unit(u)
    return Plane(o, u, np.cross(n, u))


def face_plane_spec(face_id, centre, normal, near=None) -> dict:
    """A new face plane spec {"kind": "face", "face", "origin", "u", "v"} for a planar face: the origin at the face
    centre (or `near`, projected), u along the global axis that lies most in the face (x first)."""
    n = _unit(normal, "the face normal")
    axes = np.eye(3)
    best = axes[int(np.argmax([np.linalg.norm(a - (a @ n) * n) for a in axes]))]   # (x first when equal)
    plane = plane_on_face(centre if near is None else near, best, n, centre)
    return {"kind": "face", "face": face_id, **plane.to_spec()}


def plane_from_spec(spec, kernel=None) -> Plane:
    """The Plane of a sketch's plane spec. A face plane needs the 3D kernel (the face as it is now)."""
    kind = spec.get("kind", "xy")
    if kind != "face":
        return principal_plane(kind, spec.get("offset", 0.0))
    if kernel is None:
        return Plane(spec["origin"], spec["u"], spec["v"])
    tag = face_tag(kernel, spec["face"])
    if kernel.face_kind(tag) != "plane":
        raise ValueError(f"the face {spec['face']} the sketch is drawn on is no longer flat; choose another plane")
    model = kernel.gmsh.model
    lo, hi = model.getParametrizationBounds(2, tag)
    mid = [0.5 * (lo[0] + hi[0]), 0.5 * (lo[1] + hi[1])]
    normal = np.asarray(model.getNormal(tag, mid), dtype=float)
    return plane_on_face(spec["origin"], spec["u"], normal, kernel.face_centre(tag))


def face_tag(kernel, face_id) -> int:
    """The OpenCASCADE surface tag of a face by its stable id (ValueError when it no longer exists)."""
    tags = [t for t, m in kernel.face_meta.items() if m.id == face_id and t in kernel.face_tags()]
    if not tags:
        raise ValueError(f"the face {face_id} the sketch is drawn on no longer exists (an earlier step changed it); "
                         "edit the sketch and choose another plane")
    return tags[0]


def plane_text(spec) -> str:
    kind = spec.get("kind", "xy")
    if kind == "face":
        return f"on face {spec.get('face', '?')}"
    off = float(spec.get("offset", 0.0))
    return f"on the {kind.upper()} plane" + (f" moved {off * 1e3:.4g} mm" if off else "")


# =============================================================================================
# Building the curves of a sketch on its plane
# =============================================================================================

class _PlaneOcc:
    """The OCC interface with a full circle put on the plane (everything else works with 3D points as it is)."""

    def __init__(self, occ, plane):
        self._occ, self._plane = occ, plane

    def __getattr__(self, name):
        return getattr(self._occ, name)

    def addCircle(self, x, y, z, r, *args, **kwargs):                       # noqa: N802 (gmsh's name)
        c = self._plane.to3d((x, y))
        return self._occ.addCircle(float(c[0]), float(c[1]), float(c[2]), r, zAxis=self._plane.normal.tolist(),
                                   xAxis=self._plane.u.tolist())


class PlaneBuilder:
    """The kernel a 2D sketch group builds its curves with (operations.SketchGroup.make_curves) to put them on a
    plane in the 3D model. It has the few methods make_curves and healing.build_faces use."""

    def __init__(self, kernel, plane):
        self.kernel, self.plane = kernel, plane
        self.gmsh = kernel.gmsh
        self.occ = _PlaneOcc(kernel.occ, plane)
        self.edge_ids = {}            # {curve tag: sketch edge id "s1:e3"}
        self.face_roles = {}          # {surface tag: (face id, role)} made by healing.build_faces
        self.construction, self.dimensions, self.sketch_status = [], [], {}
        self.size = 1.0

    def point(self, x, y):
        p = self.plane.to3d((x, y))
        return self.kernel.occ.addPoint(float(p[0]), float(p[1]), float(p[2]))

    def name_edge(self, tag, edge_id):
        self.edge_ids[tag] = edge_id

    def sync(self):
        self.kernel.sync()

    def message(self, text, level="warning"):
        self.kernel.message(text, level)

    def model_size(self) -> float:
        return self.size

    def sample(self, curve, n) -> np.ndarray:
        """n points (n, 2) along a curve, in plane coordinates [m]."""
        model = self.gmsh.model
        lo, hi = model.getParametrizationBounds(1, curve)
        t = np.linspace(lo[0], hi[0], n)
        xyz = np.asarray(model.getValue(1, curve, t), dtype=float).reshape(-1, 3)
        return self.plane.to_uv(xyz)

    def name_face(self, surface, face_id, role):
        self.face_roles[surface] = (face_id, role)


@dataclass
class SketchRecord:
    """A replayed 3D sketch: its plane and its sketch groups with the constraints solved."""
    op_id: str
    plane: Plane
    groups: list = field(default_factory=list)       # [(group id, points (n, 2) [m], entities)]
    status: dict = field(default_factory=dict)       # {group id: constraint status text}

    def polylines(self, n=65) -> list:
        """[(edge id, (m, 3) points [m], construction?)] of every entity, for drawing it in the 3D view."""
        from aeroflowsim.geometry_model.operations import entity_points
        out = []
        for gid, pts, entities in self.groups:
            for k, ent in enumerate(entities, start=1):
                out.append((f"{gid}:e{k}", self.plane.to3d(entity_points(pts, ent, n)), bool(ent.get("construction"))))
        return out

    def size(self) -> float:
        pts = [p for _, p, _ in self.groups if len(p)]
        return max(float(np.ptp(np.vstack(pts), axis=0).max()), 1e-6) if pts else 1.0

    def entity(self, edge_id):
        """(points (n, 2), entity) of a sketch edge "s1:e3" (ValueError when there is none)."""
        gid, _, k = edge_id.partition(":e")
        for g, pts, entities in self.groups:
            if g == gid and k.isdigit() and 1 <= int(k) <= len(entities):
                return pts, entities[int(k) - 1]
        raise ValueError(f"the sketch {self.op_id} has no edge {edge_id}")


def solve_groups(op_id, plane, groups) -> SketchRecord:
    """Solve the constraints of every sketch group (dicts as saved in Sketch3D) -> SketchRecord."""
    from aeroflowsim.geometry_model.constraints import solve
    record = SketchRecord(op_id, plane)
    for g in groups:
        if g.get("suppressed"):                        # a shape switched off in the sketch's History
            continue
        pts = np.asarray(g.get("points", []), dtype=float).reshape(-1, 2)
        entities, constraints = g.get("entities", []), g.get("constraints", [])
        if constraints:
            result = solve(pts, entities, constraints)
            if result.conflicting:
                names = ", ".join(f"{constraints[i]['type']} ({i + 1})" for i in result.conflicting)
                raise ValueError(f"sketch {op_id}, {g['id']}: the constraints cannot all be met: {names} conflict "
                                 "with the others; change or remove one")
            pts, entities = result.points, result.entities
            record.status[g["id"]] = result.status
        record.groups.append((g["id"], np.asarray(pts, dtype=float), entities))
    return record


def profile_faces(kernel, record, op_id):
    """Build the closed loops of a sketch as plane faces on its plane (in the kernel's model).

    Returns (surface tags, {curve tag: edge id}, {edge id: (m, 2) samples in plane coordinates}). The loops are
    found among ALL the sketch's curves (a circle drawn inside a rectangle is a hole, as in 2D). Construction lines
    make no face. ValueError when the sketch has no closed loop."""
    from aeroflowsim.geometry_model import healing
    from aeroflowsim.geometry_model.operations import SketchGroup
    builder = PlaneBuilder(kernel, record.plane)
    builder.size = record.size()
    curves = []
    for gid, pts, entities in record.groups:
        group = SketchGroup(id=gid, points=pts.tolist(), entities=entities, constraints=[])
        curves += group.make_curves(builder)
    if not curves:
        raise ValueError(f"the sketch {record.op_id} has no curves to make a face from")
    samples = {builder.edge_ids[c]: builder.sample(c, 33) for c in curves if c in builder.edge_ids}
    errors_before = sum(1 for level, _ in kernel.messages if level == "error")
    faces = healing.build_faces(builder, curves, op_id, "solid", report_open=False)
    if sum(1 for level, _ in kernel.messages if level == "error") > errors_before:
        raise ValueError(f"the curves of sketch {record.op_id} cross or branch (see the message above)")
    if not faces:
        raise ValueError(f"the sketch {record.op_id} has no closed outline: close it (click its first point again) "
                         "to make a face to revolve or extrude")
    return faces, dict(builder.edge_ids), samples


def nearest_edge(samples, points_uv) -> str:
    """The sketch edge (by id) nearest to most of the points (k, 2) [m] (a vote, as for the typed profiles)."""
    names = list(samples)
    votes = []
    for p in np.atleast_2d(points_uv):
        best, best_d = None, math.inf
        for name in names:
            s = samples[name]
            a, b = s[:-1], s[1:]
            ab = b - a
            t = np.clip(((p - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-300), 0.0, 1.0)
            d = float(np.min(np.linalg.norm(a + t[:, None] * ab - p, axis=1))) if len(a) else math.inf
            if d < best_d:
                best, best_d = name, d
        votes.append(best)
    return max(set(votes), key=votes.count)


def face_label(edge_id) -> str:
    """The face label of a solid face made from a sketch edge: "s1:e3" -> "s1.e3"."""
    return edge_id.replace(":", ".")
