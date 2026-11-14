# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Decisions of the Results view that need no window (no Qt, no VTK), so they are tested directly.

2D and 3D results share one Scene. In 2D the whole mesh is coloured; a 3D picture is made of surfaces (the ticked
boundaries and the project's visible planes, iso-surfaces and clips): see prepare_3d() at the end of this file.

A Scene is everything that defines one picture of a result: the field, how it is coloured (smooth from node
values, flat per cell, banded), contour lines, colour map and range, overlays (mesh edges, boundaries), vectors,
streamlines, mirror / 3D revolve, and the camera. Scenes are saved in the project (key `scenes`) and restored with
one click. prepare() turns a Scene and a post.Solution into plain arrays in the user's display units; the VTK view
(gui/flow_view.py) only draws them.
"""

import math
import dataclasses
from dataclasses import dataclass

import numpy as np

from aeroflowsim.post.fields import FieldError, available_fields, field_info, field_values, node_values

SMOOTH, FLAT, BANDED = "Smooth (node values)", "Cell values", "Banded"
COLOURINGS = (SMOOTH, FLAT, BANDED)
RANGE_AUTO, RANGE_TYPED, RANGE_SNAPSHOTS, RANGE_CLIP = ("Automatic", "Typed", "Over all snapshots",
                                                       "Automatic, clip 1 % at each end")
RANGE_GLOBAL = "Whole domain"     # 3D: the range of the field over every cell, not only over the surfaces drawn
RANGE_MODES = (RANGE_AUTO, RANGE_TYPED, RANGE_SNAPSHOTS, RANGE_CLIP, RANGE_GLOBAL)
BAR_POSITIONS = ("Bottom", "Right", "Hidden")
VECTOR_FIELDS = {"velocity": ("u", "v", "Velocity", "m/s"), "grad_p": (None, None, "Pressure gradient", "Pa/m"),
                 "grad_rho": (None, None, "Density gradient", "kg/m⁴")}
LAYOUTS = {"Single view": 1, "Two views": 2, "Four views": 4}


@dataclass
class Scene:
    """One picture of a 2D result (stored in the project as a dict)."""

    field: str = "M"
    colouring: str = SMOOTH
    n_bands: int = 12
    contour_lines: bool = False
    n_levels: int = 12
    levels: list = dataclasses.field(default_factory=list)   # typed levels [display units]; empty = n_levels evenly spaced
    line_labels: bool = False
    cmap: str = "turbo"
    range_mode: str = RANGE_AUTO
    vmin: float | None = None                     # typed range [display units]
    vmax: float | None = None
    log_scale: bool = False
    bar_position: str = "Bottom"
    bar_format: str = "%.4g"
    edges: bool = False
    boundaries: bool = True
    vectors: bool = False
    vector_field: str = "velocity"
    vector_scale: float = 1.0                     # x the automatic arrow length
    vector_skip: int = 1                          # draw every n-th cell (uniform density: cells chosen on a grid)
    vector_uniform: bool = True
    vector_colour_by: str = ""                    # "" = one colour, else a field name
    vector_fixed_length: bool = False
    streamlines: bool = False
    stream_seeds: str = ""                        # surface name (line / rake) whose points seed the streamlines
    stream_points: list = dataclasses.field(default_factory=list)   # clicked seed points [m]
    stream_n: int = 20                            # seeds along a line surface
    stream_colour_by: str = ""
    stream_arrows: bool = True
    mirror: bool = False
    revolve: bool = False                         # 3D surface of revolution (axisymmetric results)
    revolve_angle: float = 270.0                  # [deg]
    camera: list = dataclasses.field(default_factory=list)    # VTK camera position [(position), (focal point), (view up)]
    # 3D results only (ignored in 2D)
    patches: list | None = None                   # boundaries coloured by the field; None = the walls
    opacity: float = 1.0                          # of those boundaries (1 = solid; less: see the planes inside)
    stream_radius: float = 0.0                    # [m] a point surface seeds stream_n points within this radius

    def to_dict(self) -> dict:
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in self.__dict__.items()}

    @classmethod
    def from_dict(cls, d) -> "Scene":
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in dict(d or {}).items() if k in known})


def default_scenes(kind) -> dict:
    """The standard scenes of a template kind (shown in the report and offered in the view)."""
    out = {"Mach number": Scene("M"), "Pressure": Scene("p", cmap="viridis")}
    if kind == "external":
        out["Pressure coefficient"] = Scene("Cp", cmap="coolwarm", contour_lines=True)
    out["Numerical schlieren"] = Scene("schlieren", cmap="gray", colouring=FLAT)
    return out


def field_choices(sol) -> list:
    """[(label shown, field name)] grouped as in the field list of the view."""
    out = []
    for info in available_fields(sol):
        out.append((f"{info.label}" + (f"  ({info.group})" if info.group not in ("Flow",) else ""), info.name))
    return out


def display_values(values, unit, prefs):
    """(values in the display unit, unit label) for the user's unit preferences."""
    if prefs is not None and prefs.unit_for(unit) is not None:
        conv = prefs.unit_for(unit)
        return np.asarray(conv.from_si(np.asarray(values, dtype=float))), conv.name
    return np.asarray(values, dtype=float), unit


def to_display_number(value, unit, prefs):
    v, _ = display_values(np.array([value]), unit, prefs)
    return float(v[0])


def colour_range(values, scene, other_values=()):
    """(vmin, vmax) of the colour bar [display units] for the scene's range mode; other_values: the same field of
    the snapshots (range over all snapshots)."""
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return 0.0, 1.0
    if scene.range_mode == RANGE_TYPED and scene.vmin is not None and scene.vmax is not None and scene.vmax > scene.vmin:
        return float(scene.vmin), float(scene.vmax)
    if scene.range_mode == RANGE_SNAPSHOTS and len(other_values):
        allv = np.concatenate([v] + [np.asarray(o, dtype=float)[np.isfinite(o)] for o in other_values])
        return float(allv.min()), float(allv.max())
    if scene.range_mode == RANGE_CLIP:
        return float(np.percentile(v, 1.0)), float(np.percentile(v, 99.0))
    lo, hi = float(v.min()), float(v.max())
    if hi <= lo:
        hi = lo + max(abs(lo), 1.0) * 1e-6
    return lo, hi


def contour_levels(scene, vmin, vmax) -> np.ndarray:
    """Contour-line levels [display units]: the typed ones inside the range, or n_levels evenly (or log) spaced
    strictly inside (vmin, vmax)."""
    if scene.levels:
        return np.array(sorted(float(x) for x in scene.levels if vmin <= float(x) <= vmax))
    n = max(int(scene.n_levels), 1)
    if scene.log_scale and vmin > 0:
        return np.logspace(math.log10(vmin), math.log10(vmax), n + 2)[1:-1]
    return np.linspace(vmin, vmax, n + 2)[1:-1]


def scene_problem(sol, scene) -> str:
    """'' if the scene can be drawn on this solution, else why not (plain words)."""
    try:
        field_info(sol, scene.field)
    except FieldError as exc:
        return str(exc)
    if scene.revolve and not sol.axisymmetric:
        return "The 3D revolved view is for axisymmetric results only."
    if sol.mesh.dim == 3 and scene.patches is not None:
        missing = sorted(set(scene.patches) - {p.name for p in sol.mesh.patches})
        if missing:
            return (f"This scene shows the boundaries {', '.join(missing)}, which the mesh no longer has: "
                    "tick the boundaries to show in the Display tab.")
    if scene.log_scale:
        v = field_values(sol, scene.field)
        if np.nanmin(v) <= 0:
            return f"A log scale needs positive values; {scene.field} reaches {float(np.nanmin(v)):.3g}."
    return ""


@dataclass
class SceneData:
    """What the view draws, in display units."""

    cell: np.ndarray            # (C,) values per cell
    node: np.ndarray            # (N,) values per node
    unit: str
    label: str
    vmin: float
    vmax: float
    levels: np.ndarray
    vectors: np.ndarray | None = None      # (C, 3) vector per cell (display units) or None
    vector_colour: np.ndarray | None = None
    vector_cells: np.ndarray | None = None
    node_velocity: np.ndarray | None = None   # (N, 3) for streamlines [m/s]
    seeds: np.ndarray | None = None           # (k, 3) streamline seeds [m]
    stream_colour_node: np.ndarray | None = None
    title: str = ""


def _uniform_cells(sol, target):
    """About `target` cells spread evenly over the domain (one per square of a grid): uniform arrow density."""
    c = sol.geom.cell_centres[:, :2]
    lo, hi = c.min(axis=0), c.max(axis=0)
    span = np.maximum(hi - lo, 1e-12)
    n = max(int(math.sqrt(target * span[0] / span[1])), 1), max(int(math.sqrt(target * span[1] / span[0])), 1)
    ij = np.floor((c - lo) / span * np.array(n)).astype(int).clip(0, np.array(n) - 1)
    key = ij[:, 0] * (n[1] + 1) + ij[:, 1]
    _, first = np.unique(key, return_index=True)
    return np.sort(first)


def prepare(sol, scene, prefs=None, snapshots=(), seed_surfaces=None, shown=()):
    """All arrays of a scene. snapshots: other Solutions on the same mesh for the "over all snapshots" range;
    seed_surfaces: {name: Surface} for streamline seeds. shown: the Surfaces drawn (3D results: see prepare_3d)."""
    if sol.mesh.dim == 3:
        return prepare_3d(sol, scene, prefs, snapshots, seed_surfaces, shown)
    info = field_info(sol, scene.field)
    cell, unit = display_values(field_values(sol, scene.field), info.unit, prefs)
    node, _ = display_values(node_values(sol, scene.field), info.unit, prefs)
    others = []
    for s in snapshots:
        try:
            others.append(display_values(field_values(s, scene.field), info.unit, prefs)[0])
        except FieldError:
            pass
    shown = cell if scene.colouring == FLAT else node
    vmin, vmax = colour_range(shown, scene, others)
    levels = contour_levels(scene, vmin, vmax)
    data = SceneData(cell, node, unit, info.label, vmin, vmax, levels,
                     title=f"{info.label} [{unit}]" if unit and unit != "-" else info.label)
    if scene.vectors:
        cells = _uniform_cells(sol, 1500 / max(scene.vector_skip, 1)) if scene.vector_uniform \
            else np.arange(sol.mesh.n_cells)[::max(scene.vector_skip, 1)]
        if scene.vector_field == "velocity":
            vec = np.column_stack([sol.fields["u"], sol.fields["v"], np.zeros(sol.mesh.n_cells)])
        else:
            from aeroflowsim.post.sampling import field_gradient
            g = field_gradient(sol, "p" if scene.vector_field == "grad_p" else "rho")
            vec = np.column_stack([g[0], g[1], np.zeros(sol.mesh.n_cells)])
        data.vectors = vec
        data.vector_cells = cells
        if scene.vector_colour_by:
            ci = field_info(sol, scene.vector_colour_by)
            data.vector_colour = display_values(field_values(sol, scene.vector_colour_by), ci.unit, prefs)[0]
    if scene.streamlines:
        u, v = node_values(sol, "u"), node_values(sol, "v")
        data.node_velocity = np.column_stack([u, v, np.zeros_like(u)])
        seeds = [list(p) + [0.0] for p in scene.stream_points]
        if scene.stream_seeds and seed_surfaces and scene.stream_seeds in seed_surfaces:
            s = seed_surfaces[scene.stream_seeds]
            if s.type in ("line", "rake", "x_line", "y_line"):
                if s.type in ("line", "rake"):
                    a, b = np.array(s.start), np.array(s.end)
                else:
                    from aeroflowsim.post.surfaces import evaluate_surface
                    d = evaluate_surface(sol, s)
                    a, b = (d.a[0], d.b[-1]) if d.n else (np.zeros(2), np.zeros(2))
                n = s.n_points if s.type == "rake" else scene.stream_n
                for t in np.linspace(0.02, 0.98, max(n, 1)):
                    p = a + t * (b - a)
                    seeds.append([float(p[0]), float(p[1]), 0.0])
            elif s.type == "point":
                seeds.append([s.start[0], s.start[1], 0.0])
        data.seeds = np.array(seeds) if seeds else None
        if scene.stream_colour_by:
            ci = field_info(sol, scene.stream_colour_by)
            data.stream_colour_node = display_values(node_values(sol, scene.stream_colour_by), ci.unit, prefs)[0]
    return data


def histogram(sol, name, bins=40, weighted=False, prefs=None):
    """(counts, edges, stats) of a field: cell count or volume-weighted fraction per bin; stats {min, mean, max}
    (mean volume-weighted) in display units."""
    info = field_info(sol, name)
    v, unit = display_values(field_values(sol, name), info.unit, prefs)
    V = sol.geom.volumes
    w = V / V.sum() if weighted else None
    counts, edges = np.histogram(v, bins=bins, weights=w)
    stats = {"min": float(v.min()), "mean": float(np.sum(v * V) / V.sum()), "max": float(v.max()), "unit": unit}
    return counts, edges, stats


def probe_rows(sol, xy, prefs=None, names=("rho", "u", "v", "w", "p", "T", "M", "p0", "T0", "Cp")):
    """[(label, value text, unit)] of the fields at a point (linear reconstruction in the containing cell). xy: the
    point (x, y), or (x, y, z) of a 3D result."""
    from aeroflowsim.gui.logic import readable
    from aeroflowsim.post.sampling import locate, values_at
    cell = locate(sol, np.array([xy]))
    if cell[0] < 0:
        return [("Point", "outside the mesh", "")]
    rows = [("Cell", str(int(cell[0])), "")]
    for n in names:
        try:
            info = field_info(sol, n)
        except FieldError:
            continue
        value = float(values_at(sol, n, np.array([xy]), cell)[0])
        rows.append((info.label, *readable(value, info.unit, digits=6, prefs=prefs)))
    return rows


def hover_text(sol, scene, xy, prefs=None) -> str:
    """Tooltip text: the shown field's value at the point (x, y) - 3D: (x, y, z) - or '' outside the mesh."""
    from aeroflowsim.post.sampling import CELL, LINEAR, values_at
    info = field_info(sol, scene.field)
    v = float(values_at(sol, scene.field, np.array([xy]), mode=CELL if scene.colouring == FLAT else LINEAR)[0])
    if not math.isfinite(v):
        return ""
    shown, unit = display_values(np.array([v]), info.unit, prefs)
    return f"{info.label}: {shown[0]:.5g} {unit}"


# ---- 3D results (3D Results workspace stage) -----------------------------------------------------------------
# A 3D picture is made of SURFACES coloured by the field: the ticked boundaries and every visible named plane,
# iso-surface and clip of the project (post/surfaces3d.py). prepare_3d() turns them into plain arrays; the view only
# draws them (gui/flow_view.py).

@dataclass
class Part:
    """One coloured surface of a 3D scene."""

    name: str
    kind: str                   # "boundary", "plane", "iso" or "clip"
    points: np.ndarray          # (P, 3) [m]
    triangles: np.ndarray       # (T, 3)
    node: np.ndarray            # (P,) the field at the points [display units]
    cell: np.ndarray            # (T,) the cell value behind every triangle [display units]
    edges: np.ndarray           # (m, 2) point pairs: the mesh edges on the surface
    opacity: float = 1.0


@dataclass
class SceneData3D:
    """What the view draws of a 3D scene, in display units."""

    parts: list
    unit: str
    label: str
    vmin: float
    vmax: float
    levels: np.ndarray
    title: str = ""
    outline: list = dataclasses.field(default_factory=list)        # [(patch type, points (k, 3), segments (m, 2))]
    markers: list = dataclasses.field(default_factory=list)        # [("line", a (n, 3), b (n, 3)) | ("points", p)]
    arrows: tuple | None = None                                    # (points (n, 3), vectors (n, 3), colour or None)
    streamlines: list = dataclasses.field(default_factory=list)    # [(points (n, 3), colour (n,) or None)]
    mirrors: list = dataclasses.field(default_factory=list)        # [(point (3,), unit normal (3,))] symmetry planes
    three_d: bool = True

    @property
    def n_triangles(self) -> int:
        return int(sum(len(p.triangles) for p in self.parts))


def default_patches(sol) -> list:
    """Names of the boundaries a new 3D scene shows: the walls (every boundary if the mesh has no wall)."""
    walls = [p.name for p in sol.mesh.patches if p.type == "wall"]
    return walls or [p.name for p in sol.mesh.patches]


def shown_patches(sol, scene) -> list:
    """The scene's boundaries that exist on this mesh (a scene saved before a re-mesh may name others)."""
    names = {p.name for p in sol.mesh.patches}
    return default_patches(sol) if scene.patches is None else [n for n in scene.patches if n in names]


def patch_outlines(sol) -> list:
    """[(patch type, points (k, 3), segments (m, 2))]: the rim of every boundary (the face edges that belong to one
    face of that boundary only), so the shape of the domain shows as lines. Cached on the solution."""
    if "_outlines" in sol._cache:
        return sol._cache["_outlines"]
    mesh, out = sol.mesh, []
    for patch in mesh.patches:
        fn = mesh.face_nodes[patch.start:patch.start + patch.count]
        k = (fn >= 0).sum(axis=1)
        a, b = [], []
        for i in range(fn.shape[1]):
            use = i < k
            a.append(fn[use, i])
            b.append(np.where(i + 1 < k, fn[:, (i + 1) % fn.shape[1]], fn[:, 0])[use])
        a, b = np.concatenate(a), np.concatenate(b)
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        key, first, counts = np.unique(lo * (len(mesh.nodes) + 1) + hi, return_index=True, return_counts=True)
        rim = first[counts == 1]
        if len(rim):
            used, inverse = np.unique(np.column_stack([lo[rim], hi[rim]]), return_inverse=True)
            out.append((patch.type, mesh.nodes[used, :3], inverse.reshape(-1, 2)))
    sol._cache["_outlines"] = out
    return out


def mirror_planes(sol) -> list:
    """[(point, unit normal)] of the flat symmetry boundaries: the picture is reflected about each of them, so a
    half or quarter domain is seen whole."""
    g, out = sol.geom, []
    for patch in sol.mesh.patches:
        if patch.type != "symmetry" or not patch.count:
            continue
        faces = np.arange(patch.start, patch.start + patch.count)
        n = g.normals[faces]
        # one boundary may hold several planes (a quarter domain: y = 0 and z = 0): group the faces by direction
        directions, group = np.unique(np.round(n, 6) + 0.0, axis=0, return_inverse=True)
        group = group.reshape(-1)
        for k, direction in enumerate(directions):
            centres = g.face_centres[faces[group == k]]
            offset = centres @ direction
            if len(directions) <= 3 and np.ptp(offset) < 1e-6 * max(float(np.ptp(sol.mesh.nodes, axis=0).max()), 1e-300):
                out.append((centres.mean(axis=0), direction / np.linalg.norm(direction)))     # flat: a mirror plane
    return out


def _thin(points, target) -> np.ndarray:
    """Indices of about `target` of the points, spread evenly in space (one per box of a regular grid)."""
    if len(points) <= target:
        return np.arange(len(points))
    lo = points.min(axis=0)
    span = np.maximum(np.ptp(points, axis=0), 1e-12)
    # a surface fills its bounding box only as a sheet: boxes of side h hold about (area / h^2) points
    extent = np.sort(span)[1:]                                     # the two larger sides
    h = math.sqrt(float(extent[0] * extent[1]) / max(target, 1))
    ijk = np.floor((points - lo) / h).astype(np.int64)
    n = ijk.max(axis=0) + 1
    _, first = np.unique((ijk[:, 0] * n[1] + ijk[:, 1]) * n[2] + ijk[:, 2], return_index=True)
    return np.sort(first)


def prepare_3d(sol, scene, prefs=None, snapshots=(), surfaces=None, shown=()) -> SceneData3D:
    """All arrays of a 3D scene. surfaces: {name: Surface} (streamline seeds); shown: the Surfaces drawn (the
    project's visible ones): planes, iso-surfaces and clips are coloured by the field, lines and points marked."""
    from aeroflowsim.post.surfaces import Surface, evaluate_surface
    info = field_info(sol, scene.field)
    cell, unit = display_values(field_values(sol, scene.field), info.unit, prefs)
    node, _ = display_values(node_values(sol, scene.field), info.unit, prefs)
    parts, markers = [], []

    def add(surface, kind, opacity=1.0):
        d = evaluate_surface(sol, surface)
        if d.n:
            parts.append(Part(surface.name, kind, d.points, d.triangles, d.values(node), cell[d.cells],
                              d.cell_edges() if scene.edges else np.zeros((0, 2), dtype=np.int64), opacity))

    patches = shown_patches(sol, scene)
    if patches:
        add(Surface.boundary(*patches, name="boundaries"), "boundary", float(min(max(scene.opacity, 0.05), 1.0)))
    for s in shown:
        if not s.visible or s.problem(sol):
            continue
        if s.type in ("plane", "iso", "clip", "boundary"):
            add(s, s.type)
        else:
            d = evaluate_surface(sol, s)
            if s.type == "point":
                markers.append(("points", d.seeds))
            elif d.n:
                markers.append(("line", d.a, d.b))
                if d.seeds is not None:
                    markers.append(("points", d.seeds))
    values = [(p.cell if scene.colouring == FLAT else p.node) for p in parts]
    if scene.range_mode == RANGE_GLOBAL or not values:
        values = [cell if scene.colouring == FLAT else node]
    others = []
    for snap in snapshots:
        try:
            others.append(display_values(field_values(snap, scene.field), info.unit, prefs)[0])
        except FieldError:
            pass
    vmin, vmax = colour_range(np.concatenate(values), scene, others)
    data = SceneData3D(parts, unit, info.label, vmin, vmax, contour_levels(scene, vmin, vmax),
                       title=f"{info.label} [{unit}]" if unit and unit != "-" else info.label, markers=markers)
    if scene.boundaries:
        data.outline = patch_outlines(sol)
    if scene.mirror:
        data.mirrors = mirror_planes(sol)
    if scene.vectors and parts:
        data.arrows = _arrows_3d(sol, scene, prefs, shown)
    if scene.streamlines:
        data.streamlines = _streamlines_3d(sol, scene, prefs, surfaces or {})
    return data


def _arrows_3d(sol, scene, prefs, shown=()):
    """Arrows on the drawn surfaces: at the centres of evenly thinned triangles, the vector of the cell behind."""
    from aeroflowsim.post.surfaces import Surface, evaluate_surface
    centres, cells = [], []
    drawn = [s for s in shown if s.visible and s.type in ("plane", "iso", "clip", "boundary") and not s.problem(sol)]
    for s in [Surface.boundary(*shown_patches(sol, scene), name="boundaries")] + drawn:
        if s.type == "boundary" and not s.patches:
            continue
        d = evaluate_surface(sol, s)
        if d.n and hasattr(d, "areas"):
            centres.append(d.centres)
            cells.append(d.cells)
    if not centres:
        return None
    centres, cells = np.vstack(centres), np.concatenate(cells)
    keep = _thin(centres, 1500 // max(int(scene.vector_skip), 1)) if scene.vector_uniform \
        else np.arange(len(cells))[::max(int(scene.vector_skip), 1)]
    centres, cells = centres[keep], cells[keep]
    if scene.vector_field == "velocity":
        vec = np.column_stack([sol.fields["u"], sol.fields["v"], sol.fields["w"]])[cells]
    else:
        from aeroflowsim.post.sampling import field_gradient
        vec = field_gradient(sol, "p" if scene.vector_field == "grad_p" else "rho")[:, cells].T
    colour = None
    if scene.vector_colour_by:
        ci = field_info(sol, scene.vector_colour_by)
        colour = display_values(field_values(sol, scene.vector_colour_by), ci.unit, prefs)[0][cells]
    return centres, vec, colour


def stream_seeds_3d(sol, scene, surfaces) -> np.ndarray:
    """(k, 3) seed points of a 3D scene's streamlines: the clicked points and the points of the seed surface."""
    from aeroflowsim.post.surfaces3d import p3, seed_points
    seeds = [p3(p)[None, :] for p in scene.stream_points]
    s = surfaces.get(scene.stream_seeds) if scene.stream_seeds else None
    if s is not None and not s.problem(sol):
        seeds.append(seed_points(sol, s, int(scene.stream_n), float(scene.stream_radius)))
    return np.vstack(seeds) if seeds else np.zeros((0, 3))


def _streamlines_3d(sol, scene, prefs, surfaces) -> list:
    from aeroflowsim.post.streamlines import line_values, trace
    seeds = stream_seeds_3d(sol, scene, surfaces)
    if not len(seeds):
        return []
    cache = sol._cache.setdefault("_streamlines", {})              # tracing is the slow part: keep it per seed set
    key = seeds.tobytes()
    if key not in cache:
        if len(cache) > 4:
            cache.clear()
        cache[key] = trace(sol, seeds)
    out = []
    for line in cache[key]:
        colour = None
        if scene.stream_colour_by:
            ci = field_info(sol, scene.stream_colour_by)
            colour = display_values(line_values(sol, scene.stream_colour_by, line), ci.unit, prefs)[0]
        out.append((line.points, colour))
    return out
