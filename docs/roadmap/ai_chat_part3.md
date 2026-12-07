AI chat, Part 3: testers' second round, 3D CAD and grids of runs in the chat, the chat at the 2D standard. Model: Sonnet.
Paste everything below into ONE new Claude Code session. Never run two sessions on the same files at the same time.
This file is the plan; the ledger (progress log) goes at the bottom.

---

## How to work (read first, follow throughout)

You are building AeroFlowSim (project folder C:\Projects\CFD software, GPL-3.0-or-later). The user is a beginner
programmer who knows aerospace engineering and CFD theory: explain in plain words. The chat is the user's most
important feature: people in industry test it and will not read the manual.

1. Start: `git status`, `git log -5`; uncommitted changes you did not make: STOP and tell the user. Read CLAUDE.md,
   docs/gap_register.md (rows of 5 Dec 2026), docs/roadmap/ai_chat.md and ai_chat_part2.md (Decisions and ledgers),
   docs/developer_guide.md "The AI chat", docs/theory_manual.md 15c (points 6-10), the user guide chapter "The AI chat",
   and skim aeroflowsim/chat/ (all), gui/chat_logic.py, gui/chat_window.py. Write a short plan in plain words.
2. Ask before: deleting files you did not create, a new dependency, anything outward-facing, changing rule 12, naming
   an AI company or model family where users see it (unless the gap register row "naming" is answered), changing a
   template's default, any change to a validated number.
3. Ledger after every part: commit, then a ledger entry (done, how verified, next, anomalies).
4. Every feature: the user's next actions as tests (tests/test_chat.py with HeadlessHost and FixedBrain;
   tests/gui/test_chat_gui.py): new chat, follow-up, stop / continue, cancel, close and reopen, workbench and back.
5. The full fast suite takes about 20 min: run it in the background. Long validation runs start detached.

## Context (what Parts 1 and 2 built and found, 5 Dec 2026)

* In the chat: quasi1d_nozzle, nozzle_axi, external_2d, external_3d, nozzle_3d (say "3D"), geometry_2d and
  imported_mesh (Attach / drop a file). Series ("at Mach 1 and 3", "from 5 to 30 bar in 6 steps"), explanations
  (diverged, theory, accuracy), the trust card (one answer, colour rule, ticks next to key numbers), the Results panel
  (a second ResultsPage), the online brain (own opt-in), the installer's local-AI tick box.
* The first tester's chat found: plan card != run (fixed), a dropped second value (series), an untraced length,
  "no number to compare", and the base-wake divergence on triangle meshes (fixed: "Update limit 0.2 on triangle
  meshes"). Expect more of the same kind from the second round: each gets a test with the tester's exact words.
* The model brains have not been measured on Part 2's new intents (series, ranges, explanations).
* Found at the end of Part 2 (6 Dec 2026): the external_2d default mesh was halved by a mesh study; the chat checks a
  quick answer against a coarser mesh by itself; Cd on triangle meshes scatters by about +-0.5 % (noise floor, the 1 %
  green threshold sits on it); NACA 0012 M0.8 Cl plateaus 2.8-3.3 % low on triangles (P1, numerics, not this stage).
* Draw from words works but small local models give few usable drawings (Standard 2-3/15, Large 5/15; gap register):
  mostly open outlines (a mirrored body closed on itself) and crossing ones. The kernel build is time-limited in its
  own process because two drawings hung its meshing.

## Decisions (made: follow them)

1. Everything in ai_chat.md and ai_chat_part2.md Decisions still holds.
2. A grid of runs (two inputs, e.g. Mach x angle of attack) is a series of series: at most 12 runs without an extra
   confirmation; the answer is a table with one row per first input and one column per second, plus one plot per row.
3. A 3D STEP solid attached in the chat goes through the 3D workspace exactly as the 3D Geometry step imports it
   (operations3d ImportSTEP); faces it cannot name get rows of type buttons like the 2D edges.

## Parts

0. **Testers' second round.** Ask the user for the testers' feedback.jsonl files and chat.jsonl of failed chats; every
   misunderstanding becomes a test with the exact words, then the fix.
1. **3D STEP in the chat** (Decision 3) with the cost rule.
2. **Grids of runs** (Decision 2).
3. **Measure the brains** on Part 2's intents (series, ranges, explanations): the Standard and Large local models, card
   and processor, as in ai_chat.md ledger entry 4; every wrong answer gets a test and a review rule.
4. **Shape families, more of them** (Draw from words now picks a family for cars, airships, wings, rockets: 5 of 6
   prompts right, 6 Dec 2026): a flat plate, a lorry, a train nose, a sailplane; free drawing only outside them. Old
   item, kept for the free drawing:
   **Draw from words, more usable drawings:** measure again (the 5 prompts x 3, both models) after each change; try a
   step-by-step form (the model names the parts - nose, body, tail - and AeroFlowSim joins them) and examples in the
   prompt; repairs only where they are mechanical and shown; goal at least 8/15 with the Large model.
5. **Docs and finish:** user guide, theory 15c, developer guide, gap register, CHANGELOG, roadmap README, the next stage
   file; full fast tests, GUI tests, quick validation (no validated number may change), screenshots.

## Done when (check every line with evidence)

1. Every tester misunderstanding (if given) has a test and a fix.
2. A STEP solid and a two-input grid of runs work from the chat, in guided mode too.
3. The brains are measured on the new intents and every wrong answer they gave is caught.
4. Draw from words is measured again and the usable fraction recorded (goal: Large model at least 8/15).
5. Docs, gap register, CHANGELOG, roadmap README, next stage file and the ledger are written; all committed.

---

## Ledger (progress log)

### Ledger entry 0 (5 Dec 2026): plan written
* Written at the end of AI chat, Part 2 (docs/roadmap/ai_chat_part2.md).
