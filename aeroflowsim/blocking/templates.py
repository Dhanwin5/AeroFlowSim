# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Ready block layouts ("blocking templates"): the user picks one, sees the blocks, and edits from there.

2D (the grids of structured_mesh.py, now as blocks - the meshes are the same node for node, tests/test_blocking.py):
    o_grid_blocking   O-grid round a smooth closed body. Half domain: ONE block (wall below, far field above, its two
                      sides on the axis). Full ring: THREE blocks round the body (an edge is known by its two
                      vertices, so a closed ring needs at least three).
    c_grid_blocking   C-grid round an airfoil: six blocks (lower wake, lower surface aft / fore, upper surface
                      fore / aft, upper wake). The two wake blocks SHARE the wake edge, which is all the "wake cut"
                      is in a blocking. Half domain: two blocks.
  Each block is filled "wall_normal" (grid lines leave the wall at right angles with an exact first layer); the
  node positions along the wall and the far field are tables on the real curves (body outline, far-field arc).

3D:
    sphere_ogrid      a sphere in a free stream: a block round everything, wrapped by an O-grid, the inner block
                      (inside the body) deleted. The ring blocks' inner faces lie on the sphere and their outer faces
                      on the far-field sphere, so every radial grid line is straight and the cell layers are
                      concentric shells: the bow shock of a blunt body lies INSIDE layers that are parallel to it
                      (theory manual 13m: why this matters). Quarter domain: 4 ring blocks, half: 5, full: 6.
                      There is no pole: the stagnation point is an ordinary block corner.
"""

import math

import numpy as np

from aeroflowsim import structured_mesh as sm
from aeroflowsim.blocking import shapes
from aeroflowsim.blocking.mesher import mesh_blocking
from aeroflowsim.blocking.model import Blocking, edge_key


def tie(blocking, a, c, curve, s):
    """The edge a -> c gets len(s) - 1 cells with its nodes at the parameters s of a curve (s[0] at a, s[-1] at c)."""
    s = np.asarray(s, dtype=float)
    t = (s - s[0]) / (s[-1] - s[0])
    t[0], t[-1] = 0.0, 1.0
    blocking.set_count(a, c, len(s) - 1)
    blocking.associate_edge(a, c, curve, span=(s[0], s[-1]))
    blocking.set_law(a, c, {"kind": "table", "t": t.tolist()}, linked=False)


def _pin(blocking, vertex, point):
    blocking.add_vertex(point, vertex)
    blocking.vertex_assoc[vertex] = {"point": [float(x) for x in blocking.vertices[vertex]]}


def _strip(blocking, sections, inner, outer, normals, wall_names, far_names, first_height, n_normal):
    """Blocks along a wall line. sections: [(i0, i1, wall curve, s along it, far curve, s along it)] with the node
    numbers i0 ... i1 of the lines `inner` (wall) and `outer` (far field); wall_names / far_names: vertex id of the
    wall / far-field node at each section end. Returns the block ids."""
    for names, line in ((wall_names, inner), (far_names, outer)):
        for i, name in names.items():
            if name not in blocking.vertices:
                _pin(blocking, name, line[i])
    blocks = []
    for k, (i0, i1, wall_curve, s_wall, far_curve, s_far) in enumerate(sections, start=1):
        w0, w1, f0, f1 = wall_names[i0], wall_names[i1], far_names[i0], far_names[i1]
        block = blocking.add_block_from_vertices((w0, w1, f1, f0), f"s{k}")
        if edge_key(w0, w1) not in blocking.edge_assoc:
            tie(blocking, w0, w1, wall_curve, s_wall)
        tie(blocking, f0, f1, far_curve, s_far)
        blocking.fills[block] = {"kind": "wall_normal", "first_height": float(first_height),
                                 "normals": np.asarray(normals[i0:i1 + 1], dtype=float).tolist()}
        blocks.append(block)
    first = sections[0][0]
    blocking.set_count(wall_names[first], far_names[first], n_normal)
    blocking.set_law(wall_names[first], far_names[first], {"kind": "geometric", "h1": float(first_height)})
    return blocks


def _growth(inner, outer, settings):
    """The growth ratios of the wall-normal lines, checked like structured_mesh does."""
    _, ratio = sm.geometric_fractions(settings.first_height, np.linalg.norm(outer - inner, axis=1), settings.n_normal)
    sm._check_growth(ratio, settings)
    return ratio


def o_grid_blocking(profile, settings) -> tuple:
    """(Blocking, Geometry, mesh info) of the O-grid round a smooth closed body (see the module docstring)."""
    settings.check()
    half = settings.half or profile.axisymmetric
    if sm.grid_kind(profile, half) != "O":
        raise ValueError(f"{profile.name or 'This shape'} needs a C-grid, not an O-grid.")
    wall, far_line, normals, n_i, periodic = sm._o_layout(profile, settings, half)
    sm._check_size(n_i * settings.n_normal)
    ratio = _growth(wall, far_line, settings)
    x0, _, x1, _ = profile.bbox
    centre = np.array([0.5 * (x0 + x1), 0.0])
    blocking, geometry = Blocking(2, axisymmetric=bool(profile.axisymmetric)), shapes.Geometry()
    if half:
        outline = profile.upper_half()[0][::-1]
        stations = [0, n_i]
    else:
        closed = profile.points[::-1]
        outline = np.vstack([closed, closed[:1]])
        third = n_i // 3
        stations = [0, third, 2 * third, n_i]
    geometry.add("body", shapes.Polyline(outline), is_surface=False)
    s_wall = np.linspace(0.0, 1.0, n_i + 1)
    rel = far_line - centre
    angle = np.unwrap(np.arctan2(rel[:, 1], rel[:, 0]))
    if periodic:
        angle[-1] = angle[0] - 2.0 * math.pi
    s_far = (angle - angle[0]) / (angle[-1] - angle[0])
    if np.all(np.diff(s_far) > 0.0):
        geometry.add("far", shapes.Arc(centre, settings.far_distance, angle[0], angle[-1]), is_surface=False)
    else:                                    # a body the far-field circle cannot see from its centre: keep the points
        far_curve = shapes.Polyline(far_line)
        geometry.add("far", far_curve, is_surface=False)
        s_far = far_curve.arc / far_curve.arc[-1]
    last = len(stations) - 1
    wall_names = {i: f"w{k % last if periodic else k}" for k, i in enumerate(stations)}
    far_names = {i: f"f{k % last if periodic else k}" for k, i in enumerate(stations)}
    sections = [(i0, i1, "body", s_wall[i0:i1 + 1], "far", s_far[i0:i1 + 1]) for i0, i1 in zip(stations, stations[1:])]
    _strip(blocking, sections, wall, far_line, normals, wall_names, far_names, settings.first_height,
           settings.n_normal)
    for i0, i1 in zip(stations, stations[1:]):
        blocking.associate((wall_names[i0], wall_names[i1]), None, "wall", "wall")
        blocking.associate((far_names[i0], far_names[i1]), None, "farfield", "farfield")
    if half:
        kind = "axis" if profile.axisymmetric else "symmetry"
        geometry.add("y0", shapes.Plane((0.0, 0.0, 0.0), (0.0, 1.0, 0.0)), kind, kind)
        for i in (0, n_i):
            blocking.associate((wall_names[i], far_names[i]), "y0", kind, kind)
    return blocking, geometry, sm._info("O", profile, settings, ratio, n_i * settings.n_normal, half)


def c_grid_blocking(profile, settings) -> tuple:
    """(Blocking, Geometry, mesh info) of the C-grid round an airfoil (see the module docstring)."""
    settings.check()
    if sm.grid_kind(profile, False) != "C":
        raise ValueError(f"{profile.name or 'This shape'} needs an O-grid, not a C-grid.")
    if settings.n_wake < 1 or settings.n_body < 8:
        raise ValueError("The C-grid blocks need at least one cell along the wake and 8 round the body.")
    lay = sm._c_layout(profile, settings)
    inner, outer, n_s, n_w, radius = lay["inner"].copy(), lay["outer"].copy(), lay["n_s"], lay["n_w"], lay["R"]
    te = lay["te"]
    n_i = len(inner) - 1
    sm._check_size(n_i * settings.n_normal)
    ratio = _growth(inner, outer, settings)
    blocking, geometry = Blocking(2), shapes.Geometry()
    wake_y = 0.0 if settings.half else te[1]
    for name, curve in (("upper", shapes.Polyline(lay["upper"])), ("lower", shapes.Polyline(lay["lower"])),
                        ("wake", shapes.Polyline([[te[0], wake_y], [te[0] + radius, wake_y]])),
                        ("far_lower_arc", shapes.Arc(te, radius, -math.pi, -0.5 * math.pi)),
                        ("far_upper_arc", shapes.Arc(te, radius, math.pi, 0.5 * math.pi)),
                        ("far_lower_wake", shapes.Polyline([[te[0], te[1] - radius], [te[0] + radius, te[1] - radius]])),
                        ("far_upper_wake", shapes.Polyline([[te[0], te[1] + radius], [te[0] + radius, te[1] + radius]]))):
        geometry.add(name, curve, is_surface=False)
    s_w = lay["s_w"]
    fan_wake = sm.FAN * s_w + (1.0 - sm.FAN) * np.linspace(0.0, 1.0, n_w + 1)
    mid = n_s // 2

    def split(i0, wall_curve, s_wall, far_curve, s_far):
        """A surface section cut in two at its middle node (two blocks, so no two edges join the same vertices)."""
        return [(i0, i0 + mid, wall_curve, s_wall[:mid + 1], far_curve, s_far[:mid + 1]),
                (i0 + mid, i0 + n_s, wall_curve, s_wall[mid:], far_curve, s_far[mid:])]

    if settings.half:
        inner[n_s:, 1] = 0.0                                  # the wake line (and the trailing edge) on y = 0
        outer[0, 1] = 0.0
        sections = [(0, n_s, "upper", lay["u_upper"], "far_upper_arc", lay["fan_upper"]),
                    (n_s, n_s + n_w, "wake", s_w, "far_upper_wake", fan_wake)]
        wall_names = {0: "L", n_s: "T", n_s + n_w: "W"}
        far_names = {0: "fL", n_s: "fT", n_s + n_w: "fW"}
    else:
        a, b, c = n_w, n_w + n_s, n_w + 2 * n_s
        sections = ([(0, a, "wake", s_w[::-1], "far_lower_wake", fan_wake[::-1])]
                    + split(a, "lower", lay["u_lower"][::-1], "far_lower_arc", lay["fan_lower"][::-1])
                    + split(b, "upper", lay["u_upper"], "far_upper_arc", lay["fan_upper"])
                    + [(c, n_i, "wake", s_w, "far_upper_wake", fan_wake)])
        wall_names = {0: "W", a: "T", a + mid: "Ml", b: "L", b + mid: "Mu", c: "T", n_i: "W"}
        far_names = {0: "f0", a: "f1", a + mid: "f2", b: "f3", b + mid: "f4", c: "f5", n_i: "f6"}
    _strip(blocking, sections, inner, outer, lay["normals"], wall_names, far_names, settings.first_height,
           settings.n_normal)
    for i0, i1, wall_curve, *_ in sections:
        if wall_curve != "wake":
            blocking.associate((wall_names[i0], wall_names[i1]), None, "wall", "wall")
        blocking.associate((far_names[i0], far_names[i1]), None, "farfield", "farfield")
    blocking.associate((wall_names[n_i], far_names[n_i]), None, "farfield", "farfield")     # the outflow side(s)
    if settings.half:
        geometry.add("y0", shapes.Plane((0.0, 0.0, 0.0), (0.0, 1.0, 0.0)), "symmetry", "symmetry")
        blocking.associate(("L", "fL"), "y0", "symmetry", "symmetry")
        blocking.associate(("T", "W"), "y0", "symmetry", "symmetry")
    else:
        blocking.associate((wall_names[0], far_names[0]), None, "farfield", "farfield")
    info = sm._info("C", profile, settings, ratio, n_i * settings.n_normal, settings.half)
    info["wake_growth"], info["n_wake"] = float(lay["r_w"][0]), int(n_w)
    return blocking, geometry, info


def structured_mesh_from_blocks(profile, settings):
    """The O-grid or C-grid of a body, made through the blocking (the same mesh as structured_mesh.structured_mesh)."""
    make = o_grid_blocking if sm.grid_kind(profile, settings.half) == "O" else c_grid_blocking
    blocking, geometry, info = make(profile, settings)
    return mesh_blocking(blocking, geometry, info=info)


# =============================================================================================
# 3D
# =============================================================================================

SPHERE_DEFAULTS = {"radius": 0.05, "far_radius": 0.25, "centre": [0.0, 0.0, 0.0], "domain": "quarter", "n_around": 12,
                   "n_radial": 40, "law": None, "sphere": "sphere", "far": "far", "symmetry_y": "symmetry_y",
                   "symmetry_z": "symmetry_z", "wall_patch": "wall", "far_patch": "farfield", "box": None}


def sphere_blocks(blocking, op=None, **settings) -> dict:
    """Add the O-grid blocks of a sphere to a 3D blocking (see the module docstring).

    radius, far_radius [m]; domain "quarter" (y >= 0, z >= 0), "half" (y >= 0) or "full"; n_around: cells along a
    quarter of the equator; n_radial: cells from the wall to the far field; law: the radial spacing law from the wall
    (spacing.py; None = uniform). sphere / far / symmetry_y / symmetry_z: the ids of those surfaces in the geometry.
    box: optional [lo, hi] corners [m] of an outer BOX (the enclosure of a workspace geometry) used instead of the
    far-field sphere: the outer block is that box, and a box side through the centre plane (y or z = centre) becomes a
    symmetry side the O-grid passes through. Either way every inner corner lies on the sphere, on the ray from the
    centre through its outer corner.
    Returns {"blocks": ring block ids, "inner": {outer vertex: inner vertex}}."""
    unknown = sorted(set(settings) - set(SPHERE_DEFAULTS))
    if unknown:
        raise ValueError(f"sphere O-grid: unknown setting(s) {', '.join(unknown)}")
    p = {**SPHERE_DEFAULTS, **settings}
    radius, far = float(p["radius"]), float(p["far_radius"])
    if not 0.0 < radius < far:
        raise ValueError("the far-field radius must be larger than the sphere radius")
    if p["domain"] not in ("quarter", "half", "full"):
        raise ValueError("the domain is 'quarter', 'half' or 'full'")
    label = blocking._label(op)
    centre = np.asarray(p["centre"], dtype=float)
    if p["box"] is not None:                          # the enclosure box of a workspace geometry
        lo, hi = (np.asarray(c, dtype=float) for c in p["box"])
        if np.any(hi <= lo):
            raise ValueError("the box corners must be [lo, hi] with lo < hi")
        if np.any(hi - centre <= radius) or (lo[0] >= centre[0] - radius):
            raise ValueError("the box must enclose the sphere")
        y_sym, z_sym = abs(lo[1] - centre[1]) < 1e-9 * far, abs(lo[2] - centre[2]) < 1e-9 * far
        for axis, sym in ((1, y_sym), (2, z_sym)):
            if not sym and lo[axis] >= centre[axis] - radius:
                raise ValueError("the box must enclose the sphere (or have a side through its centre plane)")
    else:
        half_width = far / math.sqrt(3.0)             # the block's corners project onto the far-field sphere
        y_sym, z_sym = p["domain"] in ("quarter", "half"), p["domain"] == "quarter"
        lo = centre + [-half_width, 0.0 if y_sym else -half_width, 0.0 if z_sym else -half_width]
        hi = centre + half_width
    block = blocking.add_block(lo, hi, op=f"{label}.box")
    outer = blocking.blocks[block]
    sides = blocking.block_sides(block)
    through = ([sides[(1, 0)]] if y_sym else []) + ([sides[(2, 0)]] if z_sym else [])
    n = int(p["n_around"])
    blocking.set_count(outer[0], outer[1], 2 * n)
    blocking.set_count(outer[0], outer[3], n if y_sym else 2 * n)
    blocking.set_count(outer[0], outer[4], n if z_sym else 2 * n)
    made = blocking.ogrid([block], through=through, offset=0.25, n_radial=int(p["n_radial"]), op=f"{label}.o")
    for v, inner in made["vertices"].items():          # the inner corners: on the ray from the centre (on the sphere)
        d = blocking.vertices[v] - centre
        blocking.move_vertex(inner, centre + d * (radius / np.linalg.norm(d)))
    blocking.delete([block])
    inner_ids = set(made["vertices"].values())
    for key in blocking.boundary_sides():
        ids = set(key)
        points = np.array([blocking.vertices[v] for v in ids]) - centre
        if ids <= inner_ids:
            blocking.associate(key, p["sphere"], p["wall_patch"], "wall")
        elif not ids & inner_ids:
            blocking.associate(key, p["far"], p["far_patch"], "farfield")
        elif np.all(np.abs(points[:, 1]) < 1e-12 * far) and y_sym:
            blocking.associate(key, p["symmetry_y"], "symmetry", "symmetry")
        else:
            blocking.associate(key, p["symmetry_z"], "symmetry", "symmetry")
    if p["law"]:
        v, inner = next(iter(sorted(made["vertices"].items())))
        blocking.set_law(inner, v, p["law"])
    return {"blocks": made["blocks"], "inner": made["vertices"]}


def sphere_ogrid(**settings) -> tuple:
    """(Blocking, Geometry) of a sphere in a free stream with analytic surfaces (see sphere_blocks for the settings)."""
    p = {**SPHERE_DEFAULTS, **settings}
    blocking, geometry = Blocking(3), shapes.Geometry()
    centre = np.asarray(p["centre"], dtype=float)
    geometry.add(p["sphere"], shapes.Sphere(centre, p["radius"]), p["wall_patch"], "wall")
    geometry.add(p["far"], shapes.Sphere(centre, p["far_radius"]), p["far_patch"], "farfield")
    geometry.add(p["symmetry_y"], shapes.Plane(centre, (0.0, 1.0, 0.0)), "symmetry", "symmetry")
    geometry.add(p["symmetry_z"], shapes.Plane(centre, (0.0, 0.0, 1.0)), "symmetry", "symmetry")
    sphere_blocks(blocking, op="t", **settings)
    return blocking, geometry


TEMPLATES = {"sphere_ogrid": sphere_blocks}


def apply(blocking, name, settings, op=None):
    """Run a template by name on a blocking (the "template" operation of the blocking history)."""
    if name not in TEMPLATES:
        raise ValueError(f"unknown blocking template '{name}'; there are: {', '.join(sorted(TEMPLATES))}")
    return TEMPLATES[name](blocking, op=op, **settings)
