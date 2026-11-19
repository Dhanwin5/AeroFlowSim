# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Spike (structured blocking part 7, mixed meshes): can Gmsh fill the space between a blocked hexahedral zone and an
outer box with tetrahedra that meet the hexahedra node for node, through a layer of PYRAMIDS?

Recipe tried here: the blocked zone (a cube of hexahedra) has quad faces on its outside. On every outer quad a pyramid
is built with its apex a little outside the quad (0.3 x the quad size along the outward normal). The four triangles
of all pyramids form a closed triangulated surface ("caps"); Gmsh gets it as a DISCRETE surface (its triangles are
kept exactly), plus the outer box, and fills the volume in between with tetrahedra. The result: hexahedra + pyramids
+ tetrahedra, conformal everywhere. Checks: every tetrahedron face on the caps matches a pyramid face, all volumes
positive, the volumes add up to the box.
"""

import numpy as np
import gmsh


def cube_hexes(n, h):
    """Nodes and hexahedra of a cube [-h, h]^3 with n cells per side."""
    t = np.linspace(-h, h, n + 1)
    X, Y, Z = np.meshgrid(t, t, t, indexing="ij")
    nodes = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    idx = np.arange((n + 1) ** 3).reshape(n + 1, n + 1, n + 1)
    hexes = []
    for i in range(n):
        for j in range(n):
            for k in range(n):
                hexes.append([idx[i, j, k], idx[i + 1, j, k], idx[i + 1, j + 1, k], idx[i, j + 1, k],
                              idx[i, j, k + 1], idx[i + 1, j, k + 1], idx[i + 1, j + 1, k + 1], idx[i, j + 1, k + 1]])
    return nodes, np.array(hexes), idx


def outer_quads(idx, n):
    """Outer quads of the cube, ordered so their normal points OUT of the cube."""
    quads = []
    for i in range(n):
        for j in range(n):
            quads.append([idx[0, i, j], idx[0, i, j + 1], idx[0, i + 1, j + 1], idx[0, i + 1, j]])        # x = -h
            quads.append([idx[n, i, j], idx[n, i + 1, j], idx[n, i + 1, j + 1], idx[n, i, j + 1]])        # x = +h
            quads.append([idx[i, 0, j], idx[i + 1, 0, j], idx[i + 1, 0, j + 1], idx[i, 0, j + 1]])        # y = -h
            quads.append([idx[i, n, j], idx[i, n, j + 1], idx[i + 1, n, j + 1], idx[i + 1, n, j]])        # y = +h
            quads.append([idx[i, j, 0], idx[i, j + 1, 0], idx[i + 1, j + 1, 0], idx[i + 1, j, 0]])        # z = -h
            quads.append([idx[i, j, n], idx[i + 1, j, n], idx[i + 1, j + 1, n], idx[i, j + 1, n]])        # z = +h
    return np.array(quads)


def main(n=4, h=0.5, box=2.0, size=0.3):
    nodes, hexes, idx = cube_hexes(n, h)
    quads = outer_quads(idx, n)
    p = nodes[quads]
    centre = p.mean(axis=1)
    normal = np.cross(p[:, 1] - p[:, 0], p[:, 3] - p[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    assert np.all(np.einsum("ij,ij->i", normal, centre) > 0), "quads must face outwards"
    edge = np.linalg.norm(p[:, 1] - p[:, 0], axis=1)
    apex = centre + 0.3 * edge[:, None] * normal
    n0 = len(nodes)
    apex_ids = n0 + np.arange(len(quads))
    all_nodes = np.vstack([nodes, apex])
    caps = np.vstack([[q[k], q[(k + 1) % 4], a] for q, a in zip(quads, apex_ids) for k in range(4)])

    # the outer box as our own triangles (normals out of the fluid do not matter for a closed loop)
    m = max(2, int(round(2 * box / size)))
    t = np.linspace(-box, box, m + 1)
    box_nodes, box_tris = [], []
    base = len(all_nodes)
    for axis in range(3):
        for side in (-box, box):
            u, v = np.meshgrid(t, t, indexing="ij")
            pts = np.zeros(((m + 1) ** 2, 3))
            others = [a for a in range(3) if a != axis]
            pts[:, axis] = side
            pts[:, others[0]], pts[:, others[1]] = u.ravel(), v.ravel()
            k0 = base + sum(len(b) for b in box_nodes)
            grid = k0 + np.arange((m + 1) ** 2).reshape(m + 1, m + 1)
            for i in range(m):
                for j in range(m):
                    box_tris += [[grid[i, j], grid[i + 1, j], grid[i + 1, j + 1]],
                                 [grid[i, j], grid[i + 1, j + 1], grid[i, j + 1]]]
            box_nodes.append(pts)
    box_xyz = np.vstack(box_nodes)
    # merge duplicate nodes of the box edges
    key = np.round(box_xyz / (1e-9 * box)).astype(np.int64)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    remap = base + first[inverse.ravel()]
    box_tris = remap[np.array(box_tris) - base]
    all_nodes = np.vstack([all_nodes, box_xyz])
    used_box = np.unique(box_tris)

    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.add("mixed")
    used = np.unique(caps)
    s1 = gmsh.model.addDiscreteEntity(2)
    gmsh.model.mesh.addNodes(2, s1, (used + 1).tolist(), all_nodes[used].ravel().tolist())
    gmsh.model.mesh.addElementsByType(s1, 2, [], (caps + 1).ravel().tolist())
    s2 = gmsh.model.addDiscreteEntity(2)
    gmsh.model.mesh.addNodes(2, s2, (used_box + 1).tolist(), all_nodes[used_box].ravel().tolist())
    gmsh.model.mesh.addElementsByType(s2, 2, [], (box_tris + 1).ravel().tolist())
    loop = gmsh.model.geo.addSurfaceLoop([s2, s1])
    vol = gmsh.model.geo.addVolume([loop])
    gmsh.model.geo.synchronize()
    gmsh.option.setNumber("Mesh.MeshSizeMax", size)
    gmsh.model.mesh.generate(3)
    types, tags, conn = gmsh.model.mesh.getElements(3, vol)
    ntags, coords, _ = gmsh.model.mesh.getNodes()
    gmsh.finalize()
    xyz = np.zeros((int(ntags.max()) + 1, 3))
    xyz[ntags] = coords.reshape(-1, 3)
    tets = np.asarray(conn[0]).reshape(-1, 4) if len(conn) else np.zeros((0, 4), int)
    # checks: tet volumes, conformity with the caps, total volume
    a, b_, c, d = (xyz[tets[:, k]] for k in range(4))
    vt = np.abs(np.einsum("ij,ij->i", b_ - a, np.cross(c - a, d - a))) / 6
    def pyr_vol(q, apex):
        P = all_nodes[q]
        return sum(abs(np.dot(P[k] - P[0], np.cross(P[k + 1] - P[0], apex - P[0]))) / 6 for k in (1, 2))
    vp = sum(pyr_vol(q, x) for q, x in zip(quads, apex))
    vh = (2 * h) ** 3
    tet_faces = {tuple(sorted(f)) for t in tets for f in ((t[0], t[1], t[2]), (t[0], t[1], t[3]), (t[0], t[2], t[3]), (t[1], t[2], t[3]))}
    cap_faces = {tuple(sorted(f + 1)) for f in caps}
    q = lambda pts: tuple(sorted(tuple(np.round(v / (1e-9 * box)).astype(np.int64)) for v in pts))  # noqa: E731
    cap_geo = {q(all_nodes[f]) for f in caps}
    tet_geo = {q(xyz[list(f)]) for f in tet_faces}
    print("caps matched by coordinates:", len(cap_geo & tet_geo), "of", len(cap_geo),
          "| gmsh node count", len(ntags), "ours", len(all_nodes))
    print("tetrahedra", len(tets), "min tet volume", vt.min(), "pyramids", len(quads), "hexes", len(hexes))
    print("caps matched by tet faces:", len(cap_faces & tet_faces), "of", len(cap_faces))
    print("volume (tets + pyramids + hexes) / box:", (vt.sum() + vp + vh) / (2 * box) ** 3)
    return len(tets)


if __name__ == "__main__":
    print(main())
