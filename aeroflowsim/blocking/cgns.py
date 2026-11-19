# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Structured multi-block CGNS export of a blocked mesh (what ICEM Hexa writes for structured solvers).

Every block becomes one STRUCTURED zone (CGNS SIDS):
    Zone_t              [[ni, nj, nk], [ni-1, nj-1, nk-1], [0, 0, 0]] (nodes, cells, boundary vertices)
    GridCoordinates_t   CoordinateX / Y / Z as arrays of shape (nk, nj, ni) in the file (C order), which is the
                        Fortran-order (i fastest) array CGNS describes
    ZoneBC_t            one BC_t per block side tied to a boundary: its PointRange [[i0, j0, k0], [i1, j1, k1]]
                        (1-based node indices) and the BC type of the patch
    ZoneGridConnectivity_t   one GridConnectivity1to1_t per side shared with another block: PointRange on this
                        block, PointRangeDonor on the donor, and Transform, a permutation with signs that says which
                        donor index direction (and which way) each of this block's directions runs along:
                        moving +1 along this block's index d moves along the donor's index |T[d]| - 1, in the sense
                        sign(T[d]).
The transform is found from the node numbers the two blocks share (the mesher makes a shared face once), so it is
exact; the test reads the file back and checks that every PointRange and its donor hold the same points.

Blocks with merged vertices (collapsed edges, prism cells) have no structured form and are refused.
"""

from pathlib import Path

import numpy as np

from aeroflowsim.mesh_io import CGNS_BC, _node


def _side_slice(grid, d, s):
    where = [slice(None)] * grid.ndim
    where[d] = 0 if s == 0 else grid.shape[d] - 1
    return tuple(where)


def _range(shape, d, s):
    """1-based PointRange [[lo...], [hi...]] of side (d, s) of a block with node shape (ni, nj, nk)."""
    lo = [1] * len(shape)
    hi = list(shape)
    lo[d] = hi[d] = 1 if s == 0 else shape[d]
    return [lo, hi]


def _transform(grid_a, side_a, grid_b, side_b):
    """CGNS Transform (1-based, signed) and the donor PointRange that matches side_a of block a node for node."""
    dim = grid_a.ndim
    (da, sa), (db, sb) = side_a, side_b
    face_a, face_b = grid_a[_side_slice(grid_a, da, sa)], grid_b[_side_slice(grid_b, db, sb)]
    axes_a = [a for a in range(dim) if a != da]
    axes_b = [a for a in range(dim) if a != db]
    t = [0] * dim
    # the normal: leaving a through its side enters b through its side
    t[da] = (db + 1) * (1 if (sa == 1) == (sb == 0) else -1)
    # the in-face directions: follow the node that is one step along each of a's face axes
    pos_b = {int(v): idx for idx, v in np.ndenumerate(face_b)}
    origin = np.array(pos_b[int(face_a[(0,) * (dim - 1)])])
    for k, axis in enumerate(axes_a):
        step = [0] * (dim - 1)
        step[k] = 1
        delta = np.array(pos_b[int(face_a[tuple(step)])]) - origin
        j = int(np.flatnonzero(delta)[0])
        t[axis] = (axes_b[j] + 1) * int(np.sign(delta[j]))
    # donor range: where a's range starts and ends, in b's indices
    def donor_index(idx_face_a):
        ib = list(pos_b[int(face_a[idx_face_a])])
        full = [0] * dim
        for j, axis in enumerate(axes_b):
            full[axis] = ib[j]
        full[db] = 0 if sb == 0 else grid_b.shape[db] - 1
        return [v + 1 for v in full]
    last = tuple(n - 1 for n in face_a.shape)
    return t, [donor_index((0,) * (dim - 1)), donor_index(last)]


def write_cgns_structured(path, blocking, nodes, grids, patch_types=None) -> Path:
    """Write the blocked mesh as structured multi-block CGNS/HDF5.

    blocking: the Blocking that was meshed; nodes (N, 3) [m]; grids: {block id: node-number array (ni, nj, nk)}
    from mesh_blocking(..., grids=...); patch_types: {patch name: type} (default: from the blocking's ties)."""
    import h5py
    dim = blocking.dim
    for block, ids in blocking.blocks.items():
        if len(set(ids)) != len(ids):
            raise ValueError(f"Block {block} has merged vertices (prism cells): a structured CGNS file cannot hold "
                             "it. Export the mesh as unstructured CGNS instead.")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # which block sides are shared: by the set of their node numbers
    owners = {}
    for block, grid in grids.items():
        for d in range(dim):
            for s in (0, 1):
                key = frozenset(np.unique(grid[_side_slice(grid, d, s)]).tolist())
                owners.setdefault(key, []).append((block, (d, s)))
    boundary = blocking.boundary_sides()
    tied_of = {}
    for key, (block, side) in boundary.items():
        tied_of[(block, side)] = blocking.side_assoc.get(key) or {}
    with h5py.File(path, "w") as f:
        f.create_dataset(" format", data=np.frombuffer(b"IEEE_LITTLE_64\0", dtype=np.int8))
        f.create_dataset(" hdf5version", data=np.frombuffer(b"HDF5 Version 1.14.0\0", dtype=np.int8))
        _node(f, "CGNSLibraryVersion", "CGNSLibraryVersion_t", "R4", [4.0])
        base = _node(f, "Base", "CGNSBase_t", "I4", [dim, dim])
        for block in sorted(grids):
            grid = grids[block]
            shape = list(grid.shape)
            zone = _node(base, block, "Zone_t", "I4", [shape, [n - 1 for n in shape], [0] * dim])
            _node(zone, "ZoneType", "ZoneType_t", "C1", np.frombuffer(b"Structured", dtype=np.int8))
            coords = _node(zone, "GridCoordinates", "GridCoordinates_t", "MT")
            for k, axis in enumerate("XYZ"[:dim]):
                _node(coords, f"Coordinate{axis}", "DataArray_t", "R8", nodes[grid, k].T)   # (nk, nj, ni) in C
            zbc = _node(zone, "ZoneBC", "ZoneBC_t", "MT")
            conn = _node(zone, "ZoneGridConnectivity", "ZoneGridConnectivity_t", "MT")
            n_bc = n_conn = 0
            for d in range(dim):
                for s in (0, 1):
                    key = frozenset(np.unique(grid[_side_slice(grid, d, s)]).tolist())
                    others = [o for o in owners[key] if o != (block, (d, s))]
                    if others:
                        donor, side_b = others[0]
                        t, donor_range = _transform(grid, (d, s), grids[donor], side_b)
                        n_conn += 1
                        c = _node(conn, f"to_{donor}_{n_conn}", "GridConnectivity1to1_t", "C1",
                                  np.frombuffer(donor.encode(), dtype=np.int8))
                        _node(c, "Transform", "\"int[IndexDimension]\"", "I4", t)
                        _node(c, "PointRange", "IndexRange_t", "I4", _range(shape, d, s))
                        _node(c, "PointRangeDonor", "IndexRange_t", "I4", donor_range)
                    else:
                        tied = tied_of.get((block, (d, s)), {})
                        name = tied.get("patch") or "unnamed"
                        kind = (patch_types or {}).get(name, tied.get("type") or "wall")
                        n_bc += 1
                        bc = _node(zbc, f"{name}_{n_bc}", "BC_t", "C1",
                                   np.frombuffer(CGNS_BC.get(kind, "BCTypeNull").encode(), dtype=np.int8))
                        _node(bc, "PointRange", "IndexRange_t", "I4", _range(shape, d, s))
                        fam = _node(bc, "FamilyName", "FamilyName_t", "C1", np.frombuffer(name.encode(), dtype=np.int8))
                        del fam
    return path


def read_structured_zones(path) -> dict:
    """{zone: {"xyz": (ni, nj, nk, 3), "bc": [(name, range)], "conn": [(donor, transform, range, donor range)]}}:
    the structured zones of a file written above (for tests and for checking a file)."""
    import h5py
    out = {}
    with h5py.File(path, "r") as f:
        base = f["Base"]
        for name, zone in base.items():
            if not hasattr(zone, "attrs") or zone.attrs.get("label") != b"Zone_t":
                continue
            g = zone["GridCoordinates"]
            xyz = np.stack([g[f"Coordinate{a}"][" data"][()].T for a in "XYZ" if f"Coordinate{a}" in g], axis=-1)
            bcs = [(k, v["PointRange"][" data"][()].tolist()) for k, v in zone["ZoneBC"].items()]
            conns = []
            for k, v in zone["ZoneGridConnectivity"].items():
                conns.append((bytes(v[" data"][()]).decode(), v["Transform"][" data"][()].tolist(),
                              v["PointRange"][" data"][()].tolist(), v["PointRangeDonor"][" data"][()].tolist()))
            out[name] = {"xyz": xyz, "bc": bcs, "conn": conns}
    return out
