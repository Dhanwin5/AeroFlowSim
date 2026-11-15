# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Structured multi-block meshing ("blocking"): quadrilateral (2D) and hexahedral (3D) meshes from blocks.

    model.py        the blocks: vertices, blocks, split / delete / merge / O-grid, cell counts, stable ids
    spacing.py      where the nodes sit along a block edge (uniform, geometric, tanh, bi-geometric, table)
    shapes.py       analytic surfaces and curves (plane, sphere, cylinder, cone, polyline, arc)
    association.py  block faces tied to surfaces; projection of nodes onto them; automatic association
    mesher.py       transfinite interpolation of every block -> the face-based Mesh of aeroflowsim/mesh.py
    operations.py   the history of blocking edits (replayed, so every edit can be undone)
    templates.py    ready block layouts (2D O-grid / C-grid, sphere O-grid, ...)

Nothing here imports Qt, VTK or OpenCASCADE: CAD surfaces are reached through the projector of
geometry_model/kernel3d.py, which has the same small interface as shapes.Geometry.
"""

from aeroflowsim.blocking.model import Blocking  # noqa: F401
