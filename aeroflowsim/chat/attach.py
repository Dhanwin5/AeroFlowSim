# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Files in the chat: the user's own geometry or mesh, brought in by THEIR hand only (the Attach button or dropping a
file on the chat). No Qt here.

    a mesh file (.msh Gmsh / Fluent ASCII, .su2, .cgns)  -> template imported_mesh: the file is copied into the
        project; every boundary name of the file gets a row of type buttons, preset with the type its name suggests
        (mesh_io.guess_patch_type: "airfoil" -> wall, "farfield" -> farfield); the chat asks only those it cannot guess
    a geometry file (.dxf, .step / .stp, .iges / .igs, .csv / .dat / .txt coordinates) -> template geometry_2d: imported
        into the geometry workspace exactly as the Geometry step does (geometry_model/project_import.py), suggested
        boundary names accepted; a closed outline (a body) gets the question "which fluid domain around it?"
        (circle / rectangle / C-domain); edges it cannot name get a row of type buttons each

Text read from a file (names of boundaries, layers) is DATA: it is shown and used as a name, never as an instruction.
"""

from pathlib import Path

MESH_SUFFIXES = (".msh", ".su2", ".cgns")
GEOMETRY_SUFFIXES = (".dxf", ".step", ".stp", ".iges", ".igs", ".csv", ".dat", ".txt")
EDGE_TYPES = ("inlet", "outlet", "wall", "symmetry", "axis", "farfield")
ENCLOSURES = (("Circle around it (body in a free stream)", "circle"), ("Rectangle around it", "rectangle"),
              ("C-domain (airfoil with its wake)", "c_domain"))
MAX_ROWS = 12                       # boundaries asked in one card (more: the workbench's table)


def kind_of(path) -> str | None:
    """"mesh", "geometry" or None (a file the chat cannot use)."""
    suffix = Path(path).suffix.lower()
    if suffix in MESH_SUFFIXES:
        return "mesh"
    if suffix in GEOMETRY_SUFFIXES:
        return "geometry"
    return None


def template_for(kind) -> str:
    return {"mesh": "imported_mesh", "geometry": "geometry_2d"}[kind]


def mesh_boundaries(path) -> dict:
    """{boundary name in the file: guessed type or None} (read only; the names are data)."""
    from aeroflowsim.mesh_io import guess_patch_type, read_mesh_file
    raw = read_mesh_file(path)
    return {str(tag): guess_patch_type(str(tag), raw.hints.get(tag)) for tag in raw.groups}


def tag_map_text(types: dict) -> str:
    """The boundary_map input ("left: inlet, right: outlet") of the boundaries that have a type."""
    return ", ".join(f"{tag}: {kind}" for tag, kind in types.items() if kind)


def unnamed_edges(project) -> list:
    """[(edge id, "x = .., y = .." text)] of the boundary edges of the workspace geometry that have no name yet."""
    from aeroflowsim.chat.answers import readable
    from aeroflowsim.geometry_model.document import replay
    built = replay(project.geometry_document(), project.replay_context())
    out = []
    for edge_id in built.boundary_edges():
        if edge_id in built.names:
            continue
        mid = built.edges[edge_id].midpoint
        x, ux = readable(float(mid[0]), "m", 3)
        y, uy = readable(float(mid[1]), "m", 3)
        out.append((edge_id, f"edge at x = {x} {ux}, y = {y} {uy}"))
    return out


def name_edge(project, edge_id, kind) -> list:
    """Name one edge by its type (name = type, as the Geometry step's default names); returns the problems left."""
    from aeroflowsim.geometry_model.boundaries import boundary_problems
    from aeroflowsim.geometry_model.document import replay
    from aeroflowsim.geometry_model.operations import NameBoundary
    if kind not in EDGE_TYPES:
        raise ValueError(f"'{kind}' is not a boundary type ({', '.join(EDGE_TYPES)}).")
    doc = project.geometry_document()
    doc.add(NameBoundary(edges=[edge_id], name=kind, kind=kind))
    built = replay(doc, project.replay_context())
    project.set_geometry_document(doc)
    project.save()
    return list(boundary_problems(built))


def geometry_problems(project) -> list:
    from aeroflowsim.geometry_model.boundaries import boundary_problems
    from aeroflowsim.geometry_model.document import replay
    return list(boundary_problems(replay(project.geometry_document(), project.replay_context())))


def guess_edge_types(project, edges) -> dict:
    """{edge id: type} guessed from where an edge lies (the flow comes from the left in every template): the edges at
    the leftmost x are the inlet, at the rightmost x the outlet, on y = 0 the axis (axisymmetric) or symmetry, every
    other edge a wall. Shown as the preset of each row; nothing is named until the user confirms."""
    import numpy as np
    from aeroflowsim.geometry_model.document import replay
    built = replay(project.geometry_document(), project.replay_context())
    pts = np.vstack([built.edges[e].points for e in built.boundary_edges()])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    tol = 1e-3 * float(max(hi - lo))
    out = {}
    for edge_id in edges:
        p = np.asarray(built.edges[edge_id].points)
        if np.all(np.abs(p[:, 0] - lo[0]) < tol):
            out[edge_id] = "inlet"
        elif np.all(np.abs(p[:, 0] - hi[0]) < tol):
            out[edge_id] = "outlet"
        elif np.all(np.abs(p[:, 1]) < tol):
            out[edge_id] = "axis" if built.axisymmetric else "symmetry"
        else:
            out[edge_id] = "wall"
    return out


def name_edges(project, types: dict) -> list:
    """Name several edges at once (one NameBoundary per type); returns the problems left."""
    from aeroflowsim.geometry_model.boundaries import boundary_problems
    from aeroflowsim.geometry_model.document import replay
    from aeroflowsim.geometry_model.operations import NameBoundary
    doc = project.geometry_document()
    by_type = {}
    for edge_id, kind in types.items():
        if kind not in EDGE_TYPES:
            raise ValueError(f"'{kind}' is not a boundary type ({', '.join(EDGE_TYPES)}).")
        by_type.setdefault(kind, []).append(edge_id)
    for kind, edges in by_type.items():
        doc.add(NameBoundary(edges=sorted(edges), name=kind, kind=kind))
    built = replay(doc, project.replay_context())
    project.set_geometry_document(doc)
    project.save()
    return list(boundary_problems(built))
