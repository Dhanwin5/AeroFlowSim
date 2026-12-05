# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Import a geometry file into a project's geometry workspace without a window (no Qt): the GUI's Geometry step
Import + optional Enclosure + Accept the suggested boundary names, as workspace operations (one undoable history).

Used by the AI connector (api.import_geometry) and the AI chat (chat/attach.py), so both import exactly as the
Geometry step does. The file is copied into the project (`project.import_file`); text read from it is data only.
"""


def import_into_workspace(project, source, enclosure=None, axisymmetric=None) -> dict:
    """Add the file to the project's geometry history; returns {"format", "boundaries", "boundary_problems",
    "messages"}. enclosure: one of operations.Enclosure.KINDS (circle, rectangle, c_domain: fluid round a solid
    body; plume / plenum: added to a nozzle) or None."""
    from aeroflowsim.geometry_model.importers import file_format, read_coordinate_points, read_wall_profile_points
    from aeroflowsim.geometry_model.operations import ImportFile
    fmt = file_format(source)
    if fmt == "coordinates":
        op = ImportFile(format=fmt, source=source.name, points=read_coordinate_points(source).tolist())
    elif fmt == "wall_profile":
        op = ImportFile(format=fmt, source=source.name, unit="mm", points=read_wall_profile_points(source).tolist())
    else:
        op = ImportFile(format=fmt, source=source.name, file=project.import_file(source))
    doc = project.geometry_document()
    if axisymmetric is not None:
        doc.axisymmetric = bool(axisymmetric)
    doc.add(op)
    out = add_enclosure(project, enclosure, doc) if enclosure else name_suggested(project, doc)
    out["format"] = fmt
    return out


def add_enclosure(project, kind, doc=None) -> dict:
    """An enclosure round what was imported (the fluid domain), then the suggested boundary names."""
    from aeroflowsim.geometry_model.operations import Enclosure
    if kind not in Enclosure.KINDS:
        raise ValueError(f"enclosure must be one of {', '.join(Enclosure.KINDS)}.")
    doc = doc or project.geometry_document()
    doc.add(Enclosure(kind=kind))
    return name_suggested(project, doc)


def name_suggested(project, doc) -> dict:
    """Accept the workspace's suggested boundary names (as the Geometry step's Accept suggestions) and save."""
    from aeroflowsim.geometry_model.boundaries import boundary_problems, suggestions
    from aeroflowsim.geometry_model.document import replay
    from aeroflowsim.geometry_model.operations import NameBoundary
    built = replay(doc, project.replay_context())
    groups = {}
    for edge_id, b in suggestions(built).items():
        groups.setdefault((b.name, b.type), []).append(edge_id)
    for (name, kind), edges in sorted(groups.items()):
        doc.add(NameBoundary(edges=sorted(edges), name=name, kind=kind))
    built = replay(doc, project.replay_context())
    project.set_geometry_document(doc)
    project.save()
    names = sorted({b.name for b in built.names.values()}) if hasattr(built, "names") else []
    return {"boundaries": names, "boundary_problems": list(boundary_problems(built)),
            "messages": [(m[1] if isinstance(m, tuple) else str(m)) for m in getattr(built, "messages", [])],
            "needs_enclosure": needs_enclosure(built)}


def needs_enclosure(built) -> bool:
    """True when the geometry is solid bodies only (an airfoil, a cone outline): the fluid round them is still missing
    (an enclosure: circle, rectangle or C-domain). A duct or nozzle outline is a fluid region already."""
    from aeroflowsim.geometry_model.built import FLUID, SOLID
    try:
        return bool(built.faces_with_role(SOLID)) and not built.faces_with_role(FLUID)
    except (TypeError, AttributeError):
        return False
