# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Euler solver: residual (gradients -> reconstruction -> flux -> sum), time stepping, convergence.

Semi-discrete finite-volume form for cell i with volume V_i (axisymmetric: per radian):

    V_i dU_i/dt = - sum_f F(W_L, W_R; n_f) A_f  +  S_i

F is the numerical flux per unit area (flux.py), A_f the flux area of face f (geometry.py). The only
source is the axisymmetric pressure source S_i = (0, 0, p_i A_i, 0) in the r-momentum equation (A_i the
planar cell area). It is written in the WELL-BALANCED form

    momentum:  - sum_f (F_mom,f - p_i n_f) A_f       (= - sum_f F_mom,f A_f + p_i G_i)

with the geometric vector G_i = sum_f n_f A_f (geometry.py). For a planar cell G_i = 0 (a closed
surface); for an axisymmetric cell its radial part is exactly A_i, so p_i G_i IS the pressure source.
Gas at rest has F_mom,f = p n_f on every face, so each bracket is zero: it stays at rest to round-off.
Same idea as the quasi-1D solver (aeroflowsim/quasi1d.py).

Time stepping (explicit, multistage): SSP-RK3 of Shu & Osher (1988) (default), or Jameson's four-stage
scheme (Jameson, Schmidt, Turkel 1981) with alpha = 1/4, 1/3, 1/2, 1. Steady cases use LOCAL time
steps (each cell its own stable dt, which does not change the steady solution); time-accurate cases use
one global dt.   dt_i = CFL V_i / Lambda_i,  Lambda_i = 1/2 sum_f (|u_i . n_f| + c_i) A_f   (Blazek eq. 6.22).

Robustness: optional first-order start; positivity fallback (reconstruct.py logic inside residual());
if a step gives negative density or pressure, or NaN, the last good state is restored and the CFL number
halved (at most MAX_CFL_REDUCTIONS times, then the run stops cleanly as "diverged").

Convergence (steady): the residual has dropped `residual_drop` orders AND every convergence monitor
(e.g. thrust, Cd) changed less than `monitor_tolerance` (relative) over the last `monitor_window` iterations.
"""

import math
import time
from dataclasses import dataclass, field

import numpy as np

from aeroflowsim import compute
from aeroflowsim.euler.boundary import PatchInfo, ghost_state
from aeroflowsim.euler.flux import blend_weight, hybrid_flux, normal_velocity
from aeroflowsim.euler.geometry import FVGeometry
from aeroflowsim.euler.gradients import LEAST_SQUARES, Gradients
from aeroflowsim.euler.limiters import BARTH_JESPERSEN, VENKATAKRISHNAN, limiter_factors
from aeroflowsim.euler.state import conserved_to_primitive, is_physical, primitive_to_conserved, sound_speed

SSP_RK3, JAMESON_RK4, LUSGS = "SSP-RK3", "Jameson 4-stage", "Implicit LU-SGS"
TIME_SCHEMES = (SSP_RK3, JAMESON_RK4, LUSGS)
LUSGS_OMEGA = 1.5             # extra dissipation of the implicit Rusanov operator (Blazek: 1 to 2); 1.0 stalls the
                              # second-order nozzle (first-order operator vs second-order residual), 1.5 converges
SER_EXPONENT = 1.0            # implicit CFL ramp: CFL = CFL_0 (lowest residual)^-SER_EXPONENT
MAX_CFL_REDUCTIONS = 4        # halve the CFL number at most this often before giving up
CHECKPOINT_EVERY = 20         # iterations between saved "last good" states
NORM_ITERATIONS = 5           # residuals are normalised by their largest value in the first 5 iterations
STALL_ORDERS = 3.0            # the limiter may be frozen on a stall only after this residual drop [orders]
STALL_ITERATIONS = 1000       # ... when the residual has made no new lowest value for this many iterations
STALL_ORDERS_IMPLICIT = 2.0   # LU-SGS: large steps amplify limiter chatter, so the stall rule acts sooner
STALL_ITERATIONS_IMPLICIT = 200

CONVERGED, MAX_ITERATIONS, DIVERGED, END_TIME, STOPPED = (
    "converged", "max_iterations", "diverged", "end_time", "stopped")


@dataclass
class Numerics:
    """Numerical settings (the Setup step's Numerics group)."""

    cfl: float = 0.8                        # Courant number [-]
    order: int = 2                          # 1 or 2 (MUSCL)
    gradient: str = LEAST_SQUARES
    limiter: str = VENKATAKRISHNAN
    venkat_k: float = 5.0                   # Venkatakrishnan's K [-]
    freeze_limiter_orders: float = 0.0      # freeze the limiter after this residual drop [orders]; 0 = never
    first_order_iterations: int = 0         # first-order iterations before second order
    time_scheme: str = SSP_RK3
    local_time_stepping: bool = True        # steady: True; time-accurate: False
    max_iterations: int = 20000
    residual_drop: float = 6.0              # steady convergence: residual drop [orders]
    monitor_tolerance: float = 1e-4         # relative change of the convergence monitors [-]
    monitor_window: int = 200               # ... over this many iterations
    monitors_only: bool = False             # steady convergence judged on the monitors alone (flows with an
                                            # unsteady region, e.g. the wake of a blunt body): the residual must
                                            # only have dropped `monitors_only_drop` orders
    monitors_only_drop: float = 2.0         # [orders]
    end_time: float | None = None           # time-accurate runs: stop at this time [s]
    carbuncle_fix: bool = True              # HLLE blend near strong shocks
    cfl_max: float = 100.0                  # implicit LU-SGS: the CFL ramp goes from cfl up to this [-]
    update_limit: float = 0.0               # implicit LU-SGS: largest relative change of rho, E and p of a cell per
                                            # iteration (its update is scaled down to it); 0 = off (old behaviour)

    def __post_init__(self):
        if self.time_scheme not in TIME_SCHEMES:
            raise ValueError(f"Unknown time scheme '{self.time_scheme}'; use one of {', '.join(TIME_SCHEMES)}.")
        if self.order not in (1, 2):
            raise ValueError("The order of accuracy must be 1 or 2.")


@dataclass
class SolveResult:
    """What EulerSolver.solve() returns."""

    W: np.ndarray                     # final primitive state (dim + 2, C)
    status: str                       # converged, max_iterations, diverged, end_time or stopped
    iterations: int
    residuals: np.ndarray             # (iterations, dim + 2) normalised L2 residual per equation [-]
    monitors: dict = field(default_factory=dict)       # name -> array of values per iteration
    positivity_events: int = 0        # faces that fell back to first order (summed over iterations)
    positivity_last: int = 0          # ... in the last iteration
    cfl_reductions: int = 0
    cfl_final: float = 0.0
    wall_time_s: float = 0.0
    time: float = 0.0                 # physical time reached (time-accurate runs) [s]
    limiter_frozen_at: int | None = None
    diverged_at: tuple | None = None  # centre (x, y) [m] of the first unphysical cell of the last failure
    message: str = ""
    norm: np.ndarray | None = None    # residual normalisation (per equation), kept when a run is continued
    limiter: np.ndarray | None = None # the frozen limiter (n_vars, C), or None if it was not frozen
    first_iteration: int = 1          # number of the first iteration of THIS part of the run (159 when continued)
    backend: str = "numpy"            # "numba" (compiled kernels) or "numpy" (reference implementation)
    threads: int = 1                  # CPU threads of the Numba kernels
    limited_updates: int = 0          # cell updates scaled down by the positivity guard (Numerics.update_limit)


@dataclass
class Continuation:
    """What a run needs from an earlier run to carry on from it (aeroflowsim/euler/setup.py builds it)."""

    iterations: int                   # iterations done so far (the next one is iterations + 1)
    residuals: np.ndarray             # (iterations, n_vars) normalised residual history
    monitors: dict                    # name -> values per iteration
    norm: np.ndarray | None = None    # the residual normalisation of the earlier run
    limiter: np.ndarray | None = None # its frozen limiter (n_vars, C), or None
    limiter_frozen_at: int | None = None
    cfl: float | None = None          # implicit runs: the CFL number reached (the ramp carries on from it)
    animation: object = None          # its recorded frames (post.animation.Animation): a continued run appends


class EulerSolver:
    """Finite-volume Euler solver on a face-based Mesh (2D planar / axisymmetric; 3D-ready).

    conditions: {patch name: BoundaryCondition}, one for every patch of the mesh.
    L_ref:  reference length for the limiter's eps [m]; scales: reference size of each primitive
            variable (dim + 2 numbers), e.g. (rho_inf, |u_inf|, |u_inf|, p_inf).
    """

    def __init__(self, mesh, gas, conditions, numerics=None, L_ref=1.0, scales=None, viscous=None):
        self.mesh, self.gas = mesh, gas
        self.viscous = viscous          # ViscousSettings (euler/viscous.py), or None: inviscid (Euler) exactly as before
        self.numerics = numerics or Numerics()
        self.geom = FVGeometry(mesh)
        self.grad = Gradients(self.geom, self.numerics.gradient)
        self.L_ref, self.scales = L_ref, None if scales is None else np.asarray(scales, dtype=float)
        missing = [p.name for p in mesh.patches if p.name not in conditions]
        if missing:
            raise ValueError(f"No boundary condition for: {', '.join(missing)}.")
        g, nI = self.geom, self.geom.n_interior
        full_circle = 2.0 * np.pi if mesh.axisymmetric else 1.0
        self.patches = []     # (name, condition, boundary-local indices, PatchInfo)
        for p in mesh.patches:
            local = np.arange(p.start, p.start + p.count) - nI
            area = float(g.flux_areas[p.start:p.start + p.count].sum()) * full_circle
            self.patches.append((p.name, conditions[p.name], local, PatchInfo(p.name, area)))
        self.boundary_normals = g.normals[nI:]
        self.full_circle = full_circle
        self.psi_frozen = None
        self.w_frozen = None                 # monotone shock weight while the limiter is frozen (_monotone_weight)
        self.last_limited = 0           # cells whose implicit update was scaled down (Numerics.update_limit)
        self.last_positivity = 0
        self.boundary_flux = None       # (n_vars, B) flux x flux area of the last residual evaluation
        self.source = None              # optional (n_vars, C) source integrated over each cell (MMS); None = none
        self.kernels, self.backend, self.backend_note = None, compute.NUMPY, ""
        self._choose_backend()
        self.mu_t = None                # turbulent viscosity per cell [Pa s] (set by the turbulence model), or None
        self.turbulence = None          # the turbulence model (euler/turbulence.py), or None
        self._setup_walls()
        if self.viscous is not None:
            self._setup_viscous()

    # ---- no-slip walls and the viscous terms (euler/viscous.py) -------------------------------------

    def _setup_walls(self):
        """Boundary-local indices of the no-slip wall faces and their wall temperature (NaN = adiabatic)."""
        wall, T_wall, U_wall = [], [], []
        for _name, bc, local, _info in self.patches:
            if bc.type == "no_slip_wall":
                wall.append(local)
                U_wall.append(np.full(len(local), float(bc.values.get("u_wall", 0.0))))
                iso = bc.values.get("thermal") == "Isothermal"
                T_wall.append(np.full(len(local), float(bc.values.get("T_wall", 300.0)) if iso else np.nan))
        self.wall_local = np.concatenate(wall) if wall else np.zeros(0, dtype=np.int64)
        self.wall_T = np.concatenate(T_wall) if T_wall else np.zeros(0)
        self.wall_u = np.concatenate(U_wall) if U_wall else np.zeros(0)      # x velocity of a sliding wall [m/s]
        nB = self.geom.n_boundary
        self.wall_u_face = np.zeros(nB)                 # the same per boundary face (0 elsewhere)
        self.wall_u_face[self.wall_local] = self.wall_u
        self.wall_T_face = np.full(nB, np.nan)          # isothermal wall temperature per boundary face (NaN elsewhere)
        self.wall_T_face[self.wall_local] = self.wall_T
        self.boundary_viscous_flux = None               # (n_vars, B) viscous flux x area of the last residual

    def wall_T_of(self, local, W):
        """Wall temperature [K] of boundary faces `local`: T_wall (isothermal) or the inside cell's T (adiabatic)."""
        T_in = W[-1, self.geom.boundary_owner[local]] / (W[0, self.geom.boundary_owner[local]] * self.gas.R)
        Tw = self.wall_T_face[local]
        return np.where(np.isnan(Tw), T_in, Tw)

    def _setup_viscous(self):
        from aeroflowsim.euler.viscous import ViscousOperator
        g = self.geom
        self.vop = ViscousOperator(g)
        self.heat_mask = np.ones(g.n_faces)
        adiabatic = self.wall_local[np.isnan(self.wall_T)]
        self.heat_mask[g.n_interior + adiabatic] = 0.0          # no heat flux through an adiabatic wall
        self.wall_face_mask = np.zeros(g.n_faces, dtype=bool)
        self.wall_face_mask[g.n_interior + self.wall_local] = True
        self.lam_visc = np.zeros(g.n_faces)                     # viscous spectral radius per face [m/s]
        self.last_viscous = None                                # face gradients etc. of the last residual
        self.cp = float(np.mean(self.gas.cp(300.0)))

    def _gradient_of(self, Xc, Xb):
        """Cell gradients (n, dim, C) of any cell values Xc (n, C) with boundary values Xb (n, B), with the solver's
        gradient operator (Numba kernel when in use)."""
        if self.kernels is None:
            return self.grad.gradient(Xc, Xb)
        from aeroflowsim.euler import kernels as kn
        K, g = self.kernels, self.geom
        X = np.ascontiguousarray(np.concatenate([Xc, Xb], axis=1))
        grad = np.empty((Xc.shape[0], g.dim, g.n_cells))
        if K.csr:
            kn.gradients_csr(X, K.indptr, K.indices, K.data, grad)
        else:
            kn.gradients(X, K.slot_other, K.coef_other, K.coef_self, grad)
        return grad

    def _face_mu_t(self):
        """Turbulent viscosity at the faces (mean of the two cells; walls 0; other boundaries the inside cell)."""
        g = self.geom
        if self.mu_t is None:
            return None
        out = np.empty(g.n_faces)
        out[:g.n_interior] = 0.5 * (self.mu_t[g.owner[:g.n_interior]] + self.mu_t[g.neighbour])
        out[g.n_interior:] = self.mu_t[g.boundary_owner]
        out[self.wall_face_mask] = 0.0
        return out

    def viscous_terms(self, W, Wb_face):
        """Viscous flux x area (n_vars, F) and the axisymmetric hoop-stress source per cell (n_vars, C) or None.
        Also keeps the face gradients for the wall fields and the turbulence model (self.last_viscous)."""
        g, vop, gas = self.geom, self.vop, self.gas
        dim = g.dim
        R = gas.R
        Xc = np.empty((dim + 1, g.n_cells))
        Xc[:dim] = W[1:-1]
        Xc[dim] = W[-1] / (W[0] * R)
        Xb = np.empty((dim + 1, g.n_boundary))
        Xb[:dim] = Wb_face[1:-1]
        Xb[dim] = Wb_face[-1] / (Wb_face[0] * R)
        grad = self._gradient_of(Xc, Xb)
        T_f = vop.face_mean(Xc[dim:], Xb[dim:])[0]
        mu_l = np.asarray(gas.mu(T_f), dtype=float)
        k_l = np.asarray(gas.k(T_f), dtype=float)
        mu_tf = self._face_mu_t()
        if mu_tf is not None:
            mu_f = mu_l + mu_tf
            k_f = k_l + self.cp * mu_tf / self.viscous.prandtl_t
        else:
            mu_f, k_f = mu_l, k_l
        if self.kernels is not None:
            from aeroflowsim.euler import kernels as kn
            GF = np.empty((dim + 1, dim, g.n_faces))
            XF = np.empty((dim + 1, g.n_faces))
            kn.viscous_face_gradients(np.ascontiguousarray(Xc), np.ascontiguousarray(Xb), grad, g.owner, g.neighbour,
                                      vop.d, vop.d_len2, GF, XF)
            FV = np.empty((dim + 2, g.n_faces))
            kn.viscous_face_fluxes(GF, XF, np.ascontiguousarray(mu_f), np.ascontiguousarray(k_f), self.heat_mask,
                                   self.kernels.normals, g.flux_areas, vop.face_r, bool(vop.axisymmetric), FV)
        else:
            FV = vop.fluxes(Xc, Xb, grad, mu_f, k_f, self.heat_mask)
        self.last_viscous = {"Xc": Xc, "Xb": Xb, "grad": grad, "mu_f": mu_f, "k_f": k_f}
        source = None
        if vop.axisymmetric:
            mu_c = np.asarray(gas.mu(Xc[dim]), dtype=float)
            if self.mu_t is not None:
                mu_c = mu_c + self.mu_t
            tau = vop.hoop_source(Xc, grad, mu_c)
            source = np.zeros((dim + 2, g.n_cells))
            source[2] = -tau * g.geometric_source[1]          # r-momentum: + (p - tau_thth) A; p is done separately
        return FV, source

    def viscous_spectral_radius(self, W):
        """lambda_v per face [m/s] (viscous.py) from the cell states (face means; boundary: the inside cell)."""
        g = self.geom
        T = W[-1] / (W[0] * self.gas.R)
        Xc = np.vstack([W[0], T])
        Xb = Xc[:, g.boundary_owner]
        rho_f, T_f = self.vop.face_mean(Xc, Xb)
        mu = np.asarray(self.gas.mu(T_f), dtype=float)
        k = np.asarray(self.gas.k(T_f), dtype=float)
        mu_tf = self._face_mu_t()
        if mu_tf is not None:
            mu = mu + mu_tf
            k = k + self.cp * mu_tf / self.viscous.prandtl_t
        gamma = float(np.mean(self.gas.gamma(300.0)))
        fac = np.maximum(4.0 / 3.0 * mu, gamma * k / self.cp)
        return fac / rho_f / self.vop.dn

    # ---- Numba kernels or NumPy (aeroflowsim/compute.py) -------------------------------------------

    def _choose_backend(self):
        """Use the Numba kernels (euler/kernels.py) unless the NumPy reference path is asked for or must run."""
        if compute.backend() == compute.NUMPY:
            return
        from aeroflowsim.euler import kernels           # imports Numba (first solver only)
        if kernels.numba is None:
            self.backend_note = (f"Numba could not be loaded ({kernels.NUMBA_ERROR}), so the plain NumPy solver runs "
                                 "(10-30 x slower, same results).")
            return
        self.kernels = kernels.prepare(self)
        if self.kernels is None:
            self.backend_note = (f"The gas model {type(self.gas).__name__} has no Numba kernels yet, so the plain "
                                 "NumPy solver runs (slower, same results).")
            return
        self.backend = compute.NUMBA

    def _primitive(self, U):
        """conserved_to_primitive, with the Numba kernel when it is in use."""
        if self.kernels is None:
            return conserved_to_primitive(U, self.gas)
        from aeroflowsim.euler.kernels import primitive
        W = np.empty_like(U)
        primitive(U, self.kernels.R, self.kernels.cv, W)
        return W

    # ---- boundary ghost states ---------------------------------------------------------------------

    def ghosts(self, Wb):
        """Ghost states (n_vars, B) of every boundary face from the inside states Wb (n_vars, B)."""
        out = np.empty_like(Wb)
        for _name, bc, local, info in self.patches:
            out[:, local] = ghost_state(bc, Wb[:, local], self.boundary_normals[local], self.gas, info)
        return out

    # ---- the residual ------------------------------------------------------------------------------

    def residual(self, U, second_order=True, W=None):
        """dU/dt (n_vars, C) and the primitive state W used."""
        if self.kernels is not None:
            return self._residual_numba(U, second_order, W)
        g, nI = self.geom, self.geom.n_interior
        if W is None:
            W = conserved_to_primitive(U, self.gas)
        own, nb = g.owner, g.neighbour
        Wb_in = W[:, g.boundary_owner]
        ghost_c = self.ghosts(Wb_in)                         # first-order ghosts
        Wb_face = self.boundary_face_values(Wb_in, ghost_c)  # boundary value at the face centre

        if second_order:
            grad = self.grad.gradient(W, Wb_face)            # (n_vars, dim, C)
            dW = g.change_to_faces(grad)                     # unlimited changes to the faces (n_vars, C, k)
            psi = limiter_factors(g, grad, W, Wb_face, self.numerics.limiter, self.numerics.venkat_k,
                                  self.L_ref, self.scales, delta=dW)
            if self.psi_frozen is not None:
                # monotone freeze: a frozen limiter may only fall (never chatter up and down) and is never less
                # limited than the live one, so the reconstruction stays bounded (theory manual 13c)
                np.minimum(self.psi_frozen, psi, out=self.psi_frozen)
                psi = self.psi_frozen
            self.last_psi = psi
            dW *= psi[:, :, None]
            WL = W[:, own] + dW[:, own, g.owner_slot]
            WR_int = W[:, nb] + dW[:, nb, g.neighbour_slot]
            WR_b = self.ghosts(WL[:, nI:])
            WR = np.concatenate([WR_int, WR_b], axis=1)
            # Positivity: a face whose reconstructed states are not physical falls back to first order.
            bad = ~(is_physical(WL) & is_physical(WR))
            self.last_positivity = int(np.count_nonzero(bad))
            if self.last_positivity:
                first_R = np.concatenate([W[:, nb], ghost_c], axis=1)
                WL[:, bad] = W[:, own[bad]]
                WR[:, bad] = first_R[:, bad]
        else:
            self.last_positivity = 0
            WL = W[:, own]
            WR = np.concatenate([W[:, nb], ghost_c], axis=1)

        weight = self._shock_weight(W, ghost_c) if self.numerics.carbuncle_fix else None
        if weight is not None and second_order:
            weight = self._monotone_weight(weight)
        F = hybrid_flux(WL, WR, g.normals, self.gas, weight)
        FA = F * g.flux_areas
        self.face_mass_flux = FA[0].copy()                   # [kg/s per radian or per m]: turbulence convection
        v_source = None
        if self.viscous is not None:
            FV, v_source = self.viscous_terms(W, Wb_face)
            FA = FA - FV                                     # Navier-Stokes: inviscid minus viscous flux
            self.boundary_viscous_flux = FV[:, nI:]
        self.boundary_flux = FA[:, nI:]
        self.face_flux = FA                                  # every face (a reference; zone interfaces read it)
        R = g.sum_over_faces(FA)
        R[1:-1] -= W[-1] * g.geometric_source               # well-balanced pressure term (see docstring)
        if self.source is not None:
            R -= self.source                                 # extra cell sources (MMS verification)
        if v_source is not None:
            R -= v_source                                    # axisymmetric hoop stress
        return -R / g.volumes, W

    def _residual_numba(self, U, second_order, W):
        """The same residual as residual(), with the Numba kernels (euler/kernels.py). The ghost states stay
        NumPy: they touch the boundary faces only (a few percent of all faces)."""
        from aeroflowsim.euler import kernels as kn
        g, nI, K = self.geom, self.geom.n_interior, self.kernels
        if W is None:
            W = self._primitive(U)
        Wb_in = W[:, g.boundary_owner]
        ghost_c = np.ascontiguousarray(self.ghosts(Wb_in))                  # first-order ghosts
        Wb_face = np.ascontiguousarray(self.boundary_face_values(Wb_in, ghost_c))
        psi = K.psi
        if second_order:
            K.X[:, :g.n_cells] = W
            K.X[:, g.n_cells:] = Wb_face
            if K.csr:
                kn.gradients_csr(K.X, K.indptr, K.indices, K.data, K.grad)
            else:
                kn.gradients(K.X, K.slot_other, K.coef_other, K.coef_self, K.grad)
            code = {VENKATAKRISHNAN: kn.VENKAT_CODE, BARTH_JESPERSEN: kn.BARTH_CODE}.get(self.numerics.limiter,
                                                                                     kn.NONE_CODE)
            if code == kn.VENKAT_CODE:
                self._limiter_size(W, K.size)
            kn.limiter(code, W, K.X, K.grad, K.slot_other, K.slot_used, K.slot_offset, g.cell_size,
                       float(self.numerics.venkat_k), float(self.L_ref), K.size, psi)
            if self.psi_frozen is not None:
                np.minimum(self.psi_frozen, psi, out=self.psi_frozen)    # monotone freeze (as the NumPy path)
                psi = self.psi_frozen
            self.last_psi = psi
        kn.reconstruct(W, K.grad, psi, g.owner, g.neighbour, g.owner_slot, g.neighbour_slot, K.slot_offset,
                       bool(second_order), K.WL, K.WR)
        K.WR[:, nI:] = self.ghosts(K.WL[:, nI:]) if second_order else ghost_c
        use_weight = bool(self.numerics.carbuncle_fix)
        if use_weight:
            kn.shock_weight(W, ghost_c, g.owner, g.neighbour, K.normals, K.slot_face, K.s_face, K.s_cell, K.weight)
            if second_order:
                K.weight[:] = self._monotone_weight(K.weight)
        kn.fluxes(K.WL, K.WR, W, ghost_c, g.owner, g.neighbour, K.normals, g.flux_areas, K.weight, use_weight,
                  bool(second_order), K.R, K.cv, K.gamma, K.FA, K.bad)
        self.last_positivity = int(np.count_nonzero(K.bad))
        self.face_mass_flux = K.FA[0].copy()
        source = self.source
        if self.viscous is not None:
            FV, v_source = self.viscous_terms(W, Wb_face)
            K.FA -= FV                                      # Navier-Stokes: inviscid minus viscous flux
            self.boundary_viscous_flux = FV[:, nI:].copy()
            if v_source is not None:
                source = v_source if source is None else source + v_source
        self.boundary_flux = K.FA[:, nI:].copy()          # a copy: the buffer is reused by the next stage
        self.face_flux = K.FA                             # every face (the buffer; zone interfaces copy from it)
        use_source = source is not None
        source = np.ascontiguousarray(source) if use_source else K.no_source
        dUdt = np.empty_like(W)
        kn.face_sums(K.FA, W, K.slot_face, K.slot_sign, K.geometric_source, source, use_source,
                     g.volumes, dUdt)
        return dUdt, W

    def _limiter_size(self, W, size):
        """The scale of each variable in each cell for Venkatakrishnan's eps (as limiters.limiter_factors)."""
        if self.scales is None:
            size[:] = np.maximum(np.abs(W).max(axis=1), 1e-30)[:, None]
        else:
            size[:] = self.scales[:, None]
        if W.shape[0] > 2:
            size[0], size[-1] = np.abs(W[0]), np.abs(W[-1])

    def _lusgs(self, U, W, dUdt, dt):
        """dU of one implicit LU-SGS step (kernels.lusgs: first-order Rusanov operator, local time steps).
        The right-hand side is the full second-order residual, so the converged solution is that of the
        explicit schemes; only the path to it changes."""
        from aeroflowsim.euler import kernels as kn
        g, b = self.geom, _lusgs_buffers(self)
        if self.kernels is not None:
            R, gamma, cv = self.kernels.R, self.kernels.gamma, self.kernels.cv
        else:
            R, gamma, cv = float(self.gas.R), float(self.gas.gamma(300.0)), float(self.gas.cv(300.0))
        lam_visc = self.lam_visc if self.viscous is not None else b["no_visc"]
        kn.lusgs(np.ascontiguousarray(U), np.ascontiguousarray(W), np.ascontiguousarray(dUdt), g.volumes, dt,
                 b["slot_face"], b["slot_sign"], b["slot_other"], b["normals"], g.flux_areas, b["source_size"], R, gamma, cv,
                 LUSGS_OMEGA, b["lam"], b["D"], b["work"], b["dU"], np.ascontiguousarray(lam_visc))
        return b["dU"].copy()

    def _limit_update(self, U, dU, limit):
        """Per-cell positivity guard of an implicit update (SU2's local under-relaxation): where the step would change
        rho, E or p of a cell by more than `limit` of its value (or make them negative), that cell's whole update is
        scaled down so the largest relative change is `limit`. Counted in self.last_limited. Where no cell exceeds the
        limit the update is unchanged (factor exactly 1). The steady solution does not depend on it (dU -> 0)."""
        W_old = self._primitive(U)
        W_new = self._primitive(U + dU)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.maximum(np.abs(dU[0]) / U[0], np.abs(dU[-1]) / U[-1])
            ratio = np.maximum(ratio, np.where(W_new[-1] > 0.0, np.abs(W_new[-1] - W_old[-1]) / W_old[-1], np.inf))
        over = ratio > limit
        self.last_limited = int(np.count_nonzero(over))
        if not self.last_limited:
            return dU
        factor = np.where(over, limit / np.where(over, ratio, 1.0), 1.0)
        for _ in range(40):            # p is not linear in U: halve until p changes by at most `limit` too
            p = self._primitive(U + dU * factor)[-1]
            bad = over & ~(np.abs(p - W_old[-1]) <= limit * W_old[-1] * (1.0 + 1e-12))
            if not bad.any():
                break
            factor = np.where(bad, 0.5 * factor, factor)
        return dU * factor

    def boundary_face_values(self, Wb_in, ghost_c):
        """Value at each boundary face centre for the gradients: the mean of inside and ghost state.
        No-slip walls: the wall velocity (zero) and, at an isothermal wall, the density of the wall temperature at the
        inside pressure. (The MMS verification overrides this with the exact solution.)"""
        out = 0.5 * (Wb_in + ghost_c)
        if len(self.wall_local):
            w = self.wall_local
            out[1:-1, w] = 0.0
            out[1, w] = self.wall_u
            out[-1, w] = Wb_in[-1, w]
            out[0, w] = Wb_in[0, w]
            iso = ~np.isnan(self.wall_T)
            if iso.any():
                out[0, w[iso]] = Wb_in[-1, w[iso]] / (self.gas.R * self.wall_T[iso])
        return out

    def _monotone_weight(self, weight):
        """Once the limiter is frozen, the HLLE blend weight is frozen the same way: it may only rise.

        The sensor's compression test (pressure rises in the flow direction) flips with the sign of a tiny normal
        velocity near a stagnation point, so the weight of a few faces at the bow shock jumped between 0 and 0.7 for
        ever and kept the residual from converging (theory manual 13c). Rising only, each face can only move towards
        the more dissipative HLLE flux, and it settles."""
        if self.psi_frozen is None:
            self.w_frozen = None
            return weight
        if self.w_frozen is None or self.w_frozen.shape != weight.shape:
            self.w_frozen = np.array(weight, dtype=float)
        else:
            np.maximum(self.w_frozen, weight, out=self.w_frozen)
        return self.w_frozen

    def _shock_weight(self, W, ghost_c):
        """HLLE blend weight per face from a pressure-jump sensor (flux.py, carbuncle fix).

        Face jump s_f = |p_R - p_L| / min(p_L, p_R) with cell (first-order) pressures, counted only where the
        pressure RISES in the direction of the flow through the face (a compression: a shock); a strong
        expansion (e.g. round a sharp nozzle throat) keeps pure HLLC. Cell sensor = largest s_f over its faces;
        face weight from the larger cell sensor of its two cells: a band about two cells wide on each side of
        a strong shock.
        """
        g = self.geom
        p = W[-1]
        W_other = np.concatenate([W[:, g.neighbour], ghost_c], axis=1)
        p_other = W_other[-1]
        p_own = p[g.owner]
        un = 0.5 * (normal_velocity(W[:, g.owner], g.normals) + normal_velocity(W_other, g.normals))  # [m/s]
        compression = (p_other - p_own) * un > 0.0     # flow from the low to the high pressure side
        s_face = np.where(compression, np.abs(p_other - p_own) / np.minimum(p_own, p_other), 0.0)
        s_cell = np.where(g.slot_used, s_face[np.maximum(g.slot_face, 0)], 0.0).max(axis=1)
        s = s_cell[g.owner].copy()
        s[:g.n_interior] = np.maximum(s[:g.n_interior], s_cell[g.neighbour])
        w = blend_weight(s)
        return w if np.any(w > 0.0) else None

    # ---- time steps --------------------------------------------------------------------------------

    def time_steps(self, W, cfl):
        """Stable time step of every cell [s] (local time stepping; take the minimum for a global step).
        Viscous runs: dt_i = CFL V_i / (Lambda_c + sum_f lambda_v,f A_f) (viscous.py)."""
        dt = self._convective_time_steps(W, cfl)
        if self.viscous is None:
            return dt
        g = self.geom
        self.lam_visc = self.viscous_spectral_radius(W)
        lam_v = np.abs(g.scatter) @ (self.lam_visc * g.planar_areas)       # [m³/s]
        return cfl * g.planar_volumes / (cfl * g.planar_volumes / dt + lam_v)

    def _convective_time_steps(self, W, cfl):
        g = self.geom
        if self.kernels is not None:
            from aeroflowsim.euler.kernels import time_steps
            dt = np.empty(g.n_cells)
            time_steps(W, g.slot_normal_by_axis, g.slot_planar_area, g.planar_volumes, float(cfl), self.kernels.R,
                       self.kernels.gamma, dt)
            return dt
        c = sound_speed(W, self.gas)                                     # [m/s]
        un = W[1][:, None] * g.slot_normal_by_axis[0]
        for k in range(1, g.dim):
            un += W[1 + k][:, None] * g.slot_normal_by_axis[k]
        un = np.abs(un)                                                  # |u_i . n_f| [m/s]
        lam = 0.5 * np.sum((un + c[:, None]) * g.slot_planar_area, axis=1)   # [m³/s]
        return cfl * g.planar_volumes / lam

    # ---- the loop ----------------------------------------------------------------------------------

    def solve(self, W0, progress=None, monitor=None, monitor_scales=None, converge_on=(), continuation=None,
              monitor_rules=None, recorder=None):
        """March from the primitive state W0 (n_vars, C) and return a SolveResult.

        continuation: a Continuation of an earlier run whose final state is W0. The iterations are then numbered
            on from it (iteration 159 after 158), its residual and monitor histories are carried on (so the
            convergence criteria see the whole run), the residuals keep its normalisation and a limiter it had
            frozen stays frozen. Maximum iterations counts the whole run.

        progress(iteration, residual, info): called every iteration. If it returns True (the user pressed Stop),
            the run ends cleanly after this iteration with status "stopped" and the flow of that moment.
        monitor(solver, W) -> {name: value}: monitors recorded every iteration (mass flows, forces, ...),
            from the state W at the start of the iteration and its boundary fluxes (solver.stage0_boundary_flux).
        converge_on: names of the monitors that must settle for steady convergence;
        monitor_scales: {name: scale} so a monitor near zero (e.g. Cl at zero incidence) is judged against
        a sensible size instead of its own tiny value.
        monitor_rules: {name: (tolerance, window)} for monitors with their own rule (the project's report
        definitions used as convergence criteria); the others use the Numerics' monitor tolerance and window.
        recorder: a post.animation.FrameRecorder that keeps frames of the flow for playback, or None. It gets the
        initial state (fresh runs), every accepted state it asks for and the final state; it never changes the run.
        """
        num = self.numerics
        n_threads = 1
        if self.kernels is not None:
            from aeroflowsim.euler import kernels as kn
            kn.set_threads(compute.threads())
            n_threads = kn.get_threads()
        t_start = time.perf_counter()
        n_vars = W0.shape[0]
        U = primitive_to_conserved(W0, self.gas)
        cfl = num.cfl
        good_U, good_it, good_t = U.copy(), 0, 0.0
        res_hist, norm = [], None
        mon_hist = {}
        positivity_total = cfl_reductions = limited_total = 0
        status, message = MAX_ITERATIONS, ""
        t_phys = 0.0
        it = 0
        frozen_at = None
        failed_at = None
        lowest, lowest_it = math.inf, 0          # lowest residual so far and its iteration (stall detection)
        self.psi_frozen = None
        turb = self.turbulence
        good_Q = None if turb is None else turb.Q.copy()
        if continuation is not None and continuation.iterations == 0 and continuation.norm is not None:
            norm = np.asarray(continuation.norm, dtype=float)     # interpolated start: the earlier run's scale
        if continuation is not None and continuation.iterations > 0:
            it = good_it = int(continuation.iterations)
            res_hist = [np.asarray(r, dtype=float) for r in continuation.residuals][:it]
            mon_hist = {k: [float(v) for v in values][:it] for k, values in continuation.monitors.items()}
            if continuation.norm is not None:
                norm = np.asarray(continuation.norm, dtype=float)
            if res_hist:
                levels = np.array([r.max() for r in res_hist])
                lowest_it = int(np.argmin(levels)) + 1
                lowest = float(levels[lowest_it - 1])
            if continuation.cfl and num.time_scheme == LUSGS:
                cfl = min(float(continuation.cfl), num.cfl_max)
            psi = continuation.limiter
            if psi is not None and np.shape(psi) == (n_vars, self.geom.n_cells):
                self.psi_frozen = np.asarray(psi, dtype=float).copy()
                frozen_at = continuation.limiter_frozen_at
        steady = num.end_time is None
        if not steady:
            num.local_time_stepping = False
        implicit = num.time_scheme == LUSGS and steady       # LU-SGS is for steady runs (local time steps)
        cfl_scale = 1.0                                       # implicit: halved by every CFL back-off
        if recorder is not None and it == 0:
            recorder.add(0, 0.0, W0)                          # the initial state is the first frame
        stall_orders, stall_iterations = ((STALL_ORDERS_IMPLICIT, STALL_ITERATIONS_IMPLICIT) if implicit
                                          else (STALL_ORDERS, STALL_ITERATIONS))
        with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
            while it < num.max_iterations:
                second = num.order == 2 and it >= num.first_order_iterations
                W = self._primitive(U)
                dt = self.time_steps(W, cfl)
                if not num.local_time_stepping:
                    dt_glob = float(np.min(dt))
                    if not steady:
                        dt_glob = min(dt_glob, num.end_time - t_phys)
                    dt = np.full_like(dt, dt_glob)
                U_new, R0 = self._step(U, W, dt, second)
                W_new = self._primitive(U_new)
                if not (np.all(np.isfinite(R0)) and np.all(is_physical(W_new))):
                    bad = np.flatnonzero(~is_physical(W_new) | ~np.isfinite(R0).all(axis=0))
                    if len(bad):
                        failed_at = tuple(float(v) for v in self.geom.cell_centres[bad[0]])
                    if cfl_reductions >= MAX_CFL_REDUCTIONS:
                        status = DIVERGED
                        message = (f"The solution became unphysical (negative density or pressure, or NaN) at "
                                   f"iteration {it + 1}, even after {cfl_reductions} CFL reductions.")
                        U = good_U
                        break
                    cfl_reductions += 1
                    cfl *= 0.5
                    cfl_scale *= 0.5
                    U = good_U.copy()
                    if turb is not None:
                        turb.Q = good_Q.copy()
                        del turb.history[good_it - (continuation.iterations if continuation else 0):]
                        self.mu_t = turb.eddy_viscosity(self._primitive(U), turb.Q, None) if \
                            self.last_viscous is not None else None
                    del res_hist[good_it:]
                    for v in mon_hist.values():
                        del v[good_it:]
                    it, t_phys = good_it, good_t
                    if recorder is not None:
                        recorder.rewind(good_it)
                    self.psi_frozen = None
                    continue
                U = U_new
                it += 1
                turb_level = 0.0
                if turb is not None:
                    # loosely coupled: one implicit step of the turbulence equations with the state and mass fluxes of
                    # this iteration's residual (euler/turbulence.py)
                    turb_level = turb.step(W, dt, self.stage0_mass_flux)
                positivity_total += self.last_positivity
                limited_total += self.last_limited
                if not steady:
                    t_phys += float(dt[0])
                if recorder is not None and recorder.due(it):
                    recorder.add(it, t_phys, W_new)
                rms = np.sqrt(np.mean(R0**2, axis=1))                   # per equation
                if it <= NORM_ITERATIONS:
                    norm = rms if norm is None else np.maximum(norm, rms)
                    if n_vars == 5:
                        # 3D: a momentum component that is zero by symmetry (z in a flow that is really 2D, or a body
                        # of revolution at zero incidence) starts at round-off, and normalised by it its residual could
                        # never drop. Each momentum norm is at least 1e-3 x the largest one. (2D: unchanged.)
                        norm[1:4] = np.maximum(norm[1:4], 1e-3 * norm[1:4].max())
                res = rms / np.where(norm > 0.0, norm, 1.0)
                res_hist.append(res)
                values = monitor(self, W) if monitor is not None else {}
                for k, v in values.items():
                    mon_hist.setdefault(k, []).append(float(v))
                level = max(float(res.max()), turb_level if it > NORM_ITERATIONS else 0.0)
                if implicit and it > NORM_ITERATIONS:
                    # CFL ramp by "switched evolution relaxation" (SER, Mulder & van Leer 1985): the CFL number follows
                    # the residual, CFL = CFL_0 (residual)^-SER_EXPONENT, up to cfl_max: it falls again if the residual rises.
                    # After an unphysical step (back-off above) cfl_scale halves, so the ramp restarts lower.
                    cfl = min(num.cfl_max, cfl_scale * num.cfl * min(level, 1.0) ** (-SER_EXPONENT))
                if level < lowest:
                    lowest, lowest_it = level, it
                # Freeze the limiter when the residual has dropped the set number of orders, or - after at least
                # STALL_ORDERS - when it has made no new lowest value for STALL_ITERATIONS (limiter "chatter": tiny
                # changes of psi in a few cells keep an oscillation alive). A run that keeps converging never meets
                # the second condition, so its result is exactly what the first one alone gives.
                if (num.freeze_limiter_orders > 0.0 and self.psi_frozen is None and second
                        and (level <= 10.0 ** (-num.freeze_limiter_orders)
                             or (lowest <= 10.0 ** (-stall_orders) and it - lowest_it >= stall_iterations))):
                    self.psi_frozen = self.last_psi.copy()
                    frozen_at = it
                if progress is not None and progress(it, level, {"residuals": res, "monitors": values,
                                                                 "positivity": self.last_positivity, "cfl": cfl,
                                                                 # for the autosave (setup.solve): the state now and
                                                                 # the histories so far (references, no copies)
                                                                 "U": U, "residual_history": res_hist,
                                                                 "monitor_history": mon_hist, "norm": norm}):
                    status = STOPPED                     # the user pressed Stop: keep the flow as it is now
                    message = f"Stopped by the user after {it:,} iterations."
                    break
                if it % CHECKPOINT_EVERY == 0:
                    good_U, good_it, good_t = U.copy(), it, t_phys
                    if turb is not None:
                        good_Q = turb.Q.copy()
                if not steady:
                    if t_phys >= num.end_time * (1.0 - 1e-12):
                        status = END_TIME
                        break
                elif (it > NORM_ITERATIONS
                      and level <= 10.0 ** (-(num.monitors_only_drop if num.monitors_only else num.residual_drop))
                      and _settled(mon_hist, converge_on, monitor_scales or {}, num, monitor_rules or {})):
                    status = CONVERGED
                    break
        W = conserved_to_primitive(U, self.gas)
        self.animation = recorder.animation(it, t_phys, W) if recorder is not None else None
        residuals = np.array(res_hist) if res_hist else np.zeros((0, n_vars))
        return SolveResult(W=W, status=status, iterations=it, residuals=residuals,
                           monitors={k: np.array(v) for k, v in mon_hist.items()},
                           positivity_events=positivity_total, positivity_last=self.last_positivity,
                           cfl_reductions=cfl_reductions, cfl_final=cfl,
                           wall_time_s=time.perf_counter() - t_start, time=t_phys, limiter_frozen_at=frozen_at,
                           diverged_at=failed_at, message=message, norm=norm, limiter=self.psi_frozen,
                           first_iteration=(continuation.iterations if continuation is not None else 0) + 1,
                           backend=self.backend, threads=n_threads, limited_updates=limited_total)

    def _step(self, U, W, dt, second):
        """One multistage step; returns (new U, residual dU/dt of the first stage)."""
        R0, _ = self.residual(U, second, W)
        self.stage0_boundary_flux = self.boundary_flux     # fluxes of the state W, for the monitors
        self.stage0_viscous_flux = self.boundary_viscous_flux
        self.stage0_viscous = self.last_viscous if self.viscous is not None else None
        self.stage0_mass_flux = self.face_mass_flux
        if self.numerics.time_scheme == LUSGS and self.numerics.end_time is None:
            dU = self._lusgs(U, W, R0, dt)
            if self.numerics.update_limit > 0.0:
                dU = self._limit_update(U, dU, self.numerics.update_limit)
            return U + dU, R0
        if self.numerics.time_scheme == SSP_RK3:
            U1 = U + dt * R0
            U2 = 0.75 * U + 0.25 * (U1 + dt * self.residual(U1, second)[0])
            return U / 3.0 + 2.0 / 3.0 * (U2 + dt * self.residual(U2, second)[0]), R0
        Uk = U + 0.25 * dt * R0
        for alpha in (1.0 / 3.0, 0.5, 1.0):
            Uk = U + alpha * dt * self.residual(Uk, second)[0]
        return Uk, R0


def _lusgs_buffers(solver):
    """Work arrays of the LU-SGS sweeps (allocated once per solver)."""
    buf = getattr(solver, "_lusgs_buf", None)
    if buf is None:
        g, nv = solver.geom, solver.geom.dim + 2
        buf = solver._lusgs_buf = {"lam": np.empty(g.n_faces), "D": np.empty(g.n_cells), "work": np.empty(nv),
                                   "no_visc": np.zeros(g.n_faces),
                                   "dU": np.empty((nv, g.n_cells)),
                                   "slot_face": np.ascontiguousarray(g.slot_face),
                                   "slot_sign": np.ascontiguousarray(g.slot_sign),
                                   "slot_other": np.ascontiguousarray(g.slot_other),
                                   "normals": np.ascontiguousarray(g.normals),
                                   # |G_i| of the axisymmetric pressure source (zero on planar meshes)
                                   "source_size": (np.ascontiguousarray(np.abs(g.geometric_source[1]))
                                                   if g.axisymmetric else np.zeros(g.n_cells))}
    return buf


def _settled(history, names, scales, num, rules=None) -> bool:
    """True if every named monitor changed less than the tolerance over the last window (its own rule if given)."""
    for name in names:
        values = history.get(name)
        if values is None:
            continue
        tol, n = (rules or {}).get(name, (num.monitor_tolerance, num.monitor_window))
        if len(values) < n:
            return False
        window = np.asarray(values[-n:])
        if not np.all(np.isfinite(window)):
            return False
        size = max(abs(float(window.mean())), scales.get(name, 0.0), 1e-300)
        if (window.max() - window.min()) > tol * size:
            return False
    return True


def boundary_mass_flow(solver, patch_name):
    """Mass flow OUT through a patch [kg/s] (axisymmetric: full circle; planar: per metre of depth)."""
    for name, _bc, local, _info in solver.patches:
        if name == patch_name:
            return float(solver.stage0_boundary_flux[0, local].sum()) * solver.full_circle
    raise KeyError(patch_name)


__all__ = ["Numerics", "EulerSolver", "SolveResult", "Continuation", "boundary_mass_flow", "normal_velocity",
           "SSP_RK3", "JAMESON_RK4", "LUSGS", "TIME_SCHEMES"]
