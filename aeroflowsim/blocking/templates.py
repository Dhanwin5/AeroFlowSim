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
    cone_ogrid        a pointed cone (tip upstream on the x axis) in a free stream: the same idea round an elongated
                      core block that lies inside the body: its FRONT face lies on the cone between the tip and a ring
                      at x1 (the tip is a corner of that face, so no cell collapses there), its side faces on the cone
                      from x1 to the base, its back face on the base (or the core passes through the outflow side when
                      the domain ends at the base). One ring of blocks reaches from the body to the enclosure box;
                      grid lines leave the body at about right angles and there is no singular axis line.
    wing_cgrid        a wing in a half domain (root on the symmetry plane y = lo, span along +y, chord along x): a
                      C-grid of six blocks in every cross-section, swept from the root to the tip and on to the far
                      side of the box, with a CAP block filling the wing's outline beyond the tip (see wing_blocks).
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


CONE_DEFAULTS = {"length": 0.2, "radius": 0.05, "apex_x": 0.0, "box": None, "x1": None, "n_around": 12,
                 "n_axial": 24, "n_radial": 30, "law": None, "cone": "cone", "base": "base", "far": "far",
                 "outlet": "outlet", "symmetry_y": "symmetry_y", "symmetry_z": "symmetry_z", "wall_patch": "wall",
                 "far_patch": "farfield", "outlet_patch": "farfield"}


DIAGONAL_REACH = 1.3     # the front face's diagonal corners lie this many times further from the tip than x1 [-]


def cone_blocks(blocking, op=None, **settings) -> dict:
    """Add the O-grid blocks of a pointed cone to a 3D blocking (see the module docstring).

    length, radius: the cone's length and base radius [m], its tip at x = apex_x on the x axis, the base at
    apex_x + length. box: [lo, hi] corners of the enclosure box [m] (required); a side on y = 0 / z = 0 through the
    axis is a symmetry side the O-grid passes through (half / quarter domain), and a downstream side at the base
    (the domain ends there) is passed through too. x1: where the front face of the core meets the cone (default:
    the cells along the front face as long as those along the body). n_around: cells along a quarter of the
    circumference (even); n_axial: cells from x1 to the base; n_radial: cells from the body to the box; law: the
    radial spacing law from the body (None = uniform). Returns {"blocks": ring block ids, "inner": {outer: inner}}."""
    unknown = sorted(set(settings) - set(CONE_DEFAULTS))
    if unknown:
        raise ValueError(f"cone O-grid: unknown setting(s) {', '.join(unknown)}")
    p = {**CONE_DEFAULTS, **settings}
    length, rb, x0 = float(p["length"]), float(p["radius"]), float(p["apex_x"])
    if not (length > 0.0 and rb > 0.0):
        raise ValueError("the cone needs a length and a base radius > 0")
    if p["box"] is None:
        raise ValueError("the cone O-grid needs the enclosure box")
    n_around = int(p["n_around"])
    if n_around < 2 or n_around % 2:
        raise ValueError("the cells along a quarter of the circumference must be an even number")
    lo, hi = (np.asarray(c, dtype=float) for c in p["box"])
    size = float(np.linalg.norm(hi - lo))
    tol = 1e-9 * size
    x_base = x0 + length
    y_sym, z_sym = abs(lo[1]) < tol, abs(lo[2]) < tol
    open_end = hi[0] <= x_base + tol                     # the domain ends at the base: the core passes through
    if lo[0] >= x0 - tol or (not open_end and hi[0] <= x_base) or hi[1] <= rb or hi[2] <= rb or             (not y_sym and lo[1] >= -rb) or (not z_sym and lo[2] >= -rb):
        raise ValueError("the box must enclose the cone (a side may run through its axis or end at its base)")
    n_j = n_around // 2                                  # cells along every 45-degree arc of the ring
    n_ax = int(p["n_axial"])
    x1 = p["x1"]
    if x1 is None:                                       # cells from the tip as long as the cells along the body
        x1 = x0 + length * n_j / (n_j + n_ax)
    x1 = float(x1)
    if not x0 < x0 + DIAGONAL_REACH * (x1 - x0) < x_base:
        raise ValueError("the front face must meet the cone well before its base (x1 too far back)")
    r1 = rb * (x1 - x0) / length
    label = blocking._label(op)
    before = set(blocking.blocks)
    block = blocking.add_block(lo, hi, op=f"{label}.box")
    outer = blocking.blocks[block]
    blocking.set_count(outer[0], outer[1], n_ax)
    # without a symmetry plane through the axis the box is cut there first (y = 0, z = 0), so the tip is a corner of
    # the core's front faces in every domain (a tip inside a face would fold its cells when it is projected)
    for axis, sym, end in ((1, y_sym, outer[3]), (2, z_sym, outer[4])):
        if not sym:
            blocking.split(outer[0], end, (0.0 - lo[axis]) / (hi[axis] - lo[axis]), op=f"{label}.cut{axis}")
    core = sorted(set(blocking.blocks) - before)
    for a, c in blocking.edges():                        # every 45-degree arc of the ring: n_around / 2 cells
        d = np.abs(blocking.vertices[c] - blocking.vertices[a])
        if d[0] < tol and (d[1] > tol) != (d[2] > tol):
            blocking.set_count(a, c, n_around // 2)
    through = []                                         # symmetry sides and the open end: the O-grid passes through
    for key in blocking.boundary_sides():
        pts = np.array([blocking.vertices[v] for v in key])
        if (y_sym and np.all(np.abs(pts[:, 1] - lo[1]) < tol)) or (z_sym and np.all(np.abs(pts[:, 2] - lo[2]) < tol)) \
                or (open_end and np.all(np.abs(pts[:, 0] - hi[0]) < tol)):
            through.append(list(key))
    made = blocking.ogrid(core, through=through, offset=0.25, n_radial=int(p["n_radial"]), op=f"{label}.o")
    mid = 0.5 * (lo + hi)
    for v, inner in made["vertices"].items():
        q = blocking.vertices[v]
        back = q[0] > mid[0]
        sy = 0.0 if abs(q[1]) < tol else float(np.sign(q[1]))      # 0 on a plane through the axis
        sz = 0.0 if abs(q[2]) < tol else float(np.sign(q[2]))
        x, r = (x_base, rb) if back else (x1, r1)
        if sy == 0.0 and sz == 0.0:                       # the corner on the axis: the tip, or the base centre
            point = (x_base if back else x0, 0.0, 0.0)
        else:
            d = np.array([sy, sz]) / math.hypot(sy, sz)
            if not back and sy and sz:
                # a diagonal corner of the front face, where three faces meet on the cone: 30 % further along the
                # cone than the side corners, so the cells there are not squashed (smallest determinant 0.11 -> 0.23
                # with 8 and 16 cells round a quarter; tests/test_blocking.py)
                x = x0 + DIAGONAL_REACH * (x1 - x0)
                r = rb * (x - x0) / length
            point = (x, r * d[0], r * d[1])
        blocking.move_vertex(inner, point)
    blocking.delete(core)
    inner_ids = set(made["vertices"].values())
    for key in blocking.boundary_sides():
        ids = set(key)
        pts = np.array([blocking.vertices[v] for v in ids])
        if ids <= inner_ids:
            if np.all(np.abs(pts[:, 0] - x_base) < tol):
                blocking.associate(key, p["base"], p["wall_patch"], "wall")
            else:
                blocking.associate(key, p["cone"], p["wall_patch"], "wall")
        elif open_end and np.all(np.abs(pts[:, 0] - x_base) < tol):
            blocking.associate(key, p["outlet"], p["outlet_patch"], "farfield")
        elif y_sym and np.all(np.abs(pts[:, 1]) < tol):
            blocking.associate(key, p["symmetry_y"], "symmetry", "symmetry")
        elif z_sym and np.all(np.abs(pts[:, 2]) < tol):
            blocking.associate(key, p["symmetry_z"], "symmetry", "symmetry")
        else:
            blocking.associate(key, p["far"], p["far_patch"], "farfield")
    if p["law"]:
        v, inner = next((v, i) for v, i in sorted(made["vertices"].items()))
        blocking.set_law(inner, v, p["law"])
    return {"blocks": made["blocks"], "inner": made["vertices"]}


def cone_geometry(settings=None):
    """(Blocking, Geometry) of a cone in a box with analytic surfaces (see cone_blocks for the settings)."""
    p = {**CONE_DEFAULTS, **(settings or {})}
    length, rb, x0 = float(p["length"]), float(p["radius"]), float(p["apex_x"])
    lo, hi = (np.asarray(c, dtype=float) for c in p["box"])
    g = shapes.Geometry()
    g.add(p["cone"], shapes.Cone((x0, 0, 0), (1, 0, 0), math.degrees(math.atan2(rb, length))), p["wall_patch"], "wall")
    g.add(p["base"], shapes.Plane((x0 + length, 0, 0), (1, 0, 0)), p["wall_patch"], "wall")
    g.add(p["outlet"], shapes.Plane((hi[0], 0, 0), (1, 0, 0)), p["outlet_patch"], "farfield")
    g.add(p["symmetry_y"], shapes.Plane((0, 0, 0), (0, 1, 0)), "symmetry", "symmetry")
    g.add(p["symmetry_z"], shapes.Plane((0, 0, 0), (0, 0, 1)), "symmetry", "symmetry")
    g.add(p["far"], shapes.BoxSurface(lo, hi), p["far_patch"], "farfield")
    b = Blocking(3)
    cone_blocks(b, op="t", **p)
    return b, g


WING_DEFAULTS = {"root": None, "tip": None, "box": None, "n_front": 12, "n_across": None, "wake_relax": 10.0, "n_rear": 48, "n_wake": 32, "n_normal": 32,
                 "n_span": 32, "n_beyond": None, "h_wall": None, "h_le": None, "h_te": None, "h_tip": None}
WING_POINTS = ("le", "te", "up", "lo")


def beyond_cells(h_tip, length, growth=1.2) -> int:
    """Cells from the tip to the far side [-]: geometric from h_tip [m] over length [m], growing by `growth`."""
    return max(2, int(math.ceil(math.log(1.0 + length * (growth - 1.0) / h_tip) / math.log(growth))))


def wing_blocks(blocking, op=None, **settings) -> dict:
    """Add the C-grid blocks of a wing to a 3D blocking.

    root, tip: the wing's sections where the blocks start and end: {"y": y [m], "le": [x, z], "te": [x, z],
        "up": [x, z], "lo": [x, z]}: leading edge, (sharp) trailing edge and one point on the upper and on the lower
        surface near the leading edge, where the C-grid's front blocks end (best where the surface normal points to
        the domain's front corner, so the block edge leaves the wall at about right angles). The points are moved onto
        the CAD surfaces by the association.
    box: [lo, hi] corners of the enclosure box [m]; its low y side is the symmetry plane through the root
        (root["y"] = lo[1]). If hi[1] > tip["y"] the six blocks go on from the tip to the far side, and three CAP
        blocks fill the wing's outline there (their faces at the tip lie on the tip face). Going round the outline the
        cell counts are front, rear, rear, front, so one block cannot fill it (its opposite sides would need
        front = rear); with two inner points X (just behind the nose on the chord line) and Z (in the nose) they are
            rear cap   UP - TE - LO - X     (rear, rear, rear, rear cells)
            nose caps  LE - UP - X - Z  and  LE - Z - X - LO   (front and rear cells on opposite sides).
    n_front: cells from the leading edge to the up / lo point; n_rear: from there to the trailing edge; n_wake: from
        the trailing edge to the outflow side; n_normal: from the wing (and the wake line) to the box; n_span: root to
        tip; n_beyond: tip to the far side (None: n_span / 2). h_wall: first cell off the wing [m]; h_le: cell size at
        the up / lo point; h_te: at the trailing edge; h_tip: span cell at the tip, on both sides of it (None: from
        the cell counts).

    In every cross-section (x right, z up) the six blocks are
        front upper  A - LE - UP - U0        rear upper  UP - TE - UT - U0        wake upper  TE - W - UW - UT
        front lower  A - D0 - LO - LE        rear lower  LO - D0 - DT - TE        wake lower  TE - DT - DW - W
    with A on the front side level with the leading edge, U0 / D0 the front corners of the box, UT / DT above /
    below the trailing edge, W on the outflow side level with it: the leading edge is a corner of two blocks only
    (each takes 90 degrees of the fluid round it), the trailing edge of four (the wake line runs downstream from it).
    Returns {"blocks": block ids, "vertices": {(name, station): vertex id}}."""
    unknown = sorted(set(settings) - set(WING_DEFAULTS))
    if unknown:
        raise ValueError(f"wing C-grid: unknown setting(s) {', '.join(unknown)}")
    p = {**WING_DEFAULTS, **settings}
    if p["root"] is None or p["tip"] is None or p["box"] is None:
        raise ValueError("the wing C-grid needs the root and tip sections and the enclosure box")
    lo, hi = (np.asarray(c, dtype=float) for c in p["box"])
    size = float(np.linalg.norm(hi - lo))
    tol = 1e-9 * size
    stations = [p["root"], p["tip"]]
    for st in stations:
        if any(k not in st for k in ("y",) + WING_POINTS):
            raise ValueError("a wing section needs y, le, te, up and lo")
    y0, y1 = float(p["root"]["y"]), float(p["tip"]["y"])
    if abs(y0 - lo[1]) > tol:
        raise ValueError("the wing's root must lie on the symmetry side of the box (its low y side)")
    if not y0 < y1 <= hi[1] + tol:
        raise ValueError("the wing's tip must lie between its root and the far side of the box")
    open_tip = y1 < hi[1] - tol
    ys = [y0, y1] + ([float(hi[1])] if open_tip else [])
    chords = []
    for st in stations:
        le, te = np.asarray(st["le"], float), np.asarray(st["te"], float)
        c = te[0] - le[0]
        if not c > 0.0:
            raise ValueError("the trailing edge must lie downstream (larger x) of the leading edge")
        if not (lo[0] < le[0] and te[0] < hi[0] and lo[2] < min(st["lo"][1], te[1]) and
                max(st["up"][1], te[1]) < hi[2]):
            raise ValueError("the box must enclose the wing section (front, back, top and bottom)")
        if not (le[0] < st["up"][0] < te[0] and le[0] < st["lo"][0] < te[0]):
            raise ValueError("the up / lo points must lie between the leading and the trailing edge")
        chords.append(c)
    label = blocking._label(op)
    v = {}
    for k, y in enumerate(ys):
        st = stations[min(k, 1)]                     # beyond the tip: the tip section carried to the far side
        le, te = st["le"], st["te"]
        pts = {"LE": le, "TE": te, "UP": st["up"], "LO": st["lo"], "A": (lo[0], le[1]), "U0": (lo[0], hi[2]),
               "D0": (lo[0], lo[2]), "UT": (te[0], hi[2]), "DT": (te[0], lo[2]), "W": (hi[0], te[1]),
               "UW": (hi[0], hi[2]), "DW": (hi[0], lo[2])}
        if k >= 1 and open_tip:               # the cap's inner point X: on the chord line, below the up / lo points
            x_x = 0.5 * (float(st["up"][0]) + float(st["lo"][0]))
            pts["X"] = (x_x, le[1] + (x_x - le[0]) * (te[1] - le[1]) / (te[0] - le[0]))
        for name, (x, z) in pts.items():
            v[(name, k)] = blocking.add_vertex((float(x), y, float(z)), f"{label}.{name}{k}")
    quads = {"fu": ("A", "LE", "UP", "U0"), "ru": ("UP", "TE", "UT", "U0"), "wu": ("TE", "W", "UW", "UT"),
             "fl": ("A", "D0", "LO", "LE"), "rl": ("LO", "D0", "DT", "TE"), "wl": ("TE", "DT", "DW", "W")}
    made = []
    for seg in range(len(ys) - 1):
        layer = dict(quads)
        if seg == 1:                          # the wing's outline beyond the tip
            layer.update({"cu": ("LE", "UP", "X", "X"), "cl": ("LO", "LE", "X", "X"),
                          "ru_cap": ("UP", "TE", "TE", "X"), "rl_cap": ("X", "TE", "TE", "LO")})
        for name, quad in layer.items():
            xz = np.array([[blocking.vertices[v[(n, seg)]][0], blocking.vertices[v[(n, seg)]][2]] for n in quad])
            area = 0.5 * np.sum(xz[:, 0] * np.roll(xz[:, 1], -1) - np.roll(xz[:, 0], -1) * xz[:, 1])
            if area > 0.0:                   # counter-clockwise in (x, z) points to -y: turn it for +y
                quad = quad[::-1]
            q = [v[(n, seg)] for n in quad] + [v[(n, seg + 1)] for n in quad]
            made.append(blocking.add_block_from_vertices(q, f"{label}.{name}{seg}"))
    if open_tip:
        # the outline on the far side is an exact copy of the tip's (moved along y), so the cells beyond the tip
        # are straight prisms, never twisted between the tip and a straight-sided outline (needles there are long)
        for a, b_ in (("LE", "UP"), ("UP", "TE"), ("LE", "LO"), ("LO", "TE")):
            blocking.copy_edge(v[(a, 2)], v[(b_, 2)], v[(a, 1)], v[(b_, 1)])
    c = float(np.mean(chords))
    n_normal = int(p["n_normal"])
    blocking.set_count(v[("LE", 0)], v[("UP", 0)], int(p["n_front"]))
    blocking.set_count(v[("LE", 0)], v[("LO", 0)], int(p["n_front"]))     # the lower side is its own edge class
    blocking.set_count(v[("UP", 0)], v[("TE", 0)], int(p["n_rear"]))
    blocking.set_count(v[("LO", 0)], v[("TE", 0)], int(p["n_rear"]))
    blocking.set_count(v[("TE", 0)], v[("W", 0)], int(p["n_wake"]))
    blocking.set_count(v[("LE", 0)], v[("A", 0)], n_normal)
    blocking.set_count(v[("LE", 0)], v[("LE", 1)], int(p["n_span"]))
    h_wall = float(p["h_wall"] or 0.1 * c / n_normal)
    n_front = int(p["n_front"])
    # h_le: the cell size at the up / lo points, by default the (even) front cells' own size there, so the grid line
    # round the wing has no jump at the end of the front blocks; h_te at the trailing edge: half of it
    front = [max(np.hypot(*np.subtract(st[key], st["le"])) for key in ("up", "lo")) for st in stations]
    h_les = [float(p["h_le"] or 1.1 * f / n_front) for f in front]
    blocking.set_law(v[("LE", 0)], v[("A", 0)], {"kind": "geometric", "h1": h_wall})       # all normal edges
    if open_tip:
        h_le, h_te = h_les[1], float(p["h_te"] or 0.5 * h_les[1])
        # span cells shrink to h_tip at the tip from both sides (the tip vortex and the tip's edge); beyond the tip
        # enough cells that they grow by at most 1.2 from one to the next
        h_tip = float(p["h_tip"] or 0.25 * (y1 - y0) / int(p["n_span"]))
        n_beyond = int(p["n_beyond"] or beyond_cells(h_tip, float(hi[1]) - y1))
        blocking.set_count(v[("LE", 1)], v[("LE", 2)], n_beyond)
        blocking.set_law(v[("LE", 1)], v[("LE", 0)], {"kind": "geometric", "h1": h_tip})
        blocking.set_law(v[("LE", 1)], v[("LE", 2)], {"kind": "geometric", "h1": h_tip})
        # across the tip face (the cap's lines from its inner point X to the outline, and on round the nose): h_le
        # at X, where they continue the chord line X - TE, and h_wall at the outline, where they go on as the wall-
        # normal lines of the blocks outside it; no jump in cell size along any grid line
        half = float(np.hypot(*np.subtract(blocking.vertices[v[("UP", 1)]], blocking.vertices[v[("X", 1)]])[[0, 2]]))
        n_across = int(p["n_across"] or max(2, round(2.0 * half / (h_le + h_wall))))
        blocking.set_count(v[("UP", 1)], v[("X", 1)], n_across)
        blocking.set_law(v[("X", 1)], v[("UP", 1)], {"kind": "tanh", "h1": h_le, "h2": h_wall})
    for k in range(len(ys)):                  # along the wing and its outline beyond the tip
        h_le = h_les[min(k, 1)]
        h_te = float(p["h_te"] or 0.5 * h_le)
        for mid in ("UP", "LO") + (("X",) if k >= 1 and open_tip else ()):
            blocking.set_law(v[(mid, k)], v[("TE", k)], {"kind": "tanh", "h1": h_le, "h2": h_te}, linked=False)
        blocking.set_law(v[("TE", k)], v[("W", k)], {"kind": "geometric", "h1": h_te}, linked=False)
    # box sides: each starts with the size of the cells of the grid line it continues (no jumps)
    from aeroflowsim.blocking.smart_spacing import cell_sizes
    h_a = float(cell_sizes(blocking, v[("LE", 0)], v[("A", 0)])[-1])
    h_dt = float(cell_sizes(blocking, v[("D0", 0)], v[("DT", 0)])[-1])
    if p["wake_relax"]:
        # the wake line's clustering relaxes towards the outflow: there the first cell is wake_relax x h_wall. With
        # h_wall carried to the outflow the wake-line cells far downstream (metres long, millimetres thick) held the
        # M6 residual at 2e-5 (79 % of it in 100 such cells); relaxed, it falls to 4e-6 (stage log, 24 Nov 2026)
        for k in range(len(ys)):
            for out in ("UW", "DW"):
                blocking.set_law(v[("W", k)], v[(out, k)], {"kind": "geometric", "h1": float(p["wake_relax"]) * h_wall},
                                 linked=False)
    for k in range(len(ys)):                  # one edge at a time: their linked edges are the wing's own
        for a, b_, h in (("A", "U0", h_a), ("A", "D0", h_a), ("DT", "DW", h_dt), ("UT", "UW", h_dt)):
            blocking.set_law(v[(a, k)], v[(b_, k)], {"kind": "geometric", "h1": h}, linked=False)
    return {"blocks": made, "vertices": v}


DUCT_DEFAULTS = {"stations": [], "radii": [], "domain": "quarter", "n_around": 8, "n_radial": 8, "n_axial": [],
                 "axial_laws": [],
                 "core": 0.55, "wall": "wall", "inlet": "inlet", "outlet": "outlet", "symmetry_y": "symmetry_y",
                 "symmetry_z": "symmetry_z", "wall_patch": "wall", "inlet_patch": "inlet", "outlet_patch": "outlet"}


def duct_butterfly(blocking, op=None, **settings) -> dict:
    """The butterfly O-grid of a duct or nozzle about the x axis: in every cross-section a square CORE block with a
    ring of blocks round it out to the wall (the "butterfly" of ICEM), so no cell is squeezed at the axis (a polar
    grid would have a singular line there) and every grid line meets the wall at about right angles.

    stations: axial positions x_0 < x_1 < ... [m] where the blocks are cut (inlet, throat, exit, ...); radii: the wall
    radius at each station [m]; n_axial: cells between neighbouring stations (one entry per segment). domain
    "quarter" (y >= 0, z >= 0: two symmetry planes; core + 2 ring blocks per segment) or "full" (core + 4).
    n_around: cells along a quarter of the circumference (split between two blocks, so it must be even);
    n_radial: cells from the core to the wall; core: the core half-width as a share of the radius.
    axial_laws: optional, one entry per segment: None (equal cells) or {"law": spacing law, "from": "start" | "end"}
    (the law starts at the upstream or the downstream station of the segment).
    The vertices on the wall are placed at their station radius; the ring outer faces are tied to `wall`, the
    end faces to `inlet` / `outlet`, the faces on y = 0 / z = 0 to the symmetry planes (quarter)."""
    unknown = sorted(set(settings) - set(DUCT_DEFAULTS))
    if unknown:
        raise ValueError(f"duct butterfly: unknown setting(s) {', '.join(unknown)}")
    p = {**DUCT_DEFAULTS, **settings}
    xs, rs = [float(x) for x in p["stations"]], [float(r) for r in p["radii"]]
    if len(xs) < 2 or len(rs) != len(xs) or any(b <= a for a, b in zip(xs, xs[1:])) or min(rs) <= 0.0:
        raise ValueError("the duct needs at least two stations in increasing x with a radius > 0 at each")
    n_axial = [int(n) for n in p["n_axial"]] or [8] * (len(xs) - 1)
    if len(n_axial) != len(xs) - 1 or min(n_axial) < 1:
        raise ValueError("give one axial cell count (>= 1) per segment between stations")
    if p["domain"] not in ("quarter", "full"):
        raise ValueError("the duct domain is 'quarter' or 'full'")
    if int(p["n_around"]) % 2 or int(p["n_around"]) < 2:
        raise ValueError("the cells along a quarter of the circumference must be an even number")
    if not 0.2 <= float(p["core"]) <= 0.8:
        raise ValueError("the core half-width must be 0.2 ... 0.8 of the radius")
    label = blocking._label(op)
    c = float(p["core"])
    # the cross-section: core corners (y, z as shares of the radius) and ring corners (inner core corner, wall angle)
    if p["domain"] == "quarter":
        core = [(0.0, 0.0), (c, 0.0), (c, c), (0.0, c)]
        ring = [((c, 0.0), 0.0), ((c, c), 45.0), ((0.0, c), 90.0)]
        loop = [0, 1, 2]                              # ring corners in order, open (it ends on the symmetry planes)
    else:
        core = [(-c, -c), (c, -c), (c, c), (-c, c)]
        ring = [((-c, -c), 225.0), ((c, -c), 315.0), ((c, c), 45.0), ((-c, c), 135.0)]
        loop = [0, 1, 2, 3, 0]
    ids = {}
    for i, (x, r) in enumerate(zip(xs, rs)):
        for k, (a, b) in enumerate(core):
            ids[("c", i, k)] = blocking.add_vertex((x, a * r, b * r), f"{label}.s{i}c{k}")
        for k, (_, angle) in enumerate(ring):
            t = math.radians(angle)
            ids[("w", i, k)] = blocking.add_vertex((x, r * math.cos(t), r * math.sin(t)), f"{label}.s{i}w{k}")
    core_index = {pt: k for k, pt in enumerate(core)}
    made = []
    for i in range(len(xs) - 1):
        def hexa(face, i=i):                          # a quad of the cross-section, swept from station i to i + 1
            return [ids[(kind, i, k)] for kind, k in face] + [ids[(kind, i + 1, k)] for kind, k in face]
        made.append(blocking.add_block_from_vertices(hexa([("c", k) for k in range(4)]), f"{label}.g{i}core"))
        for k in range(len(loop) - 1):
            k0, k1 = loop[k], loop[k + 1]
            face = [("c", core_index[ring[k0][0]]), ("w", k0), ("w", k1), ("c", core_index[ring[k1][0]])]
            made.append(blocking.add_block_from_vertices(hexa(face), f"{label}.g{i}r{k}"))
    # cells along one core side: a quarter ring block spans 45 degrees (half the quarter), a full one 90
    half = int(p["n_around"]) // 2 if p["domain"] == "quarter" else int(p["n_around"])
    first = ids[("c", 0, core_index[ring[0][0]])]
    blocking.set_count(ids[("c", 0, 0)], ids[("c", 0, 1)], half)
    blocking.set_count(ids[("c", 0, 1)], ids[("c", 0, 2)], half)
    blocking.set_count(first, ids[("w", 0, 0)], int(p["n_radial"]))
    for i, n in enumerate(n_axial):
        blocking.set_count(ids[("c", i, 0)], ids[("c", i + 1, 0)], n)
    laws = list(p["axial_laws"] or [])
    if laws and len(laws) != len(xs) - 1:
        raise ValueError("give one axial law (or None) per segment between stations")
    for i, entry in enumerate(laws):
        if entry:
            a, b = ids[("c", i, 0)], ids[("c", i + 1, 0)]
            if entry.get("from", "start") == "end":
                a, b = b, a
            blocking.set_law(a, b, entry["law"])
    last = len(xs) - 1
    for key in blocking.boundary_sides():
        if not all(v.startswith(label + ".") for v in key):
            continue
        tags = [v[len(label) + 1:] for v in key]
        pts = np.array([blocking.vertices[v] for v in set(key)])
        if all(t.startswith("s0") and t[2] in "cw" for t in tags):
            blocking.associate(key, p["inlet"], p["inlet_patch"], "inlet")
        elif all(t.startswith(f"s{last}") and t[len(str(last)) + 1] in "cw" for t in tags):
            blocking.associate(key, p["outlet"], p["outlet_patch"], "outlet")
        elif all("w" in t for t in tags):
            blocking.associate(key, p["wall"], p["wall_patch"], "wall")
        elif np.all(np.abs(pts[:, 2]) < 1e-12 * max(rs)):
            blocking.associate(key, p["symmetry_z"], "symmetry", "symmetry")
        elif np.all(np.abs(pts[:, 1]) < 1e-12 * max(rs)):
            blocking.associate(key, p["symmetry_y"], "symmetry", "symmetry")
    return {"blocks": made}


def duct_geometry(profile, stations, settings=None):
    """(Blocking, Geometry) of a duct about the x axis with analytic surfaces: the wall turned from `profile`
    (points x, r [m]), inlet / outlet planes at the first / last station, symmetry planes (quarter)."""
    p = {**DUCT_DEFAULTS, **(settings or {})}
    profile = np.asarray(profile, dtype=float)
    radii = np.interp(stations, profile[:, 0], profile[:, 1])
    geometry = shapes.Geometry()
    geometry.add(p["wall"], shapes.Revolved(profile), p["wall_patch"], "wall")
    geometry.add(p["inlet"], shapes.Plane((stations[0], 0, 0), (1, 0, 0)), p["inlet_patch"], "inlet")
    geometry.add(p["outlet"], shapes.Plane((stations[-1], 0, 0), (1, 0, 0)), p["outlet_patch"], "outlet")
    geometry.add(p["symmetry_y"], shapes.Plane((0, 0, 0), (0, 1, 0)), "symmetry", "symmetry")
    geometry.add(p["symmetry_z"], shapes.Plane((0, 0, 0), (0, 0, 1)), "symmetry", "symmetry")
    blocking = Blocking(3)
    duct_butterfly(blocking, op="t", **{**(settings or {}), "stations": list(stations), "radii": radii.tolist()})
    return blocking, geometry


TEMPLATES = {"sphere_ogrid": sphere_blocks, "duct_butterfly": duct_butterfly, "cone_ogrid": cone_blocks,
             "wing_cgrid": wing_blocks}


def apply(blocking, name, settings, op=None):
    """Run a template by name on a blocking (the "template" operation of the blocking history)."""
    if name not in TEMPLATES:
        raise ValueError(f"unknown blocking template '{name}'; there are: {', '.join(sorted(TEMPLATES))}")
    return TEMPLATES[name](blocking, op=op, **settings)
