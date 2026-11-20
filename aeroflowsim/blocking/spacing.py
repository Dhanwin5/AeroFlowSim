# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Spacing laws: where the n + 1 nodes sit along a block edge of length L.

A law is a small dict; fractions(law, n, L) returns the node positions t_0 = 0 < t_1 < ... < t_n = 1 as fractions of
the edge length, measured from the law's START end (the model stores which vertex that is). Lengths are metres.

    {"kind": "uniform"}                         equal cells.
    {"kind": "geometric", "h1": h}              first cell exactly h, every next cell r times the one before; r is
                                                solved from  h (r^n - 1) / (r - 1) = L.
    {"kind": "geometric", "ratio": r}           the ratio is given, the first cell follows.
    {"kind": "geometric", "h1": a, "h2": b}     both ends: first cell a, last cell b, cells grow with ONE ratio r
                                                from both ends until they meet: size_k = min(a r^k, b r^(n-1-k)).
    {"kind": "bigeometric", "h1": a, "r1": .., "h2": b, "r2": ..}
                                                ICEM's BiGeometric: first cell a growing by r1, last cell b growing
                                                by r2, and equal cells of size c in the middle:
                                                size_k = min(a r1^k, b r2^(n-1-k), c), c solved so the sizes add up
                                                to L. If even c = infinity is too short, both ratios are raised.
    {"kind": "tanh", "h1": a}                   hyperbolic tangent, first cell exactly a (one-sided).
    {"kind": "tanh", "h1": a, "h2": b}          Vinokur's (1983) two-sided stretching, first cell a and last cell b
                                                (his formula meets them to O(1/n^2); a few corrections make them
                                                exact).
    {"kind": "table", "t": [0, ..., 1]}         given fractions (templates); another n re-samples the table.

Geometric laws give a constant growth ratio (what a boundary layer or a wall-normal direction wants); tanh laws change
the ratio smoothly, which keeps the largest ratio smaller for the same end spacings.
"""

import math

import numpy as np
from scipy.optimize import brentq

KINDS = ("uniform", "geometric", "bigeometric", "tanh", "table")
_KEYS = {"uniform": set(), "geometric": {"h1", "h2", "ratio"}, "bigeometric": {"h1", "h2", "r1", "r2"},
         "tanh": {"h1", "h2"}, "table": {"t"}}


def check_law(law):
    """ValueError in plain words if the dict is not a law."""
    kind = law.get("kind")
    if kind not in KINDS:
        raise ValueError(f"unknown spacing law '{kind}'; use one of {', '.join(KINDS)}")
    unknown = set(law) - _KEYS[kind] - {"kind"}
    if unknown:
        raise ValueError(f"spacing law '{kind}': unknown setting(s) {', '.join(sorted(unknown))}")
    for key in ("h1", "h2", "r1", "r2", "ratio"):
        if key in law and not float(law[key]) > 0.0:
            raise ValueError(f"spacing law '{kind}': {key} must be positive")
    if kind == "geometric" and not ({"h1", "ratio"} & set(law)):
        raise ValueError("a geometric law needs the first cell height h1 or the ratio")
    if kind == "geometric" and "ratio" in law and ("h1" in law or "h2" in law):
        raise ValueError("a geometric law takes either the ratio or the end heights, not both")
    if kind == "bigeometric" and set(law) - {"kind"} != _KEYS[kind]:
        raise ValueError("a bi-geometric law needs h1, r1, h2 and r2")
    if kind == "tanh" and "h1" not in law:
        raise ValueError("a tanh law needs the first cell height h1")
    if kind == "table":
        t = np.asarray(law.get("t", []), dtype=float)
        if len(t) < 2 or abs(t[0]) > 1e-12 or abs(t[-1] - 1.0) > 1e-12 or np.any(np.diff(t) <= 0.0):
            raise ValueError("a table law needs increasing fractions from 0 to 1")


def split_law(law):
    """(law for the half at the start, law for the half at the end, measured from that end) of a split edge:
    each half keeps the cell height at its old end; None = uniform."""
    kind = law.get("kind")
    if kind in ("uniform", "table") or "h1" not in law:
        return None, None
    first = {"kind": "tanh" if kind == "tanh" else "geometric", "h1": law["h1"]}
    last = {"kind": first["kind"], "h1": law["h2"]} if "h2" in law else None
    return first, last


def _sum_geometric(h, log_r, n):
    """h (r^n - 1) / (r - 1), safe near r = 1."""
    return h * (n if abs(log_r) < 1e-12 else math.expm1(n * log_r) / math.expm1(log_r))


def _finish(sizes):
    t = np.r_[0.0, np.cumsum(sizes)]
    t /= t[-1]
    t[-1] = 1.0
    return t


def _too_thick(h, n, length, what="first"):
    return ValueError(f"The {what} cell ({h:g} m) is too thick for this edge: {n} cells of that height are "
                      f"{n * h:g} m, the edge is only {length:g} m long. Lower the height or use fewer cells.")


SMALLEST_CELL = 1e-10      # the smallest cell a law may give, as a share of the edge (below it: round-off) [-]


def fractions(law, n, length) -> np.ndarray:
    """Node positions (n + 1,) as fractions of the edge length, from the law's start end (see the module docstring).

    Every result has strictly increasing nodes with no cell below SMALLEST_CELL of the edge; a law that cannot give
    that (cells that would shrink to round-off or below zero) is refused in plain words, never handed to the mesher."""
    try:
        t = _fractions(law, n, length)
    except (ValueError, RuntimeError) as error:
        if "cell" in str(error) or "law" in str(error) or "edge" in str(error):
            raise                                    # already in plain words
        # the root finder found no solution: the end cells and the cell number cannot fill this edge
        raise ValueError(f"This spacing law cannot fill the edge ({length:g} m) with {int(n)} cells and these end "
                         f"cells: they are too small to add up to the edge, or too large to fit in it. Change the "
                         f"number of cells or the end cells.") from None
    cells = np.diff(t)
    if len(cells) and not cells.min() > SMALLEST_CELL:
        raise ValueError(f"This spacing law makes some of the {len(cells)} cells vanishingly small (smaller than "
                         f"{SMALLEST_CELL:g} of the edge): the end cell asked is too large for this many cells. Use "
                         f"fewer cells or a smaller end cell.")
    return t


def _fractions(law, n, length) -> np.ndarray:
    n = int(n)
    if n < 1:
        raise ValueError("an edge needs at least one cell")
    if law is None or law.get("kind", "uniform") == "uniform" or n == 1 or not length > 0.0:
        return np.linspace(0.0, 1.0, n + 1)
    check_law(law)
    kind = law["kind"]
    k = np.arange(n)
    if kind == "table":
        t = np.asarray(law["t"], dtype=float)
        if len(t) == n + 1:
            return t.copy()
        return np.interp(np.linspace(0.0, 1.0, n + 1), np.linspace(0.0, 1.0, len(t)), t)
    if kind == "geometric":
        if "ratio" in law:
            return _finish(float(law["ratio"]) ** k)
        h1 = float(law["h1"])
        if "h2" not in law:
            if h1 >= length:
                raise _too_thick(h1, 1, length)
            log_r = brentq(lambda x: _sum_geometric(h1, x, n) - length, -600.0 / n, 600.0 / n, xtol=1e-15, rtol=1e-15)
            return _exact_ends(_finish(h1 * np.exp(log_r * k)), h1 / length, None)
        h2 = float(law["h2"])
        total = lambda x: float(np.minimum(h1 * np.exp(x * k), h2 * np.exp(x * (n - 1 - k))).sum())   # noqa: E731
        if total(0.0) > length * (1.0 + 1e-12):
            raise _too_thick(min(h1, h2), n, length, "smaller end")
        log_r = brentq(lambda x: total(x) - length, 0.0, 600.0 / n, xtol=1e-15, rtol=1e-15)
        sizes = np.minimum(h1 * np.exp(log_r * k), h2 * np.exp(log_r * (n - 1 - k)))
        return _exact_ends(_finish(sizes), h1 / length, h2 / length)
    if kind == "bigeometric":
        h1, h2 = float(law["h1"]), float(law["h2"])
        l1, l2 = math.log(float(law["r1"])), math.log(float(law["r2"]))
        ends = lambda f: np.minimum(h1 * np.exp(f * l1 * k), h2 * np.exp(f * l2 * (n - 1 - k)))    # noqa: E731
        if n * min(h1, h2) > length * (1.0 + 1e-12) and min(l1, l2) >= 0.0:
            raise _too_thick(min(h1, h2), n, length, "smaller end")
        if ends(1.0).sum() >= length:
            cap = brentq(lambda c: np.minimum(ends(1.0), c).sum() - length, 0.0, float(ends(1.0).max()), xtol=1e-300,
                         rtol=1e-15)
            sizes = np.minimum(ends(1.0), cap)
        else:                                                # too short even without a middle: raise both ratios
            if max(l1, l2) <= 0.0:
                raise ValueError("The bi-geometric law cannot fill this edge: use ratios above 1 or more cells.")
            f = brentq(lambda x: ends(x).sum() - length, 1.0, 600.0 / (n * max(l1, l2)) + 1.0, xtol=1e-15, rtol=1e-15)
            sizes = ends(f)
        return _exact_ends(_finish(sizes), h1 / length, h2 / length)
    return _tanh(float(law["h1"]) / length, float(law["h2"]) / length if "h2" in law else None, n)


def _exact_ends(t, first, last):
    """Set the first (and last) cell to exactly the asked fraction (it is already right to round-off).

    When the law could NOT meet an end (two-sided laws whose end cells are too different for the cell number: the
    cells grow from both ends, so the larger end cell can be out of reach), setting it anyway would make the next
    cell negative and fold the mesh; that is refused in plain words instead."""
    if len(t) > 2:
        for asked, got, which in ((first, t[1], "first"), (last, None if last is None else 1.0 - t[-2], "last")):
            if asked is not None and abs(got - asked) > 1e-6 * asked:
                raise ValueError(
                    f"This spacing law cannot make the {which} cell the size asked with {len(t) - 1} cells: the two end "
                    f"cells are too different (the cells grow from both ends towards the middle, so the larger end "
                    f"cell is out of reach). Give only the smaller end cell (one-sided law from that end), or use "
                    f"fewer cells.")
        t[1] = first
        if last is not None:
            t[-2] = 1.0 - last
    return t


def _tanh(a, b, n):
    """tanh stretching with first cell a and (if not None) last cell b, both as fractions of the edge."""
    xi = np.arange(n + 1) / n
    if a >= 1.0 or (b is not None and b >= 1.0):
        raise ValueError("The first or last cell is longer than the edge itself: lower the cell height.")
    if b is None:
        if abs(a * n - 1.0) < 1e-12:
            return xi
        if a * n < 1.0:                                       # clustered at the start: t = 1 + tanh(d (xi - 1)) / tanh d
            first = lambda d: 1.0 + math.tanh(d * (1.0 / n - 1.0)) / math.tanh(d) - a      # noqa: E731
            d = brentq(first, 1e-9, 400.0, xtol=1e-15, rtol=1e-15)
            t = 1.0 + np.tanh(d * (xi - 1.0)) / math.tanh(d)
        else:                                                 # first cell larger than uniform: clustered at the end
            first = lambda d: math.tanh(d / n) / math.tanh(d) - a                           # noqa: E731
            d = brentq(first, 1e-9, 400.0, xtol=1e-15, rtol=1e-15)
            t = np.tanh(d * xi) / math.tanh(d)
        t[0], t[-1] = 0.0, 1.0
        return _exact_ends(t, a, None)
    if n == 2 and abs(a + b - 1.0) > 1e-12:
        raise ValueError("With two cells the first and last cell must add up to the edge length.")
    s0, s1 = a * n, b * n                                     # asked slopes dt/dxi at the two ends
    t = xi
    for _ in range(200):                                      # Vinokur, corrected until both end cells are exact
        t = _vinokur(s0, s1, xi)
        got_a, got_b = t[1], 1.0 - t[-2]
        if abs(got_a - a) < 1e-14 * a and abs(got_b - b) < 1e-14 * b:
            break
        s0, s1 = s0 * a / got_a, s1 * b / got_b
    return _exact_ends(t, a, b)


def _vinokur(s0, s1, xi):
    """Vinokur's two-sided stretching function with end slopes s0 (at xi = 0) and s1 (at xi = 1)."""
    big_a, big_b = math.sqrt(s1 / s0), 1.0 / math.sqrt(s0 * s1)
    if abs(big_b - 1.0) < 1e-9:
        u = xi.copy()
    elif big_b > 1.0:                                         # sinh(d) / d = B
        d = brentq(lambda x: math.sinh(x) / x - big_b, 1e-6, 700.0, xtol=1e-15, rtol=1e-15)
        u = 0.5 * (1.0 + np.tanh(d * (xi - 0.5)) / math.tanh(0.5 * d))
    else:                                                     # sin(d) / d = B (cells larger than uniform at the ends)
        d = brentq(lambda x: math.sin(x) / x - big_b, 1e-6, math.pi - 1e-9, xtol=1e-15, rtol=1e-15)
        u = 0.5 * (1.0 + np.tan(d * (xi - 0.5)) / math.tan(0.5 * d))
    t = u / (big_a + (1.0 - big_a) * u)
    t[0], t[-1] = 0.0, 1.0
    return t


def describe(law, n, length) -> dict:
    """What a law gives on an edge: first and last cell [m], largest ratio between neighbouring cells [-]."""
    sizes = np.diff(fractions(law, n, length)) * length
    ratio = np.maximum(sizes[1:] / sizes[:-1], sizes[:-1] / sizes[1:]) if len(sizes) > 1 else np.ones(1)
    return {"first": float(sizes[0]), "last": float(sizes[-1]), "max_ratio": float(ratio.max()),
            "smallest": float(sizes.min()), "largest": float(sizes.max())}
