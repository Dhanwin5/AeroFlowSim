# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Structured multi-block CGNS export (aeroflowsim/blocking/cgns.py): read the file back and check that every block
side is either a boundary condition or a 1-to-1 connection, that every connection joins the same points node for
node through its Transform, and that the coordinates are the mesh's."""

import numpy as np
import pytest

pytest.importorskip("h5py")

from aeroflowsim.blocking.cgns import read_structured_zones, write_cgns_structured  # noqa: E402
from aeroflowsim.blocking.mesher import mesh_blocking  # noqa: E402
from aeroflowsim.blocking.model import Blocking  # noqa: E402
from aeroflowsim.blocking.templates import duct_geometry, sphere_ogrid  # noqa: E402


def _walk(zone_shape, rng):
    """All 0-based node indices of a PointRange, in order (i fastest)."""
    lo, hi = np.array(rng[0]) - 1, np.array(rng[1]) - 1
    axes = [np.arange(a, b + 1) if b >= a else np.arange(a, b - 1, -1) for a, b in zip(lo, hi)]
    return np.array(np.meshgrid(*axes, indexing="ij")).reshape(len(lo), -1).T


def _donor_index(index, rng, rng_donor, transform):
    """Donor index of a node of the range (CGNS SIDS: Index2 = T (Index1 - Begin1) + Begin2)."""
    begin1, begin2 = np.array(rng[0]) - 1, np.array(rng_donor[0]) - 1
    dim = len(transform)
    T = np.zeros((dim, dim), dtype=int)
    for i, t in enumerate(transform):
        T[abs(t) - 1, i] = int(np.sign(t))
    return T @ (index - begin1) + begin2


def _check(path, blocking, mesh, grids):
    zones = read_structured_zones(path)
    assert set(zones) == set(grids)
    n_conn = 0
    for name, z in zones.items():
        assert np.allclose(z["xyz"], mesh.nodes[grids[name]])
        assert len(z["bc"]) + len(z["conn"]) == 2 * blocking.dim         # every side is one or the other
        for donor, transform, rng, rng_donor in z["conn"]:
            n_conn += 1
            assert sorted(abs(t) for t in transform) == list(range(1, blocking.dim + 1))
            here = _walk(z["xyz"].shape[:-1], rng)
            there = np.array([_donor_index(i, rng, rng_donor, transform) for i in here])
            a = z["xyz"][tuple(here.T)]
            b = zones[donor]["xyz"][tuple(there.T)]
            assert np.abs(a - b).max() < 1e-12
    return n_conn


def test_two_boxes(tmp_path):
    b = Blocking(3)
    b.add_block([0, 0, 0], [2, 1, 1], op="a")
    b.split("a.v1", "a.v2", 0.5, op="s")            # two blocks sharing the face x = 1
    grids = {}
    mesh = mesh_blocking(b, grids=grids)
    path = write_cgns_structured(tmp_path / "two.cgns", b, mesh.nodes, grids)
    assert _check(path, b, mesh, grids) == 2


def test_sphere_ogrid_connections_are_exact(tmp_path):
    b, g = sphere_ogrid(radius=0.05, far_radius=0.25, n_around=4, n_radial=6)
    grids = {}
    mesh = mesh_blocking(b, g, grids=grids)
    path = write_cgns_structured(tmp_path / "sphere.cgns", b, mesh.nodes, grids)
    assert _check(path, b, mesh, grids) > 0
    names = {n.rsplit("_", 1)[0] for z in read_structured_zones(path).values() for n, _ in z["bc"]}
    assert names == {"wall", "farfield", "symmetry"}


def test_butterfly_nozzle_connections_turn_correctly(tmp_path):
    prof = np.array([[0, 0.02], [0.02, 0.02], [0.04, 0.008], [0.08, 0.016]])
    b, g = duct_geometry(prof, [0.0, 0.02, 0.04, 0.08], {"domain": "full", "n_around": 4, "n_radial": 3,
                                                         "n_axial": [3, 4, 5]})
    grids = {}
    mesh = mesh_blocking(b, g, grids=grids)
    path = write_cgns_structured(tmp_path / "duct.cgns", b, mesh.nodes, grids)
    assert _check(path, b, mesh, grids) > 0
