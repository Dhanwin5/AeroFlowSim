# Sphere gap: brief for a new session (13 Nov 2026)

Self-contained hand-over of the one open 3D validation failure. Read `CLAUDE.md` first (rules 4, 15, 18, 20 apply).
Full history: ledger of `docs/roadmap/3d_shock_stability.md` (this stage) and ledger 1e / 1g of
`docs/roadmap/3d_accuracy_on_tetrahedra.md`; theory manual sections 12.2 (HLLC / HLLE hybrid) and 13k (shock position on
simplex meshes).

## 1. The gap

| Item | Value |
|---|---|
| Case | `validation/euler3d_sphere` (template `cases/external_3d`), Mach 3, air, sphere D = 0.1 m, quarter domain, tetrahedra, wall cells 20 mm, far field 0.12 m, ~60k cells |
| Measured stand-off | **0.2269 R** (full domain), 0.2264 R (forebody only, settled to round-off) |
| Row `standoff` vs Billig 0.2050 R, 5 % | **FAIL** in every report since 4 Nov 2026 (limit 0.2152) |
| Row `standoff_2d` (2D axisymmetric run) | PASS |
| Row `standoff_euler` vs mesh-converged axisymmetric Euler 0.2139 R, 2 % (added 13 Nov, user approved, not yet scored) | would FAIL: +5.8 % |
| Related 2D row | `euler2d_cylinder_triangles` FAIL 0.7027 vs Billig 0.6485, but converged Euler is +7.6 % from Billig, so that row can never pass at 5 % (a reference problem, not a scheme problem) |

Key fact: converged inviscid Euler is itself +4.4 % from Billig for the sphere. The real defect is that **3D tetrahedra
settle 4-6 % away from the converged Euler answer** (0.2139), while 2D axisymmetric triangles of the same size give
0.2142.

## 2. What is established (measured, do NOT re-measure)

Tool: `tools/shock_stability_study.py` (forebody sphere `downstream = 0`, 43k cells at 20 mm, ~1 min; or the 2D
cylinder). It refuses unknown input names. Results in `validation/results/shock_study.jsonl`.

* **It is steady, not an instability.** 20 mm forebody converges to round-off (dp 5.7e-13 over 10 iterations), 10 mm to
  dp 8.8e-9 at 20,000 iterations. The oscillating cells of ledger 1g only exist on ~3 mm meshes.
* **Refinement does not cure it.** Forebody 40 / 20 / 10 mm: 0.2360 / 0.2264 / 0.2293 R. Full domain 60k / 144k / 359k
  cells: 0.2269 / 0.2236 / 0.2230 R. The tetrahedral value tends to ~0.222, not 0.2139.
* **Scale:** a 20 mm cell is 0.4 R; the stand-off is about half a cell; the error is ~3 % of one cell.

Ruled out, one change each:

| Suspect | Experiment | Result |
|---|---|---|
| Faceted wall | prism layers on the wall | 0.22694 (no change) |
| Cell shape per se | 2D axisymmetric triangles, 20 mm | 0.2142 (= structured) |
| Quarter-domain axis | half domain | 0.2297 |
| Measurement | cell values vs node values | 0.2230 vs 0.2269 (only +0.004) |
| Field resolution | far field 0.06 m (307k cells) | 0.2342 (further out) |
| Wake / domain end | forebody only | settles, error stays |
| Domain size | 10 D up / 20 D down / 5 D lateral, same near-body cells | 0.2341 (no help; Mach 3: nothing travels upstream) |
| HLLE blend pushes the shock out | pure HLLC (carbuncle_fix off), 20 mm | 0.2294 (further out: the blend pulls it IN) |
| HLLE everywhere | 10 mm | settles, 0.2365 (smeared further out) |
| Limiter | Venkatakrishnan K 1 / 5 / 20, 20 mm | 0.2264 / 0.2247 / 0.2256 |
| Rotated hybrid (Nishikawa & Kitamura 2008) in the shock band | `num.experiment=rotated_band`, NumPy | 0.2210 but nose p = 1.065 p0' (unphysical) |
| Rotated hybrid on every face | `rotated_all` | unsteady (15,904 cells, dp 2 %), 0.2238 |
| Spurious entropy | shock-layer entropy on the stagnation line | +0.75 % (structured -1.3 %): explains ~1/4 of the excess |

## 3. Open leads (in this order; one hypothesis at a time)

1. **First order, 3D tets vs 2D axisymmetric triangles at matched cell size** (removes reconstruction entirely). First
   find the 2D input sizes that give the same wall / shock cell size (2D sizes are in reference lengths; surface_size
   0.2 gave only 1,541 cells - not matched). If first order already differs, the cause is in the first-order 3D operator
   (face geometry, fluxes on skewed faces, the symmetry-plane ghost states); if not, it is in the reconstruction.
2. **Gradient method in 3D:** least squares vs Green-Gauss node values (default) on the 20 mm forebody.
3. **Why the nose pressure overshoots pitot** with `rotated_band` (1.065 p0') and with the default (1.022 p0').
4. Only after the cause is known: design the cure the way serious codes do, NumPy = Numba to 1e-12, GPU-ready, then
   MMS >= 1.9 on every cell type, Sod, Mach 6 cylinder, full re-validation (see the stage file, parts 4-7).

## 4. Tools and knobs

* `python tools/shock_stability_study.py sphere <mm> [input=value] [num.<Numerics field>=value]`; `sphere2d`
  (structured axisymmetric), `sphere2dtri`, `cylinder`. Prints stand-off, oscillating cells, shock-layer entropy, nose
  pressure / p0', shock distance on 0 / 30 / 60 deg rays, and saves a ray picture in `validation/results/shock_study/`.
* `AEROFLOWSIM_BACKEND=numpy` for experiments only in the NumPy path; `AFS_KEEP_BOX=<m>` keeps the validation-domain cell
  size inside a refinement box.
* `Numerics.experiment` ("hlle_all", "rotated_band", "rotated_all"; default "" = normal, results unchanged) and
  `flux.rotated_hybrid_flux` are EXPERIMENTS: before the stage ends either turn the chosen one into the real numerics
  (both paths, tested) or remove them.

## 5. Rules for whoever continues

* Never change a reference or tolerance; ask the user first. No SHORTFALL as end state.
* Test every new measurement on a known field first (the shock-layer measurement failed this once: wrong nose position).
* Done = `validation/report.md` PASS after a run you read. One heavy job at a time (32 GB; another program, PostEngine,
  held ~12 GB on 12 Nov and stopped a 239k-cell run).
* Any flux change touches 2D: list every moved 2D number old -> new; no 2D case may go from PASS to FAIL.
* Ledger entry + commit after every part.

## 6. Literature check (13 Nov 2026, web research)

* **Independent inviscid reference:** Van Dyke & Gordon, NASA TR R-1 (1959), Table III, case 176 (sphere, M = 3,
  gamma = 7/5): Delta / R_shock = 0.13505, R_body / R_shock = 0.634, so **Delta / R_body = 0.2130**. Our mesh-converged
  axisymmetric Euler 0.2139 agrees within 0.4 %. Billig (0.2050) is 3.8 % BELOW exact inviscid theory at Mach 3 (same
  table: M = 4 gives 0.1742 vs Billig 0.175; M = infinity 0.1283). The `standoff_euler` row's value is therefore
  confirmed by an independent source (the row itself stays as registered).
* **Same symptom in another code:** mallard (open-source GPU Euler code, GitHub MatthewBonanni/mallard PR #77): inviscid
  Mach 3 sphere, quarter domain, ~800k Gmsh tetrahedra, HLL + TENO5: **0.226 R** (+10 % vs Billig); RHLL dropped because
  of a stagnation-line carbuncle. Our 0.2264 is the same number: a known behaviour of standard upwind schemes on tets.
* **Cause named by NASA:** Gnoffo (2009), AIAA 2009-599 (FUN3D): "Tetrahedral cell topologies by their very nature will
  always have at least one surface that is skewed to the captured shock"; skewness in a conventional (two-state,
  quasi-1D) upwind flux smears the flow into "a non-physical distribution of entropy from streamline to streamline
  crossing the shock", hardly damped in the stagnation region. NASA practice: prismatic (shock-aligned) cells at the
  body AND the bow shock ("no better alternative with today's algorithms"), or shock adaptation / shock fitting. Gnoffo's
  multi-dimensional rotated reconstruction helped symmetry but rang at the shock and stalled convergence.
  -> Leads to add: (a) prism / hex layers aligned with the bow shock (a meshing cure); (b) shock-adapted tet meshes;
  (c) a genuinely multi-dimensional flux (research-level). Our entropy measurement (+2 %) fits Gnoffo's mechanism.
* **Tolerances:** AIAA G-077-1998 and ASME V&V 20 set NO universal percentage; the required accuracy is fixed per
  intended use (Oberkampf & Roy). Billig is a fit to experiments; ballistic-range stand-off measurements carry about
  +-3-8 % (Springer 2017, 5-6.5 km/s spheres).
