# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The logic of the geometry workspace page, without any Qt (so it is tested without a window).

The page (gui/steps/geometry.py) only draws and forwards clicks; everything that decides
something lives here:
    FIELDS                 which settings of each operation the user can edit, and how they are shown
                           (lengths in mm in the GUI, metres inside)
    operation_for()        a new operation, pre-filled from what is selected (e.g. Fillet from a vertex)
    boundary_rows()        the Boundaries table
    rename_boundary(), set_boundary_type(), accept_suggestions()   edit the names (as history operations)
    points_of(), with_points()   the point table / dragged points of an operation
    selection_rows(), history_rows()   texts for the Properties panel and the History list
Every edit returns a NEW document; the window turns "old document -> new document" into an
undoable command. The 3D workspace (gui/steps/geometry3d.py) has its own section at the end: FIELDS of the 3D
operations, operation_for_3d(), boundary_rows_3d() and the names, suggestions_3d(), Visibility, section_plane(),
faces_in_rectangle(), selection_rows_3d() and summary_rows_3d().
"""

import math
from dataclasses import dataclass

import numpy as np

from aeroflowsim.geometry_model import FLUID, SOLID
from aeroflowsim.geometry_model.boundaries import BOUNDARY_TYPES, suggestions
from aeroflowsim.geometry_model.importers import UNITS
from aeroflowsim.geometry_model.edit_operations import (
    Chamfer, Fill, MergeFaces, Offset, Pattern, SplitEdge, SplitFace)
from aeroflowsim.geometry_model.operations import (
    TEMPLATE_TYPES, BooleanOp, Delete, Enclosure, Fillet, NameBoundary, Refinement, SetRole, Transform)

MM = 1e-3                   # one millimetre [m]: the default display unit of lengths
_LENGTH_UNIT = [None]       # the display Unit of lengths (View > Units; full 3D release stage); None = mm


def set_length_unit(unit):
    """Show and type the lengths of the geometry dialogs in this aeroflowsim.units.Unit (None = mm)."""
    _LENGTH_UNIT[0] = unit


def length_name() -> str:
    return _LENGTH_UNIT[0].name if _LENGTH_UNIT[0] is not None else "mm"


def to_length(value_m) -> float:
    """A length [m] in the display unit."""
    unit = _LENGTH_UNIT[0]
    return float(value_m) / MM if unit is None else float(unit.from_si(float(value_m)))


def from_length(value) -> float:
    """A typed length (display unit) in metres."""
    unit = _LENGTH_UNIT[0]
    return float(value) * MM if unit is None else float(unit.to_si(float(value)))


@dataclass(frozen=True)
class Field:
    """One editable setting of an operation."""

    key: str
    label: str
    kind: str                       # "length" (m inside, mm shown), "number", "angle" (deg), "ratio" (x L),
                                    # "choice", "bool", "text"
    options: tuple = ()             # choices: (value, label) pairs
    show_if: tuple = None           # (other key, (values...)): shown only then
    help: str = ""

    @property
    def unit(self) -> str:
        return {"length": length_name(), "angle": "°", "ratio": "L", "diameters": "D"}.get(self.kind, "")


def _choices(values):
    return tuple((v, v.replace("_", "-").capitalize()) for v in values)


ROLE_CHOICES = ((FLUID, "Fluid (meshed)"), (SOLID, "Solid (cut out)"))
# Fluid zones (full 3D release stage): the settings of the LAST selected face / body (the region that wins)
ZONE_FIELDS = (
    Field("name", "Zone name of the last selected", "text",
          help="The cell zone the last selected face or body becomes (the others keep their own names)."),
    Field("size", "Cell size in this zone (0 = none)", "length",
          help="A constant cell size inside the zone, combined with the other sizes (the smallest wins)."),
    Field("exclude", "Exclude this zone (not solved)", "bool",
          help="Solid / excluded: the zone is removed after meshing; its faces with the other zones become the wall "
               "boundary '<zone>_wall'."),
)

FIELDS = {
    "transform": (
        Field("kind", "Transform", "choice", _choices(Transform.KINDS)),
        Field("dx", "Move x", "length", show_if=("kind", ("move",))),
        Field("dy", "Move y", "length", show_if=("kind", ("move",))),
        Field("cx", "Centre / point x", "length", show_if=("kind", ("rotate", "scale", "mirror"))),
        Field("cy", "Centre / point y", "length", show_if=("kind", ("rotate", "scale", "mirror"))),
        Field("angle", "Angle", "angle", show_if=("kind", ("rotate", "mirror")),
              help="Rotate: counter-clockwise (a negative angle lifts the nose: angle of attack). Mirror: "
                   "the mirror line's angle from the x axis."),
        Field("factor", "Factor", "number", show_if=("kind", ("scale",))),
        Field("copy", "Keep the original (copy)", "bool"),
    ),
    "fillet": (Field("radius", "Radius", "length"),),
    "boolean": (Field("kind", "Boolean", "choice", _choices(BooleanOp.KINDS)),
                Field("keep_tools", "Keep the tool faces", "bool")),
    "set_role": (Field("role", "Role", "choice", ROLE_CHOICES),),
    "fluid_zones": ZONE_FIELDS,
    "enclosure": (
        Field("kind", "Shape", "choice", (("circle", "Circle"), ("rectangle", "Rectangle"),
                                          ("c_domain", "C-domain (airfoils)"), ("plume", "Nozzle: plume region"),
                                          ("plenum", "Nozzle: inlet plenum"))),
        Field("radius", "Radius", "ratio", show_if=("kind", ("circle", "c_domain")),
              help="In reference lengths L (the length of the body along x)."),
        Field("upstream", "Upstream", "ratio", show_if=("kind", ("rectangle",))),
        Field("downstream", "Downstream", "ratio", show_if=("kind", ("rectangle", "c_domain"))),
        Field("height", "Height", "ratio", show_if=("kind", ("rectangle",))),
        Field("half", "Half domain (symmetry / axis on y = 0)", "bool", show_if=("kind", ("circle", "rectangle",
                                                                                          "c_domain"))),
        Field("plume_length", "Length", "diameters", show_if=("kind", ("plume",)),
              help="Length of the plume region downstream of the nozzle exit, in exit diameters."),
        Field("plume_height", "Height", "diameters", show_if=("kind", ("plume",)),
              help="Height (radius) of the plume region from the axis, in exit diameters."),
        Field("plenum_length", "Length", "diameters", show_if=("kind", ("plenum",)),
              help="Length of the plenum upstream of the nozzle inlet, in inlet diameters."),
        Field("plenum_height", "Height", "diameters", show_if=("kind", ("plenum",)),
              help="Height (radius) of the plenum from the axis, in inlet diameters."),
    ),
    "name_boundary": (
        Field("name", "Name", "text", help="Becomes the mesh patch name: letters, digits, _ and -."),
        Field("kind", "Type", "choice", tuple((k, label) for k, (label, _) in BOUNDARY_TYPES.items())),
        Field("inflation", "Inflation layers on these edges", "bool"),
    ),
    "refinement": (
        Field("shape", "Shape", "choice", _choices(Refinement.SHAPES)),
        Field("x0", "x min / start x", "length", show_if=("shape", ("box", "wake"))),
        Field("y0", "y min / start y", "length", show_if=("shape", ("box", "wake"))),
        Field("x1", "x max / end x", "length", show_if=("shape", ("box", "wake"))),
        Field("y1", "y max / end y", "length", show_if=("shape", ("box", "wake"))),
        Field("xc", "Centre x", "length", show_if=("shape", ("circle",))),
        Field("yc", "Centre y", "length", show_if=("shape", ("circle",))),
        Field("radius", "Radius", "length", show_if=("shape", ("circle",))),
        Field("width", "Width", "length", show_if=("shape", ("wake",))),
        Field("size", "Cell size", "length"),
    ),
    "sketch": (
        Field("closed", "Closed (back to the first point; makes a face)", "bool",
              show_if=("kind", ("polyline", "spline"))),
        Field("role", "A closed shape is", "choice", ROLE_CHOICES),
    ),
    "split_edge": (Field("x", "Split near x", "length"), Field("y", "Split near y", "length")),
    "offset": (Field("distance", "Distance (+ outward / left)", "length",
                     help="Positive: outward for a closed loop, to the left of the chain otherwise."),
               Field("role", "A closed result is", "choice", ROLE_CHOICES)),
    "chamfer": (Field("d1", "Distance along edge 1", "length"), Field("d2", "Distance along edge 2", "length")),
    "pattern": (
        Field("kind", "Pattern", "choice", (("linear", "Linear (in a row)"), ("circular", "Circular (round a centre)"))),
        Field("count", "Number in all", "number"),
        Field("dx", "Step x", "length", show_if=("kind", ("linear",))),
        Field("dy", "Step y", "length", show_if=("kind", ("linear",))),
        Field("cx", "Centre x", "length", show_if=("kind", ("circular",))),
        Field("cy", "Centre y", "length", show_if=("kind", ("circular",))),
        Field("angle", "Angle between copies", "angle", show_if=("kind", ("circular",))),
    ),
    "fill": (Field("role", "The face is", "choice", ROLE_CHOICES),),
    "import": (
        Field("unit", "Unit of the numbers", "choice", (("file", "As the file says"),) + _choices(UNITS)),
        Field("role", "The faces are", "choice", (("auto", "Decide (edge on y = 0: fluid)"),) + ROLE_CHOICES),
        Field("tolerance", "Healing tolerance (x size)", "number"),
        Field("section", "Cutting plane for solids", "choice", (("xy", "x-y"), ("xz", "x-z"), ("yz", "y-z"))),
    ),
}


def fields_for(op) -> tuple:
    return FIELDS.get(op.type, ())


def shown(field, params) -> bool:
    return field.show_if is None or params.get(field.show_if[0]) in field.show_if[1]


def to_text(field, value) -> str:
    """The value as shown in a field (lengths in the display unit, mm by default)."""
    if field.kind == "length":
        return f"{to_length(value):.8g}"
    if field.kind in ("number", "angle", "ratio", "diameters"):
        return f"{float(value):.8g}"
    return str(value)


def from_text(field, text):
    """The typed text as a value (lengths back to metres); ValueError with a message if it is not a number."""
    if field.kind in ("length", "number", "angle", "ratio", "diameters"):
        try:
            value = float(str(text).replace(",", "."))
        except ValueError:
            raise ValueError(f"{field.label}: '{text}' is not a number") from None
        if not math.isfinite(value):
            raise ValueError(f"{field.label}: the number must be finite")
        return from_length(value) if field.kind == "length" else value
    return text


# ---- new operations from the selection --------------------------------------------------------

def _faces_of(selection, built):
    """Face ids of the selection (an edge or vertex counts as its faces)."""
    faces = []
    for kind, entity in selection:
        ids = [entity] if kind == "face" else \
            built.edges[entity].faces if kind == "edge" else \
            sorted({f for e in built.vertices[entity].edges for f in built.edges[e].faces})
        faces += [f for f in ids if f not in faces]
    return faces


def _centre(selection, built):
    pts = []
    for kind, entity in selection:
        if kind == "face":
            pts.append(built.faces[entity].centroid)
        elif kind == "edge":
            pts.append(built.edges[entity].midpoint)
        else:
            pts.append(built.vertices[entity].xy)
    if not pts:
        box = built.bbox() or (0.0, 0.0, 0.0, 0.0)
        return np.array([0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3])])
    return np.mean(pts, axis=0)


def operation_for(kind, selection, built):
    """A new operation of this kind, pre-filled from the selection; ValueError says what to select."""
    if kind == "transform":
        c = _centre(selection, built)
        return Transform(targets=_faces_of(selection, built), cx=float(c[0]), cy=float(c[1]))
    if kind == "delete":
        targets = _faces_of([s for s in selection if s[0] == "face"], built) + \
            [e for k, e in selection if k == "edge" and not built.edges[e].faces]
        if not targets:
            raise ValueError("Select the faces (or free curves) to delete.")
        return Delete(targets=targets)
    if kind == "fillet":
        edges = []
        for k, entity in selection:
            if k == "vertex":
                edges = list(built.vertices[entity].edges)
            elif k == "edge":
                edges.append(entity)
        if len(edges) != 2:
            raise ValueError("Select the corner (a point where exactly two edges meet), or the two edges.")
        shortest = min(built.edges[e].length for e in edges)
        return Fillet(edges=edges, radius=float(f"{0.2 * shortest:.2g}"))
    if kind == "set_role":
        faces = _faces_of(selection, built)
        if not faces:
            raise ValueError("Select the faces to mark as fluid or solid.")
        role = SOLID if built.faces[faces[0]].role == FLUID else FLUID
        return SetRole(faces=faces, role=role)
    if kind == "fluid_zones":
        faces = _faces_of(selection, built)
        if len(faces) < 2:
            raise ValueError("Fluid zones need two fluid faces: click the enclosure, then (Shift) the region.")
        from aeroflowsim.geometry_model.operations import FluidZones
        return FluidZones(faces=faces, name="zone2")
    if kind == "boolean":
        faces = _faces_of(selection, built)
        if len(faces) < 2:
            raise ValueError("Select two or more faces: the first is the object, the others the tools.")
        return BooleanOp(kind="subtract", objects=faces[:1], tools=faces[1:])
    if kind == "name_boundary":
        edges = [e for k, e in selection if k == "edge"]
        if not edges:
            raise ValueError("Select the edges to name (Shift- or Ctrl-click for several).")
        current = {(built.names[e].name, built.names[e].type) for e in edges if e in built.names}
        if len(current) == 1:
            name, kind_ = current.pop()
        else:
            sugg = suggestions(built)
            kinds = {sugg[e].type for e in edges if e in sugg}
            kind_ = kinds.pop() if len(kinds) == 1 else "wall"
            name = kind_
        inflation = any(built.names[e].inflation for e in edges if e in built.names)
        return NameBoundary(edges=edges, name=name, kind=kind_, inflation=inflation)
    if kind == "split_face":
        faces = [e for k, e in selection if k == "face"]
        curves = [e for k, e in selection if k == "edge" and not built.edges[e].faces]
        if not curves:
            raise ValueError("Select a free curve across the face (or use Edit > Split by line to draw one).")
        return SplitFace(faces=faces, curves=curves)
    if kind == "split_edge":
        edges = [e for k, e in selection if k == "edge"]
        if len(edges) != 1:
            raise ValueError("Select the one edge to split.")
        mid = built.edges[edges[0]].midpoint
        return SplitEdge(edge=edges[0], x=float(mid[0]), y=float(mid[1]))
    if kind == "offset":
        edges = _edges_of(selection, built) if selection else []
        if any(k == "face" for k, _ in selection):          # a face: its outer loop
            face = built.faces[next(e for k, e in selection if k == "face")]
            edges = list(face.loops[0])
        if not edges:
            raise ValueError("Select the edges (a connected chain) or the face to offset.")
        return Offset(edges=edges, distance=float(f"{0.05 * built.reference_length():.2g}"))
    if kind == "chamfer":
        fillet = operation_for("fillet", selection, built)
        d = fillet.params["radius"]
        return Chamfer(edges=fillet.params["edges"], d1=d, d2=d)
    if kind == "pattern":
        targets = _faces_of([s for s in selection if s[0] == "face"], built) + \
            [e for k, e in selection if k == "edge" and not built.edges[e].faces]
        if not targets:
            raise ValueError("Select the faces (or free curves) to copy.")
        box = built.bbox()
        return Pattern(targets=targets, dx=float(f"{1.2 * (box[2] - box[0]):.2g}"), dy=0.0)
    if kind == "fill":
        edges = [e for k, e in selection if k == "edge" and not built.edges[e].faces]
        if len(edges) < 1:
            raise ValueError("Select the free curves that form a closed loop.")
        return Fill(edges=edges)
    if kind == "merge_faces":
        faces = [e for k, e in selection if k == "face"]
        if len(faces) < 2:
            raise ValueError("Select two or more faces to merge (Shift-click).")
        return MergeFaces(faces=faces)
    if kind == "enclosure":
        if not built.faces_with_role(SOLID) and built.faces_with_role(FLUID):
            return Enclosure(kind="plume")         # no body: the fluid is a nozzle, so a plume region
        return Enclosure()
    if kind == "refinement":
        box = built.bbox() or (0.0, 0.0, 1.0, 1.0)
        size = max(box[2] - box[0], box[3] - box[1])
        if selection:
            pts = np.vstack([built.edges[e].points for e in _edges_of(selection, built)])
            (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)
            pad = 0.1 * max(x1 - x0, y1 - y0, 1e-12)
            x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
        else:
            c = _centre([], built)
            x0, y0, x1, y1 = c[0] - 0.1 * size, c[1] - 0.1 * size, c[0] + 0.1 * size, c[1] + 0.1 * size
        nice = float(f"{size / 200:.1g}")
        return Refinement(shape="box", x0=float(x0), y0=float(y0), x1=float(x1), y1=float(y1),
                          xc=float(0.5 * (x0 + x1)), yc=float(0.5 * (y0 + y1)),
                          radius=float(0.5 * max(x1 - x0, y1 - y0)), width=float(0.1 * (y1 - y0)), size=nice)
    raise ValueError(f"unknown operation '{kind}'")


def _edges_of(selection, built):
    out = []
    for kind, entity in selection:
        if kind == "edge":
            ids = [entity]
        elif kind == "vertex":
            ids = built.vertices[entity].edges
        else:
            ids = [e for loop in built.faces[entity].loops for e in loop]
        out += [e for e in ids if e not in out]
    return out


# ---- boundaries table ----------------------------------------------------------------------------------

def boundary_rows(built) -> list:
    """[(name, type, number of edges, inflation, how named)] of the fluid boundary; unnamed edges last."""
    rows = []
    for name, (kind, edges) in built.patches().items():
        origins = {built.names[e].origin for e in edges}
        rows.append((name, kind, len(edges), "yes" if any(built.names[e].inflation for e in edges) else "",
                     "you" if "user" in origins else "automatic"))
    unnamed = [e for e in built.boundary_edges() if e not in built.names]
    if unnamed:
        rows.append(("(no name)", "", len(unnamed), "", "name them"))
    return rows


def edges_named(built, name) -> list:
    return [e for e in built.boundary_edges() if e in built.names and built.names[e].name == name]


def rename_boundary(document, built, old, new):
    """A new document in which the boundary `old` is called `new` everywhere (same type and inflation)."""
    edges = edges_named(built, old)
    if not edges:
        raise ValueError(f"There is no boundary called '{old}'.")
    doc = document.copy()
    first = built.names[edges[0]]
    doc.add(NameBoundary(edges=edges, name=new, kind=first.type, inflation=first.inflation))
    return doc


def set_boundary_type(document, built, name, kind, inflation=None):
    """A new document in which the boundary `name` has the type `kind` (and inflation, if given)."""
    edges = edges_named(built, name)
    if not edges:
        raise ValueError(f"There is no boundary called '{name}'.")
    doc = document.copy()
    keep = any(built.names[e].inflation for e in edges) if inflation is None else bool(inflation)
    doc.add(NameBoundary(edges=edges, name=name, kind=kind, inflation=keep))
    return doc


def accept_suggestions(document, built):
    """A new document with one Name boundary operation per suggested name; None if there is nothing to accept."""
    groups = {}
    for edge_id, b in suggestions(built).items():
        groups.setdefault((b.name, b.type), []).append(edge_id)
    if not groups:
        return None
    doc = document.copy()
    for (name, kind), edges in sorted(groups.items()):
        doc.add(NameBoundary(edges=sorted(edges), name=name, kind=kind))
    return doc


# ---- points of an operation (point table, dragging) ------------------------------------------------

def has_points(op) -> bool:
    return "points" in op.params and op.params.get("format", "points") in ("coordinates", "wall_profile", "points")


def _point_scale(op) -> float:
    if op.type == "import":
        if op.params["format"] == "wall_profile":
            return MM
        unit = op.params["unit"]
        return UNITS["m" if unit == "file" else unit]
    return 1.0


def points_of(op) -> np.ndarray:
    """The points of an operation in metres (n, 2)."""
    return np.asarray(op.params["points"], dtype=float).reshape(-1, 2) * _point_scale(op)


def with_points(op, points_m):
    """A copy of the operation with new points (given in metres)."""
    from aeroflowsim.geometry_model import operation_from_dict
    new = operation_from_dict(op.to_dict())
    new.params["points"] = (np.asarray(points_m, dtype=float) / _point_scale(op)).tolist()
    return new


# ---- drag handles of parametric operations (enclosure size, refinement regions) ---------------------

def _own_points(op, built):
    """All points of the edges an operation made (ids "<op id>:...") [m]."""
    pts = [e.points for e in built.edges.values() if any(s.startswith(op.id + ":") for s in e.sources)]
    return np.vstack(pts) if pts else None


def handles(op, built):
    """Draggable points (n, 2) [m] of an enclosure or refinement region, or None.

    enclosure: the outer corner / far point (dragging it changes the size); refinement box: two
    corners; circle: the centre and a point on the circle; wake: its two ends.
    """
    if op.type == "refinement":
        p = op.params
        if p["shape"] == "box":
            return np.array([[p["x0"], p["y0"]], [p["x1"], p["y1"]]])
        if p["shape"] == "circle":
            return np.array([[p["xc"], p["yc"]], [p["xc"] + p["radius"], p["yc"]]])
        return np.array([[p["x0"], p["y0"]], [p["x1"], p["y1"]]])
    if op.type == "enclosure":
        pts = _own_points(op, built)
        if pts is None:
            return None
        if op.params["kind"] == "plenum":
            return np.array([[pts[:, 0].min(), pts[:, 1].max()]])
        if op.params["kind"] == "circle":
            return np.array([[pts[:, 0].max(), 0.0]])
        return np.array([[pts[:, 0].max(), pts[:, 1].max()]])
    return None


def move_handle(op, built, index, xy):
    """A copy of the operation with handle `index` dragged to xy [m] (see handles())."""
    from aeroflowsim.geometry_model import operation_from_dict
    new = operation_from_dict(op.to_dict())
    p = new.params
    x, y = float(xy[0]), float(xy[1])
    if op.type == "refinement":
        if p["shape"] == "circle":
            if index == 0:
                p["xc"], p["yc"] = x, y
            else:
                p["radius"] = max(math.hypot(x - p["xc"], y - p["yc"]), 1e-12)
        else:
            if index == 0:
                p["x0"], p["y0"] = x, y
            else:
                p["x1"], p["y1"] = x, y
            if p["shape"] == "box":                    # keep x0 < x1 and y0 < y1 whatever was dragged
                p["x0"], p["x1"] = sorted((p["x0"], p["x1"]))
                p["y0"], p["y1"] = sorted((p["y0"], p["y1"]))
        return new
    old = handles(op, built)[0]
    pts = _own_points(op, built)
    kind = p["kind"]
    if kind in ("plume", "plenum"):
        # The box spans a (nozzle end) to b along x and 0 to H; D = H / height factor.
        length, height = ("plume_length", "plume_height") if kind == "plume" else ("plenum_length", "plenum_height")
        D = old[1] / p[height]
        end = old[0] - p[length] * D if kind == "plume" else old[0] + p[length] * D
        p[length] = max(abs(x - end) / D, 1e-6)
        p[height] = max(y / D, 1e-6)
        return new
    L = built.reference_length()
    if kind == "circle":
        xc = old[0] - p["radius"] * L
        p["radius"] = max(math.hypot(x - xc, y) / L, 1e-6)
    elif kind == "rectangle":
        body_x1 = old[0] - p["downstream"] * L
        p["downstream"] = max((x - body_x1) / L, 1e-6)
        p["height"] = max(y / L, 1e-6)
    else:                                              # C-domain: the downstream corner (x1, R)
        body_x1 = old[0] - p["downstream"] * L
        p["downstream"] = max((x - body_x1) / L, 1e-6)
        p["radius"] = max(y / L, 1e-6)
    return new


def replace_operation(document, op):
    doc = document.copy()
    doc.replace(op)
    return doc


# ---- texts ----------------------------------------------------------------------------------------------

def mm(value) -> str:
    return f"{value / MM:.6g}"


class Shown:
    """How the Geometry summary and the Properties panel write lengths, areas and volumes: in the user's
    length and area units (prefs: aeroflowsim.units.UnitPreferences), or in mm, mm² and mm³ like the
    workspace itself (prefs None). Volumes use the length unit cubed."""

    def __init__(self, prefs=None):
        from aeroflowsim.units import QUANTITIES
        self.length = prefs.unit_for("m") if prefs is not None else QUANTITIES["length"][1]["mm"]
        self.area = prefs.unit_for("m²") if prefs is not None else QUANTITIES["area"][1]["mm²"]

    def len(self, value) -> str:
        return f"{self.length.from_si(float(value)):.6g}"

    def area_text(self, value) -> tuple:
        return f"{self.area.from_si(float(value)):.6g}", self.area.name

    def volume_text(self, value) -> tuple:
        factor = self.length.from_si(1.0) ** 3
        return f"{float(value) * factor:.6g}", f"{self.length.name}³"


def selection_rows(built, selection, prefs=None) -> list:
    """(property, value, unit) rows describing the selection (lengths in the user's units, see Shown)."""
    if not selection:
        return []
    u = Shown(prefs)
    mm, unit = u.len, u.length.name
    if len(selection) > 1:
        counts = {}
        for kind, _ in selection:
            counts[kind] = counts.get(kind, 0) + 1
        rows = [(f"Selected {k}s", str(n), "") for k, n in counts.items()]
        length = sum(built.edges[e].length for k, e in selection if k == "edge")
        if length:
            rows.append(("Total edge length", mm(length), unit))
        return rows
    kind, entity = selection[0]
    if kind == "edge":
        e = built.edges[entity]
        b = built.names.get(entity)
        return [("Edge", e.id, ""), ("Kind", e.kind, ""), ("Length", mm(e.length), unit),
                ("Start x, y", f"{mm(e.points[0, 0])}, {mm(e.points[0, 1])}", unit),
                ("End x, y", f"{mm(e.points[-1, 0])}, {mm(e.points[-1, 1])}", unit),
                ("Boundary", f"{b.name} ({b.type})" if b else ("inside the fluid" if len(e.faces) > 1 else
                                                                "no name yet" if e.faces else "free curve"), ""),
                ("Inflation", "yes" if b and b.inflation else "no", "")]
    if kind == "vertex":
        v = built.vertices[entity]
        rows = [("Point x", mm(v.xy[0]), unit), ("Point y", mm(v.xy[1]), unit), ("Edges here", str(len(v.edges)), "")]
        if len(v.edges) == 2:
            rows.append(("Corner angle", f"{corner_angle(built, v):.4g}", "°"))
        return rows
    f = built.faces[entity]
    rows = [("Face", f.id, ""), ("Role", f.role, ""), ("Area", *u.area_text(f.area)),
            ("Centroid x, y", f"{mm(f.centroid[0])}, {mm(f.centroid[1])}", unit), ("Holes", str(len(f.loops) - 1), "")]
    if built.axisymmetric:
        rows.append(("Volume of revolution", *u.volume_text(2 * math.pi * f.area * f.centroid[1])))
    return rows


def corner_angle(built, vertex) -> float:
    """Angle [deg] between the two edges at a vertex (180 = straight on)."""
    dirs = []
    for e in vertex.edges[:2]:
        p = built.edges[e].points
        a, b = (p[0], p[1]) if np.linalg.norm(p[0] - vertex.xy) < np.linalg.norm(p[-1] - vertex.xy) else (p[-1], p[-2])
        dirs.append((b - a) / max(np.linalg.norm(b - a), 1e-300))
    return float(np.degrees(np.arccos(np.clip(np.dot(dirs[0], dirs[1]), -1.0, 1.0))))


def history_rows(document, built) -> list:
    """(operation id, text, state) per operation; state "ok", "failed", "suppressed", "not run" or "template"."""
    rows, after_failure = [], False
    for op in document.operations:
        if op.suppressed:
            state = "suppressed"
        elif after_failure:
            state = "not run"
        elif op.id == built.failed_operation:
            state, after_failure = "failed", True
        else:
            state = "template" if op.type in TEMPLATE_TYPES else "ok"
        rows.append((op.id, op.summary(), state))
    return rows


# ---- constraints and dimensions of sketches (geometry_model/constraints.py) -------------------------

CONSTRAINTS = (   # (kind, menu text, what to select)
    ("horizontal", "Horizontal", "a line"),
    ("vertical", "Vertical", "a line"),
    ("parallel", "Parallel", "two lines"),
    ("perpendicular", "Perpendicular", "two lines"),
    ("tangent", "Tangent", "a line and an arc / circle, or two arcs"),
    ("equal", "Equal", "two lines (lengths) or two arcs / circles (radii)"),
    ("coincident", "Coincident", "two points"),
    ("point_on", "Point on curve", "a point and a line / arc / circle"),
    ("fix", "Fix", "a point"),
    ("dimension", "Dimension", "a line (length), an arc / circle (radius), two points (distance) or two "
                               "lines (angle)"),
)


def _sketch_entity(edge_id, document):
    """(sketch operation, entity index) of a sketch edge id "opN:eK" / "opN:eK.2", or ValueError."""
    op_id, _, rest = edge_id.partition(":")
    try:
        op = document.find(op_id)
    except KeyError:
        op = None
    if op is None or op.type != "sketch_group" or not rest.startswith("e"):
        raise ValueError("Constraints apply to sketched geometry (drawn with the Sketch tools).")
    return op, int(rest[1:].split(".")[0].split("#")[0]) - 1


def _solved(op):
    """(points, entities) of a sketch as built: after solving its constraints (what the user sees)."""
    pts = np.asarray(op.params["points"], dtype=float).reshape(-1, 2)
    if not op.params["constraints"]:
        return pts, op.params["entities"]
    from aeroflowsim.geometry_model.constraints import solve
    result = solve(pts, op.params["entities"], op.params["constraints"])
    return (pts, op.params["entities"]) if result.conflicting else (result.points, result.entities)


def _sketch_point(vertex, document):
    """(sketch operation, point index) of a selected corner point of a sketch, or ValueError."""
    for edge_id in vertex.edges:
        try:
            op, _ = _sketch_entity(edge_id, document)
        except ValueError:
            continue
        pts = _solved(op)[0]
        d = np.linalg.norm(pts - vertex.xy, axis=1)
        k = int(d.argmin())
        if d[k] <= 1e-9 * max(1.0, float(np.abs(pts).max())):
            return op, k
    raise ValueError("Constraints apply to points of sketched geometry (drawn with the Sketch tools).")


def constraint_for(kind, selection, built, document):
    """(sketch operation id, new constraint dict) for a constraint kind and the selection; ValueError
    says what to select. A "dimension" gets the CURRENT value (the window then asks for the new one)."""
    edges = [e for k, e in selection if k == "edge"]
    points = [built.vertices[v] for k, v in selection if k == "vertex"]
    ents = [_sketch_entity(e, document) for e in edges]
    pts = [_sketch_point(v, document) for v in points]
    ops = {op.id for op, _ in ents + pts}
    if len(ops) > 1:
        raise ValueError("Select entities of one sketch (constraints work inside a sketch).")
    what = dict((k, w) for k, _, w in CONSTRAINTS)[kind]
    fail = ValueError(f"{dict((k, t) for k, t, _ in CONSTRAINTS)[kind]}: select {what}.")
    if not ops:
        raise fail
    op = (ents + pts)[0][0]
    types = [op.params["entities"][i]["type"] for _, i in ents]
    if kind in ("horizontal", "vertical") and len(ents) == 1 and not pts and types == ["line"]:
        return op.id, {"type": kind, "e": ents[0][1]}
    if kind in ("parallel", "perpendicular") and len(ents) == 2 and types == ["line", "line"]:
        return op.id, {"type": kind, "e": [ents[0][1], ents[1][1]]}
    if kind == "tangent" and len(ents) == 2 and "spline" not in types and types.count("line") < 2:
        return op.id, {"type": kind, "e": [ents[0][1], ents[1][1]]}
    if kind == "equal" and len(ents) == 2 and (types.count("line") in (0, 2)) and "spline" not in types:
        return op.id, {"type": kind, "e": [ents[0][1], ents[1][1]]}
    if kind == "coincident" and len(pts) == 2 and not ents:
        return op.id, {"type": kind, "p": [pts[0][1], pts[1][1]]}
    if kind == "point_on" and len(pts) == 1 and len(ents) == 1 and types[0] != "spline":
        return op.id, {"type": kind, "p": pts[0][1], "e": ents[0][1]}
    P, E = _solved(op)
    if kind == "fix" and len(pts) == 1 and not ents:
        xy = P[pts[0][1]]
        return op.id, {"type": kind, "p": pts[0][1], "at": [float(xy[0]), float(xy[1])]}
    if kind == "dimension":
        if len(ents) == 1 and not pts and types[0] == "line":
            a, b = (P[i] for i in E[ents[0][1]]["p"])
            return op.id, {"type": "length", "e": ents[0][1], "value": float(np.linalg.norm(b - a))}
        if len(ents) == 1 and not pts and types[0] in ("arc", "circle"):
            e = E[ents[0][1]]
            r = float(e["r"]) if e["type"] == "circle" else float(np.linalg.norm(P[e["p"][0]] - P[e["c"]]))
            return op.id, {"type": "radius", "e": ents[0][1], "value": r}
        if len(pts) == 2 and not ents:
            i, j = pts[0][1], pts[1][1]
            return op.id, {"type": "distance", "p": [i, j], "value": float(np.linalg.norm(P[j] - P[i]))}
        if len(ents) == 2 and types == ["line", "line"]:
            d = [P[E[k]["p"][1]] - P[E[k]["p"][0]] for _, k in ents]
            angle = math.degrees(math.atan2(d[0][0] * d[1][1] - d[0][1] * d[1][0], d[0] @ d[1]))
            return op.id, {"type": "angle", "e": [ents[0][1], ents[1][1]], "value": round(angle, 6)}
    raise fail


def _with_constraints(document, op_id, constraints):
    """A new document whose sketch op_id has these constraints. Its drawn points are moved to the
    solution, so the next solve starts from what the user sees (unless the constraints conflict:
    then the drawing is kept and the replay reports the conflict)."""
    from aeroflowsim.geometry_model import operation_from_dict
    doc = document.copy()
    op = operation_from_dict(doc.find(op_id).to_dict())
    op.params["constraints"] = constraints
    if constraints:
        from aeroflowsim.geometry_model.constraints import solve
        result = solve(np.asarray(op.params["points"], dtype=float).reshape(-1, 2), op.params["entities"],
                       constraints)
        if not result.conflicting:
            op.params["points"] = result.points.tolist()
            op.params["entities"] = result.entities
    doc.replace(op)
    return doc


def add_constraint(document, op_id, constraint):
    """A new document with the constraint added to the sketch op_id."""
    return _with_constraints(document, op_id, list(document.find(op_id).params["constraints"]) + [constraint])


def set_constraint(document, op_id, index, value=None, remove=False):
    """A new document with constraint `index` of a sketch changed to `value`, or removed."""
    cons = list(document.find(op_id).params["constraints"])
    if remove:
        cons.pop(index)
    else:
        cons[index] = {**cons[index], "value": float(value)}
    return _with_constraints(document, op_id, cons)


def constraint_text(c) -> str:
    """One line for the list of a sketch's constraints, e.g. "length of entity 1 = 30 mm"."""
    kind = c["type"]
    if kind in ("length", "radius"):
        return f"{kind} of entity {c['e'] + 1} = {c['value'] * 1e3:.6g} mm"
    if kind == "angle":
        return f"angle from entity {c['e'][0] + 1} to {c['e'][1] + 1} = {c['value']:.6g}°"
    if kind in ("distance", "distance_x", "distance_y"):
        return f"{kind.replace('_', ' ')} point {c['p'][0] + 1} to {c['p'][1] + 1} = {c['value'] * 1e3:.6g} mm"
    if "e" in c and isinstance(c["e"], list):
        return f"{kind} entities {c['e'][0] + 1} and {c['e'][1] + 1}"
    if kind == "point_on":
        return f"point {c['p'] + 1} on entity {c['e'] + 1}"
    if kind == "coincident":
        return f"coincident points {c['p'][0] + 1} and {c['p'][1] + 1}"
    if kind == "fix":
        return f"point {c['p'] + 1} fixed"
    return f"{kind} entity {c['e'] + 1}"



# =================================================================================================
# The 3D workspace (geometry_model/operations3d.py): the logic of gui/steps/geometry3d.py
# =================================================================================================
#
# Selection: [(kind, id)] with kind "face", "body" or "edge" (stable ids, see geometry_model/built3d.py).
# Visibility (hide / show / isolate) and the section plane are VIEW settings, like the camera: not in the history
# and not undone (as in SpaceClaim and Fluent Meshing); every geometry edit is a history operation.

from aeroflowsim.geometry_model.operations3d import (  # noqa: E402  (the 3D section of this module)
    TEMPLATE_TYPES_3D, Boolean3D, Box, Cone, Cylinder, Delete3D, Enclosure3D, Extrude, ImportSolid, NameFaces,
    Refinement3D, Revolve, SetRole3D, Sphere, Transform3D)

POINT_KIND = "points"       # a Field kind: a list of [x, y] points, typed in mm as "x y; x y; ..."
_XYZ = ("x", "y", "z")

FIELDS.update({
    "box": (Field("x0", "Corner x", "length"), Field("y0", "Corner y", "length"), Field("z0", "Corner z", "length"),
            Field("dx", "Length x", "length"), Field("dy", "Length y", "length"), Field("dz", "Length z", "length"),
            Field("role", "The body is", "choice", ROLE_CHOICES)),
    "cylinder": (Field("x", "Base centre x", "length"), Field("y", "Base centre y", "length"),
                 Field("z", "Base centre z", "length"), Field("ax", "Axis x (its length)", "length"),
                 Field("ay", "Axis y (its length)", "length"), Field("az", "Axis z (its length)", "length"),
                 Field("radius", "Radius", "length"), Field("role", "The body is", "choice", ROLE_CHOICES)),
    "cone": (Field("x", "Base centre x", "length"), Field("y", "Base centre y", "length"),
             Field("z", "Base centre z", "length"), Field("ax", "Axis x (its length)", "length"),
             Field("ay", "Axis y (its length)", "length"), Field("az", "Axis z (its length)", "length"),
             Field("r1", "Base radius", "length"), Field("r2", "Top radius (0 = a tip)", "length"),
             Field("role", "The body is", "choice", ROLE_CHOICES)),
    "sphere": (Field("xc", "Centre x", "length"), Field("yc", "Centre y", "length"), Field("zc", "Centre z", "length"),
               Field("radius", "Radius", "length"), Field("role", "The body is", "choice", ROLE_CHOICES)),
    "import_solid": (
        Field("unit", "Unit of the numbers", "choice", (("file", "As the file says"),) + _choices(UNITS)),
        Field("role", "The solids are", "choice", ROLE_CHOICES)),
    "revolve": (
        Field("profile", "Profile", "choice", (("points", "Points (x, r)"), ("wall", "Nozzle wall file (x_mm,r_mm)"))),
        Field("points", "Points x r (mm), closed", POINT_KIND, show_if=("profile", ("points",)),
              help="The profile in the x-r plane, e.g. 0 0; 100 0; 100 20; 0 40 (closed automatically). It is "
                   "turned about the x axis."),
        Field("angle", "Angle of revolution", "angle"),
        Field("role", "The body is", "choice", ROLE_CHOICES)),
    "extrude": (
        Field("points", "Outline x y (mm), closed", POINT_KIND,
              help="The outline in the x-y plane, e.g. 0 0; 100 0; 100 50; 0 50 (closed automatically)."),
        Field("z0", "Plane z", "length"), Field("length", "Extrude by (along z)", "length"),
        Field("role", "The body is", "choice", ROLE_CHOICES)),
    "transform_3d": (
        Field("kind", "Transform", "choice", _choices(Transform3D.KINDS)),
        Field("dx", "Move x", "length", show_if=("kind", ("move",))),
        Field("dy", "Move y", "length", show_if=("kind", ("move",))),
        Field("dz", "Move z", "length", show_if=("kind", ("move",))),
        Field("cx", "Centre x", "length", show_if=("kind", ("rotate", "scale", "mirror"))),
        Field("cy", "Centre y", "length", show_if=("kind", ("rotate", "scale", "mirror"))),
        Field("cz", "Centre z", "length", show_if=("kind", ("rotate", "scale", "mirror"))),
        Field("ax", "Axis / normal x", "number", show_if=("kind", ("rotate", "mirror"))),
        Field("ay", "Axis / normal y", "number", show_if=("kind", ("rotate", "mirror"))),
        Field("az", "Axis / normal z", "number", show_if=("kind", ("rotate", "mirror"))),
        Field("angle", "Angle", "angle", show_if=("kind", ("rotate",))),
        Field("factor", "Factor", "number", show_if=("kind", ("scale",))),
        Field("copy", "Transform a copy (keep the original)", "bool")),
    "boolean_3d": (Field("kind", "Boolean", "choice", _choices(Boolean3D.KINDS)),),
    "set_role_3d": (Field("role", "Mark as", "choice", ROLE_CHOICES),),
    "fluid_zones_3d": ZONE_FIELDS,
    "edge_size_3d": (Field("size", "Cell size on the edges", "length"),),
    "fillet_3d": (Field("radius", "Radius", "length"),),
    "chamfer_3d": (Field("distance", "Distance", "length"),),
    "split_body_3d": (
        Field("x", "Point on the plane x", "length"), Field("y", "Point on the plane y", "length"),
        Field("z", "Point on the plane z", "length"), Field("nx", "Normal x", "number"),
        Field("ny", "Normal y", "number"), Field("nz", "Normal z", "number")),
    "nozzle_region_3d": (
        Field("kind", "Region", "choice", (("plume", "Plume region behind the outlet"),
                                           ("plenum", "Inlet plenum in front of the inlet"))),
        Field("length", "Length", "diameters", help="In diameters of the nozzle's outlet (plume) or inlet (plenum)."),
        Field("radius", "Radius", "diameters", help="In the same diameters; more than 0.5 (wider than the face).")),
    "enclosure_3d": (
        Field("kind", "Shape", "choice", _choices(Enclosure3D.KINDS)),
        Field("upstream", "Upstream", "ratio", show_if=("kind", ("box", "cylinder"))),
        Field("downstream", "Downstream", "ratio", show_if=("kind", ("box", "cylinder"))),
        Field("lateral", "To the sides", "ratio", show_if=("kind", ("box",))),
        Field("radius", "Radius", "ratio", show_if=("kind", ("cylinder", "sphere"))),
        Field("half", "Half domain (symmetry plane y = 0)", "bool")),
    "name_faces": (
        Field("name", "Boundary name", "text"),
        Field("kind", "Type", "choice", tuple((k, v[0]) for k, v in BOUNDARY_TYPES.items())),
        Field("inflation", "Prism layers on this wall", "bool")),
    "refinement_3d": (
        Field("shape", "Shape", "choice", _choices(Refinement3D.SHAPES)),
        Field("x0", "x min / axis start x", "length", show_if=("shape", ("box", "cylinder"))),
        Field("y0", "y min / axis start y", "length", show_if=("shape", ("box", "cylinder"))),
        Field("z0", "z min / axis start z", "length", show_if=("shape", ("box", "cylinder"))),
        Field("x1", "x max / axis end x", "length", show_if=("shape", ("box", "cylinder"))),
        Field("y1", "y max / axis end y", "length", show_if=("shape", ("box", "cylinder"))),
        Field("z1", "z max / axis end z", "length", show_if=("shape", ("box", "cylinder"))),
        Field("xc", "Centre x", "length", show_if=("shape", ("sphere",))),
        Field("yc", "Centre y", "length", show_if=("shape", ("sphere",))),
        Field("zc", "Centre z", "length", show_if=("shape", ("sphere",))),
        Field("radius", "Radius", "length", show_if=("shape", ("sphere", "cylinder"))),
        Field("size", "Cell size", "length")),
})

_plain_to_text, _plain_from_text = to_text, from_text


def to_text(field, value) -> str:  # noqa: F811  (the 2D version, plus point lists)
    """The value as shown in a field (lengths in mm; point lists as x y; x y ... in mm)."""
    if field.kind == POINT_KIND:
        return "; ".join(f"{to_length(x):.8g} {to_length(y):.8g}" for x, y in value)
    return _plain_to_text(field, value)


def from_text(field, text):  # noqa: F811
    """The typed text as a value (lengths and point lists back to metres); ValueError naming the problem."""
    if field.kind != POINT_KIND:
        return _plain_from_text(field, text)
    points = []
    parts = [p.strip() for p in str(text).replace(",", " ").split(";") if p.strip()]
    for k, part in enumerate(parts, start=1):
        numbers = part.split()
        try:
            if len(numbers) != 2:
                raise ValueError
            points.append([from_length(numbers[0]), from_length(numbers[1])])
        except ValueError:
            raise ValueError(f"{field.label}: point {k} ({part}) must be two numbers, x and y") from None
    if len(points) < 3:
        raise ValueError(f"{field.label}: at least three points are needed")
    return points


# The 3D tool bar: (operation kind, button text, tooltip); the bodies go into one menu button.
BODIES_3D = (("box", "Box…", "A box"), ("cylinder", "Cylinder…", "A cylinder"), ("sphere", "Sphere…", "A sphere"),
             ("cone", "Cone…", "A cone or truncated cone"),
             ("revolve", "Revolve…", "A body of revolution about the x axis, from a profile or a nozzle wall file"),
             ("extrude", "Extrude…", "A prism: an outline in the x-y plane pulled along z"))
TOOLS_3D = (("transform_3d", "Transform…", "Move, rotate, scale or mirror the selected bodies (or everything)"),
            ("boolean_3d", "Boolean…", "Union, subtract or intersect the selected bodies (first = the one kept)"),
            ("set_role_3d", "Fluid / solid…", "Mark the selected bodies as fluid (meshed) or solid (cut out)"),
            ("fluid_zones_3d", "Fluid zones…", "Make the selected fluid bodies separate cell zones sharing their faces "
             "(the last selected wins where they overlap: e.g. the enclosure, then a plume region)"),
            ("nozzle_region_3d", "Plume / plenum…", "A plume region behind the nozzle outlet or an inlet plenum in "
             "front of its inlet, as its own cell zone (the nozzle axis is the x axis)"),
            ("edge_size_3d", "Edge size…", "A local cell size along the selected edges (pick edges with the Edges "
             "filter)"),
            ("fillet_3d", "Fillet…", "Round the selected edges of a body"),
            ("chamfer_3d", "Chamfer…", "Cut the selected edges of a body with a flat chamfer"),
            ("split_body_3d", "Split by plane…", "Split the selected bodies (or all) by a plane into pieces that share "
             "the cut face"),
            ("delete_3d", "Delete", "Delete the selected bodies (Del)"),
            ("enclosure_3d", "Enclosure…", "Put a fluid domain (box, cylinder, sphere) round the solid bodies"),
            ("name_faces", "Name boundary…", "Give the selected faces a boundary name and type (a mesh patch)"),
            ("refinement_3d", "Refinement…", "A box, sphere or cylinder with smaller cells"))
NEEDS_BODIES = ("boolean_3d", "set_role_3d", "delete_3d", "fluid_zones_3d")
NO_DIALOG_3D = ("delete_3d",)     # added at once (no settings to ask for)
SECTION_AXES = ("none", "x", "y", "z")


def bodies_of(selection, built) -> list:
    """Body ids of the selection (a face or edge counts as the bodies it belongs to), in selection order."""
    out = []
    for kind, entity in selection:
        if kind == "body":
            found = [entity]
        elif kind == "face" and entity in built.faces:
            found = built.faces[entity].bodies
        elif kind == "edge" and entity in built.edges:
            found = [b for f in built.edges[entity].faces for b in built.faces[f].bodies]
        else:
            found = []
        out += [b for b in found if b not in out]
    return out


def faces_of_3d(selection, built) -> list:
    """Face ids of the selection (a body counts as all its faces)."""
    out = []
    for kind, entity in selection:
        if kind == "face":
            found = [entity]
        elif kind == "body" and entity in built.bodies:
            found = built.bodies[entity].faces
        else:
            found = []
        out += [f for f in found if f not in out and f in built.faces]
    return out


def selection_centre_3d(selection, built):
    """The centre of the selected faces (area-weighted), or of the bounding box of everything [m]."""
    faces = faces_of_3d(selection, built)
    if faces:
        areas = np.array([built.faces[f].area for f in faces])
        return np.average([built.faces[f].centroid for f in faces], axis=0, weights=np.maximum(areas, 1e-300))
    box = built.bbox()
    return np.zeros(3) if box is None else 0.5 * (np.array(box[:3]) + np.array(box[3:]))


def operation_for_3d(kind, selection, built):
    """A new 3D operation of `kind`, pre-filled from the selection and the size of the geometry; ValueError if the
    selection does not fit (e.g. a boolean needs two bodies)."""
    empty = built is None or built.empty
    L = 0.1 if empty else built.reference_length()                      # [m]
    c = np.zeros(3) if empty else selection_centre_3d(selection, built)
    bodies = [] if built is None else bodies_of(selection, built)
    r = 0.5 * L
    if kind == "box":
        return Box(x0=float(c[0] - r), y0=float(c[1] - r), z0=float(c[2] - r), dx=L, dy=L, dz=L)
    if kind == "cylinder":
        return Cylinder(x=float(c[0] - r), y=float(c[1]), z=float(c[2]), ax=L, radius=0.25 * L)
    if kind == "cone":
        return Cone(x=float(c[0] - r), y=float(c[1]), z=float(c[2]), ax=L, r1=0.25 * L, r2=0.0)
    if kind == "sphere":
        return Sphere(xc=float(c[0]), yc=float(c[1]), zc=float(c[2]), radius=r)
    if kind == "revolve":
        return Revolve(points=[[0.0, 0.0], [L, 0.0], [L, 0.2 * L], [0.0, 0.2 * L]])
    if kind == "extrude":
        return Extrude(points=[[0.0, 0.0], [L, 0.0], [L, 0.5 * L], [0.0, 0.5 * L]], length=L)
    if kind == "import_solid":
        return ImportSolid()
    if kind == "transform_3d":
        return Transform3D(targets=bodies, cx=float(c[0]), cy=float(c[1]), cz=float(c[2]))
    if kind == "enclosure_3d":
        return Enclosure3D()
    if kind in ("edge_size_3d", "fillet_3d", "chamfer_3d"):
        edges = [e for k, e in selection if k == "edge"]
        if not edges:
            raise ValueError("Select the edges first: switch the selection filter to Edges and click them "
                             "(Shift or Ctrl adds).")
        from aeroflowsim.geometry_model import operations3d as ops3
        shortest = min(built.edges[e].length for e in edges) if built is not None else L
        if kind == "edge_size_3d":
            return ops3.EdgeSize3D(edges=edges, size=float(f"{0.05 * shortest:.2g}"))
        if kind == "fillet_3d":
            return ops3.Fillet3D(edges=edges, radius=float(f"{0.1 * shortest:.2g}"))
        return ops3.Chamfer3D(edges=edges, distance=float(f"{0.1 * shortest:.2g}"))
    if kind == "split_body_3d":
        from aeroflowsim.geometry_model.operations3d import SplitBody3D
        return SplitBody3D(bodies=bodies, x=float(c[0]), y=float(c[1]), z=float(c[2]))
    if kind == "nozzle_region_3d":
        from aeroflowsim.geometry_model.operations3d import NozzleRegion3D
        return NozzleRegion3D(nozzle=bodies[0] if bodies else "")
    if kind == "refinement_3d":
        return Refinement3D(shape="sphere", xc=float(c[0]), yc=float(c[1]), zc=float(c[2]), radius=L,
                            x0=float(c[0] - L), y0=float(c[1] - L), z0=float(c[2] - L), x1=float(c[0] + L),
                            y1=float(c[1] + L), z1=float(c[2] + L), size=L / 50.0)
    if kind == "shell_3d":
        from aeroflowsim.geometry_model.operations3d import Shell3D
        faces = [] if built is None else faces_of_3d(selection, built)
        if not bodies:
            raise ValueError("Select the face(s) of the body that become the openings (or one face of a closed body "
                             "and then remove it from the Open faces list).")
        if len(bodies) > 1:
            raise ValueError("Shell one body at a time: the selected faces belong to more than one body.")
        thin = min(float(np.ptp(np.vstack([built.faces[f].box.reshape(2, 3) for f in built.bodies[bodies[0]].faces]),
                                axis=0).min()), L)
        return Shell3D(body=bodies[0], open=[f for f in faces if bodies[0] in built.faces[f].bodies],
                       thickness=float(f"{0.05 * thin:.2g}"))
    if kind == "pattern_3d" and bodies:
        from aeroflowsim.geometry_model.operations3d import Pattern3D
        box = np.vstack([built.faces[f].box.reshape(2, 3) for b in bodies for f in built.bodies[b].faces])
        step = 1.5 * float(np.ptp(box[:, 0]))
        return Pattern3D(bodies=bodies, dx=float(f"{step:.3g}"))
    if kind in NEEDS_BODIES and not bodies:
        raise ValueError("Select the bodies first (click a face of each; Shift or Ctrl adds).")
    if kind == "boolean_3d":
        if len(bodies) < 2:
            raise ValueError("A boolean needs two bodies: click a face of the body to keep, then (Shift) one of the tool.")
        return Boolean3D(kind="subtract", objects=bodies[:1], tools=bodies[1:])
    if kind == "set_role_3d":
        return SetRole3D(bodies=bodies, role=SOLID)
    if kind == "fluid_zones_3d":
        if len(bodies) < 2:
            raise ValueError("Fluid zones need two fluid bodies: click the enclosure, then (Shift) the region.")
        from aeroflowsim.geometry_model.operations3d import FluidZones3D
        return FluidZones3D(bodies=bodies, name="zone2")
    if kind == "delete_3d":
        return Delete3D(bodies=bodies)
    if kind == "name_faces":
        faces = [] if built is None else faces_of_3d(selection, built)
        if not faces:
            raise ValueError("Select the faces to name first (click them; Shift or Ctrl adds; or drag a box in Box mode).")
        first = built.names.get(faces[0])
        return NameFaces(faces=faces, name=first.name if first else "wall", kind=first.type if first else "wall",
                         inflation=bool(first.inflation) if first else False)
    raise ValueError(f"unknown 3D operation '{kind}'")


# ---- names of the faces (Boundaries tab) ------------------------------------------------------------

UNNAMED = "(no name)"


def boundary_rows_3d(built) -> list:
    """[(name, type, number of faces, prism layers, how named)] of the fluid's boundary; unnamed faces last."""
    rows = []
    for name, (kind, faces) in built.patches().items():
        origins = {built.names[f].origin for f in faces}
        rows.append((name, kind, len(faces), "yes" if any(built.names[f].inflation for f in faces) else "",
                     "you" if "user" in origins else "automatic"))
    unnamed = [f for f in built.boundary_faces() if f not in built.names]
    if unnamed:
        rows.append((UNNAMED, "", len(unnamed), "", "name them"))
    return rows


def faces_named_3d(built, name) -> list:
    """The boundary faces called `name` (UNNAMED: those without a name)."""
    if name == UNNAMED:
        return [f for f in built.boundary_faces() if f not in built.names]
    return [f for f in built.boundary_faces() if f in built.names and built.names[f].name == name]


def rename_boundary_3d(document, built, old, new):
    """A new document in which the boundary `old` is called `new` on all its faces (same type and layers)."""
    faces = faces_named_3d(built, old)
    if not faces or old == UNNAMED:
        raise ValueError(f"There is no boundary called '{old}'.")
    first = built.names[faces[0]]
    doc = document.copy()
    doc.add(NameFaces(faces=faces, name=new, kind=first.type, inflation=first.inflation))
    return doc


def set_boundary_type_3d(document, built, name, kind, inflation=None):
    """A new document in which the boundary `name` has the type `kind` (and prism layers on/off, if given)."""
    faces = faces_named_3d(built, name)
    if not faces or name == UNNAMED:
        raise ValueError(f"There is no boundary called '{name}'.")
    keep = any(built.names[f].inflation for f in faces) if inflation is None else bool(inflation)
    doc = document.copy()
    doc.add(NameFaces(faces=faces, name=name, kind=kind, inflation=keep and kind == "wall"))
    return doc


def suggestions_3d(built) -> dict:
    """{face id: Boundary} suggested for the boundary faces without a name (the user accepts or changes them):
    a flat face across the flow (normal along x) at the smallest x of the geometry -> inlet, at the largest x ->
    outlet; a flat face on y = 0 -> symmetry; every other face -> wall."""
    from aeroflowsim.geometry_model.built3d import Boundary
    unnamed = [built.faces[f] for f in built.boundary_faces() if f not in built.names]
    box = built.bbox()
    if not unnamed or box is None:
        return {}
    tol = 1e-9 * built.size

    def flat(f, k):
        return f.kind == "plane" and f.box is not None and f.box[k + 3] - f.box[k] <= tol

    out = {}
    for f in unnamed:
        if flat(f, 0) and abs(f.centroid[0] - box[0]) <= tol:
            out[f.id] = Boundary("inlet", "inlet")
        elif flat(f, 0) and abs(f.centroid[0] - box[3]) <= tol:
            out[f.id] = Boundary("outlet", "outlet")
        elif flat(f, 1) and abs(f.centroid[1]) <= tol:
            out[f.id] = Boundary("symmetry", "symmetry")
        else:
            out[f.id] = Boundary("wall", "wall")
    return out


def accept_suggestions_3d(document, built):
    """A new document with one Name boundary operation per suggested name; None if there is nothing to accept.
    Suggested walls have their prism-layer tick on, so the template's prism-layer input switches layers on them."""
    groups = {}
    for face_id, b in suggestions_3d(built).items():
        groups.setdefault((b.name, b.type), []).append(face_id)
    if not groups:
        return None
    doc = document.copy()
    for (name, kind), faces in sorted(groups.items()):
        doc.add(NameFaces(faces=sorted(faces), name=name, kind=kind, inflation=kind == "wall"))
    return doc


# ---- view settings: visibility, section plane, box selection -----------------------------------------

class Visibility:
    """Which faces are hidden (a view setting: not in the history, not undone). Ids that no longer exist after an
    edit are simply ignored."""

    def __init__(self):
        self.hidden = set()

    def hide(self, faces):
        self.hidden |= set(faces)

    def show_all(self):
        self.hidden = set()

    def isolate(self, faces, built):
        """Show only these faces (nothing changes if none are given)."""
        keep = set(faces)
        if keep:
            self.hidden = {f for f in built.faces if f not in keep}

    def visible(self, built) -> list:
        return [f for f in built.faces if f not in self.hidden]


def section_plane(built, axis, fraction):
    """(origin (3,), normal (3,)) of a section plane across the geometry: normal along `axis` ("x", "y" or "z"), at
    `fraction` (0 .. 1) of the bounding box; None for "none". The view cuts away the part on the - side (the side the default iso view looks from)."""
    if axis not in _XYZ or built is None or built.bbox() is None:
        return None
    box = np.asarray(built.bbox(), dtype=float)
    k = _XYZ.index(axis)
    origin = 0.5 * (box[:3] + box[3:])
    origin[k] = box[k] + float(np.clip(fraction, 0.0, 1.0)) * (box[k + 3] - box[k])
    normal = np.zeros(3)
    normal[k] = 1.0
    return origin, normal


def faces_in_rectangle(projected, rect, touching=False) -> list:
    """Faces inside a screen rectangle (box selection). projected: {face id: (n, 2) screen points of its drawing};
    rect: (x0, y0, x1, y1) [px]. A face is taken when ALL its points are inside (a box dragged left to right, as in
    CAD programs) or, with touching=True (dragged right to left), when ANY point is."""
    x0, x1 = sorted((rect[0], rect[2]))
    y0, y1 = sorted((rect[1], rect[3]))
    out = []
    for face_id, pts in projected.items():
        pts = np.asarray(pts, dtype=float).reshape(-1, 2)
        if not len(pts):
            continue
        inside = (pts[:, 0] >= x0) & (pts[:, 0] <= x1) & (pts[:, 1] >= y0) & (pts[:, 1] <= y1)
        if inside.any() if touching else inside.all():
            out.append(face_id)
    return out


def toggle_selection(selection, item, add) -> list:
    """The selection after a click on `item` ((kind, id), or None for empty space): add=True (Shift / Ctrl) adds or
    removes it; otherwise it becomes the only selected item (a click on empty space clears)."""
    if item is None:
        return list(selection) if add else []
    if not add:
        return [item]
    return [s for s in selection if s != item] if item in selection else list(selection) + [item]


# ---- texts ----------------------------------------------------------------------------------------

def selection_rows_3d(built, selection, prefs=None) -> list:
    """(property, value, unit) rows of the selection for the Properties panel (in the user's units)."""
    if not selection:
        return []
    u = Shown(prefs)
    length, unit = u.len, u.length.name
    if len(selection) == 2:
        rows = measure_rows_3d(built, selection[0], selection[1], prefs)
        if rows:
            return rows
    if len(selection) > 1:
        faces = faces_of_3d(selection, built)
        return [("Selected faces", str(len(faces)), ""),
                ("Total area", *u.area_text(sum(built.faces[f].area for f in faces))),
                ("Bodies", ", ".join(bodies_of(selection, built)), "")]
    kind, entity = selection[0]
    if kind == "edge" and entity in built.edges:
        e = built.edges[entity]
        return [("Edge", e.id, ""), ("Length", length(e.length), unit), ("Between faces", ", ".join(e.faces), "")]
    if kind == "body" and entity in built.bodies:
        b = built.bodies[entity]
        return [("Body", b.id, ""), ("Role", b.role, ""), ("Volume", *u.volume_text(b.volume)),
                ("Surface area", *u.area_text(b.area)), ("Faces", str(len(b.faces)), ""),
                ("Centroid x, y, z", ", ".join(length(v) for v in b.centroid), unit)]
    if entity not in built.faces:
        return []
    f = built.faces[entity]
    b = built.names.get(f.id)
    where = "no name yet" if f.id in built.boundary_faces() else "not on the fluid's boundary"
    return [("Face", f.id, ""), ("Kind", f.kind, ""), ("Area", *u.area_text(f.area)),
            ("Centroid x, y, z", ", ".join(length(v) for v in f.centroid), unit),
            ("Body", ", ".join(f.bodies), ""), ("Boundary", f"{b.name} ({b.type})" if b else where, ""),
            ("Prism layers", "yes" if b and b.inflation else "no", "")]


def _measure_points(built, item):
    """(points (n, 3) [m] of a picked face / edge / body, centroid (3,), plane normal or None, line direction or
    None). Faces use their drawing triangles (the distance between curved faces is then as close as the drawing)."""
    kind, entity = item
    if kind == "edge" and entity in built.edges:
        p = np.asarray(built.edges[entity].points, dtype=float)
        d = p[-1] - p[0]
        straight = np.linalg.norm(d) > 0 and np.allclose(
            np.linalg.norm(np.cross(p - p[0], d), axis=1) / np.linalg.norm(d), 0.0, atol=1e-9 * np.linalg.norm(d))
        return p, p.mean(axis=0), None, (d / np.linalg.norm(d) if straight else None)
    faces = [entity] if kind == "face" else built.bodies[entity].faces if kind == "body" and entity in built.bodies \
        else []
    faces = [built.faces[f] for f in faces if f in built.faces and built.faces[f].triangles is not None]
    if not faces:
        return None
    tris = np.vstack([f.triangles for f in faces])
    pts = np.vstack([tris.reshape(-1, 3), tris.mean(axis=1)])
    centre = (faces[0].centroid if kind == "face" else built.bodies[entity].centroid)
    normal = None
    if kind == "face" and faces[0].kind == "plane":
        n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        k = int(np.argmax(np.linalg.norm(n, axis=1)))
        normal = n[k] / np.linalg.norm(n[k])
    return pts, np.asarray(centre, dtype=float), normal, None


def measure_rows_3d(built, a, b, prefs=None) -> list:
    """Measure between two picked items (faces, edges, bodies): the distance between their centroids, the smallest
    distance between them, and the angle between planar faces / straight edges, as the Measure tool of a CAD
    program shows them. [] when the two cannot be measured."""
    pa, pb = _measure_points(built, a), _measure_points(built, b)
    if pa is None or pb is None:
        return []
    u = Shown(prefs)
    length, unit = u.len, u.length.name
    (xa, ca, na, da), (xb, cb, nb, db) = pa, pb
    rows = [("Measure", f"{a[1]}  to  {b[1]}", ""), ("Centroid distance", length(np.linalg.norm(cb - ca)), unit),
            ("Centroid dx, dy, dz", ", ".join(length(v) for v in cb - ca), unit)]
    if na is not None and nb is not None and abs(abs(na @ nb) - 1.0) < 1e-9:
        rows.append(("Distance between the parallel planes", length(abs((cb - ca) @ na)), unit))
    else:
        d = np.sqrt(((xa[:, None, :] - xb[None, :, :]) ** 2).sum(-1).min()) if len(xa) * len(xb) < 4e6 else None
        if d is not None:
            rows.append(("Smallest distance (from the drawing)", length(d), unit))
    def angle(v, w):
        return math.degrees(math.acos(min(1.0, abs(float(v @ w)))))
    if na is not None and nb is not None:
        rows.append(("Angle between the faces", f"{angle(na, nb):.4g}", "°"))
    elif da is not None and db is not None:
        rows.append(("Angle between the edges", f"{angle(da, db):.4g}", "°"))
    elif (na is not None and db is not None) or (da is not None and nb is not None):
        n, d = (na, db) if na is not None else (nb, da)
        rows.append(("Angle of the edge to the face", f"{90.0 - angle(n, d):.4g}", "°"))
    return rows


def summary_rows_3d(built, prefs=None) -> list:
    """The Dimensions tab of a 3D geometry: bodies, volumes, areas, size (in the user's units)."""
    u = Shown(prefs)
    rows = [("Bodies", str(len(built.bodies)), ""),
            ("Fluid bodies", str(len(built.bodies_with_role(FLUID))), ""),
            ("Solid bodies", str(len(built.bodies_with_role(SOLID))), ""),
            ("Fluid volume", *u.volume_text(built.fluid_volume())), ("Faces", str(len(built.faces)), "")]
    walls = [f for f in built.boundary_faces() if f in built.names and built.names[f].type == "wall"]
    if walls:
        rows.append(("Wall area", *u.area_text(sum(built.faces[f].area for f in walls))))
    box = built.bbox()
    if box is not None:
        rows += [(f"Size in {a}", u.len(box[k + 3] - box[k]), u.length.name) for k, a in enumerate(_XYZ)]
        rows.append(("Reference length L", u.len(built.reference_length()), u.length.name))
    return rows


def history_rows_3d(document, built) -> list:
    """As history_rows, with the 3D template steps marked "template"."""
    types = {op.id: op.type for op in document.operations}
    return [(i, text, "template" if state == "ok" and types[i] in TEMPLATE_TYPES_3D else state)
            for i, text, state in history_rows(document, built)]


# =============================================================================================
# Sketching on a plane in 3D (3D geometry sketching stage): the 2D workspace edits the sketch
# =============================================================================================
# A 3D sketch (operations3d.Sketch3D) is edited in the 2D sketch workspace, with every 2D tool, snap and constraint
# unchanged: the session turns the 3D step into a 2D history (the model's edges projected onto the plane as
# reference curves to snap to, then one SketchGroup per drawn shape) and every 2D edit back into a new 3D history,
# so each edit is one undo step of the 3D geometry.

FIELDS.update({
    "revolve_sketch": (
        Field("sketch", "Sketch (its step)", "text", help="The sketch step to revolve, e.g. op4."),
        Field("axis", "Axis", "text", help="x, y or z (the axis through the origin) or a line of the sketch, e.g. "
                                           "s2:e1 (draw it as a construction line)."),
        Field("angle", "Angle of revolution", "angle"),
        Field("role", "The body is", "choice", ROLE_CHOICES),
        Field("combine", "Result", "choice", (("new", "A new body"), ("join", "Joined to a body"),
                                              ("cut", "Cut from a body"))),
        Field("target", "That body", "text", show_if=("combine", ("join", "cut")),
              help="The body to join the new solid to or cut it from, e.g. op1.")),
    "extrude_sketch": (
        Field("sketch", "Sketch (its step)", "text", help="The sketch step to extrude, e.g. op4."),
        Field("distance", "Distance (along the plane normal)", "length",
              help="Negative: the other way (e.g. into the body for a pocket)."),
        Field("symmetric", "Half each way", "bool"),
        Field("draft", "Draft angle (+ the sides lean in)", "angle"),
        Field("role", "The body is", "choice", ROLE_CHOICES),
        Field("combine", "Result", "choice", (("new", "A new body"), ("join", "Joined to a body"),
                                              ("cut", "Cut from a body"))),
        Field("target", "That body", "text", show_if=("combine", ("join", "cut")),
              help="The body to join the new solid to or cut it from, e.g. op1.")),
    "shell_3d": (Field("thickness", "Wall thickness", "length"),
                 Field("inward", "The wall lies inside the outline", "bool")),
    "pattern_3d": (
        Field("kind", "Pattern", "choice", (("linear", "Linear (in a row)"), ("circular", "Circular (round an axis)"))),
        Field("count", "Number in all (with the original)", "number"),
        Field("dx", "Step x", "length", show_if=("kind", ("linear",))),
        Field("dy", "Step y", "length", show_if=("kind", ("linear",))),
        Field("dz", "Step z", "length", show_if=("kind", ("linear",))),
        Field("cx", "Axis through x", "length", show_if=("kind", ("circular",))),
        Field("cy", "Axis through y", "length", show_if=("kind", ("circular",))),
        Field("cz", "Axis through z", "length", show_if=("kind", ("circular",))),
        Field("ax", "Axis direction x", "number", show_if=("kind", ("circular",))),
        Field("ay", "Axis direction y", "number", show_if=("kind", ("circular",))),
        Field("az", "Axis direction z", "number", show_if=("kind", ("circular",))),
        Field("angle", "Angle between copies", "angle", show_if=("kind", ("circular",))),
        Field("join", "Join the copies into one body", "bool")),
})
BODIES_3D = BODIES_3D + (
    ("sketch_3d", "Sketch on a plane…", "Draw a profile with the mouse on a plane (or on the selected flat face), "
     "with snapping, constraints and dimensions, then revolve or extrude it"),
    ("revolve_sketch", "Revolve a sketch…", "Turn the closed outline of a sketch about an axis into a solid"),
    ("extrude_sketch", "Extrude a sketch…", "Pull the closed outline of a sketch along the plane's normal (with a "
     "draft angle if wanted)"))
TOOLS_3D = TOOLS_3D + (
    ("shell_3d", "Shell…", "Hollow the body of the selected faces into a wall; the selected faces become openings"),
    ("pattern_3d", "Pattern…", "Copies of the selected bodies in a row or round an axis"))
NEEDS_BODIES = NEEDS_BODIES + ("pattern_3d",)
SKETCH_KINDS = ("sketch_3d", "revolve_sketch", "extrude_sketch")


def sketch_ids(document) -> list:
    """Ids of the active 3D sketch steps, oldest first."""
    return [op.id for op in document.operations if op.type == "sketch_3d" and not op.suppressed]


def sketch_operation_for(kind, document, selection, built, current_row=-1):
    """A new Revolve / Extrude of a sketch, pre-filled: the sketch step selected in the History (else the newest),
    its first construction line as the axis of a revolution, the selected body as the body to join / cut."""
    from aeroflowsim.geometry_model.operations3d import ExtrudeSketch, RevolveSketch
    sketches = sketch_ids(document)
    if not sketches:
        raise ValueError("Draw a sketch first: Bodies > Sketch on a plane.")
    chosen = sketches[-1]
    if 0 <= current_row < len(document.operations) and document.operations[current_row].id in sketches:
        chosen = document.operations[current_row].id
    bodies = bodies_of(selection, built) if built is not None else []
    target = bodies[0] if bodies else ""
    if kind == "revolve_sketch":
        axis = "x"
        for g in document.find(chosen).params["groups"]:
            k = next((i for i, e in enumerate(g["entities"], start=1) if e.get("construction")
                      and e["type"] == "line"), None)
            if k is not None:
                axis = f"{g['id']}:e{k}"
                break
        return RevolveSketch(sketch=chosen, axis=axis, target=target)
    size = 0.1 if built is None or built.empty else built.reference_length()
    return ExtrudeSketch(sketch=chosen, distance=float(f"{0.5 * size:.2g}"), target=target)


def face_plane(built, face_id) -> dict:
    """The plane spec of a sketch on a picked planar face (ValueError when the face is not flat)."""
    from aeroflowsim.geometry_model.sketch_plane import face_plane_spec
    face = built.faces.get(face_id)
    if face is None or face.kind != "plane" or face.triangles is None or not len(face.triangles):
        raise ValueError("Sketch on a face: pick a FLAT face (or nothing, to choose a plane).")
    tri = face.triangles
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    k = int(np.argmax(np.linalg.norm(n, axis=1)))
    return face_plane_spec(face_id, face.centroid, n[k] / np.linalg.norm(n[k]))


def new_sketch(document, plane) -> tuple:
    """(new 3D history with an empty sketch on `plane` added, the sketch's id)."""
    from aeroflowsim.geometry_model.operations3d import Sketch3D
    new = document.copy()
    op = new.add(Sketch3D(plane=plane, groups=[]))
    return new, op.id


def projected_edges(built, plane, skip_sketch="", limit=4000) -> list:
    """The edges of a 3D model (and of the other sketches) seen on a plane: [(n, 2) point lists in plane
    coordinates]. An edge at right angles to the plane (a point when projected) is left out."""
    out = []
    if built is None:
        return out
    size = max(built.size, 1e-9)
    lines = [e.points for e in built.edges.values()]
    lines += [pts for op_id, polylines in built.sketches.items() if op_id != skip_sketch for _, pts, _ in polylines]
    for pts in lines[:limit]:
        uv = plane.to_uv(np.asarray(pts, dtype=float))
        if len(uv) < 2 or np.ptp(uv, axis=0).max() <= 1e-6 * size:
            continue
        chord = uv[-1] - uv[0]
        length = float(np.linalg.norm(chord))
        straight = length > 0 and np.allclose((uv[:, 0] - uv[0, 0]) * chord[1] - (uv[:, 1] - uv[0, 1]) * chord[0],
                                              0.0, atol=1e-9 * size * length)
        out.append((uv[[0, -1]] if straight else uv).tolist())
    return out


class SketchSession:
    """The 2D workspace editing one 3D sketch (see the section comment above)."""

    def __init__(self, op_id):
        self.op_id = op_id

    def exists(self, document3d) -> bool:
        return any(op.id == self.op_id and op.type == "sketch_3d" for op in document3d.operations)

    def plane(self, document3d, built3d=None):
        """The sketch's Plane as it is now: a face plane is moved onto its face as the replay moves it."""
        from aeroflowsim.geometry_model.sketch_plane import Plane, plane_from_spec
        spec = document3d.find(self.op_id).params["plane"]
        stored = plane_from_spec(spec)
        if spec.get("kind") == "face" and built3d is not None and spec.get("face") in built3d.faces:
            n = stored.normal
            origin = stored.origin - ((stored.origin - built3d.faces[spec["face"]].centroid) @ n) * n
            return Plane(origin, stored.u, stored.v)
        return stored

    def document2d(self, document3d, built3d=None):
        """The 2D history the sketch page shows: the reference curves, then one SketchGroup per drawn shape."""
        from aeroflowsim.geometry_model.document import GeometryDocument
        from aeroflowsim.geometry_model.operations import ReferenceCurves, SketchGroup
        op = document3d.find(self.op_id)
        reference = ReferenceCurves(polylines=projected_edges(built3d, self.plane(document3d, built3d), self.op_id))
        reference.id = "ref"
        groups = []
        for g in op.params["groups"]:
            group = SketchGroup(points=g.get("points", []), entities=g.get("entities", []),
                                constraints=g.get("constraints", []), role=SOLID)
            group.id, group.suppressed = g["id"], bool(g.get("suppressed", False))
            groups.append(group)
        return GeometryDocument([reference] + groups, dimension=2)

    def to_3d(self, document2d, document3d):
        """A new 3D history whose sketch holds the sketch groups of an edited 2D history (new shapes get the next
        free ids s1, s2 ...; only sketch groups are kept: the reference curves are made again each time)."""
        new = document3d.copy()
        op = new.find(self.op_id)
        kept = [o for o in document2d.operations if o.type == "sketch_group"]
        used = {o.id for o in kept if o.id.startswith("s") and o.id[1:].isdigit()}
        number, groups = 1, []
        for o in kept:
            gid = o.id
            if gid not in used:
                while f"s{number}" in used:
                    number += 1
                gid = f"s{number}"
                used.add(gid)
            group = {"id": gid, "points": o.params["points"], "entities": o.params["entities"],
                     "constraints": o.params["constraints"]}
            if o.suppressed:
                group["suppressed"] = True
            groups.append(group)
        op.params["groups"] = groups
        return new


def delete_sketch_entities(document2d, edge_ids):
    """A copy of a sketch session's 2D history without the sketch curves `edge_ids` ("s1:e3", "s1:e3.2"): each
    curve is removed from its group, with the constraints that use it and the points nothing uses any more (the
    numbers of the others follow); a group left empty is removed. ValueError when no sketch curve is chosen."""
    chosen = {}
    for e in edge_ids:
        gid, _, rest = e.partition(":e")
        number = rest.split(".")[0]
        if number.isdigit():
            chosen.setdefault(gid, set()).add(int(number) - 1)
    new = document2d.copy()
    found = False
    for op in list(new.operations):
        if op.type != "sketch_group" or op.id not in chosen:
            continue
        found = True
        drop = chosen[op.id]
        entities = op.params["entities"]
        keep = [k for k in range(len(entities)) if k not in drop]
        if not keep:
            new.operations.remove(op)
            continue
        e_map = {old: k for k, old in enumerate(keep)}
        used = sorted({i for k in keep for i in list(entities[k].get("p", [])) +
                       ([entities[k]["c"]] if "c" in entities[k] else [])})
        p_map = {old: k for k, old in enumerate(used)}

        def moved(ent):
            out = dict(ent)
            if "p" in out:
                out["p"] = [p_map[i] for i in out["p"]]
            if "c" in out:
                out["c"] = p_map[out["c"]]
            return out

        constraints = []
        for c in op.params["constraints"]:
            es = c.get("e")
            ps = c.get("p")
            e_list = es if isinstance(es, list) else ([] if es is None else [es])
            p_list = ps if isinstance(ps, list) else ([] if ps is None else [ps])
            if any(e not in e_map for e in e_list) or any(p not in p_map for p in p_list):
                continue                                     # it used the removed curve or one of its points
            c = dict(c)
            if es is not None:
                c["e"] = [e_map[e] for e in es] if isinstance(es, list) else e_map[es]
            if ps is not None:
                c["p"] = [p_map[p] for p in ps] if isinstance(ps, list) else p_map[ps]
            constraints.append(c)
        op.params["points"] = [op.params["points"][i] for i in used]
        op.params["entities"] = [moved(entities[k]) for k in keep]
        op.params["constraints"] = constraints
    if not found:
        raise ValueError("Select the sketch curves to delete (the grey lines of the 3D model cannot be deleted).")
    return new
