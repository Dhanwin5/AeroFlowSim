# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The blocking model: a set of blocks that fills the flow domain (the "topology"), separate from the CAD geometry.

In plain words
    vertex   a corner point of a block, with an id and a position [m].
    block    a box with 8 vertices (3D, a hexahedron) or 4 vertices (2D, a quadrilateral). Its vertices are stored
             in the VTK order: local corner c sits at the parameters CORNERS[dim][c], e.g. 3D corner 6 = (1, 1, 1).
    edge     a line between two vertices of a block. It is not stored: the edge between vertices a and b is the
             key (a, b) with a < b, so two blocks that use the same two vertices share the edge automatically.
    side     a boundary piece of a block: one of its 6 faces (3D) or 4 edges (2D). Key: its vertex ids, sorted.
             A side used by one block only is on the outer boundary of the blocking.

Every block edge later carries n cells. Edges that are "parallel" (opposite edges of a block face, followed through
all the blocks) must have the same n, otherwise the blocks would not fit together: such a set is an EDGE CLASS
(edge_class()). Setting the number of cells of one edge therefore sets it for its whole class - this is what ICEM
calls linked / "copy to parallel" edges, here it is always on for the cell count and the default for spacing laws.

The edits (the functionality of ICEM CFD Hexa)
    add_block     one block (a box by two corners, or from given vertices)
    split         cut all the blocks crossed by an edge class with a new layer of vertices at a fraction of each edge
    delete        remove blocks (e.g. the block inside a solid body)
    merge         merge pairs of vertices: a collapsed edge turns a hexahedral block into a wedge (prism) block
    ogrid         wrap selected blocks with a ring of blocks; faces given as `through` are left open, which gives
                  the half O-grid (C-grid), quarter O-grid ...
    move_vertex, set_count, set_law, associate, set_zone

STABLE IDS. New vertices and blocks are named after the operation that makes them ("k3.v2", "k3.b1": the second
vertex and the first block made by operation k3), numbered in a fixed order. Existing vertices and blocks keep
their ids in every edit. So an id means the same thing however the history is replayed, and inserting or removing
an unrelated operation does not rename anything (the same idea as the edge / face lineage of the CAD kernels).

Associations (which surface a side follows), spacing laws and cell counts are carried through every edit: the two
halves of a split edge keep its curve, the pieces of a side keep its surface and boundary name, and so on.
"""

import copy
import itertools

import numpy as np

# Local corners of a block in VTK order (quad: counter-clockwise; hexahedron: bottom face, then top face)
CORNERS = {
    2: ((0, 0), (1, 0), (1, 1), (0, 1)),
    3: ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),
}
CORNER_INDEX = {dim: {c: k for k, c in enumerate(corners)} for dim, corners in CORNERS.items()}
DEFAULT_COUNT = 8            # cells along an edge nobody has set yet [-]


def _local_edges(dim):
    """[(direction d, local corner p, local corner q)]: every edge of a block, pointing from d = 0 to d = 1."""
    out = []
    for d in range(dim):
        for k, c in enumerate(CORNERS[dim]):
            if c[d] == 0:
                other = list(c)
                other[d] = 1
                out.append((d, k, CORNER_INDEX[dim][tuple(other)]))
    return out


def _local_sides(dim):
    """{(d, s): local corners}: the side of a block where parameter d equals s (0 or 1). The corners are listed in
    the side's own frame (u, v) = the remaining directions in increasing order: (u0 v0), (u1 v0), (u1 v1), (u0 v1);
    in 2D a side has two corners (u0, u1)."""
    out = {}
    for d in range(dim):
        others = [a for a in range(dim) if a != d]
        for s in (0, 1):
            frame = ((0, 0), (1, 0), (1, 1), (0, 1)) if dim == 3 else ((0,), (1,))
            corners = []
            for uv in frame:
                c = [0] * dim
                c[d] = s
                for a, value in zip(others, uv):
                    c[a] = value
                corners.append(CORNER_INDEX[dim][tuple(c)])
            out[(d, s)] = tuple(corners)
    return out


LOCAL_EDGES = {dim: _local_edges(dim) for dim in (2, 3)}
LOCAL_SIDES = {dim: _local_sides(dim) for dim in (2, 3)}
SIDE_NAMES = {(0, 0): "i min", (0, 1): "i max", (1, 0): "j min", (1, 1): "j max", (2, 0): "k min", (2, 1): "k max"}


def edge_key(a, b):
    """The key of the edge between two vertices: their ids in sorted order."""
    return (a, b) if a < b else (b, a)


def side_key(vertex_ids):
    """The key of a side: its vertex ids, sorted (with repeats, if an edge of it is collapsed)."""
    return tuple(sorted(vertex_ids))


def multilinear(points, xi):
    """The point at the parameters xi (each 0 ... 1) of a block with corner points `points` (4 or 8 rows)."""
    dim = len(xi)
    out = np.zeros(3)
    for corner, p in zip(CORNERS[dim], points):
        weight = 1.0
        for c, x in zip(corner, xi):
            weight *= x if c else 1.0 - x
        out += weight * np.asarray(p, dtype=float)
    return out


class Blocking:
    """The blocks of one mesh (see the module docstring). dim = 2 (quads in the x-y plane) or 3 (hexahedra)."""

    def __init__(self, dim=3, axisymmetric=False):
        if dim not in (2, 3):
            raise ValueError("a blocking is 2D or 3D")
        self.dim = dim
        self.axisymmetric = bool(axisymmetric) and dim == 2
        self.vertices = {}          # {vertex id: position (3,) [m]}
        self.blocks = {}            # {block id: tuple of 4 / 8 vertex ids in VTK order}
        self.counts = {}            # {edge key: number of cells}; an edge without an entry takes it from its class
        self.laws = {}              # {edge key: {"law": dict (spacing.py), "start": vertex id where the law starts}}
        self.side_assoc = {}        # {side key: {"surface": id or None, "patch": boundary name, "type": patch type}}
        self.edge_assoc = {}        # {edge key: {"curve": id, "span": [s at key[0], s at key[1]] or None}}
        self.edge_copies = {}       # {edge key: [vertex at key[0], vertex at key[1]] of a source edge}: the edge's
                                    # nodes are the source edge's nodes moved by the same offset (exact copies)
        self.vertex_assoc = {}      # {vertex id: {"point": [x, y, z]} or {"curve": id, "s": parameter or None}}
        self.fills = {}             # {block id: how its inside is filled (mesher.py); missing = transfinite}
        self.zones = {}             # {block id: cell zone name}; missing = "fluid"
        self.helpers = {}           # {id: shape spec (shapes.from_spec)}: helper surfaces that are not CAD, e.g. the
                                    # sphere the inner faces of a split O-grid shell are tied to
        self.default_count = DEFAULT_COUNT
        self._auto = 0              # counter of the automatic operation labels "a1", "a2" ... (scripts)

    # ---- copies, comparison -----------------------------------------------------------------------

    def to_dict(self) -> dict:
        """Everything as plain data with sorted keys (used to copy and to compare two blockings exactly)."""
        text = lambda key: "|".join(key) if isinstance(key, tuple) else key      # noqa: E731
        plain = lambda d: {text(k): copy.deepcopy(v) for k, v in sorted(d.items())}   # noqa: E731
        return {"dim": self.dim, "axisymmetric": self.axisymmetric, "default_count": self.default_count,
                "vertices": {k: [float(x) for x in v] for k, v in sorted(self.vertices.items())},
                "blocks": {k: list(v) for k, v in sorted(self.blocks.items())},
                "counts": plain(self.counts), "laws": plain(self.laws), "side_assoc": plain(self.side_assoc),
                "edge_assoc": plain(self.edge_assoc), "vertex_assoc": plain(self.vertex_assoc),
                "fills": plain(self.fills), "zones": plain(self.zones),
                **({"helpers": plain(self.helpers)} if self.helpers else {}),
                **({"edge_copies": plain(self.edge_copies)} if self.edge_copies else {})}

    def copy(self) -> "Blocking":
        other = Blocking(self.dim, self.axisymmetric)
        for name in ("vertices", "blocks", "counts", "laws", "side_assoc", "edge_assoc", "vertex_assoc", "fills",
                     "zones", "helpers", "edge_copies"):
            setattr(other, name, copy.deepcopy(getattr(self, name)))
        other.default_count, other._auto = self.default_count, self._auto
        return other

    def __eq__(self, other):
        return isinstance(other, Blocking) and self.to_dict() == other.to_dict()

    def _label(self, op):
        """The label new ids start with: the operation id, or "a<n>" when the model is edited directly."""
        if op:
            return str(op)
        self._auto += 1
        return f"a{self._auto}"

    # ---- topology queries --------------------------------------------------------------------------

    def block_edges(self, block) -> list:
        """[(direction, vertex at 0, vertex at 1)] of a block: its 4 (2D) or 12 (3D) edges, pointing along +d."""
        v = self.blocks[block]
        return [(d, v[p], v[q]) for d, p, q in LOCAL_EDGES[self.dim]]

    def block_sides(self, block) -> dict:
        """{(d, s): vertex ids of that side in the side's frame}."""
        v = self.blocks[block]
        return {ds: tuple(v[c] for c in local) for ds, local in LOCAL_SIDES[self.dim].items()}

    def edges(self) -> list:
        """Keys of all edges (collapsed edges, whose two ends are one vertex, are not edges)."""
        return sorted({edge_key(a, b) for block in self.blocks for _, a, b in self.block_edges(block) if a != b})

    def edge_blocks(self) -> dict:
        """{edge key: [block ids]}."""
        out = {}
        for block in sorted(self.blocks):
            for _, a, b in self.block_edges(block):
                if a != b and block not in out.setdefault(edge_key(a, b), []):
                    out[edge_key(a, b)].append(block)
        return out

    def sides(self) -> dict:
        """{side key: [(block id, (d, s))]} for every side of every block (fully collapsed sides left out)."""
        out = {}
        for block in sorted(self.blocks):
            for ds, ids in self.block_sides(block).items():
                if len(set(ids)) >= self.dim:              # a side squeezed to a line (3D) or a point (2D) is no side
                    out.setdefault(side_key(ids), []).append((block, ds))
        return out

    def boundary_sides(self) -> dict:
        """{side key: (block id, (d, s))} of the sides that belong to one block only: the outer boundary."""
        return {key: owners[0] for key, owners in self.sides().items() if len(owners) == 1}

    def side_vertices(self, key) -> tuple:
        """The vertex ids of a side in its owner's frame (the first block that has it)."""
        block, ds = self.sides()[key][0]
        return self.block_sides(block)[ds]

    def edge_class(self, a, b) -> list:
        """All edges linked to the edge a -> b (see the module docstring), each as (start, end) pointing the same
        way as a -> b. ValueError if the blocks are joined so that an edge would be linked to itself reversed."""
        if edge_key(a, b) not in set(self.edges()):
            raise ValueError(f"there is no block edge between {a} and {b}")
        by_edge = {}
        for block in sorted(self.blocks):
            for d, p, q in self.block_edges(block):
                if p != q:
                    by_edge.setdefault(edge_key(p, q), []).append((block, d, p, q))
        found = {edge_key(a, b): (a, b)}
        queue = [(a, b)]
        while queue:
            p, q = queue.pop()
            for block, d, lp, lq in by_edge[edge_key(p, q)]:
                same = (lp, lq) == (p, q)
                for d2, p2, q2 in self.block_edges(block):
                    if d2 != d or p2 == q2:
                        continue
                    oriented = (p2, q2) if same else (q2, p2)
                    key = edge_key(p2, q2)
                    if key not in found:
                        found[key] = oriented
                        queue.append(oriented)
                    elif found[key] != oriented:
                        raise ValueError("the blocks are joined with a twist: an edge is linked to itself reversed")
        return sorted(found.values())

    # ---- cell counts and spacing laws ----------------------------------------------------------------

    def count(self, a, b) -> int:
        """Number of cells along the edge a - b: the value set on it or on any edge linked to it."""
        key = edge_key(a, b)
        if key in self.counts:
            return self.counts[key]
        for p, q in self.edge_class(a, b):
            if edge_key(p, q) in self.counts:
                return self.counts[edge_key(p, q)]
        return self.default_count

    def set_count(self, a, b, n):
        """n cells along the edge a - b and along every edge linked to it."""
        n = int(n)
        if n < 1:
            raise ValueError("an edge needs at least one cell")
        for p, q in self.edge_class(a, b):
            self.counts[edge_key(p, q)] = n

    def set_law(self, a, b, law, linked=True):
        """The spacing law of the edge, starting at vertex a (law: a dict of spacing.py, None = uniform).
        linked: the same law on every linked edge, starting at the matching end (ICEM's "copy to parallel")."""
        from aeroflowsim.blocking import spacing
        if law is not None:
            spacing.check_law(law)
        targets = self.edge_class(a, b) if linked else [(a, b)]
        if not linked and edge_key(a, b) not in set(self.edges()):
            raise ValueError(f"there is no block edge between {a} and {b}")
        for p, q in targets:
            if law is None:
                self.laws.pop(edge_key(p, q), None)
            else:
                self.laws[edge_key(p, q)] = {"law": copy.deepcopy(law), "start": p}

    def cell_count(self) -> int:
        """Number of cells the mesh will have (no meshing)."""
        cache, total = {}, 0
        for block in self.blocks:
            n = 1
            for d in range(self.dim):
                a, b = next((p, q) for d2, p, q in self.block_edges(block) if d2 == d and p != q)
                key = edge_key(a, b)
                if key not in cache:
                    cache[key] = self.count(a, b)
                n *= cache[key]
            total += n
        return total

    # ---- building ------------------------------------------------------------------------------------

    def add_vertex(self, position, vertex_id=None, op=None) -> str:
        position = np.asarray(position, dtype=float).ravel()
        if len(position) == 2:
            position = np.r_[position, 0.0]
        if vertex_id is None:
            vertex_id = f"{self._label(op)}.v1"
        if vertex_id in self.vertices:
            raise ValueError(f"the vertex id {vertex_id} is already used")
        self.vertices[vertex_id] = position.copy()
        return vertex_id

    def add_block_from_vertices(self, vertex_ids, block_id=None, op=None) -> str:
        """A block from existing vertices given in VTK order (counter-clockwise quad; hexahedron bottom then top)."""
        ids = tuple(vertex_ids)
        if len(ids) != len(CORNERS[self.dim]) or any(v not in self.vertices for v in ids):
            raise ValueError(f"a {self.dim}D block needs {len(CORNERS[self.dim])} existing vertices")
        if block_id is None:
            block_id = f"{self._label(op)}.b1"
        if block_id in self.blocks:
            raise ValueError(f"the block id {block_id} is already used")
        self.blocks[block_id] = ids
        self._check_shape(block_id)
        return block_id

    def add_block(self, lo, hi, op=None) -> str:
        """One block: the box from corner lo to corner hi [m] (2D: a rectangle in the plane z = 0)."""
        label = self._label(op)
        lo, hi = np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)
        if np.any(hi[:self.dim] <= lo[:self.dim]):
            raise ValueError("the second corner of a block must be larger than the first in every direction")
        ids = []
        for k, c in enumerate(CORNERS[self.dim], start=1):
            p = np.zeros(3)
            p[:self.dim] = [hi[a] if c[a] else lo[a] for a in range(self.dim)]
            ids.append(self.add_vertex(p, f"{label}.v{k}"))
        return self.add_block_from_vertices(ids, f"{label}.b1")

    def move_vertex(self, vertex, position):
        if vertex not in self.vertices:
            raise ValueError(f"there is no vertex {vertex}")
        position = np.asarray(position, dtype=float).ravel()
        self.vertices[vertex] = np.r_[position, 0.0] if len(position) == 2 else position.copy()

    def set_zone(self, blocks, zone):
        for block in blocks:
            if block not in self.blocks:
                raise ValueError(f"there is no block {block}")
            self.zones[block] = str(zone)

    def associate(self, side, surface=None, patch=None, patch_type=None):
        """Tie a side (its vertex ids in any order) to a surface of the geometry and / or give it a boundary name.
        surface=None with a patch: the side stays where the blocks put it (flat) but gets the boundary name."""
        key = side_key(side)
        if key not in self.sides():
            raise ValueError("these vertices are not a side of a block")
        old = self.side_assoc.get(key, {})
        name = patch if patch is not None else old.get("patch", "")
        kind = patch_type if patch_type is not None else old.get("type", "wall")
        self.side_assoc[key] = {"surface": surface, "patch": name, "type": kind}

    def associate_edge(self, a, b, curve, span=None):
        """Tie the edge a - b to a curve of the geometry; span = (parameter at a, parameter at b) of a curve with
        parameters (needed on a closed curve, where there are two ways round)."""
        key = edge_key(a, b)
        if key not in set(self.edges()):
            raise ValueError(f"there is no block edge between {a} and {b}")
        if span is not None:
            span = [float(span[0]), float(span[1])] if key == (a, b) else [float(span[1]), float(span[0])]
        self.edge_assoc[key] = {"curve": curve, "span": span}

    def copy_edge(self, a, b, source_a, source_b):
        """The edge a - b takes the nodes of the edge source_a - source_b, moved by the offset a - source_a (both
        edges need the same cell count): e.g. a wing's outline on the far side, an exact copy of the tip's, so the
        cells between are straight prisms."""
        key = edge_key(a, b)
        edges = set(self.edges())
        if key not in edges or edge_key(source_a, source_b) not in edges:
            raise ValueError(f"there is no block edge between {a} and {b} (or its source)")
        self.edge_copies[key] = [source_a, source_b] if key == (a, b) else [source_b, source_a]

    # ---- split ---------------------------------------------------------------------------------------

    def split(self, a, b, fraction=0.5, op=None) -> dict:
        """Cut every block crossed by the edges linked to a - b: each such edge gets a new vertex at `fraction` of
        its length from its a-side end. Returns {"vertices": {edge key: new vertex}, "blocks": [new block ids]}."""
        from aeroflowsim.blocking import spacing
        if not 0.0 < fraction < 1.0:
            raise ValueError("the split position must lie between the two ends of the edge (0 < fraction < 1)")
        label = self._label(op)
        cls = self.edge_class(a, b)
        counts = {edge_key(p, q): self.count(p, q) for p, q in cls[:1]}
        n = next(iter(counts.values()))
        n_low = min(max(int(round(n * fraction)), 1), max(n - 1, 1))
        n_high = max(n - n_low, 1)
        mids = {}
        for k, (p, q) in enumerate(cls, start=1):
            mid = f"{label}.v{k}"
            self.vertices[mid] = (1.0 - fraction) * self.vertices[p] + fraction * self.vertices[q]
            key = edge_key(p, q)
            mids[key] = mid
            self.counts.pop(key, None)
            self.counts[edge_key(p, mid)], self.counts[edge_key(mid, q)] = n_low, n_high
            record = self.laws.pop(key, None)
            if record:                                        # each half keeps the spacing at its old end
                first, last = spacing.split_law(record["law"])
                start, end = (p, q) if record["start"] == p else (q, p)
                if first:
                    self.laws[edge_key(start, mid)] = {"law": first, "start": start}
                if last:
                    self.laws[edge_key(end, mid)] = {"law": last, "start": end}
            self.edge_copies.pop(key, None)          # a split edge is no longer a copy of its source
            assoc = self.edge_assoc.pop(key, None)
            if assoc:
                span = assoc.get("span")
                s_p, s_q = (span if key == (p, q) else span[::-1]) if span else (None, None)
                s_mid = None if span is None else (1.0 - fraction) * s_p + fraction * s_q
                for u, v, su, sv in ((p, mid, s_p, s_mid), (mid, q, s_mid, s_q)):
                    k2 = edge_key(u, v)
                    self.edge_assoc[k2] = {"curve": assoc["curve"],
                                           "span": None if span is None else ([su, sv] if k2 == (u, v) else [sv, su])}
                self.vertex_assoc[mid] = {"curve": assoc["curve"], "s": s_mid}

        new_blocks = []
        affected = [blk for blk in sorted(self.blocks)
                    if any(edge_key(p, q) in mids for _, p, q in self.block_edges(blk) if p != q)]
        for k, block in enumerate(affected, start=1):
            verts = self.blocks[block]
            dirs = {d for d, p, q in self.block_edges(block) if p != q and edge_key(p, q) in mids}
            if len(dirs) != 1:
                raise ValueError(f"block {block} is crossed twice by this split; split a different edge")
            d = dirs.pop()
            low, high = list(verts), list(verts)
            for d2, lp, lq in LOCAL_EDGES[self.dim]:
                if d2 == d:
                    mid = verts[lp] if verts[lp] == verts[lq] else mids[edge_key(verts[lp], verts[lq])]
                    low[lq], high[lp] = mid, mid
            new_id = f"{label}.b{k}"
            old_sides = self.block_sides(block)
            # spacing laws of the edges across the cut: the new edges in the cut plane get the law of the d = 0 side
            for d2, lp, lq in LOCAL_EDGES[self.dim]:
                if d2 != d and CORNERS[self.dim][lp][d] == 0:
                    record = self.laws.get(edge_key(verts[lp], verts[lq]))
                    new_edge = (low[self._across(lp, d)], low[self._across(lq, d)])
                    if record and new_edge[0] != new_edge[1] and edge_key(*new_edge) not in self.laws:
                        start = new_edge[0] if record["start"] == verts[lp] else new_edge[1]
                        self.laws[edge_key(*new_edge)] = {"law": copy.deepcopy(record["law"]), "start": start}
            self.blocks[block] = tuple(low)
            self.blocks[new_id] = tuple(high)
            for name in ("zones", "fills"):
                store = getattr(self, name)
                if block in store:
                    store[new_id] = copy.deepcopy(store[block])
            # the sides along the cut direction are cut in two: both pieces keep the surface and boundary name
            for ds, ids in old_sides.items():
                assoc = self.side_assoc.get(side_key(ids))
                if assoc is None or ds[0] == d:
                    continue
                for child in (block, new_id):
                    self.side_assoc.setdefault(side_key(self.block_sides(child)[ds]), copy.deepcopy(assoc))
            new_blocks.append(new_id)
        self._prune()
        return {"vertices": mids, "blocks": new_blocks}

    def _across(self, corner, d) -> int:
        """The local corner on the other side of the block along direction d."""
        c = list(CORNERS[self.dim][corner])
        c[d] = 1 - c[d]
        return CORNER_INDEX[self.dim][tuple(c)]

    # ---- delete, merge ---------------------------------------------------------------------------------

    def delete(self, blocks):
        """Remove blocks (e.g. the block inside a solid body); vertices no block uses any more go too."""
        for block in blocks:
            if block not in self.blocks:
                raise ValueError(f"there is no block {block}")
        for block in blocks:
            del self.blocks[block]
        self._prune()

    def merge(self, pairs):
        """Merge vertices: pairs = [(keep, remove), ...]; every `remove` vertex becomes its `keep` vertex. The two
        must be the ends of an edge. In 3D a block may lose two parallel edges of one face (it becomes a wedge
        whose cells are prisms); in 2D one edge (a triangle block). Anything else is refused with a message."""
        edges = set(self.edges())
        rename = {}
        for keep, remove in pairs:
            if edge_key(keep, remove) not in edges:
                raise ValueError(f"{keep} and {remove} are not the two ends of a block edge")
            rename[remove] = keep
        resolve = lambda v: resolve(rename[v]) if v in rename else v           # noqa: E731
        before = copy.deepcopy(self.blocks)
        self.blocks = {k: tuple(resolve(v) for v in ids) for k, ids in self.blocks.items()}
        try:
            for block in self.blocks:
                self._check_shape(block)
        except ValueError:
            self.blocks = before
            raise
        for name in ("counts", "laws", "edge_assoc"):
            store, new = getattr(self, name), {}
            for (p, q), value in store.items():
                p2, q2 = resolve(p), resolve(q)
                if p2 != q2:
                    if isinstance(value, dict) and value.get("start") in rename:
                        value = {**value, "start": resolve(value["start"])}
                    if name == "edge_assoc" and value.get("span") and edge_key(p2, q2) != (p2, q2):
                        value = {**value, "span": value["span"][::-1]}
                    new.setdefault(edge_key(p2, q2), value)
            setattr(self, name, new)
        self.side_assoc = {side_key(resolve(v) for v in key): value for key, value in self.side_assoc.items()}
        self._prune()

    def _check_shape(self, block):
        """ValueError unless the block is a full block, or a wedge (3D) / triangle (2D) from merged vertices."""
        verts = self.blocks[block]
        unique = len(set(verts))
        collapsed = [(d, p, q) for d, p, q in LOCAL_EDGES[self.dim] if verts[p] == verts[q]]
        if unique == len(verts):
            return
        if self.dim == 2 and unique == 3 and len(collapsed) == 1:
            return
        if self.dim == 3 and unique == 6 and len(collapsed) == 2 and collapsed[0][0] == collapsed[1][0]:
            on_one_side = any({collapsed[0][1], collapsed[0][2], collapsed[1][1], collapsed[1][2]} == set(local)
                              for local in LOCAL_SIDES[3].values())
            if on_one_side:
                return
        raise ValueError(f"block {block} would be squeezed into a shape that cannot be meshed. A block may lose one "
                         "edge (2D) or two parallel edges of one face (3D, a wedge): merge both vertex pairs "
                         "of that face in one step.")

    def _prune(self):
        """Drop vertices no block uses and settings of edges / sides / blocks that no longer exist."""
        used = {v for ids in self.blocks.values() for v in ids}
        self.vertices = {k: v for k, v in self.vertices.items() if k in used}
        self.vertex_assoc = {k: v for k, v in self.vertex_assoc.items() if k in used}
        edges, sides = set(self.edges()), self.sides()
        for name in ("counts", "laws", "edge_assoc"):
            setattr(self, name, {k: v for k, v in getattr(self, name).items() if k in edges})
        self.side_assoc = {k: v for k, v in self.side_assoc.items() if k in sides}
        for name in ("fills", "zones"):
            setattr(self, name, {k: v for k, v in getattr(self, name).items() if k in self.blocks})

    # ---- O-grid ----------------------------------------------------------------------------------------

    def ogrid(self, blocks, through=(), offset=0.25, n_radial=4, op=None) -> dict:
        """Wrap the selected blocks with a ring of blocks (an O-grid).

        Every outer side of the selection gets a new block between it and a shrunk copy of the selection. Sides
        listed in `through` (each: its vertex ids) are left open: the O-grid passes through them, which gives a half
        O-grid (C-grid) with one, a quarter O-grid with two neighbouring sides, and so on. A `through` side must lie
        on the outer boundary of the whole blocking (typically a symmetry plane).
        offset: how far the copy is shrunk, as a share of each block's width (0 < offset < 0.5).
        n_radial: cells across the ring. Returns {"vertices": {old vertex: inner copy}, "blocks": [ring block ids]}.
        """
        if not 0.0 < offset < 0.5:
            raise ValueError("the O-grid offset must lie between 0 and 0.5 (a share of the block width)")
        selected = sorted(set(blocks))
        if not selected or any(blk not in self.blocks for blk in selected):
            raise ValueError("select at least one existing block for the O-grid")
        for block in selected:
            if len(set(self.blocks[block])) != len(self.blocks[block]):
                raise ValueError(f"block {block} has merged vertices; an O-grid needs full blocks")
        label = self._label(op)
        sides = self.sides()
        open_keys = {side_key(t) for t in through}
        unknown = open_keys - set(sides)
        if unknown:
            raise ValueError("a 'through' face of the O-grid is not a side of a block")
        shell, open_sides = {}, {}
        for block in selected:
            for ds, ids in self.block_sides(block).items():
                key = side_key(ids)
                owners = [b for b, _ in sides[key]]
                if sum(b in selected for b in owners) == 2:
                    continue                                              # between two selected blocks
                if key in open_keys:
                    if len(owners) > 1:
                        raise ValueError("the O-grid cannot pass through a face with a block behind it: add that "
                                         "block to the selection")
                    open_sides[(block, ds)] = key
                else:
                    shell[(block, ds)] = key
        if not shell:
            raise ValueError("every outer face of the selection is a 'through' face: nothing is left to wrap")
        shell_vertices = {v for key in shell.values() for v in key}
        # the shrunk copy: each vertex moves inwards, in every block, along the directions in which that block's
        # side at the vertex is wrapped; the positions suggested by the blocks round a vertex are averaged
        suggestions = {v: [] for v in shell_vertices}
        for block in selected:
            verts = self.blocks[block]
            points = [self.vertices[v] for v in verts]
            for c, v in enumerate(verts):
                if v not in shell_vertices:
                    continue
                xi = [float(x) for x in CORNERS[self.dim][c]]
                moved = False
                for d in range(self.dim):
                    s = CORNERS[self.dim][c][d]
                    if (block, (d, s)) in shell:
                        xi[d] = offset if s == 0 else 1.0 - offset
                        moved = True
                if moved:
                    suggestions[v].append(multilinear(points, xi))
        image = {}
        for k, v in enumerate(sorted(shell_vertices), start=1):
            image[v] = f"{label}.v{k}"
            self.vertices[image[v]] = np.mean(suggestions[v], axis=0)
        inner = lambda v: image.get(v, v)                                     # noqa: E731

        old_blocks = {block: self.blocks[block] for block in selected}
        old_sides = {block: self.block_sides(block) for block in selected}
        # counts and laws of the selection's edges go with the shrunk copy too
        for store in (self.counts, self.laws):
            for (p, q), value in list(store.items()):
                if (p in image or q in image) and inner(p) != inner(q):
                    if isinstance(value, dict) and "start" in value:
                        value = {**copy.deepcopy(value), "start": inner(value["start"])}
                    store.setdefault(edge_key(inner(p), inner(q)), value)
        for block in selected:
            self.blocks[block] = tuple(inner(v) for v in old_blocks[block])
        ring = []
        for k, ((block, (d, s)), key) in enumerate(sorted(shell.items()), start=1):
            old = old_blocks[block]
            verts = [old[c] if CORNERS[self.dim][c][d] == s else image[old[self._across(c, d)]]
                     for c in range(len(old))]
            new_id = f"{label}.b{k}"
            self.blocks[new_id] = tuple(verts)
            if block in self.zones:
                self.zones[new_id] = self.zones[block]
            ring.append(new_id)
            for d2 in range(self.dim):                    # the ring block's sides that lie in a 'through' face
                for s2 in (0, 1):
                    assoc = self.side_assoc.get(open_sides.get((block, (d2, s2))))
                    if d2 != d and assoc is not None:
                        self.side_assoc[side_key(self.block_sides(new_id)[(d2, s2)])] = copy.deepcopy(assoc)
        for (block, ds), key in open_sides.items():      # ... and the shrunk block's own piece of that face
            assoc = self.side_assoc.get(key)
            if assoc is not None:
                self.side_assoc[side_key(self.block_sides(block)[ds])] = copy.deepcopy(assoc)
        for v, copy_id in image.items():
            self.counts[edge_key(v, copy_id)] = int(n_radial)
        self._prune()
        return {"vertices": image, "blocks": ring}

    # ---- checks ----------------------------------------------------------------------------------------

    def corner_jacobians(self, block) -> np.ndarray:
        """Signed size of the block at each corner: the triple product (3D) or cross product (2D) of the edges that
        leave the corner along +i, +j (, +k). All positive = a right-handed block that is not folded."""
        verts = self.blocks[block]
        points = np.array([self.vertices[v] for v in verts])
        out = []
        for c, corner in enumerate(CORNERS[self.dim]):
            legs = []
            for d in range(self.dim):
                other = self._across(c, d)
                legs.append((points[other] - points[c]) * (1.0 if corner[d] == 0 else -1.0))
            out.append(np.cross(legs[0], legs[1])[2] if self.dim == 2 else np.dot(np.cross(legs[0], legs[1]), legs[2]))
        return np.array(out)

    def check(self) -> list:
        """[(level, text)]: problems of the blocking in plain words, each with what to do about it."""
        messages = []
        if not self.blocks:
            return [("error", "There are no blocks yet: start with a block around the geometry or a template.")]
        for block in sorted(self.blocks):
            verts = self.blocks[block]
            if len(set(verts)) != len(verts):
                continue                                   # wedge / triangle blocks: judged by the mesh quality
            jac = self.corner_jacobians(block)
            points = np.array([self.vertices[v] for v in verts])
            size = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))
            flat = 1e-9 * size ** self.dim                 # a corner may be flat (180 deg: a C- or half-ring block)
            if np.all(jac < -flat):
                messages.append(("error", f"Block {block} is inside out (its vertices are in a left-handed order)."))
            elif np.any(jac < -flat):
                worst = verts[int(np.argmin(jac))]
                messages.append(("error", f"Block {block} is folded at vertex {worst}: move that vertex back so "
                                          "the block's corners are convex."))
        for key in self.edges():
            values = {self.counts[edge_key(p, q)] for p, q in self.edge_class(*key) if edge_key(p, q) in self.counts}
            if len(values) > 1:
                messages.append(("error", f"The linked edges of {key[0]} - {key[1]} have different cell counts "
                                          f"({sorted(values)}): set the number of cells of this edge again."))
        seen = []
        for text in messages:
            if text not in seen:
                seen.append(text)
        return seen


def block_pairs(blocking) -> list:
    """[(block a, block b)] of blocks that share a side (useful for drawing and tests)."""
    return [tuple(b for b, _ in owners) for owners in blocking.sides().values() if len(owners) == 2]


def all_corner_combinations(dim):
    """Every corner as a tuple of 0 / 1 (tests)."""
    return list(itertools.product((0, 1), repeat=dim))
