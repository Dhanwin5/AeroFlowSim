# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Forebody monitors and "Monitors only" convergence for flows with an unsteady wake (known-answer tests)."""

import math
from types import SimpleNamespace

import numpy as np

from aeroflowsim import checks
from aeroflowsim.euler import forces
from aeroflowsim.euler.solver import Numerics, _settled


def _ring_solver(n=64, R=0.5, p_wall=None):
    """A fake solver whose one wall patch is a regular n-gon of radius R (vertices at +-R on the y axis), the
    normals pointing OUT of the fluid (into the body), with the wall pressure p_wall(x, y) on each face."""
    a = np.linspace(0.0, 2.0 * math.pi, n + 1) + 0.5 * math.pi
    pts = np.c_[R * np.cos(a), R * np.sin(a)]
    mid = 0.5 * (pts[1:] + pts[:-1])
    edge = pts[1:] - pts[:-1]
    A = np.hypot(edge[:, 0], edge[:, 1])
    normal = -np.c_[edge[:, 1], -edge[:, 0]] / A[:, None]          # into the body
    p = p_wall(mid) if p_wall is not None else np.ones(n)
    flux = np.zeros((4, n))
    flux[1:3] = (p[:, None] * normal * A[:, None]).T
    geom = SimpleNamespace(dim=2, flux_areas=A, n_interior=0, face_centres=mid)
    return SimpleNamespace(geom=geom, boundary_normals=normal, stage0_boundary_flux=flux, full_circle=1.0,
                           patches=[("wall", None, np.arange(n), None)])


def test_front_drag_of_a_uniform_pressure_is_the_projected_area():
    """Uniform wall pressure p0: the forebody drag is (p0 - p_inf) times the frontal height 2R, exactly."""
    p0, p_inf, q, R = 3.0, 1.0, 2.0, 0.5
    s = _ring_solver(R=R, p_wall=lambda x: np.full(len(x), p0))
    cd = forces.front_drag(s, ["wall"], p_inf, q, (1.0, 0.0), A_ref=2 * R)
    assert abs(cd - (p0 - p_inf) * 2 * R / (q * 2 * R)) < 1e-12
    # a mirrored half body counts twice; the base pressure does not enter at all
    s2 = _ring_solver(R=R, p_wall=lambda x: np.where(x[:, 0] < 0, p0, 50.0))
    assert abs(forces.front_drag(s2, ["wall"], p_inf, q, (1.0, 0.0), 2 * R) - cd) < 1e-12


def _result(series, convergence="Monitors only (unsteady wake)", window=500, tol=1e-4):
    info = {"monitor_window": window, "monitor_tol": tol, "all_monitors": ["Cd", "Cl"], "convergence": convergence,
            "converge_on": ["Cd_front", "Cp_max"]}
    return SimpleNamespace(info=info, series={f"monitor_{k}": np.asarray(v) for k, v in series.items()})


CASE = SimpleNamespace(steady=True)
IT = np.arange(2000)


def test_steady_flow_gives_no_wake_warning():
    flat = {"Cd": np.full(2000, 0.97), "Cl": np.zeros(2000), "Cd_front": np.full(2000, 0.9),
            "Cp_max": np.full(2000, 1.8)}
    assert checks.unsteady_wake(CASE, {}, None, _result(flat)) is None


def test_oscillating_wake_with_steady_forebody_is_reported():
    wake = {"Cd": 0.97 + 0.01 * np.sin(IT / 30.0), "Cl": np.zeros(2000), "Cd_front": np.full(2000, 0.9),
            "Cp_max": np.full(2000, 1.8)}
    out = checks.unsteady_wake(CASE, {}, None, _result(wake))
    assert out.level == "warning" and abs(out.value - 100 * 0.02 / 0.97) < 0.05
    assert "Converged on the forebody" in out.message and "numerical dissipation" in out.message
    # the default convergence mode: the check tells the user what to change
    out = checks.unsteady_wake(CASE, {}, None, _result(wake, convergence="Residual and monitors"))
    assert "Monitors only" in out.message


def test_unsettled_forebody_is_not_called_a_wake():
    moving = {"Cd": 0.97 + 0.01 * np.sin(IT / 30.0), "Cl": np.zeros(2000),
              "Cd_front": 0.9 + 0.01 * np.sin(IT / 30.0), "Cp_max": np.full(2000, 1.8)}
    assert checks.unsteady_wake(CASE, {}, None, _result(moving)) is None


def test_settled_uses_only_the_monitors_named():
    num = Numerics(monitor_window=100, monitor_tolerance=1e-4)
    hist = {"Cd": list(0.97 + 0.01 * np.sin(IT / 30.0)), "Cd_front": [0.9] * 2000}
    assert _settled(hist, ("Cd_front",), {}, num)
    assert not _settled(hist, ("Cd", "Cd_front"), {"Cd": 0.01}, num)
