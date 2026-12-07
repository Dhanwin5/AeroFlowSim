# Changelog

## 0.5.0 - The AI chat (7 December 2026)

Type what you want to simulate in plain words, approve a plan, and get the numbers, pictures and a plain verdict on whether to trust them, without the workbench. Release notes: docs/release_notes_next.md.

### fixes from the user's test (7 December 2026)

- The chat's input sits in the middle with the welcome card on a new chat (like the big chat apps) and is docked at
  the bottom once the conversation starts; messages and input share one centred column (at most 800 px); the input
  grows with the text up to 8 lines.

- "Continue the run" after Stop carries on from the stopped iteration on the same mesh (as the workbench's Run), never
  re-runs the automatic mesh check, and says "Continued from iteration 300 of run 1"; the stopped run's own mesh check
  is compared once the continued run has converged.
- The mesh check (and the trust card's mesh study) treats a number below 1e-3 of the largest of its kind as zero: a
  symmetric wedge at alpha 0 is checked on Cd, not on a noise-level Cl ("1.4e+02 %" before).
- The trust card and the result card judge convergence by the answer, as engineers do: green when the asked (else
  key) number has settled (less than 0.1 % over the last 20 % of the iterations, at least 300), also with a stalled
  residual ("Cd settled (0.02 % over the last 600 iterations); the residual stopped at 1e-5, which is usual for this
  flow"); an oscillation within +-1 % is green with its band ("Cd = 0.921 +- 0.004 (oscillating)"); amber only for a
  number still drifting or oscillating more, and "Not converged" always says what it means for the number. The
  solver's stopping rule, the checks, summary.yaml and the validation report are unchanged.

- From the real-AI walk-through: plain speed words ("twice the speed of sound") also count with the local AI (the
  model's value was refused and the speed asked again when it equalled the default); the model's refused proposals
  are no longer shown as "Not used" warnings but folded under the plan card's Details ("AI suggestions not used (n)",
  only for inputs on the card; all kept in chat.jsonl); the mesh check's coarser run never answers a request and its
  card is one folded line; "push", "force", "efficiency", "how much gas" name thrust, Isp and mass flow; a near-zero
  Cl (below 1 % of Cd) is not judged for settling, and a band above +-10 % is "still changing"; a nozzle's
  total-pressure loss is a blue tip on the trust card when the mesh check shows the asked number changes at most 1 %
  (checks.py unchanged).

### shape families for "draw" and plain sentences (6 December 2026)

- "air flow around my car", "draw a car / model rocket / bird wing / airship": three exact shapes of the family side by
  side at their usual size (no AI needed; a length in the words scales them); Use 1/2/3, Longer / Shorter / Taller /
  Lower, "a bit longer", "more like a van", Show the sizes. A model only picks the family for other words.
- A car is on the road by default: the body template's half domain with the car at its ride height above y = 0
  (the road, a slip wall; the mesher now meshes a body wholly above the cut as a closed hole); "In free air" is
  one click; the plan card says which.
- New shapes (rule 17, tested): car side profile (the DrivAer notchback, fastback and estateback; SUV, van; typical
  size and ride height per kind), the Ahmed body (published dimensions,
  25 deg slant) and an airship hull; new shape group "Road vehicles". Free drawing stays for other shapes, labelled
  experimental.
- Measured with qwen3:4b and qwen3:8b on 6 prompts, judged from the pictures: 5 of 6 show the asked thing (free
  drawing before: 2-3 and 5 usable of 15).

### plain language in the chat (6 December 2026)

- Speeds in words ("the speed of sound", "twice the speed of sound") and with units (km/h, m/s, mph, knots) become the
  Mach number, traced to the words; a missing speed is asked with plain buttons ("How fast does it fly?").
- Plain shape words: "plane wing" (NACA 0012), "pointed nose" (nose cone), "spaceship coming back" (capsule, Mach 6,
  with an honest note: no high-temperature gas effects), "bullet" (ogive nose with a cylinder), "a shock wave" (10 deg
  wedge at Mach 2, the shock and its theory angle named). Checked by tools/plain_language_check.py
  (validation/results/plain_language_check.md).

### the chat after the real-AI walk-through (6 December 2026)

- Plan cards give the usual time, measured on converged runs ("Run (about 30 s)"); the upper bound (every iteration)
  moved to the folded **Details**, with the size, the other settings and the numerics notes.
- The automatic mesh check is one line under the answer ("Mesh check: Cd 0.1472; on a coarser mesh 0.1482 (0.66 %)",
  **Why?**); the answer is Run 1.
- Projects are named from the plan ("Wedge 10°, Mach 2.5"); series read "Mach 1, Mach 3" (no "-" unit); no false
  "proposed twice" note on a series.
- Nozzle requests (thrust, Isp, chamber pressure, throat) start the axisymmetric nozzle, with "Quick 1D estimate
  instead"; the chat asks only for what is truly missing (chat.toml "ask").

### finer default mesh, automatic mesh check, draw from words, composite shapes (5 December 2026)

- **Default mesh of the body template (external_2d) halved** (surface 0.0025 L, far field 1 L), chosen by a mesh
  refinement study (validation/results/mesh_study_external_2d.md): Cd of the first-hour bodies within 0.7 % of the
  extrapolated value (was up to 2.1 % off). Runs take 11-92 s instead of 4-30 s. Validation: all pass; the cylinder on
  triangles stand-off (an explained shortfall) moved from 8.363 % to 8.610 % off Billig's correlation.
- **Automatic mesh check in the chat:** a quick run is first run on a coarser mesh, and the answer says how much the
  number changes ("this mesh is within about 0.3 %"); green needs it within 1 %. 3D and slow viscous runs keep the
  button "Run a finer mesh (about N min)". Not for the runs of a series or a "Run a finer mesh" run; Stop during the
  check stops. It can be switched off in the chat.
- Found: Cd on triangle meshes scatters by about +-0.5 % once the mesh is fine enough (a noise floor); the 1 % green
  threshold sits just above it (gap register).
- **Draw from words in the chat** (needs a local or online AI): "draw a car side profile, 4.5 m long" gives three
  drawings side by side, each a strict sketch form (lines, arcs, splines, fillets, mirror) that AeroFlowSim checks
  (closed, not crossing, sensible size, the asked length) and builds with the geometry kernel; mechanical slips (a
  straight "arc", a step to nowhere, a half outline off the axis) are repaired and listed. The pick becomes the
  geometry, editable in the sketcher; nothing is meshed before. Measured with small local models (gap register).
- **New shapes:** *Rocket body (nose, body, boat-tail)* and *Nozzle with plenum*, in the shape library and the chat.
- **The "Temperature range" check is measured** (6 Dec 2026): it reports the share of the flow volume outside the gas
  data's range and warns only from 5 %; a smaller share is information, a blue tip in the chat. Before, every
  supersonic run in air above about Mach 2.4 was amber in the chat because a few cells near the nose passed 474 K. The
  check also names cells hotter than the total temperature (a numerical overshoot, found in near-vacuum base wakes).
  Validation compares no check levels: no validated number changed.
- **Draw from words is labelled experimental** in the chat (measured: 2-3 of 15 drawings usable with the Standard
  model, 5 of 15 with the Large one).
- Found: the NACA 0012 Mach 0.8 lift plateaus 2.8-3.3 % below its reference on every mesh (transonic shock capturing on
  triangles; gap register, P1); no reference or tolerance changed.

### AI chat, Part 2, and the triangle update limit (5 December 2026)

- **Divergence fixed:** the nose cone with a flat base (Mach 2, 3) and the 10 deg wedge (Mach 2) on the default triangle
  mesh no longer diverge: "Update limit 0.2 on triangle meshes" (Setup step, Numerics; on by default in the body,
  custom-geometry and imported-mesh templates; structured and quad-dominant meshes keep no limit; a typed limit wins).
  After a divergence the first fix offered is the update limit. Validated numbers that moved: see validation/report.md.
- **3D in the chat** ("in 3D"), with time and memory shown first and a second click above your limits.
- **Attach / drop your own files:** meshes (Gmsh, Fluent ASCII, SU2, CGNS) and 2D geometry (DXF, STEP, IGES,
  coordinates), boundaries asked with preset buttons.
- **Sweeps** ("from 5 to 30 bar in 6 steps") with a table and a plot; an unfinished series is offered on reopening.
- **Explanations:** "why did it diverge?", "why is the thrust lower than theory?", "what limits the accuracy?", from
  the run's own numbers and checks.
- **Online AI (your own key)** as the chat's brain, only with its own opt-in.
- **Installer:** tick box "Set up local AI after installing" (opens that page once; downloads nothing).

### AI chat, fixes from the first tester's chat (5 December 2026)

- **What runs is exactly the plan card.** The flow model is always on the card, and every setting that differs from
  the template's defaults is a row with its source. Choosing a viscous model puts the smart rule's inflation layers
  (first cell for y+ about 1, enough layers for the boundary layer) on the card too. If inputs changed after the card,
  Run shows a new card. Before, a suggestion's *Apply* could switch to Spalart-Allmaras with the card still reading
  "2D Euler" and no wall layers.
- **Series:** "at mach 1 and mach 3", "Mach 1, 2 and 3", "at 10 and 20 bar" give one plan card with N runs and the time
  for all; the runs go one after another, then one table of the key numbers and a picture of each run. Stop ends the
  series; *Continue the series* runs the rest. The smart rules look at every value. Before, the second value was
  dropped silently.
- **Reading:** a number without a unit takes the unit of the same kind of number in the message ("dia = 1m and
  length =1"), and it is traced on the card even when it equals the default; a number that cannot be placed is
  always named in *Not used*.
- **Can you trust it?** (redesigned: see the next item) The first line said what can be used ("Cd can be used (pressure drag is 99.97 % of it); the
  friction drag is not reliable because y+ is 193"). Every amber row has a button that does the fix (Re-mesh for
  y+ about 1, Check with a finer mesh, Continue the run, Apply: ...). Wall y+ rows appear only for viscous runs. The
  Validation row is one line with *Details*. Mesh independence now compares a key number that is not zero (Cd of a
  symmetric body, not Cl = 0).
- **The trust card, redesigned:** one answer first, about the numbers you asked for: green "Ready to use: the drag
  coefficient Cd is reliable on this mesh", blue "Ready to use: one optional improvement", amber "Use with care: ... is
  affected because ...", red "Not usable yet: ..., press ...". Amber and red only when a problem touches an asked or
  key number; everything else is a blue tip with its button (friction that is 0.02 % of Cd, only one mesh,
  validation shortfalls). The fixes are buttons under the answer; the checks are folded under "Show the N checks";
  every key number in the result card has ✓ reliable / ⚠ with care / ✖ not usable. Chips after every answer, a
  one-line summary on the plan card ("Will run: 2 runs, Euler, up to about 3 min"), errors that say what to press.
- **Pictures and post-processing in the chat:** pictures frame the body (about three body lengths, mirrored for
  axisymmetric results) instead of the whole far field. Words change the picture ("temperature with 20 levels",
  "banded pressure, viridis", "streamlines", "zoom on the nose", "Cp along the wall"). Exports: CSV, VTU, Tecplot,
  PNG. The CSV and VTU exports of the chat had no fields before; fixed. The new **Results panel** next to the chat is
  the workbench's own Results workspace (zoom, pan, probe, every panel and export), so the chat never needs the
  workbench.
- Known: a nose cone or wedge with a flat base at Mach 2 and above can diverge on the default external_2d mesh
  (gap register; to be diagnosed in AI chat, Part 2, Part 0). No solver code and no validated number changed.

### AI chat, Part 1 (4 December 2026)

- **The AI chat** (start page: *Start a chat*; tool bar *Chat*, Ctrl+Shift+C): type what you want ("Nitrogen nozzle,
  10 bar, 300 K, 2 mm throat, what thrust?"); AeroFlowSim asks what is missing with buttons, shows a run plan with the
  source of every value, runs it after your click (progress, Stop, Cancel) and answers with the key numbers, pictures
  (contours, wall and axis plots, residuals, mesh), exports and a report. Follow-ups ("now at 30 bar", "compare")
  keep every run of the chat for comparison. Templates: quasi-1D nozzle, axisymmetric nozzle, 2D bodies and airfoils.
- **Can you trust it?** under every result: the software's verdict, residual drop, mass balance, every warning with
  what to try, the difference to theory, mesh independence (a finer mesh with one click; the Grid Convergence Index
  after three meshes) and the template's validation cases. Never greener than the checks.
- Works with **no AI** (guided mode); a **local AI** on your own computer reads longer sentences. Every number in an
  answer comes from AeroFlowSim's results, never from the AI.
- **Sidebar of chats** (each chat is a project; search, rename, duplicate, delete to the recycle bin) and a
  **Chat / Workbench** switch on the same project.
- **Tools > Set up local AI**: looks at your memory and graphics card, suggests a brain, downloads the local AI
  server's official installer and the model with progress and Cancel, only after your click (CLAUDE.md rule 12).
- Fix (Setup-step assistant too): a number written with a unit is now traced only in that unit, so a model that
  turns "10 bar" into 100 bar is refused.
- No change to the solver, the meshes or any validated number.

## 0.4.1 - Neutral wording for AI apps (1 December 2026)

- Installer: the PATH option now reads "Let AI apps and the command line start AeroFlowSim" (it was "Let Claude and the
  command line..."): the AI connector works with any app that supports MCP, not one in particular.
- README and release notes: the connector works with any MCP app (Claude, VS Code / GitHub Copilot, Cursor, Windsurf and
  others); the `.mcpb` files are only Claude Desktop's one-click shortcut.
- README: installing from source moved to CONTRIBUTING.md; the README shows the installer only.
- No change to the solver, the meshes or any result: validation is unchanged from 0.4.0.

## 0.4.0 - 3D Euler at the 2D standard (30 November 2026)

3D inviscid flow reaches the 2D standard: 3D validation cases pass, the same Results workspace, structured blocking, 3D sketching and 3D mesh import as 2D. 3D turbulence (SA / SST) is NOT in this release: it is validated in 2D only and refused on 3D meshes until its 3D validation passes. Validation: 37 of 37 cases pass (7 explained shortfalls; the 2D cylinder vs Billig is explained: the converged inviscid stand-off is 7.6 % above Billig's experimental correlation). Full notes: docs/release_notes_next.md.

### 3D geometry sketching and 3D mesh import (November 2026)

- **Sketch on a plane in 3D**: *Bodies > Sketch on a plane…* (XY / YZ / ZX moved by an offset, or a picked flat face that
  the sketch then follows) opens the 2D sketch workspace on that plane: the same tools, snapping, constraints and
  driving dimensions; the model's edges show grey on the plane to snap to; every edit is one undo step.
- **Revolve / Extrude a sketch**: about the x / y / z axis or a line of the sketch, any angle; along the normal, both
  ways, with a draft angle; as a new body or joined to / cut from a body. Faces are named after the sketch edges, so
  names survive editing the sketch.
- **Shell** and **Pattern** (linear, circular) in the 3D Edit menu; **Measure** distance and angle between two picked items.
- **Fluent 3D ASCII meshes** are read (tetrahedra, pyramids, prisms, hexahedra, cell zones; binary and polyhedral files
  are refused with advice). *Start from an existing mesh* now takes 3D files (solved in 3D) and has a
  **boundary-type table** (Boundary types > Table...), for 2D and 3D.
- Validation: 7 new exact geometry references (Pappus, prismatoid, shell walls, pattern, face names), all PASS; no
  other validated number changed.
- Not available: a draft on a face of an existing body, an offset of a whole body (not offered by the CAD kernel), a
  Fluent export (the 3D side convention could not be confirmed).
- Structured blocking: faces made by a split are checked for sagging and tied on the sphere O-grid; the cone and
  nozzle templates were measured to have no split face on a round surface.

### Wing tip blocking (November 2026)

Nothing is released or announced. **No solver code changed; `validation/report.md` is untouched.**

- **Wing C-grid template** (Blocking tab, "Blocks from a template" on a wing in a half domain): six blocks per
  cross-section from root to tip and, beyond a flat tip, four cap blocks that fill the wing's outline out to the far
  side (prisms along the tip's sharp trailing edge and along one inner line, every other cell a hexahedron). ONERA M6
  in the validation box: 189,440 / 644,256 / 2,184,624 cells (coarse / medium / fine), none negative, determinant
  >= 0.41, worst non-orthogonality 47 deg (the same beyond the tip as root to tip); the largest neighbour-volume ratio
  (220 / 323 / 521) is in one row of cells along the tip's trailing edge, where the tip is about 0.1 mm thick.
- Blocking: an edge can be an exact copy of another (`Blocking.copy_edge`, used for the wing's outline on the far
  side, so the cells beyond the tip are straight prisms).
- Fixed (wing template, never released): the lower front edge kept 8 cells at every level; cell-size jumps at the box
  sides, the up / lo points and the wake (the template now passes its own spacing rules at every level).
- New study tool `tools/blocked_wing_study.py` (ONERA M6 on the blocked C-grid, three levels).

### Structured blocking, Session B: GUI, templates and export (November 2026)

Nothing is released or announced. **Solver change:** the monotone limiter freeze (a frozen limiter may only fall and is never above the live one; the HLLC/HLLE weight may only rise), which removed the positivity fallbacks of the sphere wake. **Validated numbers that moved** (full run read 20 Nov 2026; 35 of 36 cases pass, the cylinder on triangles fails as before): NACA 0012 Mach 0.8 Cl 0.3352 -> 0.3436 on the fine mesh (SHORTFALL -> PASS, error 4.8 -> 2.4 %, tolerance 3 %; all three meshes now converge, the middle one had a limit cycle), Cd 0.02174 -> 0.02220; ONERA M6 mean Cp RMS 0.0996 -> 0.0945, CL 0.2875 -> 0.2883, CD 0.0158 -> 0.0163; Mach 3 cylinder on triangles converges now (5,912 iterations; was 20,000) with stand-off 0.70271 -> 0.70278 R (still FAIL); 3D quarter nozzle mass-flow ratio 1.00507 -> 1.00522, thrust 1.00222 -> 1.00239; sphere (forebody convergence, rerun) converges in 1,366 iterations (was 20,000, not converged), stand-off 0.215423 R, nose entropy 1.00584 -> 1.00587; other changes in the 6th digit.

- Structured blocking in the 3D Geometry step (Blocking tab): templates chosen from the geometry with reasons (O-grid around a round body with a shock shell; butterfly O-grid for ducts and nozzles, cut at the throat), cells, spacing, split (round splits follow a sphere), block list, Wrap with an O-grid, Delete, Remove, remake after a geometry change; every edit one undo step. The Mesh step meshes a blocked geometry with hexahedra; Export mesh offers structured multi-block CGNS.
- Fixed: a revolved contour of several segments (the 3D nozzle wall) was shown and measured as its last piece only; CAD projection could land on the far side of a quarter sphere.
- **Convergence judged on the forebody** (Numerics > Convergence judged on: "Monitors only (unsteady wake)"): for flows with an unsteady region a steady run cannot converge (the inviscid sphere wake); converged when the residual has dropped 2 orders and the forebody monitors (forebody pressure drag Cd_front, largest wall pressure Cp_max) have settled. New validity check "Unsteady wake" reports how much the total Cd still moves and that inviscid wake quantities are not physical. The sphere validation case uses it (user decision 20 Nov 2026; references and tolerances unchanged). Default unchanged ("Residual and monitors").
- Blocking: only the pieces an edit touched are re-meshed (the mesh is identical to a fresh one); Suggested spacing (smart rules: size jumps along grid lines, steep growth, first cell for y+ = 1 in viscous runs, applied only by the user); O-grid around a pointed cone (the tip a block corner, all domains); the sphere's shock shell is placed outside the bow shock estimated for the case's Mach number.
- Changed: the butterfly template of ducts and nozzles has no cell-size jumps any more (core size from the cell counts, axial cells graded with the radius): fewer cells for the same throat resolution (coarse 6,656 -> 2,944). The nozzle pre-study numbers of the roadmap ledger (19, 20) were made with the old template.
- **Mixed meshes**: delete the outer blocks and the Mesh step fills the rest of the fluid with tetrahedra, joined to the blocks node for node through pyramids (quarter and half domains, a nozzle exit on its base wall; tetrahedra grow from the interface at the template's growth rate). The wing C-grid template is not finished (the tip needs its own blocks; work kept on branch wip/wing-cgrid).
- **Fixed: CAD projection past the edge of a face** (block meshes): OpenCASCADE's closest point lies on the untrimmed surface, so wall nodes just past a sharp nozzle throat were placed up to 3.3 % inside the wall; now kept on the face. **New validation case** `blocked_nozzle`: the 3D nozzle on a blocked butterfly O-grid vs the extrapolated axisymmetric nozzle, PASS (mass flow 1.1 %, thrust 1.0 %, Isp 0.11 %; tolerances agreed with the user). 36 of 37 cases pass (the cylinder on triangles fails as before).
- Fixed: spacing laws could give a negative cell (two-sided geometric law with end cells out of reach) or cells shrunk to zero (tanh with a large first cell); such laws are now refused in plain words. The 3D workspace drew nothing for a cone (the drawing triangulation failed at the tip).

### Structured blocking, Session A: the mesher without a GUI (November 2026)

Nothing is released or announced. **No solver code changed; `validation/report.md` is untouched.** No template uses
the new mesher yet; the GUI comes in Session B.

- **Blocks** (`aeroflowsim/blocking/`): multi-block structured meshes of quadrilaterals (2D) and hexahedra (3D) in the
  style of ICEM CFD Hexa: split, delete, merge vertices (wedge blocks give prisms), O-grid (full, or passing through
  chosen faces: half and quarter O-grids), linked parallel edges, cell counts per edge class. Every edit is one step
  of a history saved with the geometry (history.json format 3, written only when a blocking exists: older projects
  are saved exactly as before) and replayed, with ids that stay the same when earlier steps change.
- **Association:** block faces are tied to surfaces (analytic or CAD faces from the 3D workspace, including STEP);
  edges and corners follow automatically; one call ties every outer face to the nearest surface and reports the
  rest. Boundary nodes lie on the CAD to better than 1e-9 x the body size.
- **Spacing laws:** uniform, geometric (one or both ends, or a ratio), bi-geometric, tanh (one or both ends), table;
  first and last cell exact.
- **Mesher:** transfinite interpolation with arc-length blending, optional elliptic (Winslow) smoothing; the result is
  the usual face-based mesh, so the solver, export and Results work on it unchanged.
- **Quality:** new measures determinant (3 x 3 x 3) and warpage for quadrilaterals, hexahedra and prisms; a folded cell
  (determinant <= 0) now stops a run with a message saying where it is. Mesh checks of quad and hex meshes therefore
  list one more line (Determinant).
- **2D O-grid and C-grid as blocks:** the same nodes as before to 2e-14 m (the 2D templates still use the old code).
- **Mach 3 sphere on a blocked O-grid** (a study, `tools/blocked_sphere_study.py`; not a validation case): the stand-off
  coarse mesh converges in 1,900 iterations; on three meshes the stand-off goes 0.2186 -> 0.2173 -> 0.2164 R
  (extrapolated 0.214 R) and the nose pressure 0.982 -> 0.987 -> 0.991 of pitot; the medium and fine runs stop at the
  iteration limit with positivity fallbacks behind the shoulder (theory manual 13o.7). Lesson: interior faces made by
  a split must be tied to a surface, or the shell sags and the flow is wrong.

### 3D Results workspace (November 2026)

Nothing is released or announced. **No solver code changed; `validation/report.md` is untouched.**

- **One Results workspace for 2D and 3D.** A 3D result now opens in the same workspace as a 2D one: the seven tabs
  on the left (Display, Surfaces, Reports, XY plot, Snapshots, Fields, Animation), one, two or four linked views,
  saved scenes, the plots and key numbers under the view, the result card. The separate, smaller 3D panel is no
  longer used.
- **Surfaces in 3D:** named planes, iso-surfaces, clips, lines, rakes and points, made by typing or by clicking on a
  drawn surface, stored in the project as geometry (they survive a new run and a new mesh) and reused by Reports and
  XY plots. A plane typed exactly through mesh nodes (z = 0 of a symmetric mesh) is now complete; before, it was
  empty.
- **Display in 3D:** boundaries to show and their opacity, colour map, automatic / typed / whole-domain range, bands,
  contour lines with labels, log scale, number format, colour-bar position, mesh edges (on a plane: the outlines of
  the cut cells), outline of the domain, vectors on surfaces, mirror about the symmetry planes, standard views.
- **Streamlines in 3D:** a new tracer through the face-based mesh (4th-order Runge-Kutta, cell by cell, no VTK),
  seeded from a line, a plane or boundary, a point or a cloud of points. Checked on uniform flow (straight to
  round-off) and on a solid-body rotation (the radius drift equals the Runge-Kutta prediction).
- **Reports and XY plots in 3D:** area, averages, mass flow and fluxes on planes and iso-surfaces (exact for uniform
  flow); box and sphere regions; forces with side force and three moments; a wall cut by a plane gives the section
  in the order of the curve (Cp round a wing section).
- **Fields, hover, histogram:** custom formulas with `w` and `z`; the value under the cursor on a surface; histogram.
- **Animation of 3D runs:** playback in the 3D view, GIF / MP4 of the view as shown. A frame is the whole field (20
  bytes per cell); the recording stays under 400 MB, so a mesh of a million cells keeps 20 frames instead of up to
  100 (the tab says so). Playing a frame on a 239,000-cell wing took 3 to 4 s and now takes 0.02 s.
- **Fixed:** the 3D flux balance showed the z-momentum under "Energy"; the shock indicator (`mach_normal`) ignored
  the z velocity; 3D results recomputed their boundary fluxes instead of using the solver's stored ones; the
  recorder counted four variables per cell in 3D instead of five; node values of the coordinate fields at boundary
  nodes.
- **Planned next:** 3D geometry sketching and 3D mesh import
  (`docs/roadmap/3d_geometry_sketching_and_mesh_import.md`).

### The Mach 3 sphere: cause found (November 2026)

Nothing is released or announced. **No solver code changed; every 2D number in `validation/report.md` is identical.**

- **Why the sphere failed.** Not a defect of the flux. The validation mesh had about two cells between the bow shock
  and the nose (mesh sizes are in body diameters: "0.02" is 2 mm at the wall and about 4.5 mm at the shock), and the
  stand-off measurement read 2 % too high on such cells. Both were found with tests on a shock at a known position.
- **Shock-aligned prism layers.** Prism layers may now be thick enough to contain a bow shock (the mesher removes
  the axis edge nodes that the last column of layers covers). Sphere: stand-off 0.2264 R on tetrahedra, 0.2154 R on
  50 layers of 0.6 mm; false entropy behind the shock 0.75 % -> 0.02 %. Existing prism meshes are unchanged.
- **The 2D "mesh-converged" stand-off 0.2139 R was a measurement error** of the same kind; measured properly it is
  0.2151 R, the same as 3D.
- **Sphere validation rows (user's decision):** pressure and entropy at the stagnation point against exact theory,
  stand-off against Van Dyke & Gordon's inviscid solution (NASA TR R-1, 1959) and against the fine-grid 2D value.
  Tolerances come from a recipe fixed beforehand: uncertainty of the reference + Grid Convergence Index of a
  three-mesh study. Billig's correlation (a fit to experiments, about 5 % below inviscid theory at Mach 3) is
  reported, not scored. **Result: PASS** (nose pressure 0.6 %, entropy 0.6 %, stand-off 1.1 % from Van Dyke &
  Gordon and 0.15 % from 2D). The validation report: 35 of 36 cases pass (was 34); still failing: the 2D cylinder on
  triangles against Billig.
- **Removed:** the flux experiments of this stage (rotated hybrid, HLLE on every face).
- **User guide:** blunt bodies in supersonic flow need prism layers that reach past the bow shock.
- **Planned:** structured multi-block meshing (`docs/roadmap/structured_blocking.md`).

### 3D accuracy on tetrahedra (November 2026)

Three of the four failing 3D validation cases now pass; nothing is released or announced (3D is not yet at the 2D
standard). The full validation report: 34 of 36 cases pass (was 31 of 35). No solver code changed: every 2D number in
`validation/report.md` is identical.

- **3D nozzle** (`nozzle_3d`): the default mesh has 10 cells across the throat (surface size 0.1, was 0.2). Mass flow
  vs the axisymmetric nozzle 1.028 -> 1.005, thrust 1.023 -> 1.002: PASS. Runs take longer (about 46,000 cells). The
  3D laminar nozzle comparison moved with it (Cd ratio 1.008 -> 1.012, still PASS). Projects saved before keep their
  own mesh size (shown as "needs update": press Run).
- **3D ramp validation:** a bug in the stand-off measurement (empty bins counted as zero pressure) is fixed; scored on
  32 cells per side (user's decision, tolerance unchanged): 1.83 -> 1.018, PASS.
- **3D cone validation:** a refinement box at the shock and the domain ending at the cone base (re-registered with
  the user's OK; reference and tolerance unchanged): PASS (31.95 vs 31.21 deg).
- **external_3d:** "Downstream" may now be 0 (the domain ends at the back of the body).
- **Prism layers:** at a sharp tip where the layers cross, the mesher now says so clearly instead of failing with a
  confusing error.
- **Turbulent flat plate (NASA TMR, SA and SST)** run in the validation for the first time: PASS.
- **Still failing:** the Mach 3 sphere on tetrahedra (bow-shock stand-off 0.2269 R, limit 0.2152 R): a shock
  instability of the 3D scheme on fine tetrahedra, to be cured with new numerics in its own stage.

## 0.3.3 - Any AI app, not only Claude (November 2026)

- **AeroFlowSim works with any AI app that supports MCP servers on your computer**, and now says so and helps with
  each: Tools > Use with AI assistants has a tab with the exact text for **Claude, VS Code (GitHub Copilot), Cursor,
  Windsurf, Claude Code and other MCP apps** (VS Code's own `servers` format included), each with where to paste it.
- **The same guidance for every AI:** the server's instructions, which every MCP app receives, now carry the template
  chooser, units, mesh advice, the honesty and cost rules and what AeroFlowSim cannot do (before, the full guide was
  only in the Claude skill). A test checks that every template is named there.
- README and user guide: "Use it with an AI assistant", with set-up for each app. Tested so far: Claude.
- No solver, template or validated number changed (results of 0.3.2 projects show "needs update": press Run).

## 0.3.2 - Add AeroFlowSim to Claude in a few clicks (November 2026)

- **Add to Claude.** Tools > Use with AI assistants has a button **Add to Claude: make the plugin file**. It writes
  `AeroFlowSim-Claude-plugin.zip` into the workspace folder (with the full path of this AeroFlowSim, the workspace
  folder, the AeroFlowSim skill and the logo) and opens that folder. In Claude: **Customize > Plugins > Add >
  Upload**, choose the file, Upload. Then ask Claude "List the AeroFlowSim templates". No configuration file to
  edit. (Current Claude Desktop versions add programs that run on this computer as plugins; "Add custom connector"
  only takes internet (HTTPS) servers.) Tested in Claude Desktop 4.23118 on Windows.
- Installing the plugin is the user's permission (Claude shows what it is and asks first), so the "Allow" tick is not
  needed for it: the plugin starts `AeroFlowSim mcp --extension --workspace <folder>`. Remove or switch off the plugin
  in Claude to stop it. Everything else is unchanged: local only, the workspace folder only, nothing deleted.
- The logo: the plugin carries `icon` (read by Anthropic's plugin directory; Claude shows a plain icon for plugins
  you upload yourself until AeroFlowSim is listed in the directory).
- Also new: `tools/build_mcpb.py` writes a Claude Desktop extension (.mcpb, checked against the official schema) for
  Claude Desktop versions that install extensions; attached to every release. The installer bundles the skill and
  its smoke test checks it.
- **Ready for Anthropic's plugin directory:** the plugin in `integrations/claude` starts the installed program by
  its name (`AeroFlowSim mcp --extension`, no path variable, as the directory requires), has a README that says what
  it runs and sends, the logo, licence, documentation, support and privacy links; new `PRIVACY.md`. The Windows
  installer has a ticked box "Let Claude and the command line start AeroFlowSim (add it to PATH)" (the user's PATH,
  removed again on uninstall). Tested: Claude ran `list_templates` through the uploaded plugin in a normal chat.
- No solver, template or validated number changed (results of 0.3.1 projects show "needs update": press Run).

## 0.3.1 - The AI connector in the installed program (November 2026)

- **The installed program now includes the AI connector.** 0.3.0 installers left out the MCP package, so Claude and
  other AI apps could not use AeroFlowSim unless it was installed from source. Now `AeroFlowSim.exe mcp` (Windows; the
  program inside AeroFlowSim.app on macOS, the AppImage on Linux) serves the connector, and **Tools > Use with AI
  assistants** shows configuration text with the path of the installed program; its **Test** button works there too.
- A configuration written for a Python installation (`... -m aeroflowsim mcp`) also works with the program.
- The Claude Code plugin asks for "AeroFlowSim program (or its python)".
- The installer smoke test now starts the connector and lists its tools; the installer build stops if the MCP
  package is missing.
- No solver, template or validated number changed. As at every release the version is part of every fingerprint:
  results of 0.3.0 projects show "needs update" (press Run).

## 0.3.0 - Full 3D release: multiple zones, 3D completeness, 3D validation (November 2026)

- **Multiple cell zones** (2D and 3D): the Geometry step's *Fluid zones* joins overlapping fluid bodies with
  OpenCASCADE Fragment (conformal interfaces; the later body wins), with a name, a cell size and "exclude" per zone;
  meshes carry `cell_zones`; interface fluxes are stored, so the flux balance is shown per zone and per interface
  (conservation to round-off, tested); a zone can be a start region of a run; field *Cell zone* in Results.
  Mesh files keep zones: Gmsh physical surfaces / volumes, SU2 NZONE, CGNS (several zones, and now 3D CGNS import),
  Fluent cell zones. A one-zone mesh is exactly the mesh of before (arrays, files, results).
- **3D nozzles**: new template *3D nozzle (3D Euler)* (`nozzle_3d`: the axisymmetric nozzle's contour revolved, quarter
  or full, optional plume region as a second zone, exit numbers on the zone interface), the *Plume / plenum* tool round
  any fluid nozzle, a tutorial (`docs/tutorials/nozzle_3d_plume.md`) and the example *N2 nozzle 3D with plume*.
- **3D Results**: tabs Patches, XY plot (a field along a plane cut of the walls, e.g. Cp along a wing section), Reports
  (report definitions; 3D force reports now equal the solver's Cd) and Snapshots (save, compare key numbers).
- **3D geometry**: edge picking (Edges filter), local edge size, fillet and chamfer of solid edges, split bodies by a
  plane. Geometry dialogs follow *View > Units*. Internal-flow `external_3d` projects hide the free-stream inputs.
- **Shock position on tetrahedra (measured, no scheme change)**: on a structured grid the solver's converged Mach 3
  cylinder stand-off is 0.698 R (+7.6 % from Billig's correlation); the triangle mesh is within 0.7 % of it. The
  sphere's tetrahedral stand-off (60k / 144k / 359k cells: 0.2269 / 0.2236 / 0.2230 R) approaches the structured
  0.2139 R but levels off about 3.5 % above it: resolution is most of the gap, a smaller simplex part remains open.
  Tool: `tools/shock_position_study.py`.
- **Validation**: new `nozzle_3d` (3D quarter vs axisymmetric: Isp PASS 0.49 %, mass flow +2.8 % and thrust +2.3 %
  SHORTFALL vs the pre-registered 2 %), `nozzle_3d_laminar` (3D CubeSat with prism layers: Cd 0.83 %, Isp 0.43 % - PASS), `onera_m6` (Euler, M 0.8395,
  3.06 deg, 612k tetrahedra, NASA NPARC data: mean Cp RMS over six sections 0.0996, pre-registered limit 0.10 - PASS, just
  inside; Spalart-Allmaras not run - SHORTFALL); sphere Re 100: PENDING REFERENCE.
- `validation/report.md` lists cases with no saved result as NOT RUN (the turbulent flat plate) instead of refusing to
  rebuild.
- No validated number of earlier cases changed (no default, scheme or template file of an existing case changed).
- As at every release the version is part of every fingerprint: results of 0.2 projects are shown as "needs
  update" (Run brings them up to date; the examples are regenerated).

### AI connector: drive AeroFlowSim from Claude or any MCP app (November 2026)

- New command `aeroflowsim mcp`: a local MCP server (stdio only, no network port) with 25 tools over a new tool
  layer `aeroflowsim/api.py`: templates, gases, shapes, projects, inputs with units, geometry, mesh, checks, background
  runs (status, Stop, Continue), results with the software's verdict, PNG plots, compare, export, report, validation
  report, docs search. Optional extra `pip install -e ".[ai]"` (official MCP Python SDK, pinned); nothing loaded
  without it.
- Off by default: Tools > Use with AI assistants (allow, workspace folder, copy snippets for Claude Desktop, Claude
  Code and other MCP apps, Test button) or `aeroflowsim settings --allow-ai-connector on`.
- Safety: one workspace folder (no `..`, absolute, UNC, reserved names, links), nothing deleted or overwritten,
  inputs only through the schema checks, gas properties only from the library, confirmation before long runs, one run
  at a time with a time limit, honest verdicts (no numbers from a diverged run), `ai_log.jsonl` provenance, file text
  marked untrusted.
- Claude skill + Claude Code plugin (`integrations/claude/`) and a plugin marketplace at the repository root.
- Fixed: contour pictures of a (nearly) uniform field failed ("Contour levels must be increasing"), also in reports.

### Viscous flow: laminar, Spalart-Allmaras, k-omega SST (November 2026)

- New input **Flow model** (Euler / Laminar / Spalart-Allmaras / k-omega SST) in every Euler template, default Euler:
  old projects and every Euler validation number unchanged.
- Laminar Navier-Stokes in 2D, axisymmetric (hoop stress) and 3D; corrected face gradients; viscous time step and
  LU-SGS diagonal; Numba kernels equal to NumPy to 1e-12. NS MMS order 1.74-2.06 on eight mesh kinds.
- New boundary type **No-slip wall** (adiabatic / isothermal, sliding velocity); walls become no-slip under a viscous model.
- Turbulence: SA-noft2 and SST-2003 (vorticity production, TMR SST-V), loosely coupled implicit, exact wall distance.
- Wall fields: wall shear, Cf, heat flux, Stanton number, y+; pressure and friction drag; plots and post-processing
  fields; smart rule for the flow model; check of y+.
- Validation: Couette (with viscous heating), Poiseuille (axisymmetric), square duct (3D), Blasius, Mach 2 plate heat
  transfer, cylinder Re 40 (pending reference), TMR turbulent flat plate, cube-sat nozzle Re sweep: see report.md.

### Robust second order on triangles and tetrahedra (November 2026)

- New gradient **Green-Gauss (node values)**: a vertex-neighbour stencil, exact for linear fields on any cell type
  (Numba kernel). Shock regions on tetrahedra no longer stall: a 30 deg ramp went from a stall at 0.26 to 4e-8, and
  the 10 deg cone converges. 3D MMS order on tetrahedra rose from 1.75 to 1.86.
- New Numerics input **Implicit update limit** (default 0 = off): no cell's density, energy or pressure changes by more
  than this fraction per LU-SGS iteration. Runs on triangles and tetrahedra no longer diverge in the near-vacuum wake
  behind blunt bodies. Counted in the run info.
- 3D template defaults: node-value gradients and an update limit of 0.2. For 2D meshes with more than half triangles,
  *Suggested numerics* proposes the same. 2D defaults are unchanged.
- The run log and the command line name the active numerics at every run start.
- Old projects stay up to date: an input added later is left out of the fingerprint while it holds its old value.
- Validation:
  - pass: cone Cp (+1.7 %, converged), tetrahedral ramp convergence;
  - shortfalls: bow-shock stand-off on simplex meshes (3D sphere +10.7 %, 2D cylinder on triangles +8.4 %), cone shock
    angle (+7 %, +5 % on a finer mesh), ramp tet/hex stand-off on a 16-cell box (pre-registered tolerance too tight).
- Measurement fixes: the stand-off of the sphere and cylinder cases is read from the interpolated field along the
  stagnation line (the cell-band method interpolated across gaps).
- `tools/robustness_cases.py`: the reproduction set with a worst-cell diagnosis.

### 3D Euler solver (November 2026)

### 3D flow solver
- The Euler solver runs on 3D meshes (tetrahedra, pyramids, prisms, hexahedra; 5 equations), with every boundary
  condition through the face normal, implicit LU-SGS, local time steps, CFL back-off and positivity fallback as in 2D.
  2D and axisymmetric results are bit for bit unchanged.
- Template **Body in free stream (3D Euler)** (`external_3d`, was mesh only): angle of attack and sideslip, half and
  quarter domains (forces of the whole body), Cd / Cl / Cy, moment vector and Cm, Cp on the walls, reference area and
  length from the walls (smart rule) or typed, a *Mesh only* option. A fluid nozzle (faces inlet / outlet) is solved
  as an internal flow: mass flow, thrust two ways, Isp, Cf.
- 3D defaults: LU-SGS with Green-Gauss gradients and Venkatakrishnan K = 1 (measured: least squares on tetrahedra
  oscillates near strong shocks and in slow inlet regions). Prism layers off by default.
- 3D runs autosave a restart file every 15 minutes; Run continues from it after Cancel or a crash. A *Run memory* check
  estimates the memory (about 4 GB per million cells) and warns above 70 % of the free memory.
- 3D mesh import: Gmsh .msh v2 / v4 and SU2 (*Start from an existing mesh*, `mesh-info`, `mesh-convert`).

### 3D results
- The Results step shows 3D results: walls coloured by any field, a moveable slice plane, iso-surfaces, 3D
  streamlines, probe by right-click, key numbers, .vtu and CSV export; the report has slice pictures; `run`, `report`
  and `export` work for 3D projects.

### Examples, verification and validation
- Examples *Sphere at Mach 3 (3D)* and *N2 nozzle 3D* (the example STEP nozzle, solved).
- 3D MMS (order 2 on hexahedra, prisms, tetrahedra), free-stream preservation on every cell type, 2D extrusion and
  closed-body checks; validation `euler3d_cone` (Taylor-Maccoll), `euler3d_sphere` (Billig, with the 2D axisymmetric
  twin and Mach 6), `euler3d_nozzle` (3D vs 2D axisymmetric), `mms_euler3d`; tolerances pre-registered. Nozzle and
  MMS pass; the 3D sphere (diverges on 60k tetrahedra) and the cone (shock angle +7 %, Cp +3.6 %) are SHORTFALLS.

### Fixed
- 3D: residual normalisation of a momentum component that is zero by symmetry; far-field chatter at near-sonic
  outflow; animation frames of 3D runs.

### 3D geometry and meshing (November 2026)

### 3D geometry workspace
- New template **Body in free stream (3D, mesh only)** (`external_3d`): sphere, cylinder, nose cone or box in a box,
  cylinder or sphere far field (optionally a half domain with a symmetry plane). The 3D flow solver follows in the
  next stage; the Run step says so.
- The Geometry step of a 3D template is a clickable 3D workspace: bodies (box, cylinder, sphere, cone, revolve of a
  profile or a nozzle wall CSV, extrude), STEP / IGES import (closed shells are sewn into solids), transform, union /
  subtract / intersect, fluid / solid, delete, enclosure, face names (with a prism-layer tick per wall), refinement
  regions (box, sphere, cylinder), suggested sizes and first-layer height. Faces are picked with the mouse (Shift / Ctrl
  adds), by box (left to right: inside, right to left: touching), hidden, isolated and cut by a section plane. Every edit
  is undoable; names stay on their faces after upstream changes (stable face ids). STEP export of 3D geometry.
- Saved as `geometry/history.json` format 2 (`"dimension": 3`); 2D histories are written exactly as before, so old
  projects keep their fingerprints and results.

### 3D meshes
- Gmsh tetrahedra with prism layers grown from the named walls (angle-weighted normals, mitre stretch at wall edges,
  ending cleanly on flat neighbouring boundaries such as symmetry, inlet and outlet planes), sizes from the walls, the
  curvature and refinement regions, a minimum size (sharp tips), a cell estimate and a 3 million cell limit.
- 3D quality: equivolume skewness of tetrahedra, smallest dihedral angle, first-layer height reached, volume ratio;
  checks before any run (negative volume is an error).
- Mesh step in 3D: boundary faces in their colours or coloured by a quality field, a cut through the volume (x / y / z,
  moveable), a quality histogram, Worst cell, cell and face picking. *Export mesh…* writes ParaView .vtu, Gmsh .msh, SU2
  and CGNS (2D and 3D); command line `export <project> --mesh FILE`.

### Validation
- `validation/geometry_3d` (24 exact volumes / areas / STEP round trip / stable face ids, errors below 1e-14) and
  `validation/mesh_3d` (sphere in a box, three levels: fluid volume 0.000 %, wall area 0.04-0.55 %, first prism layer
  0.4 %). No validated 2D number changed.

## 0.2.0a3 - Linux and macOS, flow animation (October 2026)

### Linux and macOS

- Installers for every system on each release: macOS disk images for Apple silicon and Intel Macs (drag to
  Applications), a Linux AppImage (one file, Ubuntu 22.04 and newer), next to the Windows installer. Each is built and
  smoke-tested (a 1D and a 2D run, the GUI starts) by GitHub Actions. Not signed yet: macOS asks once (right-click >
  Open), as Windows SmartScreen does.
- `pip install aeroflowsim` works on all three systems: the templates, example projects, icons and docs are installed as
  data files (`<prefix>/share/aeroflowsim`), so the full program runs outside the source folder.
- macOS added to the automatic tests; macOS keeps its settings in `~/Library/Application Support/AeroFlowSim` and
  counts its physical CPU cores for the solver threads.

### Flow animation

- Results step, new **Animation** tab: play back how the flow developed during the run (the pseudo-time convergence
  of a steady run, from the start-up transient to the steady state): play / pause, step, slider, speed, loop, colour
  range fixed over all frames or per frame, iteration / time label; every view showing the current result plays the
  frame with its own Display settings. Save as animated GIF (paper style, display units); MP4 when ffmpeg is installed.
- Recording during 2D runs (project setting, on by default): automatic 50-100 frames over any run length, or every N
  iterations; float32 frames in `results/animation.npz` next to `run.npz`. A continued run appends frames, Start from
  scratch records a new set, out of date together with the results. Runs outside a project (scripts, validation)
  record nothing, and recording never changes a result (tested bit for bit). No validated number changes.
- 1D unsteady results (Sod shock tube): the stored snapshots play back in the field plot.
- Command line: `export <project> --animation out.gif [--field M] [--fps 10] [--per-frame-range]`.

## 0.2.0a2 - speed (Speed stage: Numba, multi-core, implicit LU-SGS) (October 2026)

### Speed stage (LU-SGS): implicit LU-SGS

- Implicit LU-SGS time stepping for steady 2D / axisymmetric runs, now the default (`Implicit LU-SGS` in Numerics):
  first-order Rusanov implicit operator (omega 1.5), axisymmetric pressure source on the diagonal, SER CFL ramp from the
  input CFL to 100, sequential (deterministic) sweeps. Quick validation set: all pass, 5.0 min (explicit 6.8 min); 117 of
  129 values unchanged to the printed digits, the other 12 within their tolerances (limiter frozen at another state;
  iteration-capped NACA runs get further). Projects saved with SSP-RK3 keep it.
- An interpolated start (new mesh) keeps the earlier run's residual normalisation.
- Validation suite: MMS study uses 6 worker processes sharing the cores (one per core with Numba threads ran out of
  memory).

## Speed stage (Numba): speed (Numba kernels, multi-core)

- The 2D / axisymmetric residual runs in compiled Numba kernels (`aeroflowsim/euler/kernels.py`): 9-17 x faster on
  one core, 31-70 x with the default 16 threads (`validation/timing.md`). The NumPy code is kept as the reference
  (equal to 1e-12, `tests/test_kernels.py`). Results do not depend on the thread count (bit-identical).
- Tools > Preferences: solver threads (default physical cores - 1, at most 16); command line `--threads`, `--backend`.
  Runs record the backend and thread count (Run step, report, command line, diagnostic info).
- New dependency: numba 0.68.1 (optional at run time: without it the NumPy solver runs and says so).
- Light per-push CI (`tests/test_smoke.py` + kernel and core tests); all fast tests and the quick validation set run on
  pull requests, weekly and on demand.
- `tools/timing.py`: timing table, profile, thread speed-up table.

## 0.2.0a1 - 2D alpha (October 2026)

First alpha release: a GUI-first 2D / axisymmetric Euler solver with post-processing, verification and validation.

**Solver and verification**
- Finite-volume 2D / axisymmetric Euler solver (rotated HLLC with HLLE carbuncle blend, least-squares gradients,
  Venkatakrishnan / Barth-Jespersen / no limiter, SSP-RK3 and Jameson stepping, local time steps), full
  boundary-condition set, live monitors, Stop keeps the flow, Run continues the current solution.
- Method of Manufactured Solutions: observed order 1.98-2.02 on quads, distorted quads, triangles and mixed meshes,
  planar and axisymmetric (`aeroflowsim/mms.py`); Grid Convergence Index tool (`aeroflowsim/gci.py`).
- Theory: Taylor-Maccoll cones, oblique shocks, Prandtl-Meyer expansions, shock-expansion theory
  (`aeroflowsim/gasdynamics.py`).

**Post-processing** (`aeroflowsim/post/`, used by the GUI, the command line, scripts and the report)
- Derived fields (Cp, schlieren, vorticity, shock indicator, enthalpies, mesh quality, per-cell residual) and safe
  custom field functions; node values; values at points and along lines (exact per cell).
- Named surfaces (boundary, line, rake, point, iso-line, x/y = c), surface and volume integrals, flux balance,
  forces and moments; report definitions as live monitors with CSV files and convergence criteria.
- XY plots with reference data and snapshot overlays; snapshots, comparison and difference fields; exports to CSV,
  VTU (cell + node data) and Tecplot; automatic HTML / PDF report.
- Run: patch regions for a fresh start; a new mesh starts from the old solution interpolated onto it.

**Desktop GUI**
- Results workspace for 2D flows: filled / banded / cell contours, contour lines with labels, vectors,
  streamlines, mirror, 3D revolved view, 1/2/4 linked views, saved scenes, picture export (paper style, any
  resolution, transparent), histogram, hover values, right-click menus.
- Help > Copy diagnostic info, log file, error dialog; example projects on the start page.

**Validation** (`validation/report.md`): Sod (1D, 2D), quasi-1D nozzle, Mach 2 wedge, diamond airfoil, 15 deg cone,
Prandtl-Meyer corner, Mach 6 cylinder with carbuncle metric, N2 nozzle with sharp and rounded throat, NACA 0012
(Vassberg and Jameson 2010), Back-Massier-Gier experimental nozzle, MMS; quick set on every push, full set weekly.

**Distribution**: Windows installer (per user, Start menu, .afsproj association, uninstaller; unsigned).

Known limitations: see `docs/gap_register.md` (explicit solver is slow; residual stalls near 1e-3-1e-4 at a few cells
on triangle meshes and at attached shocks; inviscid only; 2D only).
