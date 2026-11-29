Model: **Opus** (a new block topology with many design decisions and a measured quality bar).

# Stage: wing tip blocking (the wing C-grid template, finished)

Part of the structured blocking stage (`structured_blocking.md`, ledger 22). Read `docs/gap_register.md`, the ledger
entries 18-22 and theory manual 13o (blocking), 13o.15 (mixed meshes) first. The user is new to programming and knows
CFD: explain plans and results in plain words; commit after each working step; quality over speed (the user's words:
"we don't move on with errors", "don't compromise on the quality").

## Context: what exists and what failed

* Branch `wip/wing-cgrid` (NOT merged into main) holds:
  * `aeroflowsim/blocking/templates.py: wing_blocks` - a wing in a half domain (root on the symmetry plane y = box
    lo, span +y, chord x). Six blocks per cross-section (x right, z up):
    front upper A-LE-UP-U0, rear upper UP-TE-UT-U0, wake upper TE-W-UW-UT, and the mirror images below; A on the front
    side level with the LE, U0 / D0 the box's front corners, UT / DT above / below the TE, W on the outflow side. The
    LE is a corner of two blocks (90 degrees each), the sharp TE of four. UP / LO: the surface point within 1-15 %
    chord where the wall normal points most nearly at the box's front corner (block edge UP-U0 leaves the wall at
    about 90 degrees). Laws: geometric from the wall (h_wall = 0.1 c / n_normal) on all normal edges; tanh (h_le,
    h_te) on the wing's rear edges only (box sides even); geometric h_te along the wake.
  * `aeroflowsim/gui/blocking_logic.py: wing_shape / _section / _wing_section / suggest_wing` (sections cut from the
    wall triangles just inside the root and the tip), LEVELS_WING coarse (8, 32, 20, 24, 20), medium (12, 48, 30, 36,
    30), fine (18, 72, 45, 54, 45) = (front, rear, wake, normal, span); stale / remake handling.
  * `aeroflowsim/mixed_mesh.py`: a second rim criterion (a point half an edge across the rim edge, away from its
    block face, inside the surface) needed where the CAD draws an outline more coarsely than the blocks.
* Measured on the ONERA M6 (validation/onera_m6: STEP written by `write_step`, Enclosure3D box upstream 5, downstream
  8, lateral 5, half): root -> tip blocks fine (coarse: 46,080 hexahedra, all positive, non-orthogonality 47 deg).
* Beyond the FLAT tip with a SHARP trailing edge, three designs failed (ledger 22): tetrahedra beyond the tip (the
  tip plane cuts wall-clustered cells: slivers, 90 deg); one cap block (counts force front = rear); three cap blocks
  (the rear cap is a thin triangle mapped as a quad: folds near the nose).
* The enclosure tool adds the same clearance in y and z, so a user's wing always has an open tip: the template is
  useless until the tip works.

## Decisions already made

* No tetrahedra at the wing tip (mixed meshes must never cut wall clustering).
* The blocks near the wing keep the C-grid of the branch (it is valid and measured).
* Every template passes its own smart spacing rules at every level (tests exist for the other templates).

## The work

1. **Choose the tip topology by experiment** (one change at a time, measured: smallest scaled determinant, largest
   non-orthogonality, volume ratio, negative cells, on the M6 at coarse and medium):
   a. **C-O tip**: the wall-normal block layer wraps round the tip: the upper and lower wall blocks continue over the
      tip face, the tip face is covered by the same surface grid (spanwise lines run over the tip from the upper to
      the lower edge), with the singular points at the tip's LE and TE handled by collapsed block edges (degenerate
      blocks -> prisms at those two lines; the mesher already makes wedges from merged vertices: `mesher._wedge`).
   b. **H-cap with an O-grid**: an inner O-grid round the cap region beyond the tip with the TE handled by a wedge
      (collapsed edge) instead of a 10-degree corner.
   c. **Rounded / pinched outline beyond the tip**: the outline's vertices UP / LO move onto the chord line at the
      far side (the cap closes to a sheet), cap blocks degenerate to wedges along the far side.
   Write down for each: cells, quality numbers, and why it was kept or dropped (ledger).
2. **Smoothing where needed**: the cap / tip faces are 2D TFI on a flat face; if a fold remains, elliptic smoothing of
   that face (Winslow in 2D, as the volume smoother) before the volume TFI.
3. **Merge the branch** with the chosen tip; tests: `tests/test_blocking.py` (template on an analytic or STEP wing:
   hexahedra / wedges only, positive, determinant above a stated bound, wall nodes on the CAD to 1e-9 c), the
   template passes its own spacing rules at every level, `tests/test_blocking_logic.py` (wing_shape finds the M6, the
   suggestion's reasons, stale / remake), a GUI test (Blocks from a template on a wing: one undo step).
4. **Refinement study** on the ONERA M6 (three levels, factor 1.5 per direction; Euler, M 0.8395, 3.06 deg as
   validation/onera_m6) against the tetrahedral result (Cp RMS 0.0945 mean over six sections): the blocked mesh must
   be in the converging range before any registration. Tolerances agreed with the user BEFORE the registered runs.
5. **Docs**: theory manual 13o.16 (the wing C-grid and its tip, the failed designs with numbers), user guide
   (Blocking tab: wings), CHANGELOG, gap register (wing-tip row), ledger.

## Walk through the user's next actions (CLAUDE.md rule 19)

Blocks from a template on a wing -> change the level -> re-mesh (only changed pieces) -> change the wing (another
STEP) -> the tab says the blocks are stale -> remake -> delete the far blocks (mixed mesh: must be refused or warned if
the interface would cut wall clustering) -> undo -> reopen the project.

## Quality gates

* No negative cell, no folded block face, at any level, in the half domain of the M6 and of a straight untapered wing.
* Worst non-orthogonality and volume ratio stated per level; near the tip within 10 deg of the rest of the wing grid.
* `validation/report.md` untouched unless a case is registered (then report every moved number).

## Done when

* The wing C-grid template meshes the ONERA M6 at all three levels with positive cells and the stated quality, from
  the Blocking tab, tested; the branch is merged; the three-level study is read and shown to the user with a proposed
  tolerance; docs and gap register updated.

## Progress log

### 23 Nov 2026: the tip topology, chosen by experiment (ONERA M6, coarse unless stated)

Measured with the template's own mesh of the M6 STEP in the validation box (upstream 5, downstream 8, lateral 5 L,
half). Root -> tip on its own (before this stage): non-orthogonality 46.8 deg, volume ratio 3.7, determinant 0.43.

| # | design (one change at a time) | bad cells | min det | max non-orth | max vol. ratio | kept? |
|---|---|---:|---:|---:|---:|---|
| 0 | three caps of ledger 22 (UP-TE-LO-X, nose caps with Z) - reproduced | 179 | -26.9 | 180 | 2,562 | no: folds |
| 1 | C-O tip, two caps collapsed at the tip LE and TE: (LE, UP, LO, LE), (UP, TE, TE, LO) | 0 | 0.27 | 89.3 | 79 | no: the round nose has 180 deg at the tip LE, the LE prisms are flat |
| 2 | inner point X on the chord line below UP / LO: nose = two polar quarter-discs collapsed at X (cu, cl), rear = two caps collapsed at the sharp TE (ru_cap, rl_cap) | 0 | 0.26 | 89.7 | 128 | topology kept |
| 2a | + n_beyond = n_span (growth 1.77 -> 1.3) | 0 | 0.40 | 88.8 | 134 | no effect on the cause |
| 2b | + chord line X - TE and the far-side outline get the wing's tanh law (they had even cells) | 0 | 0.13 | 35 at the tip, 89.7 far out | 249 | kept |
| 2c | + whole beyond-tip outline sides tied to a helper surface (tip section swept along y) | 121 | -1.6e10 | 180 | 8,526 | no: two surfaces on the nose edge, 7x slower |
| 2d | + far-side outline edges tied to the tip section as curves | 0 | 0.33 | 90.0 | 125 | no: 10 um differences x needle cells 2.6 m long |
| 2e | + far-side outline = EXACT copy of the tip's (new `Blocking.copy_edge`, corners included) | 0 | **0.43** | **46.8** | 83 | **kept**: cells beyond the tip are straight prisms |
| 2f | + across the cap geometric from X (growth 1.3), medium | 0 | 0.44 | 47.2 | 112 (was 124) | replaced by 3 |
| 3 | spacing without jumps (the template's own smart rules at every level, on a straight NACA wing and the M6): h_le = front cell size, cap lines h_le at X -> h_wall at the outline, box sides start with the size of the line they continue, wake and beyond-tip counts from the geometry (growth <= 1.2 at coarse, x 1.5 per level); bug found: the lower front edge LE-LO never got n_front (8 cells at every level) | 0 | 0.41 | 47.2 | 220 (tip TE); root -> tip 1.8 | **kept** |
| 3a | wall-normal lines from the TE start at f x h_te (f = 0.25 / 0.5 / 1 / 2) | 0 | 0.40 | 65 / 62 / 59 / 56 | 15 / 30 / 61 / 123 | no: f = 0.5 has 16,508 cells above 50 deg, f = 0 none |
| 3b | + 20 Winslow sweeps (mesher smooth) | 0 | 0.21 | 89.8 | 24 | no |

Why the high volume ratio stays (design 3): next to the sharp trailing edge the tip face is only h_te x tan(theta_TE)
thick (about 0.1 mm), while the cells just outside the outline are h_wall tall. It scales as h_wall / h_te, so it
grows with refinement. It touches 600 prisms at coarse (one row along the tip's TE and LE lines, every span layer
beyond the tip); no cell is above 50 deg non-orthogonal. Clustering the outside cells at the TE (3a) only moves the
problem into 16,000 skewed far-field cells. Not tried: a blunt TE (geometry change, the user's decision).

Final (design 3, 23 Nov 2026), M6 in the validation box:

| level | cells (hexahedra + prisms) | negative | min det | max non-orth | max vol. ratio (tip TE) | vol. ratio root -> tip |
|---|---:|---:|---:|---:|---:|---:|
| coarse | 189,440 (188,840 + 600) | 0 | 0.41 | 47.2 | 220 | 1.8 |
| medium | 644,256 | 0 | 0.45 | 47.4 | 323 | 1.8 |
| fine | 2,184,624 | 0 | 0.47 | 47.6 | 521 | 1.8 |

Beyond the tip the worst non-orthogonality is 46.8 / 47.2 / 47.4 deg: no worse than root -> tip (gate: within 10 deg).
Also found: a STEP read as millimetres (a 1.2 mm M6) is not recognised as a wing: the workspace's drawing triangles
are too coarse at that size to find the nose (gap register).

### 23 Nov 2026: flow study, coarse level (merged into main first: fast-forward, 1,536 fast tests pass)

`tools/blocked_wing_study.py run coarse` (Euler, M 0.8395, 3.06 deg, as validation/onera_m6), 189,440 cells:
12,000 iterations NOT converged (20 min). Rerun to 30,000 (47 min, history in
validation/results/blocked_wing/coarse_30k_history.npz): the residual falls 4.6 orders by iteration ~7,500 and then
stays at 1.6-3.5e-5 (no limit on the CFL, no positivity events, limiter frozen at 1,876); the tolerance is 1e-6.
Forces have settled to 8-9 digits: CL (side force) 0.28434967, CD 0.01338161, and the Cp RMS per section is the same as
after 12,000 iterations: 0.0674 / 0.0692 / 0.0703 / 0.0697 / 0.1052 / 0.0732, mean 0.0759 (tetrahedra, 612k cells:
0.0945). NOT a result yet: the software's verdict is "not converged". Medium and fine not run (stopped, decision with
the user): either find where the residual stalls (likely the row of thin prisms along the tip's TE, volume ratio 220;
a controlled test: residual map of the last iterations) or judge convergence on the monitors.

### 24 Nov 2026: where the coarse residual stalls (user: "diagnose the stall")

Tool `tools/blocked_wing_residual_map.py` (run 9,000 iterations, rebuild the solver on the final state with its frozen
limiter, each cell's share of the sum of R^2 that the solver's RMS residual is made of).
* Baseline: 79 % of the stalled residual in 100 cells. (A) wake-line cells far downstream (x 4-10 m) in the last span
  layer next to the far side: h_wall (2.6 mm) thick, metres long - the wall clustering carried along the wake to the
  outflow; (B) about 8 cells on the upper surface near the tip (x 0.77 m, y 1.07-1.12 m, ~17 % local chord), just
  behind the tip's front block edge, where the forward shock meets the tip. NOT the thin prisms at the tip's TE.
  (A first map weighted the cells by their time step and pointed at the inflow region: wrong measure, discarded.)
* One change: wake-line clustering relaxed towards the outflow (first cell 10 h_wall at the outflow side, W - UW /
  W - DW). Residual at 9,000 iterations 2.6e-5 -> 5.9e-6, (A) gone from the map. Full run 20,000 iterations: falls
  5.4 orders, then 4-6e-6 (tolerance 1e-6): still "not converged". Forces and Cp unchanged: CL 0.28439, CD 0.01339,
  mean Cp RMS 0.07586 (was 0.07585). Mesh: non-orthogonality 47.2 -> 51.0 deg (wake blocks), the rest unchanged.
  Kept as the template default (`wake_relax` = 10).
* Left: cluster (B). Next controlled tests: is it the block edge UP - U0 crossing the shock (move UP), the span
  clustering at the tip (h_tip), or the frozen limiter at a shock (a solver question, not the mesh)?

### 24 Nov 2026: cluster (B), three controlled tests (coarse, 9,000 iterations, wake relaxed; baseline 5.9e-6)

| test (one change) | residual at 9,000 | where the largest share sits |
|---|---:|---|
| baseline | 5.9e-6 | (B) upper surface near the tip, x 0.77, y 1.07-1.12 (shock meets tip) |
| span cells at the tip 3x larger (h_tip 0.045 m) | 6.7e-6 | the tip's leading-edge corner (x 0.70, y 1.18-1.22) |
| freeze_limiter 6 instead of 4 | 5.9e-6, identical | identical: the limiter froze at 1,876 by the STALL rule (about 2.4 orders), not by the drop |
| never freeze the limiter (freeze_limiter 0) | 5.0e-6 | (B) gone; the thin prisms at the tip TE, far side |

Reading: the floor is about 5e-6 in every variant and its place moves with each change (no single bad mesh spot);
with the frozen limiter it sits at the shock near the tip (the "monotone" freeze still lets the limiter fall, so it
keeps nudging the shock cells). Next: the medium mesh (better resolved shocks) to see if the floor drops.

### Medium M6 run (20,000 iterations, wake_relax 10)

644,256 cells, 0 negative, min det 0.45, max non-orthogonality 51.0°. Residual 4.4e-6 at the end
(5.1e-6 at 15,000): **not converged** (tolerance 1e-6), the same floor as coarse (4-6e-6). Limiter
frozen by the stall rule at iteration 3417. CL 0.28924, CD 0.012571, mean Cp RMS 0.0796 (per section
0.0805 / 0.0751 / 0.0690 / 0.0711 / 0.1023 / 0.0798; tetrahedral reference 0.0945). Wall time 2.07 h
(16 threads). Finding: the floor does not drop with refinement, so it is not a coarse-mesh shock
resolution effect; the next controlled test is the limiter itself (e.g. a smooth limiter or a
lower freeze threshold), one change at a time.

### Three-level study finished and the residual floor tested (29-30 Nov 2026)

How it was run (lesson of 29 Nov: a 7-hour fine run started as a child of the Claude session was killed when the
session restarted): `tools/blocked_wing_study.py run2`, started OUTSIDE the session (its own Windows process), 18
threads, a checkpoint every 15 minutes (carry-on from it), a progress line every 250 iterations, and a stop when the
forces have settled. Coarse from the free stream (stopped at 10,500, 15.5 min); fine started from the coarse flow
interpolated onto it. The PC slept 16:32-00:43 (no work lost: the run paused); the fine run's CD swings +-0.1 %
(0.012108 - 0.012123) so the coarse / medium rule (CL and CD within 2e-5 over 2,000 iterations) never fired there: the
run was stopped at 9,872 and carried on from its checkpoint with CL and CD within 0.2 % over 1,000 iterations; it
stopped at 10,750 (both rules are recorded in the runs' JSON).

| level | cells | iterations | CL | CD | mean Cp RMS | s1 | s2 | s3 | s4 | s5 | s6 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| coarse | 189,440 | 10,500 | 0.28439 | 0.01339 | 0.0759 | 0.0674 | 0.0692 | 0.0703 | 0.0697 | 0.1052 | 0.0733 |
| medium | 644,256 | 20,000 | 0.28924 | 0.01257 | 0.0796 | 0.0805 | 0.0751 | 0.0690 | 0.0711 | 0.1023 | 0.0798 |
| fine | 2,184,624 | 10,750 | 0.29106 | 0.01211 | 0.0902 | 0.0946 | 0.0867 | 0.0825 | 0.0786 | 0.1077 | 0.0914 |

Grid study (Celik et al. 2008, h = cells^(-1/3), `tools/blocked_wing_analysis.py`):
* **CL**: observed order 2.40, extrapolated 0.29215, GCI fine 0.47 %, asymptotic ratio 1.01 - converged.
* **CD**: order 1.39, extrapolated 0.01151, GCI fine 6.2 %, ratio 0.96.
* **Mean Cp RMS against the experiment grows with refinement** (0.076 -> 0.080 -> 0.090; tetrahedra 0.0945). The
  section pictures (validation/results/blocked_wing/sections.png) show why: the inviscid shock sits AFT of the measured
  one and is sharper (sections 1-4); the coarse mesh smears it, which happens to sit closer to the wind-tunnel data.
  The Cp RMS therefore measures the Euler model's error (no boundary layer), not the mesh error: it is not a
  convergence measure, and the fine blocked value agrees with the registered tetrahedral case.

Residual floor, controlled tests on coarse (one change each, same start):

| run | final residual | lowest | CL | CD | mean Cp RMS | limiter frozen at |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 5.3e-6 | 3.5e-6 | 0.284395 | 0.013385 | 0.0759 | 1875 |
| carbuncle fix off | 5.5e-6 | 3.6e-6 | 0.284385 | 0.013385 | 0.0758 | 1875 |
| Venkatakrishnan K = 5 (not 1) | 4.0e-6 | 3.6e-6 | 0.284545 | 0.012758 | 0.0775 | 1890 |

The floor is NOT caused by the carbuncle switch, the limiter strength or the limiter freezing (frozen near iteration
1,880 in every run, yet the floor stays). Cause still open; the forces are settled to 6-7 digits in every run. K = 5
lowers CD by 4.7 % (less artificial dissipation; a known effect, CL unchanged). Proposal to the user (not decided):
judge this case by settled forces with the residual drop reported, and keep the tetrahedral M6 as the registered 3D
wing case; nothing registered.
