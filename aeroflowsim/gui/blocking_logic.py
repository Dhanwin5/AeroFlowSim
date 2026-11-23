# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The logic of the Blocking panel of the 3D geometry workspace, without any Qt (so it is tested without a window).

A blocking (aeroflowsim/blocking/) is a set of hexahedral blocks laid over the geometry; the mesher fills every block
with a structured grid. The blocking is stored as a history of small operations inside the geometry document
(document.blocking), so every edit here returns a NEW document and the window turns "old -> new" into one undoable
command, exactly like the geometry edits.

    TEMPLATES, suggest_template()  ready block layouts with the reason they fit (smart rule; applied only by the user)
    with_template()                the document with a template blocking (replaces an existing blocking)
    without_blocking()             the document without blocking (the mesh goes back to tetrahedra + prism layers)
    View                           the replayed blocking for drawing: wireframe edges with their state, vertices,
                                   picking of the nearest edge / vertex, the cell count and the checks
    with_split(), with_count(), with_law(), with_delete()   the edits, each one history operation
    edge_rows(), summary_rows()    texts for the Properties panel

Lengths in the texts are in mm (like the rest of the workspace); everything stored is in metres.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from aeroflowsim.blocking import spacing
from aeroflowsim.blocking.operations import TITLES
from aeroflowsim.geometry_model import FLUID

MM = 1e-3                   # one millimetre [m]
SHELL = "shell"             # name of the helper sphere of the O-grid shell (the bow shock sits inside it)

# edge states (colours of the wireframe): tied to the body / a boundary, inside the fluid, or a free outer edge
TIED, INNER, FREE, SELECTED = "tied", "inner", "free", "selected"

TEMPLATES = {
    "sphere_ogrid": {
        "title": "O-grid around a round body",
        "text": ("Six blocks wrap the body like the skin of a ball; every grid line leaves the wall at right angles, "
                 "and a shell of blocks round the body holds the bow shock in shock-aligned cells. Best for spheres, "
                 "capsules and blunt noses in a free stream."),
    },
}


# =============================================================================================
# Templates (smart rule: which layout fits this geometry, with the numbers it would use)
# =============================================================================================
@dataclass
class Suggestion:
    name: str                       # template name (TEMPLATES)
    settings: dict                  # template settings [m]
    shell_radius: float             # radius of the shell split [m]
    n_shell: int                    # cells across the inner shell (body to shell)
    n_outer: int                    # cells from the shell to the far field
    reasons: list = field(default_factory=list)


def _wall_faces(built):
    return [f for f, b in built.names.items() if b.type == "wall" and f in set(built.boundary_faces())]


SHOCK_MARGIN = 1.4       # the shell lies this many stand-off distances from the wall (40 % beyond the shock) [-]


def shock_standoff(mach, radius):
    """Estimated bow-shock stand-off distance of a sphere [m] on the stagnation line (Billig 1967:
    Delta / R = 0.143 exp(3.24 / M^2), a fit to experiments, within a few % of inviscid theory above Mach 2); None
    for subsonic flow (no shock)."""
    if mach is None or mach <= 1.0:
        return None
    return 0.143 * math.exp(3.24 / mach**2) * radius


def suggest_template(built, level="medium", mach=None) -> Suggestion:
    """The O-grid template for the round body of a 3D geometry, with reasons; ValueError in plain words when the
    geometry does not suit it (no wall, or a body that is not roughly as wide as it is long).

    The body's centre and radius come from its wall faces; a side of the domain that runs through the body (a
    symmetry plane of a half or quarter domain) is recognised because the wall touches it. level: "coarse",
    "medium" or "fine" (the cell numbers of the blocked sphere study, tools/blocked_sphere_study.py). mach: the
    free-stream Mach number (if known): the shell of shock-aligned cells is placed outside the estimated bow shock."""
    if built is None or built.empty:
        raise ValueError("There is no geometry yet: add a body and an enclosure first.")
    walls = _wall_faces(built)
    if not walls:
        raise ValueError("The geometry has no wall to wrap the blocks around: name the body's faces as a wall.")
    if not built.bodies_with_role(FLUID):
        raise ValueError("The geometry has no fluid region: add an enclosure round the body first.")
    pts = np.vstack([built.faces[f].box.reshape(2, 3) for f in walls if built.faces[f].box is not None])
    lo_b, hi_b = pts.min(axis=0), pts.max(axis=0)
    box = built.bbox()
    lo, hi = np.array(box[:3]), np.array(box[3:])
    size = float(np.linalg.norm(hi - lo))
    tol = 1e-6 * size
    centre = 0.5 * (lo_b + hi_b)
    centre[np.abs(centre) < tol] = 0.0
    radius = 0.5 * float(hi_b[0] - lo_b[0])            # the extent along the flow (x) is never cut by a symmetry plane
    reasons = []
    for axis, name in ((1, "y"), (2, "z")):
        if abs(lo_b[axis] - lo[axis]) < tol:            # the wall touches the low side: that side is a symmetry plane
            plane = 0.0 if abs(lo[axis]) < tol else lo[axis]   # (OpenCASCADE boxes are padded by ~1e-7 m)
            centre[axis] = lo[axis] = plane
            reasons.append(f"The {name} = {lo[axis] / MM:.4g} mm side cuts through the body, so it is treated as a "
                           f"symmetry plane the blocks pass through.")
    extent = np.where(np.abs(lo_b - lo) < tol, (hi_b - centre), 0.5 * (hi_b - lo_b))
    if np.max(extent) > 1.25 * np.min(extent[extent > 0]):
        raise ValueError("The body is much longer in one direction than another; the O-grid around a round body "
                         "fits spheres and blunt bodies. Use the tetrahedral mesh (no blocking) for this shape.")
    radius = float(np.max(extent))
    if np.any(hi - centre <= 1.5 * radius) or lo[0] >= centre[0] - 1.5 * radius:
        raise ValueError("The enclosure is too close to the body for a shell of blocks: make it at least two body "
                         "radii away on every side.")
    n_around, n_shell, n_outer = {"coarse": (12, 28, 20), "medium": (18, 42, 30), "fine": (27, 63, 45)}[level]
    delta = shock_standoff(mach, radius)
    shell = max(1.5 * radius, radius + SHOCK_MARGIN * delta) if delta else 1.5 * radius
    upstream = centre[0] - lo[0]
    if shell >= 0.8 * min(upstream, *(hi - centre)):
        raise ValueError(f"At Mach {mach:g} the bow shock stands about {delta / MM:.3g} mm in front of the body, so "
                         f"the shell of blocks must reach {shell / MM:.3g} mm from the centre: make the enclosure at "
                         f"least {1.25 * shell / MM:.3g} mm away from the centre on every side (or use the "
                         f"tetrahedral mesh).")
    if delta:
        shock_text = (f"At Mach {mach:g} the bow shock stands about {delta / MM:.3g} mm ({delta / radius:.2f} radii) "
                      f"in front of the body on the stagnation line (Billig's estimate). A shell at "
                      f"{shell / radius:.2f} radii ({shell / MM:.4g} mm) holds it with a margin")
    else:
        shock_text = (f"A shell at 1.5 radii ({shell / MM:.4g} mm) holds the bow shock of a supersonic run (at "
                      f"about 1.2 radii for Mach 2 and above; Mach number not known here)" if mach is None else
                      f"Subsonic flow (Mach {mach:g}): no bow shock; a shell at 1.5 radii ({shell / MM:.4g} mm) "
                      f"keeps the cells near the body fine")
    reasons += [
        f"Body radius {radius / MM:.4g} mm at ({', '.join(f'{c / MM:.4g}' for c in centre)}) mm.",
        f"{shock_text}, in {n_shell} evenly spaced cells, so the shock lies in shock-aligned cells.",
        f"{n_outer} cells from the shell to the far field, growing smoothly from the shell's cell size.",
        f"{n_around} cells along a quarter of the body's circumference ({level} level of the blocked sphere study).",
    ]
    settings = {"radius": radius, "centre": [float(c) for c in centre], "box": [lo.tolist(), hi.tolist()],
                "far_radius": size, "n_around": n_around, "n_radial": n_shell + n_outer}
    return Suggestion("sphere_ogrid", settings, shell, n_shell, n_outer, reasons)


def _radial_edge(blocking, centre, radius):
    """(inner vertex, outer vertex) of one radial edge of the sphere O-grid."""
    c = np.asarray(centre, dtype=float)
    for a, b in blocking.edges():
        ra, rb = (float(np.linalg.norm(blocking.vertices[v] - c)) for v in (a, b))
        if abs(ra - radius) < 1e-9 * radius and rb > 1.01 * radius:
            return a, b
        if abs(rb - radius) < 1e-9 * radius and ra > 1.01 * radius:
            return b, a
    raise ValueError("the O-grid has no edge from the body outwards")


def with_template(document, suggestion: Suggestion):
    """A new document whose blocking is the suggested template: the O-grid, every outer face tied to the nearest
    CAD face (so it takes that face's boundary name), and the shell split tied to its helper sphere with the cell
    counts and spacing of the suggestion. An existing blocking is replaced."""
    from aeroflowsim.blocking.operations import BlockingHistory
    new = document.copy()
    history = BlockingHistory(dim=3)
    s = suggestion.settings
    history.add("template", name=suggestion.name, settings=s)
    history.add("auto_associate", replace=True)
    if suggestion.name != "sphere_ogrid":
        new.blocking = history
        return new
    blocking, messages, failed = history.replay()
    if failed:
        raise ValueError(" ".join(t for _, t in messages))
    inner, outer = _radial_edge(blocking, s["centre"], s["radius"])
    d = np.linalg.norm(blocking.vertices[outer] - np.asarray(s["centre"]))
    fraction = (suggestion.shell_radius - s["radius"]) / (d - s["radius"])
    history.add("helper", name=SHELL, spec={"shape": "sphere", "centre": s["centre"], "radius": suggestion.shell_radius})
    split = history.add("split", edge=[inner, outer], fraction=float(fraction), onto=SHELL)
    blocking, messages, failed = history.replay()
    if failed:
        raise ValueError(" ".join(t for _, t in messages))
    mid = next(v for v in blocking.vertices if v.startswith(split["id"] + ".") and
               {tuple(sorted((inner, v))), tuple(sorted((v, outer)))} <= set(blocking.edges()))
    history.add("count", edge=[inner, mid], n=suggestion.n_shell)
    history.add("count", edge=[mid, outer], n=suggestion.n_outer)
    history.add("law", edge=[mid, outer], law={"kind": "geometric",
                                               "h1": (suggestion.shell_radius - s["radius"]) / suggestion.n_shell})
    new.blocking = history
    return new


def without_blocking(document):
    """A new document with no blocking (meshes go back to tetrahedra + prism layers)."""
    from aeroflowsim.blocking.operations import BlockingHistory
    new = document.copy()
    new.blocking = BlockingHistory(dim=document.dimension)
    return new


# =============================================================================================
# Edits (each one history operation; return a NEW document)
# =============================================================================================
def _edit(document, kind, **settings):
    new = document.copy()
    new.blocking = document.blocking.copy()
    new.blocking.add(kind, **settings)
    blocking, messages, failed = new.blocking.replay()
    if failed:
        raise ValueError(" ".join(t for level, t in messages if level == "error"))
    return new


def with_split(document, edge, fraction=0.5):
    """Split the blocks crossed by the edge (and its parallel edges) at `fraction` of its length from edge[0]."""
    return _edit(document, "split", edge=list(edge), fraction=float(fraction))


def with_count(document, edge, n):
    """n cells along the edge and every edge linked to it (parallel edges must agree)."""
    if int(n) < 1:
        raise ValueError("an edge needs at least one cell")
    return _edit(document, "count", edge=list(edge), n=int(n))


def with_law(document, edge, law):
    """The spacing law of the edge (spacing.py), starting at edge[0]; None = uniform. Linked edges follow."""
    if law is not None:
        spacing.check_law(law)
    return _edit(document, "law", edge=list(edge), law=law, linked=True)


def with_delete(document, blocks):
    """Delete blocks (for example the ones inside a solid body)."""
    if not blocks:
        raise ValueError("select a block to delete")
    return _edit(document, "delete", blocks=sorted(blocks))


# =============================================================================================
# The replayed blocking for drawing and picking
# =============================================================================================
class View:
    """The blocking of a document as the view needs it (replayed without the CAD: the vertices are where the
    operations put them; the mesher later projects edge and face nodes onto the tied surfaces)."""

    def __init__(self, document):
        self.document = document
        self.blocking, messages, self.failed = document.blocking.replay()
        # without the CAD the automatic ties cannot be redone here; the mesher does them (not a problem to show)
        self.messages = [(level, text) for level, text in messages if "geometry is not available" not in text]
        b = self.blocking
        self.vertex_ids = sorted(b.vertices)
        self.points = np.array([b.vertices[v] for v in self.vertex_ids]).reshape(-1, 3)
        index = {v: i for i, v in enumerate(self.vertex_ids)}
        self.edges = b.edges()
        self.lines = np.array([[index[a], index[c]] for a, c in self.edges], dtype=int).reshape(-1, 2)
        tied_edges, outer_edges = set(), set()
        boundary = b.boundary_sides()
        for key in b.sides():
            ring = list(b.side_vertices(key))
            ring_edges = {tuple(sorted((ring[i], ring[(i + 1) % len(ring)]))) for i in range(len(ring))}
            if key in boundary:
                outer_edges |= ring_edges
            if b.side_assoc.get(key, {}).get("surface"):
                tied_edges |= ring_edges
        self.states = [TIED if e in tied_edges else FREE if e in outer_edges else INNER for e in self.edges]

    @property
    def empty(self) -> bool:
        return not self.blocking.blocks

    def cell_count(self) -> int:
        return int(self.blocking.cell_count()) if self.blocking.blocks else 0

    def nearest_edge(self, point, ray=None) -> tuple:
        """The edge (a, b) nearest to a picked point [m] (distance to the segment), or None."""
        if not self.edges:
            return None
        p = np.asarray(point, dtype=float)
        a, c = self.points[self.lines[:, 0]], self.points[self.lines[:, 1]]
        d = c - a
        t = np.clip(np.einsum("ij,ij->i", p - a, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-300), 0.0, 1.0)
        dist = np.linalg.norm(a + t[:, None] * d - p, axis=1)
        return self.edges[int(np.argmin(dist))]

    def blocks_at(self, point) -> list:
        """Ids of the blocks whose corner box contains the point (picking a block)."""
        p = np.asarray(point, dtype=float)
        out = []
        for block, ids in self.blocking.blocks.items():
            corners = np.array([self.blocking.vertices[v] for v in ids])
            if np.all(p >= corners.min(axis=0) - 1e-12) and np.all(p <= corners.max(axis=0) + 1e-12):
                out.append(block)
        return sorted(out)

    def check_rows(self) -> list:
        """[(level, text)]: replay messages, then the blocking's own checks (folded blocks, linked counts)."""
        rows = list(self.messages)
        if self.blocking.blocks:
            rows += self.blocking.check()
        sag = sagging_faces(self.document, self.blocking)
        if sag:
            worst = max(sag, key=lambda item: item[1] / item[2])
            rows.append(("warning", f"{len(sag)} inner block face(s) lie on a sphere round the body but are flat: "
                                    f"the worst sags by {worst[1] / MM:.3g} mm ({100 * worst[1] / worst[2]:.0f} % of "
                                    "its size) and pulls the cells with it. Split that shell again with Split here, "
                                    "which ties the new faces to a sphere by itself."))
        free = sum(1 for s in self.states if s == FREE)
        if free:
            rows.append(("warning", f"{free} outer block edge(s) belong to faces that are not tied to any surface: "
                                    "their cells keep straight block faces there."))
        return rows

    def edge_rows(self, edge) -> list:
        """(label, value) rows of one edge for the Properties panel."""
        b = self.blocking
        a, c = edge
        length = float(np.linalg.norm(b.vertices[a] - b.vertices[c]))
        n = b.count(a, c)
        record = b.laws.get(tuple(sorted(edge)))
        rows = [("Edge", f"{a} - {c}"), ("Length (straight)", f"{length / MM:.4g} mm"), ("Cells", str(n)),
                ("Linked edges", str(len(b.edge_class(a, c))))]
        if record is None:
            rows.append(("Spacing", "uniform"))
        else:
            info = spacing.describe(record["law"], n, length)
            rows.append(("Spacing", f"{record['law']['kind']} from {record['start']}"))
            for key, value in info.items():
                if isinstance(value, float):
                    rows.append((key.replace("_", " "), f"{value:.4g}"))
        return rows

    def summary_rows(self) -> list:
        b = self.blocking
        tied = sum(1 for k in b.boundary_sides() if b.side_assoc.get(k, {}).get("surface"))
        return [("Blocks", str(len(b.blocks))), ("Cells", f"{self.cell_count():,}"),
                ("Outer faces tied", f"{tied} of {len(b.boundary_sides())}"),
                ("Helper surfaces", ", ".join(sorted(b.helpers)) or "none")]


def history_rows(document) -> list:
    """(id, title) of every blocking operation, for the list in the panel."""
    return [(op["id"], TITLES[op["type"]]) for op in document.blocking.operations]


def law_from_inputs(kind, first_mm=None, last_mm=None, ratio=None):
    """A spacing law dict from the panel's fields (lengths in mm); None for uniform."""
    if kind == "uniform":
        return None
    law = {"kind": kind}
    if first_mm:
        law["h1"] = float(first_mm) * MM
    if last_mm:
        law["h2"] = float(last_mm) * MM
    if ratio and kind == "geometric" and not first_mm:
        law["ratio"] = float(ratio)
    spacing.check_law(law)
    return law


def stale_template(document, built, mach=None) -> str:
    """A plain-word message when the geometry changed after the template blocking was made (another body size, a
    moved enclosure), or "" when it still fits. The blocks are kept (the user's edits are not thrown away); the
    message offers to remake them."""
    ops = [op for op in document.blocking.operations if op["type"] == "template" and not op["suppressed"]]
    if not ops or built is None or built.empty:
        return ""
    try:
        fresh = suggest(built, "medium", mach)
    except ValueError as error:
        return f"The blocks no longer fit the geometry: {error}"
    old = ops[0]["settings"]
    if fresh.name != ops[0]["name"]:
        return "The geometry is now of another kind (a body in a free stream or a duct): remake the blocks."
    now = fresh.settings
    if fresh.name == "wing_cgrid":
        scale = max(float(np.linalg.norm(np.subtract(*now["box"]))), 1e-300)

        def flat(st):
            return np.array([st["y"]] + [x for k in ("le", "te", "up", "lo") for x in st[k]])
        same = all(k in old for k in ("root", "tip", "box")) and \
            np.abs(flat(now["root"]) - flat(old["root"])).max() < 1e-6 * scale and \
            np.abs(flat(now["tip"]) - flat(old["tip"])).max() < 1e-6 * scale and \
            np.abs(np.subtract(now["box"], old["box"])).max() < 1e-6 * scale
        return "" if same else "The geometry changed after the blocks were made (wing or enclosure): remake the blocks."
    if fresh.name == "cone_ogrid":
        scale = max(float(np.linalg.norm(np.subtract(*now["box"]))), 1e-300)
        same = all(abs(now[k] - old.get(k, now[k])) < 1e-6 * scale for k in ("length", "radius", "apex_x")) and \
            np.abs(np.subtract(now["box"], old.get("box", now["box"]))).max() < 1e-6 * scale
        return "" if same else ("The geometry changed after the blocks were made (cone or enclosure size): remake the "
                                "blocks.")
    if fresh.name == "duct_butterfly":
        same = (len(now["stations"]) == len(old["stations"]) and
                np.allclose(now["stations"], old["stations"], atol=1e-6 * max(map(abs, now["stations"] + [1e-3]))) and
                np.allclose(now["radii"], old["radii"], rtol=1e-6))
        return "" if same else ("The geometry changed after the blocks were made (contour or length): remake the "
                                "blocks.")
    scale = max(float(np.linalg.norm(np.subtract(*now["box"]))), 1e-300)
    moved = (abs(now["radius"] - old["radius"]) > 1e-6 * scale or
             np.abs(np.subtract(now["centre"], old["centre"])).max() > 1e-6 * scale or
             np.abs(np.subtract(now["box"], old.get("box", now["box"]))).max() > 1e-6 * scale)
    if moved:
        return ("The geometry changed after the blocks were made (body or enclosure size). The mesh would still "
                "follow the surfaces, but the shell and the cell sizes belong to the old shape: remake the blocks.")
    shell = next((op["spec"]["radius"] for op in document.blocking.operations
                  if op["type"] == "helper" and op["name"] == SHELL and not op["suppressed"]), None)
    if mach is not None and shell is not None and abs(shell / fresh.shell_radius - 1.0) > 0.02:
        return (f"The shell of blocks ({shell / MM:.4g} mm from the centre) does not suit Mach {mach:g}: the bow shock "
                f"needs it at {fresh.shell_radius / MM:.4g} mm. Remake the blocks.")
    return ""


def remade(document, built, mach=None):
    """The template blocking made again for the current geometry, keeping the template's level (cells)."""
    op = next(op for op in document.blocking.operations if op["type"] == "template")
    if op["name"] == "wing_cgrid":
        level = next((name for name, n in LEVELS_WING.items() if n[1] == op["settings"].get("n_rear")), "medium")
        return with_template(document, suggest(built, level, mach))
    table = ({k: v[0] for k, v in LEVELS_DUCT.items()} if op["name"] == "duct_butterfly"
             else {k: v[0] for k, v in LEVELS_CONE.items()} if op["name"] == "cone_ogrid"
             else {"coarse": 12, "medium": 18, "fine": 27})
    level = next((name for name, n in table.items() if n == op["settings"].get("n_around")), "medium")
    return with_template(document, suggest(built, level, mach))


def spacing_suggestions(view, built, case=None, params=None) -> list:
    """The smart spacing suggestions (blocking/smart_spacing.py) for the blocking of a View: cell-size jumps along
    grid lines, and for a viscous run the first cell at the wall for y+ = 1. Each is applied only by the user."""
    from aeroflowsim import smart_rules
    from aeroflowsim.blocking import smart_spacing
    if view is None or view.empty:
        return []
    first, triangles, tolerance = None, None, 0.0
    params = params or {}
    viscous = str(params.get("flow_model", "Euler") or "Euler") != "Euler"
    if viscous and case is not None and built is not None and not built.empty:
        flow = smart_rules.flow_scales(case, params)
        walls = [built.faces[f].triangles for f in _wall_faces(built) if built.faces[f].triangles is not None]
        if flow and walls:
            first = smart_rules.first_layer_height(flow)
            triangles = np.concatenate([np.asarray(t, dtype=float).reshape(-1, 3, 3) for t in walls])
            # within 2 % of the wall size: above the chord error of the CAD triangles (1.4 % of R on a sphere),
            # far below the gap to the next vertices off the wall
            tolerance = 0.02 * float(np.linalg.norm(np.ptp(triangles.reshape(-1, 3), axis=0)))
    return smart_spacing.suggestions(view.blocking, triangles, tolerance, first)


def with_spacing(document, suggestion):
    """A new document with every edit of a spacing suggestion (one undo step)."""
    new = document.copy()
    new.blocking = document.blocking.copy()
    for e in suggestion.edits:
        if e["kind"] == "count":
            new.blocking.add("count", edge=list(e["edge"]), n=int(e["n"]))
        else:
            new.blocking.add("law", edge=list(e["edge"]), law=e["law"], linked=bool(e.get("linked", True)))
    blocking, messages, failed = new.blocking.replay()
    if failed:
        raise ValueError(" ".join(t for level, t in messages if level == "error"))
    return new


def symmetry_sides(document, blocks) -> list:
    """The sides of the selected blocks that lie on a symmetry boundary: an O-grid passes through them (a half or
    quarter O-grid), because a ring of cells along a symmetry plane would only waste cells."""
    b, _, _ = document.blocking.replay()
    out = []
    boundary = b.boundary_sides()
    for block in blocks:
        for key in b.block_sides(block).values():
            k = tuple(sorted(key))
            match = next((s for s in boundary if tuple(sorted(s)) == k), None)
            if match is not None and b.side_assoc.get(match, {}).get("type") == "symmetry":
                out.append(list(key))
    return out


def with_ogrid(document, blocks, offset=0.25, n_radial=4, through="auto"):
    """Wrap the selected blocks with a ring of blocks (ICEM's O-grid). through: block sides (vertex ids) the O-grid
    passes through, or "auto" = the sides on symmetry planes. offset: share of the block width the copy shrinks."""
    if not blocks:
        raise ValueError("select the blocks to wrap with an O-grid")
    if not 0.0 < float(offset) < 0.5:
        raise ValueError("the O-grid offset must lie between 0 and 0.5")
    if through == "auto":
        through = symmetry_sides(document, blocks)
    return _edit(document, "ogrid", blocks=sorted(blocks), through=[list(t) for t in through], offset=float(offset),
                 n_radial=int(n_radial))


def block_rows(view) -> list:
    """(block id, cells, zone) of every block, for the block list of the panel."""
    b = view.blocking
    rows = []
    for block, ids in sorted(b.blocks.items()):
        n = 1
        seen = set()
        for d, a, c in b.block_edges(block):
            if d not in seen:
                seen.add(d)
                n *= b.count(a, c)
        rows.append((block, n, b.zones.get(block, "fluid")))
    return rows


def lines_of_blocks(view, blocks) -> list:
    """Indices of the wireframe lines that belong to the given blocks (to highlight a selection)."""
    wanted = set()
    for block in blocks:
        wanted |= {tuple(sorted((a, c))) for _, a, c in view.blocking.block_edges(block)}
    return [k for k, e in enumerate(view.edges) if tuple(sorted(e)) in wanted]


# =============================================================================================
# Ducts and nozzles: the butterfly O-grid
# =============================================================================================
TEMPLATES["duct_butterfly"] = {
    "title": "Butterfly O-grid in a duct or nozzle",
    "text": ("A square core block along the axis with a ring of blocks out to the wall in every cross-section: no "
             "squeezed cells on the axis, grid lines meeting the wall at right angles, and block cuts at the inlet, "
             "the throat and the exit so the cells follow the contour."),
}
LEVELS_DUCT = {"coarse": (8, 6), "medium": (12, 10), "fine": (18, 15)}     # cells: quarter circumference, radial


def _wall_profile(built):
    """(x, r) of the wall of a duct about the x axis, from the triangle corners of its wall faces [m]."""
    pieces = [built.faces[f].triangles.reshape(-1, 3) for f in _wall_faces(built)
              if built.faces[f].triangles is not None]
    if not pieces:
        return np.zeros(0), np.zeros(0)
    pts = np.vstack(pieces)
    return pts[:, 0], np.hypot(pts[:, 1], pts[:, 2])


def is_duct(built) -> bool:
    """True when the walls enclose the fluid across the flow (a duct or nozzle about the x axis), False for a body
    in a free stream (its walls are surrounded by fluid)."""
    if built is None or built.empty or not _wall_faces(built):
        return False
    box = built.bbox()
    lo, hi = np.array(box[:3]), np.array(box[3:])
    x, r = _wall_profile(built)          # from the triangles: the face boxes of OpenCASCADE can be too small
    tol = 1e-6 * float(np.linalg.norm(hi - lo))
    return bool(len(r) and r.max() >= min(hi[1], hi[2]) - tol and x.max() >= hi[0] - 0.02 * (hi[0] - lo[0]))


AXIAL_GROWTH = 1.2     # largest growth of the axial cells of a suggested butterfly [-]


def _axial_cells(length, s_a, s_b):
    """(cells, axial law entry) for a segment of `length` [m] whose cells should be s_a at its upstream station and
    s_b at its downstream one [m] (the cell size round the circumference there, so cells are about as long as wide).

    Equal ends: equal cells. Otherwise a geometric law from the SMALLER end: with first cell s, last cell S and sum
    L, the ratio is exactly r = (L - s) / (L - S) and the number of cells n = 1 + ln(S / s) / ln r; the size is then
    the same on both sides of every cut (no jump). A ratio above AXIAL_GROWTH (a short segment between very different
    radii) is capped: more cells, growth AXIAL_GROWTH from the small end."""
    small, large = min(s_a, s_b), max(s_a, s_b)
    if large <= 1.05 * small or length <= large:
        return int(max(4, round(length / (0.5 * (s_a + s_b))))), None
    r = min((length - small) / (length - large), AXIAL_GROWTH)
    n = int(max(4, round(1.0 + math.log(large / small) / math.log(r)))) if r > 1.0 else int(round(length / small))
    if r >= AXIAL_GROWTH:                    # capped: as many cells as growth 1.2 from the small cell needs
        n = int(max(4, math.ceil(math.log(1.0 + length * (r - 1.0) / small) / math.log(r))))
    return n, {"law": {"kind": "geometric", "h1": float(small)}, "from": "start" if s_a < s_b else "end"}


def suggest_duct(built, level="medium") -> Suggestion:
    """The butterfly template for a duct or nozzle about the x axis, with reasons (ValueError in plain words when the
    geometry is not one)."""
    if not is_duct(built):
        raise ValueError("The walls do not enclose the flow: the butterfly O-grid is for ducts and nozzles.")
    box = built.bbox()
    lo, hi = np.array(box[:3]), np.array(box[3:])
    size = float(np.linalg.norm(hi - lo))
    tol = 1e-6 * size
    if not (abs(lo[1]) < tol or lo[1] < -tol) or not (abs(lo[2]) < tol or lo[2] < -tol):
        raise ValueError("The duct must lie about the x axis (y = z = 0 on its axis).")
    quarter = abs(lo[1]) < tol and abs(lo[2]) < tol
    if not quarter and (abs(lo[1]) < tol or abs(lo[2]) < tol):
        raise ValueError("A half duct (one symmetry plane) has no butterfly template yet: use the quarter or the full "
                         "duct.")
    x, r = _wall_profile(built)
    x0, x1 = (0.0 if abs(v) < tol else float(v) for v in (lo[0], hi[0]))     # (OpenCASCADE pads boxes by ~1e-7 m)
    order = np.argsort(x)
    x, r = x[order], r[order]
    keys = np.round((x - x0) / (1e-6 * size)).astype(np.int64)
    ux, start = np.unique(keys, return_index=True)
    xr = np.array([x[start[i]:(start[i + 1] if i + 1 < len(start) else len(x))].mean() for i in range(len(ux))])
    rr = np.maximum.reduceat(r, start)                 # the wall radius at each distinct x of the triangle corners
    k_throat = int(np.argmin(rr))
    x_throat = float(xr[k_throat])
    r_in = float(rr[0])
    flat = np.flatnonzero((xr < x_throat) & (rr >= r_in * (1 - 1e-6)))
    stations = [x0]
    reasons = []
    if len(flat) and xr[flat[-1]] > x0 + 0.05 * (x_throat - x0):
        stations.append(float(xr[flat[-1]]))
        reasons.append(f"A cut where the contour starts to converge (x = {stations[-1] / MM:.4g} mm).")
    if x0 + tol < x_throat < x1 - tol and rr[k_throat] < 0.98 * min(r_in, float(rr[-1])):
        stations.append(x_throat)
        reasons.append(f"A cut at the throat (x = {x_throat / MM:.4g} mm, radius {rr[k_throat] / MM:.4g} mm), so a "
                       f"block face lies exactly where the flow becomes sonic.")
    stations.append(x1)
    radii = [float(np.interp(s, xr, rr)) for s in stations]
    n_around, n_radial = LEVELS_DUCT[level]
    half = n_around // 2 if quarter else n_around                  # cells along one side of the core
    # the core half-width c R: its cells (c R / half) as large as the ring's cells from the core to the wall
    # ((1 - c) R / n_radial), so the cell size does not jump at the core corners: c = half / (half + n_radial)
    core = min(0.6, max(0.3, half / (half + n_radial)))
    n_axial, laws = [], []
    for a, b, ra, rb in zip(stations, stations[1:], radii, radii[1:]):
        n, law = _axial_cells(b - a, 0.5 * math.pi * ra / n_around, 0.5 * math.pi * rb / n_around)
        n_axial.append(n)
        laws.append(law)
    reasons = [f"{'Quarter' if quarter else 'Full'} duct about the x axis from x = {x0 / MM:.4g} to "
               f"{x1 / MM:.4g} mm."] + reasons + [
        f"{n_around} cells round a quarter of the circumference, {n_radial} from the core to the wall; the square core "
        f"is {core:.2f} of the radius wide, so its cells are as large as the first ring cells.",
        f"Along the axis {', '.join(map(str, n_axial))} cells between the cuts, about as long as they are wide, "
        f"growing smoothly with the radius (the same size on both sides of every cut; {level} level)."]
    settings = {"stations": stations, "radii": radii, "domain": "quarter" if quarter else "full",
                "n_around": n_around, "n_radial": n_radial, "n_axial": n_axial, "core": core, "axial_laws": laws}
    return Suggestion("duct_butterfly", settings, 0.0, 0, 0, reasons)


TEMPLATES["cone_ogrid"] = {
    "title": "O-grid around a pointed cone",
    "text": ("A core block inside the body, its front face on the cone near the tip (the tip is a block corner, so "
             "no cell collapses there) and its sides along the cone, wrapped by one ring of blocks out to the "
             "enclosure: grid lines leave the body at right angles and there is no singular line on the axis."),
}
# cells: quarter circumference, along the body, body to enclosure (one refinement family: 1.5 x per direction)
LEVELS_CONE = {"coarse": (8, 16, 24), "medium": (12, 24, 36), "fine": (18, 36, 54)}
CONE_FIRST = 0.1         # first cell off the body, as a share of the cell length along the body [-]


def cone_shape(built):
    """(x_tip, length, base radius) [m] of a pointed cone about the x axis with its tip upstream, or None when the
    walls are not one: the wall radius must grow linearly from zero at the upstream end (within 2 % of the base
    radius) and the walls must lie well inside the enclosure (a body in a free stream)."""
    if built is None or built.empty or is_duct(built):
        return None
    x, r = _wall_profile(built)
    if len(x) < 3:
        return None
    x_tip, x_end = float(x.min()), float(x.max())
    length, rb = x_end - x_tip, float(r.max())
    if not (length > 0.0 and rb > 0.0):
        return None
    tip = r[np.abs(x - x_tip) < 1e-6 * length]
    side = np.abs(x - x_end) > 1e-6 * length          # the base disk is flat: left out of the straight-line test
    if tip.max(initial=0.0) > 0.02 * rb or not side.any():
        return None
    if np.abs(r[side] - rb * (x[side] - x_tip) / length).max() > 0.02 * rb:
        return None
    return x_tip, length, rb


def suggest_cone(built, level="medium") -> Suggestion:
    """The cone O-grid for a pointed cone about the x axis, with reasons (ValueError in plain words otherwise)."""
    shape = cone_shape(built)
    if shape is None:
        raise ValueError("The body is not a pointed cone about the x axis with its tip upstream.")
    x_tip, length, rb = shape
    box = built.bbox()
    lo, hi = np.array(box[:3]), np.array(box[3:])
    size = float(np.linalg.norm(hi - lo))
    tol = 1e-6 * size
    lo[np.abs(lo) < tol] = 0.0                          # (OpenCASCADE pads boxes by ~1e-7 m)
    x_base = x_tip + length
    if abs(hi[0] - x_base) < tol:
        hi[0] = x_base
    n_around, n_axial, n_radial = LEVELS_CONE[level]
    first = CONE_FIRST * length / n_axial              # [m]: thin cells along the body, refined with the level
    domain = {(True, True): "Quarter", (True, False): "Half", (False, False): "Full", (False, True): "Half"}[
        (lo[1] == 0.0, lo[2] == 0.0)]
    reasons = [f"Pointed cone: tip at x = {x_tip / MM:.4g} mm, length {length / MM:.4g} mm, base radius "
               f"{rb / MM:.4g} mm (half angle {math.degrees(math.atan2(rb, length)):.3g} degrees). {domain} domain.",
               "The tip is a corner of the core's front face, so no cell collapses at the tip and there is no "
               "singular line on the axis.",
               ("The domain ends at the base: the blocks pass through the outflow side." if hi[0] <= x_base + tol else
                "The base is a wall; the ring of blocks closes behind it."),
               f"{n_around} cells round a quarter of the circumference, {n_axial} along the body, {n_radial} from the "
               f"body to the enclosure, the first {first / MM:.3g} mm thick (a tenth of the cells along the body) "
               f"and growing smoothly ({level} level; the three levels are one refinement family, 1.5 times the "
               f"cells per direction)."]
    settings = {"length": length, "radius": rb, "apex_x": x_tip, "box": [lo.tolist(), hi.tolist()],
                "n_around": n_around, "n_axial": n_axial, "n_radial": n_radial,
                "law": {"kind": "geometric", "h1": float(first)}}
    return Suggestion("cone_ogrid", settings, 0.0, 0, 0, reasons)


TEMPLATES["wing_cgrid"] = {
    "title": "C-grid around a wing",
    "text": ("Six blocks in every cross-section: two over the upper surface, two under the lower surface and two "
             "along the wake, swept from the root (on the symmetry plane) to the tip and on to the far side, where "
             "a cap block fills the wing's outline beyond the tip. Grid lines wrap the leading edge, leave the sharp "
             "trailing edge along the wake, and cluster at the wall and at the tip."),
}
# cells: front (leading edge to the up / lo point), rear (to the trailing edge), wake, wing to box, root to tip
LEVELS_WING = {"coarse": (8, 32, 20, 24, 20), "medium": (12, 48, 30, 36, 30), "fine": (18, 72, 45, 54, 45)}
WING_SLENDER = 0.3       # a wing's thickness is less than this times its chord [-]


def _section(triangles, y):
    """Points (n, 2) of (x, z) where the plane through y cuts the triangles (T, 3, 3) [m]."""
    d = triangles[:, :, 1] - y
    out = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        da, db = d[:, a], d[:, b]
        cut = (da * db < 0.0)
        t = da[cut] / (da[cut] - db[cut])
        pa, pb = triangles[cut, a], triangles[cut, b]
        q = pa + t[:, None] * (pb - pa)
        out.append(q[:, [0, 2]])
    return np.vstack(out) if out else np.zeros((0, 2))


def _wing_section(points, corner):
    """{"le", "te", "up", "lo"} of a section (n, 2) of (x, z) points: leading edge = smallest x, trailing edge =
    largest x; up / lo = the point near the leading edge (within 15 % of the chord) on the upper / lower side whose
    outward normal points most nearly at the front corner of the box above / below (the C-grid's block edge from it
    to that corner then leaves the wall at about right angles)."""
    le = points[np.argmin(points[:, 0])]
    te = points[np.argmax(points[:, 0])]
    c = te[0] - le[0]
    chord_z = le[1] + (points[:, 0] - le[0]) * (te[1] - le[1]) / c
    result = {"le": le.tolist(), "te": te.tolist()}
    for key, side, target in (("up", points[:, 1] > chord_z, corner[0]), ("lo", points[:, 1] < chord_z, corner[1])):
        pts = points[side & (points[:, 0] > le[0] + 0.01 * c) & (points[:, 0] < le[0] + 0.15 * c)]
        if not len(pts):
            raise ValueError("The wing section has no points near its leading edge: the wing is too coarsely drawn.")
        pts = pts[np.argsort(pts[:, 0])]
        # outward normal from the line leading edge -> point (a smooth nose: close to the surface normal there)
        best, score = None, -np.inf
        for k in range(len(pts)):
            q = pts[k]
            prev = pts[k - 1] if k else le
            nxt = pts[k + 1] if k + 1 < len(pts) else q + (q - prev)
            t = nxt - prev
            n = np.array([-t[1], t[0]]) if key == "up" else np.array([t[1], -t[0]])
            n /= max(np.linalg.norm(n), 1e-300)
            to = np.asarray(target) - q
            s = float(n @ to / np.linalg.norm(to))
            if s > score:
                best, score = q, s
        result[key] = best.tolist()
    return result


def wing_shape(built):
    """(root section, tip section, box lo, box hi) of a wing in a half domain, or None: the walls touch the box's low
    y side (the symmetry plane through the root), stay inside the box elsewhere, are thin (thickness < 0.3 chord)
    and longer along y than a fifth of their chord; sections are cut just inside the root and the tip."""
    if built is None or built.empty or is_duct(built):
        return None
    walls = [built.faces[f].triangles for f in _wall_faces(built) if built.faces[f].triangles is not None]
    if not walls:
        return None
    tri = np.concatenate([np.asarray(t, dtype=float).reshape(-1, 3, 3) for t in walls])
    pts = tri.reshape(-1, 3)
    w_lo, w_hi = pts.min(axis=0), pts.max(axis=0)
    box = built.bbox()
    lo, hi = np.array(box[:3]), np.array(box[3:])
    size = float(np.linalg.norm(hi - lo))
    tol = 1e-6 * size
    if abs(w_lo[1] - lo[1]) > 1e-3 * size:
        return None
    chord = w_hi[0] - w_lo[0]
    span = w_hi[1] - w_lo[1]
    if not (chord > 0 and span > 0.2 * chord and (w_hi[2] - w_lo[2]) < WING_SLENDER * chord + span * 0.1):
        return None
    lo[np.abs(lo) < tol] = 0.0
    y_root = lo[1]
    y_tip = float(w_hi[1])
    if abs(hi[1] - y_tip) < tol:
        hi[1] = y_tip
    corners = ((lo[0], hi[2]), (lo[0], lo[2]))
    eps = 1e-4 * span
    try:
        root = _wing_section(_section(tri, y_root + eps), corners)
        tip = _wing_section(_section(tri, y_tip - eps), corners)
    except ValueError:
        return None
    for st in (root, tip):
        c = st["te"][0] - st["le"][0]
        thick = max(st["up"][1], st["te"][1]) - min(st["lo"][1], st["te"][1])
        if not c > 0 or thick > WING_SLENDER * c:
            return None
    root["y"], tip["y"] = float(y_root), y_tip
    return root, tip, lo, hi


def suggest_wing(built, level="medium") -> Suggestion:
    """The wing C-grid for a wing in a half domain, with reasons (ValueError in plain words otherwise)."""
    shape = wing_shape(built)
    if shape is None:
        raise ValueError("The body is not a wing in a half domain (root on the low y side, span along +y).")
    root, tip, lo, hi = shape
    n_front, n_rear, n_wake, n_normal, n_span = LEVELS_WING[level]
    c_root = root["te"][0] - root["le"][0]
    c_tip = tip["te"][0] - tip["le"][0]
    span = tip["y"] - root["y"]
    open_tip = hi[1] > tip["y"] + 1e-6 * float(np.linalg.norm(hi - lo))
    sweep = math.degrees(math.atan2(tip["le"][0] - root["le"][0], span))
    # the wake and the cells beyond the tip grow geometrically from the trailing edge / the tip: enough cells that
    # they grow by at most 1.2 at the coarse level, the same factor 1.5 per level as every other count
    from aeroflowsim.blocking.templates import beyond_cells
    scale = n_front / LEVELS_WING["coarse"][0]
    n0 = LEVELS_WING["coarse"]
    h_te = min(0.55 * max(np.hypot(*np.subtract(st[k], st["le"])) for k in ("up", "lo")) / n0[0] for st in (root, tip))
    wake = float(hi[0]) - min(root["te"][0], tip["te"][0])
    n_wake = max(n_wake, int(math.ceil(beyond_cells(h_te, wake) * scale)))
    reasons = [f"Wing: root chord {c_root / MM:.4g} mm on the symmetry plane, tip chord {c_tip / MM:.4g} mm, span "
               f"{span / MM:.4g} mm, leading-edge sweep {sweep:.3g} degrees.",
               "A C-grid of six blocks per cross-section: the leading edge is a corner of only two blocks (each "
               "takes a right angle of the fluid round it), the sharp trailing edge of four, and the wake line runs "
               "downstream from it, so cells stay aligned with the flow and the wake.",
               "The front blocks end on the upper and lower surface where the wall normal points at the box's front "
               "corners, so the block edges leave the wall at about right angles.",
               ("Beyond the tip the six blocks go on to the far side of the box and a cap block fills the wing's "
                "outline there; the span cells shrink towards the tip from both sides." if open_tip else
                "The wing reaches the far side of the box: blocks fill the whole domain."),
               f"{n_front} + {n_rear} cells round each surface, {n_wake} along the wake, {n_normal} from the wing to "
               f"the box (first cell a tenth of the even size, growing smoothly), {n_span} along the span ({level} "
               f"level; the three levels are one refinement family, 1.5 times the cells per direction)."]
    settings = {"root": root, "tip": tip, "box": [lo.tolist(), hi.tolist()], "n_front": n_front, "n_rear": n_rear,
                "n_wake": n_wake, "n_normal": n_normal, "n_span": n_span}
    if open_tip:
        settings["n_beyond"] = int(math.ceil(beyond_cells(0.25 * span / n0[4], float(hi[1]) - tip["y"]) * scale))
    return Suggestion("wing_cgrid", settings, 0.0, 0, 0, reasons)


def suggest(built, level="medium", mach=None) -> Suggestion:
    """The template that fits the geometry: the butterfly O-grid for a duct or nozzle, else the O-grid around a
    round body (mach: the free-stream Mach number, if the template has one, to place the shell outside the shock)."""
    if is_duct(built):
        return suggest_duct(built, level)
    if cone_shape(built) is not None:
        return suggest_cone(built, level)
    if wing_shape(built) is not None:
        return suggest_wing(built, level)
    return suggest_template(built, level, mach)


# =============================================================================================
# Sagging faces (structured blocking, Session A finding 1)
# =============================================================================================
SAG_LIMIT = 0.01            # an inner face that sags more than this x its size is reported [-]


def _sphere_centre(document):
    """Centre of the sphere O-grid template [m], or None when the blocking has none."""
    for op in document.blocking.operations:
        if op["type"] == "template" and op["name"] == "sphere_ogrid" and not op["suppressed"]:
            return np.asarray(op["settings"].get("centre", [0.0, 0.0, 0.0]), dtype=float)
    return None


def sagging_faces(document, blocking=None) -> list:
    """[(side key, sag [m], size [m])] of the inner block faces whose four corners lie on one sphere about the
    template centre but that are tied to nothing: the mesher fills them flat between their corners, so their middle
    lies inside that sphere by `sag` (up to 0.3 R on the sphere O-grid, which spoilt every first flow result)."""
    centre = _sphere_centre(document)
    if centre is None:
        return []
    b = blocking if blocking is not None else document.blocking.replay()[0]
    boundary = set(b.boundary_sides())
    out = []
    for key in b.sides():
        if key in boundary or b.side_assoc.get(key, {}).get("surface"):
            continue
        corners = np.array([b.vertices[v] for v in b.side_vertices(key)])
        r = np.linalg.norm(corners - centre, axis=1)
        if r.max() - r.min() > 1e-6 * r.max():
            continue                                    # not a face on a sphere about the centre
        middle = corners.mean(axis=0)                   # the bilinear middle of the flat face
        sag = float(r.mean() - np.linalg.norm(middle - centre))
        size = float(np.linalg.norm(corners.max(axis=0) - corners.min(axis=0)))
        if sag > SAG_LIMIT * size:
            out.append((key, sag, size))
    return out


def with_round_split(document, edge, fraction=0.5):
    """A split of a RADIAL edge of the sphere O-grid that follows a sphere: a helper sphere through the split point
    is added and the split is made onto it, so the new inner faces do not sag. Any other edge: a plain split."""
    centre = _sphere_centre(document)
    if centre is None:
        return with_split(document, edge, fraction)
    b, _, _ = document.blocking.replay()
    a, c = (np.asarray(b.vertices[v], dtype=float) for v in edge)
    da, dc = a - centre, c - centre
    radial = abs(np.linalg.norm(da) - np.linalg.norm(dc)) > 1e-6 * max(np.linalg.norm(da), np.linalg.norm(dc)) and \
        np.linalg.norm(np.cross(da, dc)) < 1e-6 * np.linalg.norm(da) * np.linalg.norm(dc)
    if not radial:
        return with_split(document, edge, fraction)
    radius = float(np.linalg.norm(a + float(fraction) * (c - a) - centre))
    names = set(b.helpers)
    name = next(f"sphere{k}" for k in range(1, 1000) if f"sphere{k}" not in names)
    new = document.copy()
    new.blocking = document.blocking.copy()
    new.blocking.add("helper", name=name, spec={"shape": "sphere", "centre": centre.tolist(), "radius": radius})
    new.blocking.add("split", edge=list(edge), fraction=float(fraction), onto=name)
    blocking, messages, failed = new.blocking.replay()
    if failed:
        raise ValueError(" ".join(t for level, t in messages if level == "error"))
    return new


# =============================================================================================
# Ties of the outer block faces (shown in a table; changed by the user)
# =============================================================================================
def tie_rows(view, built=None) -> list:
    """(side key, block, side name, surface id or "", boundary name) of every outer block face. The surface is the
    one the face is tied to; "" = not tied (its cells keep the flat block face). Without the CAD the automatic ties
    of the history are not known here, so they are shown as "automatic"."""
    from aeroflowsim.blocking.model import SIDE_NAMES
    from aeroflowsim.blocking.model import side_key
    b = view.blocking
    ops = [op for op in view.document.blocking.operations if not op["suppressed"]]
    last_auto = max((k for k, op in enumerate(ops) if op["type"] == "auto_associate"), default=None)
    manual = set()
    for op in ops[(last_auto + 1) if last_auto is not None else 0:]:
        if op["type"] == "associate":
            manual.add(side_key(op["side"]))
    names = {f: n for f, n, t in surface_choices(built)}
    rows = []
    for key, (block, side) in sorted(b.boundary_sides().items(), key=lambda kv: (kv[1][0], kv[1][1])):
        tied = b.side_assoc.get(key) or {}
        if last_auto is not None and key not in manual:
            surface, name = "automatic", "(the nearest face, when meshing)"
        else:
            surface, name = tied.get("surface") or "", tied.get("patch") or names.get(tied.get("surface"), "")
        rows.append((key, block, SIDE_NAMES[side], surface, name))
    return rows


def surface_choices(built) -> list:
    """(face id, boundary name, type) of the CAD faces a block face can be tied to."""
    if built is None:
        return []
    out = []
    for face in built.boundary_faces():
        b = built.names.get(face)
        out.append((face, b.name if b else face, b.type if b else "wall"))
    return out


def with_tie(document, side, surface, built):
    """Tie one outer block face to a CAD face (it takes that face's boundary name and type); surface None = untie.
    Added after the automatic ties, so it overrides them."""
    if surface is None:
        return _edit(document, "associate", side=list(side), surface=None, patch=None, patch_type=None)
    choices = {f: (n, t) for f, n, t in surface_choices(built)}
    if surface not in choices:
        raise ValueError(f"there is no boundary face '{surface}' in the geometry")
    name, kind = choices[surface]
    return _edit(document, "associate", side=list(side), surface=surface, patch=name, patch_type=kind)
