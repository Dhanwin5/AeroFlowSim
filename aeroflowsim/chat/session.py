# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""One conversation: ChatSession turns the user's messages and button clicks into cards, and drives its Host.

The Host is whatever owns the project and the job runner: the desktop window (gui/chat_window.py: ONE Project and
ONE runner shared with the workbench, so a run started in the chat shows in the workflow strip too, and an input
changed in the workbench shows in the chat), or HeadlessHost below (tests, scripts; runs synchronously).

A new chat:
    message -> template chooser (catalogue.py; buttons when it is not clear) -> new project in the workspace
            -> brain reads the message into an intent (brains.py) -> review (intent.py) -> inputs set
            -> missing key inputs asked (buttons and a small form from schema.toml) -> run plan card
            -> Run (the user's click; nothing runs without it) -> progress card with Stop / Cancel
            -> result card (numbers), "Can you trust it?" panel, pictures on demand.
A follow-up ("now at 30 bar") changes the same project's inputs (one chat = one project); every finished run of the
chat is kept as a snapshot "Chat run N" (post/snapshots.py), so earlier runs stay comparable, their pictures can be
drawn again, and old results are never shown as current.

Every card is a Message (store.py) and is appended to <project>/chat.jsonl, except the live progress card.
"""

import re
from dataclasses import dataclass, field

from aeroflowsim.chat import answers, catalogue as cat
from aeroflowsim.chat.brains import BrainCancelled, BrainState, RulesBrain
from aeroflowsim.chat.intent import IntentError, review
from aeroflowsim.chat.plan import build_plan, value_text
from aeroflowsim.chat.store import ChatLog, Message, save_feedback

MAX_NAME = 40                   # characters of a project name made from the first message
EXAMPLES = ("Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, what thrust?",
            "NACA 0012 at Mach 0.8 and 1.25 degrees angle of attack",
            "Quick 1D estimate of a nitrogen thruster at 5 bar")


def action(label, act, /, **args) -> dict:
    """A button of a card: label, action name and its arguments (JSON-able)."""
    return {"label": label, "action": act, "args": args}


def project_name(text, fallback) -> str:
    """A short project name from the first message ("Nitrogen nozzle 10 bar 300 K 2 mm throat")."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9.+\-]*", str(text))
    name = ""
    for word in words:
        if len(name) + len(word) + 1 > MAX_NAME:
            break
        name = f"{name} {word}".strip()
    name = name.rstrip(".-+")
    return name if len(name) >= 3 else fallback


class Host:
    """What a chat needs from its surroundings (see the module text). Methods return None or a message why not."""

    project = None
    units = None

    def busy(self) -> bool:
        return False

    def create_project(self, template, name):
        raise NotImplementedError

    def apply_inputs(self, values: dict, text: str):
        raise NotImplementedError

    def start_run(self, fresh=False):
        raise NotImplementedError

    def stop(self):
        pass

    def cancel(self):
        pass

    def show_workbench(self, step=None):
        pass

    def new_chat(self, text=""):
        pass

    def open_path(self, path):
        pass

    def read_intent(self, brain, text, state):
        """Let the brain read a message. The GUI runs a model in a background thread with Cancel (raising
        brains.BrainCancelled); here it simply waits."""
        return brain.read(text, state)


@dataclass
class EndedTask:
    """What the chat needs to know about a job that ended (the GUI passes tasks.Task, which has the same fields)."""

    kind: str
    status: str                  # "finished", "stopped", "cancelled" or "failed"
    error: str = ""
    elapsed_s: float = 0.0
    payload: dict | None = None

    @property
    def job(self):
        return self


class ChatSession:
    def __init__(self, host: Host, brain=None, catalogue=None):
        self.host = host
        self.brain = brain or RulesBrain()
        self.catalogue = catalogue if catalogue is not None else cat.templates()
        self.messages: list[Message] = []
        self.log = None
        self.pending_text = None        # the first message, while the user picks the template
        self.asked = None               # {"numbers", "kind", "field"}: answered after the next run
        self.sources = {}               # input key -> (source id, reason) of this chat
        self.last_values = None         # the inputs the chat last showed (to notice workbench changes)
        self.running = False            # a run started from this chat is going
        self.progress = None            # the live progress Message
        self.problems = []              # lines of chat.jsonl that could not be read
        self.reported = set()           # fingerprints of workbench results already mentioned

    # ------------------------------------------------------------------------------ state

    @property
    def project(self):
        return self.host.project

    @property
    def runs(self) -> list:
        """Run records of the chat's result cards, oldest first (one per finished run)."""
        out = []
        for m in self.messages:
            if m.kind == "result" and m.data.get("record") and m.data.get("new"):
                out.append(m.data["record"])
        return out

    def open(self, project=None):
        """Load the conversation of the host's project (after the host opened it)."""
        project = project or self.project
        self.messages, self.sources, self.pending_text, self.asked = [], {}, None, None
        self.log = ChatLog(project.folder)
        self.messages = self.log.load()
        self.problems = list(self.log.problems)
        for m in self.messages:
            if m.kind == "plan":
                self.sources = {k: tuple(v) for k, v in m.data.get("sources", {}).items()}
            if m.kind in ("plan", "result") and m.data.get("values"):
                self.last_values = m.data["values"]
        if not self.messages:
            self.last_values = dict(project.values)
        return self.sync()

    def _add(self, message: Message, store=True) -> Message:
        self.messages.append(message)
        if store and self.log is not None:
            self.log.append(message)
        return message

    def say(self, text, level="info", actions=(), **extra) -> Message:
        return self._add(Message("app", "text", {"text": text, "level": level, "actions": list(actions), **extra}))

    def _since(self, n0):
        return self.messages[n0:]

    def _state(self) -> BrainState:
        from aeroflowsim.assistant.context import SchemaContext
        p = self.project
        if p is None:
            return BrainState(self.catalogue)
        has = p.load_results() is not None
        fields = [n for n, _l in answers.picture_fields(p)] if has else []
        return BrainState(self.catalogue, p.case.name, SchemaContext(p.case.parameters(), dict(p.values)), has, fields)

    # ------------------------------------------------------------------------------ messages

    def send(self, text: str) -> list:
        """The user typed `text`. Returns the new messages (the user's own first)."""
        n0 = len(self.messages)
        text = " ".join(str(text).split())[:2000]
        if not text:
            return []
        self._add(Message("user", "text", {"text": text}))
        if self.project is None:
            self._first(text)
        elif self.running:
            self.say("A run is going. You can watch it here, or stop it first.",
                     actions=[action("Stop", "stop"), action("Cancel", "cancel")])
        else:
            self._read(text, first=False)
        return self._since(n0)

    def _first(self, text):
        """The first message of a new chat: choose the template, make the project, read the message."""
        choice = cat.choose_template(text, self.catalogue)
        if choice.elsewhere:
            t = self.catalogue[choice.elsewhere]
            in_chat = ", ".join(x.title for x in self.catalogue.values() if x.in_chat)
            self.say(f"That sounds like the template \"{t.title}\". The chat cannot set it up yet (for now it handles: "
                     f"{in_chat}). You can set it up in the workbench.",
                     actions=[action(f"Open \"{t.title}\" in the workbench", "workbench_template", name=t.name)]
                     + [action(x.title, "template", name=x.name) for x in self.catalogue.values() if x.in_chat])
            self.pending_text = text
            return
        if choice.chosen:
            self._start(choice.chosen, text)
            return
        rules = RulesBrain().read(text, BrainState(self.catalogue))
        if rules.intent in ("explain", "other") and not choice.candidates:
            self._explain(text)
            return
        options = choice.candidates or [n for n, t in self.catalogue.items() if t.in_chat]
        self.pending_text = text
        self._add(Message("app", "question", {
            "text": "Which kind of simulation?" if choice.candidates else
                    "What would you like to simulate? Pick one (or describe it, e.g. \"" + EXAMPLES[0] + "\").",
            "chips": [action(self.catalogue[n].title, "template", name=n, note=self.catalogue[n].note)
                      for n in options]}))

    def _start(self, template, text):
        t = self.catalogue[template]
        project = self.host.create_project(str(t.case.folder), project_name(text, t.title))
        self.log = ChatLog(project.folder)
        for m in self.messages:                         # the messages so far go into the new project's chat
            if m.kind != "progress":
                self.log.append(m)
        self.say(f"New simulation: {t.title}. Saved as the project \"{project.name}\" in {project.folder.parent}.")
        self._read(text, first=True)

    def _read(self, text, first):
        """Let the brain fill the intent form, review it, and act on it."""
        state = self._state()
        brain, notes, setup = self.brain, [], False
        from aeroflowsim.assistant.proposal import AssistantError
        try:
            raw = self.host.read_intent(brain, text, state) if brain.from_model else brain.read(text, state)
        except BrainCancelled:
            notes.append("You cancelled the local AI; guided mode read your message instead.")
            brain = RulesBrain()
            raw = brain.read(text, state)
        except (AssistantError, IntentError, OSError) as error:
            notes.append(f"The local AI could not read that ({error}); guided mode read it instead.")
            if "reach" in str(error):
                setup = True
            brain = RulesBrain()
            raw = brain.read(text, state)
        intent = review(raw, text, context=state.context, catalogue=self.catalogue,
                        result_fields=state.result_fields, from_model=brain.from_model)
        if brain.from_model and intent.intent in ("other", "explain") and not (intent.review and intent.review.rows):
            # The model could not place the message, or took a request for a question (4 Dec 2026 trial with the
            # Standard brain: "other" for "now at 30 bar", "explain" for "can I trust it?" and "compare the two
            # runs"). Guided mode's rules read typed values and result requests exactly: if they find a value, a
            # result or a run, use them (a real question stays a question).
            rules = RulesBrain()
            second = review(rules.read(text, state), text, context=state.context, catalogue=self.catalogue,
                            result_fields=state.result_fields, from_model=False)
            if second.intent not in ("other", "explain"):
                brain, intent = rules, second
        rescued = self._rescue(intent, text, state) if brain.from_model else set()
        notes += list(getattr(brain, "notes", [])) + intent.notes
        if intent.intent == "new_case" and not first and intent.template and intent.template != state.template:
            t = self.catalogue[intent.template]
            self.say(f"That is a \"{t.title}\" simulation. One chat holds one simulation: start a new chat for it?",
                     actions=[action("New chat", "new_chat", text=text)])
            return
        if first and (intent.numbers or intent.kind in answers.PICTURE_KINDS):
            self.asked = {"numbers": intent.numbers, "kind": intent.kind, "field": intent.field}
        rows = intent.review.rows if intent.review is not None else []
        if rows:
            values = {r.name: r.new for r in rows}
            for r in rows:
                self.sources[r.name] = ("text", r.reason if (not brain.from_model or r.name in rescued)
                                        else "from your text")
            self.host.apply_inputs(values, "Chat: " + text[:60])
        if notes:
            self.say("Not used: " + " ".join(dict.fromkeys(notes)), level="warning",
                     actions=[action("Set up local AI", "setup_ai")] if setup else [])
        if first:
            self._ask_missing({r.name for r in rows})
            return
        if rows:
            self._plan(note=self._kept_note())
        elif intent.intent == "run":
            self._run()
        elif intent.intent in ("ask_result", "change_inputs") and intent.kind:
            self._answer(intent.kind, intent.field, intent.numbers)
        elif intent.intent == "explain":
            self._explain(text)
        elif intent.numbers:
            self._answer("numbers", None, intent.numbers)
        else:
            self._help()

    @staticmethod
    def _rescue(intent, text, state) -> set:
        """Fields whose model value the review refused, read again by guided mode's rules from the same text.

        A small model sometimes converts units itself and gets it wrong ("10 bar" -> 1e7 Pa; 4 Dec 2026 trial). The
        review refuses that number; the rules then read "10 bar" next to the pressure words exactly. Only refused
        fields are read again, and the rules' value goes through the same review (as guided mode). Changes
        intent.review in place: the rescued rows are added and their refusal notes removed. Returns their keys."""
        checked = intent.review
        if checked is None or not checked.rejected or state.context is None:
            return set()
        from aeroflowsim.assistant.review import review_proposals
        refused = {r.proposal.field for r in checked.rejected}
        have = {r.name for r in checked.rows} | set(checked.unchanged)
        rules = RulesBrain().read(text, state)
        wanted = [p for p in rules.proposals if p.field in refused and p.field not in have]
        if not wanted:
            return set()
        again = review_proposals(state.context, wanted, from_model=False, text=text)
        rescued = {r.name for r in again.rows}
        order = [p.name for p in state.context.parameters]
        checked.rows = sorted(checked.rows + again.rows, key=lambda r: order.index(r.name) if r.name in order else 0)
        gone = [r for r in checked.rejected if r.proposal.field in rescued]
        checked.rejected = [r for r in checked.rejected if r.proposal.field not in rescued]
        intent.notes = [n for n in intent.notes if n not in {r.message for r in gone}]
        if rescued and intent.intent == "other":
            intent.intent = "change_inputs"
        return rescued

    def _kept_note(self, same_mesh=True):
        """same_mesh: the new run can carry on from the previous flow (a 2D run on the same mesh, as Run does)."""
        runs = self.runs
        if runs and runs[-1].get("snapshot"):
            start = (" The new run starts from its flow field." if same_mesh and runs[-1].get("dim", 1) > 1 else "")
            return f"The previous result is kept as \"{runs[-1]['snapshot']}\" for comparison.{start}"
        return ""

    # ------------------------------------------------------------------------------ asking

    def _ask_missing(self, given):
        """Ask the key inputs the first message did not give (buttons for gases and choices, a form for numbers)."""
        p = self.project
        keys = [q for q in cat.key_inputs(p.case, p.values) if q.name not in given]
        if not keys:
            self._plan()
            return
        chips, form = [], []
        for q in keys:
            if q.type in ("gas", "choice"):
                options = list(q.options) if q.type == "choice" else self._gas_options(q)
                chips.append({"key": q.name, "label": q.label, "current": str(p.values.get(q.name)),
                              "options": [action(str(o if q.type == "choice" else o[1]), "fill",
                                                 values={q.name: o if q.type == "choice" else o[0]}) for o in options]})
            else:
                text, unit = value_text(q, p.values.get(q.name), self.host.units)
                form.append({"key": q.name, "label": q.label, "unit": unit, "value": text})
        self._add(Message("app", "question", {
            "text": "Please check these (the values shown are the template's defaults):",
            "choices": chips, "form": form,
            "chips": [action("Use these values", "fill", form=True)]}))

    @staticmethod
    def _gas_options(q):
        from aeroflowsim.gases import builtin_gas, builtin_ids
        common = [g for g in ("N2", "air", "He", "Ar", "CO2", "H2") if g in builtin_ids()]
        return [(g, builtin_gas(g).name) for g in common]

    # ------------------------------------------------------------------------------ clicks

    def act(self, name: str, args: dict | None = None, label: str = "") -> list:
        """The user clicked a button of a card. Returns the new messages."""
        args = dict(args or {})
        if name == "send":                          # an example button: as if typed
            return self.send(args.get("text", ""))
        n0 = len(self.messages)
        if label:
            self._add(Message("user", "click", {"text": label}))
        if name == "template":
            text = self.pending_text or ""
            self.pending_text = None
            self._start(args["name"], text)
        elif name == "workbench_template":
            t = self.catalogue[args["name"]]
            project = self.host.create_project(str(t.case.folder), project_name(self.pending_text or "", t.title))
            self.log = ChatLog(project.folder)
            self.host.show_workbench("geometry")
        elif name == "fill":
            self._fill(args.get("values") or {}, args.get("texts") or {})
        elif name == "plan":
            self._plan()
        elif name == "edit":
            self._edit()
        elif name == "suggestion":
            values = {k: v for k, v in (args.get("inputs") or {}).items()}
            for k in values:
                self.sources[k] = ("rule", args.get("reason", ""))
            self.host.apply_inputs(values, "Chat: smart-rule suggestion")
            self._plan()
        elif name == "run":
            self._run(bool(args.get("fresh")))
        elif name == "stop":
            self.host.stop()
        elif name == "cancel":
            self.host.cancel()
        elif name == "workbench":
            self.host.show_workbench(args.get("step"))
        elif name == "result":
            self._answer(args.get("kind", "numbers"), args.get("field"), args.get("numbers") or [],
                         args.get("snapshot"))
        elif name == "new_chat":
            self.host.new_chat(args.get("text", ""))
        elif name == "feedback":
            if self.project is not None:
                path = save_feedback(self.project.folder, args.get("useful"), args.get("comment", ""),
                                     args.get("about", ""))
                self.say(f"Thank you - saved on this computer only ({path.name} in the project folder; "
                         "Chat > Copy feedback puts it on the clipboard to send).")
        elif name == "open":
            self.host.open_path(args.get("path"))
        return self._since(n0)

    def _fill(self, values, texts):
        """Values from the question card: option buttons (SI values) and form texts (display units)."""
        from aeroflowsim.gui.panel_model import text_to_value, widget_spec
        from aeroflowsim.parameters import check_values
        p = self.project
        params = {q.name: q for q in p.case.parameters()}
        new = dict(values)
        for key, text in texts.items():
            if key in params:
                new[key] = text_to_value(widget_spec(params[key], self.host.units), str(text))
        bad = {k: v for k, v in check_values([params[k] for k in new if k in params], {**p.values, **new}).items()
               if k in new}
        if bad:
            self.say("Please correct: " + "; ".join(f"{params[k].label}: {m}" for k, m in bad.items()), level="error")
            return
        for k in new:
            self.sources[k] = ("chosen", "")
        changed = {k: v for k, v in new.items() if k in params and p.values.get(k) != v}
        if changed:
            self.host.apply_inputs(changed, "Chat: your choice")
        self._plan()

    def _edit(self):
        """The plan's inputs as a form (numbers) and option buttons (choices, gas), to change before running."""
        from aeroflowsim.chat.plan import plan_inputs
        p = self.project
        choices, form = [], []
        for q in plan_inputs(p.case, p.values):
            if q.type in ("gas", "choice"):
                options = list(q.options) if q.type == "choice" else self._gas_options(q)
                choices.append({"key": q.name, "label": q.label, "current": str(p.values.get(q.name)),
                                "options": [action(str(o if q.type == "choice" else o[1]), "fill",
                                                   values={q.name: o if q.type == "choice" else o[0]})
                                            for o in options]})
            elif q.is_number:
                text, unit = value_text(q, p.values.get(q.name), self.host.units)
                form.append({"key": q.name, "label": q.label, "unit": unit, "value": text})
        self._add(Message("app", "question", {"text": "Change what you like, then press Use these values "
                                                      "(other settings: Open in workbench):",
                                              "choices": choices, "form": form,
                                              "chips": [action("Use these values", "fill", form=True),
                                                        action("Open in workbench", "workbench", step="setup")]}))

    # ------------------------------------------------------------------------------ plan and run

    def _plan(self, note=""):
        p = self.project
        data = build_plan(p, self.sources, self.host.units)
        data["sources"] = {k: list(v) for k, v in self.sources.items()}
        data["note"] = note
        est = data["estimate"]
        run_label = "Run" if not est.get("long") else f"Run (may take up to {est['minutes_at_most']:.0f} min)"
        data["actions"] = ([action(run_label, "run")] if p.case.has_solver and not data["problems"] else []) + [
            action("Edit", "edit"), action("Open in workbench", "workbench", step="setup")]
        self.last_values = data["values"]
        self._add(Message("app", "plan", data))

    def _run(self, fresh=False):
        p = self.project
        if p is None:
            self._help()
            return
        if self.host.busy():
            self.say("A job is already running (meshing or solving); wait for it or stop it.",
                     actions=[action("Stop", "stop")])
            return
        from aeroflowsim.chat.plan import blocking_problems
        problems = blocking_problems(p)
        if problems:
            self.say("Fix these first: " + "; ".join(f"{k}: {m}" for k, m in problems.items()),
                     level="error", actions=[action("Edit", "edit"), action("Open in workbench", "workbench",
                                                                            step="geometry")])
            return
        self._start_progress()                        # before: a synchronous host ends the run inside start_run
        error = self.host.start_run(fresh)
        if error:
            self._end_progress()
            self.say(error, level="error", actions=[action("Open in workbench", "workbench", step="run")])

    def _start_progress(self):
        self.running = True
        self.progress = self._add(Message("app", "progress", {"stage": "Starting", "fraction": 0.0, "iteration": 0,
                                                             "residual": None, "elapsed": 0.0,
                                                             "actions": [action("Stop", "stop"),
                                                                         action("Cancel", "cancel")]}), store=False)

    def job_started(self, task):
        """The host started a job (GUI: runner.started). Nothing to do: the chat's own runs have their card."""

    def job_updated(self, task):
        """Progress of the running job (GUI: every 0.1 s at most). Returns the progress message (updated in place)."""
        if not self.running or self.progress is None:
            return None
        from aeroflowsim.gui.logic import progress_fraction
        d = self.progress.data
        d["stage"] = getattr(task, "stage", d["stage"])
        d["elapsed"] = float(getattr(task, "elapsed_s", 0.0))
        if task.job.kind == "run" and getattr(task, "iterations", None):
            d["iteration"], d["residual"] = int(task.iterations[-1]), float(task.residuals[-1])
            d["fraction"] = progress_fraction(task.job.params, task.iterations[-1], task.residuals[-1])
        elif task.job.kind == "mesh":
            d["stage"] = "Meshing"
        return self.progress

    def job_ended(self, task) -> list:
        """A job ended. The host has saved its results already (GUI: MainWindow.on_job_ended runs first)."""
        n0 = len(self.messages)
        if not self.running:
            return []
        kind, status = task.job.kind, task.status
        if kind == "mesh":
            if status == "finished" and self.host.busy():
                cells = (self.project.steps.get("mesh") or {}).get("cells")
                self.progress.data["stage"] = f"Mesh ready ({cells:,} cells); solving" if cells else "Solving"
                return []
            self._end_progress()
            if status == "finished":
                self.say("The mesh was made, but a mesh check failed with an error, so the solver did not run.",
                         level="error", actions=[action("Show the mesh", "result", kind="mesh"),
                                                 action("Open in workbench", "workbench", step="mesh")])
            elif status == "cancelled":
                self.say("Meshing cancelled. Nothing was changed.", actions=[action("Run", "run")])
            else:
                self.say(f"Meshing failed: {task.error}", level="error",
                         actions=[action("Open in workbench", "workbench", step="mesh")])
            return self._since(n0)
        self._end_progress()
        if status == "finished":
            self._finished()
        elif status == "stopped":
            self.say("Stopped. A 1D run keeps no partial result; the previous result (if any) is unchanged.",
                     actions=[action("Run again", "run")])
        elif status == "cancelled":
            self.say("Cancelled. Nothing new was saved; the previous result (if any) is unchanged.",
                     actions=[action("Run again", "run")])
        else:
            self.say(f"The run failed: {task.error}", level="error",
                     actions=[action("Open in workbench", "workbench", step="run"), action("Run again", "run")])
        return self._since(n0)

    def _end_progress(self):
        self.running = False
        if self.progress is not None and self.progress in self.messages:
            self.messages.remove(self.progress)
        self.progress = None

    def _finished(self):
        from aeroflowsim.post.snapshots import save_snapshot
        p = self.project
        payload = p.load_results()
        if payload is None:
            self.say("The run ended, but no result was saved.", level="error")
            return
        number = len(self.runs) + 1
        snapshot = f"{answers.SNAPSHOT_PREFIX}{number}"
        try:
            save_snapshot(p, snapshot, overwrite=True)
        except (OSError, ValueError):
            snapshot = None
        record = answers.run_record(p, payload, number, snapshot)
        record["mesh_inputs"] = [q.name for q in p.case.parameters() if q.step == "mesh"]
        mesh = p.load_mesh()
        record["dim"] = int(getattr(mesh, "dim", 1))
        asked = (self.asked or {}).get("numbers") or []
        self._result(record, asked, new=True)
        self._trust(payload, asked)
        kind = (self.asked or {}).get("kind")
        if kind in answers.PICTURE_KINDS:
            self._picture(kind, (self.asked or {}).get("field"), record)
        self.asked = None

    def _result(self, record, asked=(), new=False):
        p = self.project
        status = record["status"]
        actions = []
        if status in ("stopped", "max_iterations"):
            actions.append(action("Continue the run", "run"))
        if status == "diverged":
            actions.append(action("Run again from scratch", "run", fresh=True))
        snap = record.get("snapshot")
        for kind in answers.available_pictures(p, snap):
            if kind == "contour":
                for name, label in answers.picture_fields(p, snap)[:4]:
                    actions.append(action(label, "result", kind="contour", field=name, snapshot=snap))
            else:
                actions.append(action(cat.KIND_TITLES[kind], "result", kind=kind, snapshot=snap))
        actions += [action("Can you trust it?", "result", kind="trust"), action("Compare runs", "result", kind="compare"),
                    action("Report", "result", kind="report"), action("Open in workbench", "workbench", step="results")]
        self.last_values = record["inputs"]
        self._add(Message("app", "result", {"record": record, "asked": list(asked), "new": new,
                                            "values": record["inputs"], "actions": actions}))

    def _trust(self, payload, asked=()):
        from aeroflowsim.chat.trust import trust_panel
        data = trust_panel(self.project, payload, self.runs, asked, self.host.units)
        for row in data["rows"]:
            act = row.get("action")
            if act and "args" in act:
                from aeroflowsim.api import _plain
                act["args"] = _plain(act["args"])
        data["run"] = self.runs[-1]["run"] if self.runs else None
        self._add(Message("app", "trust", data))

    def _picture(self, kind, name, record=None):
        record = record or (self.runs[-1] if self.runs else {})
        self._add(Message("app", "picture", {"kind": kind, "field": name, "snapshot": record.get("snapshot"),
                                             "run": record.get("run"),
                                             "actions": [action("Open in workbench", "workbench", step="results")]}))

    # ------------------------------------------------------------------------------ answers

    def _answer(self, kind, name=None, numbers=(), snapshot=None):
        p = self.project
        payload = p.load_results() if p is not None else None
        if kind in ("finer_mesh",):
            self._finer_mesh()
            return
        if payload is None:
            self.asked = {"numbers": list(numbers), "kind": kind, "field": name}
            self.say("There is no result yet. Run it first; I will show that afterwards.",
                     actions=[action("Show the plan", "plan"), action("Run", "run")])
            return
        runs = self.runs
        record = next((r for r in runs if r.get("snapshot") == snapshot), None) if snapshot else None
        record = record or (runs[-1] if runs else None)
        if record is None:                            # a result made in the workbench, before the chat ran anything
            record = answers.run_record(p, payload, 0, None)
        if kind == "numbers":
            self._result(record, numbers or (self.asked or {}).get("numbers") or [])
        elif kind in answers.PICTURE_KINDS:
            available = answers.available_pictures(p, record.get("snapshot"))
            if (kind in ("wall", "axis") and kind not in available and "contour" in available
                    and record.get("dim", 2) == 1):
                kind, name = "contour", name or ("p" if kind == "wall" else "M")   # 1D: the field along the nozzle
            if kind not in available:
                shown = ", ".join(cat.KIND_TITLES[k].lower() for k in available)
                self.say(f"This result has no picture of that kind ({cat.KIND_TITLES[kind].lower()}). It has: "
                         f"{shown}.", level="warning",
                         actions=[action(cat.KIND_TITLES[k], "result", kind=k) for k in available])
                return
            self._picture(kind, name, record)
        elif kind == "trust":
            self._trust(payload, numbers)
        elif kind == "compare":
            if len(runs) < 2:
                self.say("There is only one run in this chat so far. Change an input (for example \"now at 30 bar\") "
                         "or check with a finer mesh, run again, and then compare.",
                         actions=[action("Check with a finer mesh", "result", kind="finer_mesh")])
                return
            data = answers.compare_rows(runs[-2], runs[-1], self.host.units, p.case)
            self._add(Message("app", "compare", data))
        elif kind in ("csv", "vtu", "report"):
            try:
                paths = answers.report(p, self.host.units) if kind == "report" else [answers.export(p, kind)]
            except (ValueError, OSError) as error:
                self.say(str(error), level="error")
                return
            self._add(Message("app", "file", {"text": {"csv": "Exported (CSV)", "vtu": "Exported for ParaView (VTU)",
                                                       "report": "Report written (HTML)"}[kind],
                                              "paths": [str(x) for x in paths],
                                              "actions": [action("Open", "open", path=str(paths[0])),
                                                          action("Show folder", "open", path=str(paths[0].parent))]}))

    def _finer_mesh(self):
        """Mesh independence: the same case on a finer mesh (one step finer); the current run stays as a snapshot."""
        p = self.project
        changes, text = finer_mesh_inputs(p.case, p.values)
        if not changes:
            self.say(text, level="warning", actions=[action("Open in workbench", "workbench", step="mesh")])
            return
        for k in changes:
            self.sources[k] = ("finer", text)
        self.host.apply_inputs(changes, "Chat: finer mesh")
        self._plan(note=f"Mesh independence check: {text}. {self._kept_note(same_mesh=False)}".strip())

    def _explain(self, text):
        hits = answers.explain(text)
        if not hits:
            self._help()
            return
        self._add(Message("app", "docs", {"hits": hits}))

    def _help(self):
        in_chat = [t.title for t in self.catalogue.values() if t.in_chat]
        if self.project is None:
            text = ("Describe a simulation in plain words and I set it up, run it and answer. I can do: "
                    + "; ".join(in_chat) + ". Examples:")
            chips = [action(e, "send", text=e) for e in EXAMPLES]
        else:
            text = ("I did not understand that. You can change an input (\"now at 30 bar\"), ask for a result "
                    "(\"show the Mach number\", \"what thrust?\"), or ask \"can I trust it?\".")
            chips = [action("Show the plan", "plan"), action("Run", "run"),
                     action("Key numbers", "result", kind="numbers")]
        self.say(text, actions=chips)

    # ------------------------------------------------------------------------------ the workbench

    def sync(self) -> list:
        """Called when the chat is shown again: report inputs changed or runs made in the workbench meanwhile."""
        n0 = len(self.messages)
        p = self.project
        if p is None or self.last_values is None:
            return []
        from aeroflowsim.api import _plain
        now = _plain(dict(p.values))
        changed = [q for q in p.case.parameters() if now.get(q.name) != self.last_values.get(q.name)]
        if changed:
            for q in changed:
                self.sources[q.name] = ("workbench", "")
            shown = []
            for q in changed[:6]:
                text, unit = value_text(q, p.values.get(q.name), self.host.units)
                shown.append(f"{q.label} = {text} {unit}".strip())
            self.say("Changed in the workbench: " + "; ".join(shown) + ("; ..." if len(changed) > 6 else "") + ".",
                     actions=[action("Show the plan", "plan"), action("Run", "run")])
            self.last_values = now
        record = (p.steps.get("run") or {}).get("fingerprint")
        if record and record not in {r.get("fingerprint") for r in self.runs} and record not in self.reported \
                and not self.running and p.load_results() is not None \
                and any(m.kind in ("plan", "result") for m in self.messages):
            self.reported.add(record)
            self.say("There is a newer result from the workbench.",
                     actions=[action("Show its numbers", "result", kind="numbers")])
        return self._since(n0)


def finer_mesh_inputs(case, values) -> tuple[dict, str]:
    """({input: value}, what it does) for a mesh one step finer, from the template's own mesh inputs (generic):
    a size preset one step finer; else a number of cells x 2; else cell sizes / sqrt(2) (2D: about twice the cells)."""
    from aeroflowsim.parameters import is_shown
    params = case.parameters()
    shown = [p for p in params if p.step == "mesh" and is_shown(p, values, params)]
    for p in shown:
        if p.type == "choice" and p.name.endswith("preset"):
            ladder = [o for o in ("Coarse", "Medium", "Fine") if o in p.options]
            current = values.get(p.name)
            if current in ladder and ladder.index(current) + 1 < len(ladder):
                new = ladder[ladder.index(current) + 1]
                return {p.name: new}, f"{p.label} {current} -> {new}"
            if current in ladder:
                return {}, (f"The mesh is already the finest preset ({current}). A finer mesh needs its sizes set by "
                            "hand (preset Custom) in the workbench's Mesh step.")
    for p in shown:
        if p.type == "int" and ("cells" in p.name.lower() or "cells" in p.label.lower()):
            new = min(int(values.get(p.name, p.default)) * 2, int(p.max))
            if new > values.get(p.name, p.default):
                return {p.name: new}, f"{p.label} {values.get(p.name)} -> {new}"
    sizes = [p for p in shown if p.type == "float" and "size" in p.label.lower() and "growth" not in p.label.lower()
             and "far" not in p.label.lower()]
    if sizes:
        changes = {p.name: max(float(values.get(p.name, p.default)) / 2 ** 0.5, float(p.min)) for p in sizes}
        return changes, ", ".join(f"{p.label} / 1.41" for p in sizes)
    return {}, "This template has no mesh input the chat can refine; refine the mesh in the workbench."


class HeadlessHost(Host):
    """A Host without any window (tests, scripts): projects in `workspace`, runs synchronously with the one engine."""

    def __init__(self, workspace, units=None, stop_after=None):
        from aeroflowsim.units import UnitPreferences
        self.workspace = workspace
        self.units = units or UnitPreferences()
        self.project = None
        self.session = None             # set by the caller: the session to tell when a run ends
        self.stop_after = stop_after    # tests: stop the run at this iteration (as the Stop button does)
        self.opened = []                # paths "opened" (open_path)
        self.workbench = []             # show_workbench calls
        self.chats = []                 # new_chat calls

    def create_project(self, template, name):
        from aeroflowsim.project import Project, folder_for
        folder, n = folder_for(name, self.workspace), 2
        while folder.exists():
            folder = folder_for(f"{name} {n}", self.workspace)
            n += 1
        self.project = Project.create(template, folder)
        return self.project

    def apply_inputs(self, values, text):
        for k, v in values.items():
            self.project.set_value(k, v)
        self.project.save()

    def start_run(self, fresh=False):
        import time
        from aeroflowsim.project import run_project
        from aeroflowsim.tasks import StopRequested
        if self.session is not None:
            self.session.job_started(None)
        t0 = time.perf_counter()

        def progress(iteration, residual, info=None):
            if self.stop_after is not None and iteration >= self.stop_after:
                if info is None:
                    raise StopRequested()
                return True
            return False
        try:
            run_project(self.project, progress=progress, fresh=fresh)
            status, error = "finished", ""
        except StopRequested:
            status, error = "stopped", ""
        except Exception as exc:        # noqa: BLE001 - reported to the chat as a failed run
            status, error = "failed", f"{type(exc).__name__}: {exc}"
        if self.session is not None:
            self.session.job_ended(EndedTask("run", status, error, time.perf_counter() - t0))
        return None

    def show_workbench(self, step=None):
        self.workbench.append(step)

    def new_chat(self, text=""):
        self.chats.append(text)

    def open_path(self, path):
        self.opened.append(path)
