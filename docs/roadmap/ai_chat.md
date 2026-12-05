AI chat, Part 1 (preview for industry testers): type what you want, AeroFlowSim sets up, runs and answers in a chat. Model: Opus.
Paste everything below into ONE new Claude Code session. Never run two sessions on the same files at the same time.
This file is the plan; the ledger (progress log) goes at the bottom.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder C:\Projects\CFD software, GPL-3.0-or-later). The user is a beginner
programmer who knows aerospace engineering and CFD theory: explain in plain words; CFD needs no simplification. The
user calls this "the most important stage": it goes to people in industry for feedback, who will rely on the chat
and will not read the 55-page manual. It must be the most user-friendly CFD interface there is, good enough to use
every day, for students, industry engineers and professors alike.

1. Start: `git status`, `git log -5`. If there are uncommitted changes you did not make, STOP and tell the user. Read
   CLAUDE.md, docs/gap_register.md, docs/roadmap/ai_assistant.md, docs/roadmap/ai_connector.md, docs/developer_guide.md,
   docs/theory_manual.md section 15 and 15b, and skim aeroflowsim/assistant/ (all), aeroflowsim/api.py,
   aeroflowsim/connector/, aeroflowsim/project.py, aeroflowsim/tasks.py, aeroflowsim/gui/main_window.py,
   gui/jobs.py, gui/assistant_panel.py, gui/steps/, gui/results_logic.py, aeroflowsim/post/, aeroflowsim/checks.py,
   aeroflowsim/smart_rules.py, aeroflowsim/gci.py, cases/quasi1d_nozzle, cases/nozzle_axi, cases/external_2d.
   Write a short plan in plain words, then start.
2. Do not stop to ask, except: deleting files you did not create, a new dependency, anything outward-facing (push,
   release), changing CLAUDE.md rule 12 beyond what is decided below, showing an AI company's or model family's name
   where users see it (see Decisions), or any change to a validated number.
3. Ledger = your memory: after every part, commit, then add a ledger entry (done, how verified, next, anomalies).
   If the conversation is compacted, re-read the ledger and carry on.
4. Walk through the user's next actions for every feature (rule 19): new chat, follow-up change ("now at 30 bar"),
   stop and continue a run, cancel, close and reopen the program, reopen an old chat, delete a chat / project, switch
   to the workbench and back, change an input in the workbench while the chat is open, no AI installed, AI server
   not running, a model that answers badly, a long run, a diverged run, out-of-date results. Write them as tests.
5. Long runs (> 30 min) start outside the Claude process with checkpoints (memory: long runs detached). The full fast
   test suite takes about 22 minutes: run it in the background.

## Goal

A ChatGPT-like window inside AeroFlowSim. The user types "Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, what thrust?",
sees a short run plan, presses Run, watches progress, and gets the answer in the chat: the numbers, pictures (Mach
contours, wall pressure, residuals), and a "Can you trust it?" panel, all without opening the workbench. Every answer
offers "Open in workbench". Each simulation is one chat; a left sidebar lists chats/projects to open, start and
delete. A top-menu entry opens the chat. It works with no AI at all (guided mode) and with a free local AI.

## Context (what exists and what was measured)

* Built: the assistant (aeroflowsim/assistant/): providers Rules (no AI), Local model (Ollama on localhost),
  Online (own key, own opt-in); every proposal is reviewed against schema.toml (review.py) before the user sees it.
  The AI connector (aeroflowsim/api.py, 25 tools, used by MCP apps): create_project, set_inputs, mesh, check, run,
  job_status, stop_job, continue_run, get_results (with the software's verdict), get_plot, compare_runs, export,
  make_report, search_docs, validation report. Projects (`<name>.afsproj`, project.py) with fingerprints and
  out-of-date status; the helper-process Worker (tasks.py, gui/jobs.py) with Stop and Cancel.
* Review rules for a model (all tested in tests/test_assistant.py): numbers must be in the user's text; gases,
  drop-down options and on/off inputs must be named in the text; no gas properties; a number written with a unit never
  goes into an input without one; radius is not diameter, total is not static.
* Local model settings that matter (aeroflowsim/assistant/local.py, measured 2-4 Dec 2026, Ollama 0.40.19):
  short field list (only shown inputs + those of a named option), `num_ctx` sized to the prompt (4 096-32 768),
  `format` = JSON schema of the answer (structured outputs; fixed 4B's wrong layouts), `num_predict` = 1 024
  (stops loops), `think: false` (without it the hidden reasoning hit the cap: qwen3:4b discarded 5 of 5).
* Measured on 5 typical requests, through the real provider (details: theory manual section 15):
  qwen3:4b (2.5 GB, ~3.5 GB memory): 5 of 5 on every set-up; 4-9 s on a graphics card, 14-73 s processor only.
  qwen3:8b (5.2 GB, ~6 GB): 5 of 5 processor only and 4 GB card, 4 of 5 on 6 GB (one value not proposed);
  9-28 s with a card, 24-122 s processor only. qwen3:1.7b: 0 of 5 (not usable). Nemotron 3.5 Bolt E4B (7.9 GB):
  5 of 5 after the fixes, 3-12 s on an 8 GB card, but 8.2 GB of RAM processor only and ~3 GB of any card: not
  suggested. The first request after loading is slower; follow-ups reuse the prompt prefix (65 s -> 25 s on CPU).
* Small local models are reliable at ONE thing: turning a sentence into a strict JSON form. They are not reliable
  as agents (choosing tools, multi-step plans). The design below follows that.

## Decisions (made: follow them)

1. **The brain only fills forms; AeroFlowSim does the work.** Each user message is turned into one strict JSON
   *intent* (forced with the JSON schema, as in local.py), reviewed like proposals:
   `{"intent": "new_case" | "change_inputs" | "run" | "ask_result" | "explain" | "other",
     "template": <one of the listed templates or null>, "proposals": [...as today...],
     "result_request": {"kind": <one of a fixed catalogue>, "field": <from the result's field list or null>}}`.
   The template must be named or clearly described in the text (rules provider: keyword table per template, from
   schema.toml `name`/`description`; a model's choice is checked the same way choices are). Everything after the
   intent (create project, set inputs, mesh, check, run, results, pictures, report) is ordinary AeroFlowSim code. The
   brain never writes the answer's numbers: the answer text is a template filled from get_results / checks.
2. **Guided mode is first-class, not a fallback.** With no AI (or "Rules (no AI)"), the same chat works: the rules
   provider reads the sentence, and anything missing is asked with *chips* (buttons: "Nitrogen", "Air") and small
   inline forms generated from schema.toml (same panel_model.py logic, zero code per template). Testers on weak
   laptops get the same product.
3. **Run plan with approval.** Before anything runs, the chat shows a card: template, the inputs set (with units and
   where each came from: "from your text" / "default" / "suggested by a smart rule, because ..."), mesh preset,
   estimated time and memory (existing estimates), and buttons Run / Edit / Open in workbench. Nothing runs without
   the click. Defaults the user did not set are listed openly, never hidden.
4. **Results on demand inside the chat.** A fixed catalogue of result requests, each mapped to existing code
   (api.get_results, api.get_plot, post/): key numbers (thrust, Isp, Cf, mass flow, Cd, Cl, Cm, shock position...),
   contour of a field (Mach, pressure, temperature, density), wall / surface distribution (Cp vs x), residual history,
   line probe along the axis, comparison of two chats' runs (compare_runs), export CSV/VTU, HTML/PDF report. The
   user asks in words ("show me the Mach number", "plot the wall pressure") or clicks chips under every answer.
   Pictures are rendered off-screen (post/pictures.py), shown inline, with Save and Open in workbench.
5. **"Can you trust it?" panel** under every result: convergence verdict (the software's own), residual drop,
   mass balance, the validity checks with their "What to try", comparison with theory where the software has it
   (quasi-1D / isentropic), mesh-independence status (one mesh = "not checked"; offer "Check with a finer mesh" which
   runs a second mesh and shows the change, GCI when three meshes exist), and the validation status of that template
   (validation/report.md: PASS / SHORTFALL with the case name). Plain words, green / amber / red. Never more
   confident than the checks.
6. **One chat = one project.** A new chat creates a project in the workspace (Documents/AeroFlowSim Projects); the
   conversation is saved inside it (`<project>/chat.jsonl`: user text, intents, cards, result references; no
   pictures, they are re-made from results), so a zipped project carries its chat. Follow-up changes ("now at 30 bar")
   change that project's inputs (out-of-date status applies; old results are labelled out of date in the chat, never
   shown as current). "Run it again with ..." keeps the old run for comparison (results history, or a duplicated
   project: choose what the best tools do and say why).
7. **Sidebar** (left): chats/projects newest first, with status icons (same colours as the workflow strip: green up
   to date, amber needs update, grey not run, red error, spinner running), search, "New chat", right-click Rename /
   Duplicate / Open in workbench / Delete. Delete moves the project folder to the operating system's recycle bin
   (Qt `QFile.moveToTrash`, no new dependency) after a confirmation that names it; never a permanent delete.
8. **Where it lives in the window.** A top-menu entry (a new menu "Chat" or "View > Chat": choose, say why) and a
   Chat / Workbench switch at the top of the window; the same project is open in both, so a change in one shows in
   the other (one Project object, one job runner: runs started from the chat go through gui/jobs.py exactly as the
   Run step does, with progress, Stop and Cancel in the chat card AND the workflow strip). The chat window has its own
   identity (CLAUDE.md: no ANSYS clone, our own icons from gui/icons.py), light and dark themes, display units from
   View > Units.
9. **Choosing the brain (hardware detection).** A settings page detects total RAM (ctypes GlobalMemoryStatusEx on
   Windows; os.sysconf elsewhere) and an NVIDIA card's memory (`nvidia-smi` if present; otherwise "no separate card")
   and suggests: card >= 4 GB -> the 8B model (or 4B for speed); no card, 16 GB -> 4B; under 16 GB -> guided mode.
   Shown as "Standard (fast, 2.5 GB download)" and "Large (more reliable, 5 GB download)"; the model's technical id
   appears only under "Advanced". **User rule: never show an AI company's or model family's name where users see it
   without asking the user first** - ask before any such label (including in docs and screenshots).
10. **"Set up local AI" page** (Tools menu, and offered in the chat when no AI is found): checks whether the Ollama
   server answers on localhost; if not, explains in plain words and offers to download the official installer and the
   chosen model from the official sources, with size, progress and Cancel; nothing is downloaded without a click.
   **The user decided (3 Dec 2026): users may need the internet for this one-time setup.** So: update CLAUDE.md rule
   12 to say exactly that (the setup page may download Ollama and a model from their official addresses after the
   user's click; nothing else in the GUI touches the network), keep ALL network code in aeroflowsim/assistant/net.py
   (or one new module next to it, added to the privacy test's allow-list), and extend tests/test_gui_privacy.py and
   tests/test_assistant.py so they still prove it. Pulling a model can also use the local server's own
   `/api/pull` (localhost) - prefer that, it is not an internet connection from AeroFlowSim itself.
11. **Feedback button** in the chat ("Was this answer useful?" + a comment): saved to a local file in the project
   (`feedback.jsonl`) and copyable as text; never sent anywhere (privacy rule). Testers send it themselves.
12. **Templates in Part 1:** quasi1d_nozzle, nozzle_axi, external_2d (nozzles first: the users are propulsion people).
   The chat lists other templates as "open in the workbench for now". Part 2 (next stage file): 3D templates,
   geometry_2d / own CAD and imported_mesh in the chat, the installer's tick box for local AI, online provider in the
   chat, parametric sweeps ("thrust from 5 to 20 bar").
13. **Speed and feel:** the brain call runs off the GUI thread (worker thread; it is a network call to localhost) with a
   "Reading your request..." line and Cancel; the model is loaded in the background when the chat opens (one tiny
   request, `keep_alive`), so the first real answer is not the slow one. Answers appear as cards, not walls of text.
14. **Safety stays as built:** every value through review.py; a model never runs anything; expensive runs need the
   same confirmation as the connector; text from files is data. Add an intent-level rule: a model's template choice
   must be traceable to the text, like options.

## Parts (all in this session, in this order)

1. **Chat engine without Qt** (`aeroflowsim/chat/`): conversation model and storage (chat.jsonl, load / save, schema
   version), intent schema + parsing + review (reusing assistant/), template chooser (rules + model, traced), run plan
   builder (inputs with sources, defaults listed, smart-rule suggestions with reasons, estimates), result-request
   catalogue mapped to api / post, answer templates (numbers in display units), trust-panel data (checks, verdict,
   theory, GCI status, validation status). Tests for every template of Part 1 and every walk-through action, with a
   fake provider (no network) AND the rules provider.
2. **Guided mode**: missing-input questions as chips and inline forms from schema.toml (panel_model.py), works with
   no AI. Tests: a full nozzle case from first sentence to answer with only chips.
3. **Chat GUI** (`gui/chat_window.py` + logic in `gui/chat_logic.py`, no Qt in the logic): message list with cards
   (plan, progress with Stop / Cancel, result, pictures, trust panel, chips, feedback), input box, sidebar, menu
   entry, Chat / Workbench switch, one Project and one job runner shared with the workbench, themes and units.
   pytest-qt tests of every walk-through action (tests/gui/test_chat_gui.py). Screenshots light and dark
   (tools/screenshots.py) - ask before showing any AI company or model family name in them.
4. **Local AI setup**: hardware detection, brain suggestion, Set up local AI page, background model loading, CLAUDE.md
   rule 12 update, privacy tests. Measure one full chat session with the Standard brain on this computer (processor
   only and with the card) and report the times.
5. **Docs and finish**: user guide chapter "The AI chat" (first page a tester reads: three example conversations,
   what it can and cannot do, privacy table, how to set up the local AI, what to do when it misunderstands),
   theory manual section on the intent and trust panel, developer guide (how a new template appears in the chat
   without code), gap register, CHANGELOG, docs/roadmap/README.md, and the Part 2 stage file. Full fast tests,
   GUI tests, quick validation (no validated number may change).

## Quality gates

* All tests pass (fast, GUI). No Qt in aeroflowsim/chat/. Privacy tests updated and passing. The chat works with no
  AI installed. No validated number changes. A new template or input reaches the chat without code changes (tested
  with a temporary extra template, as the connector test does).
* Every number in a chat answer comes from AeroFlowSim's results, never from the model (tested: a fake model that
  writes numbers in its text cannot change the answer).

## Done when (check every line with evidence)

1. A tester with no manual can: start a chat, type a nozzle or airfoil request, approve the plan, watch the run,
   get the numbers, three kinds of pictures and the trust panel, ask a follow-up and compare, all without the
   workbench; and switch to the workbench and back on the same project.
2. The same works in guided mode with no AI.
3. The sidebar opens, renames, duplicates and deletes (to the recycle bin) chats; chats survive closing the program.
4. Set up local AI detects the hardware, suggests a brain, and gets a working local AI with clicks only; rule 12 and
   the privacy tests say exactly what may use the network.
5. Docs, gap register, CHANGELOG, roadmap README, Part 2 stage file and the ledger are written; all committed.

At the end give the user a plain-language summary: what a tester sees step by step, what you decided and why (one
sentence each), the walkthrough of the most important new module (CLAUDE.md rule 15), measured times, the gap
register changes, and what to check by hand before sending it to testers.

---

## Ledger (progress log)

### Ledger entry 0 (4 Dec 2026): plan written
* Written at the end of the session that tested local models on 16 GB laptops and fixed the local provider
  (commits f3edcc7, 9e50c41; gap register rows of 3-4 Dec 2026).
* Open when written: the fix for the intermittent GUI test crash (access violation in `theme.apply_theme`, a
  closed 3D view keeping pyvistaqt's GL surface handle) is on branch `refs/heads/claude/festive-chebyshev-065727`,
  not yet merged into `wip/wing-cgrid`. Without it a full GUI test run can crash; do not merge it yourself - ask the
  user, or treat such a crash as known.

### Ledger entry 1 (4 Dec 2026): Part 1, the chat engine (aeroflowsim/chat/)
* Done: `chat/` (no Qt): store.py (chat.jsonl, format 1, bad lines skipped, newer format refused; feedback.jsonl),
  catalogue.py (templates in the chat = those with a `chat.toml`, template chooser, key inputs, result kinds),
  intent.py (the one JSON form, strict parse, review against schema + catalogue + the user's text), brains.py
  (Guided = rules, Local AI = local.py's server with the forced intent layout, FixedBrain for tests), plan.py (run
  plan card: inputs with their source, defaults listed, other inputs counted, blocking problems incl. geometry,
  smart-rule suggestions, time estimate), answers.py (run records, numbers in display units, pictures as PNG,
  compare, CSV/VTU/report), trust.py ("Can you trust it?": verdict, checks, what to try, theory, mesh independence
  up to the GCI, validation report rows), session.py (the conversation; Host interface; HeadlessHost for tests and
  scripts). Chat metadata lives in `cases/<t>/chat.toml`, NOT in schema.toml, because schema.toml is part of the
  template fingerprint (an edit there would mark every project of the template out of date).
* Refactors (behaviour unchanged, their tests pass): `checks.run_verdict` (used by api.get_results and the chat),
  `api.search_docs` as a module function, `LocalModelProvider.ask` + `warm_up` (propose() now calls ask()).
* Verified: tests/test_chat.py 43 passed (every walk-through action of the engine: new chat, follow-up change,
  compare, stop and continue, close and reopen, workbench change, no AI / server refused, bad model answer, fake
  model writing numbers, long run, diverged run, out-of-date and earlier results, finer mesh to GCI, a temporary
  extra template with a new input); with test_assistant, test_api, test_checks: 184 passed.
* Anomaly found (pre-existing, not this stage): the external_2d template's default 10 deg Wedge at Mach 2 DIVERGES
  (iteration 152, trailing corner), also with the smart rules' "Lower CFL" (0.4) and "First-order start" (500). The
  default diamond airfoil converges. Used as the test of a real diverged run; goes to the gap register.
* Fixed while testing: the word "mesh" in "check with a finer mesh" chose the imported_mesh template; a result
  request now never switches template.
* Next: Part 2 test (chips only), then Part 3 GUI.

### Ledger entry 2 (4 Dec 2026): Part 2, guided mode
* Done (built with Part 1): with no AI the RulesBrain reads the message; missing key inputs are asked as one
  question card with chips (template choice, options) and an inline form generated from schema.toml through
  panel_model (`widget_spec`, `text_to_value`, display units); "Use these values" accepts the defaults, which the
  plan then lists as "default".
* Verified: `test_a_nozzle_from_first_sentence_to_answer_with_only_buttons` (first sentence, then only buttons:
  template chip, Use these values, Run; numbers, trust panel, chat.jsonl), plus the guided runs of every other
  walk-through test (they all use the RulesBrain unless they test a model).
* Next: Part 3, the chat GUI.

### Ledger entry 3 (4 Dec 2026): Part 3, the chat GUI
* Done: `gui/chat_logic.py` (no Qt: one view function per card kind, sidebar rows / search / rename / duplicate
  targets, delete question) and `gui/chat_window.py` (ChatPage: sidebar + conversation; Card drawn from a CardView;
  GuiHost = the main window as the chat's Host: ONE Project, ONE job runner, the undo stack; the brain read in a
  thread with a local event loop and Cancel; warm-up thread when a local AI is chosen). Main window: a Chat /
  Workbench switch (toolbar "Chat", Chat menu: Chat, New chat, Copy feedback; Ctrl+Shift+C / Ctrl+Shift+N), the
  docks hidden in the chat and restored after, the mode remembered between sessions, the chat follows File > Open /
  Close, theme and units redraw the cards. Welcome page: "Start a chat". `tasks.Worker.terminate()` and
  `JobRunner.terminate()` = the chat's Cancel (Stop stays the clean stop between iterations). Own icon "chat".
  tools/chat_screenshots.py (docs/screenshots/chat/, git-ignored like all screenshots).
* Design decisions: the chat lives INSIDE the main window (not a second window), so the same project, runner and
  undo stack are used without any synchronisation code; the inputs the chat sets are saved at once (no "unsaved
  changes" question in a chat); the chat's Run stops the workbench's automatic re-mesh timer and meshes itself.
* Found by looking at screenshots and fixed: word-wrapped text and tables were cut off inside the scroll area (cards
  now get a fixed width and the height their text needs at that width); option buttons wrapped one per line; numbers
  like 2.165e+04 (now 21650); raw names (mdot_inlet, d_throat) now have labels; the theory row in display units.
* Verified: tests/gui/test_chat_gui.py 8 passed (switch, welcome, the whole nozzle conversation incl. three
  pictures, follow-up, out-of-date label, compare, workbench and back, workbench change, feedback, theme; close and
  reopen the program; stop / continue / cancel of a 2D run; sidebar open / search / rename / duplicate / delete;
  a slow local AI read in the background and Cancel -> guided; the workbench start imports neither the chat nor the
  assistant). With test_main_window, test_assistant_gui, test_jobs_qt, privacy, assistant, tasks: 107 passed.
  tests/test_chat.py 45 passed.
* No AI company or model name appears in the GUI or the screenshots ("Guided (no AI)" / "Local AI").
* Next: Part 4, local AI setup.

### Ledger entry 4 (4 Dec 2026): Part 4, local AI setup
* Done: `chat/hardware.py` (memory from the operating system, a card's memory from nvidia-smi if present, no network,
  no new package; suggestion: card >= 4 GB -> Large, else >= 16 GB memory -> Standard, else guided).
  `gui/local_ai_dialog.py` = Tools > Set up local AI (also in the Chat menu and on the chat's first card in guided
  mode): this computer, the suggestion, Guided / Standard / Large, the local AI server's state (Download the installer,
  Run the installer, Check again), Get the model with progress and Cancel, Use this brain; model id and port only under
  Advanced. `assistant/local_setup.py`: the server's model list and /api/pull (localhost only), the official
  installer over HTTPS. `assistant/net.py`: get_json, post_lines (streamed lines, Cancel), download (HTTPS only, also
  after redirects, size limit, .part file). CLAUDE.md rule 12 updated as decided on 3 Dec 2026 (local_setup.py is the
  only other module allowed to use net.py; tested). The chat's "local AI not reachable" note has a "Set up local AI"
  button.
* Measured (this laptop: 32 GB, 24 cores, 8 GB graphics card; Standard brain; one session = first message, Use these
  values, Run, then "now at 30 bar" + Run, "show me the Mach number", "can I trust it?", "compare the two runs"):
  card: warm-up 4.7 s, first message 6.8 s, follow-ups 2.8-3.4 s, whole session 57 s; processor only: first message
  27-38 s, follow-ups 5-16 s, whole session 72-84 s. Note for measuring: the server keeps a model loaded with the
  options it was loaded with, so a "card" run right after a processor run stays on the processor (`ollama stop` first).
* Found by the measurement and fixed (each with a test replaying the model's exact answer):
  1. the model converted "10 bar" itself to 10000000 Pa (100 bar) and the review ACCEPTED it ("10" read as 10 MPa).
     Now a number written with a unit counts only in that unit (`review._readings`; shared with the assistant), and a
     refused model value is read again by the guided rules from the same text (`ChatSession._rescue`). Result: 10 bar.
  2. it answered "other" to "now at 30 bar", and "explain" to "can I trust it?" / "compare the two runs" (the chat
     showed documentation). When the model says other / explain with no values, the guided rules' reading is used
     if it finds a value, a result or a run; a real question stays a question.
  3. it wrote the gas with unit "N2" ("this input has no unit"): a unit equal to the value is now ignored.
  After the fixes the card session understood all five messages and ended with p0 = 30 bar, two runs.
* Verified: tests/test_chat.py, test_assistant.py, test_gui_privacy.py, tests/gui/test_chat_gui.py: 125 passed
  (incl. Set up local AI with clicks only against a fake server, HTTPS-only downloads, the allow-list of net.py).
* Naming: the GUI says "local AI server", "Standard" and "Large"; the technical ids (qwen3:4b / qwen3:8b) only under
  Advanced. The installer address names the server's vendor in code only. Whether docs and GUI may name the server
  and model family is asked in the final report (plan rule: ask first).
* Next: Part 5, docs and finish.

### Ledger entry 5 (5 Dec 2026): Part 5, docs and finish
* Done (commit eb860eb): user guide chapter "The AI chat (start here)" (examples, what it can and cannot do, trust
  panel, sidebar, privacy, Set up local AI with the measured times, when it misunderstands); theory manual 15c;
  developer guide "The AI chat"; gap register (section 8, rows of 4 Dec 2026); CHANGELOG; roadmap README; next stage
  file docs/roadmap/ai_chat_part2.md; CLAUDE.md layout.
* Verified: full fast suite 1659 passed, 1 failed: tests/gui/test_gas_qt.py looked for the Tools menu by its position,
  which the new Chat menu moved; now found by name (passes). Quick validation: the first run stopped with exit code 4
  during turbulent_flat_plate (no traceback, no report: the computer probably slept); the remaining 8 cases were run
  again: report rebuilt, Overall FAIL, 35 of 37 pass. The two FAILs are not from the chat (no solver code changed in
  this stage): the 10 deg cone in 3D (FAIL already on 7 Nov) and ONERA M6 (a case of the wing work merged into
  wip/wing-cgrid). The committed report_quick.md (7 Nov) is older than the solver work of the branches merged since,
  so it was NOT replaced from this branch (a copy of the new one was kept outside the repository).
* The starting session merged this branch into wip/wing-cgrid (f39c8a1, with the GUI crash fix d8e1fde); this branch
  was fast-forwarded to it.
* Next: the testers' first chat (entry 6).

### Ledger entry 6 (5 Dec 2026): fixes from the first tester's chat
* Evidence: project "Draw a 2D nose cone of dia 1m and length" (chat.jsonl, project.yaml), message "Draw a 2D nose
  cone of dia = 1m and length =1 and analyze them at mach 1 and mach 3".
* Bug 1, plan card != run. Cause found from the chat log: the first card (Euler) had the smart rule's flow-model
  suggestion with a button "Apply"; the user pressed it (6 s later, probably taking it for the card's own button);
  the second card listed "Flow model" only in "other settings changed", still under the title "2D Euler", and the mesh
  had no wall layers (y+ 229 and 193). The run matched the SECOND card, but the card did not show it. Fixed: the flow
  model is always a row; every input that differs from the default is a row with its source; the suggestion's button
  names the change ("Use Spalart-Allmaras") and says what comes with it; a viscous model applies
  `smart_rules.wall_layers` (inflation on, first cell for y+ about 1, layers to cover the boundary layer) as rows;
  `Run` compares the project with the last card's values and shows a new card on any difference. Tests:
  test_what_runs_is_exactly_the_plan_card (headless), GUI test of the tester's chat.
* Bug 2, Mach 3 dropped. Cause: the rules placed one number per input and dropped the second silently (no unit, so
  no note). Fixed: series (rules: the same input named again, or a list joined by commas / and / or with the list's
  unit; intent: optional reviewed `series`; session: one card "2 runs: ...", runs one after another, Stop ends it,
  Continue the series, a table and a picture per run; the smart rules for every value). Not possible: two inputs at
  once (said so).
* Bug 3, "2 meshes, but no number to compare". Cause: mesh_study took the first key number, Cl, which is exactly 0 for
  the axisymmetric body; its relative change is undefined. Fixed: the first non-zero key number (Cd: +0.58 %, green).
* Bug 4, length from the default. Cause: "length =1" has no unit (only dimensionless inputs were tried) and only the
  generic word "length" next to it (score 0.3 < 0.8). Fixed: the unit of a placed number of the same quantity in the
  message (m from "1m"), label words said once count at half weight for every number, and a value typed equal to the
  default still shows "from your text".
* Requirement 5/6, pictures and post-processing: pictures frame the body (post_commands.zoom_box), mirrored for
  axisymmetric results; words change the Results workspace's own Scene (post_commands.parse / apply); off-screen
  pictures draw it (field_picture: box, bands, edges, streamlines, log); exports CSV / VTU / Tecplot / PNG (the
  chat's CSV and VTU had NO fields before: `()` was passed as the field list); the chat page has a Results panel = a
  second ResultsPage (the workbench's own workspace, not a copy; reparenting the workbench's page was rejected
  because VTK views do not survive a change of window reliably).
* Trust panel: headline names what can be used ("Cd can be used (pressure drag is 99.97 % of it); the friction drag
  is not reliable because y+ is 193"); every amber row has a fix button (wall_layers, finer mesh, continue, a smart
  rule, explain); y+ rows only for viscous runs; Validation = one line + Details (a `validation` card).
* Found and NOT fixed (numerics; needs the user's OK): the nose cone (Von Karman, flat base, D = L = 1 m, default
  mesh, Euler) diverges at Mach 2 (iteration 361-568) and Mach 3 (about 190; 500 with Strong-shock start), about 100
  iterations after the switch to second order, also with Supersonic start / Strong-shock start / Lower CFL; Mach 1
  and 1.5 converge. Same family as the default wedge (gap register P1). The tester's Mach 3 run would have diverged.
  Handed to docs/roadmap/ai_chat_part2.md, Part 0.
* Verified: every new test fails on the old code f39c8a1 (12 of 12, run in a temporary worktree) and passes now;
  tests/test_chat.py 67 passed; GUI test of the tester's chat passed; full fast suite: see entry 7.
  Screenshots (light and dark): docs/screenshots/chat/chat_series_*, chat_framed_contour_*, chat_results_panel_*,
  chat_trust_panel_* (a converging series, Mach 1.2 and 1.5, because of the divergence above).
* Next: AI chat, Part 2 (docs/roadmap/ai_chat_part2.md).

### Ledger entry 7 (5 Dec 2026): the trust card redesigned, intuitive next steps
* Asked by the user (via the starting session): one answer first, a colour rule, ticks next to the key numbers,
  checks folded, one fix button per row, plain words, chips after every answer, a one-line plan summary, errors that
  say what to click.
* Done: `chat/trust.py` rewritten (targets_of, rows with level ok / tip / amber / red and `affects`, `marks`, the four
  headlines); the result card's Trust column; the trust card's title is the answer, its fixes are visible buttons,
  the rows fold under "Show the N checks" (each one line, details as tooltip); plan card "Will run: ..."; chips after
  results, series answers and pictures; clearer run / mesh failure texts.
* Tests: one per colour case (green settled Cd; blue friction 0.02 % + one mesh; amber friction 10 %, amber mesh change
  3.1 %; not converged; validation one line, y+ only viscous, every non-green row has a button) and the GUI fold.
* Screenshots: docs/screenshots/chat/chat_trust_{green,blue,amber,red}_{light,dark}.png (made-up numbers through the
  real trust_panel; the series, contour and Results panel shots are real runs).

* Verified: full fast suite 1679 passed, 1 skipped, 0 failed (18.5 min, after commit ad561a2); tests/gui/test_chat_gui.py 10 passed.

### Ledger entry 8 (5 Dec 2026): the nose-cone / wedge divergence diagnosed
* The user asked to diagnose it. 28 runs, one change at a time (table and cause in docs/roadmap/ai_chat_part2.md,
  ledger entry 1 there; gap register row "external_2d default ... DIVERGES", now "diagnosed").
* Result: a negative-pressure update in the near-vacuum base wake behind the sharp rear corner; `update_limit = 0.2`
  alone cures the nose cone at Mach 2 and 3 and the 10 deg wedge at Mach 2 with the same converged Cd; CFL, limiter,
  carbuncle fix, mesh size do not. The smart rule with this cure exists but needs a mesh, so the chat never offers it,
  and "what to try" after a divergence offers fixes that do not work here.
* Nothing changed in the code: the cure is a choice for the user (smart rules only / template default / solver).

