# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Robust second order on triangles and tetrahedra: the Green-Gauss gradient with node values (vertex-neighbour
stencil) and the per-cell update limit of the implicit solver (docs/roadmap/robust_second_order.md)."""

import math

import numpy as np
import pytest

from aeroflowsim import compute
from aeroflowsim.euler.boundary import BoundaryCondition
from aeroflowsim.euler.geometry import FVGeometry
from aeroflowsim.euler.gradients import GREEN_GAUSS_NODES, Gradients
from aeroflowsim.euler.solver import LUSGS, SSP_RK3, EulerSolver, Numerics
from aeroflowsim.euler.state import primitive_to_conserved, state_from_mach, uniform_state
from aeroflowsim.gases import gas_model
from aeroflowsim.simple_meshes import BOX_KINDS, box_mesh_3d, rectangle_mesh

AIR = gas_model("air")
MESHES = {
    "triangles": lambda: rectangle_mesh(10, 8, triangles=True, distort=0.3),
    "quads": lambda: rectangle_mesh(10, 8, distort=0.3),
    "mixed": lambda: rectangle_mesh(10, 8, mixed=True, distort=0.3),
    "axisymmetric triangles": lambda: rectangle_mesh(10, 8, y0=0.0, axisymmetric=True, triangles=True, distort=0.3,
                                                     kinds={"bottom": "axis"}),
    **{f"3D {k}": (lambda k=k: box_mesh_3d(4, k, warp=0.03)) for k in BOX_KINDS},
}


@pytest.fixture
def backend():
    old, old_threads = compute.backend(), compute._settings["threads"]
    yield
    compute.set_backend(old)
    compute.set_threads(old_threads)


def _bcs(mesh):
    fs = {"mach": 1.6, "p": 9e4, "T": 280.0, "flow_angle": 10.0}
    return {p.name: BoundaryCondition("axis" if p.type == "axis" else "far_field", fs) for p in mesh.patches}


def _wavy(mesh):
    c = mesh.cell_centres
    x, y, z = c[:, 0], c[:, 1], c[:, 2]
    rows = [1.2 + 0.3 * np.sin(3 * x) * np.cos(2 * y), 400 + 80 * np.cos(2 * x + y), 60 * np.sin(4 * y) - 30 * x]
    if mesh.dim == 3:
        rows.append(40 * np.cos(3 * z) + 20 * y)
    rows.append(1e5 * (1.0 + 0.3 * np.cos(3 * x - y + z)) * np.where(x > 0.5, 3.0, 1.0))
    return np.array(rows)


def _solver(mesh, which, **numerics):
    compute.set_backend(which)
    nv = mesh.dim + 2
    s = EulerSolver(mesh, AIR, _bcs(mesh), Numerics(gradient=GREEN_GAUSS_NODES, **numerics), L_ref=1.0,
                    scales=(1.0,) + (500.0,) * (nv - 2) + (1e5,))
    assert s.backend == which
    return s


@pytest.mark.parametrize("name", ["triangles", "3D tetrahedra", "3D hex-prism", "3D pyramids"])
def test_node_gradient_is_exact_for_linear_fields_on_simplices(name):
    mesh = MESHES[name]()
    g = FVGeometry(mesh)
    grad = Gradients(g, GREEN_GAUSS_NODES)
    a = np.array([2.0, -3.0, 1.0])[:mesh.dim]
    f = lambda x: x[:, :mesh.dim] @ a
    out = grad.gradient(f(mesh.cell_centres)[None], f(mesh.face_centres[g.boundary_faces])[None])[0]
    tol = 1e-10
    assert np.abs(out - a[:, None]).max() < tol


@pytest.mark.parametrize("name", list(MESHES))
def test_node_gradient_numba_equals_numpy(name, backend):
    pytest.importorskip("numba")
    mesh = MESHES[name]()
    W = _wavy(mesh)
    out = {}
    for which in (compute.NUMPY, compute.NUMBA):
        s = _solver(mesh, which)
        R, _ = s.residual(primitive_to_conserved(W, AIR), True, W.copy())
        out[which] = R
    scale = np.abs(out[compute.NUMPY]).max(axis=1, keepdims=True)
    assert (np.abs(out[compute.NUMBA] - out[compute.NUMPY]) / scale).max() < 1e-12


@pytest.mark.parametrize("name", ["triangles", "3D tetrahedra", "3D hex-prism"])
@pytest.mark.parametrize("scheme", [SSP_RK3, LUSGS])
def test_free_stream_and_gas_at_rest_with_the_node_gradient(name, scheme, backend):
    mesh = MESHES[name]()
    s = _solver(mesh, compute.NUMPY, time_scheme=scheme, max_iterations=12,
                residual_drop=50, update_limit=0.2)
    a = math.radians(10.0)
    direction = (math.cos(a), math.sin(a)) + ((0.0,) if mesh.dim == 3 else ())
    rho, vel = state_from_mach(AIR, 1.6, 9e4, 280.0, direction)
    W0 = uniform_state(mesh.n_cells, rho, vel, 9e4)
    W = s.solve(W0.copy()).W
    scale = np.abs(W0).max(axis=1, keepdims=True)
    scale[1:-1] = np.abs(W0[1:-1]).max()                         # velocity components: the speed
    assert (np.abs(W - W0) / scale).max() < 1e-13
    walls = {p.name: BoundaryCondition("axis" if p.type == "axis" else "slip_wall") for p in mesh.patches}
    s = EulerSolver(mesh, AIR, walls, Numerics(gradient=GREEN_GAUSS_NODES, time_scheme=scheme, max_iterations=12,
                                              residual_drop=50))
    rest = uniform_state(mesh.n_cells, 1.2, (0.0,) * mesh.dim, 1e5)
    W = s.solve(rest.copy()).W
    assert np.abs(W[1:-1]).max() < 1e-10 and np.abs(W[-1] / 1e5 - 1.0).max() < 1e-12


def test_node_gradient_runs_do_not_depend_on_the_thread_count(backend):
    kernels = pytest.importorskip("aeroflowsim.euler.kernels")
    if kernels.numba is None:
        pytest.skip("no Numba")
    mesh = box_mesh_3d(5, "tetrahedra", warp=0.03)
    runs = []
    for n in sorted({1, 2, min(4, kernels.numba.config.NUMBA_NUM_THREADS)}):
        compute.set_threads(n)
        s = _solver(mesh, compute.NUMBA, time_scheme=LUSGS, max_iterations=30, residual_drop=50, cfl=0.5)
        runs.append(s.solve(_wavy(mesh)))
    for r in runs[1:]:
        assert np.array_equal(r.W, runs[0].W) and np.array_equal(r.residuals, runs[0].residuals)


def test_mms_order_with_the_node_gradient():
    from aeroflowsim import mms
    tets = [mms.run_level_3d("tetrahedra", n, residual_drop=8.0, gradient=GREEN_GAUSS_NODES) for n in (6, 12)]
    assert min(mms.observed_orders(tets)[0]) > 1.6           # least squares on the same boxes: 1.65


# ---- the update limit -----------------------------------------------------------------------------------------

def test_update_limit_changes_nothing_where_no_cell_exceeds_it(backend):
    mesh = MESHES["triangles"]()
    W = _wavy(mesh) * np.array([[1.0], [1.0], [1.0], [1.0 / 3.0]])        # mild: no 20 % changes per iteration
    runs = []
    for limit in (0.0, 0.9):
        s = _solver(mesh, compute.NUMPY, time_scheme=LUSGS, max_iterations=15, residual_drop=50, update_limit=limit,
                    cfl=0.5)
        runs.append(s.solve(W.copy()))
    assert runs[1].limited_updates == 0 and np.array_equal(runs[0].W, runs[1].W)


def test_update_limit_bounds_every_relative_change_and_is_counted(backend):
    mesh = MESHES["triangles"]()
    s = _solver(mesh, compute.NUMPY, time_scheme=LUSGS, update_limit=0.05)
    W = _wavy(mesh)
    U = primitive_to_conserved(W, AIR)
    R, _ = s.residual(U, True, W)
    dU = s._lusgs(U, W, R, s.time_steps(W, 50.0))
    limited = s._limit_update(U, dU, 0.05)
    W_new = s._primitive(U + limited)
    assert s.last_limited > 0
    assert np.all(np.abs(W_new[-1] - W[-1]) / W[-1] <= 0.05 + 1e-9)
    assert np.all(np.abs(limited[0]) / U[0] <= 0.05 + 1e-9)


def test_new_input_at_its_old_value_keeps_old_project_fingerprints(tmp_path):
    from aeroflowsim.project import Project
    project = Project.create("cases/nozzle_axi", tmp_path / "old.afsproj")      # default 0 (external_2d: 0.2)
    before = project.fingerprint("run")
    assert project.values["update_limit"] == 0.0
    del project.values["update_limit"]                  # an old project's file has no such value ...
    project.save()
    again = Project.open(tmp_path / "old.afsproj")      # ... and gets the default 0 when opened
    assert again.values["update_limit"] == 0.0 and again.fingerprint("run") == before
    again.values["update_limit"] = 0.2                  # switching it on makes the result out of date
    assert again.fingerprint("run") != before


# ---- defaults, suggestion, run log (Part 4) -----------------------------------------------------------------------

def test_simplex_meshes_get_the_gradient_and_update_limit_suggestion():
    from aeroflowsim.discovery import load_case
    from aeroflowsim.parameters import defaults
    from aeroflowsim.smart_rules import numerics_suggestions
    case = load_case("cases/external_2d")
    p = {**defaults(case.parameters()), "auto_update_limit": False}   # the switch off: the suggestion shows the pair
    tips = numerics_suggestions(case, p, rectangle_mesh(6, 4, triangles=True))
    tip = next(t for t in tips if t.title == "Triangle / tetrahedron mesh")
    assert tip.inputs == {"gradient": GREEN_GAUSS_NODES, "update_limit": 0.2}
    applied = {**p, **tip.inputs}
    assert not any(t.title == "Triangle / tetrahedron mesh" for t in numerics_suggestions(case, applied,
                                                                                         rectangle_mesh(6, 4, triangles=True)))
    assert not any(t.title == "Triangle / tetrahedron mesh" for t in numerics_suggestions(case, p, rectangle_mesh(6, 4)))


def test_run_log_note_names_the_active_numerics():
    from aeroflowsim.euler.setup import numerics_note
    from aeroflowsim.discovery import load_case
    from aeroflowsim.parameters import defaults
    p3 = defaults(load_case("cases/external_3d").parameters())
    note = numerics_note(p3)
    assert "Green-Gauss (node values)" in note and "update limit 0.2" in note
    p2 = defaults(load_case("cases/nozzle_axi").parameters())
    assert "least squares" in numerics_note(p2) and "no update limit" in numerics_note(p2)
    pe = defaults(load_case("cases/external_2d").parameters())     # 5 Dec 2026: the base-wake divergence
    note = numerics_note(pe)
    assert "gradients Green-Gauss (node values) (automatic on a triangle mesh)" in note
    assert "update limit 0.2 (automatic on a triangle mesh)" in note
    quads = numerics_note(pe, rectangle_mesh(6, 4))                              # a quad mesh: as chosen
    assert "least squares" in quads and "no update limit" in quads


def test_switching_the_options_on_in_an_old_2d_project_and_running_from_the_command_line(tmp_path, capsys):
    """Walk-through: an old 2D project switched to the new options runs, the log says so, continuing keeps them."""
    from aeroflowsim.cli import main
    from aeroflowsim.project import Project
    project = Project.create("cases/external_2d", tmp_path / "w.afsproj",
                             values={"shape": "Wedge", "mach": 2.0, "surface_size": 0.08, "farfield_size": 0.3,
                                     "max_iter": 40})
    project.values.update({"gradient": GREEN_GAUSS_NODES, "update_limit": 0.2})
    project.save()
    assert main(["run", str(project.folder)]) in (0, 2)          # 2: validity warnings (40 iterations only)
    out = capsys.readouterr().out
    assert "Green-Gauss (node values)" in out and "update limit 0.2" in out
    again = Project.open(project.folder)
    assert again.status("results") == "ok"
    result = again.load_results()["result"]
    assert result.iterations == 40 and "limited_updates" in result.info
    again.values["max_iter"] = 60                     # continue: Run carries on with the same options
    again.save()
    assert main(["run", str(project.folder)]) in (0, 2)          # 2: validity warnings (40 iterations only)
    assert Project.open(project.folder).load_results()["result"].iterations == 60


# ---- monotone limiter freeze (theory manual 13c, 19 Nov 2026) ----------------------------------------

def test_frozen_limiter_keeps_the_sphere_wake_physical():
    """A plainly frozen limiter let the wake of the Mach 3 sphere drift to T = 0.5 K with 19 positivity fallbacks per
    iteration and no convergence (2D axisymmetric Fine grid, 3D numerics). With the monotone freeze (psi may only
    fall, never above the live limiter; the HLLE weight may only rise) it converges with no fallback at all."""
    import aeroflowsim
    from aeroflowsim.euler.solver import EulerSolver
    counts = []
    original = EulerSolver._residual_numba

    def wrapped(solver, U, second_order, W):
        out = original(solver, U, second_order, W)
        counts.append(int(np.count_nonzero(solver.kernels.bad)))
        return out

    EulerSolver._residual_numba = wrapped
    try:
        out = aeroflowsim.run_case("cases/external_2d", {
            "shape": "Sphere", "sphere.diameter": 0.1, "mesh_type": "Structured C/O-grid", "grid_preset": "Fine",
            "mach": 3.0, "max_iter": 6000, "gradient": "Green-Gauss (node values)", "venkat_k": 1.0,
            "update_limit": 0.2, "first_order_iterations": 100, "freeze_limiter": 4.0})
    finally:
        EulerSolver._residual_numba = original
    r = out.result
    assert r.converged and r.info["limiter_frozen_at"] is not None     # the freeze did happen
    assert sum(counts) == 0                                             # no face ever fell back to first order
    T = r.fields["p"].values / (r.fields["rho"].values * 287.05)
    assert T.min() > 100.0                                              # the wake stays physical [K]


# ---- the base-wake divergence (5 Dec 2026, docs/roadmap/ai_chat_part2.md Part 0) ------------------------------------

@pytest.mark.parametrize("template", ["external_2d", "geometry_2d", "imported_mesh"])
def test_unstructured_2d_templates_switch_the_triangle_update_limit_on(template):
    from aeroflowsim.discovery import load_case
    from aeroflowsim.parameters import defaults
    p = defaults(load_case(f"cases/{template}").parameters())
    assert p["auto_update_limit"] is True and p["update_limit"] == 0.0
    assert defaults(load_case("cases/nozzle_axi").parameters())["auto_update_limit"] is False


def test_the_update_limit_rule_triangles_on_structured_off_typed_wins():
    from aeroflowsim.discovery import load_case
    from aeroflowsim.euler.setup import effective_update_limit, numerics
    from aeroflowsim.parameters import defaults
    p = defaults(load_case("cases/external_2d").parameters())
    triangles, quads = rectangle_mesh(6, 4, triangles=True), rectangle_mesh(6, 4)
    assert effective_update_limit(p, triangles) == (0.2, "automatic on a triangle mesh")
    assert effective_update_limit(p, quads)[0] == 0.0                              # quad-dominant / structured: 0
    assert effective_update_limit({**p, "mesh_type": "Structured C/O-grid"})[0] == 0.0          # before meshing
    assert effective_update_limit({**p, "cell_type": "Quad-dominant (recombined)"})[0] == 0.0
    assert effective_update_limit({**p, "update_limit": 0.1}, quads) == (0.1, "typed")        # the user's value
    assert effective_update_limit({**p, "update_limit": 0.1}, triangles) == (0.1, "typed")
    assert effective_update_limit({**p, "auto_update_limit": False}, triangles)[0] == 0.0     # unticked: off
    assert numerics(p, mesh=triangles).update_limit == 0.2 and numerics(p, mesh=quads).update_limit == 0.0
    from aeroflowsim.euler.setup import effective_gradient
    assert effective_gradient(p, triangles) == (GREEN_GAUSS_NODES, "automatic on a triangle mesh")
    assert effective_gradient(p, quads)[0] == "least squares"                    # structured / quads: as chosen
    assert effective_gradient({**p, "mesh_type": "Structured C/O-grid"})[0] == "least squares"
    assert effective_gradient({**p, "gradient": "Green-Gauss"}, triangles)[0] == "Green-Gauss"   # the user's choice
    assert effective_gradient({**p, "auto_update_limit": False}, triangles)[0] == "least squares"  # unticked
    assert numerics(p, mesh=triangles).gradient == GREEN_GAUSS_NODES and numerics(p, mesh=quads).gradient == "least squares"


def test_triangle_rule_is_offered_before_the_mesh_exists_and_the_update_limit_after_a_divergence():
    from types import SimpleNamespace
    from aeroflowsim.discovery import load_case
    from aeroflowsim.parameters import defaults
    from aeroflowsim.smart_rules import diagnose, numerics_suggestions
    case = load_case("cases/external_2d")
    p = {**defaults(case.parameters()), "auto_update_limit": False}
    assert any(t.title == "Triangle / tetrahedron mesh" for t in numerics_suggestions(case, p))       # no mesh yet
    assert not any(t.title == "Triangle / tetrahedron mesh"                                          # the switch on:
                   for t in numerics_suggestions(case, defaults(case.parameters())))                 # nothing to suggest
    p = defaults(case.parameters())
    quads = {**p, "cell_type": "Quad-dominant (recombined)"}
    assert not any(t.title == "Triangle / tetrahedron mesh" for t in numerics_suggestions(case, quads))
    diverged = SimpleNamespace(info={"status": "diverged", "cfl_final": 1.6, "diverged_at": [1.1, 0.06]})
    off = {**p, "update_limit": 0.0, "auto_update_limit": False}
    first = diagnose(case, off, diverged)[0]
    assert first.title == "Update limit" and first.inputs == {"update_limit": 0.2}
    quads = {**p, "cell_type": "Quad-dominant (recombined)"}                        # any mesh: offered first
    assert diagnose(case, quads, diverged)[0].title == "Update limit"
    assert not any(s.title == "Update limit" for s in diagnose(case, p, diverged))     # automatic 0.2: not offered
    assert not any(s.title == "Update limit" for s in diagnose(case, {**off, "update_limit": 0.2}, diverged))
    explicit = {**off, "time_scheme": "SSP-RK3"}
    assert diagnose(case, explicit, diverged)[0].title == "Lower CFL"                 # it acts on implicit updates only



def test_after_a_divergence_with_the_limit_on_triangles_node_gradients_come_first():
    from types import SimpleNamespace
    from aeroflowsim.discovery import load_case
    from aeroflowsim.parameters import defaults
    from aeroflowsim.smart_rules import diagnose
    case = load_case("cases/external_2d")
    p = {**defaults(case.parameters()), "auto_update_limit": False, "update_limit": 0.2}   # limit typed, LS gradient
    diverged = SimpleNamespace(info={"status": "diverged", "cfl_final": 0.8, "diverged_at": [1.1, 0.003]})
    first = diagnose(case, p, diverged)[0]
    assert first.title == "Node-value gradients" and first.inputs == {"gradient": GREEN_GAUSS_NODES}
    quads = {**p, "cell_type": "Quad-dominant (recombined)"}
    assert not any(s.title == "Node-value gradients" for s in diagnose(case, quads, diverged))
