# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Smart rules for the cell spacing of a blocking: suggestions with reasons, applied only by the user.

Each rule is one small function of the blocking (and, where it needs them, the wall and the flow) that returns
SpacingSuggestion objects: a title, a reason in plain words, and the edits (cell counts and spacing laws on edges,
each applied to the edge and every edge linked to it, as the user would do by hand). Nothing here changes a blocking.

1. smooth_transitions: where two edges continue the same grid line through a vertex (found from the block layout:
   two edges at a vertex that lie in no common block continue each other, as +x and -x do in a regular grid, while
   two edges of one block are different index directions), the cell sizes on both sides of
   the vertex should not jump. A jump larger than RATIO_LIMIT (1.3) spoils the accuracy there (the truncation error of
   a stretched grid grows with the size ratio, Thompson, Soni & Weatherill 1999, ch. 2; commercial meshers warn above
   about 1.2 - 1.3). The fix: a geometric law on the edge with the larger cells that starts with the smaller cell at
   that vertex (and keeps its other end), with more cells if its growth would exceed GROWTH_LIMIT (1.25).
2. first_cell_y_plus (viscous runs): the edges that leave a wall get a geometric law whose first cell is the height
   for y+ = 1 (smart_rules.first_layer_height, flat-plate estimate) and growth at most WALL_GROWTH (1.2): the low-Re
   wall treatment has no wall functions, so the first cell must lie in the viscous sublayer.
3. steep_growth: an edge whose cells grow by more than STEEP_GROWTH (1.4) from one to the next (for example a
   clustered law kept while the cell number was lowered): more cells, the same law, growth at most GROWTH_LIMIT.
   (The coarse level of the sphere template grows by 1.365 in its outer region: a refinement family, medium 1.23,
   fine 1.15; not reported.)
The bow-shock rule (the shell of the sphere O-grid placed outside the estimated shock) lives in the template
suggestion (gui/blocking_logic.suggest_template), because it moves blocks rather than spacings.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from aeroflowsim.blocking import spacing
from aeroflowsim.blocking.model import edge_key

RATIO_LIMIT = 1.3       # largest size ratio of the two cells on both sides of a vertex on one grid line [-]
GROWTH_LIMIT = 1.25     # largest ratio of neighbouring cells along an edge that a suggested law may have [-]
STEEP_GROWTH = 1.4      # an edge whose own cells grow faster than this is reported (rule 3) [-]
WALL_GROWTH = 1.2       # growth of the wall-normal cells from the first cell [-]
STRAIGHT = -0.5         # ... and their directions (away from the vertex) are more than 120 degrees apart (the
                        # grid line of an O-grid bends where it crosses the shell, by 30 degrees or more)


@dataclass
class SpacingSuggestion:
    title: str
    reason: str
    edits: list = field(default_factory=list)      # {"kind": "count"|"law", "edge": [a, b], "n": .., "law": ..}
    cells: int = 0                                  # cell number of the blocking after the edits
    rule: str = ""


# ---- sizes along an edge -----------------------------------------------------------------------------------

def edge_length(b, a, c) -> float:
    return float(np.linalg.norm(np.asarray(b.vertices[c], dtype=float) - np.asarray(b.vertices[a], dtype=float)))


def cell_sizes(b, a, c, n=None, law="keep") -> np.ndarray:
    """Sizes of the cells along the edge from vertex a to vertex c [m] (straight edge length; the law of the
    blocking, or the one given)."""
    key = edge_key(a, c)
    n = b.count(a, c) if n is None else n
    length = edge_length(b, a, c)
    if law == "keep":
        record = b.laws.get(key)
        law, start = (record["law"], record["start"]) if record else (None, a)
    else:
        start = a
    t = np.linspace(0.0, 1.0, n + 1) if law is None else spacing.fractions(law, n, length)
    sizes = np.diff(t) * length
    return sizes if start == a else sizes[::-1]


def growth(sizes) -> float:
    """Largest ratio of two neighbouring cells (>= 1)."""
    if len(sizes) < 2:
        return 1.0
    r = sizes[1:] / sizes[:-1]
    return float(max(r.max(), (1.0 / r).max()))


def _with_edits(b, edits):
    """A copy of the blocking with the edits applied (to judge the new cell number)."""
    new = b.copy()
    for e in edits:
        if e["kind"] == "count":
            new.set_count(*e["edge"], e["n"])
        else:
            new.set_law(*e["edge"], e["law"], linked=e.get("linked", True))
    return new


def _fit(b, a, c, law):
    """(cells, law) for the edge a -> c: the current count, raised until the law's growth is at most GROWTH_LIMIT
    (None if even ten times the cells do not reach it, or the law cannot be met)."""
    n0 = b.count(a, c)
    for n in range(n0, 10 * n0 + 50):
        try:
            sizes = cell_sizes(b, a, c, n, law)
        except ValueError:
            continue
        if growth(sizes) <= GROWTH_LIMIT:
            return n
    return None


def _mm(metres) -> str:
    return f"{metres * 1000.0:.3g} mm"


# ---- rule 1: smooth transitions ----------------------------------------------------------------------------

def smooth_transitions(b) -> list:
    """Edges whose cells jump in size where they continue another edge of the same grid line."""
    at = {}
    for a, c in b.edges():
        if a == c:
            continue
        at.setdefault(a, []).append((a, c))
        at.setdefault(c, []).append((c, a))
    in_blocks = b.edge_blocks()                         # {edge key: [block ids]}
    worst = {}                                          # edge class -> (ratio, vertex, big edge, small size)
    for v, edges in at.items():
        p = np.asarray(b.vertices[v], dtype=float)
        dirs = []
        for (_v, other) in edges:
            d = np.asarray(b.vertices[other], dtype=float) - p
            dirs.append(d / max(np.linalg.norm(d), 1e-300))
        for i in range(len(edges)):
            for j in range(i + 1, len(edges)):
                if float(dirs[i] @ dirs[j]) > STRAIGHT:
                    continue
                if set(in_blocks[edge_key(*edges[i])]) & set(in_blocks[edge_key(*edges[j])]):
                    continue                            # two directions of one block: not one grid line
                s_i = cell_sizes(b, *edges[i])[0]
                s_j = cell_sizes(b, *edges[j])[0]
                big, small = (edges[i], s_j) if s_i > s_j else (edges[j], s_i)
                ratio = max(s_i, s_j) / min(s_i, s_j)
                if ratio <= RATIO_LIMIT:
                    continue
                cls = frozenset(edge_key(*e) for e in b.edge_class(*big))
                if cls not in worst or ratio > worst[cls][0]:
                    worst[cls] = (ratio, v, big, small)
    out = []
    for ratio, v, (a, c), small in sorted(worst.values(), key=lambda w: -w[0]):
        far = cell_sizes(b, a, c)[-1]
        law = {"kind": "geometric", "h1": float(small)}
        if far < 0.95 * edge_length(b, a, c) / b.count(a, c):   # the far end was clustered: keep that cell too
            law["h2"] = float(far)
        n = _fit(b, a, c, law)
        if n is None:
            continue
        edits = []
        if n != b.count(a, c):
            edits.append({"kind": "count", "edge": [a, c], "n": n})
        edits.append({"kind": "law", "edge": [a, c], "law": law, "linked": True})
        cells = _with_edits(b, edits).cell_count()
        more = f" and {n} cells instead of {b.count(a, c)}" if n != b.count(a, c) else ""
        out.append(SpacingSuggestion(
            f"Smooth the cell size at vertex {v}",
            f"At vertex {v} the cells of edge {a} - {c} are {ratio:.2g} times the size of the cells on the other side "
            f"of the same grid line (limit {RATIO_LIMIT:g}): a jump like this spoils the accuracy there. Suggested: "
            f"cells growing geometrically from {_mm(small)} at {v}{more}, growth at most {GROWTH_LIMIT:g}; "
            f"{cells:,} cells in all.", edits, cells, "smooth_transitions"))
    return out


# ---- rule 3: steep growth along an edge -------------------------------------------------------------------

def steep_growth(b) -> list:
    """Edges whose own cells grow too fast (one suggestion per group of linked edges, the steepest edge)."""
    worst = {}
    for a, c in b.edges():
        g = growth(cell_sizes(b, a, c))
        if g <= STEEP_GROWTH:
            continue
        cls = frozenset(edge_key(*e) for e in b.edge_class(a, c))
        if cls not in worst or g > worst[cls][0]:
            worst[cls] = (g, a, c)
    out = []
    for g, a, c in sorted(worst.values(), key=lambda w: -w[0]):
        record = b.laws.get(edge_key(a, c))
        law, start = (record["law"], record["start"]) if record else (None, a)
        if law is None:
            continue                                    # equal cells cannot grow
        other = c if start == a else a
        n = _fit(b, start, other, law)
        if n is None or n == b.count(a, c):
            continue
        edits = [{"kind": "count", "edge": [start, other], "n": n}]
        cells = _with_edits(b, edits).cell_count()
        out.append(SpacingSuggestion(
            f"More cells on edge {a} - {c}",
            f"The cells of edge {a} - {c} grow by {g:.3g} from one to the next (limit {STEEP_GROWTH:g}): neighbouring "
            f"cells that differ this much spoil the accuracy. Suggested: {n} cells instead of {b.count(a, c)} with "
            f"the same spacing law (growth at most {GROWTH_LIMIT:g}); {cells:,} cells in all.", edits, cells,
            "steep_growth"))
    return out


# ---- rule 2: first cell from y+ ----------------------------------------------------------------------------

def _closest_on_triangles(p, tri):
    """Distance from point p (3,) to the nearest of the triangles tri (m, 3, 3) [m] (Ericson 2005, 5.1.5)."""
    a, b_, c = tri[:, 0], tri[:, 1], tri[:, 2]
    ab, ac, ap = b_ - a, c - a, p - a
    d1, d2 = np.einsum("ij,ij->i", ab, ap), np.einsum("ij,ij->i", ac, ap)
    bp = p - b_
    d3, d4 = np.einsum("ij,ij->i", ab, bp), np.einsum("ij,ij->i", ac, bp)
    cp = p - c
    d5, d6 = np.einsum("ij,ij->i", ab, cp), np.einsum("ij,ij->i", ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    denom = va + vb + vc
    with np.errstate(divide="ignore", invalid="ignore"):
        v = np.where(denom != 0.0, vb / denom, 0.0)
        w = np.where(denom != 0.0, vc / denom, 0.0)
    q = a + ab * v[:, None] + ac * w[:, None]                         # inside the face
    q = np.where(((d1 <= 0) & (d2 <= 0))[:, None], a, q)
    q = np.where(((d3 >= 0) & (d4 <= d3))[:, None], b_, q)
    q = np.where(((d6 >= 0) & (d5 <= d6))[:, None], c, q)
    with np.errstate(divide="ignore", invalid="ignore"):
        t_ab = np.clip(np.where(d1 - d3 != 0, d1 / (d1 - d3), 0.0), 0, 1)
        t_ac = np.clip(np.where(d2 - d6 != 0, d2 / (d2 - d6), 0.0), 0, 1)
        t_bc = np.clip(np.where((d4 - d3) + (d5 - d6) != 0, (d4 - d3) / ((d4 - d3) + (d5 - d6)), 0.0), 0, 1)
    q = np.where(((vc <= 0) & (d1 >= 0) & (d3 <= 0))[:, None], a + ab * t_ab[:, None], q)
    q = np.where(((vb <= 0) & (d2 >= 0) & (d6 <= 0))[:, None], a + ac * t_ac[:, None], q)
    q = np.where(((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0))[:, None], b_ + (c - b_) * t_bc[:, None], q)
    return float(np.sqrt(((q - p) ** 2).sum(axis=1)).min())


def wall_vertices(b, wall_triangles, tolerance) -> set:
    """Vertices of the blocking that lie on the wall (within `tolerance` [m] of its triangles (m, 3, 3))."""
    tri = np.asarray(wall_triangles, dtype=float).reshape(-1, 3, 3)
    if not len(tri):
        return set()
    return {v for v, p in b.vertices.items() if _closest_on_triangles(np.asarray(p, dtype=float), tri) <= tolerance}


def first_cell_y_plus(b, walls, first_height) -> list:
    """One suggestion: every edge class that leaves the wall starts with the y+ = 1 cell and grows by WALL_GROWTH."""
    classes = {}
    for a, c in b.edges():
        if (a in walls) == (c in walls):
            continue
        a, c = (a, c) if a in walls else (c, a)                   # from the wall outwards
        cls = frozenset(edge_key(*e) for e in b.edge_class(a, c))
        length = edge_length(b, a, c)
        if cls not in classes or length > classes[cls][2]:
            classes[cls] = (a, c, length)
    if not classes:
        return []
    edits, worst = [], 0
    law = {"kind": "geometric", "h1": float(first_height)}
    for a, c, length in sorted(classes.values()):
        r = WALL_GROWTH
        need = math.ceil(math.log(1.0 + length * (r - 1.0) / first_height) / math.log(r))
        n = max(b.count(a, c), need)
        if n != b.count(a, c):
            edits.append({"kind": "count", "edge": [a, c], "n": int(n)})
            worst = max(worst, n - b.count(a, c))
        edits.append({"kind": "law", "edge": [a, c], "law": law, "linked": True})
    cells = _with_edits(b, edits).cell_count()
    return [SpacingSuggestion(
        "First cell at the wall for y+ = 1",
        f"Viscous run: the first cell on the wall should be about {_mm(first_height)} high (y+ = 1, flat-plate "
        f"estimate), growing by at most {WALL_GROWTH:g} away from the wall, because the low-Re wall treatment has no "
        f"wall functions. Suggested on the {len(classes)} edge group(s) that leave the wall"
        + (f" (up to {worst} more cells per edge)" if worst else "") + f"; {cells:,} cells in all.",
        edits, cells, "first_cell_y_plus")]


def suggestions(b, wall_triangles=None, tolerance=0.0, first_height=None) -> list:
    """Every spacing suggestion for the blocking (first_height: the y+ = 1 height of a viscous run, else None)."""
    out = []
    if first_height and wall_triangles is not None:
        out += first_cell_y_plus(b, wall_vertices(b, wall_triangles, tolerance), first_height)
    out += smooth_transitions(b)
    out += steep_growth(b)
    return out
