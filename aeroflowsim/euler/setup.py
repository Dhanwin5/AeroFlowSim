# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""From a template's inputs to a finished Euler run: shared inputs, boundary conditions, monitors, Result.

Templates with  euler_solver = true  in their schema.toml get the inputs of solver_parameters() (the
Numerics group and the boundary-condition table) added automatically, so the numerics look the same in
every template and are written only here. A template's case.py then only says what is special about it:

    nozzle_problem(...)    internal flow (nozzle, duct): mass flows, thrust two ways, Isp, Cf, Cd
    external_problem(...)  a body in a free stream: Cl, Cd, Cm in body and wind axes, Cp along the wall

and calls solve(problem, params, mesh, progress, restart). The boundary condition of each patch is the
case's default for its kind (inlet, outlet, wall, ...) unless the user changed it in the Setup table.
"""

import contextvars
import math
import os
from dataclasses import dataclass, field

import numpy as np

from aeroflowsim import gasdynamics as gd
from aeroflowsim.euler import forces
from aeroflowsim.euler.boundary import BC_TYPES, DEFAULT_FOR_KIND, BoundaryCondition, boundary_problems
from aeroflowsim.euler.gradients import METHODS as GRADIENT_METHODS
from aeroflowsim.euler.initial import QUASI_1D, RESTART, UNIFORM, quasi1d_state, quasi1d_state_3d, restart_state
from aeroflowsim.euler.limiters import LIMITERS
from aeroflowsim.euler.solver import CONVERGED, DIVERGED, LUSGS, TIME_SCHEMES, Continuation, EulerSolver, Numerics
from aeroflowsim.euler.viscous import (EULER, FLOW_MODELS, LAMINAR, TURBULENT_MODELS, WALL_NOTE, ViscousSettings,
                                       is_viscous)
from aeroflowsim.euler.state import (entropy, mach_number, primitive_to_conserved, state_from_mach, temperature,
                                     total_pressure, total_temperature, uniform_state)
from aeroflowsim.geometry import WallProfile
from aeroflowsim.parameters import Parameter, clean_value
from aeroflowsim.results import Field, Result

SECOND_ORDER, FIRST_ORDER = "Second order (MUSCL)", "First order"
# Every monitor a template may report: name -> (label, SI unit). The GUI uses this table for its live plots.
MONITOR_LABELS = {
    "thrust": ("Thrust (vacuum), exit plane", "N"), "thrust_wall": ("Thrust (vacuum), wall + inlet", "N"),
    "mdot_in": ("Mass flow in", "kg/s"), "mdot_out": ("Mass flow out", "kg/s"),
    "Cd": ("Drag coefficient Cd", "-"), "Cl": ("Lift coefficient Cl", "-"), "Cm": ("Moment coefficient Cm", "-"),
    "Cy": ("Side-force coefficient Cy", "-"),
    "Cd_front": ("Forebody pressure-drag coefficient", "-"), "Cp_max": ("Largest wall pressure coefficient", "-"),
}
RESIDUAL_AND_MONITORS, MONITORS_ONLY = "Residual and monitors", "Monitors only (unsteady wake)"
CONVERGENCE_MODES = (RESIDUAL_AND_MONITORS, MONITORS_ONLY)
EQUATIONS = ("mass", "x-momentum", "y-momentum", "energy")
EQUATIONS_3D = ("mass", "x-momentum", "y-momentum", "z-momentum", "energy")


def equations(n_vars) -> tuple:
    """Names of the conserved equations of a state with n_vars rows (4 in 2D, 5 in 3D)."""
    return EQUATIONS_3D if n_vars == 5 else EQUATIONS[:n_vars]
G0 = forces.G0


def _number(key, label, unit, default, lo, hi, help, kind="float"):
    return Parameter(key, label, unit, default, lo, hi, help, type=kind, group="Numerics", step="setup")


def _choice(key, label, options, default, help):
    return Parameter(key, label, "", default, help=help, type="choice", options=tuple(options), group="Numerics",
                     step="setup")


# The Numerics default. AEROFLOWSIM_TIME_SCHEME overrides it (developer knob: run the validation with another scheme).
VENKAT_K_DEFAULT = float(os.environ.get("AEROFLOWSIM_VENKAT_K", 5.0))   # developer knob for the K study
DEFAULT_TIME_SCHEME = os.environ.get("AEROFLOWSIM_TIME_SCHEME", LUSGS)   # LU-SGS since the speed stage (LU-SGS) (validated)


def solver_parameters(overrides=None) -> list:
    """The inputs every Euler template gets (Numerics group + boundary-condition table).

    overrides: {key: default} from the template's [case] solver_defaults.
    """
    inputs = [
        Parameter("flow_model", "Flow model", "", EULER, help="Euler: inviscid flow (no viscosity, slip walls). "
                  "Laminar: Navier-Stokes with the gas's viscosity and conductivity (no-slip walls). "
                  "Spalart-Allmaras (SA-noft2) and k-omega SST (Menter 2003): Reynolds-averaged turbulent flow "
                  "(validated in 2D; on 3D meshes not yet: a turbulent 3D run is refused in this version). "
                  + WALL_NOTE, type="choice", options=FLOW_MODELS, group="Flow model", step="setup"),
        Parameter("turb_freestream", "Free-stream turbulence", "", "TMR recommended", help="TMR recommended: the "
                  "free-stream values of the NASA Turbulence Modeling Resource (SA: nu_tilde = 3 nu; SST: "
                  "k = 9e-9 a^2, omega = 1e-6 rho a^2 / mu). Or set the turbulence intensity and the eddy-viscosity "
                  "ratio yourself (inlets and far field).", type="choice",
                  options=("TMR recommended", "Intensity and viscosity ratio"), group="Flow model", step="setup"),
        Parameter("turb_intensity", "Turbulence intensity", "%", 0.1, 0.0, 50.0, "Free-stream turbulence intensity "
                  "Tu = sqrt(2k/3) / |u| (k-omega SST; SA uses only the viscosity ratio).", type="float",
                  group="Flow model", step="setup", show_if=("turb_freestream", "Intensity and viscosity ratio")),
        Parameter("turb_viscosity_ratio", "Eddy-viscosity ratio mu_t / mu", "-", 1.0, 1e-6, 1e5, "Free-stream "
                  "ratio of turbulent to molecular viscosity.", type="float", group="Flow model", step="setup",
                  show_if=("turb_freestream", "Intensity and viscosity ratio")),
        Parameter("boundaries", "Boundary conditions", "", {}, help="The condition on every named boundary of the "
                  "mesh. Each boundary starts from the default for its kind (inlet, outlet, wall, ...); "
                  "change the type or its values in the table.", type="boundaries", group="Boundary conditions",
                  step="setup"),
        _number("cfl", "CFL number", "-", 0.8, 0.01, 5.0, "Courant number: the time step as a fraction of the "
                "largest stable one. Lower it (0.3) if a run diverges; the solver halves it by itself at most "
                "4 times."),
        _choice("order", "Order of accuracy", (SECOND_ORDER, FIRST_ORDER), SECOND_ORDER,
                "Second order (MUSCL reconstruction with a limiter) for results; first order is very robust "
                "but smears shocks and expansions."),
        _number("first_order_iterations", "First-order iterations at the start", "-", 0, 0, 1_000_000,
                "Run this many first-order iterations before switching to second order (a robust start for "
                "strong shocks).", "int"),
        _choice("limiter", "Limiter", LIMITERS, LIMITERS[0], "Venkatakrishnan: smooth, converges well (default). "
                "Barth-Jespersen: strict, may stall the residual. None: no limiting (smooth flows only; "
                "oscillates at shocks)."),
        _number("venkat_k", "Venkatakrishnan K", "-", VENKAT_K_DEFAULT, 0.0, 100.0, "Larger K = less limiting in smooth "
                "regions. K = 5 (default) keeps shocks tightest; K = 20 gives full second order on smooth flows "
                "(MMS: order 2.0 on quads and triangles, 0.7-1.6 with K = 5 under refinement) with a slightly larger "
                "overshoot at shocks (+1 % of the jump on the Mach 2 wedge). Smooth "
                "regions (0 = as strict as Barth-Jespersen).", ),
        _number("freeze_limiter", "Freeze the limiter after a drop of", "orders", 4.0, 0.0, 15.0,
                "Keep the limiter fixed once the residual has dropped this many orders of magnitude, so it "
                "cannot stall the convergence. 0 = never freeze."),
        _choice("gradient", "Gradients", GRADIENT_METHODS, GRADIENT_METHODS[0], "Weighted least squares (exact "
                "for linear fields on any cell) or Green-Gauss."),
        _choice("time_scheme", "Time stepping", TIME_SCHEMES, DEFAULT_TIME_SCHEME, "Implicit LU-SGS: large time "
                "steps (the CFL number grows from the value above up to 100 while the residual falls), several "
                "times fewer iterations, for steady flows. SSP-RK3: explicit, robust, the reference. Jameson: "
                "explicit four-stage (a larger CFL number than SSP-RK3)."),
        _number("max_iter", "Maximum iterations", "-", 20000, 1, 10_000_000, "The run stops at this iteration "
                "number if it has not converged, counted over the whole run (a continued run carries on numbering: "
                "raise it to go further).", "int"),
        _number("tol", "Residual tolerance", "-", 1e-6, 1e-15, 1.0, "Converged when the normalised residual is "
                "below this (1e-6 = six orders of magnitude) AND the monitors have settled."),
        _number("monitor_tol", "Monitor tolerance", "-", 1e-4, 1e-12, 1.0, "The monitors (thrust, mass flow, "
                "Cd, ...) have settled when they change less than this fraction over the monitor window."),
        _number("monitor_window", "Monitor window", "-", 500, 2, 1_000_000, "Number of iterations over which the "
                "monitors must have settled.", "int"),
        _choice("convergence", "Convergence judged on", CONVERGENCE_MODES, RESIDUAL_AND_MONITORS, "Residual and "
                "monitors (default): the residual has dropped to the tolerance AND the monitors have settled. Monitors "
                "only: for a flow with an unsteady region that a steady run cannot converge (the separated wake of a "
                "blunt body in inviscid flow): converged when the residual has dropped 2 orders and the monitors of "
                "the steady part (external flows: forebody drag and largest wall pressure) have settled; the "
                "validity checks report how much the unsteady part still moves."),
        _number("update_limit", "Implicit update limit", "-", 0.0, 0.0, 1.0, "Implicit LU-SGS: the largest change of "
                "density, energy and pressure of a cell in one iteration, as a fraction of its value (0.2 = 20 %); a cell "
                "whose step would be larger has its whole step scaled down (a positivity guard in strong expansions, "
                "e.g. the near-vacuum wake of a blunt body). 0 = off (as before). The converged solution does not depend "
                "on it. Default 0.2 for 3D; on triangle meshes see the switch below."),
        Parameter("auto_update_limit", "Triangle-mesh settings (node gradients, update limit 0.2)", "", False,
                  help="When the mesh is mostly triangles (or tetrahedra): gradients from node values instead of "
                  "least squares (if Gradients is left at least squares), and the update limit 0.2 (if the update "
                  "limit above is 0). On triangles the least-squares gradient uses only the 3 face neighbours and is "
                  "noisy in the wake of a blunt body, and the near-vacuum wake behind a sharp rear corner can drive a "
                  "cell negative in one implicit step (5 Dec 2026: the nose cone, wedge, cylinder and cone failures "
                  "of the default mesh). Structured and quad-dominant meshes keep least squares and no limit. Untick "
                  "it to use exactly the two settings above.", type="bool", group="Numerics", step="setup"),
        Parameter("carbuncle_fix", "Carbuncle fix (HLLE near strong shocks)", "", True, help="Blend the flux "
                  "towards the more dissipative HLLE only near strong shocks, which prevents the 'carbuncle' "
                  "shock instability.", type="bool", group="Numerics", step="setup"),
    ]
    for key, value in (overrides or {}).items():
        p = next((q for q in inputs if q.name == key), None)
        if p is None:
            raise ValueError(f"solver_defaults: '{key}' is not an Euler solver input.")
        p.default = clean_value(p, value)
    return inputs


AUTO_UPDATE_LIMIT = 0.2            # the automatic update limit on triangle / tetrahedron meshes [-]
TRIANGLE_GRADIENT = "Green-Gauss (node values)"     # the automatic gradient on triangle / tetrahedron meshes


def simplex_share(mesh) -> float:
    """Fraction of the cells that are triangles or tetrahedra (0 for a 1D or unknown mesh)."""
    import numpy as np
    from aeroflowsim.mesh import TETRA, TRIANGLE
    types = getattr(mesh, "cell_types", None)
    return float(np.isin(types, (TRIANGLE, TETRA)).mean()) if types is not None and len(types) else 0.0


def predicted_triangles(params) -> bool:
    """Before meshing: the inputs say the mesh will be triangles (an unstructured Gmsh mesh, cell type Triangles)."""
    return (str(params.get("cell_type", "")).startswith("Triangles")
            and not str(params.get("mesh_type", "")).startswith("Structured"))


def effective_update_limit(params, mesh=None):
    """(limit, why): the typed update limit; else AUTO_UPDATE_LIMIT when "Update limit 0.2 on triangle meshes" is on
    and the mesh is mostly triangles / tetrahedra (without a mesh: when the inputs say it will be); else 0."""
    typed = float(params.get("update_limit", 0.0) or 0.0)
    if typed > 0.0:
        return typed, "typed"
    if params.get("auto_update_limit"):
        triangles = simplex_share(mesh) > 0.5 if mesh is not None else predicted_triangles(params)
        if triangles:
            return AUTO_UPDATE_LIMIT, "automatic on a triangle mesh"
    return 0.0, ""


def effective_gradient(params, mesh=None):
    """(gradient method, why): node values when the triangle-mesh settings are on, Gradients is left at least squares
    and the mesh is mostly triangles / tetrahedra (without a mesh: when the inputs say it will be); else the chosen one."""
    chosen = params.get("gradient", GRADIENT_METHODS[0])
    if params.get("auto_update_limit") and chosen == GRADIENT_METHODS[0]:
        triangles = simplex_share(mesh) > 0.5 if mesh is not None else predicted_triangles(params)
        if triangles:
            return TRIANGLE_GRADIENT, "automatic on a triangle mesh"
    return chosen, ""


def numerics(params, steady=True, mesh=None) -> Numerics:
    """The Numerics of the template inputs (+ the developer knob AEROFLOWSIM_NUMERICS: a JSON object of Numerics fields
    set on top, for solver experiments; never set in normal use). mesh: for the automatic update limit."""
    num = _numerics(params, steady)
    num.update_limit = effective_update_limit(params, mesh)[0]
    num.gradient = effective_gradient(params, mesh)[0]
    extra = os.environ.get("AEROFLOWSIM_NUMERICS")
    if extra:
        import json
        for key, value in json.loads(extra).items():
            setattr(num, key, value)
    return num


def _numerics(params, steady=True) -> Numerics:
    return Numerics(cfl=params["cfl"], order=2 if params["order"] == SECOND_ORDER else 1,
                    gradient=params["gradient"], limiter=params["limiter"], venkat_k=params["venkat_k"],
                    freeze_limiter_orders=params["freeze_limiter"],
                    first_order_iterations=params["first_order_iterations"], time_scheme=params["time_scheme"],
                    local_time_stepping=steady, max_iterations=params["max_iter"],
                    residual_drop=-math.log10(params["tol"]), monitor_tolerance=params["monitor_tol"],
                    monitor_window=params["monitor_window"], carbuncle_fix=params["carbuncle_fix"],
                    update_limit=float(params.get("update_limit", 0.0) or 0.0),
                    monitors_only=params.get("convergence", RESIDUAL_AND_MONITORS) == MONITORS_ONLY)


def viscous_settings(params):
    """ViscousSettings of the template inputs, or None for the Euler flow model (old projects: no value = Euler)."""
    model = params.get("flow_model", EULER) or EULER
    if not is_viscous(model):
        return None
    turbulence = {}
    if params.get("turb_freestream", "TMR recommended") != "TMR recommended":
        turbulence = {"intensity": float(params.get("turb_intensity", 0.1)) / 100.0,
                      "viscosity_ratio": float(params.get("turb_viscosity_ratio", 1.0))}
    return ViscousSettings(model=model, turbulence=turbulence)


def numerics_note(params, mesh=None) -> str:
    """One line for the run log: the numerics that are active (time scheme, gradient, limiter, update limit), or ""
    for templates without the Euler solver inputs."""
    if "time_scheme" not in params or "gradient" not in params:
        return ""
    limit, why = effective_update_limit(params, mesh)
    gradient, gwhy = effective_gradient(params, mesh)
    model = params.get("flow_model", EULER)
    parts = [f"flow model {model}" + (" (fully turbulent, low-Re wall treatment, no wall functions, no transition)"
                                      if model in TURBULENT_MODELS else ""),
             params["time_scheme"], f"gradients {gradient}" + (f" ({gwhy})" if gwhy else ""),
             f"limiter {params['limiter']}"
             + (f" (K = {params['venkat_k']:g})" if params["limiter"] == "Venkatakrishnan" else ""),
             (f"update limit {limit:g}" + (f" ({why})" if why and why != "typed" else "")) if limit > 0
             else "no update limit"]
    return "Numerics: " + ", ".join(parts) + "."


# ---- boundary conditions ------------------------------------------------------------------------------

def conditions(params, mesh, defaults) -> dict:
    """{patch name: BoundaryCondition}: the user's entry from the table, else the default for its kind.

    defaults: {patch kind: BoundaryCondition} of the template (e.g. inlet -> total-pressure inlet with the
    template's p0 and T0); kinds it does not list get DEFAULT_FOR_KIND with that type's default values.
    Raises ValueError (in plain words) if a patch has no valid condition.
    """
    table = params.get("boundaries") or {}
    viscous = is_viscous(params.get("flow_model", EULER))
    out = {}
    for p in mesh.patches:
        if p.name in table:
            out[p.name] = BoundaryCondition.from_dict(table[p.name])
        elif p.type in defaults:
            out[p.name] = defaults[p.type]
        else:
            out[p.name] = BoundaryCondition(DEFAULT_FOR_KIND[p.type])
        if viscous and p.name not in table and p.type == "wall" and out[p.name].type == "slip_wall":
            # viscous flow: a wall the user has not set is a no-slip adiabatic wall (as Fluent and SU2 do)
            out[p.name] = BoundaryCondition("no_slip_wall")
    names = [p.name for p in mesh.patches]
    problems = boundary_problems(out, names)
    problems += [f"There is a boundary condition for '{name}', but the mesh has no such boundary (the mesh has: "
                 f"{', '.join(names)})." for name in table if name not in names]
    if problems:
        raise ValueError("Boundary conditions: " + " ".join(problems))
    return out


def table_rows(params, mesh, defaults) -> list:
    """[(patch name, patch kind, BoundaryCondition, changed by the user)] for the Setup table."""
    table = params.get("boundaries") or {}
    effective = conditions({"boundaries": {}, "flow_model": params.get("flow_model", EULER)}, mesh, defaults)
    rows = []
    for p in mesh.patches:
        bc = BoundaryCondition.from_dict(table[p.name]) if p.name in table else effective[p.name]
        rows.append((p.name, p.type, bc, p.name in table))
    return rows


# ---- problems -----------------------------------------------------------------------------------------

@dataclass
class Problem:
    """What a template hands to solve(): gas, conditions, initial state and how to measure the run."""

    kind: str                       # "nozzle" or "external"
    gas: object
    conditions: dict
    W0: np.ndarray
    L_ref: float                    # [m] (limiter eps, Cm)
    scales: tuple                   # reference size of rho, u, v, (w,) p
    initialisation: str = UNIFORM
    monitor: object = None          # function(solver, W) -> {name: value}
    monitor_labels: dict = field(default_factory=dict)   # name -> (label, unit)
    converge_on: tuple = ()
    converge_on_steady: tuple = ()  # "Monitors only" convergence: the monitors of the steady part (else converge_on)
    monitor_scales: dict = field(default_factory=dict)
    finish: object = None           # function(solver, W, out) -> key_numbers dict
    series: object = None           # function(solver, W) -> {name: array} (e.g. wall Cp)
    continuation: object = None     # Continuation of the previous result this run carries on from, or None
    restart: object = None          # the previous result's fields (turbulent runs carry on from its nu_tilde / k, omega)


def mesh_wall_profile(mesh, wall_names):
    """The wall radius r(x) of an axisymmetric internal flow, from the nodes of its wall patches.

    Only wall faces with the gas below them (outward normal pointing up, n_y > 0) count, so the outer surface
    of a nozzle lip inside a plume region is not taken for the nozzle wall.
    """
    nodes = []
    for p in mesh.patches:
        if p.name in wall_names:
            faces = np.arange(p.start, p.start + p.count)
            faces = faces[mesh.face_normals[faces, 1] > 0.0]
            f = mesh.face_nodes[faces]
            nodes.append(f[f >= 0])
    if not nodes:
        raise ValueError("The mesh has no wall: the nozzle profile (for the quasi-1D start and the throat "
                         "area) cannot be found.")
    xy = mesh.nodes[np.unique(np.concatenate(nodes)), :2]
    x, inverse = np.unique(np.round(xy[:, 0], 12), return_inverse=True)
    r = np.zeros(len(x))
    np.maximum.at(r, inverse, xy[:, 1])
    return WallProfile(x, r)


CONTINUED = "Continued from the previous result"   # Problem.initialisation of a continued run
INTERPOLATED = "Interpolated from the result on the previous mesh"

# Extras of a project run that are not template inputs (set by aeroflowsim.engine.run_case for the duration of one
# run): {"report_definitions": [dicts], "surfaces": [dicts], "init_patches": [dicts], "animation": {"record", "every"},
#        "interpolate": {"centres": (C_old, 2) array, "W": (4, C_old) array} or None}
RUN_EXTRAS = contextvars.ContextVar("aeroflowsim_run_extras", default=None)


def _extras() -> dict:
    return RUN_EXTRAS.get() or {}


def apply_patches(W, mesh, gas, patches):
    """Patch (initialisation) regions on top of a fresh initial state (Fluent's "Patch"), in the given order.

    patches: [{"region": {zone (by name) / box / circle / polygon, as aeroflowsim.post.integrals.region_cells}, "values": {"p": Pa,
    "T": K, "u": m/s, "v": m/s}}]; cells whose centroid is inside get the given values (missing ones keep theirs;
    density follows from p and T with the gas constant). Returns (W, number of cells patched)."""
    from matplotlib.path import Path as MplPath
    W = W.copy()
    c = mesh.cell_centres[:, :2]
    total = 0
    for patch in patches or []:
        region = patch.get("region") or {}
        kind = region.get("type")
        if kind == "zone":                       # a cell zone (multi-zone mesh): its own initial condition
            inside = np.zeros(mesh.n_cells, dtype=bool)
            inside[mesh.zone_cells(region["name"])] = True
        elif kind == "box":
            lo, hi = np.asarray(region["min"], float), np.asarray(region["max"], float)
            inside = np.all((c >= np.minimum(lo, hi)) & (c <= np.maximum(lo, hi)), axis=1)
        elif kind == "circle":
            inside = np.linalg.norm(c - np.asarray(region["centre"], float), axis=1) <= float(region["radius"])
        elif kind == "polygon":
            inside = MplPath(np.asarray(region["points"], float)).contains_points(c)
        else:
            raise ValueError(f"Patch region type '{kind}' is not known; use zone, box, circle or polygon.")
        values = patch.get("values") or {}
        T_old = temperature(W, gas)
        if "p" in values:
            W[-1, inside] = float(values["p"])
        if "u" in values:
            W[1, inside] = float(values["u"])
        if "v" in values:
            W[2, inside] = float(values["v"])
        T = np.where(inside, float(values["T"]) if "T" in values else T_old, T_old)
        W[0, inside] = W[-1, inside] / (gas.R * T[inside])
        total += int(np.count_nonzero(inside))
    return W, total


def _start(restart, mesh, fresh, init, gas=None):
    """(initial state W0, how it was made): the previous result when there is one (the run continues); else the
    previous solution interpolated onto this new mesh when the project asks for it; else the template's fresh start
    (initialisation input: uniform or quasi-1D) with the project's patch regions on top."""
    if restart is not None:
        return restart_state(restart, mesh), CONTINUED
    extras = _extras()
    old = extras.get("interpolate")
    if old is not None:
        from aeroflowsim.post.sampling import interpolate_cells
        return interpolate_cells(old["centres"], old["W"], mesh.cell_centres[:, :mesh.dim]), INTERPOLATED
    if init == RESTART:                          # an old project that still asks for "Previous result"
        raise ValueError("There is no previous result on this mesh to continue: run once first (the run starts from "
                         "the Initial solution, uniform or quasi-1D).")
    W0 = fresh()
    patches = extras.get("init_patches")
    if patches and gas is not None:
        W0, n = apply_patches(W0, mesh, gas, patches)
        if n:
            init = f"{init} + {len(patches)} patch region(s) ({n:,} cells)"
    return W0, init


def interpolated_norm(mesh):
    """A Continuation holding only the residual normalisation for a start interpolated from another mesh, or None.

    The residual is dU/dt per unit volume; for the same flow error it grows like 1/h, so the old run's normalisation
    is scaled by h_old / h_new = sqrt(C_new / C_old) (same domain). Without this, a good interpolated start would
    be normalised by its own (already small) first residuals and have to drop the full number of orders again."""
    old = _extras().get("interpolate")
    if not old or old.get("norm") is None:
        return None
    scale = math.sqrt(mesh.n_cells / max(len(old["centres"]), 1))
    return Continuation(iterations=0, residuals=np.zeros((0, len(old["norm"]))), monitors={},
                        norm=np.asarray(old["norm"], dtype=float) * scale)


def continuation_of(restart):
    """The Continuation of a previous result (restart dict of aeroflowsim.result_io.continuation_data), or None
    when there is none or it holds fields only (then only the flow is reused, numbering starts again)."""
    if not isinstance(restart, dict) or "series" not in restart:
        return None
    series, info = restart["series"], restart.get("info") or {}
    names = [f"residual_{e}" for e in info.get("equations", EQUATIONS)]
    if not all(n in series for n in names):
        return None
    residuals = np.column_stack([np.asarray(series[n], dtype=float) for n in names])
    monitors = {k[len("monitor_"):]: np.asarray(v, dtype=float) for k, v in series.items() if k.startswith("monitor_")}
    norm = info.get("residual_norm")
    return Continuation(iterations=len(residuals), residuals=residuals, monitors=monitors,
                        norm=None if norm is None else np.asarray(norm, dtype=float),
                        limiter=series.get("limiter_frozen"), limiter_frozen_at=info.get("limiter_frozen_at"),
                        cfl=info.get("cfl_final"), animation=restart.get("animation"))


def _inlet_total_state(bcs, params):
    """(p0 [Pa], T0 [K]) of the first total-pressure inlet, else of the template inputs."""
    for bc in bcs.values():
        if bc.type == "total_pressure_inlet":
            return bc.values["p0"], bc.values["T0"]
    return params["p0"], params["T0"]


def nozzle_problem(params, mesh, gas, defaults, restart=None) -> Problem:
    """Internal (nozzle) flow: total-pressure inlet, pressure outlet, walls, axis.

    params needs p0, T0, p_back and initialisation. defaults: {kind: BoundaryCondition}.
    """
    bcs = conditions(params, mesh, defaults)
    inlets = forces.patch_names_of(bcs, "total_pressure_inlet", "mass_flow_inlet", "supersonic_inlet")
    outlets = forces.patch_names_of(bcs, "pressure_outlet", "supersonic_outlet")
    walls = forces.patch_names_of(bcs, "slip_wall", "no_slip_wall")
    if not inlets or not outlets:
        raise ValueError("A nozzle needs at least one inlet and one outlet boundary condition.")
    p0, T0 = _inlet_total_state(bcs, params)
    p_back = next((bc.values["p"] for bc in bcs.values() if bc.type == "pressure_outlet"), params["p_back"])
    profile = mesh_wall_profile(mesh, walls)
    r_t = float(profile.r.min())                                       # throat radius [m]
    A_t = math.pi * r_t**2 if mesh.axisymmetric else r_t * 1.0         # planar: half height x 1 m (half domain)
    init = params.get("initialisation", QUASI_1D)

    def fresh():
        if init == QUASI_1D:
            return quasi1d_state(mesh, profile, gas, p0, T0)
        T = 0.95 * T0
        return uniform_state(mesh.n_cells, p0 / (gas.R * T) * 0.9, (0.1 * float(gas.sound_speed(T)), 0.0), 0.9 * p0)

    W0, init = _start(restart, mesh, fresh, init, gas)
    rho0 = p0 / (gas.R * T0)
    c0 = float(gas.sound_speed(T0))
    g = float(gas.gamma(T0))
    mdot_1d = gd.choked_mass_flow(p0, T0, A_t, g, gas.R)               # [kg/s]
    labels = {k: MONITOR_LABELS[k] for k in ("thrust", "thrust_wall", "mdot_in", "mdot_out")}

    def monitor(solver, W):
        k = forces.nozzle_numbers(solver, inlets, outlets, walls)
        return {"thrust": k["thrust_exit"], "thrust_wall": k["thrust_wall"], "mdot_in": k["mdot_in"],
                "mdot_out": k["mdot_out"]}

    def finish(solver, W, out):
        k = forces.nozzle_numbers(solver, inlets, outlets, walls)
        mdot = k["mdot_out"]
        F_vac, F_wall = k["thrust_exit"], k["thrust_wall"]
        exit_area = abs(k["exit_area_x"])
        # Exit-plane averages: Mach number weighted by mass flux, pressure by area
        local = np.concatenate([loc for name, _bc, loc, _info in solver.patches if name in outlets])
        mass_w = solver.stage0_boundary_flux[0, local]                       # mass flow per face
        cells = solver.geom.boundary_owner[local]
        areas = solver.geom.flux_areas[solver.geom.n_interior + local]
        M = mach_number(W, gas)
        M_exit = float(np.sum(mass_w * M[cells]) / np.sum(mass_w)) if np.sum(mass_w) > 0 else float("nan")
        p_exit = float(np.sum(areas * W[-1, cells]) / np.sum(areas))
        p0_cells = total_pressure(W, gas)[cells]
        p0_exit = float(np.sum(mass_w * p0_cells) / np.sum(mass_w)) if np.sum(mass_w) > 0 else float("nan")
        isp_1d = _ideal_isp(profile, mesh.axisymmetric, gas, p0, T0)
        numbers = {
            "mdot": (mdot, "kg/s"), "mdot_inlet": (k["mdot_in"], "kg/s"), "mdot_exit": (mdot, "kg/s"),
            "mdot_1D": (mdot_1d, "kg/s"), "discharge_coefficient": (mdot / mdot_1d, "-"),
            "M_exit": (M_exit, "-"), "p_exit": (p_exit, "Pa"), "p0_exit": (p0_exit, "Pa"),
            "F_vacuum": (F_vac, "N"), "F_vacuum_wall": (F_wall, "N"),
            "thrust_difference": (100.0 * abs(F_vac - F_wall) / abs(F_vac) if F_vac else 0.0, "%"),
            "F_at_p_back": (F_vac - p_back * exit_area, "N"),
            "Isp_vacuum": (F_vac / (mdot * G0) if mdot > 0 else 0.0, "s"),
            "Isp_vacuum_wall": (F_wall / (mdot * G0) if mdot > 0 else 0.0, "s"),
            "Cf_vacuum": (F_vac / (p0 * A_t), "-"),
            "Isp_quasi1D": (isp_1d, "s"),
            "Isp_2D_over_quasi1D": (F_vac / (mdot * G0) / isp_1d if mdot > 0 and isp_1d else 0.0, "-"),
            "A_throat": (A_t, "m²"),
        }
        if solver.viscous is not None:
            numbers.update(nozzle_viscous_numbers(solver, W, walls, 1.0))
        return numbers

    def series(solver, W):
        x, p = forces.wall_pressure(solver, walls)
        out = {"wall_x": x[:, 0], "wall_y": x[:, 1], "wall_p": p, "wall_p_over_p0": p / p0}
        if solver.viscous is not None:
            out.update(viscous_series(solver, W, walls, (1.0, 0.0), p0, p0 / (gas.R * T0),
                                      float(gas.sound_speed(T0)), float(gas.cp(T0)), T0))
        return out

    return Problem("nozzle", gas, bcs, W0, L_ref=2.0 * r_t, scales=(rho0, c0, c0, p0), initialisation=init,
                   monitor=monitor, monitor_labels=labels, converge_on=("thrust", "mdot_out"),
                   monitor_scales={}, finish=finish, series=series, continuation=continuation_of(restart) or interpolated_norm(mesh), restart=restart)


def mesh_wall_profile_3d(mesh, wall_names):
    """The wall radius r(x) of a 3D nozzle with its axis along x, from the nodes of its wall patches: every wall node lies
    on the wall surface, so its distance from the axis r = sqrt(y^2 + z^2) IS the wall radius at its x. Nodes with the
    same x (a revolved mesh) are averaged. Works for full, half and quarter domains."""
    nodes = []
    for p in mesh.patches:
        if p.name in wall_names:
            f = mesh.face_nodes[p.faces]
            nodes.append(f[f >= 0])
    if not nodes:
        raise ValueError("The mesh has no wall: the nozzle profile (for the quasi-1D start and the throat area) cannot "
                         "be found.")
    xyz = mesh.nodes[np.unique(np.concatenate(nodes))]
    size = max(float(np.ptp(xyz[:, 0])), 1e-300)
    x, inverse = np.unique(np.round(xyz[:, 0] / size, 9), return_inverse=True)
    r = np.bincount(inverse, np.hypot(xyz[:, 1], xyz[:, 2])) / np.bincount(inverse)
    return WallProfile(x * size, r)


def nozzle_problem_3d(params, mesh, gas, defaults, restart=None, wall_names=None) -> Problem:
    """Internal (nozzle) flow on a 3D mesh: total-pressure inlet, pressure (or supersonic) outlet, slip walls, symmetry
    planes. Mass flows and thrusts are those of the WHOLE nozzle: the sums over the meshed part times 2 per flat
    symmetry plane (a quarter domain: x 4). Starts from the quasi-1D solution of the wall profile r(x)."""
    bcs = conditions(params, mesh, defaults)
    inlets = forces.patch_names_of(bcs, "total_pressure_inlet", "mass_flow_inlet", "supersonic_inlet")
    outlets = forces.patch_names_of(bcs, "pressure_outlet", "supersonic_outlet")
    walls = forces.patch_names_of(bcs, "slip_wall", "no_slip_wall")
    if wall_names is not None:                 # only these walls are the nozzle (e.g. not the base of a plume region)
        walls = [w for w in walls if w in wall_names]
    if not inlets or not outlets:
        raise ValueError("A nozzle needs at least one inlet and one outlet boundary condition.")
    tp = next((bc for bc in bcs.values() if bc.type == "total_pressure_inlet"), None)
    if tp is None:
        raise ValueError("A 3D nozzle needs a total-pressure inlet (chamber p0 and T0) for its start and ideal values.")
    p0, T0 = tp.values["p0"], tp.values["T0"]
    p_back = next((bc.values["p"] for bc in bcs.values() if bc.type == "pressure_outlet"), 0.0)
    planes = forces.symmetry_planes(mesh, [n for n, bc in bcs.items() if bc.type == "symmetry"])
    factor = float(2 ** len(planes))
    profile = mesh_wall_profile_3d(mesh, walls)
    r_t = float(profile.r.min())
    A_t = math.pi * r_t**2                                               # whole nozzle [m^2]
    W0, init = _start(restart, mesh, lambda: quasi1d_state_3d(mesh, profile, gas, p0, T0), QUASI_1D, gas)
    rho0, c0, g = p0 / (gas.R * T0), float(gas.sound_speed(T0)), float(gas.gamma(T0))
    mdot_1d = gd.choked_mass_flow(p0, T0, A_t, g, gas.R)
    labels = {k: MONITOR_LABELS[k] for k in ("thrust", "thrust_wall", "mdot_in", "mdot_out")}

    def numbers_of(solver):
        k = forces.nozzle_numbers(solver, inlets, outlets, walls)
        return {key: factor * value for key, value in k.items()}

    def monitor(solver, W):
        k = numbers_of(solver)
        return {"thrust": k["thrust_exit"], "thrust_wall": k["thrust_wall"], "mdot_in": k["mdot_in"],
                "mdot_out": k["mdot_out"]}

    def finish(solver, W, out):
        k = numbers_of(solver)
        mdot, F_vac, F_wall = k["mdot_out"], k["thrust_exit"], k["thrust_wall"]
        exit_area = abs(k["exit_area_x"])
        local = np.concatenate([loc for name, _bc, loc, _info in solver.patches if name in outlets])
        mass_w = solver.stage0_boundary_flux[0, local]
        cells = solver.geom.boundary_owner[local]
        areas = solver.geom.flux_areas[solver.geom.n_interior + local]
        M = mach_number(W, gas)
        M_exit = float(np.sum(mass_w * M[cells]) / np.sum(mass_w)) if np.sum(mass_w) > 0 else float("nan")
        p_exit = float(np.sum(areas * W[-1, cells]) / np.sum(areas))
        isp_1d = _ideal_isp(profile, True, gas, p0, T0)
        return {"mdot": (mdot, "kg/s"), "mdot_inlet": (k["mdot_in"], "kg/s"), "mdot_exit": (mdot, "kg/s"),
                "mdot_1D": (mdot_1d, "kg/s"), "discharge_coefficient": (mdot / mdot_1d, "-"),
                "M_exit": (M_exit, "-"), "p_exit": (p_exit, "Pa"),
                "F_vacuum": (F_vac, "N"), "F_vacuum_wall": (F_wall, "N"),
                "thrust_difference": (100.0 * abs(F_vac - F_wall) / abs(F_vac) if F_vac else 0.0, "%"),
                "F_at_p_back": (F_vac - p_back * exit_area, "N"),
                "Isp_vacuum": (F_vac / (mdot * G0) if mdot > 0 else 0.0, "s"),
                "Isp_vacuum_wall": (F_wall / (mdot * G0) if mdot > 0 else 0.0, "s"),
                "Cf_vacuum": (F_vac / (p0 * A_t), "-"), "Isp_quasi1D": (isp_1d, "s"),
                "A_throat": (A_t, "m²"), "symmetry_factor": (factor, "-"),
                **(nozzle_viscous_numbers(solver, W, walls, factor) if solver.viscous is not None else {})}

    def series(solver, W):
        x, p = forces.wall_pressure(solver, walls)
        out = {"wall_x": x[:, 0], "wall_y": x[:, 1], "wall_z": x[:, 2], "wall_p": p, "wall_p_over_p0": p / p0}
        if solver.viscous is not None:
            out.update(viscous_series(solver, W, walls, (1.0, 0.0, 0.0), p0, rho0, c0, float(gas.cp(T0)), T0))
        return out

    return Problem("nozzle", gas, bcs, W0, L_ref=2.0 * r_t, scales=(rho0, c0, c0, c0, p0), initialisation=init,
                   monitor=monitor, monitor_labels=labels, converge_on=("thrust", "mdot_out"), monitor_scales={},
                   finish=finish, series=series,
                   continuation=continuation_of(restart) or interpolated_norm(mesh), restart=restart)


def _ideal_isp(profile, axisymmetric, gas, p0, T0):
    """Vacuum Isp of the ideal (isentropic quasi-1D) nozzle with this profile's exit and throat [s]."""
    g = float(gas.gamma(T0))
    if axisymmetric:
        ratio = (profile.r[-1] / profile.r.min()) ** 2
    else:
        ratio = profile.r[-1] / profile.r.min()
    if ratio <= 1.0:
        return 0.0
    M_e = gd.mach_from_area_ratio(ratio, g, True)
    T_e = T0 / gd.t0_over_t(M_e, g)
    p_e = p0 / gd.p0_over_p(M_e, g)
    u_e = M_e * float(gas.sound_speed(T_e))
    A_t = 1.0
    mdot = gd.choked_mass_flow(p0, T0, A_t, g, gas.R)
    return (mdot * u_e + p_e * A_t * ratio) / (mdot * G0)


def external_problem(params, mesh, gas, defaults, A_ref, L_ref, x_ref, restart=None) -> Problem:
    """A body in a free stream: far field (or supersonic inlet/outlet) around slip walls.

    params needs mach, p_inf, T_inf, alpha and initialisation (Uniform). With restart (a previous result on this mesh)
    the run carries on from it.
    """
    bcs = conditions(params, mesh, defaults)
    walls = forces.patch_names_of(bcs, "slip_wall", "no_slip_wall")
    if not walls:
        raise ValueError("A body in a free stream needs at least one wall boundary (the body surface).")
    if mesh.dim == 3 and params.get("beta"):
        # the sideslip is a template input (not a column of the BC table): every free-stream condition gets it
        for bc in bcs.values():
            if bc.type in ("far_field", "supersonic_inlet"):
                bc.values = {**bc.values, "sideslip": float(params["beta"])}
    M, p_inf, T_inf, alpha = params["mach"], params["p_inf"], params["T_inf"], params["alpha"]
    three_d = mesh.dim == 3
    beta = float(params.get("beta", 0.0)) if three_d else 0.0          # sideslip [deg] (3D only)
    if three_d:
        a, b = math.radians(alpha), math.radians(beta)
        direction = (math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b))
    else:
        direction = (math.cos(math.radians(alpha)), math.sin(math.radians(alpha)))
    rho, vel = state_from_mach(gas, M, p_inf, T_inf, direction)
    speed = float(np.linalg.norm(vel))
    q_inf = 0.5 * rho * speed**2                                        # dynamic pressure [Pa]
    W0, init = _start(restart, mesh, lambda: uniform_state(mesh.n_cells, rho, vel, p_inf),
                      params.get("initialisation", UNIFORM), gas)
    half = any(p.type == "symmetry" for p in mesh.patches) and not mesh.axisymmetric
    mirror = 2.0 if half else 1.0
    c = float(gas.sound_speed(T_inf))
    labels = {k: MONITOR_LABELS[k] for k in (("Cd", "Cl", "Cy", "Cm") if three_d else ("Cd", "Cl", "Cm"))
              + ("Cd_front", "Cp_max")}
    planes = forces.symmetry_planes(mesh, [n for n, bc in bcs.items() if bc.type == "symmetry"]) if three_d else ()
    x_ref3 = tuple(x_ref) + (0.0,) * (3 - len(x_ref))

    def coefficients(solver):
        if three_d:
            return forces.body_forces_3d(solver, walls, p_inf, q_inf, alpha, beta, A_ref, L_ref, x_ref3, planes)
        return forces.body_forces(solver, walls, p_inf, q_inf, alpha, A_ref, L_ref, x_ref, mirror)

    factor = 2.0 ** len(planes) if three_d else mirror

    def monitor(solver, W):
        f = coefficients(solver)
        values = {k: f[k] for k in labels if k in f}
        values["Cd_front"] = forces.front_drag(solver, walls, p_inf, q_inf, direction, A_ref, factor)
        _x, pw = forces.wall_pressure(solver, walls)
        values["Cp_max"] = float((pw.max() - p_inf) / q_inf) if len(pw) else 0.0
        return values

    def finish(solver, W, out):
        f = coefficients(solver)
        force_unit = "N" if mesh.axisymmetric or three_d else "N/m"
        numbers = {"Cd": (f["Cd"], "-"), "Cl": (f["Cl"], "-"), "Cm": (f["Cm"], "-"),
                   "drag": (f["D"], force_unit), "lift": (f["L"], force_unit),
                   "Fx": (f["Fx"], force_unit), "Fy": (f["Fy"], force_unit),
                   "q_inf": (q_inf, "Pa"), "A_ref": (A_ref, "m²"), "L_ref": (L_ref, "m")}
        if solver.viscous is not None:
            numbers.update(viscous_numbers(solver, W, walls, p_inf, q_inf, A_ref, direction, mirror, planes,
                                           force_unit))
        if three_d:
            numbers.update({"Cy": (f["Cy"], "-"), "side_force": (f["Y"], "N"), "Fz": (f["Fz"], "N"),
                            "Mx": (f["Mx"], "N m"), "My": (f["My"], "N m"), "Mz": (f["Mz"], "N m"),
                            "CMx": (f["CMx"], "-"), "CMy": (f["CMy"], "-"), "CMz": (f["CMz"], "-"),
                            "symmetry_factor": (f["factor"], "-")})
        return numbers

    def series(solver, W):
        x, p = forces.wall_pressure(solver, walls)
        out = {"wall_x": x[:, 0], "wall_y": x[:, 1], "wall_p": p, "wall_Cp": (p - p_inf) / q_inf}
        if three_d:
            out["wall_z"] = x[:, 2]
        if solver.viscous is not None:
            T0_inf = T_inf * (1.0 + 0.5 * (float(gas.gamma(T_inf)) - 1.0) * M**2)
            out.update(viscous_series(solver, W, walls, direction, q_inf, rho, speed, float(gas.cp(T_inf)), T0_inf))
        return out

    size = max(speed, c)
    scales = (rho, size, size, size, p_inf) if three_d else (rho, size, size, p_inf)
    return Problem("external", gas, bcs, W0, L_ref=L_ref, scales=scales,
                   initialisation=init, monitor=monitor, monitor_labels=labels,
                   converge_on=("Cd", "Cl"), converge_on_steady=("Cd_front", "Cp_max"),
                   monitor_scales={"Cd": 0.01, "Cl": 0.01, "Cm": 0.01, "Cd_front": 0.01, "Cp_max": 0.01},
                   finish=finish, series=series, continuation=continuation_of(restart) or interpolated_norm(mesh), restart=restart)


# ---- viscous wall numbers (euler/wall_fields.py) --------------------------------------------------------

def viscous_numbers(solver, W, walls, p_inf, q_inf, A_ref, direction, mirror, planes, force_unit) -> dict:
    """Pressure and friction drag (along the drag direction), y+ of the first cells (max, mean) and the wall heat."""
    from aeroflowsim.euler import wall_fields as wf
    Fp, Ff = wf.force_split(solver, W, walls, p_inf)
    d = np.asarray(direction, dtype=float)
    factor = float(2 ** len(planes)) if planes else mirror
    Dp, Df = factor * float(Fp @ d), factor * float(Ff @ d)
    data = wf.wall_data(solver, W, walls)
    yp = data["y_plus"]
    return {"drag_pressure": (Dp, force_unit), "drag_friction": (Df, force_unit),
            "Cd_pressure": (Dp / (q_inf * A_ref), "-"), "Cd_friction": (Df / (q_inf * A_ref), "-"),
            "y_plus_max": (float(yp.max()) if len(yp) else 0.0, "-"),
            "y_plus_mean": (float(yp.mean()) if len(yp) else 0.0, "-"),
            "wall_heat": (factor * float(np.sum(data["q_w"] * data["area"]) * solver.full_circle),
                          "W" if force_unit == "N" else "W/m")}


def nozzle_viscous_numbers(solver, W, walls, factor) -> dict:
    """Friction force on the nozzle wall along x (the thrust loss it causes), y+ and the heat flow into the wall."""
    from aeroflowsim.euler import wall_fields as wf
    _Fp, Ff = wf.force_split(solver, W, walls, 0.0)
    data = wf.wall_data(solver, W, walls)
    yp = data["y_plus"]
    return {"wall_friction_x": (factor * float(Ff[0]), "N"),
            "y_plus_max": (float(yp.max()) if len(yp) else 0.0, "-"),
            "y_plus_mean": (float(yp.mean()) if len(yp) else 0.0, "-"),
            "wall_heat": (factor * float(np.sum(data["q_w"] * data["area"]) * solver.full_circle), "W")}


def viscous_series(solver, W, walls, direction, q_ref, rho_ref, speed_ref, cp, T0) -> dict:
    """Wall fields of the no-slip walls (own coordinates wallv_x, ...): tau_w, Cf, q_w, St, y+, T_w."""
    from aeroflowsim.euler import wall_fields as wf
    data = wf.wall_data(solver, W, walls)
    x = data["x"]
    out = {"wallv_x": x[:, 0], "wallv_y": x[:, 1], "wall_tau": np.linalg.norm(data["tau_w"], axis=1),
           "wall_Cf": wf.skin_friction(data, direction, q_ref), "wall_q": data["q_w"],
           "wall_St": wf.stanton(data, rho_ref, speed_ref, cp, T0), "wall_y_plus": data["y_plus"],
           "wall_T": data["T_w"]}
    if x.shape[1] == 3:
        out["wallv_z"] = x[:, 2]
    return out


# ---- solve ----------------------------------------------------------------------------------------------

def mesh_signature(mesh) -> str:
    """A short fingerprint of the mesh's nodes and cells: a run may only carry on from a result of the SAME mesh
    (a new mesh with the same number of cells is still a different mesh)."""
    import hashlib
    digest = hashlib.sha256()
    for array in (mesh.nodes, mesh.cell_nodes):
        digest.update(np.ascontiguousarray(array).tobytes())
    return digest.hexdigest()[:16]


def flow_fields(W, gas) -> dict:
    """The Result fields of a primitive state (all per cell, SI)."""
    fields = {"rho": Field(W[0].copy(), "kg/m³", "Density"), "u": Field(W[1].copy(), "m/s", "Velocity x"),
              "v": Field(W[2].copy(), "m/s", "Velocity y (radial)"), "p": Field(W[-1].copy(), "Pa", "Pressure"),
              "T": Field(temperature(W, gas), "K", "Temperature"), "M": Field(mach_number(W, gas), "-", "Mach number"),
              "p0": Field(total_pressure(W, gas), "Pa", "Total pressure"),
              "T0": Field(total_temperature(W, gas), "K", "Total temperature"),
              "s": Field(entropy(W, gas), "J/(kg K)", "Entropy")}
    if W.shape[0] == 5:                          # 3D: the z velocity (v is then the y velocity, not radial)
        fields["v"] = Field(W[2].copy(), "m/s", "Velocity y")
        fields["w"] = Field(W[3].copy(), "m/s", "Velocity z")
    return fields


def solve(problem, params, mesh, progress=None) -> Result:
    """Run the solver for a Problem and return the Result (fields, residuals, key numbers, history)."""
    previous = problem.continuation
    if previous is not None and previous.iterations >= params["max_iter"]:
        raise ValueError(f"The run already has {previous.iterations:,} iterations and Maximum iterations is "
                         f"{params['max_iter']:,} (counted over the whole run): raise Maximum iterations to continue "
                         "it, or start from scratch.")
    solver = EulerSolver(mesh, problem.gas, problem.conditions, numerics(params, mesh=mesh), L_ref=problem.L_ref,
                         scales=problem.scales, viscous=viscous_settings(params))
    if solver.viscous is not None and solver.viscous.turbulent:
        from aeroflowsim.euler.turbulence import attach_turbulence
        fields = problem.restart.get("fields", problem.restart) if isinstance(problem.restart, dict) else None
        attach_turbulence(solver, params, problem, restart_fields=fields)

    autosave = _extras().get("autosave")
    last_save = [__import__("time").perf_counter()]

    def forward(it, res, info):
        if autosave and "U" in info and __import__("time").perf_counter() - last_save[0] >= float(autosave["every_s"]):
            _autosave(autosave["path"], solver, problem, params, mesh, it, info)
            last_save[0] = __import__("time").perf_counter()
        if progress is not None:
            return progress(it, res, info)      # True = the user pressed Stop (keep the flow as it is)
        return False

    monitor, converge_on, rules = problem.monitor, tuple(problem.converge_on), {}
    if params.get("convergence", RESIDUAL_AND_MONITORS) == MONITORS_ONLY and problem.converge_on_steady:
        converge_on = tuple(problem.converge_on_steady)
    labels = dict(problem.monitor_labels)
    user = [d for d in (_extras().get("report_definitions") or []) if d.get("monitor")]
    if user:                                     # the project's report definitions marked "monitor"
        from aeroflowsim.post.definitions import MonitorEvaluator, definitions_from
        from aeroflowsim.post.surfaces import surfaces_from
        defs = definitions_from(user)
        evaluator = MonitorEvaluator(mesh, problem.gas, problem.conditions, params, defs,
                                     surfaces_from(_extras().get("surfaces")))
        evaluator.sol.info["kind"] = problem.kind

        def monitor(solver_, W_, base=problem.monitor):
            values = base(solver_, W_) if base is not None else {}
            values.update(evaluator(solver_, W_))
            return values
        for d in defs:
            labels["user_" + d.name] = (d.name, "")
            if d.converge:
                converge_on += ("user_" + d.name,)
                rules["user_" + d.name] = (float(d.tolerance), int(d.window))
    from aeroflowsim.post.animation import recorder_for
    recorder = recorder_for(_extras().get("animation"), mesh,
                            getattr(problem.continuation, "animation", None), steady=True)
    out = solver.solve(problem.W0, forward, monitor, problem.monitor_scales, converge_on,
                       problem.continuation, monitor_rules=rules, recorder=recorder)
    W = out.W
    # One more residual evaluation of the final state, so the boundary fluxes (forces, mass flows) belong to it
    solver.residual(primitive_to_conserved(W, problem.gas), params["order"] == SECOND_ORDER, W)
    solver.stage0_boundary_flux = solver.boundary_flux
    solver.stage0_viscous_flux = solver.boundary_viscous_flux
    numbers = problem.finish(solver, W, out) if problem.finish else {}
    numbers.update({"wall_time": (out.wall_time_s, "s"), "positivity_events": (float(out.positivity_events), "-"),
                    "cfl_final": (out.cfl_final, "-")})
    series = {f"residual_{name}": out.residuals[:, i] for i, name in enumerate(equations(W.shape[0]))}
    series.update({f"monitor_{k}": v for k, v in out.monitors.items()})
    if problem.series:
        series.update(problem.series(solver, W))
    if out.limiter is not None:                  # a frozen limiter stays frozen when the run is continued
        series["limiter_frozen"] = out.limiter
    series["boundary_flux"] = solver.boundary_flux.copy()   # flux x area of every boundary face (post-processing)
    if mesh.cell_zones:                          # multi-zone mesh: flux x area through every zone interface face
        n = mesh.n_interior_faces
        index = mesh.cell_zone_index()
        faces = np.flatnonzero(index[mesh.owner[:n]] != index[mesh.neighbour[:n]])
        series["interface_faces"] = faces
        series["interface_flux"] = np.asarray(solver.face_flux)[:, faces].copy()
    series["cell_centres"] = mesh.cell_centres[:, :mesh.dim].copy()  # [m]: lets a later run interpolate onto a new mesh
    info = {"status": out.status, "first_iteration": out.first_iteration, "mesh_signature": mesh_signature(mesh),
            "continued_from": None if previous is None else previous.iterations,
            "residual_norm": None if out.norm is None else [float(v) for v in out.norm], "message": out.message, "kind": problem.kind, "axisymmetric": mesh.axisymmetric,
            "positivity_events": int(out.positivity_events), "positivity_last": int(out.positivity_last),
            "limited_updates": int(out.limited_updates),
            "cfl_reductions": int(out.cfl_reductions), "cfl_final": float(out.cfl_final),
            "wall_time_s": float(out.wall_time_s), "limiter_frozen_at": out.limiter_frozen_at,
            "backend": out.backend, "threads": int(out.threads), "backend_note": solver.backend_note,
            "diverged_at": None if out.diverged_at is None else list(out.diverged_at),
            "L_ref": float(problem.L_ref), "scales": [float(v) for v in problem.scales],
            "initialisation": problem.initialisation, "equations": list(equations(W.shape[0])), "dim": int(mesh.dim),
            "monitor_labels": {k: list(v) for k, v in labels.items()},
            "converge_on": list(converge_on), "all_monitors": list(problem.converge_on),
            "convergence": params.get("convergence", RESIDUAL_AND_MONITORS), "monitor_rules": {k: list(v) for k, v in rules.items()}, "monitor_tol": params["monitor_tol"],
            "monitor_window": params["monitor_window"], "tol": params["tol"], "cfl": params["cfl"],
            "boundaries": {name: bc.to_dict() for name, bc in problem.conditions.items()},
            "gamma": float(problem.gas.gamma(float(np.median(temperature(W, problem.gas)))))}
    residual_level = out.residuals.max(axis=1) if len(out.residuals) else np.zeros(0)
    if autosave:                                 # the run finished normally: its result replaces the autosave
        import shutil
        shutil.rmtree(autosave["path"], ignore_errors=True)
    fields = flow_fields(W, problem.gas)
    if solver.viscous is not None:
        fields["mu"] = Field(np.asarray(problem.gas.mu(temperature(W, problem.gas)), dtype=float), "Pa s",
                             "Molecular viscosity")
        info["flow_model"] = solver.viscous.model
    if solver.turbulence is not None:
        t = solver.turbulence
        mu_t = solver.mu_t if solver.mu_t is not None else np.zeros(mesh.n_cells)
        fields["mu_t"] = Field(np.asarray(mu_t, dtype=float).copy(), "Pa s", "Eddy viscosity mu_t")
        fields["mu_t_ratio"] = Field(mu_t / fields["mu"].values, "-", "Eddy-viscosity ratio mu_t / mu")
        for name, values in zip(t.names, t.Q):
            label, unit = t.labels[name]
            fields[name] = Field(values.copy(), unit, label)
        if t.history:
            hist = np.array(t.history)
            for i, name in enumerate(t.names):
                series[f"turbulence_residual_{name}"] = hist[:, i]
        fields["wall_distance"] = Field(t.d.copy(), "m", "Wall distance")
    return Result(fields=fields, residuals=residual_level.tolist(), key_numbers=numbers,
                  iterations=out.iterations, converged=out.status == CONVERGED, series=series, info=info,
                  animation=solver.animation)



def _autosave(folder, solver, problem, params, mesh, it, info):
    """Write the state of iteration `it` as a run file <folder>/run.npz (status "autosaved"), so a run that is killed
    or cancelled can be continued from it (Project.continuation prefers it when it is newer than the saved result)."""
    from aeroflowsim.result_io import save_run
    W = solver._primitive(info["U"])
    residuals = np.array(info["residual_history"])
    names = equations(W.shape[0])
    series = {f"residual_{e}": residuals[:, i] for i, e in enumerate(names)}
    series.update({f"monitor_{k}": np.array(v) for k, v in info["monitor_history"].items()})
    series["cell_centres"] = mesh.cell_centres[:, :mesh.dim].copy()
    if solver.psi_frozen is not None:
        series["limiter_frozen"] = solver.psi_frozen.copy()
    norm = info.get("norm")
    run_info = {"status": "autosaved", "mesh_signature": mesh_signature(mesh), "kind": problem.kind,
                "residual_norm": None if norm is None else [float(v) for v in norm], "equations": list(names),
                "cfl_final": float(info.get("cfl", params["cfl"])), "dim": int(mesh.dim),
                "boundaries": {name: bc.to_dict() for name, bc in problem.conditions.items()},
                "message": f"Autosaved at iteration {it:,} (the run was still going)."}
    fields = flow_fields(W, problem.gas)
    if solver.turbulence is not None:                       # turbulent runs: continue from the turbulence state too
        for name, values in zip(solver.turbulence.names, solver.turbulence.Q):
            fields[name] = Field(values.copy(), "", name)
    result = Result(fields=fields, residuals=residuals.max(axis=1).tolist(), key_numbers={},
                    iterations=int(it), converged=False, series=series, info=run_info)
    save_run(folder, {"result": result, "params": dict(params)})


__all__ = ["solver_parameters", "numerics", "conditions", "table_rows", "nozzle_problem", "nozzle_problem_3d",
           "external_problem", "mesh_wall_profile_3d", "equations",
           "solve", "flow_fields", "mesh_wall_profile", "Problem", "DIVERGED", "BC_TYPES"]
