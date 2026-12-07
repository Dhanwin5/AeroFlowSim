AI chat, Part 2: every template, sweeps and explanations in the chat, from testers' feedback. Model: Opus.
Paste everything below into ONE new Claude Code session. Never run two sessions on the same files at the same time.
This file is the plan; the ledger (progress log) goes at the bottom.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder C:\Projects\CFD software, GPL-3.0-or-later). The user is a beginner
programmer who knows aerospace engineering and CFD theory: explain in plain words; CFD needs no simplification. The
chat is the user's most important feature: people in industry test it and will not read the manual. It must stay the
most user-friendly CFD interface there is.

1. Start: `git status`, `git log -5`. If there are uncommitted changes you did not make, STOP and tell the user. Read
   CLAUDE.md, docs/gap_register.md (section 8 and the rows dated 4 Dec 2026), docs/roadmap/ai_chat.md (Decisions and
   the whole ledger), docs/developer_guide.md "The AI chat", docs/theory_manual.md 15, 15b and 15c, the user guide
   chapter "The AI chat", and skim aeroflowsim/chat/ (all), gui/chat_logic.py, gui/chat_window.py,
   gui/local_ai_dialog.py, assistant/review.py, api.py (`_estimate`, confirmation), tools/build_installer.py and
   tools/installer/. Write a short plan in plain words, then start.
2. Do not stop to ask, except: deleting files you did not create, a new dependency, anything outward-facing (push,
   release), changing CLAUDE.md rule 12, showing an AI company's or model family's name where users see it (incl. docs
   and screenshots) unless the user has answered that question (gap register row "naming"), changing a template's
   default, or any change to a validated number.
3. Ledger = your memory: after every part, commit, then add a ledger entry (done, how verified, next, anomalies).
4. Walk through the user's next actions for every feature (rule 19) and write them as tests (tests/test_chat.py with
   HeadlessHost and FixedBrain; tests/gui/test_chat_gui.py): new chat, follow-up, stop and continue, cancel, close and
   reopen, reopen an old chat, delete, workbench and back, a workbench change while the chat is open, no AI, AI server
   not running, a model that answers badly, a long run, a diverged run, out-of-date results.
5. Long runs (> 30 min) start outside the Claude process with checkpoints. The full fast suite takes about 22 min:
   run it in the background. A full GUI run may crash in `theme.apply_theme` (gap register, P1) unless the branch
   `refs/heads/claude/festive-chebyshev-065727` has been merged by the user: never merge it yourself.

## Goal

Every template of AeroFlowSim can be set up, run and understood from the chat, including the user's own CAD and
meshes and series of runs, and the chat explains its results in words (from the software's numbers and checks only).

## Context (what Part 1 built and found, 4 Dec 2026)

* Built (Part 1, commits 8543898, a54ccd0, eb5a301 and the docs commit after it): `aeroflowsim/chat/` without Qt
  (session = the conversation and a Host interface; intent form + review; brains Guided / Local AI / Fixed; run plan;
  answers; trust panel; catalogue from `cases/<t>/chat.toml`; chat.jsonl store; hardware), the chat page inside the
  main window (one Project, one JobRunner, one undo stack with the workbench), sidebar, Tools > Set up local AI.
  Templates in the chat: quasi1d_nozzle, nozzle_axi, external_2d. Every number in an answer comes from the results
  (tested with a fake model).
* Measured on this laptop (32 GB, 8 GB card), Standard brain (qwen3:4b), one session of five messages and two runs:
  card 6.8 s first message, 2.8-3.4 s follow-ups (57 s in all); processor only 27-38 s and 5-16 s (72-84 s).
  The server keeps a model loaded with its load options: `ollama stop <model>` before measuring the other device.
* Small-model mistakes found by that measurement and now caught (tests replay each answer): its own unit conversion
  ("10 bar" -> 1e7 Pa; a number written with a unit now counts only in that unit), "other" for a value change,
  "explain" for result requests (the guided rules' reading is used when it finds a value, result or run), a gas with
  "unit" N2 (ignored). Expect more of this kind from testers: every new one gets a test with the model's exact answer.
* Pre-existing, found by the chat tests: the external_2d DEFAULT (10 deg wedge, Mach 2) DIVERGES at about iteration
  152 (trailing corner), also with the smart rules' Lower CFL (0.4) and First-order start (500). A tester's first
  airfoil-type request may hit it. Gap register P1.
* Open questions to the user (gap register): naming the local AI server / model family in GUI and docs. (The GUI-crash
  branch was merged into wip/wing-cgrid by the user's session on 5 Dec 2026.)
* Done after Part 1 (5 Dec 2026, ai_chat.md ledger entry 6, from the first tester's chat): plan card = run (flow model
  always a row, every changed input a row, viscous model -> smart-rule wall layers, Run re-checks the card); SERIES of
  listed values ("at mach 1 and mach 3", "Mach 1, 2 and 3", "at 10 and 20 bar": one card, runs in turn, Stop /
  Continue the series, table + picture per run; intent key `series`, reviewed); units from the same message; mesh
  study on a non-zero number; trust headline says what can be used, a fix button per amber row; pictures framed on the
  body; chat words drive the Results workspace's Scene (`chat/post_commands.py`); the chat's Results panel = a second
  ResultsPage. Part 3 below therefore only adds: "from 5 to 30 bar in 6 steps" (from / to / steps in the rules and the
  intent), the XY plot of the asked number against the swept input, estimates per run and memory on the card, a
  reopened half-done series offered on the plan.
* Found 5 Dec 2026 (Part 0 must include it): the NOSE CONE with a flat base (external_2d, default mesh, Euler)
  diverges at Mach 2 and 3 about 100 iterations after the switch to second order, also with the smart rules' starts;
  Mach 1 and 1.5 converge. Same family as the default wedge. It is the testers' first kind of request.
* Small: an axisymmetric body's drag is labelled "Drag per unit span" (answers.label_of, from the planar wording):
  label by the result's geometry.

## Decisions (made: follow them)

1. Everything in ai_chat.md's Decisions still holds: the brain only fills the intent form; guided mode is first-class;
   nothing runs without the user's click on a plan; numbers only from the software; one chat = one project; no AI
   company or model name in the GUI without the user's OK.
2. **New intent kinds go through the same review.** A sweep is `{"intent": "sweep", "sweep": {"field", "from", "to",
   "steps" | "values", "unit"}}`: every number traceable to the text with the Part 1 rule (written unit only), the
   field an input of the template, at most 12 runs without an extra confirmation. The rules brain reads "from 5 to 30
   bar in 6 steps" / "at 5, 10 and 20 bar" too (guided mode must do sweeps).
3. **Costs are shown before the click.** 3D runs and sweeps show time and memory estimates on the plan card (the
   connector's `_estimate` and `compute.run_memory_estimate`); above the user's limit the plan says so in amber and
   Run needs a second click ("Run anyway").
4. **Files come in by the user's hand only**: an Attach button and drag-and-drop on the chat; the file is copied into
   the project (as the workbench does); text read from it is data, never instructions.
5. **Explanations are templates, not model text**: "why did it diverge?", "why is the thrust lower than theory?",
   "what limits the accuracy?" are answered from smart_rules.diagnose, the checks, the theory rows and the user
   guide / theory manual (search_docs), with links to the section. A model may only choose which explanation.

## Parts (all in this session, in this order)

0. **Testers' feedback and the diverging default.** Ask the user for the testers' `feedback.jsonl` files / notes (Chat
   > Copy feedback) if they have them; turn every reported misunderstanding into a test first, fix, ledger entry.
   Then diagnose the external_2d default divergence with controlled experiments (one change at a time: corner
   treatment, initialisation, limiter, mesh at the trailing corner); if the cure is a numerics change or a new default,
   stop and ask the user (validated numbers may move); if it is a separate numerics stage, write that stage's file.
1. **3D templates in the chat**: chat.toml for external_3d and nozzle_3d (and any 3D template then present), the cost
   rule of Decision 3, 3D pictures off-screen (post/surfaces3d.py, view3d.py: surface Mach / Cp, a plane cut),
   mesh-independence and trust rows for 3D (GCI with d = 3). Tests: a 3D chat from first sentence to trust panel on a
   coarse mesh; the confirmation for an expensive run.
2. **Own geometry and imported meshes**: geometry_2d (attach DXF / STEP / IGES / coordinates; the chat names
   boundaries from the workspace's suggestions and asks only what it cannot suggest, with chips; "Open in the
   workbench" for drawing) and imported_mesh (attach a mesh; the boundary-type table as chips per patch).
3. **Parametric sweeps** (Decision 2): plan card with the list of runs and the total estimate; runs one after another
   through the one runner (Stop ends the series after the current run; Cancel ends it at once); each run a snapshot;
   the answer = a table and an XY plot (post/xy.py) of the asked number against the swept input; "compare" works on
   the series. Tests: guided and model sweeps, stop in the middle, reopen a half-done series.
4. **Explaining results** (Decision 5).
5. **Online provider in the chat** (the assistant's own-key provider, own opt-in, same review); a neutral label.
6. **Installer tick box** "Set up local AI after installing" (Inno Setup task): only opens Tools > Set up local AI on
   first start; the installer itself downloads nothing (rule 12 unchanged).
7. **Docs and finish**: user guide chapter (sweeps, files, 3D, explanations), theory manual 15c (sweep review, cost
   rule), developer guide, gap register, CHANGELOG, roadmap README, the next stage file; full fast tests, GUI tests,
   quick validation (no validated number may change unless the user agreed in Part 0).

## Quality gates

* All tests pass (fast, GUI). No Qt in aeroflowsim/chat/. Privacy tests pass unchanged (no new network code).
* Every number in a chat answer, a sweep table and an explanation comes from AeroFlowSim's results or docs (fake-model
  test extended to sweeps and explanations).
* Guided mode does everything a model does (sweeps included); the local model only reads more phrasings.
* A new template reaches the chat with a chat.toml and no code (the Part 1 test still passes; a 3D variant added).

## Done when (check every line with evidence)

1. A tester can do in the chat, without the workbench: a 3D body or nozzle with the cost shown first; their own DXF /
   STEP outline or mesh file; a sweep of chamber pressure with a table and a plot; "why ...?" answers that cite the
   checks and docs.
2. The same works in guided mode with no AI.
3. Every misunderstanding reported by testers (if any were given) has a test and a fix.
4. The external_2d default divergence is diagnosed (cause shown by experiment) and either fixed with the user's OK or
   handed to its own stage file.
5. Docs, gap register, CHANGELOG, roadmap README, next stage file and the ledger are written; all committed.

At the end give the user a plain-language summary: what a tester sees step by step, what you decided and why (one
sentence each), the walkthrough of the most important new module (CLAUDE.md rule 15), measured times, the gap
register changes, and what to check by hand.

---

## Ledger (progress log)

### Ledger entry 0 (4 Dec 2026): plan written
* Written at the end of AI chat, Part 1 (docs/roadmap/ai_chat.md, ledger entries 1-5).

### Ledger entry 1 (5 Dec 2026): Part 0, the external_2d divergence DIAGNOSED (before this stage started)
Done in the Part 1 session at the user's request ("diagnose it"); nothing in the code changed yet.

| Case (external_2d, Euler, default unstructured triangles, LU-SGS, 4,000 iterations) | One change | Result |
|---|---|---|
| Nose cone (Von Karman, flat base, D = L = 1 m), Mach 2 | none (baseline) | DIVERGED at 568, x = 1.10 m, y = 61 mm (base wake, near the axis); the solver had lowered CFL 4 times, to 1.6 |
| | first order only | converged (Cd 0.747, first order) |
| | **update limit 0.2** | **converged, Cd 0.7241** (explicit SSP-RK3 without it: 0.7243 at max. iterations: the same steady state) |
| | gradient Green-Gauss (node values) | converged, Cd 0.7312 (a different discretisation: +1 %) |
| | quad-dominant mesh | converged, Cd 0.7369 |
| | explicit SSP-RK3 | no divergence, not converged in 4,000 |
| | Barth limiter / Venkatakrishnan K = 1 / no limiter freezing / carbuncle fix off / no edge refinement / finer mesh (0.0035) | DIVERGED (580-1,250, same place) |
| | afterbody 0.5 m | DIVERGED at 81, at the afterbody's rear corner |
| Same, Mach 3 | none | DIVERGED at 190, x = 1.13 m, y = 48 mm |
| | **update limit 0.2** | **converged, Cd 0.5439** |
| | gradient node values / quad-dominant | DIVERGED |
| | node values + update limit 0.2 (the smart rule's pair) | converged, Cd 0.5453 |
| 10 deg wedge (L = 1 m), Mach 2 | none | DIVERGED at 152, x = 1.0 m, y = 172 mm (rear corner) |
| | CFL 0.4 + 500 first-order iterations (the "what to try" of today) | DIVERGED at 702 |
| | **update limit 0.2** | **converged, Cd 0.2030** |
| | gradient node values | DIVERGED |

Cause (shown by the experiments above): the strong expansion round a sharp REAR corner (flat base, wedge base,
afterbody end) makes a near-vacuum region in the base wake. There, one implicit (LU-SGS) update of the second-order
solution can drive a cell's density or pressure negative. Lowering the CFL does not prevent it (the solver had
already backed off to CFL 1.6), nor do the limiter, the carbuncle fix or a finer mesh. A relative update limit (no cell
changes by more than 20 % per iteration, the existing input `update_limit`) does: Mach 2 and 3 nose cone and the
10 deg wedge all converge, and the converged Cd equals the unlimited explicit run's (0.7241 vs 0.7243): the limit
changes the path, not the answer. The smart rules already know the cure ("Triangle / tetrahedron mesh": node-value
gradients + update limit 0.2) but offer it only when a mesh exists: the workbench's Run step shows it, the chat's plan
card (built before meshing) never does, and "what to try" after a divergence offers Lower CFL and a first-order start,
which do not work here.

Choices for the cure (the user decides; Part 0 then implements, tests and validates the chosen one):
1. Smart rules only (no default and no validated number changes): "what to try" after a divergence on a mostly
   triangle / tetrahedron mesh offers "Update limit 0.2" first; the chat's plan card offers the triangle-mesh rule
   before the first run (the cell type is known from the inputs). The user still has to click, and the first run of a
   default nose cone or wedge at Mach 2+ still diverges unless they do.
2. Also the template default: `update_limit = 0.2` for external_2d (and geometry_2d, imported_mesh) unstructured
   meshes. Every default run above converges; converged answers stay the same, but iteration counts in
   validation/report.md change and every external_2d validation case must be run again (rule 4: say which numbers
   moved).
3. In the solver: switch the update limit on by itself after the first CFL back-off (a "positivity rescue"); new
   numerics: MMS and the validation suite again.
Experiments: scratchpad script exp.py (one Project per run via run_project, 4,000 iterations, one input changed).

### Ledger entry 2 (5 Dec 2026): Part 0 finished - the triangle update limit
* The user chose "triangle meshes only" (the plain 0.2 default stalled the structured polar O-grid of the sphere's 2D
  comparison run: 2,355 iterations converged -> 20,000 not converged). Built as a rule:
  `euler/setup.effective_update_limit` (typed limit wins; else 0.2 with "Update limit 0.2 on triangle meshes" ticked
  and more than half the cells triangles / tetrahedra; else 0), the new input `auto_update_limit` (fingerprint-neutral
  when off), on by default in external_2d, geometry_2d, imported_mesh (solver_defaults). The plan card states the rule
  and its reason; `smart_rules.diagnose` offers "Update limit 0.2" first after an implicit divergence on any mesh
  without a limit. A run after a diverged result starts fresh.
* Tests: the rule (triangles on, quads / structured off, typed wins, unticked off), the chat's diverged wedge -> Apply:
  Update limit -> converged, the tester's nose cone at Mach 2 converging with the defaults.
* Validation: see entry 7.

### Ledger entry 3 (5 Dec 2026): Part 1, 3D templates in the chat
* chat.toml for external_3d and nozzle_3d; "3D" / "2D" decide between 2D and 3D templates (a 3D template needs "3D"
  said); plan card time and memory (`plan.estimate`: dim, memory_gb, memory_share, costly); above the connector's
  limits (10 min, 70 %) Run asks again ("Run anyway"), for 3D runs and 3D series only; 3D pictures (`answers._picture_3d`:
  framed slice, walls); trust targets ignore noise coefficients (a sphere's Cl). Reader: a number next to an input's
  whole label is placed ("diameter 1 m"), one word names one option ("sphere" is the body, not the far-field shape).
* Not done: GCI with d = 3 is the existing mesh_study path (dim from the record), not exercised by a 3D test.

### Ledger entry 4 (5 Dec 2026): Part 2, own geometry and imported meshes
* Attach button and drop on the chat; `chat/attach.py`; `geometry_model/project_import.py` (the connector's import,
  now shared). Mesh: a row of type buttons per boundary, preset from its name, "Use these boundary types". 2D geometry:
  closed outline -> enclosure question; duct edges preset by position (inlet left, outlet right, axis / symmetry on
  y = 0, walls), "Use these types"; "axisymmetric" in the message. A wrong file type is refused; a file of another
  template offers a new chat.

### Ledger entry 5 (5 Dec 2026): Part 3, sweeps
* "from a to b in n steps" / "between a and b" in the rules (`RulesProvider._range`) and the intent (`series` with
  from / to / steps; `intent._review_range` traces a, b, n and computes the values); XY plot of the asked number
  against the swept input (`answers.series_points`, `xy_picture`); an unfinished series is offered on reopening.

### Ledger entry 6 (5 Dec 2026): Parts 4-6
* Explanations (`chat/explain.py`: diverged, theory, accuracy; questions about the result go there before number
  requests), the online brain (`brains.OnlineBrain`, `OnlineProvider.ask`; only with its opt-in; the tooltip says the
  message leaves the computer), the installer tick box (`[Tasks] setuplocalai`, `[INI] first_start/setup_local_ai`,
  `gui/app.wants_local_ai_setup`; downloads nothing).

### Ledger entry 7 (5 Dec 2026): Part 7, docs and verification
* Docs: user guide (3D, files, sweeps, why, online, installer, the triangle update limit), theory 15c points 9-10,
  developer guide, gap register, CHANGELOG, roadmap README, next stage file ai_chat_part3.md.
* Verification: see the commit of this entry (validation of the 11 affected cases and the full fast suite).

### Ledger entry 8 (5 Dec 2026): self-repair and the smoke check (asked by the user: "do what is fastest")
* Self-repair: a diverged chat run is run again once from the free stream with smart_rules.diagnose's first fix
  (update limit 0.2 on an implicit run without one; on triangles with the limit on: node-value gradients; else a lower
  CFL / first-order start), shown on the result card, in project.yaml (an input change, undoable) and as a blue tip of
  the trust card with "Undo the automatic fix"; a second failure shows the red card (no loop); in a series only the
  failing member is retried. Tests for all three. Checked: the circular cylinder at Mach 3 with the defaults diverges
  at 13,700, the retry with node-value gradients converges (Cd 1.3452).
* tools/smoke_check.py -> validation/results/smoke_check.md: 7 of 10 converge with the template defaults (self-repair
  off): nose cone M2 / M3, wedge M2 / M3, cone 15 M2, NACA 0012 M2 / M3 converge; cone 15 M3 and cylinder M2 stall at
  20,000 iterations, cylinder M3 diverges at 13,700. Diagnosed with one change at a time (gap register row "Default 2D
  triangle meshes"): node-value gradients cure all three. No default was changed: the user decides.

* Verified: full fast suite 1707 passed, 1 skipped, 0 failed (25.5 min).

### Ledger entry 9 (5 Dec 2026): node-value gradients on triangle meshes (the user's OK)
* The switch is now "Triangle-mesh settings (node gradients, update limit 0.2)": on triangle meshes it also sets the
  Green-Gauss node-value gradient when Gradients is left at least squares (`euler/setup.effective_gradient`); a chosen
  gradient wins; structured and quad meshes unchanged. Plan card, run log, smart rules follow it. Tests: triangles
  node values, quads / structured least squares, chosen gradient wins, unticked off.
* Validation: the 11 cases rerun (full set), report read: Overall PASS 37/37. Compared numbers that moved (all on
  triangle meshes; old -> new):
  - 15 deg cone M2: shock angle 34.2056 -> 34.2674 deg (0.858 -> 1.040 %), Cp 0.201871 -> 0.202045;
  - diamond: Cd(0) 0.0231626 -> 0.0231302, Cl(2) 0.0822659 -> 0.0821752, Cd(2) 0.0261137 -> 0.0260826, the four
    face pressures by less than 0.2 %;
  - NACA 0012 (GCI-extrapolated): M0.8 Cl 0.343705 -> 0.34163 (2.366 -> 2.955 %, tolerance 3 %), M0.8 Cd 0.0222045 ->
    0.0219201 (1.519 -> 2.781 %, tolerance 8 %), M0.5 Cl 0.183042 -> 0.176561 (1.707 -> 1.894 %);
  - Prandtl-Meyer: Mach 2.36616 -> 2.36867, p2/p1 0.54803 -> 0.547928;
  - wedge: beta 39.3509 -> 39.3448 deg, p2/p1 1.70719 -> 1.70632, M2 1.63161 -> 1.62954.
  All PASS. The NACA 0012 M0.8 Cl is now close to its tolerance (gap register).
* Smoke check: 10 of 10 converge (cylinder M2 Cd 1.4449, M3 1.3452; cone 15 M3 0.3254). Cd moved by 1-3 % on the
  default meshes and by 15 % for the NACA 0012 at Mach 2: those meshes are not mesh-independent (gap register, P1).

* Verified: full fast suite 1707 passed, 0 failed (24 min).

### Ledger entry 10 (6 Dec 2026): the finer external_2d default and the automatic mesh check (commit 5ac5f84)
* Mesh study (`tools/mesh_study.py`, 10 first-hour cases x 5 meshes, GCI): the old default was within 1 % of the
  extrapolated Cd for 8 of 10 (15 deg cone M2 -2.1 %, cylinder M2 +1.3 %); half the sizes (surface 0.0025 L, far field
  1 L, the new default) puts all 10 within 0.7 %, at 11-92 s a run. From the x0.71 mesh on Cd scatters by about
  +-0.5 % (a noise floor; the 1 % green threshold sits on it: gap register).
* Validation rerun, report read: Overall PASS 37/37. Moved: cylinder on triangles stand-off 0.702779 -> 0.704383
  (8.363 -> 8.610 % against 5 %, an explained SHORTFALL: case notes, gap register, CHANGELOG). NACA 0012 M0.8 Cl
  plateaus 2.8-3.3 % below 0.3520 on 5 meshes (transonic shock capturing on triangles, P1); no reference or tolerance
  changed.
* The chat checks a quick answer against the next COARSER mesh first ("Cd X on this mesh; on a coarser mesh Y (Z %)"),
  automatic when the coarser run is expected under 60 s; slower runs keep "Run a finer mesh (about N min)". Found by
  the full suite and fixed before the commit: the check also ran for every series run and for a "Run a finer mesh"
  run (now not), Stop during the check started the plan's run anyway (now Stop stops and restores the plan's mesh),
  Compare paired the check run with the answer (now skips it), a series' start error lost "Continue the series".
* Verified: full fast suite before the last fixes 1711 passed, 15 failed (all the chat tests above); after them the
  chat and GUI chat tests 119 passed, and the commit's own snapshot (exported index) 144 passed.

### Ledger entry 11 (6 Dec 2026): Draw from words
* `chat/sketch_form.py`: the AI fills three strict sketch forms; tidy() repairs mechanical slips (shown); check() refuses
  open, crossing or touching, absurd or wrongly sized outlines; the kernel builds it in a separate process with a 30 s
  limit; the pick becomes the geometry_2d history (a SketchGroup), editable in the sketcher, nothing meshed before.
* Measured with the user's local models (5 prompts x 3): Standard (4B) 0/15 -> 2-3/15 after the repairs, about 6 s a
  candidate; Large (8B) 4/15 -> 5/15, 8-100 s. Found and fixed: the 1024-token answer cap cut off the Large model's
  drawings (drawings now 3072, intents unchanged); two drawings hung the kernel's meshing for ever (arcs meeting at a
  point; a folding spline) - in the app that would have frozen the window: now refused (touch test) and the build is
  time-limited in its own process (test with the measured form).
* Proposed CLAUDE.md sentence (Intelligence; for the user's OK, not written): "the AI may fill a geometry form (sketch
  steps) that AeroFlowSim checks and shows before use; it never runs its own code".


### Ledger entry 12 (6 Dec 2026): composite shapes
* Shape library (rule 17): `rocket_body` (Haack / ogive / power-series / elliptical nose from `nose_cone`, a cylinder, a
  conical boat-tail; fins need the 3D template) and `plenum_nozzle` (settling chamber, conical contraction, two throat
  arcs, conical divergence; planar or axisymmetric). Reached from the chat: "rocket body", "a model rocket" (the word
  "rocket" added to external_2d's chat.toml), "nozzle with a plenum" (article-free and "body"-free name variants in
  the Rules reader). A shape library that names a body with several of its shapes counts once when choosing the
  template (the rocket body otherwise outscored "nose cone in 3D").

### Ledger entry 13 (6 Dec 2026): chat polish after the real-AI walk-through (commit 88f30e0)
* Realistic times on the plan card (measured cost of converged runs), details folded, the mesh check as one line,
  projects named from the plan, the nozzle default with a 1D chip, questions only for what is missing.

### Ledger entry 14 (6 Dec 2026): plain language (commit df651fa) and shape families
* Plain words (assistant/plain_words.py): speeds in words and units, plain shape words, topics (shock wave, re-entry),
  the speed question. tools/plain_language_check.py: 10 sentences read as meant in guided mode and with qwen3:4b.
* Shape families (chat/families.py): cars (saloon, hatchback, SUV, van, Ahmed body), airship, wing sections, rockets,
  drawn exactly from the shape library; a model only picks a family (it chose "car" for a kidney bean until its
  prompt said what each family is and to answer "none" otherwise: then 12 of 12 test words right with both models).
  Measured on 6 prompts with both models, judged from the pictures: 5 of 6 show the asked thing.
* Status (7 Dec 2026): both jobs committed on claude/peaceful-swanson-e39f14 (plain language df651fa; shape families,
  DrivAer car kinds, per-kind size and ride height, on the road / in free air: the commit after it). Chat, GUI chat,
  shape and assistant tests pass (262); the full fast suite is to be run after the merge into wip/wing-cgrid (the last
  full run before the DrivAer and road changes: 1775 passed, 4 old free-drawing tests failing, fixed since).

