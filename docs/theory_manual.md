# AeroFlowSim theory manual

This manual explains the equations and numerical methods inside AeroFlowSim, at the level of a
final-year aerospace engineering student. Every section ends with **In the code**: where the
equations live, so you can read the two side by side. SI units throughout.

Contents

1. [Governing equations: the Euler equations](#1-governing-equations-the-euler-equations)
2. [The finite volume method](#2-the-finite-volume-method)
3. [The HLLC approximate Riemann solver](#3-the-hllc-approximate-riemann-solver)
4. [MUSCL reconstruction with the minmod limiter](#4-muscl-reconstruction-with-the-minmod-limiter)
5. [Time integration: SSP-RK2, CFL and local time stepping](#5-time-integration-ssp-rk2-cfl-and-local-time-stepping)
6. [Quasi-1D nozzle flow](#6-quasi-1d-nozzle-flow)
7. [The face-based mesh](#7-the-face-based-mesh)
8. [Mesh generation: structured nozzle, Gmsh, inflation layers](#8-mesh-generation-structured-nozzle-gmsh-inflation-layers)
9. [Geometry: rounded throat and the shape library](#9-geometry-rounded-throat-and-the-shape-library)
10. [Reproducibility: projects, fingerprints and background runs](#10-reproducibility-projects-fingerprints-and-background-runs)
11. [Gas models](#11-gas-models)
12. [The 2D / axisymmetric Euler solver](#12-the-2d--axisymmetric-euler-solver)
13. [Verification, post-processing and the new validation cases](#13-verification-post-processing-and-the-new-validation-cases-post-processing-and-alpha-release-stage)
14. [New shapes, nozzle contours and intakes](#14-new-shapes-nozzle-contours-and-intakes-shapes-grids-and-mesh-import-stage-part-1)
15. [The optional assistant: it assists, it never replaces physics](#15-the-optional-assistant-it-assists-it-never-replaces-physics)
16. [References](#16-references)

---

## 1. Governing equations: the Euler equations

For an inviscid, non-heat-conducting ideal gas, conservation of mass, momentum and energy in a
fixed control volume $V$ with surface $S$ and outward unit normal $\mathbf{n}$ reads

$$
\frac{d}{dt}\int_V \mathbf{U}\,dV + \oint_S \mathbf{F}(\mathbf{U})\cdot\mathbf{n}\,dS = 0 ,
$$

with the conserved variables and the flux normal to the surface

$$
\mathbf{U} = \begin{pmatrix}\rho\\ \rho\mathbf{u}\\ E\end{pmatrix},\qquad
\mathbf{F}\cdot\mathbf{n} = \begin{pmatrix}\rho u_n\\ \rho\mathbf{u}\,u_n + p\,\mathbf{n}\\ (E+p)\,u_n\end{pmatrix},\qquad
u_n = \mathbf{u}\cdot\mathbf{n}.
$$

$E$ is the total energy per unit volume, and the ideal-gas equation of state closes the system:

$$
E = \frac{p}{\gamma-1} + \tfrac12\rho|\mathbf{u}|^2,\qquad p = \rho R T,\qquad c = \sqrt{\gamma p/\rho}.
$$

In 1D ($\mathbf{u} = u$, $\mathbf{n} = \pm 1$) this becomes $\partial_t \mathbf{U} + \partial_x \mathbf{F} = 0$ with
$\mathbf{U} = [\rho, \rho u, E]$ and $\mathbf{F} = [\rho u, \rho u^2 + p, u(E+p)]$.

The **integral form** above is the one AeroFlowSim discretises. It remains valid across shocks,
where the differential form does not, which is why finite volume methods capture shocks correctly.

**In the code:** `aeroflowsim/euler1d.py` (`euler_flux`, `primitive_to_conserved`,
`conserved_to_primitive`, `sound_speed`).

---

## 2. The finite volume method

Split the domain into cells $i$ of volume $V_i$. Define the **cell average**
$\mathbf{U}_i = \frac{1}{V_i}\int_{V_i}\mathbf{U}\,dV$. The surface of each cell is made of flat
**faces** $f$ with area $A_f$ and unit normal $\mathbf{n}_f$. Applying the integral law to one cell,
and approximating the flux as constant over each face, gives the **semi-discrete** equation

$$
V_i\frac{d\mathbf{U}_i}{dt} = -\sum_{f\in\text{faces}(i)} \hat{\mathbf{F}}_f\,A_f \;\; (\pm 1),
$$

where $\hat{\mathbf{F}}_f$ is the **numerical flux** through face $f$ in the direction of its normal,
and the sign is $+$ when the normal points out of cell $i$ (cell $i$ is the face's *owner*) and $-$
when it points in (cell $i$ is the *neighbour*).

The key property: **each face flux is added to one cell and subtracted from the other**. What leaves
one cell enters its neighbour exactly, so mass, momentum and energy are conserved to round-off,
whatever the mesh. This is why a solver can loop over faces:

```
for every face f:
    F = numerical_flux(left state, right state, normal of f)
    residual[owner(f)]     -= F * A_f
    residual[neighbour(f)] += F * A_f     (interior faces only)
```

The same loop works in 1D, 2D, axisymmetric and 3D; only the face areas and volumes change
(Section 7). Boundary faces have only an owner; the boundary condition provides the outside state.

**Accuracy.** With constant states in each cell the method is first-order accurate in space. Section
4 makes it second-order by reconstructing linear profiles inside each cell.

**In the code:** 1D: `flux_divergence` in `aeroflowsim/euler1d.py`, $-(F_{i+1/2} - F_{i-1/2})/\Delta x$.
Quasi-1D: `quasi1d_rhs` in `aeroflowsim/quasi1d.py`. The face-based form for 2D/3D: `aeroflowsim/euler/solver.py`
(Section 12) on the mesh of Section 7.

---

## 3. The HLLC approximate Riemann solver

At a face we know a **left** state $\mathbf{W}_L$ and a **right** state $\mathbf{W}_R$ (primitive variables
$\mathbf{W} = [\rho, u, p]$). Their jump is a *Riemann problem*: it breaks up into waves. The exact
solution (Toro 2009, ch. 4; `aeroflowsim/riemann_exact.py`) needs iteration, so CFD codes use an
approximate solver. **HLLC** (Harten-Lax-van Leer-Contact; Toro, Spruce & Speares 1994) models the wave
fan with three waves: the fastest left wave $S_L$, the contact $S_*$ and the fastest right wave $S_R$,
with two constant "star" states between them. Unlike HLL it keeps the contact wave, so contact
discontinuities and shear layers stay sharp.

**Wave speeds** (Davis estimate, Toro eq. 10.48):

$$ S_L = \min(u_L - c_L,\; u_R - c_R),\qquad S_R = \max(u_L + c_L,\; u_R + c_R). $$

**Contact speed**, from equal star pressures on both sides (Toro eq. 10.37):

$$ S_* = \frac{p_R - p_L + \rho_L u_L (S_L - u_L) - \rho_R u_R (S_R - u_R)}{\rho_L (S_L - u_L) - \rho_R (S_R - u_R)}. $$

**Star states** ($K = L$ or $R$, Toro eq. 10.39):

$$
\mathbf{U}_{*K} = \rho_K\frac{S_K - u_K}{S_K - S_*}
\begin{pmatrix} 1\\ S_*\\ \dfrac{E_K}{\rho_K} + (S_* - u_K)\left(S_* + \dfrac{p_K}{\rho_K (S_K - u_K)}\right)\end{pmatrix}.
$$

**Flux**: pick the region of the wave fan that contains the face ($x/t = 0$):

$$
\hat{\mathbf{F}} = \begin{cases}
\mathbf{F}_L & 0 \le S_L\\
\mathbf{F}_L + S_L(\mathbf{U}_{*L} - \mathbf{U}_L) & S_L \le 0 \le S_*\\
\mathbf{F}_R + S_R(\mathbf{U}_{*R} - \mathbf{U}_R) & S_* \le 0 \le S_R\\
\mathbf{F}_R & S_R \le 0.
\end{cases}
$$

In 2D/3D the same formulas are applied to the velocity component normal to the face (rotated
frame); the tangential velocity is carried across the contact. Known weakness in 2D: the
"carbuncle" instability of strong bow shocks aligned with the mesh, fixed in the 2D solver (Section 12.2).

**In the code:** `hllc_flux` in `aeroflowsim/euler1d.py`.

---

## 4. MUSCL reconstruction with the minmod limiter

First-order schemes smear shocks and contacts over many cells. **MUSCL** (van Leer 1979) gives
second-order accuracy by assuming a *linear* profile inside each cell and evaluating it at the faces:

$$ \mathbf{W}_{i+1/2}^{L} = \mathbf{W}_i + \tfrac12\boldsymbol{\sigma}_i,\qquad
   \mathbf{W}_{i-1/2}^{R} = \mathbf{W}_i - \tfrac12\boldsymbol{\sigma}_i , $$

where $\boldsymbol{\sigma}_i$ is the change across the cell (slope × cell width). A plain central slope
would create new maxima and minima (oscillations) next to shocks. A **limiter** prevents this by
choosing the slope from the one-sided differences
$\Delta_- = \mathbf{W}_i - \mathbf{W}_{i-1}$ and $\Delta_+ = \mathbf{W}_{i+1} - \mathbf{W}_i$.
The **minmod** limiter takes the smaller one if both have the same sign, and zero otherwise:

$$ \sigma = \operatorname{minmod}(\Delta_-, \Delta_+) =
\begin{cases} \operatorname{sign}(\Delta_-)\min(|\Delta_-|, |\Delta_+|) & \Delta_-\Delta_+ > 0\\ 0 & \text{otherwise.}\end{cases} $$

So the scheme is second-order in smooth regions and drops to first order at extrema and shocks (it is
TVD: total variation diminishing, no new oscillations). Minmod is the most dissipative TVD limiter,
chosen for robustness. The primitive variables are reconstructed, which keeps density and pressure
positive more reliably than reconstructing the conserved ones.

On unstructured meshes the slope becomes a cell gradient (least squares or Green-Gauss) and the limiter a
multidimensional one (Barth-Jespersen or Venkatakrishnan): Section 12.3-12.4.

**In the code:** `minmod` and `muscl_reconstruct` in `aeroflowsim/euler1d.py` (two ghost cells per side
are needed to reconstruct the boundary faces).

---

## 5. Time integration: SSP-RK2, CFL and local time stepping

Writing the semi-discrete equations as $d\mathbf{U}/dt = \mathbf{L}(\mathbf{U})$, AeroFlowSim uses the
two-stage **strong-stability-preserving Runge-Kutta** method (SSP-RK2, Heun; Gottlieb & Shu 1998):

$$ \mathbf{U}^{(1)} = \mathbf{U}^n + \Delta t\,\mathbf{L}(\mathbf{U}^n),\qquad
   \mathbf{U}^{n+1} = \tfrac12\mathbf{U}^n + \tfrac12\left(\mathbf{U}^{(1)} + \Delta t\,\mathbf{L}(\mathbf{U}^{(1)})\right). $$

It is second-order in time and keeps the TVD property of the spatial scheme.

**CFL condition.** An explicit scheme is stable only if information travels at most about one cell
per step: $\Delta t = \text{CFL}\;\Delta x / \max(|u| + c)$ with CFL below 1.

**Local time stepping (steady cases).** When only the steady state matters, every cell may use its
own largest stable step $\Delta t_i = \text{CFL}\,\Delta x_i/(|u_i| + c_i)$. The intermediate states are
then not physical in time, but the converged steady state is the same (it does not depend on
$\Delta t$), and small cells (e.g. at a throat) no longer slow the whole computation. Convergence is
measured by the **residual**, the RMS of $d\rho/dt$ normalised by its first value; the validity check
requires a drop of at least 6 orders of magnitude.

**In the code:** `ssp_rk2_step`, `cfl_time_step` in `aeroflowsim/euler1d.py`; `local_time_steps` in
`aeroflowsim/quasi1d.py`; the convergence check in `aeroflowsim/checks.py`.

---

## 6. Quasi-1D nozzle flow

For a duct whose area $A(x)$ varies slowly, the flow is assumed uniform over each cross-section.
Applying the integral law to a slice of the duct between $x$ and $x + dx$ gives

$$ \frac{\partial (\mathbf{U}A)}{\partial t} + \frac{\partial (\mathbf{F}A)}{\partial x} = \mathbf{S},\qquad
   \mathbf{S} = \begin{pmatrix}0\\ p\,dA/dx\\ 0\end{pmatrix}, $$

where the source term is the axial force of the slanted wall on the gas. The finite volume form
for cell $i$ between faces $i \pm 1/2$:

$$ V_i \frac{d\mathbf{U}_i}{dt} = -(\mathbf{F}A)_{i+1/2} + (\mathbf{F}A)_{i-1/2} + \begin{pmatrix}0\\ p_i (A_{i+1/2} - A_{i-1/2})\\ 0\end{pmatrix}. $$

This form is **well balanced**: for gas at rest every face flux is $(0, p, 0)$, and the momentum terms
cancel exactly, so no spurious flow is created.

**Boundary conditions.** Inlet (subsonic, from a reservoir): total pressure $p_0$ and total
temperature $T_0$ imposed, the velocity taken from the first cell, then
$T = T_0 - u^2/(2c_p)$, $p = p_0 (T/T_0)^{\gamma/(\gamma-1)}$. Outlet: supersonic → everything
extrapolated; subsonic → back pressure imposed.

**Theory used for validation** (Anderson, *Modern Compressible Flow*, ch. 5):

$$ \frac{A}{A^*} = \frac{1}{M}\left[\frac{2}{\gamma+1}\left(1 + \frac{\gamma-1}{2}M^2\right)\right]^{\frac{\gamma+1}{2(\gamma-1)}},\qquad
   \dot m = \frac{p_0 A^*}{\sqrt{R T_0}}\sqrt{\gamma}\left(\frac{2}{\gamma+1}\right)^{\frac{\gamma+1}{2(\gamma-1)}}, $$

plus the normal-shock relations when the back pressure puts a shock inside the divergent part. The
vacuum thrust is $F = \dot m u_e + p_e A_e$.

**In the code:** `aeroflowsim/quasi1d.py` (`quasi1d_rhs`, `nozzle_boundary`, `inlet_state`),
`aeroflowsim/gasdynamics.py` (isentropic and normal-shock relations),
`cases/quasi1d_nozzle/case.py` (mesh, solver loop, theory, key numbers).

---

## 7. The face-based mesh

Every 2D, axisymmetric and 3D mesh in AeroFlowSim is one `Mesh` object (OpenFOAM-style):

| Item | Meaning |
|---|---|
| nodes | corner points $(x, y, z)$; 2D meshes lie in $z = 0$ |
| cells | node lists in VTK order: triangle, quad (2D); tetrahedron, hexahedron, prism, pyramid (3D) |
| faces | every face once; in 2D an edge swept 1 m in $z$ |
| owner / neighbour | the two cells of a face; the normal points from owner to neighbour; boundary faces have no neighbour and their normal points out of the domain |
| patches | named groups of boundary faces with a type: inlet, outlet, wall, axis, farfield, symmetry |

Faces are ordered: interior faces first, then the boundary faces patch by patch.

**Face geometry.** 2D edge from $\mathbf{a}$ to $\mathbf{b}$: area vector
$\mathbf{S}_f = (\mathbf{b} - \mathbf{a}) \times \hat{\mathbf{z}}\cdot 1\,\text{m}$. 3D polygon: split into triangles
around its mean point; $\mathbf{S}_f$ is the sum of the triangle area vectors, the face centre their
area-weighted centroid.

**Cell volume and centroid.** Split the cell into one pyramid (2D: triangle) per face, with the apex at
the mean of the cell's nodes $\mathbf{x}_c$. A pyramid on face $f$ has volume
$\frac{1}{d}\,\mathbf{S}_f\cdot(\mathbf{x}_f - \mathbf{x}_c)$ ($d$ = 2 or 3) and centroid
$\mathbf{x}_c + \frac{d}{d+1}(\mathbf{x}_f - \mathbf{x}_c)$. Summing over the faces gives the cell volume
(2D: area × 1 m) and centroid, by the divergence theorem. A cell with its nodes in the wrong order
gets a negative volume, which the mesh check reports as an error.

**Axisymmetric metrics.** In the meridional plane $(x, r)$ a cell revolved by one radian sweeps the
volume $A_{cell}\,r_c$ (**theorem of Pappus**, exact for straight-edged cells), and a face sweeps the
area $L_f\,r_f$. These "per radian" values are stored next to the planar ones; the axisymmetric
solver (2D Euler solver stage) uses them, so the same face loop handles axisymmetric flow.

**Quality metrics** (per cell, used by the validity checks):

| Metric | Definition | Check |
|---|---|---|
| aspect ratio | largest / smallest face area | warning > 100 (info inside inflation layers) |
| non-orthogonality | angle between $\mathbf{n}_f$ and the owner→neighbour line | warning > 70° |
| neighbour volume ratio | larger / smaller volume of two neighbours | warning > 2 (quads), > 4 (meshes with triangles) |
| smallest angle | smallest corner angle (triangles) | warning < 20°, error < 5° |
| equiangle skewness | $\max\left(\frac{\theta_{max} - \theta_e}{180° - \theta_e}, \frac{\theta_e - \theta_{min}}{\theta_e}\right)$, $\theta_e$ = 60° (triangle), 90° (quad) | warning > 0.85 |
| cell size | volume / largest face area | info |

Why the volume-ratio limit is larger with triangles: two triangles of the same size but different
shapes already differ about 2.5 times in area, so a limit of 2 would flag every good triangle mesh.

**In the code:** `aeroflowsim/mesh.py` (`Mesh`, `Mesh.from_cells`, `_find_faces`, `_face_geometry`,
`_cell_geometry`), `aeroflowsim/mesh_quality.py`, `aeroflowsim/checks.py`, `aeroflowsim/vtk.py`
(ParaView export).

---

## 8. Mesh generation: structured nozzle, Gmsh, inflation layers

### 8.1 Structured axisymmetric nozzle mesh

Quads on $n_x + 1$ axial stations, from the axis to the wall, with one station exactly at the
throat. Throat clustering uses the one-sided tanh stretching
$s(\xi) = 1 + \tanh(\delta(\xi - 1))/\tanh\delta$, finest at the throat. Optional inflation layers:
first height $h$, growth $g$, heights $h g^{k}$, total $h(g^n - 1)/(g - 1)$; the core cells grow
smoothly from the last layer to the axis. **In the code:** `aeroflowsim/nozzle_mesh.py`.

### 8.2 Unstructured meshes with Gmsh (optional)

[Gmsh](https://gmsh.info) (Geuzaine & Remacle 2009) is used through its Python interface:

1. **Geometry.** The outline is cut at its sharp corners; each piece becomes a straight line (two
   points) or an interpolating spline through its points, so corners stay sharp and curves smooth.
   Far-field circles are exact circle arcs, split into at least 120 faces so the circle stays round.
   Every boundary curve is put in a *physical group* named after its patch.
2. **Size field.** The wanted cell size grows linearly with the distance $d$ from the wall:
   $h(d) = \min(h_{max},\, h_s + (g - 1)\,d)$, so a cell of size $h$ has neighbours of about $g h$
   further out. Corners, leading/trailing edges and the nozzle throat use the same rule from
   $h_s/4$ (edge refinement). In Gmsh: Distance → Threshold fields, combined with a Min field.
3. **Meshing.** Frontal-Delaunay triangulation; for a quad-dominant mesh the triangles are paired into
   quads by the Blossom recombination algorithm.
4. **Conversion to `Mesh`.** Gmsh node tags are renumbered $0 \dots N-1$; triangles (Gmsh type 2) and
   quads (type 3) become VTK cells; cells listed clockwise (negative shoelace area
   $\tfrac12\sum (x_k y_{k+1} - x_{k+1} y_k)$) are reversed; the 2-node line elements of each
   physical group become the boundary faces of the patch of that name. `Mesh.from_cells` then finds
   all faces, owners and neighbours and checks that every boundary face is in a patch.

**In the code:** `aeroflowsim/gmsh_mesh.py` (`external_mesh`, `nozzle_mesh`, `_size_fields`,
`_gmsh_arrays`, `_run_gmsh`).

### 8.3 Inflation layers on unstructured meshes

Thin quad layers along walls are grown by AeroFlowSim itself (an *advancing-layer* method, as in
most CFD meshers), because Gmsh's BoundaryLayer field failed for many nozzle sizes:

1. Gmsh places the nodes along the wall (1D mesh only).
2. From every wall node a column of nodes is grown into the flow at heights
   $H_j = h(1 + g + \dots + g^{j-1})$. The column direction is the average of the two neighbouring
   wall normals, with the height stretched by $1/\cos(\text{half the turn})$ at a corner so the
   layers stay parallel to both walls ("mitre"). At a corner pointing into the flow sharper than
   60° a **fan** of columns turns from one normal to the other (the first layer there is triangles).
   Where an open wall ends on another boundary (symmetry line, axis, inlet, outlet) the column runs
   along that boundary.
3. Where neighbouring columns would cross (inward corners), the directions are smoothed by
   repeated averaging $\mathbf{d}_i \leftarrow \text{normalise}(\mathbf{d}_{i-1} + 2\mathbf{d}_i + \mathbf{d}_{i+1})$
   until no cell folds; if the layers still fold, a clear error asks for thinner layers.
4. Gmsh meshes the rest of the domain, whose inner boundary is the top of the layers (one edge per
   layer node, so the nodes match exactly).

**In the code:** `aeroflowsim/inflation_layers.py` (`grow_layers`, `_columns`, `_smooth`).

---

## 9. Geometry: rounded throat, shape library and the geometry workspace

### 9.1 Rounded throat

A throat of radius $r_t$ between cones of half-angles $\alpha_c$ (convergent) and $\alpha_d$
(divergent) is rounded by two circular arcs of radii $R_{cu} = (R_{cu}/R_t)\,r_t$ (upstream) and
$R_{cd}$ (downstream), both with their centres straight above the throat at $(x_t, r_t + R_c)$. A
point on an arc at angle $\varphi$ from the throat is

$$ x = x_t \mp R_c\sin\varphi,\qquad r = r_t + R_c(1 - \cos\varphi), $$

with slope $dr/dx = \mp\tan\varphi$. The arc is therefore **tangent** to its cone at
$\varphi = \alpha$: the tangent point is $\left(x_t \mp R_c\sin\alpha,\; r_t + R_c(1-\cos\alpha)\right)$.
At the throat ($\varphi = 0$) both arcs are horizontal, so they are tangent to each other. The
throat and exit radii stay exact; the cones shorten. The arc fits only if
$r_t + R_c(1 - \cos\alpha)$ is below the inlet (or exit) radius, i.e.
$R_c/R_t < (r_{in} - r_t)/(r_t(1 - \cos\alpha_c))$; otherwise a clear error is shown.

The exact nozzle volume used for validation adds the cylinder, the two frustums
$\frac{\pi L}{3}(r_1^2 + r_1 r_2 + r_2^2)$ and the arc sections

$$ V_{arc} = \pi\int (a - \sqrt{R_c^2 - u^2})^2\,du,\quad a = r_t + R_c,\quad
\int\sqrt{R_c^2 - u^2}\,du = \tfrac{u}{2}\sqrt{R_c^2 - u^2} + \tfrac{R_c^2}{2}\arcsin\tfrac{u}{R_c}. $$

**In the code:** `conical_nozzle`, `_rounded_throat_nozzle`, `throat_arc_end` in
`aeroflowsim/geometry.py`; `validation/external_geometry/`.

### 9.2 Shape library

Every shape returns a closed, counter-clockwise outline (`ShapeProfile`) with its sharp corners,
refinement points, reference length and reference area (planar: $L \times 1$ m; axisymmetric: base
area $\pi R^2$). Examples:

- **NACA 4-digit** (Abbott & von Doenhoff 1959, §6.4): thickness
  $y_t = 5t(0.2969\sqrt{x} - 0.1260x - 0.3516x^2 + 0.2843x^3 + a_4 x^4)$ with $a_4 = -0.1015$
  (original) or $-0.1036$ (closed trailing edge); camber line
  $y_c = \frac{m}{p^2}(2px - x^2)$ for $x < p$, $\frac{m}{(1-p)^2}((1-2p) + 2px - x^2)$ after;
  the thickness is added perpendicular to the camber line; cosine spacing $x = (1 - \cos\beta)/2$.
- **Half domains** cut the outline at $y = 0$ (after checking that the body is symmetric) and put a
  symmetry patch (planar) or an axis patch (axisymmetric) on $y = 0$.

**In the code:** `aeroflowsim/shapes/` (`profile.py`, one `.py` + `.toml` per shape, registry in
`__init__.py`).

### 9.3 The geometry workspace: a history of operations

The workspace (Geometry step) stores a geometry as the **recipe** that makes it, like the feature
tree of a CAD program: an ordered list of operations (template shape, import, sketch, transform,
fillet, boolean, enclosure, boundary name, refinement region). The geometry is obtained by
**replaying** the list from the top in the OpenCASCADE kernel (through Gmsh's `gmsh.model.occ`);
editing an earlier operation re-runs the later ones, and undo/redo swaps one list for another. The
list is saved as `geometry/history.json`. Replaying is deterministic, so the same list always gives
the same geometry (tested).

**Stable edge ids (lineage).** OpenCASCADE renumbers curves after a boolean, so boundary names
cannot refer to curve numbers. Every edge carries an id naming the operation that made it
(`op3:farfield.top`). After a topology change, each new curve is matched to the old curves
geometrically: five interior points of the new curve are compared with densely sampled old curves
(2000 points); if all five lie within $10^{-5}$ of the geometry size of one old curve, the new curve
is that curve or a piece of it (pieces numbered along it: `#1`, `#2`, ...); points on several old
curves mean a merge (`a+b`); otherwise the curve is new. A boundary name given to an id applies to
the edge, its pieces and merges, so names survive edits.

**Areas and centroids (Green's theorem).** For a face bounded by closed loops,
$$A = \tfrac12\oint (x\,dy - y\,dx),\qquad A\,x_c = \tfrac12\oint x^2\,dy,\qquad A\,y_c = -\tfrac12\oint y^2\,dx,$$
evaluated on the **exact** curves with 8-point Gauss-Legendre quadrature on 2, 4, 8 ... parameter
pieces until the result changes by less than $10^{-14}$ of the size squared. Each loop is summed in its
own direction and taken positive; holes are subtracted. (OpenCASCADE's own surface integration was
0.2 % off on scaled faces.) The volume of revolution of an axisymmetric face follows from Pappus:
$V = 2\pi A\,y_c$.

**Picking (what was clicked).** The click becomes a world point $\mathbf p$ and a tolerance of 8 pixels
in metres. The distance from $\mathbf p$ to a segment $\mathbf a \to \mathbf b$ is
$$d = \left|\mathbf a + t(\mathbf b - \mathbf a) - \mathbf p\right|,\qquad
t = \operatorname{clip}\!\left(\frac{(\mathbf p - \mathbf a)\cdot(\mathbf b - \mathbf a)}{|\mathbf b - \mathbf a|^2}, 0, 1\right),$$
computed for every segment of every edge's points; the nearest corner point within the tolerance wins,
else the nearest edge, else the smallest face containing $\mathbf p$ (even-odd ray-casting test: a ray
from $\mathbf p$ to $+x$ crosses the loops an odd number of times). Snapping while sketching moves a
click to a corner, an earlier sketch point, an edge midpoint, or the nearest grid point
($1, 2, 5 \times 10^n$, about a twentieth of the geometry).

**Healing of imported files.** Point lists lose repeated points, are closed and turned
counter-clockwise; curves (DXF, IGES/STEP wires) are glued with an OpenCASCADE *fragment* using a
tolerance ($10^{-5}$ of the size by default): ends closer than it become one point, identical curves
one curve, crossing curves are split. Closed loops are found by walking from point to point (every
point joining exactly two curves); loops inside loops become holes; open chains and branching points
are reported. CAD units: OpenCASCADE reads STEP/IGES in mm (converted from the file's unit); Gmsh's
import scaling turns that into metres exactly (lines stay lines, circles stay circles).

**Meshing an edited geometry.** Boundary names become Gmsh physical groups and therefore mesh patches.
Sizes: $h(d) = \min(h_{max}, h_w + (g-1)d)$ from the walls (as in 8.2); corners from $h_w/4$;
refinement box and circle: Gmsh *Box* and *Ball* fields, size $h_r$ inside, growing outside over
$(h_{max} - h_r)/(g - 1)$; wake line: the same ramp starting at half its width from the line. Far-field
arcs keep at least 120 faces per full circle. Inflation layers (8.3) on walls marked for them: the
nodes along the wall chain come from a 1D mesh, the layers are grown with the fluid on the right-hand
side, the region they cover is cut out of the fluid face by a boolean (neighbouring straight
boundaries are trimmed and keep their names), and Gmsh meshes the rest with one edge per layer-top
segment. An unedited template geometry still uses the template's own mesher, so validated meshes are
unchanged.

**Suggested sizes (first smart rule).** With $L$ the reference length (length along $x$ of the bodies,
or of the whole fluid region) and $\ell_{min}$ the shortest wall edge:
$h_w = \min(L/100,\ \ell_{min}/4)$; $h_{max} = \min(2L, D/20)$ around bodies or $D/25$ for internal
flow ($D$: domain diagonal); subsonic far field at least $20L$ from the body; supersonic ($M > 1$):
a rectangle $2L$ upstream (disturbances cannot travel upstream), $5L$ downstream and high enough that
Mach waves at $\mu = \arcsin(1/M)$ leave through the outlet: $H \ge \tan\mu\,(2 + 1 + 5)L + L$.
Every suggestion is shown with its reason and applied only by the user.

**In the code:** `aeroflowsim/geometry_model/` (`document.py` replay, `kernel.py` lineage and
`face_integrals`, `picking.py`, `snapping.py`, `healing.py`, `importers.py`, `export.py`),
`aeroflowsim/workspace_mesh.py`, `aeroflowsim/smart_rules.py`, geometry checks in `aeroflowsim/checks.py`.

---

## 10. Reproducibility: projects, fingerprints and background runs

Numerical results are only useful if one can say *exactly* which inputs produced them. AeroFlowSim
therefore separates the physics (a **template**, `cases/<name>/`) from the user's work (a **project**,
a folder `<name>.afsproj/`), and records for every product (mesh, run) a **fingerprint** of what it
was made from.

**Fingerprint.** For a product $P$ (mesh or run) with input set $I_P$,

$$F_P = \mathrm{SHA256}\big(\,T \,\|\, v \,\|\, P \,\|\, (k, x_k)_{k \in I_P} \,\|\, \text{bytes of every input file in } I_P\big),$$

where $T$ is the SHA-256 of the template's `schema.toml` and `case.py`, $v$ the AeroFlowSim version
and $(k, x_k)$ the input names and values in schema order. The input sets are nested,

$$I_\text{mesh} = I_\text{geometry} \cup I_\text{mesh inputs}, \qquad I_\text{run} = I_\text{geometry} \cup I_\text{mesh inputs} \cup I_\text{setup},$$

so any change upstream changes every fingerprint downstream. A product is **up to date** when its
stored fingerprint equals the one computed from today's inputs, **out of date** otherwise. SHA-256 is a
cryptographic hash: two different input sets giving the same fingerprint is, for all practical
purposes, impossible ($2^{-128}$ collision resistance). Line endings in files are normalised first,
so a project gives the same fingerprints on Windows and Linux. Because the mesh generators and
solvers are deterministic, equal fingerprints imply equal meshes and results; going back to earlier
inputs (e.g. with Undo) makes old results current again without recomputing.

**Exact storage.** Results are saved as NumPy arrays (`results/run.npz`), bit-for-bit, together with
the inputs; a project folder copied to another computer reopens with the same numbers, and a new run
from it reproduces them exactly (tested). No Python pickle is used, so opening a shared project can
never execute code.

**Background runs.** Meshing and solving run in a separate operating-system process that calls the
same engine (`aeroflowsim.run_case`) as the command line, with the same inputs; process boundaries do
not change floating-point results, so GUI, command line and scripts give identical numbers (tested
array-for-array). Stopping a run raises an exception between two iterations, so no half-updated
solution is ever stored.

**In the code:** `aeroflowsim/project.py` (`Project.fingerprint`, `Project.status`),
`aeroflowsim/result_io.py` (`save_run`, `load_run`), `aeroflowsim/tasks.py` (`Worker`, `_run_job`).
The GUI side is described in `docs/developer_guide.md`.

---

## 11. Gas models

Every solver gets its gas properties through one interface, `GasModel`, and never writes a number such
as $\gamma = 1.4$ itself. The interface asks for the specific gas constant $R$, $c_p(T)$, $c_v(T)$,
$\gamma(T)$, the speed of sound, the internal energy $e(T)$ and its inverse $T(e)$, the viscosity
$\mu(T)$, the conductivity $k(T)$, the Prandtl number and the temperature ranges where the data are
valid. Each method takes one temperature or an array (one per cell). A new gas model (thermally
perfect, mixture, real gas) is a new subclass; no solver changes.

### 11.1 Calorically perfect gas

The model implemented now is the ideal gas with constant specific heats:

$$p = \rho R T,\qquad R = \frac{R_u}{M},\qquad c_p = \frac{\gamma R}{\gamma - 1},\qquad c_v = \frac{R}{\gamma - 1},$$

$$e = c_v T,\qquad h = c_p T,\qquad c = \sqrt{\gamma R T},$$

with $R_u = 8.314462618$ J/(mol K) (CODATA 2018, exact) and $M$ the molar mass. A solver that
carries the total energy $E = \rho(e + u^2/2)$ gets $T$ back with $T(e) = e / c_v$. For the 2D solver
(2D Euler solver stage) this is the only place where the gas enters the flux and the boundary conditions:
$p = (\gamma - 1)(E - \rho u^2/2)$, $c = \sqrt{\gamma p/\rho}$, and the inlet's total-to-static
relations, all with $\gamma$ and $R$ from the model.

**Data and their sources.** One TOML file per gas (`aeroflowsim/gases/<id>.toml`), every value with
its source. $M$, the critical point and the acentric factor come from the NIST Chemistry WebBook
(Lemmon et al.); $\gamma$ is $c_p/c_v$ of the NIST equation of state at 300 K and 0.1 kPa (the
ideal-gas limit), rounded to 4 decimals, and exactly 5/3 for the monatomic gases (kinetic theory:
$c_p = \tfrac52 R$). Two values are kept from the validated quasi-1D case: N2 uses the 4-figure table
values $\gamma = 1.4$ and $R = 296.8$ J/(kg K) (NIST: $c_p/c_v = 1.3995$ at 300 K, $R_u/M = 296.803$),
differences far below every tolerance, so the validated numbers stay bit-identical. Air follows the
U.S. Standard Atmosphere 1976 ($M = 28.9644$ g/mol, $R = 287.053$ J/(kg K), $\gamma = 1.4$).

**Valid temperature range.** Constant $c_p$ is a good model only where the real $c_p$ hardly changes.
The range stored for each gas is the interval around 300 K where the NIST $c_p$ (0.1 kPa) stays
within 2 % of the constant one. Diatomic gases are good from the triple point to about 500 K (N2:
63-521 K), until the vibrational modes start; CO2 and R-236fa only within about 15 K of room
temperature, because their vibrational $c_p$ changes already near room temperature. The
temperature-range check (11.5) warns when a solution leaves this range.

### 11.2 Viscosity and thermal conductivity

Sutherland's law (Sutherland 1893; White 2006) and a power law:

$$\mu(T) = \mu_\text{ref}\left(\frac{T}{T_\text{ref}}\right)^{3/2}\frac{T_\text{ref} + S}{T + S},\qquad
\mu(T) = \mu_\text{ref}\left(\frac{T}{T_\text{ref}}\right)^{n},$$

and the same forms for $k$. Without a conductivity law, $k = \mu c_p / \mathrm{Pr}$ with a constant
Prandtl number. The constants of the built-in gases are **fitted** to the NIST transport data at
0.1 kPa by least squares on the relative error, $\min \sum_i (\mu_\text{law}(T_i)/\mu_i - 1)^2$; for
each gas the law (Sutherland or power) and the widest range around 300 K within 2 % of the data are
kept, and the file states the range and the largest deviation. (White's classic constants agree with
NIST for N2 and O2 but are several percent off for argon and steam, so a fit to one reference data
set is more consistent.) Air uses the Sutherland law of the U.S. Standard Atmosphere
($\mu = 1.458\times10^{-6}\, T^{1.5}/(T + 110.4)$) and White's conductivity constants, checked
against the Standard Atmosphere conductivity within 2 % from 170 to 920 K. The Euler solvers do not
use $\mu$ and $k$; they are ready for Navier-Stokes (Phase 4).

### 11.3 Ideal-gas validity: compressibility factor (Peng-Robinson)

The ideal-gas law ignores the size of molecules and their attraction. The compressibility factor
$Z = p/(\rho R T)$ measures the error ($Z = 1$ for an ideal gas). It is estimated with the
Peng-Robinson equation of state (Peng & Robinson 1976):

$$p = \frac{R_u T}{v - b} - \frac{a\,\alpha(T)}{v^2 + 2bv - b^2},\qquad
a = 0.45724\,\frac{R_u^2 T_c^2}{p_c},\qquad b = 0.07780\,\frac{R_u T_c}{p_c},$$

$$\alpha = \left[1 + \kappa\left(1 - \sqrt{T/T_c}\right)\right]^2,\qquad
\kappa = 0.37464 + 1.54226\,\omega - 0.26992\,\omega^2,$$

with molar volume $v$, critical temperature $T_c$, critical pressure $p_c$ and acentric factor
$\omega$. With $A = a\alpha p/(R_u T)^2$ and $B = bp/(R_u T)$ it becomes a cubic in $Z$,

$$Z^3 - (1 - B)Z^2 + (A - 3B^2 - 2B)Z - (AB - B^2 - B^3) = 0,$$

whose largest real root is the gas. **Accuracy** (against the NIST reference equations):

| State | NIST $Z$ | Peng-Robinson $Z$ |
|---|---:|---:|
| N2, 50 bar, 293.15 K | 0.9940 | 0.9836 |
| N2, 300 bar, 293.15 K (a 300 bar tank) | 1.140 | 1.092 |
| R-236fa, saturated vapour at 20 °C (2.29 bar) | 0.918 | 0.926 |

So Peng-Robinson finds the trend and is good to about 1 % in $Z$ at moderate density, but at 300 bar
N2 is as dense as at its critical point and the estimate of $|Z - 1|$ is too small (9 % instead of
14 %). That is enough for a warning threshold of 2 %, not for computing with; a real-gas solver model
(Phase 5) will use a better equation of state.

### 11.4 Condensation risk: saturation and frost curves

Each gas file stores about 30 points of the NIST saturation curve $p_\text{sat}(T)$, from the triple
point to the critical point. Between points $\ln p$ is interpolated linearly in $1/T$, the form of the
Clausius-Clapeyron equation (error below 0.25 % against the full NIST table):

$$\frac{d \ln p_\text{sat}}{d(1/T)} = -\frac{h_\text{vap}}{R_u}\quad\Rightarrow\quad
\ln\frac{p}{p_t} = -\frac{h}{R_u}\left(\frac{1}{T} - \frac{1}{T_t}\right).$$

**Below the triple point** ($p < p_t$, e.g. the N2 nozzle exit: 3.37 kPa < 12.5 kPa) the gas would
freeze directly to a solid, along the sublimation (frost) curve, whose enthalpy is
$h_\text{sub} = h_\text{vap} + h_\text{fus}$. No sourced sublimation curve is stored yet, so the
curve is continued with $h = h_\text{vap}(T_t)$ (from the slope of the first stored interval). The true
frost curve is steeper, so the true frost temperature is higher and the computed margin is an
**upper limit**. For N2: $h_\text{vap}(T_t) = 6.08$ kJ/mol (from the NIST curve) and
$h_\text{fus} \approx 0.72$ kJ/mol (CRC Handbook) give a frost temperature at 3.37 kPa of 56.7 K
(estimate) versus 57.3 K, a difference of 0.6 K.

The check computes the margin $\Delta T = T - T_\text{sat}(p)$ in every cell (and the reservoir); a
negative margin means the gas is colder than its saturation temperature and may condense, which this
model does not include. **For the default N2 nozzle:** exit $T = 70.3$ K at $p = 3.37$ kPa, frost
temperature about 56.7 K, margin **13.6 K**, so no condensation is expected. In a real expanding jet,
condensation needs some supercooling (nucleation), so a small negative margin does not always mean
droplets. A 300 bar chamber at room temperature, however, expands to about 70 K at 2 bar, deep in the
liquid region: the check warns.

### 11.5 Temperature range

The third check compares the temperatures in the solution (and the reservoir) with the thermodynamic
range of the gas (11.1). Inviscid solvers use only that range; viscous solvers will also check the
transport range (11.2).

**Measured, not all-or-nothing (6 Dec 2026).** The check reports the share of the flow VOLUME outside the
range,

$$s = 100\,\frac{\sum_{i \in \text{out}} V_i}{\sum_i V_i}\ \%,$$

and warns only when $s \ge 5\ \%$; a smaller share is information with its numbers (the chat shows it as an
optional-improvement tip). The reason: for a body in air the stagnation temperature
$T_0 = T_\infty\,(1 + \tfrac{\gamma-1}{2} M_\infty^2)$ passes the 474 K limit of the constant $c_p$ above
$M_\infty \approx 2.4$ at 288 K, so a few hot cells near the nose appear in every supersonic run: a local
$c_p$ error, not a reason to doubt the whole result. Measured on the default meshes (Mach 2.5 wedge, Mach 1
and 3 nose cone): 0.003-0.06 % of the volume.

The check also names cells hotter than $1.02\,T_0$. In adiabatic inviscid flow the total enthalpy is constant,
so no cell can be hotter than $T_0$: such cells mark a numerical overshoot. On the default Mach 2.5 wedge they
are all just behind the flat base (x = 1.000-1.164 L, |y| below the base half-height), in the near-vacuum wake
where $T = p/(\rho R)$ divides by a tiny density; up to 899 K against $T_0 = 648$ K, 0.0014 % of the volume.

**In the code:** `aeroflowsim/gases/model.py` (`GasModel`, `CaloricallyPerfectGas`, `TransportLaw`),
`aeroflowsim/gases/data.py` (file format, `VapourPressure.p_sat` / `T_sat`), `aeroflowsim/gases/real_gas.py`
(`peng_robinson_z`), `aeroflowsim/gases/library.py` (built-in, user and project gases), the checks
`ideal_gas_validity`, `condensation_risk` and `temperature_range` in `aeroflowsim/checks.py`, and the
data tool `tools/gas_data/make_gas_files.py` (fits and source tables).

---

## 12. The 2D / axisymmetric Euler solver

The finite-volume Euler solver of `aeroflowsim/euler/` works on the face-based mesh of Section 7, so the
same code solves planar 2D and axisymmetric flow today and 3D flow later: states have $d + 2$ rows
($\rho$, $d$ velocity components, $p$), with the number of space dimensions $d$ taken from the mesh,
and every operation is a loop over faces (NumPy arrays, no Python loop over cells or faces).

### 12.1 Finite-volume form, planar and axisymmetric

For cell $i$ (Section 2):

$$ V_i \frac{d\mathbf{U}_i}{dt} = -\sum_f \hat{\mathbf{F}}(\mathbf{W}_L, \mathbf{W}_R; \mathbf{n}_f)\, A_f + \mathbf{S}_i . $$

**Planar 2D:** $A_f$ = edge length × 1 m, $V_i$ = cell area × 1 m, $\mathbf{S}_i = 0$.

**Axisymmetric** (axis along $x$, $r = y \ge 0$): integrating over one radian of the revolved cell gives
$A_f = $ edge length × $r_f$ (face centre) and $V_i$ = cell area × $r_i$ (centroid), both exact for straight
edges (theorem of Pappus; `mesh.axi_face_areas`, `mesh.axi_cell_volumes`). The pressure on the two flat
sides of the one-radian wedge pushes outward in $r$: $\mathbf{S}_i = (0,\, 0,\, p_i \mathcal{A}_i,\, 0)$ with
$\mathcal{A}_i$ the planar cell area. Faces on the axis have $r_f = 0$, so no flux passes them and no special
treatment is needed.

**Well-balanced source.** For gas at rest the face fluxes are $p\,\mathbf{n}_f A_f$ and must cancel the
source exactly, otherwise round-off "winds" appear. For straight edges
$\sum_f n_{r,f}\, r_f L_f = \mathcal{A}_i$ and $\sum_f n_{x,f}\, r_f L_f = 0$ exactly (divergence theorem), so the
solver computes the geometric vector $\mathbf{G}_i = \sum_f \mathbf{n}_f A_f$ once and writes the momentum equation as

$$ V_i \frac{d(\rho\mathbf{u})_i}{dt} = -\sum_f \left(\hat{\mathbf{F}}_{\rho\mathbf{u},f} - p_i\,\mathbf{n}_f\right) A_f . $$

For a planar (closed) cell $\mathbf{G}_i = 0$, so nothing changes; for an axisymmetric cell $p_i \mathbf{G}_i$
*is* the pressure source. Gas at rest gives zero in every bracket: it stays at rest to round-off on every
mesh type (tested). This is the 2D version of the quasi-1D form of Section 6.

### 12.2 HLLC in the face-normal frame, and the carbuncle fix

At a face with unit normal $\mathbf{n}$ only the normal velocity $u_n = \mathbf{u}\cdot\mathbf{n}$ carries mass
through it. The 1D HLLC solver of Section 3 is applied along $\mathbf{n}$ ("rotate, solve, rotate back"),
written with vectors so that no rotation matrix is needed and the same code works in 3D:

$$ \mathbf{F}\cdot\mathbf{n} = \begin{pmatrix}\rho u_n\\ \rho\mathbf{u}\,u_n + p\,\mathbf{n}\\ (E+p)u_n\end{pmatrix},\qquad
\mathbf{U}_{*K} = \rho_K\frac{S_K - u_{n,K}}{S_K - S_*}\begin{pmatrix}1\\ \mathbf{u}_K + (S_* - u_{n,K})\,\mathbf{n}\\
\dfrac{E_K}{\rho_K} + (S_* - u_{n,K})\left(S_* + \dfrac{p_K}{\rho_K(S_K - u_{n,K})}\right)\end{pmatrix}. $$

Only the normal velocity changes to $S_*$ in the star states; the tangential velocity is carried across
the contact (so shear layers stay sharp). **Wave speeds** are Einfeldt's (1988) estimate from
$\sqrt\rho$-weighted averages,

$$ S_L = \min(u_{n,L} - c_L,\; \bar u_n - \bar d),\quad S_R = \max(u_{n,R} + c_R,\; \bar u_n + \bar d),\quad
\bar d^2 = \frac{\sqrt{\rho_L}c_L^2 + \sqrt{\rho_R}c_R^2}{\sqrt{\rho_L}+\sqrt{\rho_R}} + \eta_2 (u_{n,R} - u_{n,L})^2 , $$

$\eta_2 = \tfrac12\sqrt{\rho_L\rho_R}/(\sqrt{\rho_L}+\sqrt{\rho_R})^2$, which needs only the speeds of sound (no
$\gamma$), so every gas model works. All gas properties come from the `GasModel` (Section 11):
$T = T(e)$ with $e = E/\rho - |\mathbf{u}|^2/2$, $p = \rho R T$, $c = c(T)$.

**Carbuncle.** At a strong shock aligned with the mesh, HLLC's exact contact resolution lets
disturbances travel along the shock front undamped; the shock then grows a spurious bulge
(the "carbuncle", Quirk 1994). HLLE (HLL with Einfeldt's speeds) is free of it but smears contacts. The
fix used here is Quirk's shock-aware hybrid: a pressure sensor per face
$s_f = |p_R - p_L| / \min(p_L, p_R)$, counted only where the pressure rises in the direction of the flow through
the face (a compression; strong expansions such as the flow round a sharp nozzle throat keep pure HLLC), per cell the largest $s_f$ of its faces, per face the larger of its two
cells, and a smooth blend weight $w = \text{clip}((s - 0.5)/(1.0 - 0.5), 0, 1)$ with

$$ \hat{\mathbf{F}} = (1 - w)\,\hat{\mathbf{F}}_\text{HLLC} + w\,\hat{\mathbf{F}}_\text{HLLE}. $$

So HLLE acts only in a band about two cells wide around shocks with a pressure ratio above about 1.5
per face; weak waves, contacts and smooth flow keep pure HLLC. The blend is smooth (not an on/off
switch), so it does not stall steady convergence. (The rotated hybrid of Nishikawa & Kitamura 2008 is
the same idea with the HLLE direction chosen along the velocity jump.) Verified by the Mach 6 cylinder
of Section 12.9.

### 12.3 Weighted least-squares gradients

In cell $i$ the gradient $\mathbf{g}$ minimises the misfit to the face neighbours $j$ (Blazek 2015, sec. 5.3.3):

$$ \min_\mathbf{g} \sum_j w_j^2\left(\mathbf{g}\cdot\mathbf{d}_j - (\phi_j - \phi_i)\right)^2,\quad w_j = \frac1{|\mathbf{d}_j|}
\quad\Rightarrow\quad \mathbf{g} = \mathsf{A}^{-1}\sum_j w_j^2\,\mathbf{d}_j(\phi_j - \phi_i),\quad \mathsf{A} = \sum_j w_j^2\,\mathbf{d}_j\mathbf{d}_j^T . $$

$\mathbf{d}_j$ points from the cell centre to the neighbour centre; at a boundary face the "neighbour" is the
boundary value at the face centre (the mean of the inside and ghost states of 12.6). $\mathsf{A}$ ($d\times d$)
depends only on the mesh, so the coefficients $\mathsf{A}^{-1}w_j^2\mathbf{d}_j$ are stored once as a sparse matrix and
each gradient evaluation is one sparse product. A linear field is reproduced exactly on any cell shape
(tested on distorted quads, triangles, hybrid meshes and single hexahedra and tetrahedra).
**Green-Gauss** (option): $\mathbf{g} = \frac1V\sum_f \tfrac12(\phi_i + \phi_j)\,\mathbf{n}_f A_f$, simpler but
exact only on regular meshes.

### 12.4 Limiters, and freezing

The face value is $\phi_f = \phi_i + \psi_i\,\mathbf{g}_i\cdot\mathbf{r}_f$ ($\mathbf{r}_f$: cell centre to face centre). With
$\Delta = \mathbf{g}_i\cdot\mathbf{r}_f$ and $D = \phi_\max - \phi_i$ (if $\Delta > 0$) or $\phi_\min - \phi_i$ (if $\Delta < 0$), the
extremes taken over the cell and its face neighbours:

$$ \text{Barth-Jespersen: } \psi_f = \min\!\left(1, \frac{D}{\Delta}\right),\qquad
\text{Venkatakrishnan: } \psi_f = \frac{1}{\Delta}\,\frac{(D^2 + \varepsilon^2)\Delta + 2\Delta^2 D}{D^2 + 2\Delta^2 + D\Delta + \varepsilon^2}, $$

and $\psi_i = \min_f \psi_f$. Venkatakrishnan's (1995) limiter is smooth, which steady convergence needs;
$\varepsilon^2$ lets small differences through unlimited. The textbook $\varepsilon^2 = (K h)^3$ is not dimensionally
consistent; AeroFlowSim uses the non-dimensional form $\varepsilon^2 = (K h / L_\text{ref})^3\,\phi_\text{ref}^2$ with $h$ the
cell size, $L_\text{ref}$ the throat diameter or body length and $\phi_\text{ref}$ a reference size of the variable
(free-stream or reservoir values); $K = 5$ by default. **Freezing:** once the residual has dropped a set
number of orders (default 4), $\psi$ is kept fixed. A limiter that keeps switching in a few cells can stall
the residual (exactly what the quasi-1D minmod limiter does on fine meshes, Section 6 and the gap
register); frozen, the scheme is a fixed linear one there and converges.

### 12.5 Positivity fallback

If a reconstructed face state has $\rho \le 0$ or $p \le 0$ on either side, that face uses the first-order
states (the cell values). The number of such faces is counted every iteration and reported (monitor,
Positivity validity check). Events during the start-up are normal; events in the last iteration mean
that part of the solution is only first-order accurate.

### 12.6 Boundary conditions (ghost states)

A boundary face has a cell on one side only. The boundary condition supplies a **ghost** state
$\mathbf{W}_g$ on the other side, and the same Riemann solver gives the boundary flux. How many quantities may
be imposed follows the characteristics: the number of waves entering the domain.

| Type | Ghost state |
|---|---|
| Slip wall, symmetry, axis | mirror: $\mathbf{u}_g = \mathbf{u}_i - 2(\mathbf{u}_i\cdot\mathbf{n})\mathbf{n}$, same $\rho$, $p$; HLLC then gives zero mass flux and the wall pressure |
| Supersonic inlet | everything imposed: $M$, $p$, $T$, direction |
| Supersonic outlet | everything from inside: $\mathbf{W}_g = \mathbf{W}_i$ |
| Far field | Riemann invariants along $\mathbf{n}$: $R^+ = u_{n,i} + \frac{2c_i}{\gamma-1}$ (outgoing, inside), $R^- = u_{n,\infty} - \frac{2c_\infty}{\gamma-1}$ (incoming, free stream); $u_{n,b} = \frac{R^+ + R^-}2$, $c_b = \frac{\gamma-1}4(R^+ - R^-)$; entropy $p/\rho^\gamma$ and tangential velocity from the free stream at inflow faces, from inside at outflow faces; supersonic faces all free stream (in) or all inside (out) (Blazek sec. 8.5) |
| Total-pressure inlet | $p_0$, $T_0$, direction imposed; speed from inside (projected on the direction, $\ge 0$); $T = T_0 - |\mathbf{u}|^2/2c_p$, $p = p_0 (T/T_0)^{\gamma/(\gamma-1)}$ (as the quasi-1D inlet) |
| Mass-flow inlet | $\dot m$, $T_0$ imposed, $p$ from inside; $G = \dot m/A_\text{patch}$, $\rho u = G$, $T = T_0 - u^2/2c_p$ give $a u^2 + u - b = 0$ with $a = GR/(2c_p p)$, $b = G R T_0/p$ |
| Pressure outlet | subsonic: $p_b$ imposed, $\rho_b = \rho_i + (p_b - p_i)/c^2$, $\mathbf{u}_b = \mathbf{u}_i + \mathbf{n}(p_i - p_b)/(\rho c)$ (Blazek eq. 8.30); supersonic faces ($u_n \ge c$): everything from inside, automatically |

For the gradients the boundary value at the face centre is $\tfrac12(\mathbf{W}_i + \mathbf{W}_g)$ with the ghost of the
cell value; for the flux the ghost is built from the reconstructed face state. Each named boundary of the
mesh gets one condition (Setup table): the template's default for its kind (inlet, outlet, wall, far field,
symmetry, axis) unless the user changes it.

### 12.7 Time stepping, local time steps and robustness

**SSP-RK3** (Shu & Osher 1988; default):
$\mathbf{U}^{(1)} = \mathbf{U}^n + \Delta t\,\mathbf{L}(\mathbf{U}^n)$,
$\mathbf{U}^{(2)} = \tfrac34\mathbf{U}^n + \tfrac14(\mathbf{U}^{(1)} + \Delta t\,\mathbf{L}(\mathbf{U}^{(1)}))$,
$\mathbf{U}^{n+1} = \tfrac13\mathbf{U}^n + \tfrac23(\mathbf{U}^{(2)} + \Delta t\,\mathbf{L}(\mathbf{U}^{(2)}))$.
**Jameson four-stage** (Jameson, Schmidt & Turkel 1981; option for steady runs):
$\mathbf{U}^{(k)} = \mathbf{U}^n + \alpha_k\Delta t\,\mathbf{L}(\mathbf{U}^{(k-1)})$, $\alpha = \tfrac14, \tfrac13, \tfrac12, 1$, stable to a larger CFL.

**Time step** per cell (Blazek eq. 6.22): $\Delta t_i = \text{CFL}\; \mathcal{V}_i/\Lambda_i$ with
$\Lambda_i = \tfrac12\sum_f(|\mathbf{u}_i\cdot\mathbf{n}_f| + c_i)\,\mathcal{A}_f$ (planar areas and volumes, also for
axisymmetric meshes). Steady runs use these **local** steps; time-accurate runs (the 2D shock tube) use the
smallest one everywhere and stop exactly at the end time.

**Robust start:** an optional number of first-order iterations before second order. **CFL back-off:** if a
step produces a negative density or pressure (or NaN), the last good state (saved every 20 iterations) is
restored and the CFL number halved, at most 4 times; then the run stops cleanly as *diverged*, keeps the last
good state, reports where it failed and the smart rule suggests what to change (12.10). **Stop** (the user)
ends the run after the current iteration with the flow of that moment (status *stopped*, not converged), which
can be inspected. **Run carries on** from the current solution on the same mesh: the iterations are numbered on
(159 after 158), the residuals keep their normalisation and the residual and monitor histories continue, so the
convergence criteria see the whole run, and a frozen limiter stays frozen; *Maximum iterations* counts the whole
run. Only *Start from scratch* (or a new mesh) begins again from the initial solution. A **setup check** refuses an angle of attack on
an axisymmetric mesh before the run: an axisymmetric flow is the same all round the axis.

### 12.8 Residuals, monitors and convergence

The residual of each equation is the RMS over the cells of $d\mathbf{U}/dt$, normalised by its largest value in
the first five iterations. **Monitors** are integrated quantities recorded every iteration: mass flow in
and out and the thrust two ways (nozzles), Cd, Cl, Cm (bodies). A steady run has **converged** when the
largest normalised residual is below the tolerance (default $10^{-6}$) **and** every convergence monitor
changed less than the monitor tolerance (default $10^{-4}$, relative) over the monitor window (default
500 iterations). Iterations and wall-clock time are reported (CLAUDE.md rule 14).

### 12.9 Integrated quantities

All are sums of the boundary fluxes the solver has just used (so balances close exactly when converged);
axisymmetric values × $2\pi$, planar values per metre of depth.

- **Mass flow** through a boundary: $\dot m = \sum_f \hat F_{\rho,f} A_f$.
- **Thrust two ways** (vacuum): exit plane $F = \sum_\text{exit} (\rho u_x u_n + p\,n_x)A$ $= \dot m u_e + p_e A_e$;
  wall + inlet $F = -\sum_\text{inlet}(\rho u_x u_n + p\,n_x)A - \sum_\text{wall} p\,n_x A$ (steady x-momentum balance;
  the axisymmetric source acts in $r$ only). At a back pressure: $F - p_a A_e$. $I_{sp} = F/(\dot m g_0)$,
  $C_F = F/(p_0 A_t)$, discharge coefficient $C_d = \dot m / \dot m_\text{1D}$ with the ideal choked mass flow
  of the throat. The quasi-1D comparison uses the ideal isentropic Isp of the same wall.
- **Body forces:** $\mathbf{F} = \sum_\text{wall}(p - p_\infty)\,\mathbf{n} A$ (zero for a closed body when $p = p_\infty$; correct for
  half bodies); drag along and lift normal to the free stream; $C_D = D/(q_\infty A_\text{ref})$,
  $C_L = L/(q_\infty A_\text{ref})$, $C_M = M/(q_\infty A_\text{ref} L_\text{ref})$ about the quarter-length point,
  $C_p = (p - p_\infty)/q_\infty$ along the wall.

### 12.10 Validity checks and smart rules of a run

Checks (`aeroflowsim/checks.py`, `FLOW_CHECKS`): run status (diverged = error), monitors settled, thrust two ways
(within 0.5 %), total-pressure loss (an isentropic nozzle or shock-free external flow should lose none: a
classic accuracy indicator), positivity events, CFL reductions; plus the existing convergence, mass balance,
gas and mesh checks. Smart rules (`aeroflowsim/smart_rules.py`): before a run, CFL and first-order start from
the Mach number (strong bow shocks: CFL 0.5, 500 first-order iterations) and the quasi-1D start for nozzles;
the first-layer height for $y^+ = 1$ from the flow's Reynolds number ($C_f = 0.026\,Re^{-1/7}$, White 2006);
after a diverged run, what to try (lower CFL, first-order start, quasi-1D start, check the boundary values,
refine at the throat if it failed there). Suggestions are only applied by the user.

### 12.11 Verification

| Test | What it shows |
|---|---|
| Free stream on quads, distorted quads, triangles, hybrid meshes | uniform flow stays uniform to round-off ($10^{-15}$) |
| Gas at rest, axisymmetric (structured, triangles, quad-dominant, inflation) | velocity stays at round-off: the source is well-balanced |
| Linear fields | least-squares gradients exact on every cell type, also single 3D cells |
| Equal states, swapped sides, rotation | flux consistency, conservation, rotation invariance (2D and 3D) |
| Boundary conditions | ghost states, and small runs reaching the exact uniform solution |
| 2D shock tube along x and along a triangle-mesh diagonal | exact Riemann solution (validation report) |

**In the code:** `aeroflowsim/euler/` (`state.py`, `flux.py`, `geometry.py`, `gradients.py`, `limiters.py`,
`boundary.py`, `solver.py`, `forces.py`, `initial.py`, `setup.py`); tests `tests/test_euler_core.py`,
`tests/test_euler_boundaries.py`, `tests/test_flow_checks.py`; validation `validation/euler2d_*`.

---

## 13. Verification, post-processing and the new validation cases (Post-processing and alpha release stage)

### 13.1 Method of Manufactured Solutions (`aeroflowsim/mms.py`)

A manufactured flow W_m(x, y) of the form of Roy et al. (2004),

    phi = phi_0 + phi_x f(a_x pi x / L) + phi_y g(a_y pi y / L)      (f, g = sin or cos)

for rho, u, v, p (constants chosen so the Mach number ranges from about 0.5 to 1.6), is put into the Euler
equations. What is left is the source term

    planar:        S = dF/dx + dG/dy
    axisymmetric:  S = r (dF/dx + dG/dr) + G - (0, 0, p, 0)       (r = y, per radian)

with F = (rho u, rho u² + p, rho u v, u (E + p)), G = (rho v, rho u v, rho v² + p, v (E + p)),
E = rho e(T) + rho |V|²/2. The derivatives are written out with the product and chain rules
(`mms.source`; dE = e drho + rho cv dT + rho (u du + v dv), dT = (dp rho - p drho) / (rho² R)); a test checks them
against finite differences. The solver integrates S over each cell by the midpoint rule (S at the centroid times
the cell area: second order) through the hook `EulerSolver.source`. Boundary conditions are the exact solution:
ghost state and the boundary value of the gradients both equal W_m at the face centre (`MMSSolver`).

Each mesh is solved from the exact solution to a residual drop of 8 orders; the error e = W_h - W_m(x_c) is measured
in L1, L2 and Linf (area weighted) and the observed order between levels with ratio 2 is
p = ln(e_coarse / e_fine) / ln 2. Results (full validation set of 26 October 2026; `validation/report.md`):

| Mesh | planar, 2nd order, no limiter (64 -> 128) | axisymmetric (64 -> 128) | first order (32 -> 64) | Venkatakrishnan (32 -> 64) |
|---|---|---|---|---|
| quads | 1.98 - 2.01 | 2.02 - 2.07 | 0.84 - 0.95 | 1.01 - 1.67 |
| distorted quads | 1.98 - 1.99 | 2.02 - 2.08 | 0.66 - 0.89 | 1.24 - 1.84 |
| triangles | 2.00 - 2.12 | 2.02 - 2.08 | 0.91 - 0.98 | 1.08 - 1.34 |
| mixed | 1.99 - 2.02 | 2.00 - 2.04 | 0.94 - 0.98 | 1.07 - 1.29 |

(ranges over rho, u, v, p in L2). The scheme is second-order accurate on every cell type and in axisymmetric form
(including the well-balanced pressure source). With Venkatakrishnan's limiter the order stays near 1-1.6 and does
not approach 2 under refinement: its threshold eps² = (K h / L)³ scale² falls like h³ while the squared cell-to-cell
differences of a smooth field fall like h², so smooth extrema are clipped more and more (Michalak and
Ollivier-Gooch 2008 discuss this and an order-preserving alternative). For smooth flows on fine meshes use the
limiter "None" or a larger K.

### 13.2 Grid Convergence Index (`aeroflowsim/gci.py`)

From three meshes h1 < h2 < h3 with values phi1, phi2, phi3 (Roache 1998; Celik et al. 2008):
e21 = phi2 - phi1, e32 = phi3 - phi2, r21 = h2/h1, r32 = h3/h2,

    p = |ln|e32/e21| + q(p)| / ln r21,   q(p) = ln((r21^p - s)/(r32^p - s)),  s = sign(e32/e21)   (fixed point)
    phi_ext = (r21^p phi1 - phi2) / (r21^p - 1)
    GCI21 = 1.25 |e21/phi1| / (r21^p - 1),   GCI32 = 1.25 |e32/phi2| / (r32^p - 1)
    asymptotic range: GCI32 / (r21^p GCI21) ~ 1.

Oscillatory convergence (s < 0) is flagged. With two meshes an assumed order and Fs = 3 are used (`two_mesh`).

### 13.3 Derived fields and node values (`aeroflowsim/post/fields.py`)

Gradients are the solver's weighted least-squares gradients with the boundary condition's face values. Vorticity
omega_z = dv/dx - du/dy; divergence du/dx + dv/dy (+ v/r axisymmetric); numerical schlieren exp(-15 |grad rho| /
max |grad rho|); shock indicator M_n = V . grad p / (c |grad p|) (a shock is where M_n crosses 1; Lovely and Haimes
1999); Cp = (p - p_inf)/q_inf (external) or p/p0 (internal). Node values (smooth contours, streamlines): the
inverse-distance mean of the cells around an interior node; at a boundary node the mean of its boundary-face states
(the mean of the inside cell and the ghost state, i.e. the boundary condition's value). Point values use the cell's
linear reconstruction phi_c + grad phi . (x - x_c); line samples are taken at the ends of each piece of the line
inside one cell, so a plot is exact per cell and shows the jumps between cells.

### 13.4 Integrals and weighting (`aeroflowsim/post/integrals.py`)

Surface element dA = dl (planar, per metre of depth) or 2 pi r dl (axisymmetric, full circle); each segment is
integrated with 2-point Gauss quadrature, exact for a linear field times the linear radius. Area-weighted average
int f dA / int dA; mass-weighted average int f rho |V.n| dA / int rho |V.n| dA (Fluent's convention); mass flow
int rho V.n dA. On a boundary the mass flow and the fluxes are the solver's own numerical boundary fluxes (stored
with every run), so a report equals the solver's balance to round-off. Volume integrals sum cell values times the
cell volume (2 pi times the per-radian volume for axisymmetric meshes). The flux balance sums mass, momentum
(with the pressure force) and energy over every boundary; for axisymmetric meshes the radial momentum is balanced by
the pressure source int p dA, reported separately.

### 13.5 Interpolation onto a new mesh and patch regions

When the mesh has changed, a run starts from the old solution moved to the new cell centres by Shepard
inverse-distance weighting of the 4 nearest old centres (scipy cKDTree): phi_new = sum w_k phi_k / sum w_k,
w_k = 1/d_k. Measured on the N2 nozzle (30 x 6 -> 60 x 12): 4,712 iterations instead of 5,087 from the quasi-1D
start, same mass flow to 4e-6 relative. The gain is modest because the residual is normalised by its first
iterations, which are already small for a good initial solution (gap register). Patch regions replace p, T, u, v in
the cells whose centroid lies in a box, circle or polygon, on top of the Initial solution of a fresh start.

### 13.6 Theory of the new validation cases (`aeroflowsim/gasdynamics.py`)

- Oblique shock: theta-beta-M relation tan(theta) = 2 cot(beta) (M1² sin²beta - 1) / (M1² (gamma + cos 2beta) + 2),
  weak root; normal-shock relations with Mn1 = M1 sin(beta) (Anderson 2003, ch. 4).
- Prandtl-Meyer: nu(M) = sqrt((g+1)/(g-1)) atan(sqrt((g-1)/(g+1) (M²-1))) - atan(sqrt(M²-1)); after a turn
  theta, nu(M2) = nu(M1) + theta; isentropic pressure ratio.
- Shock-expansion theory of the diamond airfoil: oblique shock (or expansion) at the leading edge, Prandtl-Meyer
  expansion at the shoulder on each surface; forces from the four face pressures.
- Taylor-Maccoll: behind a conical shock the flow depends on the polar angle only;
  (g-1)/2 (1 - Vr² - Vt²)(2 Vr + Vt cot(theta) + dVt/dtheta) - Vt (Vr Vt + Vt dVt/dtheta) = 0 with Vt = dVr/dtheta
  (velocities over V_max), integrated from the shock (oblique-shock state) to the cone surface where Vt = 0; the shock
  angle is found by root finding (weak branch). Checked against Sims (1964, NASA SP-3004) to 7e-5 in Cp.

### 13.7 Carbuncle metric

The cylinder validation records, as a report-definition monitor, the volume-weighted pressure in a box around the
stagnation region that contains the bow shock. The metric is its peak-to-peak change over the last 1,000 iterations
divided by its mean: a settled shock gives a tiny value, a carbuncle (a shock that keeps moving) a large one. It
separates the HLLE-blend on / off runs by orders of magnitude, unlike the earlier spatial shock-roughness measure.

### 13.8 Flow animation frames (`aeroflowsim/post/animation.py`)

A frame is the primitive state W = (rho, u, v, p) of every cell at one iteration n, stored in single precision
(relative rounding 6e-8, far below what a colour map shows; frames are never used for numbers). Every other field of
a frame (M, T, p0, Cp, schlieren, custom fields) is computed from W exactly as for the final result. For a steady run
the iteration counter is pseudo-time: the frames show the path of the iterative method (local time steps, the
implicit LU-SGS CFL ramp) from the initial state to the steady state, not a physical transient; only a time-accurate
run (one global dt) shows the real time evolution t^n = sum dt.

Automatic spacing: the number of iterations N is unknown in advance (a steady run stops when it converges), so frames
are kept at n = 0 and every k-th iteration, k = 1 at first; when more than F = 100 frames are stored, every second one
is dropped and k doubles (k = 1, 2, 4, ...). At the end k = 2^m with N / k <= F < 2N / k, so 50 to 100 frames are
evenly spread over any run, at a memory cost of at most F x 4 x 4 bytes per cell. The final state is always the
last frame. When the solver restores its last good state after an unphysical step (CFL back-off), the frames after
that iteration are dropped with it, so the frames always show the path the accepted solution took. Recording only
copies a state the solver has already computed, so it cannot change the result (`tests/test_animation.py` checks
this bit for bit).

## 13b. Compiled kernels, parallel face sums and determinism (Speed stage (Numba))

**What changed and what did not.** The equations of section 12 are unchanged. The residual
`R_i = -(1/V_i) [ sum_f s_if F(W_L, W_R; n_f) A_f - p_i G_i - S_i ]` (s_if = +1 if cell i owns face f, -1 if it is
its neighbour) is now evaluated by compiled loops (`aeroflowsim/euler/kernels.py`, Numba) instead of whole-array
NumPy formulas. The NumPy code stays as the reference implementation (`aeroflowsim/compute.py`, backend "numpy");
the tests (`tests/test_kernels.py`) require the two to agree to 1e-12 relative per residual evaluation on every mesh
type, order, limiter and with the carbuncle blend. The kernels are, in order of one evaluation:
`primitive` (U -> W), `gradients` (least squares or Green-Gauss, per cell: grad_i = sum_s a_s X_other(s) + b_i W_i),
`limiter` (Barth-Jespersen / Venkatakrishnan, min over the faces), `reconstruct` (W_L, W_R = W + psi grad . r_f),
`shock_weight` (pressure-jump sensor), `fluxes` (HLLC / HLLE blend, positivity fallback) and `face_sums`;
`time_steps` gives dt_i = CFL V_i / Lambda_i. Ghost states stay in NumPy (boundary faces only).

**Why faster.** NumPy runs each of ~40 formulas over the whole mesh in turn, writing ~40 temporary arrays to memory;
a loop does all formulas for one face while its numbers are in the CPU cache. Measured (validation/timing.md): 9-17 x
on one core, 31-70 x with 16 threads.

**Parallel face sums without races (gather).** A face's flux belongs to two cells. Adding it to both from the face
loop ("scatter") in parallel would let two threads write the same cell at once (a race); atomic additions fix that,
but then the order of additions depends on thread timing, so the last bits of R differ from run to run. Instead
each cell sums its own faces ("gather", the per-cell slot lists of `euler/geometry.py`): every number is computed by
exactly one thread in a fixed order. So a run is bit-for-bit identical for any thread count (tested with exact
array equality); the flux of each face is computed once and read twice.

**Floating-point differences from NumPy.** Sums are done in another order (e.g. the least-squares gradient sums
c_s X_s + b_i X_i with b_i = -sum c_s per cell), so results differ in the last 1-3 digits: relative differences per
residual evaluation are about 1e-15 to 1e-13, and whole runs agree to about 1e-10.

**GPU-ready rule.** Each kernel is a pure function of flat arrays with preallocated outputs, no Python objects and
no global state, and each loop iteration writes only its own cell or face: the same kernels can be ported to CUDA
(one thread per cell or face) later without changing the data layout.

References: Lam, Pitrou & Seibert (2015), "Numba: a LLVM-based Python JIT compiler", LLVM-HPC'15; Blazek (2015),
Computational Fluid Dynamics: Principles and Applications, ch. 5 (face-based data structures).

## 13c. Implicit time stepping: LU-SGS (Speed stage (LU-SGS))

**Why.** An explicit scheme may only move information about one cell per stage (CFL < ~1), so a steady flow on a
fine mesh needs tens of thousands of iterations. An implicit scheme solves for the change of the whole field at
once and can take time steps hundreds of times larger.

**The equations.** Backward Euler in time, linearised, for cell i (Blazek 2015, sec. 6.2; Yoon & Jameson 1988):

    (V_i / dt_i) dU_i + sum_f d(F_f A_f) = V_i dU_i/dt |_explicit         (right-hand side: the full residual)

The right-hand side is the SAME second-order residual as the explicit schemes, so the converged solution is
unchanged; only the left-hand side (how fast we get there) is approximated, by the first-order Rusanov
(scalar-dissipation) flux  F_f = 1/2 (F_i + F_j) . n - 1/2 lambda_f (U_j - U_i),  lambda_f = |u . n| + c. Its change
splits into a diagonal part and neighbour parts:

    D_i dU_i + 1/2 sum_{j} A_f [dF_n(U_j; dU_j) - omega lambda_f dU_j] = V_i R_i
    D_i = V_i / dt_i + omega/2 sum_f lambda_f A_f + omega c_i |G_i|

LU-SGS ("lower-upper symmetric Gauss-Seidel") solves this with one sweep forward and one backward through the
cells, without storing any matrix:

    forward  (i = 1..N):   dU*_i = [V_i R_i - 1/2 sum_{j<i} A_f (dF_n(U_j; dU*_j) - omega lambda_f dU*_j)] / D_i
    backward (i = N..1):   dU_i  = dU*_i - [1/2 sum_{j>i} A_f (dF_n(U_j; dU_j) - omega lambda_f dU_j)] / D_i

with dF_n(U_j; dU_j) = F_n(U_j + dU_j) - F_n(U_j) evaluated exactly (no flux Jacobian matrices). Code:
`aeroflowsim/euler/kernels.py` (`lusgs`), called by `EulerSolver._lusgs` (`solver.py`).

**Choices, and why** (each found necessary on the N2 nozzle; the planar MMS and the wedge did not need them):
- omega = 1.5 (Blazek recommends 1 to 2): with omega = 1 the first-order operator does not damp every error of the
  second-order residual, and the nozzle residual stalled near 1e-2; first order converged at once.
- The axisymmetric pressure source p G_i (section 12) enters the diagonal through its spectral radius c_i |G_i|.
  Next to the axis G_i (the planar cell area) is large compared with the r-weighted face areas, and an explicit
  source with large time steps went unphysical there.
- Boundary faces add to the diagonal only (their ghost state depends on the cell inside); the subsonic inlet and
  outlet are therefore treated explicitly, which slows the nozzle's convergence (an implicit boundary Jacobian is a
  later improvement, gap register).
- CFL ramp by switched evolution relaxation (SER, Mulder & van Leer 1985): CFL = CFL_0 / (normalised residual),
  between the input CFL (0.8) and `cfl_max` = 100. It follows the residual down AND up: a ramp that ignored rises
  kept a 96-CFL step after the nozzle start-up transient and never recovered. After an unphysical step the state is
  restored and the whole ramp is halved (as the explicit CFL back-off).
- Deterministic: the sweeps are sequential in the fixed cell order (Gauss-Seidel is sequential by nature); the
  residual runs in parallel. A multi-colour sweep would parallelise them but changes the convergence path with the
  colouring; the sweeps are about a third of the cost of one iteration.
- Limiter chatter: big steps amplify tiny limiter changes, so for implicit runs the stall rule freezes the limiter
  after 2 orders and 200 iterations without a new lowest residual (explicit: 3 orders, 1,000 iterations).
- **Monotone freeze** (since 19 Nov 2026). A plainly frozen limiter psi_frozen keeps its values while the gradients go
  on changing, so the reconstruction W_i + psi_frozen grad_i . r_f is no longer bounded by the neighbours. Found on
  the Mach 3 sphere: on the 2D Fine grid the stall rule froze the limiter at iteration 1,176; until then there was no
  positivity fallback, afterwards 19 faces fell back in every iteration, the wake drifted to T = 0.5 K and Mach 82
  and the run never converged (20,000 iterations). Never frozen, the same run converged in 4,815 iterations with a
  physical wake (T >= 153 K, Mach 4.6). The live limiter is therefore still computed after the freeze and

      psi_used = psi_frozen <- min(psi_frozen, psi_live)            (per cell and variable, every iteration)

  The value can only fall, so it cannot chatter (a non-increasing sequence bounded below by 0 settles); and it is never
  larger than the live value, so the reconstruction is at least as bounded as with the live limiter (Barth-Jespersen:
  no undershoot below the smallest neighbour; Venkatakrishnan: only the small undershoot its eps allows). Measured: 2D sphere
  Fine and Finer (14,400 / 32,400 cells) converge in 2,944 / 3,683 iterations with no fallback at all.

References: Yoon, S. & Jameson, A. (1988), "Lower-upper symmetric-Gauss-Seidel method for the Euler and Navier-Stokes
equations", AIAA J. 26(9), 1025-1026; Blazek (2015), sec. 6.2.4; Mulder, W. A. & van Leer, B. (1985), "Experiments
with implicit upwind methods for the Euler equations", J. Comput. Phys. 59, 232-246.

## 13d. Limiter and order of accuracy (Speed stage (LU-SGS))

With the Venkatakrishnan limiter ACTIVE (not frozen, not off), the MMS order depends on K
(`tools/limiter_order.py`, LU-SGS, residual drop 8, L2 error of p; eps² = (K h / L_ref)³ size² with the LOCAL cell
size h, as section 12 requires):

| Mesh | K | order 16-32 | 32-64 | 64-128 |
|---|---:|---:|---:|---:|
| quads | 1 | 1.71 | 1.68 | 1.72 |
| quads | 5 | 1.89 | 1.67 | 1.58 |
| quads | 20 | 2.01 | 2.01 | 2.00 |
| triangles | 1 | 1.23 | 1.03 | 0.91 |
| triangles | 5 | 1.78 | 1.08 | 0.71 |
| triangles | 20 | 2.02 | 2.02 | 1.99 |

Why: eps² ~ h³ shrinks faster than the squared jump between neighbours (~h²) near smooth extrema, so as the mesh is
refined the limiter switches on in more and more smooth cells (clipping extrema = first order there). A larger K
moves that point to finer meshes. Decision: the default stays K = 5. With K = 20 the quick validation set passes as well,
but the peak overshoot at the Mach 2 wedge shock grows from 4.5 % to 5.7 % above p2/p1, so K = 20 is recommended
(help text) for smooth flows only. The accuracy-preserving modification of Michalak & Ollivier-Gooch (2009), which
switches the limiter off only where the solution is smooth, would remove the trade-off: gap register.
Reference: Michalak, C. & Ollivier-Gooch, C. (2009), "Accuracy preserving limiter for the high-order accurate solution
of the Euler equations", J. Comput. Phys. 228, 8693-8711.

## 13e. 3D geometry: solids and stable face ids (3D geometry and meshing stage)

**Where:** `aeroflowsim/geometry_model/kernel3d.py` (Kernel3D), `operations3d.py`, `built3d.py`; validation
`validation/geometry_3d/`.

A 3D geometry is the same *history of operations* as in 2D (section 9.3), with solids instead of faces: box,
cylinder, cone, sphere, STEP/IGES import, revolve of an x-r profile about the x axis, extrude of an x-y outline along
z, transform, union / subtract / intersect, fluid or solid, enclosure (box, cylinder, sphere, optionally only y >= 0
with a symmetry plane), face names and refinement regions. Replaying the history in OpenCASCADE gives exact surfaces;
the volume, area and centroid of every body and face are OpenCASCADE's integrals over these exact surfaces (Gauss
quadrature on the B-rep), which is why `validation/geometry_3d/` agrees with the closed-form values to about 1e-15.

**Stable face ids (lineage).** OpenCASCADE numbers its surfaces 1, 2, 3 ... and renumbers them after every boolean,
and in 3D also after every transformation (found in this stage: one `translate` renumbers all faces of the body; the
volumes keep their numbers). A boundary name must therefore not be stored as "surface 7". Every face carries an id
that says where it came from (`op1:xmin`, `op2:side`, `op4:upstream` ...). After an operation that changes the
topology, each new face F is matched to the faces F_k that existed before it:

1. before the operation every face is copied (the copies are not touched by the boolean);
2. after it, probe points p_i inside F are taken: a 7 x 7 grid in F's parameters (u, v), kept only where
   OpenCASCADE says the point is inside the trimmed face, at most 6 of them;
3. each p_i is projected onto every copy: p_i *lies on* F_k when |p_i - closest point| < 1e-6 x (model size) and
   the projection is inside F_k's trimmed boundary;
4. all p_i on one F_k: F is F_k or a piece of it (several pieces: `id#1`, `id#2` ..., numbered by centroid);
   the p_i on several old faces: F was merged from them (`id_a+id_b`); on none: F is new (`op:face`).

For a transformation the copies are moved with the same transformation first, so the matching is exact. Names given
to a face id apply to the face, its pieces and faces merged from it (`Face3D.matches`). Edges are named after the two
faces they separate, `E(face a|face b)`, so they are stable too.

## 13f. Prism layers in 3D (3D geometry and meshing stage)

**Where:** `aeroflowsim/prism_layers.py` (grow_prisms), `aeroflowsim/workspace_mesh3d.py` (the mesher);
tests `tests/test_workspace_mesh3d.py`, validation `validation/mesh_3d/`.

The method is the one of the 2D inflation layers (section 8.3) and of the 3D meshers of Fluent, Pointwise (T-Rex)
and Star-CCM+: **grow the layers first, then fill the rest.** Gmsh meshes the surfaces; the layers are grown from the
wall triangles; Gmsh then fills the volume between the *top* of the layers and the other boundaries with tetrahedra.

*Column heights.* At every wall node a straight column of nodes goes into the fluid along the node normal N. With
first-layer height h, growth rate g and n layers, the j-th node is at

    H_j = s h (1 + g + ... + g^(j-1)) = s h (g^j - 1) / (g - 1),        total thickness  T = h (g^n - 1) / (g - 1)

(`Inflation.thickness`). The first-layer height comes from the smart rule for a target y+ (section 12.10):
Cf = 0.026 Re^(-1/7), u_tau = U sqrt(Cf / 2), h = y+ mu / (rho u_tau) (White 2006, eq. 6-70).

*Node normal.* N is the average of the unit normals n_k of the wall triangles around the node, each weighted by the
triangle's corner angle alpha_k there (Thürrner & Wüthrich 1998):

    N = sum_k alpha_k n_k / | sum_k alpha_k n_k |

so that a fine and a coarse triangle count the same. At a wall edge or corner (e.g. the edge of a box) the layers
measured along each face would be thinner by the cosine between N and n_k; the heights are stretched by the "mitre"
factor s = 1 / min_k (N . n_k), capped at 2.

*Edge of the wall.* Where the wall meets another boundary (a symmetry plane, an inlet or outlet plane), the column
must stay in that plane so the layers end cleanly on it. With m_1, m_2 ... the unit normals of the flat neighbouring
boundaries at the node (made orthonormal, Gram-Schmidt),

    N <- N - sum_i (N . m_i) m_i ,   N <- N / |N|

so a node where two planes meet the wall moves along their line of intersection. The flat neighbouring boundary is
then meshed again in its plane with its edge moved to the top of the layers; the side faces of the layers (quads)
fill the strip in between. A curved non-wall neighbour is refused with a message (gap register).

*Validity.* The normals are smoothed (N <- (1 - w) N + w <N of the neighbours>, w = 0.5, the plane constraint
applied again) until every prism is valid: each prism is split into three tetrahedra and each must have a positive
volume (V = (b - a) x (c - a) . (d - a) / 6 > 0); if 100 smoothing passes do not help, the layers are too thick for a
narrow gap or a tight curve and a clear error is raised. A prism is stored in VTK wedge order: the bottom triangle
(0, 1, 2) with its normal pointing out of the cell (into the wall), the top (3, 4, 5) above it; Gmsh and CGNS number
the bottom the other way round, which the exporters handle (`mesh_io.FROM_VTK`).

*Check after meshing.* The first-layer height reached is the mean of V / A over the prisms on the walls (V the prism
volume, A its wall face area): `checks.mesh_first_layer` warns if it differs more than 20 % from the requested h
(validation: 0.4 % on a sphere).

*Sizes.* The cell size away from the walls follows the same rule as in 2D, h(d) = min(h_max, h_wall + (g_size - 1) d)
(Gmsh Distance + Threshold fields), curved faces get at least n cells per full circle of the local curvature
(Gmsh's curvature rule), refinement regions are boxes, spheres or capsules (a cylinder as a row of spheres) with the
same growth outside them; no cell is smaller than 1/10 of the smallest requested size (the curvature at a cone's
apex would otherwise ask for cells of size 0).

## 13g. Mesh quality in 3D (3D geometry and meshing stage)

**Where:** `aeroflowsim/mesh_quality.py`, `aeroflowsim/checks.py`; tests `tests/test_workspace_mesh3d.py`.

The face-based measures of section 7 work unchanged in 3D (aspect ratio = largest / smallest face area of a cell,
non-orthogonality = angle between the face normal and the line joining the cell centres, neighbour volume ratio, cell
size = V / largest face area). Two measures are added for tetrahedra, the ones 3D meshers report:

*Equivolume skewness* (the skewness Fluent reports for tetrahedra):

    skewness = 1 - V / V_ideal,      V_ideal = 8 / (9 sqrt 3) R³

with R the radius of the tetrahedron's circumsphere and V_ideal the volume of the regular tetrahedron inscribed in
that sphere. With a = corner 0 and u, v, w the edges from it, the circumcentre is

    c - a = ( |u|² (v x w) + |v|² (w x u) + |w|² (u x v) ) / (2 u . (v x w))

0 is a regular tetrahedron, 1 a flat "sliver". For the other cells (prisms, hexahedra) the equiangle skewness of their
worst face is used, as in 2D, so the 2D numbers do not change.

*Smallest dihedral angle*: the angle between two faces along their common edge, theta = pi - arccos(n_i . n_j) with
n_i, n_j the outward unit normals; 70.53° (arccos 1/3) for a regular tetrahedron, near 0 for a sliver.

Checks before any run: a cell with V <= 0 is an **error** (the solver does not start); skewness above 0.95, a dihedral
angle below 5°, and a neighbour volume ratio above 10 (tetrahedra of equal edge length differ up to about 5 times in
volume at a skewness of 0.8, and the prism / tetrahedron transition adds about 2) are warnings.

## 13h. The 3D Euler solver (3D Euler solver stage)

**One solver for 2D, axisymmetric and 3D.** The finite-volume code of section 12 was written with vectors of any length
(the face normal n, the velocity u), so in 3D it solves five equations, U = (rho, rho u, rho v, rho w, rho E), with the
same residual (`euler/solver.py`), the same rotated HLLC / HLLE flux (`euler/flux.py`), the same least-squares or
Green-Gauss gradients, limiters and kernels. 2D keeps four equations and gives bit-for-bit the results it gave before.

    V_i dU_i/dt = - sum_f F(W_L, W_R; n_f) A_f,      F = [rho u_n, rho u u_n + p n, (E + p) u_n]

A 3D cell has 4 (tetrahedron), 5 (pyramid, prism) or 6 (hexahedron) faces; its centroid and volume come from the
pyramid decomposition of section 7, the face area vector from the triangles round the face centre, which closes every
cell exactly (sum of the outward area vectors = 0 to round-off) - the condition for **free-stream preservation**:
a uniform flow at 10 deg incidence and 5 deg sideslip stays uniform to 1e-13 on warped boxes of every cell type
(`tests/test_euler_3d.py`).

**Boundary conditions in 3D** (`euler/boundary.py`) are written with the face normal and work unchanged: slip wall and
symmetry mirror the normal velocity, u_g = u - 2 (u.n) n; the far field uses the Riemann invariants along n. The free
stream has an angle of attack alpha (towards +y) and a sideslip beta (towards +z):

    u = V cos(alpha) cos(beta),   v = V sin(alpha) cos(beta),   w = V sin(beta).

Two 3D-only corrections (2D unchanged, so its validated numbers stay exact):
1. **Far field at near-sonic outflow.** The Riemann state and the extrapolated state do not meet at normal Mach 1, so
   faces whose normal Mach number hovers near 1 switch between them each iteration and the residual stalls (99.9 % of
   a stalled residual sat in such cells). In 3D the two are blended over 0.9 <= u_n / c <= 1.1:
   W_b = (1 - w) W_Riemann + w W_inside, w = clip((M_n - 0.9) / 0.2, 0, 1).
2. **Residual normalisation.** Each equation's residual is divided by its largest value in the first five iterations.
   A momentum component that is zero by symmetry starts at round-off and could never "drop"; in 3D each momentum norm is
   at least 1e-3 times the largest momentum norm.

**Gradients on tetrahedra** (the key finding of the stage). The weighted least-squares gradient uses the 4 face
neighbours of a tetrahedron with weights 1/d^2; next to a boundary the boundary face centre, very close to the cell
centre, dominates. Second-order runs then oscillated or blew up near detached shocks and in slow plenum regions (a
30 deg ramp at Mach 2 stalled at 0.25 on tetrahedra but converged on hexahedra and prisms; a STEP nozzle's inlet mass
flow oscillated by 25 %). The Green-Gauss gradient (face values = mean of the two cells; section 12) does not have
this weakness: with it every such case converges with implicit LU-SGS (residual 1e-6, mass balance 1e-6). Also the
classic Venkatakrishnan eps^2 = (K h / L)^3 scale^2 grows with the cell size h; 3D far-field cells are as large as the
body, so K = 5 hardly limits there: the 3D template uses K = 1. 3D defaults: LU-SGS, Green-Gauss, Venkatakrishnan K = 1.

**Verification.** MMS (`mms.py`, section 13.1) extended with a z dependence and a third velocity (source
S = sum_k dF_k/dx_k by the chain rule, checked against central differences of the exact flux). Observed L2 order
between 12^3 and 24^3 warped boxes: hexahedra 1.97, prisms 1.87, tetrahedra 1.75 (rising with refinement).
A one-layer extrusion of a 2D mesh with symmetry sides gives the 2D residual to 1e-10 (first and second order).

**Forces in 3D** (`euler/forces.py`, `body_forces_3d`). Over the wall faces: F = sum (p - p_inf) n A,
M = sum r x (p - p_inf) n A about the moment point. Wind axes: drag direction d = (cos a cos b, sin a cos b, sin b),
lift l = (-sin a, cos a, 0), side s = d x l; Cd, Cl, Cy = F.d, F.l, F.s / (q A_ref); CMx,y,z = M / (q A_ref L_ref) and
the pitching moment Cm = -CMz (nose-up positive, as in 2D). **Symmetry planes**: a plane through the moment point with
normal along axis k mirrors the body. F is a vector: F_k cancels, the other components double. M is an axial vector
(it changes sign under a reflection differently): M_k doubles and the other components cancel. Applied once per plane
(quarter domain: drag x 4). A closed body in uniform pressure gets F = M = 0 to round-off (test).
Reference values (smart rule `reference_values_3d`): frontal area = sum over upstream-facing wall faces of n_x A
(the shadow on the y-z plane; exact when x crosses the surface once per side) x 2 per symmetry plane; length = the
largest extent of the walls across the planes; moments about a quarter of the length behind the front.

**Nozzles in 3D** (`setup.nozzle_problem_3d`): mass flow and thrust exactly as in section 12 (exit plane, and wall +
inlet), times 2 per symmetry plane; the wall radius r(x) = sqrt(y^2 + z^2) of the wall nodes gives the throat and the
quasi-1D start. A 2D axisymmetric mesh revolved by 90 deg (`simple_meshes.revolve_axisymmetric`) has cross-sections
smaller than the circle by the polygon factor n/(2 pi) sin(2 pi/n) for n segments round the axis (16 per quarter:
-0.16 %).

**3D post-processing** (`post/view3d.py`): slices and iso-surfaces by marching tetrahedra (each cell split into
tetrahedra; in a tetrahedron the scalar s is linear, the surface crosses an edge at t = s_a / (s_a - s_b); one node on
the other side gives a triangle, two a quadrilateral), only on the cells whose nodes straddle zero; 3D streamlines by
Heun's method through the inverse-distance velocity.

References: Blazek (2015) ch. 4, 6, 8; Barth & Jespersen (1989); Venkatakrishnan (1995); Roy et al. (2004);
Sims (1964); Billig (1967); Anderson (2003) sec. 10.4.

## 13i. Robust second order on triangles and tetrahedra (robust-second-order stage)

**The problem.** Second-order runs on simplex meshes (triangles, tetrahedra) at strong shocks stalled or diverged
(Mach 3 sphere on 60k tetrahedra, 10 deg cone, a 30 deg ramp on tetrahedra, the Mach 3 cylinder on Gmsh triangles)
while the same flows converged on hexahedra and prisms. One hypothesis at a time was tested on a fixed reproduction set
(`tools/robustness_cases.py`; the before/after tables are in `docs/roadmap/robust_second_order.md`). The cause turned
out to be two separate things.

**1. The gradient stencil.** A tetrahedron has 4 face neighbours, a triangle 3. A gradient from so few points (least
squares with 1/d^2 weights, or Green-Gauss with face values = mean of two cells) is noisy on irregular cells, and
next to boundaries the boundary-face point dominates. At shocks the limiter then switches on and off from iteration to
iteration and the residual stalls. The cure is a **vertex-neighbour stencil: Green-Gauss with node values**
(Barth 1991; Mavriplis 2003):

    grad phi_i = (1 / V_i) sum_faces sum_triangles t of the face  (mean of phi on t) S_t

The faces are split into the same triangles round their node mean m that define their area vector (section 7). The
mean of phi on a triangle (p, q, m) is (phi_p + phi_q + phi_m) / 3, with phi_m the mean of the face's node values.
Each triangle uses its own area vector S_t, so the formula is exact for linear fields even on non-planar quad faces.
A node value is the constant term a of the weighted linear fit

    phi ~ a + b . (x - x_node)   through the cells (and, at boundary nodes, the boundary faces) round the node,

with weights 1/d. That is the pseudo-Laplacian idea of Holmes & Connell (1989), exact for linear fields; a node with
too few or coplanar points falls back to the weighted mean. Every cell sharing a node with cell i enters its gradient:
about 20 cells for a tetrahedron instead of 4. The operator is one sparse matrix; the Numba kernel `gradients_csr`
multiplies it row by row (a gather, so the result does not depend on the thread count).
Results: the tetrahedral ramp's residual went from a stall at 0.26 to 4e-8; the cone now converges. The MMS order on
tetrahedra rose from 1.75 to 1.86 (prisms 1.82, hexahedra 1.93).

**2. The implicit update in near-vacuum expansions.** Behind a blunt body the flow expands to a small fraction of the
free-stream pressure. A large implicit (LU-SGS) step can make a cell's pressure negative in ONE update. No
reconstruction fallback sees this (it acts on face states only), so the whole solution is rolled back and the CFL
number halved, until the run gives up ("diverged"). The cure is the **per-cell update limit**, SU2's local
under-relaxation:

    dU_i -> theta_i dU_i,   theta_i = limit / max(|d rho| / rho, |d E| / E, |d p| / p)   where that ratio > limit,

with theta halved further until the pressure change is within the limit (p is not linear in U). Where no cell exceeds
the limit the update is unchanged bit for bit, and the steady solution never depends on it (dU -> 0). With 0.2 no case
of the set diverges any more.

**What did not help (recorded).** A ramp into second order only delayed the divergence. Limiter variants (freezing,
K, Barth-Jespersen) and a smooth positivity scaling of the reconstruction changed nothing. Explicit SSP-RK3 shows the
same wake behaviour, so a better implicit operator (Roe Jacobian, GMRES) was not built.

**What remains.** The inviscid wake behind a sphere or cylinder on an unstructured mesh keeps moving: about 1 % of the
cells, implicit or explicit alike, keep the residual near 1e-4. Meanwhile the forces settle (cylinder Cd constant to
5 digits, oscillation 0.06 %). The forebody quantities (shock, stand-off, Cd) are judged with the monitors settled;
the residual criterion is not met there.

**Defaults.** The 3D template uses node-value gradients, Venkatakrishnan K = 1 and an update limit of 0.2. For 2D
meshes with more than half triangles a smart rule suggests the same; the 2D defaults are unchanged (their validated
numbers stay bit for bit). The run log names the active numerics. The new input "Implicit update limit" is left out of
the project fingerprint at its old value 0 (`parameters.FINGERPRINT_NEUTRAL`), so old projects stay up to date.

References: Barth (1991), AIAA 91-0721; Mavriplis (2003), AIAA 2003-3986; Holmes & Connell (1989), AIAA 89-1932;
Economon et al. (2016), SU2, AIAA J. 54(3).

## 13j. Viscous flow: laminar Navier-Stokes, walls, Spalart-Allmaras and k-omega SST (viscous-flow stage)

**Flow model.** Input `flow_model` (Setup step, group Flow model): Euler (default; old projects), Laminar,
Spalart-Allmaras, k-omega SST. Under Euler no viscous code runs (`EulerSolver(..., viscous=None)`), so every Euler number is
unchanged bit for bit.

**Viscous flux** (`aeroflowsim/euler/viscous.py`; kernels `viscous_face_gradients`, `viscous_face_fluxes`). Per unit
area through a face with normal n:

    F_v = [0, tau . n, (tau . u + k grad T) . n],   tau = mu_eff (grad u + grad u^T - 2/3 (div u) I)

with mu_eff = mu(T_f) + mu_t, k_eff = k(T_f) + cp mu_t / Pr_t (Pr_t = 0.9), mu and k from the GasModel (section 11) at
the face temperature. The residual of a cell is sum_f (F_inv - F_v) A_f.

*Face gradient (corrected / edge-normal form, Blazek 2015 eq. 5.67; OpenFOAM, Fluent, SU2):*
grad_f = g_mean - (g_mean . t - (phi_N - phi_P)/|d|) t, t = d/|d|, d = x_N - x_P. At a boundary face the
second-order one-sided form g_f . d = 2 (phi_f - phi_P) - g_P . d is used (d from the cell centre to the face centre):
with the first-order form the Navier-Stokes MMS order on quads was 1.72; with it 1.86 (both exact for linear profiles).

*Axisymmetric* (x, r, per radian): div u = du/dx + dv/dr + v/r in tau, and the hoop stress
tau_thth = mu (2 v/r - 2/3 div u) enters the r-momentum equation as - tau_thth A (A = G_r, the planar cell area of the
well-balanced pressure term, section 12). *3D*: the same flux, no extra terms.

*Time step and implicit diagonal:* lambda_v,f = max(4/3 mu, gamma k / cp)_f / (rho_f |d . n|);
dt_i = CFL V_i / (Lambda_c,i + sum_f lambda_v,f A_f) (Blazek eq. 6.22); in LU-SGS lambda_v A is added to the diagonal
and + lambda_v A dU_j to the sweeps (a Laplacian coupling; zero for Euler, so Euler is unchanged). The convective
dissipation and the viscous terms are kept separate for the low-Mach preconditioning stage.

**Walls** (`boundary.no_slip_wall`): the inviscid ghost is the mirror state (convective wall flux = pressure only); the
boundary face value of the gradients and the viscous flux is u = u_wall (0, or a sliding x velocity), T = T_wall
(isothermal) or the inside T with the heat flux set to zero (adiabatic). Under a viscous model a wall the user has not set
becomes a no-slip adiabatic wall. Symmetry and slip walls use the mirror state: zero shear and heat flux follow from the
corrected face gradient. Axis faces have zero area.

**Wall distance** (`aeroflowsim/wall_distance.py`): exact distance from each cell centre to the nearest wall segment
(2D) or triangle (3D; polygons split round their centre), by a KD-tree on the face centres and exact point-segment /
point-triangle distances (Ericson 2005 sec. 5.1.5), with a bound (k-th centre distance - largest element radius) that
widens the search until the minimum is certain: identical to brute force (tested).

**Turbulence** (`aeroflowsim/euler/turbulence.py`; equations and constants in its docstring): SA-noft2 (TMR; Spalart &
Allmaras 1992, S_tilde limiter of Allmaras et al. 2012) and SST (Menter, Kuntz & Langtry 2003) with vorticity production
(TMR "SST-V"). Form rho Dq/Dt = div(Gamma grad q) + S, discretised with the mean flow's own face mass fluxes:
first-order upwind convection, corrected-gradient diffusion, cell-centre sources. Implicit and loosely coupled: one
symmetric Gauss-Seidel step per mean-flow iteration of
[rho V/dt + sum (max(-m_f,0) + Gamma A/|d.n|) + V J] dq_i - sum c_ij dq_j = residual_i (production explicit,
destruction on the diagonal: an M-matrix), with q_new >= 0.1 q_old (nu_tilde >= 0). Wall: nu_tilde = 0; k = 0,
omega = 60 nu/(beta1 y1^2) (Menter's 10 x 6 nu/(beta1 y1^2)). Free stream (TMR): nu_tilde = 3 nu; k = 9e-9 a^2,
omega = 1e-6 rho a^2/mu; or from the intensity Tu (k = 1.5 (Tu U)^2) and mu_t/mu. Axisymmetric: r-weighted areas and
volumes give (1/r) d/dr (r Gamma dq/dr); the strain magnitude includes the hoop strain v/r. Fully turbulent, low-Re wall
treatment only (no wall functions, no transition).

**Wall quantities** (`aeroflowsim/euler/wall_fields.py`) from the solver's own wall fluxes: traction p n - tau.n,
tau_w its tangential part, Cf = tau_w . t / q_ref, q_w = -(F_v,E - (tau.n).u_wall)/A (into the wall),
St = q_w / (rho_ref U_ref cp (T0 - T_w)), u_tau = sqrt(|tau_w|/rho_w), y+ = rho_w u_tau y1 / mu_w; pressure and
friction forces separately (their sum is the body force exactly).

**Verification.** NS MMS (`aeroflowsim/mms_ns.py`; manufactured flows of section 13.1, viscous source by
fourth-order differences of the analytic viscous flux, mu = 2 Pa s (T/300)^0.7): order 1.74-2.06 on quads, distorted
quads, triangles, axisymmetric quads and triangles, hexahedra, prisms, tetrahedra (validation/mms_navier_stokes).
Turbulence transport MMS: order 0.93-1.00 (expected 1: first-order upwind convection).

References: Blazek (2015) Computational Fluid Dynamics, 3rd ed., ch. 2, 5, 6, 7; Spalart & Allmaras (1992) AIAA 92-0439;
Allmaras, Johnson & Spalart (2012) ICCFD7-1902; Menter (1994) AIAA J. 32(8); Menter, Kuntz & Langtry (2003) Turbulence
Heat and Mass Transfer 4; NASA Turbulence Modeling Resource (tmbwg.github.io/turbmodels); White (2006) Viscous Fluid
Flow, 3rd ed.; Ericson (2005) Real-Time Collision Detection.

## 13k. Full 3D release: shock position on tetrahedra, multiple zones, 3D post-processing, 3D nozzle (full 3D release stage)

**Shock stand-off on simplex meshes: what the error is (measured).** One hypothesis at a time
(`tools/shock_position_study.py`, results in `validation/results/shock_study.jsonl`). The first question is not "which
scheme is wrong" but "what does THIS solver give on a mesh where the answer is not in doubt". A structured polar grid in
front of the Mach 3 cylinder (grid lines along the shock, converged to 1e-6) gives Delta/R = 0.7019, 0.6993, 0.6981 at
4,800, 19,200 and 76,800 cells: the mesh-converged Euler value is about 0.698, which is +7.6 % from Billig's correlation
(0.6485). The triangle mesh of the validation case gives 0.7027, 0.7 % from that converged value. So the 2D "triangle
error" is the difference between converged inviscid Euler and Billig's correlation (a fit to experiments; its error grows
at low Mach: +2.3 % at Mach 6 on the same polar grid), not an error of triangles.
(CORRECTED in section 13m: the 0.2139 R below was a low reading of the stand-off ruler on these grids; the calibrated
2D value is 0.2151 R.) For the sphere the structured axisymmetric O-grid converges to 0.2139 R (+4.4 % from Billig: 0.2142 Medium, 0.2139 Fine),
and the tetrahedra give 0.2269 R at 60k cells and 0.2236 R at 144k cells (template defaults, 8,000 iterations; the
60k value equals the 20,000-iteration one). Measured against the structured value the tetrahedral error falls from
+6.1 % to +4.5 % for h ratio r = (144k/60k)^(1/3) = 1.34, i.e. order

    p = ln(e1 / e2) / ln(r) = ln(0.0130 / 0.0097) / ln(1.34) = 1.0

(first order between the first two meshes). The third mesh (359k cells, 0.2230 R, +4.2 %) does NOT continue the trend:
from 144k to 359k (r = 1.36) the error falls only from 0.0097 to 0.0091 R. Correction of a first reading made after two
meshes: the tetrahedral stand-off converges to about 0.222 R (Richardson of the two finest at p = 1: 0.2213), about
3.5 % above the structured value. Resolution explains the larger part of the 60k-cell gap; a residual ~3.5 % gap on
tetrahedra remains, not yet explained (candidates for the next study: the residual of the unsettled wake, 2e-3 after
8,000 iterations on the finest mesh; the HLLE blend on skewed faces near the stagnation line). No scheme change was made,
so no validated number changed.

**Multiple cell zones (Fluent "cell zones", conformal interfaces).** A mesh may carry `cell_zones` = {name: cell ids}.
An interface between zones A and B is a set of ordinary interior faces f with owner in A and neighbour in B. The
finite-volume update of a cell i is

    V_i dU_i/dt = - sum_f F_f A_f s_if    (s_if = +1 if i owns f, -1 if it is the neighbour)

and each face flux F_f A_f is computed ONCE. Summing over the cells of zone A, every face inside A cancels (it appears
with +1 and -1), so

    d/dt int_A U dV = - sum_{f on boundary patches of A} F_f A_f - sum_{f on interfaces of A} F_f A_f s_f,

and the flux that leaves A through an interface is exactly the flux that enters B: conservation across interfaces holds
to round-off, with no interpolation (non-conformal interfaces would need a flux-matching step; later).
`post.integrals.zone_balance` evaluates both sums from the solver's stored fluxes (series `interface_flux`, written only
for multi-zone runs); the test checks that the zone balances add up to the domain balance to 1e-12 and that a two-zone
mesh gives the same solution as the same mesh with one zone (identical: the solver does not look at zones).
Geometry: OpenCASCADE Fragment (Gmsh `occ.fragment`) of overlapping fluid bodies splits them into pieces that share
their faces; a piece covered by several inputs belongs to the LAST one (the region priority of STAR-CCM+ and Fluent
meshing). Per zone: a name, a constant cell size (Gmsh Constant field, combined by Min), an initial condition (a start
patch of type zone) and "excluded" (the zone is removed after meshing; its interface becomes the wall `<zone>_wall`).
Prism or inflation layers take the zone of the cells they grow into (zone indices passed across interior faces).

**3D post-processing.** A field along a plane cut of the walls (Cp along a wing section): `post.view3d.wall_cut`
intersects the triangulated wall with the plane n.(x - x0) = 0. For a triangle edge from P_i to P_j with signed
distances s_i, s_j of opposite sign, the cut point and value are

    t = s_i / (s_i - s_j),   P = P_i + t (P_j - P_i),   phi = phi_i + t (phi_j - phi_i)

(exact for the linear node values on a triangle). Force report definitions in 3D (`post.integrals.forces_3d`): the
walls' (p - p_ref) n A summed, mirrored by the flat symmetry planes (x 2 each, the out-of-plane components cancel) and
projected on the wind axes of alpha and beta - the same numbers as the solver's (`euler.forces.body_forces_3d`; tested
to 1e-9).

**3D nozzle (cases/nozzle_3d).** The conical contour of `nozzle_axi` revolved by 90 degrees (two symmetry planes) or 360.
Vacuum thrust two ways: the exit-plane momentum flux F = int (rho u^2 + p) dA and the wall thrust (inlet momentum plus
the pressure force on the nozzle wall only). With a plume region the exit plane is the nozzle -> plume interface, and F
and the mass flow are summed over its faces from the solver's own interface fluxes (with sign +1 for faces owned by the
nozzle zone): the same numbers the solver used to move mass and momentum.

**3D geometry edits.** Fillet and chamfer of solid edges (OpenCASCADE BRepFilletAPI through Gmsh `occ.fillet` /
`occ.chamfer`): a fillet of radius r on a 90-degree edge of length l removes (1 - pi/4) r^2 l of volume, a chamfer of
distance d removes d^2 l / 2 (both tested to 1e-9). Split by a plane: Fragment with a large disc, the disc pieces
outside the bodies removed. A local edge size: a Gmsh Distance field on the edge curves with a Threshold from the edge
size to the largest size over (h_max - h_edge) / (growth - 1).

References: Billig (1967) J. Spacecraft Rockets 4(6); Roache (1998) Verification and Validation in Computational Science
and Engineering (Richardson extrapolation, observed order); ANSYS Fluent User's Guide, cell zones and interior faces;
Geuzaine & Remacle (2009) Int. J. Numer. Meth. Eng. 79(11) (Gmsh), OpenCASCADE BOPAlgo (general fuse / fragment).

## 13l. 3D accuracy on tetrahedra: what was wrong and what changed (3D accuracy on tetrahedra stage)

The full 3D release left four 3D validation cases failing (cone, ramp, sphere, 3D nozzle). This stage diagnosed each
one with controlled experiments (one change at a time, `tools/tet_accuracy_study.py`, every run a line of
`validation/results/tet_study.jsonl`) before changing anything. No solver code changed: three of the four causes were
the mesh and the measurement, and the fourth needs new numerics (below). Every 2D number in `validation/report.md` is
unchanged.

**Order of convergence from a mesh series.** For a quantity q on meshes with cell sizes h1 > h2 (ratio r = h1/h2) and a
known exact value q*, the errors e_i = |q_i - q*| give the observed order

    p = ln(e1 / e2) / ln(r)

and, without q*, three meshes give p from the differences (Roache 1998). With p known, Richardson extrapolation
estimates the mesh-converged value q0 = q2 + (q2 - q1) / (r^p - 1). Every cause below was found this way: if the error
falls at the order of the scheme as h falls, it is discretisation error of a coarse mesh; if it levels off, it is not.

**Ramp (tetrahedra vs hexahedra stand-off 1.83): a measurement bug plus a coarse box.** The stand-off routine
(`validation/euler3d_ramp/validate.py`, `_standoff`) averages the wall-row cells into 3n x-bins; an EMPTY bin gave
p = 0 (`bincount / max(count, 1)`), and the half-level search paired it with the next filled bin. Hexahedra have one
cell centre per three bins, so their shock "snapped" to empty bins; scattered tetrahedral centres fill most bins. A
second, cell-type-neutral measurement (pressure interpolated linearly from the cell centres along fixed lines y = h)
gave tet / hex within 1.3 % on the same solutions. Fixed: empty bins are skipped. With the fix the 16-cell box still
gives 1.125 (the stand-off is only 2 cells there); on 32 cells per side 1.018. Scored on 32 cells since 10 Nov 2026
(user's decision), tolerance unchanged. Nothing in the scheme (gradient, limiter, HLLE blend, first order) moved the
shock by more than 0.5 % on either cell type.

**3D nozzle (mass flow +2.8 %, thrust +2.3 %): five cells across the throat.** Mass is conserved (inflow / outflow
1.00001); the faceted 3D throat is SMALLER than the circle (area ratio 0.9886), so geometry cannot raise the mass flow.
Halving h (surface_size 0.2 -> 0.1, 10 cells across the throat, 46,464 cells) cuts the excess from 2.80 % to 0.51 %:
p = ln(0.0280 / 0.0051) / ln 2 = 2.5, the error of an under-resolved sonic line. The template default is now 0.1:
mass flow 1.005, thrust 1.002, Isp 0.997 (tolerance 2 %).

**Cone (shock angle 33.4 vs 31.2 deg): resolution, then the base wake.** On the validation sizes scaled by 16/n the
error falls 2.19 -> 1.85 -> 1.17 -> 0.88 deg (n = 16, 23, 32, 45): p ~ 0.8-1, the expected first order at a captured
discontinuity; Richardson of the two finest: ~31.4 deg. The angle at z = 0+ (a symmetry plane) and in the 45-degree
plane agree, so the symmetry plane is not the cause. Fix: a refinement box of 5 mm cells over the whole quarter domain
at the measured radii (x 0.02-0.19 m, r up to 0.12 m, so no azimuthal plane is favoured). That run did not converge:
comparing p ten iterations apart, the median cell changes by 2e-14, but 463 cells just behind the flat base change by
up to 8 %. The inviscid dead-air region behind a blunt base has no unique steady Euler solution; in supersonic flow it
cannot reach the measured shock (the angle was identical to 14 digits at 6,000 and 20,000 iterations). The domain now
ends at the base plane (`external_3d` input `downstream` accepts 0), the standard set-up for a Taylor-Maccoll
comparison: 129,757 cells, converged in 733 iterations, beta 31.946 deg (2.37 %, tolerance 3 %), Cp 1.45 % (tol. 2 %).

**Sphere (stand-off 0.2269 R, limit 0.2152 R): a shock instability on fine tetrahedra - NOT fixed.** Ruled out, one at a
time: the faceted wall (prism layers on the wall: 0.22694 R), the cell shape (2D axisymmetric triangles of the same 20 mm
size: 0.2142 R = the structured value), the quarter-domain axis (half domain 0.2297 R), the measurement (cell values
0.2230 vs node values 0.2269: +0.004 R), and the wake (cut off: the forebody alone, 0.2327 R). Refining at the nose
makes it WORSE (5 mm 0.2238, 2.5 mm 0.2721 R with a bulge on the axis), and neither run converges. On the forebody-only
mesh the flow behind the shock is converged to ~1e-15, while 18 cells AT the bow shock keep changing (dp up to 9e-3).
The same solver on 2D triangles of the same size converges and passes (0.2124-0.2153 R). This is the shock-instability
family of the carbuncle (Quirk 1994; Pandolfi & D'Ambrosio 2001): an upwind scheme with low dissipation on faces
aligned with a strong shock lets odd-even perturbations grow. The present cure is a pressure-jump sensor that blends
HLLC into HLLE over about two cells (section 12); on fine tetrahedra that band is not wide or not well-aimed enough
(widening it by one or two cell layers shrinks the bulge but stops convergence on the 20 mm mesh). Serious codes cure
this with a dissipation built for multidimensional shocks: rotated Riemann solvers (Nishikawa & Kitamura 2008),
shock-aligned HLLE / HLLC hybrids, or entropy-consistent dissipation on simplices. That is new numerics with its own MMS
order check and full 2D / 3D re-validation: the stage "3D shock stability on tetrahedra"
(`docs/roadmap/3d_shock_stability.md`).

**Where in the code.** `validation/euler3d_ramp/validate.py` (`_standoff`, empty bins), `cases/nozzle_3d/schema.toml`
(`surface_size` 0.1), `cases/external_3d/schema.toml` (`downstream` min 0), `validation/euler3d_cone/validate.py`
(`SHOCK_BOX`, `_shock_box`), `aeroflowsim/workspace_mesh3d.py` (`_inflate`: a clear error when prism layers cross at a
sharp tip), `tools/tet_accuracy_study.py` (the experiments).

## 13m. The Mach 3 sphere: shock-layer resolution, a ruler tested on a known shock, and tolerances from a recipe (shock-stability stage)

The sphere stand-off had failed since it was registered (0.2269 R against Billig's 0.2050 R + 5 %). This stage found
the cause with controlled experiments (`tools/shock_stability_study.py`; ledger of `docs/roadmap/3d_shock_stability.md`).
**No solver code changed** and no 2D number in `validation/report.md` moved; the flux experiments tried on the way
(rotated hybrid, HLLE everywhere) were removed again.

**1. The cells were too coarse where it matters.** Mesh sizes of `external_3d` are in reference lengths (D = 0.1 m):
the "0.02" wall size is 2 mm, and with the growth rate 1.25 the cells at the bow shock (10.7 mm ahead of the nose)
were about 4.5 mm: two cells in the shock layer. Refining the wall (the earlier series) barely changes them, because the
size at the shock is h = h_wall + (growth - 1) d. Refining the shock region itself moves the shock in:
4.5 / 2.5 / 1.25 mm give 0.2264 / 0.2186 / 0.2161 R. A captured shock is located to a fraction of a cell, so the
position error is first order in the cell size at the shock.

**2. Tetrahedra are a poor cell for a strong shock; shock-aligned cells are the cure.** On a tetrahedral mesh every
cell has at least one face skewed to the shock; an upwind flux across skewed faces creates false entropy in the gas
that crosses the shock, and near a stagnation point that error is hardly damped (Gnoffo 2009). Measured here: +0.75 %
entropy in the shock layer on tetrahedra, +0.02 % on aligned cells. Fine tetrahedra over a wide stretch of shock also
go unstable (carbuncle). The cure is in the mesh: **prism layers grown from the wall, thick enough to contain the bow
shock** (50 layers of 0.6 mm = 0.6 R here). Near the nose the shock is almost parallel to the wall, so the layers are
rows of shock-aligned cells. (Mesher: where a wall ends on the edge between two flat boundaries, e.g. the nose on the
axis of a quarter domain, the last column of thick layers runs along that edge and covers edge nodes; these are now
removed from the plane's outline, `workspace_mesh3d._drop_buried`. Thin layers cover no node: unchanged meshes.)

**3. The ruler was wrong on coarse cells.** The stand-off is read where the pressure on the stagnation line crosses
half-way between p_inf and the normal-shock value. Tested for the first time on a KNOWN shock (an exact jump at a
chosen position, averaged over each cell of the real mesh, then measured by the real routine):

| mesh | ruler | exact shock at 0.2139 R is read as |
|---|---|---|
| 3D tetrahedra, 4.5 mm at the shock | node values (`standoff_3d`) | 0.2186 R (+2.2 %) |
| 3D prism layers 0.6 mm | node values | 0.2139 R (unbiased) |
| 2D structured, Fine (spacing 0.012 R) | cells on the axis (`standoff_2d`) | 0.2127 R (-0.6 %) |
| 2D structured 480 x 480 (spacing 0.0036 R) | cells on the axis | 0.2137 R |

The "calibrated" stand-off of a run is the exact-shock position that gives the same reading on that mesh. The old
"mesh-converged 2D value 0.2139 R" was the low reading of the coarse 2D grids; calibrated, and on finer grids, the
2D axisymmetric answer is 0.2151 R, the same as 3D on comparable cells (0.2154 R). Rule: **a shock-position ruler is
only trusted where the shock layer has many cells, and is tested on a known shock on the mesh it is used on.**

**4. What the references are worth.** Billig's (1967) formula is a fit to photographs of experiments (several percent
of scatter) and lies about 4 % below inviscid theory at Mach 3. Van Dyke & Gordon (1959) solved the inviscid problem
by an inverse method (the shock is prescribed as a conic, the body follows; their "sphere" is spherical to 1 part in
1000 beyond the sonic point; stated accuracy below 1 % in all physical quantities): Delta/R_s = 0.13505 and
R_b/R_s = 0.634 give Delta/R_b = 0.2130. Mesh-converged Euler of this code is 0.215 R: +1 % from Van Dyke & Gordon and
+5 % from Billig. An Euler solver is validated against inviscid theory and against exact relations; Billig is
reported.

**5. Exact checks at the stagnation point** (`validation/euler3d_sphere/validate.py`, `exact_nose`, `nose_values`).
The stagnation streamline crosses a normal shock and then comes to rest isentropically, so

    p_nose / p_inf = (p02 / p01) (1 + (gamma - 1) M^2 / 2)^(gamma / (gamma - 1))        (Rayleigh pitot: 12.06 at Mach 3)
    (p / rho^gamma)_nose / (p / rho^gamma)_inf = (p2 / p1) / (rho2 / rho1)^gamma        (normal shock, Mach 3: 1.561)

Both are measured from the wall cells within 0.3 R of the stagnation line by a least-squares fit a + b r^2 (pressure
and entropy are even in the distance r from the line; the value on the line is a). On a known field
p = pitot (1 - 1.2 r^2 / R^2) the fit returns 1.0000 on all three meshes.

**6. Tolerances from a recipe** (the idea of ASME V&V 20, fixed in the ledger before any tolerance was computed):

    tolerance = uncertainty of the reference + numerical uncertainty of the registered mesh

The numerical uncertainty comes from three meshes with refinement ratio r = 1.5: the Grid Convergence Index of the
fine mesh (section 13.2; Celik et al. 2008), GCI = 1.25 |f2 - f1| / |f1| / (r^p - 1) with the observed order p (capped
at 1: behind a captured shock everything is formally first order), when the three values converge monotonically with
p >= 0.5; otherwise 3 x the largest difference among them. Rounded up to 0.1 %.

| quantity | coarse / medium / fine | behaviour | numerical | reference | tolerance |
|---|---|---|---:|---:|---:|
| stand-off / R (3D) | 0.21747 / 0.21633 / 0.21542 | monotone, p = 0.54 | 2.164 % | Van Dyke & Gordon 1 % | 3.2 % |
| the same vs 2D | (2D calibrated 0.21514 / 0.21497 / 0.21513: oscillatory) | | 2.164 % | 0.237 % | 2.5 % |
| nose pressure / pitot | 0.98919 / 0.99133 / 0.99405 | differences not shrinking | 1.468 % | exact | 1.5 % |
| nose entropy / exact | 1.00160 / 1.00166 / 1.00593 | differences not shrinking | 1.290 % | exact | 1.3 % |

(3D meshes: surface 4.5 / 3 / 2 mm with 22 x 1.35 / 33 x 0.9 / 50 x 0.6 mm layers, 57k / 102k / 231k cells; all three
forebodies settled to round-off.) The low observed order of the stand-off (0.54) says the meshes are not yet in the
asymptotic range; the GCI is then large, which is the honest statement of what three such meshes can prove.

**For users:** a blunt body in supersonic flow needs prism layers that reach past the bow shock (stand-off estimate:
Billig, `validation/euler3d_sphere/validate.py: billig`); with plain tetrahedra the shock stands about 5 % too far out.

References: Van Dyke & Gordon (1959) NASA TR R-1; Gnoffo (2009) AIAA 2009-599; Billig (1967); Celik et al. (2008);
ASME V&V 20-2009; Roache (1998).

## 13n. Post-processing in 3D: surfaces, integrals, lines and streamlines (3D Results workspace stage)

No solver numerics changed in this stage. This section gives the equations behind the 3D Results workspace; every
one is in `aeroflowsim/post/` (no Qt, no VTK) and is tested on a field with a known answer (`tests/test_post3d.py`).

### 13n.1 A surface is a list of triangles, each in one cell

A 2D surface is a list of straight segments; a 3D surface is a list of triangles (`surfaces3d.SurfaceData3D`):

| Surface | How its triangles are made | Code |
|---|---|---|
| boundary | the faces of the named boundaries; a quadrilateral face = two triangles | `surfaces3d._boundary_data` |
| plane | marching tetrahedra on the signed distance s = (x - x0) . n | `view3d.march` |
| iso-surface | marching tetrahedra on s = f - f0 (f at the nodes) | `view3d.march` |
| clip | the boundary triangles cut at s = 0, keeping s > 0, plus the plane as a lid | `view3d.clip_triangles` |

**Marching tetrahedra.** Every cell is split into tetrahedra (hexahedron 6, prism 3, pyramid 2). Inside a
tetrahedron s is linear, so on an edge between nodes a and b with s_a s_b < 0 the surface crosses at

    t = s_a / (s_a - s_b),      x = x_a + t (x_b - x_a),      phi = phi_a + t (phi_b - phi_a).

A point of a surface is therefore a fixed blend of two mesh nodes (`view3d.EdgeSurface`: node_a, node_b, t): the
surface is cut once and any field is put on it by the same blend of that field's node values. Only the cells whose
node values straddle zero are split, so the work follows the size of the surface, not of the volume.

**A plane through mesh nodes.** If s is exactly zero at a node, the node is neither inside nor outside and the
plane would get holes (a plane typed at z = 0 of a symmetric mesh gave no surface at all). Such nodes are counted as
just inside (s = +1e-300); the cells on the other side then contribute their face in the plane, once. If no cell is
on that side (the plane is the domain's own boundary), they are counted as just outside (`view3d.off_the_nodes`).

**The cell of a triangle** is kept (`EdgeSurface.source`). From it follow, without further numerics: colouring by
cell values, vectors on a surface, the integrals below, and the **mesh edges on a plane**: an edge between two
triangles is drawn when they belong to different cells (`view3d.cell_edges`), which gives the outlines of the cut
cells and leaves out the diagonals of the triangles a cell's cut is made of.

**Normals.** Boundary: out of the domain. Plane: the given normal (flow along it counts positive). Iso-surface:
along +grad f of the triangle's cell. The corner order of each triangle is turned to match.

### 13n.2 Integrals on a triangle surface (`integrals._surface_integral_3d`)

The value on triangle k is its cell's linear reconstruction at the triangle's centre x_k,

    phi_k = phi_c + grad(phi)_c . (x_k - x_c),

and an integral is the one-point rule  int phi dA ~ sum_k phi_k A_k,  exact for a linear field on flat triangles (the
3D counterpart of the two-point Gauss rule on a 2D segment). With V the velocity and n the unit normal:

    area              A = sum A_k
    area-weighted     sum phi_k A_k / A
    mass flow         sum rho_k (V_k . n_k) A_k
    mass-weighted     sum phi_k rho_k |V_k . n_k| A_k / sum rho_k |V_k . n_k| A_k
    momentum flux i   sum (rho u_i (V . n) + p n_i)_k A_k        (i = x, y, z)
    energy flux       sum (rho (V . n) h0)_k A_k

On a boundary the value is the boundary condition's face state, and mass flow and fluxes are the solver's own
boundary fluxes (stored with the run), so a report equals the solver's number to round-off. The triangle areas of a
quadrilateral boundary face are scaled to add up to the solver's face area. Checked: a plane across uniform flow
gives rho u A to 12 digits on every cell type, also tilted and through mesh nodes.

**Flux balance in 3D** has five rows of the flux vector: mass, three momenta, energy (the energy is the last one;
before this stage the 3D table showed the z-momentum under "Energy").

### 13n.3 The cell that contains a point; a line cut cell by cell (`sampling.py`)

A cell is a convex polyhedron; x is inside when it lies behind every face plane,

    (x - x_f) . n_out <= 0    for all faces f of the cell,

with the outward normals and face centres the finite-volume geometry already holds (`FVGeometry.slot_normal`,
`slot_offset`). `locate_3d` tests the cells with the nearest centres (k-d tree), then **walks**: from a cell, step
through the face the point lies farthest beyond, into the neighbour, until the test passes (`walk`); leaving
through a boundary face means "outside". This also finds the cell in thin prism layers, where the nearest centre is
often a neighbour's.

**Line.** x(t) = p0 + t d, 0 <= t <= 1. The boundary faces it crosses (ray-triangle test of Moeller & Trumbore 1997)
split it into stretches inside and outside the fluid; a line through a body leaves at one wall and re-enters at
another. Each stretch inside is walked from its middle: in a cell the line leaves through the nearest face plane
ahead,

    t_exit = min over faces with n . d > 0 of  ((x_f - p0) . n) / (n . d),

into the cell behind that face (`_ray_walk`). The result is one piece per cell, as in 2D: values along the line are
each cell's own linear reconstruction, the jump between cells is shown, and an integral uses two Gauss points per
piece. The cost is one step per cell crossed, whatever the mesh size.

### 13n.4 Streamlines on the face-based mesh (`streamlines.py`)

dx/ds = V(x), with V(x) = V_c + grad(V)_c . (x - x_c) in the cell c that contains x (least-squares gradients). A
velocity that is linear in space (uniform flow, solid-body rotation V = omega x r) is reproduced exactly; the only
error is the integration, classical fourth-order Runge-Kutta with the step

    dt = 0.5 h_c / |V|        (half a cell per step, h_c = cell volume^(1/3)).

After every sub-step the point is followed into its new cell with the walk of 13n.3. A line ends where it leaves
through a boundary face (the last step is halved eight times, so the line ends on the boundary to 1/256 of a step),
where the speed is zero, or after 2,000 steps; it is traced upstream and downstream of its seed. All lines advance
together (one array operation per sub-step).

Verification (rule 13, a known field first):

| Field | Expected | Measured |
|---|---|---|
| uniform flow, 5 cell types, warped | straight lines ending on the walls | off the line by 4e-16; ends within 1 % of the box size of a wall |
| solid-body rotation, omega dt = 0.17 | radius changes by (omega dt)^6 / 144 = 1.5e-7 per step | 9.5e-5 after 600 steps (16 turns): 1.6e-7 per step |

Seeds (`surfaces3d.seed_points`): n points along a line; n triangle centres at equal steps of the running area of a
plane, iso-surface or boundary (evenly spread, no random numbers, so a picture is reproducible); or a ball round a
point filled by a Fibonacci spiral on shells of equal volume (r_i = R (i / n)^(1/3)).

### 13n.5 A surface cut by a plane (`surfaces3d.cut_by_plane`, `xy._chains`)

For "Cp round a wing section" the wall (triangles) is cut by a plane. A triangle with corners on both sides is
crossed on exactly two of its edges; the two crossing points (linear along the edge, exact for the linear values on
a triangle) are joined by a segment. Points on a shared edge get one number, so the segments form connected curves;
they are put in order by walking from neighbour to neighbour, and the plot follows the section itself (upper and
lower surface are not mixed, as they would be by sorting along x).

### 13n.6 Frames of a 3D run (`animation.py`)

A frame is the primitive state (rho, u, v, w, p) of every cell as 32-bit numbers: 20 bytes per cell (measured: 4.77
MB for 238,629 cells; 59 frames 282 MB in memory, 238 MB on disk). The recorder keeps at most 400 MB, so the number
of frames is min(100, 400 MB / (20 bytes x cells)): 100 up to 200,000 cells, 20 for a million. Whole-field frames
were kept (instead of recording on surfaces only, as Fluent's solution animation does) because a surface made after
the run can then be played back too, and every derived field stays available; the price is fewer frames on very
large meshes. For playback, everything that depends only on the mesh (geometry, boundary-value operator, node
matrices, the cut surfaces) is shared between frames (`Solution.with_fields`): measured on the same wing, a frame
took 3 to 4 s and 1.5 GB each before, 0.02 s after.

## 13o. Structured multi-block meshes: blocking (structured blocking stage)

Code: `aeroflowsim/blocking/` (no Qt, no VTK; CAD faces only through `geometry_model/kernel3d.CadGeometry`).
Tests: `tests/test_blocking.py`. Study of the Mach 3 sphere on a blocked mesh: `tools/blocked_sphere_study.py`.

### 13o.1 Blocks are a topology, separate from the geometry

A blocking is a set of blocks (quadrilaterals in 2D, hexahedra in 3D) with corner VERTICES; an edge is known by its two
vertices and a block face ("side") by its vertex set, so blocks that share vertices share edges and faces with no extra
bookkeeping. The blocks are straight-sided boxes; the real shape enters only through ASSOCIATION (13o.3). This is the
ICEM CFD Hexa idea: plan the blocks in "index space", then project them onto the CAD.

Every edge carries n cells. Opposite edges of a block face must have the same n, and so must the edges joined to them
through the neighbouring blocks: following "opposite edge of a face" through all blocks gives an EDGE CLASS
(`Blocking.edge_class`), the set ICEM calls parallel edges. A cell count is set for a whole class at once, so the blocks
always fit; a spacing law is copied to the class by default ("copy to parallel").

Edits (each one operation of the blocking history, `blocking/operations.py`, replayed like the geometry history):
split (a layer of new vertices across all blocks crossed by an edge class, at a fraction of each edge), delete, merge
vertices (a hexahedral block that loses two parallel edges of one face becomes a wedge whose cells are prisms), and the
O-GRID: the selected blocks are shrunk towards their inside by a share `offset` of their width and the gap is filled by
one new block per outer face. Faces chosen as "through" are not wrapped, which gives the half O-grid (C-grid) and the
quarter O-grid at symmetry planes. New vertices and blocks are named after the operation that makes them (`k3.v2`), so
editing or inserting an earlier step renames nothing.

### 13o.2 Transfinite interpolation (`mesher.tfi_2d`, `tfi_3d`)

Once the boundary of a block is meshed, its inside is filled by transfinite interpolation (Gordon & Hall 1973). For a
2D patch with boundary curves b(u) (bottom), t(u) (top), l(v) (left), r(v) (right):

    X(u, v) = (1 - v) b(u) + v t(u) + (1 - u) l(v) + u r(v)
              - [ (1 - u)(1 - v) X00 + u (1 - v) X10 + u v X11 + (1 - u) v X01 ]

Blend each pair of opposite boundaries linearly, add the two, and subtract the bilinear blend of the corners, which was
counted twice. The result matches all four boundaries exactly. In 3D (a "Boolean sum" of three projectors):

    X = U + V + W - UV - UW - VW + UVW

U blends the two i-faces, UV the four k-edges, UVW the eight corners. An affine block is reproduced exactly with any
node clustering (tested to 1e-13).

**Blending coordinates.** u and v are not the node numbers i / n_i: with clustered edges that would fold the cells.
They are arc-length fractions (Soni 1985): with s1(i), s2(i) the fractions along the bottom and top edge and t1(j),
t2(j) along the left and right edge, (u, v) is where the line from bottom node i to top node i crosses the line from
left node j to right node j in the unit square:

    u = (s1 + t1 (s2 - s1)) / (1 - (s2 - s1)(t2 - t1)),     v = (t1 + s1 (t2 - t1)) / (1 - (s2 - s1)(t2 - t1))

A clustering on one edge is then carried smoothly across the block to the opposite edge. In 3D each coordinate is the
arc fraction along that direction's four edges, blended by the node fractions of the other two directions.

**Optional smoothing** (`mesher.winslow`, off by default): the inside is relaxed towards the solution of Winslow's
equations (Winslow 1966; Thompson, Thames & Mastin 1974), g^ij X_(xi_i xi_j) = 0 with the cofactors of the metric tensor,
by Jacobi sweeps with under-relaxation. It removes kinks but also relaxes wall clustering, so it is for badly shaped
blocks only.

### 13o.3 Association and projection (`association.py`)

A block SIDE is tied to a surface; edges and vertices follow from their sides: an edge with one tied side is projected
onto that surface, an edge where two tied sides meet lies on both surfaces (their intersection curve), a vertex on up to
three. A point is put onto several surfaces by **alternating projections** (von Neumann): project onto each surface in
turn until the point stops moving (relative change below 1e-15, at most 200 rounds). For smooth surfaces meeting at an
angle this converges linearly to a point of the intersection; it needs only the closest-point function of each surface,
so analytic surfaces (`shapes.py`) and OpenCASCADE faces work the same, and no intersection curve is ever built.

Order of the mesher (`mesh_blocking`): vertices onto their targets; edge nodes placed by the edge's spacing law along the
ARC LENGTH of the edge's real path (a curve with a parameter, or the straight edge projected onto its surfaces and
traced with 8 points per cell), then projected; face insides by TFI from their four edges, then projected onto the
face's surface; block insides by TFI from their six faces. Shared pieces are made once, so blocks fit node for node.

**Automatic association** ties every outer side to the surface its CORNERS are nearest to (probe points inside the side
break ties), if that distance is less than 0.75 x the side's diagonal. The corners decide because the user places them;
the flat middle of a block face can be far from a curved surface (a first rule using probe points only tied a far-field
box face to the body). A report lists every outer side that is tied to nothing and what will happen to it.

Measured: boundary nodes on an analytic sphere lie 5e-16 m from it; on an OpenCASCADE sphere and on a cylinder read from a
STEP file less than 1e-9 x the radius.

### 13o.4 Spacing laws (`spacing.py`)

Node positions t_0 = 0 < ... < t_n = 1 along an edge of length L, from the law's start end:

* geometric with first cell h1: sizes h1 r^k, with r from h1 (r^n - 1) / (r - 1) = L (Brent's method on log r); or a
  given ratio r; or both ends: sizes min(h1 r^k, h2 r^(n-1-k)) with one r.
* bi-geometric (as in ICEM): sizes min(h1 r1^k, h2 r2^(n-1-k), c), the middle size c solved so the sizes add up to L.
  With a split at a shock or a shear layer this clusters cells AT that place.
* tanh, one end: t = 1 + tanh(d (xi - 1)) / tanh d with d from the first cell; two ends: the stretching function of
  Vinokur (1983), whose end slopes meet the asked cells to O(1/n^2), corrected by fixed-point steps until both end cells
  are exact.
* table: given fractions (templates).

The first (and last) cell is exact to 1e-13 for every law (tested). A tanh law changes the ratio smoothly and so keeps the
largest neighbour ratio smaller than a geometric law with the same end cells.

### 13o.5 Quality: determinant and warpage (`mesh_quality.py`)

**Determinant (3 x 3 x 3).** A hexahedron is the image of the unit cube under its trilinear map X(xi) = sum_c N_c(xi) X_c.
Its Jacobian J = det(dX/dxi) is evaluated at the 27 points with xi_i in {0, 1/2, 1} (9 points for a quadrilateral; for a
prism 12 points: three corners and the centre of the triangle, at the bottom, middle and top), and the measure is
min J / max J. 1 = a parallelepiped; 0 = part of the cell squeezed flat; negative = part of the cell turned inside out. A
cell can have a positive VOLUME and still a negative determinant at a corner (tested: a hexahedron with one corner pushed
through), which is why the determinant, not the volume, guards the solver: the check `Determinant` is an error at <= 0
(the run does not start) and a warning below 0.2 (the usual acceptance level of ICEM users). Triangles and tetrahedra
have a constant Jacobian: +1, or -1 if inverted.

**Warpage** of a four-sided face: the angle between the normals of the two triangles of a split along one diagonal, the
worse of the two diagonals; per cell the worst face. 0 = flat. Warning above 45 deg. (ICEM's "volume change" is the
existing neighbour volume ratio, its "angle" the existing smallest angle.)

### 13o.6 The 2D O-grid and C-grid as blocks

`templates.o_grid_blocking` / `c_grid_blocking` make the grids of section 14 from blocks (O-grid: one block for a half
domain, three for the full ring; C-grid: six blocks, the wake cut being an edge shared by the two wake blocks). Their
blocks are filled "wall normal" (the grid lines of `structured_mesh.grid_lines`: leaving the wall at right angles with an
exact first layer), and their wall and far-field edges carry the node fractions as tables on the real curves. The nodes
agree with `structured_mesh.py` to 2e-14 m on six grids (the test limit is 1e-12). Since 16 Nov 2026 `external_2d`
makes its structured grids this way (the user's choice); `structured_mesh.py` keeps the layout and grid-line code.

### 13o.7 Mach 3 sphere on a blocked O-grid (a study, not a validation case)

Mesh: `templates.sphere_ogrid`, quarter domain, R = 0.05 m, far-field sphere 5 R, the ring split at 1.5 R: an inner shell
with equal radial cells (the shock layer) and an outer shell growing geometrically from the same size. Every radial line
is straight and every layer is a sphere, so the bow shock near the nose lies in shock-aligned cells. Three levels with
ratio 1.5 in every direction: 41,472 / 139,968 / 472,392 hexahedra, smallest determinant 0.67 / 0.76 / 0.83, mesh volume
error -0.19 % / -0.083 % / -0.037 % (second order: straight-edged cells under a sphere).

**The ruler on a known shock.** A known shock (p_inf ahead, the normal-shock pressure behind, a sphere of radius R / 0.634
like the real bow shock near the axis, Van Dyke & Gordon), averaged over each cell and read by `standoff_3d`:

| level | exact 0.2130 R | 0.2139 R | 0.2154 R | 0.2175 R |
|---|---|---|---|---|
| coarse | +0.60 % | +0.18 % | +1.08 % | +0.17 % |
| medium | +0.60 % | +0.18 % | +0.59 % | +0.67 % |
| fine | -0.14 % | +0.18 % | +0.22 % | -0.02 % |

The reading moves in steps (several exact positions read the same 0.21429 R): the crossing is found between nodes of the
axis, so the ruler's resolution is about one radial cell. Bias is at most 1.1 %, so the raw and the calibrated readings
differ by less than 1 %.

**A lesson about split rings (dented shell).** A first version of the study split the ring at 1.5 R and moved the new
VERTICES onto that sphere, but left the interior FACES between them tied to nothing. Transfinite interpolation then
filled them as flat-ish patches that sagged up to 0.3 R inside the sphere in the middle of each block face, and the
nose lies in the middle of one. On those meshes the ruler read 3 to 8 % high, the flow never converged, the total
temperature varied by up to 64 % and the nose pressure and entropy were 5 % low. Every one of these came from the mesh:
with the interior faces tied to the 1.5 R sphere all of them went away. Rule: after a split, every new interior face
must be tied to the surface it is meant to follow (Session B shows sagging faces before meshing).

**Flow (Mach 3, set-up of `validation/euler3d_sphere`, Green-Gauss and least-squares gradients, 20,000 iterations at
most).** Stand-off read with the ruler and calibrated, nose values on the stagnation line (pressure / Rayleigh pitot,
entropy p / rho^gamma / exact normal-shock value):

| mesh | gradient | iterations | stand-off / R | nose p / pitot | nose entropy | fallbacks / it (last) | time |
|---|---|---|---|---|---|---|---|
| 41k | GG | 1,900 (converged) | 0.2186 | 0.9818 | 1.0124 | 0 | 38 s |
| 41k | LSQ | 20,000 (not) | 0.2183 | 0.9819 | 1.0146 | 0 | 400 s |
| 140k | GG | 20,000 (not) | 0.2173 | 0.9867 | 1.0098 | 242 | 1,365 s |
| 140k | LSQ | 20,000 (not) | 0.2172 | 0.9873 | 1.0113 | 255 | 1,307 s |
| 472k | GG | 20,000 (not) | 0.2164 | 0.9905 | 1.0070 | 468 | 7,968 s |
| 472k | LSQ | 20,000 (not) | 0.2164 | 0.9912 | 1.0080 | 457 | 5,200 s |

Three-mesh study (ratio 1.5, `gci.three_mesh`): stand-off observed order 0.81 (GG) / 0.62 (LSQ), extrapolated 0.2141 R /
0.2134 R, GCI of the fine mesh 1.3 % / 1.7 %; nose pressure order 0.60 / 0.80, extrapolated 1.004 / 1.001, GCI 1.7 % /
1.3 %; nose entropy falls towards 1 on refinement (1.012 -> 1.010 -> 1.007, GG) without a clean order (0.21 / 0.03, so
no extrapolation is given). Orders below 1 and five of six runs stopped at the iteration limit: the GCI values are an
indication, not a verified uncertainty.

Findings: (1) the entropy error at the nose FALLS with refinement on blocked meshes, while it rose on the prism-layer meshes
of 13m (1.0016 -> 1.0059); (2) every positivity fallback lies BEHIND the sphere (x = 0.66 to 0.95 R, r = 1.0 to 1.19 R:
the expansion round the shoulder into the wake), at most 0.9 % of them on the wall, none in the forebody; they grow with
refinement and are what keeps the medium and fine runs from converging; (3) least squares runs on these meshes (it
diverged on the thick prism mesh) and agrees with Green-Gauss to 0.1 %; (4) the forebody total-temperature error falls
from 0.16 % (mean) to 0.08 % with refinement (largest 3 to 5 %, at the shock).

References: Gordon, W. J. & Hall, C. A. (1973) Construction of curvilinear co-ordinate systems and applications to mesh
generation, Int. J. Numer. Meth. Eng. 7, 461-477. Soni, B. K. (1985) Two- and three-dimensional grid generation for
internal flow applications of computational fluid dynamics, AIAA 85-1526. Vinokur, M. (1983) On one-dimensional
stretching functions for finite-difference calculations, J. Comput. Phys. 50, 215-234. Winslow, A. M. (1966) Numerical
solution of the quasilinear Poisson equation in a nonuniform triangle mesh, J. Comput. Phys. 1, 149-172. Thompson, J. F.,
Thames, F. C. & Mastin, C. W. (1974) J. Comput. Phys. 15, 299-319. Thompson, J. F., Soni, B. K. & Weatherill, N. P.
(eds.) (1999) Handbook of Grid Generation, CRC Press. Knupp, P. M. (2000) Int. J. Numer. Meth. Eng. 48, 401-420
(Jacobian-based quality measures).

### 13o.8 Blocks over the CAD of the 3D workspace (`gui/blocking_logic.py`, `kernel3d.CadGeometry`)

**The template.** For a round body in a free stream the Blocking tab suggests the O-grid of 13o.7, fitted to the
workspace geometry: the body's centre and radius come from the bounding box of its wall faces; a low side of the
enclosure that the wall TOUCHES is a cut through the body, i.e. a symmetry plane, so the centre lies on it and the
O-grid passes through it (half / quarter O-grid). The outer block is the enclosure box itself, and every inner corner
sits on the sphere on the ray from the centre through its outer corner,

    x_inner = c + R (x_outer - c) / |x_outer - c|,

so each ring block is a "frustum" between a face of the box and the matching patch of the sphere. A second shell of
blocks at 1.5 R holds the bow shock (stand-off about 0.2 R at Mach 3, so the shock lies at ~1.2 R) in evenly spaced,
shock-aligned cells; from there the cells grow geometrically to the far field with the first cell equal to the shell's
cell size (no jump in size across the shell).

**Helper surfaces.** The faces between the two shells are inside the fluid, so no CAD face can hold them; left alone
they are flat between their four corners and sag inwards by up to 0.3 R (13o.7). The blocking therefore has helper
surfaces (a sphere, cylinder or plane stored in the blocking history, never meshed); a split made `onto` a helper
moves its new vertices onto it and ties the new inner faces to it, so the mesher projects their nodes as it does for
a wall (13o.3).

**Robust projection onto CAD faces.** The mesher asks for the closest point of a face to many points. OpenCASCADE
answers with a local Newton iteration on the face's parametrisation S(u, v); started badly (a point on the seam or on
the trimmed edge of a quarter sphere) it can converge to the far side of the sphere, a whole diameter away, which once
left the nose side untied and put cells inside the body. Every answer is now checked against the nearest point of a
41 x 41 grid of samples S(u_i, v_j) over the parameter range; when the grid is nearer, the closest point is found
again by Gauss-Newton from that sample,

    J dp = p - S(u, v),   J = [dS/du  dS/dv]   (least squares),   (u, v) <- clip((u, v) + dp, bounds),

until the step moves the point by less than 1e-14 of its size. Test: 200 points round the quarter sphere, including
the seam and both symmetry planes: every answer lies on the sphere to 1e-6 R and on the ray of its point.

### 13o.9 The wake of the sphere is unsteady (why the steady run does not converge)

Steady runs of the blocked Mach 3 sphere stall in the wake while the forebody is converged to round-off (structured
blocking ledger 12-16). A time-accurate run (one global time step, SSP-RK3, 30 D/U) answers whether that is physics
or numerics: the rear-surface pressure oscillates with Strouhal numbers St = f D / U of about 0.37 and 0.19 on both the
coarse and the medium mesh, and the amplitude grows from 0.2 % to 12 % rms when the mesh is refined (less numerical
dissipation), while the nose pressure is steady to 1e-8. The separated wake behind a sphere is unsteady (vortex
shedding behind bluff bodies is at St ~ 0.2 in subsonic flow, e.g. Achenbach 1974; supersonic sphere wakes show
unsteady recirculation as well); an inviscid computation separates through numerical dissipation, which also sets the
amplitude, so the wake numbers of an Euler run are not validated quantities. The validated quantities (stand-off,
nose pressure, entropy) are forebody quantities and are steady.

### 13o.9a Convergence judged on the forebody ("Monitors only", `euler/forces.front_drag`, `checks.unsteady_wake`)

When part of a steady run is physically unsteady (13o.9), the residual cannot fall to 1e-6 however long the run, but
the quantities upstream of the unsteady region can be fully converged. Commercial codes let the user judge convergence
on monitors of the quantities of interest; here: Numerics > Convergence judged on = "Monitors only (unsteady wake)".
The run is then converged when the residual has dropped 2 orders (it has really started) and the STEADY-PART monitors
of the template have settled (relative change below the monitor tolerance over the monitor window). External flows
use two forebody monitors:

    Cd_front = factor * sum over wall faces with n . d > 0 of (p_f - p_inf) (n_f . d) A_f / (q_inf A_ref)
    Cp_max   = (max_f p_f - p_inf) / q_inf

with n the face normal pointing out of the fluid (into the body), d the free-stream direction and factor = 2 per
symmetry plane. Only faces that face the flow enter Cd_front, so a moving base pressure does not change it; Cp_max is
the stagnation pressure. The validity check "Unsteady wake" compares the change of the total Cd, Cl over the window with
the forebody monitors: forebody settled and total moving = unsteady wake, reported with its amplitude. In inviscid flow
the separation point and the wake are set by numerical dissipation (no boundary layer), so wake quantities are not
used; their validation needs viscous, time-accurate runs (unsteady-flow stage).
Tests (`tests/test_unsteady_wake.py`): uniform wall pressure p0 on a closed polygon gives Cd_front = (p0 - p_inf) 2R /
(q A_ref) to 1e-12, independent of the base pressure; synthetic monitor histories: steady -> no warning, oscillating
Cd with steady forebody -> warning with the right amplitude, unsettled forebody -> not called a wake.

### 13o.10 The butterfly O-grid of a duct or nozzle (`templates.duct_butterfly`, `blocking_logic.suggest_duct`)

A polar grid of a round duct (cells bounded by radii and circles) has a singular line on the axis: the cells there
are wedges whose faces shrink to zero, the time step of the axis cells is tiny and the axis needs special treatment.
The butterfly (ICEM's name) avoids it: every cross-section is a square CORE block of half-width c R (c = 0.55) about
the axis, and a ring of blocks between the core and the wall. In a quarter domain the ring is two blocks (from the
core corners (c, 0), (c, c), (0, c) to the wall points at 0, 45 and 90 degrees); in the full duct four. All cells are
hexahedra of comparable size, grid lines reach the wall at about right angles, and no line is singular.

Along the axis the blocks are cut at stations x_0 < x_1 < ... found from the wall: the inlet, the end of the
constant-radius inlet (where r starts to fall), the THROAT (smallest r) and the exit. A block face lies exactly in
the throat plane, where the flow becomes sonic, so the cells there do not straddle the sonic line. The vertices on
the wall sit at the wall radius of their station; between the stations the ring faces are projected onto the CAD
wall, so the cells follow the contour. The cells per segment come from a target cell length equal to the cell size
round the circumference at the narrower end, h = (pi / 2) r_min / n_around.

Test (analytic surface of revolution, `shapes.Revolved`: the closest point keeps the angle round the axis and is the
closest point of the profile in that meridian plane): with n cells on a quarter circle the cross-section is a
polygon of 4 n sides, whose area is A_poly / A_circle = 4n sin(2 pi / 4n) / (2 pi); the mesh volume divided by the
exact duct volume equals this factor to 2e-3 for n = 4, 8, 16, and tends to 1.

### 13o.11 Structured multi-block CGNS (`blocking/cgns.py`)

Each block is written as a CGNS structured zone (SIDS, CGNS Steering Committee): node arrays x(i, j, k) with i
fastest, a boundary condition per tied side (PointRange of 1-based node indices) and a GridConnectivity1to1_t per
side shared with another block. The connection carries a TRANSFORM T, a signed permutation of the index directions:
the donor index of a node on the interface is

    Index_donor = T (Index - Begin) + Begin_donor,   T_ab = sign(t_b) if a = |t_b| - 1, else 0,

where t = Transform. It is found exactly from the node numbers the two blocks share (the mesher makes a shared face
once): the normal direction maps to the donor's normal direction (positive when leaving one block through its
"max" side enters the other through its "min" side), and each in-face direction to the donor direction along which
the next node of the face lies. Test: the file is read back, every node of every PointRange is mapped through T and
compared with the donor's node: the coordinates agree to 1e-12 m (two boxes, the sphere O-grid, and a full butterfly
duct whose neighbouring blocks are turned against each other).

### 13o.12 Re-meshing only what an edit changed (`mesher.MeshCache`, `workspace_mesh.geometry_key`)

The mesher builds a blocked mesh piece by piece in a fixed order: vertices, edges, faces, blocks. Each piece's nodes
depend only on a small set of inputs:

    vertex: its position, its tie (point / curve / surface) and the geometry;
    edge:   the coordinates of its two end nodes, its cell count, spacing law and tie, and the geometry;
    face:   the coordinates of its rim nodes (the four edges), its tied surface, and the geometry;
    block:  the coordinates of its boundary nodes and the number of smoothing sweeps.

Each piece is stored under a FINGERPRINT (a BLAKE2 hash of exactly these inputs, coordinates by their bytes). After an
edit the mesher walks the pieces in the same order; a piece whose fingerprint is stored takes its nodes from the
store, any other is projected and interpolated again. Because the order and every node coordinate are the same, the
mesh is identical bit for bit to one made from scratch, and an edit recomputes only the pieces it touches and the
pieces downstream of them (moving one vertex changes its edges, so their faces, so their blocks). The geometry enters
as a key: the document's operations without the blocking, the template and its inputs, and the contents of every
imported file (SHA-256); a changed key recomputes everything projected. The store lives in the warm helper process
and holds one mesh (memory: about one mesh's nodes). Tests: no edit recomputes nothing; moving one far-field vertex
recomputes fewer than half of the pieces and equals the mesh from scratch; a spacing-law edit on the nozzle the same;
a changed template input changes the key. Measured: a repeated mesh 2.4 -> 0.4 s (nozzle), 2.6 -> 1.3 s (sphere; the
rest is the CAD replay and building the faces of the mesh).

### 13o.13 Smart spacing rules (`blocking/smart_spacing.py`) and safe spacing laws

Three rules, each a small function returning suggestions with reasons; nothing changes until the user applies one
(one undo step), as for every smart rule:

1. **Size jumps along a grid line.** Two edges at a vertex continue one grid line when they lie in NO common block
   (two edges of one block are different index directions; +x and -x of a regular grid share no block) and point
   more than 120 degrees apart (the grid line of an O-grid bends where it crosses the shell). If the cells on the
   two sides differ by more than 1.3 (truncation error of a stretched grid grows with the size ratio; Thompson,
   Soni & Weatherill, Handbook of Grid Generation, 1999, ch. 2), the edge with the larger cells gets a geometric law
   starting with the smaller cell at that vertex (keeping a clustered far end), with more cells until its growth is
   at most 1.25.
2. **Steep growth along an edge.** Cells growing by more than 1.4 from one to the next (for example a clustered law
   kept while the cell count was lowered): more cells, the same law, growth at most 1.25.
3. **First cell for y+ = 1 (viscous runs).** Edges leaving the wall start with the flat-plate height for y+ = 1
   (smart_rules.first_layer_height) and grow by at most 1.2; the cell count needed is
   n = ceil(ln(1 + L (r - 1) / h) / ln r). Wall vertices are found by their distance to the wall's triangles
   (closest point on a triangle, Ericson 2005, 5.1.5), within 2 % of the wall size (above the chord error of the
   drawing triangles, 1.4 % of R on a sphere).

The built-in templates pass rules 1 and 2 at every level (tested). Applying rule 1 to the first butterfly template
found two real defects, fixed in the template: a jump of 7 at the end of the inlet (each segment had equal cells
sized from its smallest radius) and of 2 at the core corners. Now the core half-width is c = h / (h + n_radial)
(h = cells along a core side), which makes the core cells c R / h equal to the ring cells (1 - c) R / n_radial; and
along the axis each segment grows geometrically from its smaller end: with end cells s < S and length L the ratio is
exactly r = (L - s) / (L - S) and n = 1 + ln(S / s) / ln r (capped at growth 1.2), so the size is the same on both
sides of every cut.

**Laws never give a negative or vanishing cell.** A random test of 3000 laws found two defects of `spacing.py`: a
two-sided geometric law whose end cells are too different for the cell number (the cells grow from both ends, so
the larger end cell is out of reach; forcing it made the next cell negative, e.g. -0.5 m), and a one-sided tanh law
whose first cell is larger than the average (the far cells shrank to round-off, i.e. zero). Every law result now has
strictly increasing nodes with no cell below 1e-10 of the edge, or the law is refused in plain words.

**The shell holds the bow shock.** The sphere template places the shell of shock-aligned cells at
max(1.5 R, R + 1.4 Delta) with Billig's stand-off Delta = 0.143 R exp(3.24 / M^2) (Billig 1967) for the case's Mach
number; a shell that does not fit in the enclosure with margin is refused with the enclosure size needed, and a
blocking made for another Mach number is reported as stale.

### 13o.14 The cone O-grid (`templates.cone_blocks`, `blocking_logic.suggest_cone`)

A pointed cone has two difficulties: the tip (a point of infinite curvature) and the axis upstream of it. A polar
grid puts a singular line on the axis; mapping one flat block face over the tip folds it (the nodes of the face
crowd round the ring instead of covering the cap: determinant -0.87 measured in the full domain). The template
therefore wraps an elongated CORE block that lies inside the body with one ring of blocks out to the enclosure:

    front face of the core: on the cone between the tip and a ring at x1, with the TIP AS A CORNER of the face;
    side faces: on the cone from x1 to the base;  back face: on the base (or passed through when the domain ends there).

In half and full domains the enclosure is first cut at y = 0 and z = 0, so the tip is a corner of every front face
in every domain. x1 makes the cells from the tip as long as those along the body: x1 = L h / (h + n_axial) with h
= n_around / 2 cells on every 45-degree arc. Where three faces meet on the cone at the diagonal corner of the front
face, the corner is placed 30 % further along the cone (smallest determinant 0.11 -> 0.23). The radial cells start
at a tenth of the axial cell length and grow smoothly to the enclosure; the three levels are one refinement family.
Tests: hexahedra only; determinant > 0.2 in the quarter, open-end, half and full domains and at all levels of the
real CAD cone (0.24 - 0.45); wall nodes on the cone to 1e-9 L (inside the base disk on the base plane); the mesh
volume converges at second order to the exact box - cone volume; the template passes its own spacing rules.

The drawing triangulation of the 3D workspace sized triangles by curvature with no smallest size; at the cone's tip
it asked for zero-size triangles, Gmsh failed and every face of the geometry was left undrawn. The smallest drawing
size is now 1/1000 of the largest.

### 13o.15 Mixed meshes: blocks near the body, tetrahedra outside (`mixed_mesh.join_tetrahedra`)

Hexahedra are best where the flow has a direction (the shock layer, the wall); far away any cell will do, and
tetrahedra fill complicated space with no blocking effort. A mixed mesh keeps blocks near the body and fills the rest
of the fluid with tetrahedra, joined NODE FOR NODE (conformal), so the solver needs no interface treatment and
conservation across the join is exact (a face shared by a hexahedron's pyramid and a tetrahedron is an ordinary
interior face).

**When.** The user deletes the outer blocks (or builds blocks that end inside the fluid): the outer block faces tied
to no surface (boundary "unnamed") become the INTERFACE, and when the blocks' volume is smaller than the fluid's
(by more than 0.1 %), `workspace_mesh.with_tetrahedra` makes the mixed mesh. Otherwise nothing changes.

**1. Pyramids.** A quad cannot be a tetrahedron's face, so every interface quad gets a pyramid: base = the quad,
apex on its outward normal at height h = min(0.5 x mean edge, 0.8 x shortest edge). Its four triangles (the caps)
are what the tetrahedra see. The height was chosen by a study on the quarter sphere (worst neighbour volume ratio /
worst non-orthogonality among the tetrahedra; the pure tetrahedral mesh of the same case: 5.1 / 61 deg):

    h / mean edge   0.15         0.3          0.5          0.7
    volume ratio    9.1          6.5          5.6          7.8
    non-orth. tet   74.5 deg     68.0 deg     68.2 deg     69.9 deg   (99th percentile 70.9 / 56.1 / 50.7 / 52.9)
    non-orth. pyr   74.5 deg     61.7 deg     46.0 deg     36.4 deg

Low pyramids make thin tetrahedra on their caps; tall ones deep grooves between neighbouring pyramids; 0.5 is best.

**2. Symmetry planes (the open design point of ledger 18, settled).** In a quarter or half domain the blocks lie on
the symmetry planes. The part of a plane outside the blocks' FOOTPRINT is meshed again in its plane (Gmsh, with
exactly the given boundary nodes), its outline made of (a) the plane's own boundary edges whose midpoint lies more
than a quarter of their length outside the footprint, split where the interface outline ends on them, and (b) the
footprint's boundary edges that belong to an interface quad and lie inside the plane or on its edge. An interface quad
with an edge in the plane gets its apex direction turned parallel to the plane, so the apex never crosses it (an
O-grid meets the plane at right angles, so the normal is already parallel). The alternatives were rejected: an apex
projected into the plane degenerates exactly for quads at right angles to the plane (the usual case), and a row of
prisms along the plane adds cells and a second transition for nothing. The same rule handles a flat WALL the blocks
end on (a nozzle exit on its base): there the interface quads lie in the wall's plane and the footprint's outline is
the lip, at whatever node spacing the blocks have (test: lip at 0.05, base at 0.1).
A flat surface the blocks cover completely (an inlet) is dropped; a curved surface the blocks lie on (the body) is
recognised by distance (every triangle centre within one edge length of the blocks' boundary nodes) and dropped; a
curved surface the blocks cover only partly is refused in plain words (only flat boundaries can be shared).

**3. Tetrahedra.** The caps, the re-meshed planes and the untouched outer surfaces must form a closed surface (every
edge used by exactly two triangles; refused otherwise). Gmsh gets it as DISCRETE surfaces (its triangles are kept,
node numbers too) and fills it with tetrahedra whose size grows from the interface like the tetrahedra round a wall:
h(d) = min(h_max, h0 + (g - 1) d) (h0 = mean interface edge, g = the template's growth 1.2, d = distance from the caps).
Without this field Gmsh grew the cells from the small caps too fast (worst neighbour volume ratio 8.1, now 5.6).

**Checks before the mesh is returned:** every cap and outer triangle is a face of exactly one tetrahedron (Gmsh added
no point on the boundary), every cell volume is positive, and Mesh.from_cells checks that every face is shared by two
cells or lies on a patch. Zones: "blocked" (hexahedra) and "tetrahedra" (pyramids + tetrahedra) in Mesh.cell_zones.

**Tests** (`tests/test_mixed_mesh.py`): quarter sphere in a small box joined to a large quarter box (volume = box -
sphere to the faceting error 4e-6; the symmetry patch exactly in the two planes; closed boundary; no hexahedron shares
a face with a tetrahedron); a duct of hexahedra whose exit joins a tetrahedral plume region with the base wall drawn
at twice the duct's spacing (volume exact to 1e-12, the base ends at the duct's lip nodes); an open outer boundary and
a missing interface are refused in plain words; the external_3d sphere through mesh_for (24,192 hexahedra + 864
pyramids + 17,560 tetrahedra in 1.8 s, volume = CAD fluid volume to 6e-7).

**Not for wing tips.** Where the interface cuts through cells clustered at a wall (a wing's tip plane cuts the
wall-normal clustering of a C-grid), the interface quads are long and thin and no pyramid / tetrahedron can follow
them (tried: non-orthogonality 90 deg). Blocks must then continue past the tip (the wing C-grid template, open).

### 13o.16 The wing C-grid and its open tip (`templates.wing_blocks`, `blocking_logic.suggest_wing`)

**Root to tip.** In every cross-section (x along the chord, z up) six blocks: front upper A-LE-UP-U0, rear upper
UP-TE-UT-U0, wake upper TE-W-UW-UT and their mirror images below. The leading edge is a corner of two blocks (90 deg of
fluid each), the sharp trailing edge of four, the wake line runs from the trailing edge to the outflow. UP / LO are the
surface points within 1-15 % chord whose normal points most nearly at the box's front corner, so the block edge UP-U0
leaves the wall at about right angles.

**Beyond a flat tip** (the box goes on past the tip, as the enclosure tool always makes it) the six blocks go on to the
far side and the wing's outline is filled by four cap blocks around an inner point X on the chord line below UP / LO:

    nose:  cu = (LE, UP, X, X)   cl = (LO, LE, X, X)      polar quarter-discs, collapsed at X (prisms along X)
    rear:  ru_cap = (UP, TE, TE, X)   rl_cap = (X, TE, TE, LO)   collapsed at the sharp trailing edge (prisms along TE)

Counts round the outline are front, rear, rear, front: no single quadrilateral can take them (opposite sides would
need n_front = n_rear), and a quadrilateral with a corner at the round nose has 180 deg there. Collapsed edges give
prisms (`mesher._wedge`) where the geometry is a point anyway: X (four 90-deg corners round it) and the sharp trailing
edge. The tip face is covered by lines over the tip from the upper to the lower outline (the C-O surface grid); the
wall-normal direction of the tip face is the span direction of the cap blocks (h_tip, geometric).

**Straight prisms beyond the tip.** The outline on the far side is an exact copy of the tip's (`Blocking.copy_edge`:
the edge's nodes are the source edge's nodes moved by the vertex offset, ends included). Beyond the tip the cells are
up to 2.6 m long and 0.1 mm thick near the trailing edge (the wall clustering carried to the far side); a difference
of 10 um between the two ends twists such a needle enough that its centroid moves along y and the face
non-orthogonality reaches 90 deg (measured, design 2d of the stage log). With exact copies every cell is a right prism.

**Spacing without jumps.** Along each grid line the cell size is continuous (the template passes its own smart
spacing rules, 13o.13): h_le = the front cells' own size at UP / LO; along the chord h_le -> h_te = h_le / 2 (tanh);
across the cap h_le at X (where the line continues the chord line X - TE) -> h_wall at the outline (where it continues
as a wall-normal line); box sides start with the last cell of the line they continue; the wake and the span beyond the
tip have enough cells for growth <= 1.2 at the coarse level, times 1.5 per level (one refinement family).

**What is left: a volume ratio at the tip's trailing edge.** Next to the sharp trailing edge the tip face is
h_te tan(theta_TE) thick, the cells outside it h_wall tall: neighbour volume ratio about 2 h_wall n_across /
(h_te tan theta_TE): 220 / 323 / 521 on the M6 (coarse / medium / fine), in one row of prisms along the tip's trailing
and leading edge lines (600 cells at coarse). Clustering the outside cells at the trailing edge was measured: it moves
the defect into 16,000 skewed far-field cells (> 50 deg), so it is not done. Everywhere else: non-orthogonality 47 deg,
the same beyond the tip as root to tip, determinant >= 0.41, volume ratio 1.8.

Failed designs (measured, ONERA M6 coarse): tetrahedra beyond the tip (interface through wall-clustered cells: 90-deg
slivers, volume ratio 1,189); one cap block (counts); three caps with a thin rear cap mapped as a quadrilateral (folds,
179 inverted cells); a cap collapsed at the round leading edge (flat prisms, 89 deg); helper surfaces for the whole
outline beyond the tip (inverted cells at the nose); Winslow smoothing (90 deg). Details: docs/roadmap/wing_tip_blocking.md.

## 14. New shapes, nozzle contours and intakes (Shapes, grids and mesh import stage, part 1)

Code: `aeroflowsim/shapes/` (one `.toml` + `.py` per shape), `aeroflowsim/nozzle_contours.py`,
`aeroflowsim/intake_theory.py`. Tests: `tests/test_shapes_new.py` (each shape against its defining equation).

**Nose cones of revolution** (`nose_cone.py`; x from the tip, L length, R base radius, y radius):

- Haack series: θ = arccos(1 − 2x/L), y = R √[(θ − sin 2θ / 2 + C sin³θ) / π]. C = 0 is the von Kármán
  (LD-Haack) nose, C = 1/3 the LV-Haack nose (Crowell 1996). At mid-length θ = π/2, so the von Kármán radius is
  exactly R/√2 (tested).
- Ogives: the profile is a circular arc through the tip (0,0) and the base edge (L,R). Tangent ogive: radius
  ρ_t = (R² + L²)/(2R), y = √(ρ_t² − (L − x)²) + R − ρ_t, tangent to the cylinder at the base. Secant ogive: a
  larger radius ρ = k ρ_t (k > 1), the arc cuts the cylinder at an angle (the circle's radius is recovered by a
  least-squares circle fit in the test).
- Power series y = R (x/L)ⁿ; parabolic series y = R (2x/L − K (x/L)²)/(2 − K); ellipse y = R √(1 − ((L − x)/L)²).
- **Spherical blunting.** A sphere of radius r_n with its centre on the axis touches the profile at x_t where the
  normal to the profile passes through the centre. With slope y′ the normal meets the axis at x_t + y y′, and the
  radius is y √(1 + y′²). So x_t solves y(x_t) √(1 + y′(x_t)²) = r_n (a root find); the profile in front of x_t is
  replaced by the sphere. The blunt body is shorter than the sharp profile.

**Blunt bodies.** Sphere; hemisphere-cylinder; spherically blunted cone (sphere tangent to a cone of half-angle θ:
centre x_c = r_n / sin θ, tangent point (x_c − r_n sin θ, r_n cos θ)); sphere-cone capsule: a spherical forebody
(radius R_n), a shoulder arc (radius r_s) tangent to it from inside, and a conical afterbody (half-angle θ_c)
tangent to the shoulder. Tangency from inside needs the shoulder centre at distance R_n − r_s from the sphere
centre and at height R_b − r_s, which gives sin α = (R_b − r_s)/(R_n − r_s) for the polar angle α of the tangent point.

**Biconvex airfoil.** Two circular arcs through the edges, sagitta s = tc/2, half-chord a = c/2, radius
R = (a² + s²)/(2s); area = 2 R² (Θ − sin Θ cos Θ) with sin Θ = a/R (tested to 1e-6).

**NACA 5-digit airfoils** (`naca5.py`): digits LPSTT, design lift coefficient 0.15 L, standard (S = 0) or reflex
(S = 1) camber line with the constants r, k₁ (and k₂/k₁) of the table (Abbott and von Doenhoff 1959; values as
printed on Wikipedia, "NACA airfoil", for c_li = 0.3). Standard: y_c = k₁/6 (x³ − 3r x² + r²(3 − r) x) for x < r,
y_c = k₁ r³/6 (1 − x) after. Reflex: y_c = k₁/6 [(x − r)³ − (k₂/k₁)(1 − r)³ x − r³ x + r³] for x < r and
k₁/6 [(k₂/k₁)(x − r)³ − …] after. For another L the camber is linear in k₁, so k₁ is scaled by L/2. The thickness is
the 4-digit distribution put on perpendicular to the camber line. **Independent check** (thin-airfoil theory): the
ideal lift of a camber line is c_li = 2 ∫₀^π (dy_c/dx) cos θ dθ with x = (1 − cos θ)/2; the tabulated lines give
0.3000 to 0.3001 (230, 240, 250), 0.302 (220), 0.308 (210: the printed r = 0.0580 has only three digits and the
line is very sensitive to it), 0.301-0.305 (reflex), and 0.4501 for L = 3. The peak of the standard camber line is at
x = 0.05 P to 2e-4.

**Rao bell nozzle** (`nozzle_contours.bell_nozzle`). Throat radius R_t, two throat arcs (upstream radius
1.5 R_t, downstream radius 0.382 R_t), then a parabola from point N (wall angle θ_n at the end of the downstream arc)
to the exit E (angle θ_e). The parabola is written as a quadratic Bézier curve with P₀ = N, P₂ = E and control point
P₁ at the crossing of the tangent at N and the tangent at E; it leaves N with slope tan θ_n and arrives at E with
slope tan θ_e. The length is L = L_f R_t (√ε − 1)/tan 15° (L_f: fraction of a 15° cone, typically 0.75-0.85).
θ_n and θ_e come from Huzel and Huang's chart (plot 4-16); the chart was digitised by D. Sd (pygasflow, plot-4-16-data) and
every second point is stored in `RAO_THETA_N` / `RAO_THETA_E` (L_f 0.6 to 1.0, ε 5.2 to 50.3). **These are chart
readings, good to about ±0.5°**; outside the range the user types the angles. The throat-arc radii are from the
Georgia Tech AE 6450 lecture notes (Seitzman), the chart reference length from Huzel and Huang.

**Minimum-length nozzle by the Method of Characteristics** (`nozzle_contours.moc_min_length_nozzle`; Anderson,
*Modern Compressible Flow*, ch. 11). A sharp-corner sonic throat turns the flow by θ_max = ν(M_e)/2 in a centred
expansion fan; the wall then straightens it. Along a left-running characteristic C⁻ (slope θ − μ) the quantity
K⁻ = θ + ν is constant, along a right-running one C⁺ (slope θ + μ) K⁺ = θ − ν. With the fan split into n
characteristics θ_k = kθ_max/n, characteristic number m reflected off the axis has K⁺ = −2θ_m, and C⁻ number k has
K⁻ = 2θ_k, so node (k, m) has θ = θ_k − θ_m and ν = θ_k + θ_m; positions follow from intersecting two straight
characteristic segments with the slopes averaged between their ends. The wall point m is where C⁺ number m, continued
past the last C⁻, reaches the wall, with the wall angle equal to the flow angle there. **Check:** the exit height
ratio y_e/h must equal the isentropic A/A* for the design Mach number; with n = 100 it agrees to 0.2 % (M = 2.4, 3,
γ = 1.4; M = 4, γ = 1.3) and the error falls by a factor of about 2.4 for each doubling of n. Axisymmetric MOC is not
implemented (gap register).

**External-compression intakes** (`intake_theory.py`). Ramp i turns the flow from the angle of ramp i − 1 to δ_i; the
shock angle β from the flow in front comes from the θ-β-M relation tan θ = 2 cot β (M² sin²β − 1) /
(M² (γ + cos 2β) + 2) (Anderson 2003, eq. 4.17); the shock leaves the ramp corner at the absolute angle δ_{i−1} + β.
*Shock on lip*: with one ramp the lip is on the shock line y = x tan ε₁; with two or more it is at the crossing of
shocks 1 and 2, and the miss distance of every other shock from the lip is reported. For a spike (cone) intake the lip
radius is x tan β with the conical-shock angle β from the Taylor-Maccoll solution (`gasdynamics.taylor_maccoll`, the
same code validated against Sims' tables). The rule is a smart rule: shown with its reason and an Apply button, never
automatic. **Limitation:** a ShapeProfile is one closed outline, so the cowl is joined to the centre body by a solid
rear block and the duct is a dead-end pocket; the outlines are for the shock system and the capture, not the duct flow.

### Structured O-grids and C-grids (Shapes, grids and mesh import stage, part 2)

Code: `aeroflowsim/structured_mesh.py`; tests: `tests/test_structured_mesh.py`; selected in the Mesh step of
`external_2d` (input *Mesh type*). The grids are made in NumPy (not Gmsh transfinite blocks, see the ledger for why):
one block of (i, j) points, quadrilateral cells, patches named `wall`, `farfield`, `symmetry` / `axis` exactly as in
the unstructured mesh.

**One grid line.** For every i there is a wall point **P** (with unit wall normal **n**, fluid on the left of the
direction of travel, n = (−t_y, t_x)) and a far-field point **Q**. With D = |**Q** − **P**| and **e** = (**Q** − **P**)/D
the point j of the line is

  X_ij = P_i + D s_j u_ij,    u = (1 − w) n + w e, normalised,    w = s^0.7,

with s_j a geometric series: s_1 D = h₀ is the first layer height *exactly*, and the ratio r makes n layers end exactly on
**Q**, h₀ (rⁿ − 1)/(r − 1) = D (solved per line by bisection). The line leaves the wall at a right angle (w ≈ 0) and bends
towards **Q** (w → 1). The ratio is a result, checked against the largest growth rate the user accepts. Tested: first
layer height exact; halving it halves the first cell; halving or doubling the cells around the body, normal to the wall or
in the wake changes the cell count by exactly that factor.

**O-grid** (cylinder, sphere, smooth closed bodies): **P** are the outline points resampled by arc length, **Q** the radial
projection of **P** onto a circle of radius R about the body centre. Half domain: the lines at the two axis points lie on y = 0.
Orthogonality at the wall is exact (below 1e-3 degrees in the tests) on the cylinder.

**C-grid** (airfoils with a sharp trailing edge and a smooth outline): the inner line is the lower wake (outflow to the
trailing edge), the lower surface, the upper surface and the upper wake. The surface points are placed by arc length with
80 % cosine and 20 % uniform spacing (dense at both edges, not extreme); the wake points are a geometric series that starts
with the last surface cell. The far field is a semicircle of radius R about the trailing edge, closed by two horizontal lines
at ±R and the outflow side at x_TE + R. The matching far-field points are placed by the same fractions, partly evened out
("fan" 0.5), so the lines in the wake spread out. The wake line is a cut: its two copies are the same nodes, so the cells above
and below share the faces. Near the trailing edge the surface normals of a wedge point backwards and the lines would cross the
vertical wake lines; the normals are turned to the wake direction over the last half chord (linear weight). Tested on
NACA 0012, 4412, 23012 and a biconvex airfoil at three sizes: no negative cell, skewness 0.38 to 0.49 (0.87 at the sharp
leading edge of the biconvex section).

**Not covered:** blunt trailing edges (a base block is needed), surfaces with interior corners (the resampling would cut
them), edited workspace geometry. The message says why. See the gap register.

### Mesh import and export (Shapes, grids and mesh import stage, part 3)

Code: `aeroflowsim/mesh_io.py`; tests: `tests/test_mesh_io.py` (sample files in `tests/data/`); template `cases/imported_mesh`;
command line `mesh-info` and `mesh-convert`.

An imported mesh goes through a neutral `RawMesh` (points, cells, named groups of boundary edges) so that a GUI or script can look at the file
before building anything. `mesh_from_raw` then (1) converts the unit to metres, (2) turns every cell counter-clockwise (shoelace sign),
(3) finds the boundary edges as the cell edges that occur exactly once, (4) checks that every one of them carries a tag (tagged edges that are
not on the boundary, such as an internal zone, are ignored; untagged boundary edges are an error that names the tags found), (5) gives each tag a
boundary type (the user's map, else a guess from the name), (6) drops points no cell uses, and (7) builds the face-based Mesh. 3D files,
elements other than triangles and quadrilaterals, and axisymmetric meshes with y < 0 are refused with a message.

Formats: Gmsh `.msh` 2 and 4 (ASCII and binary) are read with meshio, which reads them correctly, including physical names. The other readers and all writers are our
own because meshio 5.3.5 cannot write tagged 2D meshes: its Gmsh 4 writer needs entity data, its SU2 writer raises an error, and the CGNS file it
writes cannot be read back. SU2: `NELEM`, `NPOIN`, `MARKER_TAG` / `MARKER_ELEMS` (line elements, type 3). Fluent ASCII 2D: sections 10 (nodes), 12 (cells),
13 (faces with their two cells; zone type 2 is interior, 3 a wall: the only type numbers used, as a hint) and 45 (zone names); the corners of each cell
are found by chaining its faces. CGNS: HDF5 nodes with `name`, `label` and `type` attributes and the data in a dataset ` data`; one unstructured
zone, TRI_3 / QUAD_4 / MIXED sections, BAR_2 sections or ZoneBC `PointRange` / `PointList` groups as the boundary tags. Export: a boundary edge group per
patch (Gmsh physical group, SU2 marker, CGNS BAR_2 section plus ZoneBC), written with `repr` of the floats, so importing the file again gives
the same nodes to the last digit, the same cells and the same patches (tested for all four writers, planar, axisymmetric, structured and Gmsh triangle meshes).
The CGNS writer was checked only by our own reader (no CGNS library was available): open an exported file in your other program once before relying on it.

### 14b. Sketches on a plane in 3D (3D geometry sketching and mesh import stage)

Code: `aeroflowsim/geometry_model/sketch_plane.py`, `operations3d.Sketch3D`, `RevolveSketch`, `ExtrudeSketch`, `Shell3D`,
`Pattern3D`; the session that lets the 2D page edit a 3D sketch: `gui/geometry_logic.SketchSession`; tests
`tests/test_sketch_plane.py`, `tests/gui/test_sketch3d_gui.py`; validation rows in `validation/geometry_3d`.

**The plane and its coordinates.** A sketch plane is an origin **o** and two unit vectors **u**, **v** at right angles;
its normal is **n** = **u** x **v**. A point (s, t) of the sketch is the 3D point

    x = o + s u + t v,           and back:  s = (x - o) . u,  t = (x - o) . v,  height h = (x - o) . n.

The principal planes are XY (u = x, v = y, n = z), YZ (u = y, v = z, n = x) and ZX (u = z, v = x, n = y), each moved
by its offset along n; all three are right-handed (u x v = n, tested). A plane on a FACE stores the o, u it had when the
sketch was started; on replay o is projected onto the face's plane as it is now (o' = o - ((o - c) . n) n, c a point of
the face, n its normal from OpenCASCADE) and u is made perpendicular to n (u' = (u - (u . n) n)/|...|), so the sketch
moves with the face when the body changes.

**One workspace.** The sketch tools, the inference snapping (`inference.py`) and the constraint solver
(`constraints.py`, Levenberg-Marquardt on the residuals of the constraints) work in (s, t) exactly as in 2D and are not
changed. A 3D sketch stores the same sketch groups as a 2D sketch (points, entities, constraints); building it uses the
2D code `SketchGroup.make_curves` with a kernel adapter (`PlaneBuilder`) that puts every point at x(s, t) and gives a
full circle the plane's normal as its axis, so lines, arcs, circles and splines are exact OpenCASCADE curves on the
plane. Closed loops become plane faces with the 2D rule (`healing.build_faces`: loops found by walking the curves,
inner loops by point-in-polygon are holes).

**Solids.** Revolve: OpenCASCADE `revolve` of the faces about a line (a global axis, or a line of the sketch; it must
lie in the plane, and the outline must stay on one side of it, else the solid would cut through itself). Check
(Pappus): a plane area A whose centroid is r_c from the axis sweeps the volume V = 2 pi r_c A (x angle / 360 degrees);
a rectangle 0.5 x 0.2 m with r_c = 0.2 m gives V = 0.12566 m^3, met to 1e-14 %. Extrude: OpenCASCADE `extrude` along
n by the distance d. With a draft angle a, the far outline is the near one moved by d along n and offset inwards by
i = |d| tan a (`offsetCurve`), and the solid is the ruled loft between them (`addThruSections`); for a rectangle a x b
this is a prismatoid, V = d/6 (A1 + 4 Am + A2) with A1 = ab, A2 = (a - 2i)(b - 2i), Am = (a - i)(b - i) (met to
1e-14 %). Holes are lofted with the opposite offset and cut out. Shell: OpenCASCADE thick solid (`addThickSolid`),
the walls offset by -t (inside) or +t (outside), the chosen faces removed; a 0.1 m box with 10 mm walls and an open
top has V = a^3 - (a - 2t)^2 (a - t) (met to 1e-13 %). Pattern: copies moved by k x step or turned by k x angle
(`Kernel3D.transformed`, copies keep the face lineage with "@<op>.k").

**Face names of the solids.** Each face of a revolved or extruded solid is named after the sketch edge it comes from:
a few points of the face are mapped back into the sketch (extrusion: drop the part along n; revolution: turn the point
about the axis into the half-plane of the sketch, s = (x - p) . e, r = |x - p - s e|, x' = p + s e + r w with w the
direction in the plane at right angles to the axis on the outline's side) and the nearest sketch edge wins a vote, as
for the typed profiles. The end faces are "bottom" / "top" (extrusion) or "start" / "end" (a partial revolution).
So a name given to a face stays on it after the sketch is edited, as long as the edge exists.

Not available in OpenCASCADE through Gmsh: a draft angle on a face of an existing body (BRepOffsetAPI_DraftAngle) and
an offset of a whole body (a thick solid without removed faces gives a body with a negative volume, measured); both
are in the gap register.

### 14c. Fluent 3D meshes (3D geometry sketching and mesh import stage)

Code: `mesh_io._read_fluent_3d`, `_fluent_cell`; tests `tests/test_fluent3d.py`; template `cases/imported_mesh`.

A Fluent mesh stores FACES, not cells: section 10 the nodes, 12 the cell zones (element type per zone, or per cell for
a mixed zone: 2 tetrahedron, 4 hexahedron, 5 pyramid, 6 wedge, 7 polyhedron), 13 the faces (per zone: its boundary
type and, per face, its nodes and the two cells c0 and c1 on its sides, 0 = none; the numbers are hexadecimal; type 0
= mixed, each face starting with its node count), 39 / 45 the zone names. That is the owner / neighbour form of
AeroFlowSim's own `Mesh`. VTK cells (needed for the drawing, the .vtu files and the solver's cell lists) are rebuilt
from the faces of each cell: a tetrahedron is one of its triangles plus the fourth node; a pyramid its quadrilateral
plus the apex; a prism or hexahedron one end face plus, for each of its nodes, the node joined to it by an edge of the
cell that is not in that face (the "partner" on the other end). The orientation is NOT taken from c0 / c1: every
inside-out cell is turned round afterwards (`simple_meshes._orient_cells`, as for every imported mesh), so the reader
works whichever side Fluent calls c0 (tested with both). The boundary zone types become suggestions only (3 wall,
4 pressure inlet, 5 pressure outlet, 7 symmetry, 9 pressure far field, 10 velocity inlet, 20 mass-flow inlet,
36 outflow, 37 axis; 2 interior). Binary sections (2010, 3010, 2012, 3012, 2013, 3013) and polyhedral cells are refused
with a message. A Fluent EXPORT is not offered: in a 2D file that Fluent ran, c0 is the cell on the left of the face
going from its first node to its second (measured on 20,000 faces), but in 3D the side Fluent expects could not be
confirmed without a file written by Fluent itself.

## 15. The optional assistant: it assists, it never replaces physics

**What it is.** A way to fill the Setup inputs from a plain-English description ("Mach 2.4 nitrogen over a 10 degree
wedge, 300 bar chamber pressure, 5 bar back pressure"). Code: `aeroflowsim/assistant/` (the Setup panel is
`aeroflowsim/gui/assistant_panel.py`, the command is `python -m aeroflowsim assist`).

**The principle (CLAUDE.md, "Intelligence").** Intelligence assists, never replaces physics. The assistant is a
*typing aid*: it turns words into numbers in the boxes you could have typed into yourself. It never runs a solver, never
touches results, files or settings, and never decides a physical value. Everything it proposes is then judged by the same
things that judge a typed value: the range and unit in `schema.toml`, and after the run the validity checks.

**The pipeline.** A description goes through five steps, and only the last one changes anything:

1. *Provider* (`rules.py`, `local.py`, `online.py`) turns the text into a list of proposals
   $(\text{field}, \text{value}, \text{unit}, \text{reason})$. A provider is **untrusted**: its answer must be strict JSON
   (`proposal.py`); anything else is discarded as a whole.
2. *Schema review* (`review.py`) checks each proposal like a typed value: the input exists and is one the assistant may
   touch (never a file or the boundary table); the unit belongs to the input's quantity and is converted,
   $x_{\text{input}} = u_{\text{to SI}}(x_{\text{typed}})$ with the same unit table as the GUI (`units.py`;
   bar $\to$ Pa is $\times 10^5$, $^\circ$C $\to$ K is $+273.15$); the value lies in $[\min,\max]$; the input is shown
   with the current choices (`show_if`), counting the other proposals.
3. *Traceability*, for a language model only: the number must be one the user wrote, read in some unit of the input's
   quantity ($|x - u(n)| \le 10^{-6}|x|$ for a number $n$ in the text). A model may therefore not supply a number "from
   memory". Fields that are gas properties ($\gamma$, viscosity, $c_p$, ...) are refused for a model. Likewise a gas
   or a drop-down option a model picks, and an on/off input it switches, must be named in the text (see "Small local
   models" below).
   For every provider: an input *without* a unit (a ratio, a Mach number) never takes a number the user wrote only with a
   physical unit ("2 mm throat radius" is a length, not a radius ratio of 2). Unit words that are also ordinary words
   ("in", "m") do not count, so "Mach 2 in a duct" still works.
4. *Review table*: field, current value, proposed value, unit, reason; one tick box per row.
5. *Apply*: the ticked rows are checked once more against the current values and applied as **one** undo step.

**How the rules provider reads a sentence.** Each number (with its unit, if it has one) is matched to the input whose
*label words* stand next to it. For a number $i$ and an input $f$ with label tokens $T_f$ (from `label` and `key` in
`schema.toml`), and the words $W_i$ within four words on either side (stopping at punctuation, "and" or "with"):

$$
s(i,f) = \sum_{t \in T_f \cap W_i} w_t \;-\; 0.05 \sum_{t \in T_f \setminus W_i} w_t ,\qquad
w_t = \begin{cases} 0.4 & t \in \{\text{pressure, temperature, diameter, angle, number, ...}\}\\ 1 & \text{otherwise.}\end{cases}
$$

A pair needs $s \ge 0.8$ and a unit of the input's quantity (a pressure never goes into a temperature, and a number with a
clear unit never goes into an input without one). Words that name different quantities exclude each other: if the text
says "radius" and the label says "diameter" (or "static" against "total"), $s = 0$. A number that *names* something is
not a quantity: one written with a leading zero ("0012") or right after "NACA" is skipped, so "NACA 0012 at Mach 0.8"
gives Mach 0.8, not Mach 12 (both bugs found in the 2 Dec 2026 trial with a real model). Pairs are taken
greedily from the highest score, each number and each input once. A pressure or a temperature with *no* label words is
placed on the total pressure / temperature (or the static one when the template has no total), and the reason says it
was assumed. A gas name or formula selects the library gas (never typed properties); a choice option named in full
("wedge") selects that option. A number that cannot be placed is reported, never guessed. Because the labels come from
`schema.toml`, a new input or shape is understood without code.

**What it cannot do (on purpose).** It does not choose numerics, meshes or boundary conditions for you, does not
convert a radius to a diameter, does not read "two" as 2, and does not understand a shape named only by a part of
its name. These limits are the price of a rule you can read in one sitting.

**Small local models: the short field list and the reading window.** A language model reads at most a fixed number of
*tokens* (pieces of words, here about 3 characters each) - its context window. Ollama uses only a few thousand unless the
request sets `num_ctx`, and it silently drops the *start* of a longer prompt, which holds the answer rules. The full field
list of `external_2d` is 41 600 characters $\approx$ 13 000 tokens (132 inputs, 105 of them belonging to shapes not
chosen), so in the first real trial every answer for it was discarded. The local provider therefore (`local.py`,
`context.py`):

1. sends the *short* list: the inputs shown with the current choices, plus those of an option the text names by a
   distinctive word ("NACA 0012" names "NACA 4-digit airfoil", so its inputs come along; "wedge" brings the wedge's),
   each help text cut to its first sentence (at most 160 characters) - about a third of the full list;
2. sets the window to fit: $n_\text{ctx} = \lceil (N_\text{chars}/3 + 1024) / 1024 \rceil \cdot 1024$, between 4 096 and
   32 768 tokens (1 024 tokens of room for the answer). A bigger window than needed costs graphics memory: on an 8 GB
   card a 16 384-token window of an 8-billion-parameter model spilled 22 % onto the processor and took about 70 s per
   answer instead of 12-39 s.

The online provider keeps the full list (online models have large windows). Measured on 2 Dec 2026 (Ollama 0.40.19,
qwen3:8b, RTX 5070 Laptop 8 GB), five typical requests: before, 2 of 5 answered (3 discarded); after, 5 of 5, every
number right, 12-39 s each. The same trial showed the model also picking a *choice* the text did not name (gas = "air"
"as the standard gas"), so the traceability rule (step 3) covers choices too: a model's gas must be named in the text by
its name or formula, and a drop-down option by one of its distinctive words ("NACA 0012" names "NACA 4-digit airfoil").
Proposing the value an input already has is not a choice and is listed as unchanged.

**Laptops with 16 GB of memory: the answer layout, the length cap and radius $\neq$ diameter.** On 3 Dec 2026 three
sizes of the same model family (qwen3 8B, 4B and 1.7B billion parameters; 5.2, 2.5 and 1.4 GB) were run on the same five
requests as a 16 GB laptop would run them: processor only (8 threads), and with 18 or 30 of the 8B model's 36 layers on
the graphics card (as on a 4 GB and a 6 GB card). Three faults appeared, and three rules fix them (`local.py`, `review.py`):

1. *Answer layout.* The 4B model often answered in its own layout (`{"p0": 20}`), so 2-3 of 5 answers were discarded.
   The local provider now gives Ollama the answer's JSON schema as `format` ("structured outputs"): the server turns it
   into a grammar and the model can then write only `{"proposals": [{"field", "value", "unit", "reason"}]}`, with
   `field` one of the inputs it was shown. The schema fixes only the *form*; every value is still reviewed.
2. *Length cap.* The 1.7B model sometimes looped: once 51 200 tokens in 6 minutes, once no end within 30 minutes. The
   request now sets `num_predict` = 1 024 tokens (real answers are 40-250); an answer cut off at the cap
   (`done_reason = "length"`) is discarded with a message that the model may be stuck.
3. *Radius is not diameter, for a model too.* The 8B model put "2 mm throat radius" into the throat *diameter* on every
   set-up, and the review let it pass (the number 2 mm is in the text). The rule of the rules provider now also holds for
   a model: for each place the number is written, the words next to it (up to punctuation or "and") are compared with
   the input's label words; if every place names the other word of an exclusive pair (radius / diameter, total /
   static), the proposal is refused. A number written at least once with the right word, or with no such word, passes.

Results, five requests each (right = every wanted value and nothing else in the table):

| Model | Set-up | Before | After | Time per request |
|---|---|---|---|---|
| 8B | processor only | 4 (1 radius as diameter) | 5 | 24-122 s |
| 8B | 18 layers on card (4 GB) | 4 (same) | 5 | 15-28 s |
| 8B | 30 layers on card (6 GB) | 4 (same) | 4 (one value not proposed) | 9-18 s |
| 4B | processor only | 3 (2 discarded) | 5 | 14-73 s |
| 4B | 30 layers on card | 2 (3 discarded) | 5 | 6-13 s |
| 4B | all on card | 2 (3 discarded) | 5 | 4-9 s |
| 1.7B | all on card | 0 (one 6-minute loop) | 0 (values missed, nothing wrong set) | 3-9 s |

**No thinking, and on/off inputs traced (4 Dec 2026).** The trial script above told the model not to "think" (Ollama
`think: false`); the provider itself did not. A thinking model (qwen3, Nemotron) then first writes a hidden chain of
reasoning, and that counts against the length cap: through the real provider qwen3:4b hit the 1 024-token cap on all 5
requests (all discarded), Nemotron 3.5 Bolt E4B on 1 of 5 (465-583 tokens on the others instead of 128-234). The
provider now sends `think: false` (and asks once more without it if a server refuses the field with HTTP 400). Result
through the real provider, all on an 8 GB card: qwen3:4b 5 of 5 in 4-9 s, Bolt E4B 5 of 5 in 3-12 s.

The Bolt E4B trial (8B parameters, 4B effective, 7.9 GB; 3 Dec 2026) also filled inputs the text never mentions, with
the reason "N/A". Its numbers were refused (not in the text), but it switched the on/off input "Closed (sharp) trailing
edge" off for "NACA 0012 at Mach 0.8", which changes the airfoil. The traceability rule (step 3) now covers on/off
inputs too: a model may switch one only if the text names a distinctive word of its label ("closed trailing edge").
Bolt E4B on the 16 GB set-ups (before this rule): processor only 5 of 5, 12-66 s, 8.2 GB of RAM; with 7, 35 or all 42
layers on the card 4 of 5, 3-35 s, but about 3 GB of the card is taken whatever the layer count. It is not better than
qwen3:4b and needs two to three times the memory.

Memory: the 8B model takes about 6 GB (processor only 5.8 GB of RAM), the 4B about 3.5 GB. The first request after a
pause is slower (the prompt is read in full); a follow-up reuses the read start of the prompt (prefix cache). With the
review in place, even the model that fails sets nothing wrong: a missed value stays as it was.

**Privacy.** See the table in the user guide: the rules provider never leaves the program, the local provider only talks
to this computer, the online provider sends the description (and the field definitions, never the current values, project
files, geometry or results) over the internet, only after an explicit opt-in. The only network code is `net.py`; the
desktop GUI files contain none (`tests/test_gui_privacy.py`, `tests/test_assistant.py`).

## 15b. The AI connector: an AI assistant drives the software, the software keeps the physics

**What it is.** An MCP server (`aeroflowsim/connector/server.py`) over a tool layer (`aeroflowsim/api.py`): an AI
assistant calls tools such as `set_inputs`, `mesh`, `run`, `get_results`. The same principle as section 15 holds, more
strictly, because here the AI acts rather than proposes:

1. **The schema is the only door for inputs.** `set_inputs` passes every value through the review of section 15
   (`assistant/review.py`: input exists, type, unit of the right quantity converted by `units_map.py`, range by
   `parameters.clean_value`, `show_if`), plus: gas properties are refused (gases come from the gas library with their
   sources). There is no tool for solver internals, code or the shell.
2. **The software decides validity.** `get_results` returns `verdict` from `Result.info["status"]` / `Result.converged`
   (converged, stopped, max iterations, diverged) and `results` from the fingerprints of section 3 ("up to date" or
   "OUT OF DATE"); a diverged run returns `key_numbers = None`. The failed validity checks, `smart_rules.diagnose`
   ("what to try") and the gap-register rows naming the template travel with every result.
3. **Cost is the user's decision.** The estimate is an upper bound, t <= N_cells x N_max x c, with c = 1.5 us (1D),
   3 us (2D), 8 us (3D) per cell and iteration (measured LU-SGS, validation/timing.md, rounded up) and x 2.5 for
   viscous models; memory from `compute.run_memory_estimate` (3D). Above the user's limit (default 10 min or 70 % of
   free memory) the run needs a second call with `confirm=true`, which the skill tells the AI to ask the user for.
4. **Same engine.** Runs call `project.run_project` (the command line's path; the GUI does the same steps), so an
   AI-started run gives the same numbers. Run carries on from the saved result like the GUI's Run.

Where: `aeroflowsim/api.py` (`Api.set_inputs`, `Api._estimate`, `Api.get_results`), `connector/sandbox.py`
(workspace), `connector/jobs.py` (background run, Stop, time limit). User side: user guide, "Using AeroFlowSim with
Claude and other AI assistants". Standard: Model Context Protocol, modelcontextprotocol.io (specification and Python
SDK, version pinned in the `ai` extra).

## 15c. The AI chat: one form per message, the software writes every number

**What it is.** A chat page in the main window (`gui/chat_window.py`, logic without Qt in `aeroflowsim/chat/`):
the user types what they want; the chat sets up a project of a template, shows a run plan, runs it after the user's
click and answers with numbers, pictures and a "Can you trust it?" panel. It works with no AI at all (guided mode);
a local language model, if the user installs one, only reads longer sentences better.

**1. The brain fills one form, nothing more.** For each message the brain returns ONE JSON object (the intent form,
`chat/intent.py`): `intent` (new_case, change_inputs, run, ask_result, explain, other), `template`, `proposals`
(field, value, unit, reason) and `result_request` (kind, field). A local model is forced into exactly this layout
(the server's structured output with an enum of the template's fields, `intent.layout`). Small models (2.5-5 GB) are
reliable at turning one sentence into one strict form and unreliable as agents that pick tools or write answers,
so the brain never runs anything and never writes text the user reads. Brains (`chat/brains.py`):

* **Guided (no AI)**, `RulesBrain`: keyword rules. Numbers are read with the assistant's Rules provider (a number,
  its unit and the words next to it, matched to the input labels; section 15), the template and result request with
  the catalogue's words (`cases/<t>/chat.toml`). Always available.
* **Local AI**, `LocalBrain`: a model on this computer (`assistant/local.py`, localhost only).
* `FixedBrain`: a fixed answer, for tests.

**2. The review decides what is used** (`intent.review`, reusing `assistant/review.review_proposals` of section 15).
For a model's form, besides the schema checks of section 15:

* a template must be named in the text (`catalogue.traceable_template`);
* a number must be traceable to the text: some number $x$ the user wrote, read in a unit $u$, equals the proposed
  value, $|u(x) - v| \le 10^{-6}|v|$. If the user wrote a unit of the input's quantity right after $x$ ("10 bar"),
  only that unit counts; without one, every unit of the quantity may be meant (`review._readings`). Found on 4 Dec
  2026: the Standard brain converted "10 bar" itself to $10^7$ Pa; the looser rule accepted it as "10 MPa";
* a gas, option or on/off switch must be named in the text; a result kind and field must be in the catalogue.

What the review refuses is listed to the user ("Not used: ..."). A field whose model value was refused is read
again by the guided rules from the same text (`ChatSession._rescue`), and a message the model could not place
(`other`) is read by the rules too; both go through the same review. Anything still missing is asked: chips for
gases and options, a small form for numbers, generated from `schema.toml` (`gui/panel_model.py`); defaults are
listed openly in the run plan with the source of every value ("from your text", "you chose", "default").

**3. Every number in an answer is the software's.** Answers are templates filled from the run's results
(`chat/answers.py`: `run_record`, `numbers_text`, `compare_text`), in display units, never text from the model.
Tested with a fake model that writes numbers in its reasons: none reaches the answer.

**4. "Can you trust it?"** (`chat/trust.py`). Rows, each green / amber / red; the panel colour is the worst row:

* verdict: `checks.run_verdict` (converged, stopped, maximum iterations, diverged; a diverged run shows no numbers);
* convergence and mass balance, then every validity check that warns, each with the smart rules' "what to try";
* theory, where the template has it: the largest difference to the exact or isentropic solution
  (`runner.max_errors`), and pairs computed vs theory ($\dot m$ vs $\dot m_\text{isentropic}$, $I_{sp}$ vs the ideal
  quasi-1D $I_{sp}$), as $100\,(a-b)/|b|$ %;
* mesh independence from the chat's own runs whose inputs differ only in mesh inputs (`mesh_study`): one mesh "not
  checked" (amber, button "Check with a finer mesh": the template's mesh preset one step finer, else twice the
  cells, else cell sizes / $\sqrt 2$; `session.finer_mesh_inputs`); two meshes the change $100\,|f_2 - f_1|/|f_2|$ (green below 1 %); three meshes the Grid Convergence
  Index of the finest mesh (`gci.three_mesh`, section 13; Roache 1998; Celik et al. 2008), with
  $h = (1/N)^{1/d}$ from the cell count $N$ and dimension $d$ (green when $\mathrm{GCI}_{fine} \le 1$ % and not
  oscillating);
* validation: the sections of `validation/report.md` that test this template, PASS or SHORTFALL.

Only green when every row is green; a single mesh therefore never gives "yes" without "mesh independence not
checked".

**5. Which brain for which computer** (`chat/hardware.py`). Memory from the operating system, a graphics card's
memory from `nvidia-smi` if present. Rule: a card with at least 4 GB: Large (8 billion parameters, 5 GB); no such card
but at least 16 GB of memory (counted as $\ge 0.92 \times 16$ GB, since a "16 GB" laptop reports about 15.6): Standard
(4 billion, 2.5 GB); otherwise guided mode, because a model would compete with the solver for memory. Measured on
4 Dec 2026 (32 GB laptop, 8 GB card, Standard brain, one session = first message, run, four follow-ups):
on the card 6.8 s for the first message and 2.8-3.4 s for each follow-up (warm-up 4.7 s, whole session with two runs
57 s); on the processor only (`num_gpu = 0`) 27-38 s and 5-16 s (whole session 72-84 s). On 16 GB laptops without a
card the earlier trials gave 14-73 s a message (section 15, 2-3 Dec 2026). The same trial found the three model
mistakes that the review and the rules fallback above now catch (a wrong unit conversion, "other" for a value
change, "explain" for a result request); after the fixes the card run understood all five messages (the
processor run, made before the last fix, four of five).

**6. Fixes from the first tester's chat (5 Dec 2026).** One message, *"Draw a 2D nose cone of dia = 1m and length =1
and analyze them at mach 1 and mach 3"*, showed four faults; each now has a test that fails on the old code.

* **What runs is exactly the plan card.** The tester pressed *Apply* on the flow-model suggestion (Spalart-Allmaras)
  and the next card listed it only among "other settings"; the run was viscous on a mesh without wall layers (y+ 229).
  Now the flow model is always a row, every input that differs from the default is a row with its source, and `Run`
  compares the project's inputs with the last card's values (`ChatSession._run`): any difference gives a new card,
  never a run. A viscous model brings its wall layers onto the card (`smart_rules.wall_layers`):
  $$y_1 = \frac{y^+\,\mu}{\rho\,u_\tau},\quad u_\tau = U\sqrt{C_f/2},\quad C_f = 0.026\,Re^{-1/7}$$
  for $y^+ = 1$ (first cell; White 2006 eq. 6-70, section 9 of the smart rules), a boundary-layer thickness
  $\delta = 0.37\,L\,Re^{-1/5}$ (turbulent flat plate; laminar $5L/\sqrt{Re}$), and the number of layers
  $n = \lceil \ln(1 + \delta (g-1)/y_1) / \ln g \rceil$ so the stack $y_1 (g^n - 1)/(g - 1)$ at growth rate $g$
  covers $\delta$ (within the template's limits).
* **A series is one card.** Several numbers for one input are a series (`assistant/rules.py`, `chat/intent.py`):
  the same input named again ("mach 1 and mach 3") or a list joined by commas / "and" / "or" ("Mach 1, 2 and 3",
  "at 10 and 20 bar": the items without a unit take the list's unit; items of different quantities are not a list).
  A model may fill `"series": {"field", "values", "unit"}`; every value goes through the review of point 2 like a
  proposal; 2 to 12 runs. The runs go one after another (`ChatSession._series_next`), each from the free stream
  (`fresh`), each kept as a snapshot; the answer is a table of the runs' own key numbers in one display unit per row
  (`answers.series_table`) and a picture of each run. The smart rules are asked for every value (`plan_suggestions`
  with the series' input changed), so a strong-shock start needed only for the last Mach number is on the card.
* **Units from the same message.** A number with no unit for an input that has one takes the unit of a placed number
  of the same quantity in the same message ("dia = 1m and length =1" -> m) and says so in its reason; without one it
  is not placed and the user is asked. Label words said once ("a nose cone of ...") count for every number at half
  weight, but only next to a number that has a label word of its own; a number whose label words are not next to it
  gets half the evidence (so "nose cone at Mach 1" is the Mach number, not the cone's point count).
* **Mesh independence compares a number that is not zero.** The study took the first key number, Cl, which is
  exactly 0 for an axisymmetric body: no relative change. It now takes the asked number, else the first key number
  that is non-zero in every run and not below $10^{-6}$ of the largest coefficient (Cd, change +0.58 %: green).

**7. Pictures frame the body; words change the same Scene.** A contour of a body in a free stream shows the region
$[x_0 - 0.75L,\ x_1 + 1.5L] \times [y_0 - 0.9L,\ y_1 + 0.9L]$ around the body's box ($L$ = its largest size: the
shock in front, the wake behind), mirrored for axisymmetric results (`chat/post_commands.zoom_box`; the body's box is
the mesher's `body_bbox` or the wall patches, used only when the body is less than a third of the domain). The
colour range comes from the region shown. Words ("temperature with 20 levels", "streamlines", "zoom on the nose",
"Mach from 0.5 to 3") change the settings of the Results workspace's own Scene (`gui/results_logic.Scene`,
`post_commands.apply`): the picture card (matplotlib, `post/pictures.field_picture`) and the chat's Results panel
(a second instance of the workbench's Results page) draw the same Scene, so the chat has no picture code of its own.

**8. The trust card: one answer, then the checks** (`chat/trust.py`). The numbers the answer is about are the asked
ones, else the template's key results that are not zero (`targets_of`). Each check is a row with a level: ok, *tip*
(blue: improves the run but changes no target number), amber, red, and the numbers it touches (`affects`). The colour
rule: amber and red only for a problem that touches a target number:
* the verdict (diverged: red; stopped or at maximum iterations: amber), the Convergence and Mass balance checks,
  any other check that warns (affects every number);
* wall resolution (viscous runs only): with friction share $s = 100\,|D_f|/|D|$ (or $C_{d,f}/C_d$) of a target number,
  $s < 1$ % is a tip (only the friction part, which gets ⚠, is unreliable), else amber for the target;
* the mesh check: one mesh is a tip ("Run a finer mesh"); two meshes or more: change or GCI of the study number above
  1 %: amber if it is a target, else a tip;
* validation: all PASS ok, an explained shortfall or no case: a tip.
Headline: red "Not usable yet: <why>, press <fix>"; amber "Use with care: <number> is affected because <why>"; tips
only "Ready to use: one optional improvement" (or n); else "Ready to use: <number> is reliable on this mesh". Each key
number gets the worst level of the rows that touch it (`marks`): ✓ reliable, ⚠ with care, ✖ not usable.

**9. The base-wake divergence and the triangle update limit** (5 Dec 2026; ai_chat_part2.md, Part 0). The nose cone
with a flat base diverged on the default external_2d triangle mesh at Mach 2 and 3, as did the 10 deg wedge at Mach 2.
28 runs with one change each showed the cause: behind the sharp rear corner the base wake is nearly a vacuum, and one
implicit LU-SGS update drove a cell's density or pressure negative. The solver had already lowered the CFL to 1.6, and
the limiter, the carbuncle fix and the mesh size made no difference. The relative update limit of the speed stage
(`EulerSolver._limit_update`: a cell whose step would change $\rho$, $E$ or $p$ by more than the fraction $\lambda$
of its value has its whole step scaled down, $\Delta U \leftarrow s\,\Delta U$ with
$s = \min(1, \lambda / \max_q |\Delta q|/q)$) with $\lambda = 0.2$ cures all three; the converged Cd is that of the
unlimited explicit run (0.7241 vs 0.7243). On the structured polar O-grid of the axisymmetric sphere at Mach 3 the
same limit stalled convergence, so it is applied by mesh type: `euler/setup.effective_update_limit` uses a typed
limit; otherwise, with "Triangle-mesh settings" ticked (default in external_2d, geometry_2d,
imported_mesh), 0.2 when more than half the cells are triangles or tetrahedra (before meshing: when the inputs say
Triangles on an unstructured mesh), else 0. After a divergence of an implicit run without a limit, "what to try"
offers the limit first (`smart_rules.diagnose`).

The smoke check of the first-hour requests (`tools/smoke_check.py`) then found the circular cylinder at Mach 2 (residual
stalling at 8e-3) and Mach 3 (divergence at iteration 13,700) and the 15 deg cone at Mach 3 (stalling at 1.6e-5)
failing on the default triangle mesh. One change at a time: only the Green-Gauss gradient from node values cured all
three (section 6: the node value is the inverse-distance mean of the surrounding cells, so a cell's gradient
$\nabla q_P = \frac{1}{V_P}\sum_f \bar q_f\,\mathbf{S}_f$ with $\bar q_f$ the mean of the face's node values sees
every cell round its nodes, not only its 3 face neighbours as the least-squares fit does; the 3D default since the
3D accuracy stage). With the user's OK the same switch, renamed "Triangle-mesh settings (node gradients, update limit
0.2)", now also sets the gradient (`euler/setup.effective_gradient`: node values when the switch is on, Gradients is
left at least squares and the mesh is mostly triangles; a chosen gradient wins).

**10. AI chat, Part 2.**
* 3D templates: "3D" / "2D" in the message add $\pm 2$ to the template's word score (`catalogue.template_score`), and a 3D
  template needs "3D" said. Cost before the click: time $\le N_\text{cells}\,n_\text{max}\,c_d$ (the connector's
  measured cost per cell and iteration, an upper bound) and memory `compute.run_memory_estimate` against the free
  memory; above the connector's limits (10 min, 70 %) Run asks again (3D runs and 3D series only: a 2D run's upper
  bound is minutes where it takes seconds).
* Sweeps: "from $a$ to $b$ in $n$ steps" gives $v_k = a + k\,(b-a)/(n-1)$, $k = 0 \dots n-1$; the review traces $a$, $b$
  (with their written unit) and $n$ to the text and computes the $v_k$ itself (`intent._review_range`), $2 \le n \le 12$.
* Files: `chat/attach.py` and `geometry_model/project_import.py` (the connector's import, shared).
* Explanations: `chat/explain.py` fills a template per kind (diverged, theory, accuracy) from the run's numbers,
  checks, smart rules and trust rows; a model only chooses the kind.

**11. The default mesh of external_2d and the automatic mesh check** (5 Dec 2026). `tools/mesh_study.py` ran the five
first-hour bodies (Von Karman nose cone with a flat base, 10 deg wedge, 15 deg cone, NACA 0012, circular cylinder) at
Mach 2 and 3 on five meshes each: the surface and far-field cell sizes times 2, $\sqrt 2$, 1, $1/\sqrt 2$, 1/2 (a
systematic refinement, $h = (1/N)^{1/2}$), everything else the template default (Euler, triangle-mesh settings). The
GCI of the three finest meshes (section 13) gives the extrapolated Cd (`validation/results/mesh_study_external_2d.md`).
The old default (surface 0.005 L, far field 2 L) was within 1 % of the extrapolated Cd for 8 of 10 cases; the 15 deg
cone at Mach 2 (-2.1 %) and the cylinder at Mach 2 (+1.3 %) were not. With half the sizes (surface 0.0025 L, far field
1 L, the new default) every case is within 0.7 %, at 8-81 s a run instead of 3-27 s. The observed orders (3.5-28) and
the alternating changes show that from about the $1/\sqrt 2$ mesh on the Cd values scatter by about $\pm 0.5$ %: a
noise floor of the converged unstructured solutions (frozen limiter, mesh topology changing between sizes) rather than
the asymptotic range of a smooth refinement, so the study supports "within about 1 %", not a formal order. It also
shows that the 15 % change of the NACA 0012 Mach 2 Cd between the least-squares and the node-value gradient was the
gradient's error, not the mesh's: with node values its Cd is 0.0927-0.0932 on all five meshes.

The chat checks every answer it can afford, against a COARSER mesh (`session._launch`, `coarser_mesh_inputs`: cell sizes
x 2, half the cells or one preset coarser): for a quick run (1D and 2D Euler; or a run whose coarser mesh, about a third
of the cells, is expected under 60 s) the coarser mesh runs first, then the plan's mesh, so the project ends on the
plan's mesh and its result is current. With $\phi_1$ the plan mesh's value and $\phi_2$ the coarser one's, the answer
gives $100\,|\phi_1 - \phi_2| / |\phi_1|$: in the converging range the plan mesh's own error is smaller than that (the
error falls with the mesh size), so it is a conservative estimate; the trust card is green only for at most
`MESH_CHANGE_GOOD` = 1 %, which sits just above the noise floor of about $\pm 0.5$ % found by the study. 3D and slow
viscous runs keep the button with the expected time of a finer mesh (twice the run's own).

**12. Draw from words** (`chat/sketch_form.py`). The AI fills a strict sketch form, never code or pictures: a start
point and steps (line to a point; arc through a point to a point, the circle through the three points; spline through
points, Catmull-Rom for the check and the kernel's own B-spline for the geometry; fillet of radius $r$ between two
lines: the tangent arc whose centre lies on the corner's bisector at $r/\sin(\alpha/2)$ from the corner, touching each
line at $r/\tan(\alpha/2)$, $\alpha$ the angle between the lines; mirror about the x axis for a body drawn as its upper
half). AeroFlowSim converts it into the workspace's own SketchGroup (shared points, so the outline closes exactly) and
accepts it only if it is closed, does not cross itself (every pair of non-neighbouring pieces of the sampled outline
tested with the orientation test), is 0.5 mm to 1 km in size and within a factor 2 of a length written in the text,
and the kernel builds exactly one solid face of it. Before the check, `tidy()` repairs only the mechanical slips
measured with small local models, each the same way every time and listed on the candidate: an arc whose three points
are collinear (no circle through them) is drawn as a line; a step that ends where it starts is left out; a mirrored
half that already ends at its start is drawn as it is, not mirrored; a mirrored half that starts or ends off the axis is
joined to the axis by a straight line. A crossing, open or absurd outline is still refused; so is a touching one (a point of the outline within $10^{-4}$
times its size of a piece that is not its neighbour), because a pinched face makes the kernel's meshing loop for ever.
The kernel build runs in a separate process with a 30 s limit (`_build`), so a drawing the checks miss is refused
instead of hanging the program. Three forms per request
(simple / detailed / another interpretation); a refinement sends the chosen form back with the words.

**13. The time on the plan card** (`chat/plan.estimate`, 6 Dec 2026). The card shows the usual time
$t \approx t_0 + N_\text{cells}\, \min(N_\text{max}, \bar N_\text{it})\, c_d$ ($\times 2.5$ for a viscous model,
$\times 1.5$ with the automatic mesh check, whose coarser run has about half the cells), with $t_0$ = 4 s for meshing
and start-up, $\bar N_\text{it}$ = 2,200 iterations and $c_2 = 4.1\times10^{-7}$ s per cell-iteration: the medians of the
50 converged runs of the external_2d mesh study (implicit LU-SGS, Numba). 1D and 3D keep the earlier rough costs
($c_1 = 1.5\times10^{-6}$, $c_3 = 8\times10^{-6}$ s). The upper bound $N_\text{cells} N_\text{max} c$ with the rough cost
(every iteration, a run that never converges) is in the card's details and still decides the cost confirmation.

**14. Plain words** (`assistant/plain_words.py`, 6 Dec 2026). A speed with a unit becomes a Mach number with the
free stream's speed of sound, $M = V / a$, $a = \sqrt{\gamma R T_\infty}$ (the case's gas and static temperature; air at
288.15 K gives $a$ = 340.3 m/s), with 1 km/h = 1/3.6 m/s, 1 mph = 0.44704 m/s, 1 knot = 0.514444 m/s. "The speed of
sound" is $M = 1$, "twice / three times the speed of sound" $M = 2 / 3$. The shock of the "shock wave" topic is named
with the weak oblique-shock angle $\beta$ from the $\theta$-$\beta$-$M$ relation (`gasdynamics.oblique_shock_angle`;
10 deg at Mach 2 in air: $\beta \approx 39.3$ deg). The re-entry note: the ideal-gas stagnation temperature
$T_0 = T (1 + \tfrac{\gamma - 1}{2} M^2)$ is an upper bound of the real nose temperature, because dissociation of the air
absorbs energy (Anderson, Hypersonic and High-Temperature Gas Dynamics, 2006, ch. 14); this version models none of it.

**15. Shape families** (`chat/families.py`, `shapes/car_profile.py`, `ahmed_body.py`, `airship.py`, 6 Dec 2026).
The words (or a model choosing one name from the list) pick a family; its shapes are the shape library's exact
profiles. A car side profile (kinds: the DrivAer car's notchback, fastback and
estateback, Heft, Indinger & Adams, SAE 2012-01-0168; plus SUV and van) is a polygon of key points $(x/L, y/H)$ with rounded corners: a fillet of radius $r$ at a
corner of inner angle $\alpha$ has its centre on the bisector at $r/\sin(\alpha/2)$ and touches each side at
$r/\tan(\alpha/2)$ from the corner (reduced to fit half the shorter side), and the outline is stretched back to exactly
$L \times H$. The Ahmed body (Ahmed, Ramm & Faltin, SAE 840300, 1984): $L$ = 1044 mm, $H$ = 288 mm, front radius
100 mm, a rear slant of 222 mm at $\varphi$ (25 deg by default) from $(L - 222\cos\varphi, H)$ to
$(L, H - 222\sin\varphi)$; width, legs and ground clearance are not part of the 2D body. The airship hull: an ellipse
$r = R\sqrt{1 - ((x_m - x)/x_m)^2}$ to the widest point $x_m = mL$ and a parabola $r = R(1 - ((x - x_m)/(L - x_m))^2)$
behind it (zero slope at $x_m$), $R = L/(2f)$, $f$ the fineness ratio. A car on the road is the body template's half domain with the car
wholly above y = 0 at its ride height: the body is meshed as a closed hole and y = 0 is one symmetry line, which in
inviscid flow is a slip wall, the same as a road moving with the air. A length in the text scales every length input
of a shape by $L_\text{asked}/L$ (proportions kept). Measured (5 earlier prompts + "air flow around my car", qwen3:4b
and qwen3:8b, judged from the pictures): 5 of 6 show the asked thing with either model (cars, rockets, wing sections,
the ramp intake from the library); the kidney bean has no family and the free drawing was refused (honestly) for both.

**16. Has the answer settled? Continue, and numbers at noise level** (`chat/trust.settling`, 7 Dec 2026, the user's
test). Many flows reach a steady *answer* while the residual stalls (a limiter limit cycle in a few cells, a wake), and
an oscillating flow has a steady mean but no steady value; users of the big commercial codes judge convergence by the
numbers they need. So the chat's trust card and result card judge the run that way. The numbers are the asked one
(else the key numbers that are not zero), from the history the solver records every iteration. Over the last 20 % of
the iterations (at least 300), with mean $\bar q$ and band $\Delta q = \max q - \min q$:
$$c = \frac{\Delta q}{\max(|\bar q|,\ 0.01\ \text{for coefficients})}$$
- $c \le 0.1\,\%$: *settled*, green: *"Cd settled (0.02 % over the last 600 iterations); the residual stopped at 1e-5,
  which is usual for this flow (shocks and wakes)"*, also when the residual criterion was not reached.
- the value turns up and down at least 6 times (three periods) and the means of the window's two halves differ by
  less than $\Delta q/10$: *oscillating*, $\bar q \pm \Delta q/2$ (*"Cd = 0.921 ± 0.004 (oscillating)"*): green when
  $\Delta q/2 \le 1\,\%$ of the mean, amber above.
- otherwise a trend, *still changing*: amber, *"Not converged: Cd is still changing"* with what it means for the
  number and **Continue the run**. "Not converged" never stands alone.

A diverged run, or non-finite numbers, stay red. A run without a history of the asked number (1D runs, numbers that
are not monitored) or shorter than the window is judged as before (the residual verdict). This is the chat's trust
judgement only: when the solver stops, `checks.py`, `summary.yaml` and the validation report are unchanged (the
solver's own verdict that accepts a settled answer with a stalled residual is the open numerics item in the gap
register). A number is zero for the mesh check and the mesh study when $|q| < 10^{-3}$ times the largest number
of its kind (coefficients with coefficients, N/m with N/m) in the compared runs: the symmetric wedge's
$C_l \approx -7\times10^{-5}$ next to $C_d = 0.206$ is round-off, so the check uses $C_d$. **Continue the run** after
Stop carries on from the saved flow on the same mesh (the iteration count runs on: a run stopped at 300 and continued
ends at the same iteration as one never stopped) and never runs the automatic mesh check again; the stopped run's
own check is compared once the continued run has converged.

Where: `aeroflowsim/chat/` (session.py = the conversation and its Host interface; intent.py, brains.py, plan.py,
answers.py, trust.py, catalogue.py, store.py, hardware.py, post_commands.py), `gui/chat_logic.py` (cards, no Qt),
`gui/chat_window.py` (with the Results panel), `gui/local_ai_dialog.py`, `assistant/local_setup.py`. User side: user
guide, "The AI chat".

## 16. References

- Abbott, I. H., von Doenhoff, A. E. (1959). *Theory of Wing Sections*. Dover.
- Crowell, G. A. (1996). *The Descriptive Geometry of Nose Cones*. (Source of the nose-cone equations as given on
  Wikipedia, "Nose cone design", and in the AeroSandbox implementation; the Haack form was confirmed in both, 27 Oct 2026.)
- Huzel, D. K., Huang, D. H. (1992). *Modern Engineering for Design of Liquid-Propellant Rocket Engines*. AIAA
  (plot 4-16, Rao nozzle angles; digitised by D. Sd in pygasflow).
- Rao, G. V. R. (1960). Approximation of optimum thrust nozzle contour. *ARS Journal* (the parabola approximation;
  the paper itself was not reachable, the method is taken from the Georgia Tech notes below).
- Seitzman, J. M. *Nozzle geometries*. Georgia Tech AE 6450 lecture notes (throat arc radii 1.5 and 0.382 R_t).
- Anderson, J. D. (2003). *Modern Compressible Flow*, 3rd ed. McGraw-Hill.
- Cengel, Y. A., Boles, M. A. *Thermodynamics: An Engineering Approach*. McGraw-Hill (Table A-1: gas constants).
- Barth, T. J., Jespersen, D. C. (1989). The design and application of upwind schemes on unstructured meshes.
  AIAA Paper 89-0366.
- Van Dyke, M. D., Gordon, H. D. (1959). Supersonic flow past a family of blunt axisymmetric bodies. *NASA
  Technical Report R-1*. (Inviscid sphere, Mach 3, gamma = 7/5: stand-off 0.2130 R; section 13m.)
- Gnoffo, P. A. (2009). Multi-dimensional, inviscid flux reconstruction for simulation of hypersonic heating on
  tetrahedral grids. *AIAA Paper 2009-599*. (Why tetrahedra corrupt a bow shock; shock-aligned prisms; section 13m.)
- ASME V&V 20-2009. Standard for verification and validation in computational fluid dynamics and heat transfer.
  (Tolerance = reference uncertainty + numerical uncertainty; section 13m.)
- Billig, F. S. (1967). Shock-wave shapes around spherical- and cylindrical-nosed bodies. *J. Spacecraft
  Rockets* 4(6), 822-823.
- Blazek, J. (2015). *Computational Fluid Dynamics: Principles and Applications*, 3rd ed. Elsevier.
- Einfeldt, B. (1988). On Godunov-type methods for gas dynamics. *SIAM J. Numer. Anal.* 25(2), 294-318.
- Geuzaine, C., Remacle, J.-F. (2009). Gmsh: a 3-D finite element mesh generator with built-in pre- and
  post-processing facilities. *Int. J. Numer. Meth. Engng.* 79(11), 1309-1331.
- Gottlieb, S., Shu, C.-W. (1998). Total variation diminishing Runge-Kutta schemes. *Math. Comp.* 67, 73-85.
- Haynes, W. M. (ed.). *CRC Handbook of Chemistry and Physics*. CRC Press (enthalpy of fusion of N2, about 0.72 kJ/mol).
- Hirsch, C. (2007). *Numerical Computation of Internal and External Flows*, Vol. 1, 2nd ed. Butterworth-Heinemann.
- Jameson, A., Schmidt, W., Turkel, E. (1981). Numerical solution of the Euler equations by finite volume methods
  using Runge-Kutta time-stepping schemes. AIAA Paper 81-1259.
- Lemmon, E. W., McLinden, M. O., Friend, D. G. Thermophysical Properties of Fluid Systems. In *NIST Chemistry WebBook*, NIST Standard Reference Database 69 (Linstrom, P. J., Mallard, W. G., eds.). (The equation of state and transport correlations used for each gas are named in its gas file.)
- Lemmon, E. W., Jacobsen, R. T., Penoncello, S. G., Friend, D. G. (2000). Thermodynamic properties of air and mixtures of nitrogen, argon, and oxygen from 60 to 2000 K at pressures to 2000 MPa. *J. Phys. Chem. Ref. Data* 29, 331-385.
- Malina, F. J. (1940). Characteristics of the rocket motor unit based on the theory of perfect gases. *J. Franklin
  Inst.* 230, 433-454 (divergence factor (1 + cos alpha)/2).
- McBride, B. J., Zehe, M. J., Gordon, S. (2002). *NASA Glenn coefficients for calculating thermodynamic properties of individual species*. NASA TP-2002-211556 (NASA polynomials; the 7-coefficient sets stored are those of GRI-Mech 3.0, Smith et al.).
- Moitzi, M. *ezdxf: a Python package to create and modify DXF documents*, version 1.4 (MIT licence).
- Nishikawa, H., Kitamura, K. (2008). Very simple, carbuncle-free, boundary-layer-resolving, rotated-hybrid
  Riemann solvers. *J. Comput. Phys.* 227, 2560-2581.
- Open Cascade SAS. *Open CASCADE Technology*, version 7.9 (used through Gmsh's OCC interface).
- Moukalled, F., Mangani, L., Darwish, M. (2016). *The Finite Volume Method in Computational Fluid
  Dynamics*. Springer.
- Peng, D.-Y., Robinson, D. B. (1976). A new two-constant equation of state. *Ind. Eng. Chem. Fundam.* 15(1), 59-64.
- Quirk, J. J. (1994). A contribution to the great Riemann solver debate. *Int. J. Numer. Meth. Fluids* 18, 555-574.
- Shu, C.-W., Osher, S. (1988). Efficient implementation of essentially non-oscillatory shock-capturing schemes.
  *J. Comput. Phys.* 77, 439-471.
- Sutton, G. P., Biblarz, O. (2017). *Rocket Propulsion Elements*, 9th ed. Wiley.
- Sutherland, W. (1893). The viscosity of gases and molecular force. *Phil. Mag.* 36, 507-531.
- Toro, E. F. (2009). *Riemann Solvers and Numerical Methods for Fluid Dynamics*, 3rd ed. Springer.
- Toro, E. F., Spruce, M., Speares, W. (1994). Restoration of the contact surface in the HLL-Riemann
  solver. *Shock Waves* 4, 25-34.
- U.S. Standard Atmosphere, 1976. NOAA, NASA, USAF, NASA-TM-X-74335.
- van Leer, B. (1979). Towards the ultimate conservative difference scheme V. A second-order sequel to
  Godunov's method. *J. Comput. Phys.* 32, 101-136.
- Venkatakrishnan, V. (1995). Convergence to steady state solutions of the Euler equations on unstructured grids
  with limiters. *J. Comput. Phys.* 118, 120-130.
- White, F. M. (2006). *Viscous Fluid Flow*, 3rd ed. McGraw-Hill (Sutherland constants, Tables 1-2 and 1-3).
- Celik, I. B., Ghia, U., Roache, P. J., Freitas, C. J., Coleman, H., Raad, P. E. (2008). Procedure for estimation
  and reporting of uncertainty due to discretization in CFD applications. *J. Fluids Eng.* 130, 078001.
- Back, L. H., Massier, P. F., Gier, H. L. (1964). Comparisons of experimental with predicted wall static-pressure
  distributions in conical supersonic nozzles. JPL Technical Report 32-654 (NASA NTRS 19650001801).
- Lovely, D., Haimes, R. (1999). Shock detection from computational fluid dynamics results. AIAA Paper 99-3285.
- Michalak, C., Ollivier-Gooch, C. (2008). Limiters for unstructured higher-order accurate solutions of the Euler
  equations. AIAA Paper 2008-776.
- Pandolfi, M., D'Ambrosio, D. (2001). Numerical instabilities in upwind methods: analysis and cures for the
  "carbuncle" phenomenon. *J. Comput. Phys.* 166, 271-301.
- Roache, P. J. (1998). *Verification and Validation in Computational Science and Engineering*. Hermosa.
- Roy, C. J., Nelson, C. C., Smith, T. M., Ober, C. C. (2004). Verification of Euler/Navier-Stokes codes using the
  method of manufactured solutions. *Int. J. Numer. Meth. Fluids* 44, 599-620.
- Sims, J. L. (1964). Tables for supersonic flow around right circular cones at zero angle of attack. NASA SP-3004.
- Taylor, G. I., Maccoll, J. W. (1933). The air pressure on a cone moving at high speeds. *Proc. R. Soc. A* 139,
  278-311.
- Vassberg, J. C., Jameson, A. (2010). In pursuit of grid convergence for two-dimensional Euler solutions.
  *J. Aircraft* 47(4), 1152-1166.

- Thürrner, G. & Wüthrich, C. A. (1998). Computing vertex normals from polygonal facets. Journal of Graphics Tools 3(1), 43-46 (angle-weighted node normals of the prism layers, section 13f).
- ANSYS Fluent Meshing User's Guide, mesh quality: equivolume skewness of tetrahedra (section 13g).
- Geuzaine, C. & Remacle, J.-F. (2009). Gmsh: a 3-D finite element mesh generator with built-in pre- and post-processing facilities. Int. J. Numer. Meth. Engng 79, 1309-1331 (surface and Delaunay volume meshes, sections 13e-13f).
- Moeller, T., Trumbore, B. (1997). Fast, minimum storage ray / triangle intersection. Journal of Graphics Tools 2(1), 21-28. (section 13n.3: where a line crosses a boundary face)
- Doi, A., Koide, A. (1991). An efficient method of triangulating equi-valued surfaces by using tetrahedral cells. IEICE Transactions E74(1), 214-224. (section 13n.1: marching tetrahedra)
