# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Smart spacing rules of a blocking (aeroflowsim/blocking/smart_spacing.py), each on a case with a known answer."""

import numpy as np
import pytest

from aeroflowsim.blocking import Blocking
from aeroflowsim.blocking import smart_spacing as S
from aeroflowsim.blocking.model import edge_key


def two_blocks(n_left=10, n_right=2):
    """A 2 x 1 x 1 box split at x = 1: left cells 1 / n_left, right cells 1 / n_right along x."""
    b = Blocking(3)
    block = b.add_block((0, 0, 0), (2, 1, 1))
    v = b.blocks[block]
    made = b.split(v[0], v[1], 0.5)
    mid = next(iter(made["vertices"].values()))
    for other in (v[3], v[4]):
        b.set_count(v[0], other, 4)
    b.set_count(v[0], mid, n_left)
    b.set_count(mid, v[1], n_right)
    return b, v[0], mid, v[1]


def apply(b, s):
    return S._with_edits(b, s.edits)


def test_cell_sizes_and_growth_follow_the_law():
    b, a, mid, c = two_blocks()
    assert np.allclose(S.cell_sizes(b, a, mid), 0.1) and np.allclose(S.cell_sizes(b, mid, c), 0.5)
    b.set_law(mid, c, {"kind": "geometric", "h1": 0.05})
    sizes = S.cell_sizes(b, c, mid)                       # read from the other end: reversed
    assert sizes[-1] == pytest.approx(0.05) and sizes.sum() == pytest.approx(1.0)
    assert S.growth(np.array([1.0, 1.2, 1.44])) == pytest.approx(1.2)


def test_a_size_jump_is_found_and_the_fix_removes_it():
    """Cells 0.1 on the left, 0.5 on the right: a jump of 5 at x = 1. The suggestion starts the right edge with the
    0.1 cell and adds cells until the growth is at most 1.25; after it no jump is left anywhere."""
    b, a, mid, c = two_blocks()
    out = S.smooth_transitions(b)
    assert len(out) == 1 and mid in out[0].title and "5" in out[0].reason
    fixed = apply(b, out[0])
    sizes = S.cell_sizes(fixed, mid, c)
    assert sizes[0] == pytest.approx(0.1, rel=1e-9) and S.growth(sizes) <= S.GROWTH_LIMIT + 1e-12
    assert sizes.sum() == pytest.approx(1.0) and fixed.count(mid, c) > 2
    assert out[0].cells == fixed.cell_count()
    assert S.smooth_transitions(fixed) == []
    assert b.count(mid, c) == 2 and not b.laws                 # the suggestion changed nothing by itself


def test_equal_cells_and_gentle_jumps_give_no_suggestion():
    assert S.smooth_transitions(two_blocks(10, 10)[0]) == []
    assert S.smooth_transitions(two_blocks(10, 8)[0]) == []          # ratio 1.25 < 1.3


def test_distance_to_triangles_matches_brute_force():
    rng = np.random.default_rng(3)
    tri = rng.normal(size=(40, 3, 3))
    uv = rng.random((200000, 2))
    uv = np.where(uv.sum(axis=1, keepdims=True) > 1, 1 - uv, uv)
    for p in rng.normal(scale=2.0, size=(10, 3)):
        brute = min(np.sqrt((((t[0] + uv[:, :1] * (t[1] - t[0]) + uv[:, 1:] * (t[2] - t[0])) - p) ** 2).sum(1)).min()
                    for t in tri)
        exact = S._closest_on_triangles(p, tri)
        assert exact <= brute + 1e-12 and brute - exact < 5e-3


def test_first_cell_for_y_plus_on_a_wall():
    """The bottom face z = 0 of a unit box is the wall: the z edges start with h and grow by at most 1.2."""
    b = Blocking(3)
    block = b.add_block((0, 0, 0), (1, 1, 1))
    v = b.blocks[block]
    for other in (v[1], v[3], v[4]):
        b.set_count(v[0], other, 8)
    wall = np.array([[[0, 0, 0], [1, 0, 0], [1, 1, 0]], [[0, 0, 0], [1, 1, 0], [0, 1, 0]]], dtype=float)
    walls = S.wall_vertices(b, wall, 1e-9)
    assert walls == set(v[:4])
    h = 1e-4
    (s,) = S.first_cell_y_plus(b, walls, h)
    fixed = apply(b, s)
    sizes = S.cell_sizes(fixed, v[0], v[4])
    assert sizes[0] == pytest.approx(h, rel=1e-9) and S.growth(sizes) <= S.WALL_GROWTH + 1e-9
    assert sizes.sum() == pytest.approx(1.0)
    assert fixed.count(v[0], v[4]) == int(np.ceil(np.log(1 + 0.2 / h) / np.log(1.2)))
    assert fixed.count(v[0], v[1]) == 8                          # edges along the wall unchanged
    assert edge_key(v[0], v[1]) not in fixed.laws
