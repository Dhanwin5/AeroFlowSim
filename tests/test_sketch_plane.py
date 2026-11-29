# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sketches on a plane in 3D and the solids made from them (3D geometry sketching stage).

Every volume is checked against a formula: Pappus' theorem for revolutions (V = 2 pi * centroid distance * area x
angle / 360), the prism and the prismatoid (V = h/6 (A1 + 4 Am + A2)) for extrusions with and without a draft, the
walls of a box for a shell."""

import math

import numpy as np
import pytest

from aeroflowsim.geometry_model import sketch_plane as sp
from aeroflowsim.geometry_model.document import GeometryDocument, replay
from aeroflowsim.geometry_model.operations3d import (Box, ExtrudeSketch, NameFaces, Pattern3D, RevolveSketch, Shell3D,
                                                     Sketch3D)


def rect(gid, x0, y0, x1, y1, constraints=()):
    return {"id": gid, "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            "entities": [{"type": "line", "p": [0, 1]}, {"type": "line", "p": [1, 2]},
                         {"type": "line", "p": [2, 3]}, {"type": "line", "p": [3, 0]}],
            "constraints": list(constraints)}


def circle(gid, cx, cy, r):
    return {"id": gid, "points": [[cx, cy]], "entities": [{"type": "circle", "c": 0, "r": r}], "constraints": []}


def doc(*ops):
    d = GeometryDocument(dimension=3)
    for op in ops:
        d.add(op)
    return d


def only_volume(built):
    assert not [t for level, t in built.messages if level == "error"], built.messages
    return sum(b.volume for b in built.bodies.values())


@pytest.mark.parametrize("kind", ["xy", "yz", "zx"])
def test_plane_mapping_round_trip_and_right_handed(kind):
    plane = sp.principal_plane(kind, 0.25)
    uv = np.array([[0.1, -0.2], [3.0, 4.0]])
    xyz = plane.to3d(uv)
    assert np.allclose(plane.to_uv(xyz), uv, atol=1e-15)
    assert np.allclose(plane.height(xyz), 0.0)                          # on the plane
    assert np.allclose(xyz @ plane.normal, 0.25)                        # which is moved by the offset
    assert np.allclose(np.cross(plane.u, plane.v), plane.normal)
    assert np.isclose(np.linalg.norm(plane.normal), 1.0)


def test_face_plane_follows_the_face():
    plane = sp.plane_on_face([0.3, 0.2, 9.0], [1.0, 0.0, 0.5], [0.0, 0.0, 1.0], [0.0, 0.0, 0.5])
    assert np.allclose(plane.origin, [0.3, 0.2, 0.5])                  # moved onto the face
    assert np.allclose(plane.u, [1.0, 0.0, 0.0]) and np.allclose(plane.normal, [0.0, 0.0, 1.0])


def test_full_revolution_obeys_pappus():
    a, b, r0, r1 = 0.0, 0.1, 0.01, 0.03
    built = replay(doc(Sketch3D(plane={"kind": "xy"}, groups=[rect("s1", a, r0, b, r1)]),
                       RevolveSketch(sketch="op1", axis="x", angle=360.0)))
    area, centroid = (b - a) * (r1 - r0), 0.5 * (r0 + r1)
    assert only_volume(built) == pytest.approx(2 * math.pi * centroid * area, rel=1e-12)
    assert sorted(built.faces) == ["op2:s1.e1", "op2:s1.e2", "op2:s1.e3", "op2:s1.e4"]
    assert built.faces["op2:s1.e3"].area == pytest.approx(2 * math.pi * r1 * (b - a), rel=1e-12)   # outer wall


def test_partial_revolution_has_start_and_end_faces_and_a_line_axis():
    # the axis is a construction line of the sketch, at y = -0.01 (so the rectangle is 0.02 ... 0.04 from it)
    group = rect("s1", 0.0, 0.01, 0.1, 0.03)
    axis = {"id": "s2", "points": [[0.0, -0.01], [0.2, -0.01]],
            "entities": [{"type": "line", "p": [0, 1], "construction": True}], "constraints": []}
    built = replay(doc(Sketch3D(plane={"kind": "xy"}, groups=[group, axis]),
                       RevolveSketch(sketch="op1", axis="s2:e1", angle=90.0)))
    assert only_volume(built) == pytest.approx(0.25 * 2 * math.pi * 0.03 * 0.1 * 0.02, rel=1e-12)
    assert {"op2:start", "op2:end"} <= set(built.faces)
    assert built.names["op2:start"].type == "symmetry"


def test_revolve_refuses_a_sketch_across_the_axis():
    built = replay(doc(Sketch3D(groups=[rect("s1", 0.0, -0.01, 0.1, 0.03)]), RevolveSketch(sketch="op1")))
    assert built.failed_operation == "op2"
    assert any("crosses the axis" in t for _, t in built.messages)


def test_open_outline_is_refused_with_a_hint():
    open_line = {"id": "s1", "points": [[0, 0.01], [0.1, 0.01]], "entities": [{"type": "line", "p": [0, 1]}],
                 "constraints": []}
    built = replay(doc(Sketch3D(groups=[open_line]), ExtrudeSketch(sketch="op1")))
    assert any("no closed outline" in t for _, t in built.messages)


@pytest.mark.parametrize("kind,offset", [("xy", 0.0), ("zx", 0.02), ("yz", -0.05)])
def test_extrusion_volume_and_faces(kind, offset):
    built = replay(doc(Sketch3D(plane={"kind": kind, "offset": offset}, groups=[rect("s1", 0, 0, 0.1, 0.05)]),
                       ExtrudeSketch(sketch="op1", distance=0.03)))
    assert only_volume(built) == pytest.approx(0.1 * 0.05 * 0.03, rel=1e-12)
    assert sorted(built.faces) == ["op2:bottom", "op2:s1.e1", "op2:s1.e2", "op2:s1.e3", "op2:s1.e4", "op2:top"]
    plane = sp.principal_plane(kind, offset)
    assert plane.height(built.faces["op2:bottom"].centroid) == pytest.approx(0.0, abs=1e-12)
    assert plane.height(built.faces["op2:top"].centroid) == pytest.approx(0.03, rel=1e-12)


def test_circle_inside_a_rectangle_is_a_hole_and_symmetric_extrusion():
    built = replay(doc(Sketch3D(plane={"kind": "yz"}, groups=[rect("s1", 0, 0, 0.1, 0.1), circle("s2", 0.05, 0.05,
                                                                                               0.02)]),
                       ExtrudeSketch(sketch="op1", distance=0.04, symmetric=True)))
    assert only_volume(built) == pytest.approx((0.01 - math.pi * 0.02 ** 2) * 0.04, rel=1e-9)
    xs = [f.centroid[0] for f in built.faces.values()]
    assert min(xs) == pytest.approx(-0.02, abs=1e-12) and max(xs) == pytest.approx(0.02, abs=1e-12)
    assert "op2:s2.e1" in built.faces                                    # the hole's wall is named after the circle


def test_draft_angle_gives_the_prismatoid_volume():
    h, draft, a, b = 0.03, 10.0, 0.1, 0.05
    built = replay(doc(Sketch3D(groups=[rect("s1", 0, 0, a, b)]), ExtrudeSketch(sketch="op1", distance=h,
                                                                                draft=draft)))
    i = h * math.tan(math.radians(draft))
    a1, a2, am = a * b, (a - 2 * i) * (b - 2 * i), (a - i) * (b - i)
    assert only_volume(built) == pytest.approx(h / 6 * (a1 + 4 * am + a2), rel=1e-9)
    assert built.faces["op2:top"].area == pytest.approx(a2, rel=1e-9)


def test_join_and_cut_with_a_body():
    def base():
        return Box(x0=0.0, y0=0.0, z0=0.0, dx=0.1, dy=0.1, dz=0.1)

    def sketch():
        return Sketch3D(plane={"kind": "xy", "offset": 0.1}, groups=[rect("s1", 0.02, 0.02, 0.06, 0.06)])
    joined = replay(doc(base(), sketch(), ExtrudeSketch(sketch="op2", distance=0.05, combine="join", target="op1")))
    assert only_volume(joined) == pytest.approx(1e-3 + 0.04 * 0.04 * 0.05, rel=1e-9)
    assert list(joined.bodies) == ["op1"]
    cut = replay(doc(base(), sketch(), ExtrudeSketch(sketch="op2", distance=-0.03, combine="cut", target="op1")))
    assert only_volume(cut) == pytest.approx(1e-3 - 0.04 * 0.04 * 0.03, rel=1e-9)
    # the pocket floor is the far end of the cutting solid ("top"), its walls are named after the sketch edges;
    # the box keeps its own faces (its top now with the opening)
    assert cut.faces["op3:top"].centroid[2] == pytest.approx(0.07) and "op3:s1.e1" in cut.faces
    assert cut.faces["op1:zmax"].area == pytest.approx(0.01 - 0.04 ** 2, rel=1e-9)


def test_sketch_on_a_face_follows_the_face_and_names_survive_an_edit():
    top = sp.face_plane_spec("op1:zmax", [0.05, 0.05, 0.1], [0.0, 0.0, 1.0])
    d = doc(Box(dx=0.1, dy=0.1, dz=0.1), Sketch3D(plane=top, groups=[rect("s1", -0.01, -0.01, 0.01, 0.01)]),
            ExtrudeSketch(sketch="op2", distance=0.02), NameFaces(faces=["op3:s1.e2"], name="fin", kind="wall"))
    built = replay(d)
    assert built.faces["op3:bottom"].centroid[2] == pytest.approx(0.1)
    taller = d.copy()
    taller.find("op1").params["dz"] = 0.2
    built = replay(taller)
    assert built.faces["op3:bottom"].centroid[2] == pytest.approx(0.2)          # the sketch moved with the face
    assert built.names["op3:s1.e2"].name == "fin"
    wider = d.copy()
    wider.find("op2").params["groups"][0]["points"][1][0] = 0.03                   # edit the sketch
    built = replay(wider)
    assert built.names["op3:s1.e2"].name == "fin"                                # the face kept its name


def test_sketch_on_a_deleted_face_says_so():
    top = sp.face_plane_spec("op9:zmax", [0, 0, 0.1], [0, 0, 1])
    built = replay(doc(Box(), Sketch3D(plane=top, groups=[rect("s1", 0, 0, 0.01, 0.01)])))
    assert any("no longer exists" in t for _, t in built.messages)


def test_constraints_drive_the_profile():
    # a driving length of 80 mm on the bottom line of a 100 mm rectangle (the far side follows with "horizontal")
    group = rect("s1", 0.0, 0.01, 0.1, 0.03, constraints=[
        {"type": "horizontal", "e": 0}, {"type": "horizontal", "e": 2}, {"type": "vertical", "e": 1},
        {"type": "vertical", "e": 3}, {"type": "fix", "p": 0, "x": 0.0, "y": 0.01},
        {"type": "length", "e": 0, "value": 0.08}, {"type": "length", "e": 1, "value": 0.02}])
    built = replay(doc(Sketch3D(groups=[group]), ExtrudeSketch(sketch="op1", distance=0.01)))
    assert only_volume(built) == pytest.approx(0.08 * 0.02 * 0.01, rel=1e-8)
    assert "op1/s1" in built.sketch_status


def test_shell_of_a_box_has_the_wall_volume():
    t = 0.01
    built = replay(doc(Box(dx=0.1, dy=0.1, dz=0.1), Shell3D(body="op1", open=["op1:zmax"], thickness=t)))
    assert only_volume(built) == pytest.approx(1e-3 - (0.1 - 2 * t) ** 2 * (0.1 - t), rel=1e-9)
    assert built.faces["op1:zmax"].area == pytest.approx(0.01 - 0.08 ** 2, rel=1e-9)   # only the rim is left
    assert any(f.startswith("op2:shell") for f in built.faces)
    outward = replay(doc(Box(dx=0.1, dy=0.1, dz=0.1), Shell3D(body="op1", open=["op1:zmax"], thickness=t,
                                                               inward=False)))
    assert only_volume(outward) > 1e-3 * 0.4


def test_linear_and_circular_patterns():
    linear = replay(doc(Box(dx=0.01, dy=0.01, dz=0.01), Pattern3D(bodies=["op1"], kind="linear", count=4, dx=0.02)))
    assert len(linear.bodies) == 4 and only_volume(linear) == pytest.approx(4e-6, rel=1e-12)
    fins = replay(doc(Box(x0=0.0, y0=0.05, z0=-0.002, dx=0.1, dy=0.03, dz=0.004),
                      Pattern3D(bodies=["op1"], kind="circular", count=4, angle=90.0, ax=1.0, ay=0.0, az=0.0)))
    assert len(fins.bodies) == 4 and only_volume(fins) == pytest.approx(4 * 0.1 * 0.03 * 0.004, rel=1e-9)
    ys = sorted(round(float(b.centroid[1]), 6) for b in fins.bodies.values())
    assert ys == pytest.approx([-0.065, 0.0, 0.0, 0.065], abs=1e-9)
    joined = replay(doc(Box(dx=0.02, dy=0.01, dz=0.01), Pattern3D(bodies=["op1"], count=3, dx=0.01, join=True)))
    assert len(joined.bodies) == 1 and only_volume(joined) == pytest.approx(0.04 * 0.01 * 0.01, rel=1e-9)


def test_sketch_round_trips_through_the_history_file(tmp_path):
    d = doc(Sketch3D(plane={"kind": "zx", "offset": 0.01}, groups=[rect("s1", 0, 0, 0.1, 0.05)]),
            ExtrudeSketch(sketch="op1", distance=0.02, draft=3.0))
    path = tmp_path / "history.json"
    d.save(path)
    assert GeometryDocument.load(path) == d
    assert replay(GeometryDocument.load(path)).sketches["op1"][0][0] == "s1:e1"
