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

(empty)
