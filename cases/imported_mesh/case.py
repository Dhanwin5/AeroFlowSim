# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Start from an existing mesh: a 2D / axisymmetric / 3D Euler run on a mesh file made elsewhere.

The mesh is read by aeroflowsim/mesh_io.py (Gmsh, SU2, CGNS, Fluent), its boundary names become patches whose types
come from the 'Boundary types' input (or from the names), and the flow is solved with the same Euler solver and boundary-
condition table as every template (aeroflowsim/euler/setup.py). There is no geometry to edit: the Geometry step only shows
the file inputs. A 3D file (tetrahedra, pyramids, prisms, hexahedra) is solved in 3D with the same solver; the boundary
types are chosen in one table for 2D and 3D. Same engine, same results from the GUI, the command line and scripts.
See README.md.
"""

from pathlib import Path

from aeroflowsim import mesh_io
from aeroflowsim.euler.boundary import BoundaryCondition
from aeroflowsim.euler.setup import external_problem, solve
from aeroflowsim.gases import gas_model

PROJECT_DIR = Path(__file__).resolve().parents[2]    # relative file names start here


def _path(params) -> Path:
    path = Path(params["mesh_file"])
    return path if path.is_absolute() else PROJECT_DIR / path


def _raw(params):
    return mesh_io.read_mesh_file(_path(params))


def build_mesh(params):
    """The mesh of the file: units to metres, boundary names to patches (patch names = the names in the file)."""
    raw = _raw(params)
    axisymmetric = raw.dim == 2 and params["body_type"] == "Axisymmetric"      # (a 3D file is used as it is)
    return mesh_io.mesh_from_raw(raw, params["length_unit"], axisymmetric, mesh_io.parse_tag_map(params["boundary_map"]))


def boundary_tags(params, text=None):
    """The rows of the boundary-type table (GUI: Boundary types > Table...): every boundary name of the file."""
    return mesh_io.tag_rows(_raw(params), params["boundary_map"] if text is None else text)


def estimated_cells(params):
    """Number of cells of the file (read without building the mesh)."""
    return _raw(params).n_cells


def derived(params):
    """Read-only numbers under the inputs: what the file holds, its size, and the type each boundary name gets."""
    raw = _raw(params)
    mapping = mesh_io.parse_tag_map(params["boundary_map"])
    rows = {}
    for row in mesh_io.tag_table(raw):
        kind = mapping.get(row["name"]) or row["guess"] or "NOT SET: choose a type"
        rows[f"Boundary '{row['name']}'"] = (f"{kind} ({row['edges']} {'faces' if raw.dim == 3 else 'edges'})", "")
    kind = "3D (from the file)" if raw.dim == 3 else params["body_type"]
    return {"File format": (raw.format, ""), "Mesh type": (kind, ""), "Cells": (f"{raw.n_cells:,}", ""),
            "Size in the file's unit": (mesh_io.size_text(raw), ""), **rows}


# ---- flow -------------------------------------------------------------------------------------------------------

def gas(params):
    return gas_model(params["gas"], base=PROJECT_DIR)


def reference_length(params):
    return params["reference_length"]


def boundary_defaults(params):
    """The condition each kind of boundary starts with: free stream at far fields and inlets, slip walls."""
    free_stream = {"mach": params["mach"], "p": params["p_inf"], "T": params["T_inf"], "flow_angle": params["alpha"]}
    return {"farfield": BoundaryCondition("far_field", free_stream), "wall": BoundaryCondition("slip_wall"),
            "symmetry": BoundaryCondition("symmetry"), "axis": BoundaryCondition("axis"),
            "inlet": BoundaryCondition("supersonic_inlet", free_stream),
            "outlet": BoundaryCondition("supersonic_outlet")}


def run(params, mesh, progress, restart=None):
    """Solve the steady Euler equations; Cl, Cd, Cm about (0, 0) with the reference length and area of the inputs."""
    point = (0.0, 0.0, 0.0) if mesh.dim == 3 else (0.0, 0.0)
    problem = external_problem(params, mesh, gas(params), boundary_defaults(params), params["reference_area"],
                               params["reference_length"], point, restart)
    return solve(problem, params, mesh, progress)
