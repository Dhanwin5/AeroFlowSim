# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""3D Fluent ASCII mesh import (3D geometry sketching and mesh import stage).

The files are written by a small writer HERE (test-only: AeroFlowSim does not export Fluent files, because the side
convention of Fluent's c0 / c1 in 3D could not be checked against a file written by Fluent itself). The reader does
not depend on that convention: it rebuilds every cell from its faces and turns inside-out cells round. Every test
compares with the mesh that was written: cell count and types, total volume, patch names and areas, cell zones."""

from pathlib import Path

import numpy as np
import pytest

from aeroflowsim import mesh_io
from aeroflowsim.simple_meshes import box_mesh_3d

ZONE_TYPES = {"wall": 3, "inlet": 4, "outlet": 5, "symmetry": 7, "farfield": 9}


def write_fluent_3d(mesh, path, flip=False, mixed=False, zones=None, interior_id=2):
    """A 3D Fluent ASCII .msh of a Mesh: nodes (10), cell zones (12), faces (13) with c0 / c1, zone names (45).
    flip: swap c0 and c1 (the reader must not care). mixed: write the faces as one mixed section per zone."""
    path = Path(path)
    hexa = lambda v: format(int(v), "x")                                   # noqa: E731
    out = ['(0 "AeroFlowSim test file")', "(2 3)", f"(10 (0 1 {hexa(mesh.n_nodes)} 0 3))",
           f"(10 (1 1 {hexa(mesh.n_nodes)} 1 3)("]
    out += [f"{x!r} {y!r} {z!r}" for x, y, z in mesh.nodes.tolist()]
    out.append("))")
    n_cells = len(mesh.cell_types)
    out.append(f"(12 (0 1 {hexa(n_cells)} 0))")
    zones = zones or {"fluid": np.arange(n_cells)}
    order = np.concatenate([np.asarray(v) for v in zones.values()])        # cells numbered zone after zone
    number = np.empty(n_cells, dtype=np.int64)
    number[order] = np.arange(1, n_cells + 1)
    first, zone_ids = 1, {}
    for k, (name, cells) in enumerate(zones.items()):
        zid = 10 + k
        zone_ids[name] = zid
        out.append(f"(12 ({hexa(zid)} {hexa(first)} {hexa(first + len(cells) - 1)} 1 0)(")
        kinds = {10: 2, 14: 5, 13: 6, 12: 4}          # VTK -> Fluent element type (tet 2, pyramid 5, wedge 6, hex 4)
        out.append(" ".join(str(kinds[int(t)]) for t in mesh.cell_types[np.asarray(cells)]))
        out.append("))")
        first += len(cells)
    n_faces = len(mesh.owner)
    out.append(f"(13 (0 1 {hexa(n_faces)} 0))")

    def face_rows(faces):
        rows = []
        for f in faces:
            nodes = [int(n) + 1 for n in mesh.face_nodes[f] if n >= 0]
            c0, c1 = int(number[mesh.owner[f]]), (int(number[mesh.neighbour[f]]) if mesh.neighbour[f] >= 0 else 0)
            if flip:
                c0, c1 = c1, c0
            rows.append((nodes, c0, c1))
        return rows

    sections = [("interior", "interior", interior_id, np.arange(mesh.n_interior_faces))]
    sections += [(p.name, p.type, 20 + k, p.faces) for k, p in enumerate(mesh.patches)]
    start = 1
    names = []
    for name, kind, zid, faces in sections:
        rows = face_rows(faces)
        if not rows:
            continue
        bc = 2 if kind == "interior" else ZONE_TYPES.get(kind, 3)
        sizes = {len(r[0]) for r in rows}
        ftype = 0 if mixed or len(sizes) > 1 else sizes.pop()
        out.append(f"(13 ({hexa(zid)} {hexa(start)} {hexa(start + len(rows) - 1)} {hexa(bc)} {hexa(ftype)})(")
        for nodes, c0, c1 in rows:
            out.append(((f"{hexa(len(nodes))} " if ftype == 0 else "") + " ".join(hexa(n) for n in nodes)
                        + f" {hexa(c0)} {hexa(c1)}"))
        out.append("))")
        start += len(rows)
        names.append(f"(45 ({zid} {'interior' if kind == 'interior' else kind} {name})())")
    names += [f"(45 ({zid} fluid {name})())" for name, zid in zone_ids.items()]
    out += names
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("kind", ["hexahedra", "prisms", "tetrahedra", "pyramids", "hex-prism"])
@pytest.mark.parametrize("flip", [False, True])
def test_round_trip_of_every_cell_type(tmp_path, kind, flip):
    mesh = box_mesh_3d(3, kind, hi=(2.0, 1.0, 0.5), warp=0.03)
    raw = mesh_io.read_mesh_file(write_fluent_3d(mesh, tmp_path / "m.msh", flip=flip))
    assert raw.dim == 3 and raw.format == "Fluent"
    back = mesh_io.mesh_from_raw(raw)
    assert back.n_cells == mesh.n_cells
    assert sorted(back.cell_types.tolist()) == sorted(mesh.cell_types.tolist())
    assert np.all(back.cell_volumes > 0.0)
    assert back.cell_volumes.sum() == pytest.approx(mesh.cell_volumes.sum(), rel=1e-12)
    old = {p.name: (p.type, mesh.face_areas[p.faces].sum()) for p in mesh.patches}
    new = {p.name: (p.type, back.face_areas[p.faces].sum()) for p in back.patches}
    assert new.keys() == old.keys()
    for name, (kind_, area) in old.items():
        assert new[name][0] == kind_ and new[name][1] == pytest.approx(area, rel=1e-12)


def test_mixed_face_sections_units_and_cell_zones(tmp_path):
    mesh = box_mesh_3d(4, "hex-prism", hi=(1.0, 1.0, 1.0))
    half = mesh.cell_centres[:, 0] < 0.5
    zones = {"front": np.flatnonzero(half), "back": np.flatnonzero(~half)}
    raw = mesh_io.read_mesh_file(write_fluent_3d(mesh, tmp_path / "z.msh", mixed=True, zones=zones))
    back = mesh_io.mesh_from_raw(raw, unit="mm")
    assert back.cell_volumes.sum() == pytest.approx(1e-9, rel=1e-12)              # 1 mm cube
    assert set(back.cell_zones) == {"front", "back"}
    assert len(back.cell_zones["front"]) == int(half.sum())


def test_zone_types_are_hints_and_unknown_names_ask(tmp_path):
    mesh = box_mesh_3d(2, "hexahedra", kinds={"xmin": "inlet", "xmax": "outlet"})
    path = write_fluent_3d(mesh, tmp_path / "h.msh")
    text = path.read_text().replace(" xmin)", " part_a)").replace(" ymin)", " part_b)")
    path.write_text(text)
    raw = mesh_io.read_mesh_file(path)
    rows = {r["name"]: r["guess"] for r in mesh_io.tag_table(raw)}
    assert rows["part_a"] == "inlet"                 # from Fluent's zone type 4 (pressure inlet)
    assert rows["part_b"] == "wall"                  # zone type 3
    m = mesh_io.mesh_from_raw(raw, patch_types={"part_b": "symmetry"})
    assert {p.name: p.type for p in m.patches}["part_b"] == "symmetry"


def test_binary_and_polyhedral_files_are_refused_with_advice(tmp_path):
    binary = tmp_path / "b.msh"
    binary.write_text("(2 3)\n(3010 (1 1 8 1 3)(...))\n")
    with pytest.raises(ValueError, match="binary-files"):
        mesh_io.read_mesh_file(binary)
    mesh = box_mesh_3d(1, "hexahedra")
    path = write_fluent_3d(mesh, tmp_path / "p.msh")
    path.write_text(path.read_text().replace("(12 (a 1 1 1 0)(\n4\n))", "(12 (a 1 1 1 7))"))
    with pytest.raises(ValueError, match="polyhedral"):
        mesh_io.read_mesh_file(path)


def test_a_mesh_from_the_3d_mesher_round_trips(tmp_path):
    """A real tetrahedral + prism-layer mesh (external_3d, coarse) through the Fluent format."""
    pytest.importorskip("gmsh")
    from aeroflowsim.case import Case
    from aeroflowsim.workspace_mesh import mesh_for
    case = Case.load("cases/external_3d")
    params = {p.name: p.default for p in case.schema.inputs}
    params.update({"surface_size": 0.15, "farfield_size": 2.0, "half_domain": True})
    mesh = mesh_for(case, params)
    back = mesh_io.mesh_from_raw(mesh_io.read_mesh_file(write_fluent_3d(mesh, tmp_path / "e.msh")))
    assert back.n_cells == mesh.n_cells
    assert back.cell_volumes.sum() == pytest.approx(mesh.cell_volumes.sum(), rel=1e-12)
    assert {p.name for p in back.patches} == {p.name for p in mesh.patches}
