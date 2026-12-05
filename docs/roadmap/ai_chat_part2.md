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
