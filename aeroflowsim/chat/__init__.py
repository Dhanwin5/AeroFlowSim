# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The AI chat: type what you want, AeroFlowSim sets it up, runs it and answers in a conversation.

No Qt here (tests/test_chat.py checks it): the chat window (aeroflowsim/gui/chat_window.py) only draws what this
package decides, and the same code runs headless in the tests.

The one design rule: **the brain only fills forms; AeroFlowSim does the work.** Each message becomes ONE strict JSON
*intent* (intent.py), checked like the assistant's proposals (aeroflowsim/assistant/review.py). Everything after the
intent - create the project, set inputs, mesh, check, run, results, pictures, report - is ordinary AeroFlowSim code,
and every number in an answer comes from AeroFlowSim's results, never from the brain.

Modules:
    store.py      the conversation of a project: <project>/chat.jsonl (and feedback.jsonl), load / append
    catalogue.py  which templates are in the chat (cases/<name>/chat.toml), the template chooser, key inputs,
                  the catalogue of result requests and the words that name them
    intent.py     the intent form (JSON schema), strict parsing and the review of a brain's intent
    brains.py     the brains: Guided (rules, no AI) and Local model (a server on this computer)
    plan.py       the run plan card: inputs with where each came from, defaults, smart-rule suggestions, estimate
    answers.py    results on demand: key numbers, pictures, comparison, export, report, explanations from the docs
    trust.py      the "Can you trust it?" panel: verdict, checks, theory, mesh independence, validation status
    session.py    ChatSession: one conversation, turns messages and button clicks into cards; the Host it drives
    hardware.py   memory and graphics card of this computer, and the brain suggested for them
"""
