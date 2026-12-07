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

What runs is exactly what the last plan card showed: Run compares the project's inputs with that card's values and
shows a new card instead of running when anything changed (e.g. in the workbench). A viscous flow model brings its
wall layers with it (smart_rules.wall_layers), as rows of the card. A SERIES ("at Mach 1 and Mach 3") is one plan card
with one run per value, run one after another on the same project (Stop ends the series after nothing more is
started; each run is kept as a snapshot), then a comparison table and a picture per run.

Every card is a Message (store.py) and is appended to <project>/chat.jsonl, except the live progress card.
"""

import re
from dataclasses import dataclass, field

from aeroflowsim.chat import answers, catalogue as cat
from aeroflowsim.chat.brains import BrainCancelled, BrainState, RulesBrain
from aeroflowsim.chat.intent import IntentError, review
from aeroflowsim.chat.plan import build_plan, duration_text, value_text
from aeroflowsim.chat.store import ChatLog, Message, save_feedback

MAX_NAME = 40                   # characters of a project name made from the first message
CHECK_RUN_BASE = 1000           # the automatic mesh check's runs are numbered 1001, 1002, ... (never shown as runs)
AUTO_CHECK_SECONDS = 60.0       # [s] the automatic mesh check runs when its coarser run takes less than this
FILE_TEMPLATES = {"geometry_2d": "geometry (DXF, STEP, IGES or a coordinates file)",
                  "imported_mesh": "mesh file (Gmsh, Fluent ASCII, SU2 or CGNS)"}
EXAMPLES = ("Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, what thrust?",
            "NACA 0012 at Mach 0.8 and 1.25 degrees angle of attack",
            "Quick 1D estimate of a nitrogen thruster at 5 bar")


def action(label, act, /, **args) -> dict:
    """A button of a card: label, action name and its arguments (JSON-able)."""
    return {"label": label, "action": act, "args": args}


def short_label(label) -> str:
    """An input's label as words in a sentence: "Mach number" -> "Mach" ("Mach 1, Mach 3")."""
    label = str(label)
    return label[:-len(" number")] if label.lower().endswith(" number") else label


def series_item(label, text) -> str:
    """One value of a series as words: "Mach 1", "Total (chamber) pressure 5 bar"."""
    return f"{short_label(label)} {text}".strip()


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


NAME_KEYS = ("mach", "alpha", "p0", "T0", "d_throat")     # the flow inputs a project name shows, in this order


def _name_value(value, unit) -> str:
    """'2.5', '10°', '20 bar' (the value as the user wrote it)."""
    text = f"{value:g}" if isinstance(value, (int, float)) else str(value)
    unit = str(unit or "").strip()
    if unit in ("deg", "degree", "degrees", "°"):
        return text + "°"
    return f"{text} {unit}" if unit not in ("", "-", "1") else text


def plan_name(case, text, fallback) -> str:
    """A project name from what the plan will run, read from the text before the project exists ("Wedge 10°, Mach 2.5",
    "NACA 0012, Mach 0.7, 2°", "Nose cone, Mach 1 and 3", "Quasi-1D nozzle, N2, 10 bar"). The Rules reader gives the
    same values the plan shows; anything it cannot read falls back to the first words of the text. The name stays
    unique (the host adds " 2") and editable (Rename in the chat list)."""
    from aeroflowsim.assistant.context import SchemaContext
    from aeroflowsim.assistant.rules import RulesProvider
    from aeroflowsim.parameters import defaults
    try:
        params = case.parameters()
        provider = RulesProvider()
        proposals = {pr.field: pr for pr in provider.propose(text, SchemaContext(params, defaults(params)))}
        series = getattr(provider, "series", {}) or {}
    except Exception:               # noqa: BLE001 - a name is never worth an error
        return project_name(text, fallback)
    naca = re.search(r"\bnaca\s*(\d{4,5})\b", str(text), re.I)
    subject = ""
    if naca:
        subject = f"NACA {naca.group(1)}"
    elif "shape" in proposals:
        subject = re.sub(r"\s*\(.*?\)", "", str(proposals["shape"].value)).strip()
        angle = next((pr for k, pr in proposals.items() if k.endswith(".half_angle")), None)
        if angle is not None:
            subject += " " + _name_value(angle.value, angle.unit)
    if not subject:
        subject = re.sub(r"\s*\(.*?\)", "", str(case.title)).strip()
    parts = [subject]
    if "gas" in proposals and "p0" in proposals:        # a nozzle: its gas
        parts.append(str(proposals["gas"].value))
    flow = []
    for key in NAME_KEYS:
        found = series.get(key)
        if isinstance(found, dict):                       # a range: "5 to 30 bar"
            flow.append(f"{found['from']:g} to {found['to']:g} {found.get('unit') or ''}".strip())
        elif found:
            values = [_name_value(v, u) for v, u, *_ in found]
            words = " and ".join(values) if len(values) <= 3 else f"{values[0]} to {values[-1]}"
            flow.append(("Mach " if key == "mach" else "") + words)
        elif key in proposals:
            flow.append(("Mach " if key == "mach" else "") + _name_value(proposals[key].value, proposals[key].unit))
    parts += flow[:2]                                     # short: the first two flow values
    if len(parts) < 2:
        return project_name(text, fallback)
    name = re.sub(r'[<>:"/\\|?*]', " ", ", ".join(x for x in parts if x)).strip(" .")
    return name[:60]


DRAW_WORDS = ("draw", "sketch", "make me a shape", "design a shape")
ORDINALS = {"first": 0, "1st": 0, "one": 0, "second": 1, "2nd": 1, "two": 1, "third": 2, "3rd": 2, "three": 2}


def wants_drawing(text, catalogue) -> bool:
    """A description to draw ("draw a car side profile, 4.5 m long") that names no shape of the library (a named
    shape, "draw a nose cone", uses the library's exact one)."""
    from aeroflowsim.assistant.context import option_named
    low = " ".join(str(text).lower().split())
    if not any(re.search(rf"\b{w}\b", low) for w in DRAW_WORDS):
        return False
    t = catalogue.get("external_2d")
    if t is not None and any(option_named(o, low) for o in cat.shape_options(t.case)):
        return False
    return not any(w in low for w in ("nozzle", "duct", "intake", "my file", "attach"))


def refines_drawing(text) -> bool:
    low = " ".join(str(text).lower().split())
    return bool(re.search(r"\b(like|but|again|another|instead|more|less|lower|higher|longer|shorter|wider|narrower|"
                          r"rounder|sharper|bigger|smaller)\b", low))


def ordinal(text):
    """0, 1, 2 for "the first / second / third" (or 1 / 2 / 3), else None."""
    low = " ".join(str(text).lower().split())
    for word, k in ORDINALS.items():
        if re.search(rf"\b{word}\b", low):
            return k
    m = re.search(r"\b(?:number|no\.?|#)\s*([123])\b", low)
    return int(m.group(1)) - 1 if m else None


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

    def new_chat(self, text="", path=None):
        """Start a new chat (with the first message `text`, or with the attached file `path`)."""

    def open_path(self, path):
        pass

    def read_intent(self, brain, text, state):
        """Let the brain read a message. The GUI runs a model in a background thread with Cancel (raising
        brains.BrainCancelled); here it simply waits."""
        return brain.read(text, state)

    def run_brain(self, work):
        """Run `work()` (a brain's answer: a sketch form) and return its result. The GUI runs it in the background with
        Cancel (raising brains.BrainCancelled); here it simply waits."""
        return work()

    def later(self, work):
        """Do `work` (the next run of a series) once the current job has fully ended. The GUI waits for its event
        loop; here it is done at once."""
        work()

    def post(self, command, sol=None):
        """Show a post-processing command (chat/post_commands.py) in the host's interactive results view; returns
        None or a message why not. Headless: nothing to show (the chat's picture card is drawn off-screen)."""
        if command.get("tab"):
            return f"The {command['tab']} tab is in the Results panel of the desktop app."
        return None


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
        self.series = None              # {"field", "label", "values", "texts", "index", "runs", "active"}
        self.view = None                # the last 2D contour picture card's data (scene, zoom, snapshot)
        self.plan_values = None         # the values of the last plan card: what Run runs
        self.plan_costly = False        # the last plan card is above the user's time / memory limit: Run asks again
        self.attaching = False          # a file is being attached (its template's project is being made)
        self.self_repair = True         # a diverged run is run again once with the smart rule's first fix
        self.auto_check = True          # quick runs are checked against a coarser mesh by themselves
        self.checking = None            # {"of": run number, "before": mesh inputs} while that check runs
        self.finer_pending = False      # the plan is "Run a finer mesh" (its run gets no automatic check)
        self.check_waiting = None       # the mesh check of a run that was stopped: its note comes after "Continue"
        self.unused = []                # refused model proposals for the next plan card's Details
        self.unused_all = []            # every refused model proposal since the last plan card (kept in chat.jsonl)
        self.continuing = None          # {"from": iterations, "run": number} while a stopped run is carried on
        self.topic_note = ""            # a plain topic's honest note on the plan card (plain_words.topic)
        self.topic_after = ""           # said once after the first result ("the shock wave is ...")
        self.first_text = ""            # the chat's first message (its plain speed words choose the speed buttons)
        self.family = None              # {"name", "text", "candidates", "picked"}: a shape family's pick (families.py)
        self.drawing = None             # {"text", "candidates": [...]} while the user picks a drawn sketch
        self.repair = None              # the fix of the retry that is running (None: no retry going)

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

    def _last_run(self):
        """The user's newest run record (the automatic mesh check's coarser runs are not answers), or None."""
        return next((r for r in reversed(self.runs) if not r.get("check")), None)

    def open(self, project=None):
        """Load the conversation of the host's project (after the host opened it)."""
        project = project or self.project
        self.messages, self.sources, self.pending_text, self.asked = [], {}, None, None
        self.log = ChatLog(project.folder)
        self.messages = self.log.load()
        self.problems = list(self.log.problems)
        self.series, self.plan_values = None, None
        for m in self.messages:
            if m.kind == "plan":
                self.sources = {k: tuple(v) for k, v in m.data.get("sources", {}).items()}
                self.series = dict(m.data["series"]) if m.data.get("series") else None
                self.plan_values = m.data.get("values")
                self.plan_costly = bool(m.data.get("cost_warning"))
            if m.kind == "result" and self.series is not None and m.data.get("new") \
                    and (m.data.get("record") or {}).get("series"):
                self.series["runs"] = sorted(set(self.series.get("runs", [])) | {m.data["record"]["run"]})
            if m.kind == "series":
                self.series = None                      # that series is finished
            if m.kind in ("plan", "result") and m.data.get("values"):
                self.last_values = m.data["values"]
        if self.series is not None:
            self.series["active"] = False               # a series is never resumed by itself: "Continue the series"
            done = len(self.series.get("runs", []))
            if 0 < done < len(self.series["values"]):
                self._add(Message("app", "text", {
                    "text": f"This chat has an unfinished series: {done} of {len(self.series['values'])} runs of "
                            f"{self.series['label']} ran (" + ", ".join(self.series["texts"][:done]) + ").",
                    "level": "warning", "actions": [action("Continue the series", "series_continue"),
                                                    action("Compare the runs so far", "result", kind="series")]}),
                    store=False)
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
        if self.drawing is not None and refines_drawing(text) and not self.running:
            self._draw(self.drawing["text"], refine=text)   # "like the second but a lower roof"
        elif self.family is not None and not self.running and self._family_words(text):
            pass                                            # "a bit longer", "more like a van": done
        elif self.project is None:
            self._first(text)
        elif self.running:
            self.say("A run is going. You can watch it here, or stop it first.",
                     actions=[action("Stop", "stop"), action("Cancel", "cancel")])
        else:
            self._read(text, first=False)
        return self._since(n0)

    def _first(self, text):
        """The first message of a new chat: choose the template, make the project, read the message."""
        self.first_text = text
        from aeroflowsim.chat import families as fam
        family = fam.match(text)
        low = " ".join(text.lower().split())
        drawing = any(re.search(rf"\b{w}\b", low) for w in DRAW_WORDS)          # "draw ...", "sketch ..."
        if family is None and wants_drawing(text, self.catalogue):  # unknown words: the brain may pick a family
            family = self._brain_family(text)
        if family is not None and (drawing or family.name in ("car", "airship")):   # a car: always pick its shape
            self._family(text, family)
            return
        if wants_drawing(text, self.catalogue):
            self._draw(text)
            return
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
            self._start(choice.chosen, text, alternatives=choice.alternatives or [])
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

    def _start(self, template, text, alternatives=()):
        t = self.catalogue[template]
        if template in FILE_TEMPLATES and not self.attaching:
            # the user's own geometry or mesh: nothing to set up before the file is here (Attach or drop it)
            self.pending_text = text
            self.say(f"That is \"{t.title}\": attach your {FILE_TEMPLATES[template]} (the Attach button, or drop the "
                     "file on the chat). It is copied into a new project; your text is read after it.",
                     actions=[action("Attach a file", "attach_pick", template=template)])
            return
        project = self.host.create_project(str(t.case.folder), plan_name(t.case, text, t.title))
        self.log = ChatLog(project.folder)
        for m in self.messages:                         # the messages so far go into the new project's chat
            if m.kind != "progress":
                self.log.append(m)
        instead = [self.catalogue[n] for n in alternatives]
        if instead:                                     # the recommended template; the tied ones one click away
            self.say(f"New simulation: {t.title} (recommended: {t.note}). Saved as the project \"{project.name}\" in "
                     f"{project.folder.parent}.",
                     actions=[action(a.instead or f"{a.title} instead", "new_chat",
                                     text=f"{a.instead or a.title}: {text}") for a in instead])
        else:
            self.say(f"New simulation: {t.title}. Saved as the project \"{project.name}\" in {project.folder.parent}.")
        self._read(text, first=True)

    def _read(self, text, first):
        """Let the brain fill the intent form, review it, and act on it."""
        if self.drawing is not None and not first and refines_drawing(text):
            self._draw(self.drawing["text"], refine=text)
            return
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
        notes += list(getattr(brain, "notes", []))
        model_notes = []                            # the model's refused proposals: in the plan card's Details only
        if brain.from_model:
            model_notes = list(intent.notes)
        else:
            notes += intent.notes
        if intent.intent == "new_case" and not first and intent.template and intent.template != state.template:
            t = self.catalogue[intent.template]
            self.say(f"That is a \"{t.title}\" simulation. One chat holds one simulation: start a new chat for it?",
                     actions=[action("New chat", "new_chat", text=text)])
            return
        if first and (intent.numbers or intent.kind in answers.PICTURE_KINDS):
            self.asked = {"numbers": intent.numbers, "kind": intent.kind, "field": intent.field}
        rows = intent.review.rows if intent.review is not None else []
        if intent.review is not None:                   # a value from the text equal to the current one: still traced
            reasons = {pr.field: pr.reason for pr in raw.proposals} if not brain.from_model else {}
            reasons.update(getattr(intent, "traced", None) or {})
            for name in intent.review.unchanged:
                self.sources[name] = ("text", reasons.get(name) or "from your text")
        if intent.series is not None:
            self.series = {**intent.series, "index": 0, "runs": [], "active": False,
                           "ranged": bool(intent.series.get("ranged"))}
            self.sources[intent.series["field"]] = ("text", "series: " + ", ".join(intent.series["texts"]))
        if rows:
            if self.family is not None and self.family.get("picked") is not None:
                rows = [r for r in rows if r.name != "shape" and "." not in r.name]   # the picked shape stays
            values = {r.name: r.new for r in rows}
            for r in rows:
                self.sources[r.name] = ("text", r.reason if (not brain.from_model or r.name in rescued)
                                        else "from your text")
            if intent.series is not None:
                self.sources[intent.series["field"]] = ("text", "series: " + ", ".join(intent.series["texts"]))
            self.host.apply_inputs(values, "Chat: " + text[:60])
            self._wall_layers()
        elif intent.series is not None and not first:
            self._plan(note=self._kept_note())
            return
        if intent.series is not None:                   # the series takes every value of its input: not "unused"
            twice = f"'{intent.series['label']}' was proposed twice"
            notes = [n for n in notes if twice not in n]
            model_notes = [n for n in model_notes if twice not in n]
        if model_notes:
            # Refused model proposals are noise for the user ("'Cone length': must be a number", walk-through 7 Dec
            # 2026): those a value from the text, the rules or the series covers are dropped, the rest go to the next
            # plan card's Details ("AI suggestions not used (n)"); all stay in chat.jsonl with that card.
            covered = {r.name for r in rows} | set(intent.review.unchanged if intent.review else ()) | rescued                 | set(self.sources) | ({intent.series["field"]} if intent.series else set())
            field_of = {r.message: r.proposal.field for r in (intent.review.rejected if intent.review else [])}
            self.unused += [(field_of.get(n), n) for n in model_notes if field_of.get(n) not in covered]
            self.unused_all += model_notes
        if notes:
            self.say("Not used: " + " ".join(dict.fromkeys(notes)), level="warning",
                     actions=[action("Set up local AI", "setup_ai")] if setup else [])
        if first:                                       # given: changed values AND values equal to the default
            unchanged = set(intent.review.unchanged) if intent.review is not None else set()
            given = {r.name for r in rows} | unchanged
            given |= self._topic(text, given)
            self._ask_missing(given)
            return
        if not rows and intent.series is None and state.has_result:
            from aeroflowsim.chat.explain import explanation_kind
            if explanation_kind(text) is not None:     # "why is the thrust lower than theory?": not a number request
                self._explain(text)
                return
            from aeroflowsim.chat.post_commands import parse as post_command
            cmd = post_command(text, state.result_fields)
            if cmd is not None and intent.intent not in ("run", "new_case") and intent.kind not in ("trust", "compare"):
                self._post({"command": cmd})
                return
        if rows:
            if intent.series is None and self.series is not None and self.series["field"] in values:
                self.series = None                      # a new single value replaces the series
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
        if checked is None or state.context is None:
            return set()
        from aeroflowsim.assistant.review import review_proposals
        refused = {r.proposal.field for r in checked.rejected}
        have = {r.name for r in checked.rows} | set(checked.unchanged)
        reader = RulesBrain()
        rules = reader.read(text, state)
        # also the plain words the model did not fill ("at the speed of sound", "a plane wing": a small model often
        # leaves them out; 6 Dec 2026 walk-through)
        wanted = [p for p in rules.proposals if (p.field in refused or p.field in reader.plain) and p.field not in have]
        if not wanted:
            return set()
        again = review_proposals(state.context, wanted, from_model=False, text=text)
        # a traced value equal to the current one counts too ("twice the speed of sound" = the default Mach 2: the
        # model's Mach 2 was refused and the speed asked again; walk-through 7 Dec 2026)
        same = [n for n in again.unchanged if n not in checked.unchanged]
        checked.unchanged = list(checked.unchanged) + same
        rescued = {r.name for r in again.rows} | set(same)
        intent.traced = {pr.field: pr.reason for pr in wanted if pr.field in rescued}   # the rules' own trace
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

    def _topic(self, text, given) -> set:
        """A plain topic of the first message (plain_words.topic): "a shock wave" -> a 10 deg wedge at Mach 2; a
        spaceship coming back -> the capsule at Mach 6 with the note that this version has no high-temperature gas
        effects. Only inputs the text did not give; each a rule's suggestion on the plan card ("rule", reason), never
        "from your text". Returns the inputs set."""
        from aeroflowsim.assistant.plain_words import topic
        p = self.project
        if p is None or "shape" not in {q.name for q in p.case.parameters()}:
            return set()
        shape = p.values.get("shape") if "shape" in given else None
        found = topic(text, shape, has_speed="mach" in given)
        if found is None:
            return set()
        inputs = {k: v for k, v in found["inputs"].items() if k not in given}
        if "shape" not in given and found["shape"] != p.values.get("shape"):
            inputs = {"shape": found["shape"], **inputs}
        elif "shape" not in given:
            self.sources["shape"] = ("rule", found["reason"] or "from your words")
        if inputs:
            for k in inputs:
                self.sources[k] = ("rule", found["reason"] or "from your words")
            self.host.apply_inputs(inputs, "Chat: " + (found["reason"] or "your words"))
        self.topic_note = found["note"]
        if found["reason"] and "oblique-shock" in found["reason"] and p.values.get("shape") == "Wedge":
            self.topic_after = self._shock_words()
            self.topic_note = (self.topic_note + " " + self.topic_after).strip()
        return set(inputs) | ({"shape"} if "shape" not in given else set())

    def _shock_words(self) -> str:
        """The shock named in plain words, with the angle oblique-shock theory gives for this wedge and Mach number."""
        import math
        from aeroflowsim.gasdynamics import oblique_shock_angle
        from aeroflowsim.gases.library import gas_model
        p = self.project
        mach, angle = float(p.values.get("mach", 2.0)), float(p.values.get("wedge.half_angle", 10.0))
        try:
            gamma = float(gas_model(p.values.get("gas") or "air").gamma(float(p.values.get("T_inf", 288.15))))
            beta = math.degrees(oblique_shock_angle(mach, math.radians(angle), gamma))
        except (ValueError, TypeError, AttributeError):
            return ("The shock wave is the straight line where the pressure jumps, starting at the wedge's tip; ask "
                    "\"show me the pressure\" after the run to see it.")
        return (f"The shock wave is the straight line where the pressure jumps, starting at the wedge's tip at about "
                f"{beta:.0f} deg to the flow (oblique-shock theory for a {angle:g} deg wedge at Mach {mach:g}); ask "
                "\"show me the pressure\" after the run to see it.")

    def _moves(self) -> str:
        """"go" for a car (it drives), "fly" for everything else."""
        from aeroflowsim.assistant.plain_words import CAR_WORDS
        car = (self.family or {}).get("name") == "car" or bool(CAR_WORDS.search(self.first_text or ""))
        return "go" if car else "fly"

    def _speed_choices(self):
        """The plain speed buttons: the text's own hint first ("Model rocket (about 100 m/s)"), then Mach 1 and 2."""
        from aeroflowsim.assistant.plain_words import SPEED_OPTIONS, sound_speed, speed_hint
        p = self.project
        gas = p.values.get("gas") if isinstance(p.values.get("gas"), str) else "air"
        T = p.values.get("T_inf") if isinstance(p.values.get("T_inf"), (int, float)) else 288.15
        options = []
        hint = speed_hint(self.first_text or "")
        offered = SPEED_OPTIONS
        if self.family is not None:
            from aeroflowsim.chat.families import by_name
            family = by_name(self.family["name"])
            hint = family.speed or hint
            offered = family.speeds or SPEED_OPTIONS        # a car: road speeds, never "the speed of sound"
        for label, mach, speed in ([hint] if hint else []) + list(offered):
            value = mach if mach is not None else round(speed / sound_speed(gas, T), 4)
            if all(abs(o[1] - value) > 1e-9 for o in options):
                options.append((label, value))
        return [action(label, "fill", values={"mach": value}, how=label) for label, value in options]

    def _ask_missing(self, given):
        """Ask the key inputs the first message did not give (buttons for gases and choices, a form for numbers). A
        missing speed is asked in plain words: "How fast does it fly?" with buttons and a box for "300 km/h"."""
        p = self.project
        keys = [q for q in cat.key_inputs(p.case, p.values) if q.name not in given
                and self.sources.get(q.name, ("",))[0] not in ("chosen", "rule")]   # a pick or a rule: decided
        asked = self.catalogue[p.case.name].ask if p.case.name in self.catalogue else None
        if asked is not None:       # only what is truly missing (chat.toml "ask"); the rest: defaults on the plan card
            keys = [q for q in keys if q.name in asked]
        if not keys:
            self._plan()
            return
        speed = any(q.name == "mach" for q in keys)
        keys = [q for q in keys if q.name != "mach"]
        if speed and not keys:                          # only the speed is missing: one plain question
            self._add(Message("app", "question", {
                "text": f"How fast does it {self._moves()}? (or type a speed: 300 km/h, 90 m/s, 200 mph, Mach 1.5)",
                "choices": [], "form": [{"key": "speed", "label": "Type a speed", "unit": "", "value": ""}],
                "chips": self._speed_choices() + [action("Use this speed", "fill", form=True)]}))
            return
        chips, form = [], []
        if speed:
            chips.append({"key": "mach", "label": f"How fast does it {self._moves()}?", "current": "",
                          "options": self._speed_choices()})
            form.append({"key": "speed", "label": "Or type a speed", "unit": "", "value": ""})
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
            "text": "Your text does not give these; please check them (the values shown are the template's defaults):",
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
            project = self.host.create_project(str(t.case.folder), plan_name(t.case, self.pending_text or "", t.title))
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
            self._wall_layers()
            self._plan()
        elif name == "run":
            self._run(bool(args.get("fresh")), confirmed=bool(args.get("confirmed")))
        elif name == "auto_check":
            self.auto_check = bool(args.get("on"))
            self.say("Automatic mesh checks are " + ("on" if self.auto_check else "off") + " in this chat"
                     + ("" if self.auto_check else " (the trust card keeps its \"Run a finer mesh\" button)") + ".",
                     actions=[action("Turn " + ("off" if self.auto_check else "on") + " automatic mesh checks",
                                     "auto_check", on=not self.auto_check)])
        elif name == "series_continue":
            self._series_next(start=True)
        elif name == "wall_layers":
            self._wall_layers(force=True)
            self._plan(note="Re-mesh with inflation layers for y+ about 1 (the smart rule's first-layer height). "
                            + self._kept_note(same_mesh=False))
        elif name == "post":
            self._post(args)
        elif name == "explain":
            self._explain(str(args.get("text", "")))
        elif name == "attach":
            self._attach(args.get("path", ""))
        elif name == "tag_type":
            self._tag_type(args.get("tag"), args.get("type"))
        elif name == "tags_done":
            self._tags_done()
        elif name == "enclosure":
            self._enclosure(args.get("kind"))
        elif name == "edge_type":
            self._edge_type(args.get("edge"), args.get("type"))
        elif name == "edges_done":
            self._edges_done()
        elif name == "use_family":
            self._use_family(int(args.get("k", 0)))
        elif name == "family_more":
            self._family(self.family["text"], None, more=True)
        elif name == "family_adjust":
            self._family_adjust(args.get("what"), float(args.get("factor", 1.0)))
        elif name == "road":
            self._road(bool(args.get("on")))
        elif name == "family_sizes":
            self._family_sizes()
        elif name == "draw_free":
            self._draw(args.get("text") or (self.family or {}).get("text") or self.pending_text or "")
        elif name == "use_sketch":
            self._use_sketch(int(args.get("k", 0)))
        elif name == "draw_again":
            if self.drawing is not None or self.pending_text:
                self._draw(self.drawing["text"] if self.drawing else self.pending_text, refine="try again")
        elif name == "stop":
            self.host.stop()
        elif name == "cancel":
            self.host.cancel()
        elif name == "workbench":
            self.host.show_workbench(args.get("step"))
        elif name == "result":
            self._answer(args.get("kind", "numbers"), args.get("field"), args.get("numbers") or [],
                         args.get("snapshot"))
        elif name == "say":                         # a "Why?" button: its explanation, with its own buttons
            self.say(str(args.get("text", "")), actions=list(args.get("then") or []))
        elif name == "new_chat":
            self.host.new_chat(args.get("text", ""), path=args.get("path"))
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
        typed = str(texts.pop("speed", "") or "").strip() if isinstance(texts, dict) else ""
        speed_reason = ""
        if typed and "mach" in params:                 # "300 km/h", "90 m/s", "Mach 1.5", "twice the speed of sound"
            from aeroflowsim.assistant.plain_words import typed_speed
            gas = p.values.get("gas") if isinstance(p.values.get("gas"), str) else "air"
            T = p.values.get("T_inf") if isinstance(p.values.get("T_inf"), (int, float)) else 288.15
            found = typed_speed(typed, gas, T)
            if found is None:
                self.say(f'"{typed}" is not a speed I can read: type e.g. 300 km/h, 90 m/s, 200 mph or Mach 1.5.',
                         level="warning")
                return
            new["mach"], speed_reason = found
        elif "mach" in values and "mach" not in new:
            pass
        if "speed" in texts:
            texts.pop("speed")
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
        if speed_reason:
            self.sources["mach"] = ("text", speed_reason)
        changed = {k: v for k, v in new.items() if k in params and p.values.get(k) != v}
        if changed:
            self.host.apply_inputs(changed, "Chat: your choice")
            self._wall_layers()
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

    def _wall_layers(self, force=False):
        """A viscous flow model needs a mesh that resolves the wall: apply the smart rule's inflation layers (first
        cell for y+ about 1) with the model, as rows of the plan card. force: also when layers are already on (the
        trust panel's "Re-mesh for y+ about 1" button). Returns the applied inputs."""
        from aeroflowsim.smart_rules import wall_layers
        p = self.project
        if p is None:
            return {}
        params = p.params()
        if params.get("inflation") and not force:
            return {}
        inputs, reason = wall_layers(p.case, params)
        changed = {k: v for k, v in inputs.items() if p.values.get(k) != v}
        if changed:
            for k in inputs:
                self.sources[k] = ("rule", reason)
            self.host.apply_inputs(changed, "Chat: wall layers for the viscous model")
        return changed

    def _plan(self, note=""):
        p = self.project
        data = build_plan(p, self.sources, self.host.units)
        data["sources"] = {k: list(v) for k, v in self.sources.items()}
        data["note"] = " ".join(x for x in (self.topic_note, note) if x)
        est = data["estimate"]
        series = self.series if self.series is not None and not self.series.get("runs") else None
        if series is not None and p.values.get(series["field"]) != series["values"][0]:
            series = None                               # the input was changed since: no longer this series
            self.series = None
        if series is not None:
            count = len(series["values"])
            data["series"] = {k: series[k] for k in ("field", "label", "values", "texts")}
            data["series"].update(index=0, runs=[])
            data["series_text"] = (f"{count} runs (say \"in N steps\" for another number): " if series.get("ranged") else
                                   f"{count} runs: ") + (", ".join(series_item(series['label'], t)
                                                                   for t in series["texts"])
                                   + ". One run after another on the same project; each is kept for comparison.")
            # the smart rules for EVERY run of the series (a strong-shock start for Mach 3 is not needed at Mach 1)
            from aeroflowsim.chat.plan import plan_suggestions
            titles = {x["title"] for x in data["suggestions"]}
            for value, text in zip(series["values"][1:], series["texts"][1:]):
                for extra in plan_suggestions(p, {series["field"]: value}, prefix=f"For {series_item(series['label'], text)}: "):
                    if extra["title"] not in titles:
                        titles.add(extra["title"])
                        data["suggestions"].append(extra)
        count = len(series["values"]) if series is not None else 1
        model = p.values.get("flow_model") or ("quasi-1D" if est.get("cells") and not getattr(p.case.schema, "euler_solver",
                                                                                            False) else "")
        minutes = est.get("minutes_at_most")
        checked = self.auto_check and count == 1 and not self.finer_pending and self._check_applies()
        typical = est.get("typical_s")
        if typical is not None:
            # the coarser check run has about half the cells: about half the time again
            typical = count * typical * (1.5 if checked else 1.0)
            when = "usually " + duration_text(typical)
            data["typical_s"] = typical
            run_label = (f"Run {count} runs" if count > 1 else "Run") + f" ({duration_text(typical)})"
        else:
            when = "time known after meshing"
            run_label = f"Run {count} runs" if count > 1 else "Run"
        data["summary"] = ", ".join(x for x in (f"{count} run{'s' if count > 1 else ''}", model, when) if x)
        if checked:
            data["summary"] += ", with the automatic mesh check"
        if minutes is not None:
            data["upper_bound"] = (f"At most {duration_text(60 * count * minutes).replace('about ', '')} if "
                                   f"{'they do' if count > 1 else 'it does'} not converge (every iteration up to the "
                                   "maximum).")
        from aeroflowsim.chat.plan import cost_limits
        limit_minutes, _share = cost_limits()
        costly = bool(est.get("costly")) or bool(minutes and count > 1 and est.get("dim") == 3
                                                  and count * minutes > limit_minutes)
        if costly:
            data["cost_warning"] = est.get("cost_text") or (
                f"The {count} runs together may take up to {count * minutes:.0f} min (your limit: {limit_minutes:g} "
                "min). Run asks once more.")
        self.plan_costly = costly
        data["actions"] = ([action(run_label, "run")] if p.case.has_solver and not data["problems"] else []) + [
            action("Edit", "edit"), action("Open in workbench", "workbench", step="setup")]
        self.last_values = data["values"]
        self.plan_values = data["values"]
        if self.unused_all:
            # the model's refused proposals: only those for inputs on this card (or about the template) are listed
            shown = {r["key"] for r in data.get("rows", [])}
            data["unused"] = list(dict.fromkeys(n for f, n in self.unused if f is None or f in shown))
            data["unused_all"] = list(dict.fromkeys(self.unused_all))      # everything, for chat.jsonl
            self.unused, self.unused_all = [], []
        self._add(Message("app", "plan", data))

    def _run(self, fresh=False, confirmed=False):
        p = self.project
        if p is None:
            self._help()
            return
        if self.host.busy():
            self.say("A job is already running (meshing or solving); wait for it or stop it.",
                     actions=[action("Stop", "stop")])
            return
        from aeroflowsim.api import _plain
        from aeroflowsim.chat.plan import blocking_problems
        if self.plan_values is not None and _plain(dict(p.values)) != self.plan_values and not self.running \
                and not (self.series or {}).get("active"):
            # What runs is exactly what the user saw on the last plan card: anything changed since (workbench, an
            # earlier card's button) gets a new card first.
            self.say("The inputs changed since the last plan. Here is the plan with the current inputs:", level="warning")
            self._plan()
            return
        if self.plan_costly and not confirmed and not (self.series or {}).get("active"):
            last = next((m.data for m in reversed(self.messages) if m.kind == "plan"), {})
            self.say((last.get("cost_warning") or "This run is above your time or memory limit.")
                     + " Run it anyway?", level="warning",
                     actions=[action("Run anyway", "run", fresh=fresh, confirmed=True), action("Edit", "edit")])
            return
        problems = blocking_problems(p)
        if problems:
            self.say("Fix these first: " + "; ".join(f"{k}: {m}" for k, m in problems.items()),
                     level="error", actions=[action("Edit", "edit"), action("Open in workbench", "workbench",
                                                                            step="geometry")])
            return
        payload = p.load_results()
        if payload is not None and (payload["result"].info or {}).get("status") == "diverged":
            fresh = True                    # never carry on from a diverged state: start again from the free stream
        if self.series is not None and not self.series.get("active") and not self.series.get("runs") \
                and p.values.get(self.series["field"]) == self.series["values"][0]:
            self.series.update(active=True, index=0, runs=[])
            fresh = True
        finer, self.finer_pending = self.finer_pending, False
        in_series = self.series is not None and self.series.get("active")
        self.continuing = None if fresh else self._continuation(payload)
        if self.continuing is not None:
            # "Continue the run": carry on from the stopped flow on the same mesh, as the workbench's Run does. Never a
            # new mesh check (the stopped run's own check, if it had one, is compared when this run has converged).
            self.checking, self.check_waiting = self.check_waiting, None
            c = self.continuing
            self.say(f"Continuing run {c['run']} from iteration {c['from']:,} (the same mesh and inputs; no new mesh "
                     "check).")
            self._launch(False, check=False)
            return
        self.check_waiting = None
        self._launch(fresh, check=not finer and not in_series)          # (with the automatic mesh check: a coarser mesh first; not for
                                                      # "Run a finer mesh", which is a mesh study of its own)

    def _continuation(self, payload):
        """{"from": iterations done, "run": its number} when Run carries on from a stopped (or maximum-iterations)
        result on the current mesh, else None (then Run starts from the free stream)."""
        p = self.project
        if payload is None or (payload["result"].info or {}).get("status") not in ("stopped", "max_iterations"):
            return None
        try:
            path, done = p.continuation(p.load_mesh(), payload)
        except (OSError, ValueError, KeyError):
            return None
        if path is None or not done:
            return None
        last = next((r for r in reversed(self.runs) if not r.get("check")), None)
        number = last["run"] if last is not None and last.get("status") in ("stopped", "max_iterations")             and int(last.get("iterations") or 0) == int(done) else None
        return {"from": int(done), "run": number}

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
                self.say(f"Meshing failed: {task.error}. Nothing was run and your inputs are kept. Try Edit (for "
                         "example a coarser mesh), or look at the geometry in the workbench.", level="error",
                         actions=[action("Edit", "edit"), action("Open in workbench", "workbench", step="mesh")])
            return self._since(n0)
        self._end_progress()
        self.last_elapsed = float(getattr(task, "elapsed_s", 0.0) or 0.0)   # the job's own time (a 1D run stores none)
        series = self.series if self.series is not None and self.series.get("active") else None
        if status != "finished" and series is not None:
            series["active"] = False                    # Stop / Cancel / a failure ends the series here
        if status != "finished" and self.checking is not None:   # Cancel / a failure during the mesh check
            if self.checking.get("stage") == "coarse":
                self.host.apply_inputs(self.checking["before"], "Chat: back to the plan's mesh")
                from aeroflowsim.api import _plain
                self.plan_values = self.last_values = _plain(dict(self.project.values))
            self.checking = None
        if status == "finished":
            outcome = self._finished()
            if outcome in ("retrying", "checking"):
                return self._since(n0)                  # self-repair / the mesh check: one more run, then on
            if series is not None:
                if self.runs and self.runs[-1].get("status") == "stopped":     # Stop on a 2D run keeps its flow
                    series["active"] = False
                    self._series_ended(series)
                else:
                    self._series_next()
        elif status == "stopped":
            self.say("Stopped. A 1D run keeps no partial result; the previous result (if any) is unchanged.",
                     actions=[action("Run again", "run")])
        elif status == "cancelled":
            self.say("Cancelled. Nothing new was saved; the previous result (if any) is unchanged.",
                     actions=[action("Run again", "run")])
        else:
            self.say(f"The run failed: {task.error}. Your inputs and earlier results are kept. Press Run again, or "
                     "Edit to change an input.", level="error",
                     actions=[action("Run again", "run"), action("Edit", "edit"),
                              action("Open in workbench", "workbench", step="run")])
        if status != "finished" and series is not None:
            self._series_ended(series)
        return self._since(n0)

    def _series_ended(self, series):
        """Stop / Cancel / a failure ended a series: say what did not run, offer to carry on."""
        done = [r for r in self.runs if r["run"] in series.get("runs", []) and r.get("status") == "converged"]
        left = series["texts"][len(series.get("runs", [])):]
        stopped = "" if len(done) == len(series.get("runs", [])) else " (the last one was stopped before converging)"
        self.say(f"The series ended after {len(series.get('runs', []))} of {len(series['values'])} runs{stopped}. "
                 f"Not run: {series['label']} " + ", ".join(left) + ".", level="warning",
                 actions=[action("Continue the series", "series_continue")]
                 + ([action("Compare the runs so far", "result", kind="series")] if series.get("runs") else []))

    # ------------------------------------------------------------------------------ series

    def _series_next(self, start=False):
        """After a run of a series: the next value (applied, then run once the job has fully ended), or the series
        answer when all ran. start: "Continue the series" after a stop (the next value not run yet)."""
        series = self.series
        if series is None:
            return
        done = len(series.get("runs", []))
        if done >= len(series["values"]):
            self._series_answer()
            return
        if self.host.busy():
            self.say("A job is already running (meshing or solving); wait for it or stop it.",
                     actions=[action("Stop", "stop")])
            return
        value = series["values"][done]
        self.sources[series["field"]] = ("text", f"series run {done + 1} of {len(series['values'])}")
        if self.project.values.get(series["field"]) != value:
            self.host.apply_inputs({series["field"]: value}, f"Chat: series {series['label']} {series['texts'][done]}")
        from aeroflowsim.api import _plain
        self.plan_values = self.last_values = _plain(dict(self.project.values))
        series["active"] = True
        if start or done:
            self.say(f"Series run {done + 1} of {len(series['values'])}: "
                     f"{series_item(series['label'], series['texts'][done])}.")

        def go():
            self._launch(True, check=False)             # every run of a series starts from the free stream (a
                                                        # series compares values; its runs have no automatic check)
        self.host.later(go)

    def _series_answer(self, series=None):
        """The series' answer: a table of the key numbers of every run, then a picture per run (framed on the body)."""
        series = series or self.series
        if series is None:
            return
        by_run = {r["run"]: r for r in self.runs}
        records = [by_run[n] for n in series.get("runs", []) if n in by_run]
        if not records:
            return
        data = answers.series_table(records, series, self.host.units, (self.asked or {}).get("numbers") or [])
        plot = answers.series_points(records, series, data, self.host.units)
        values = list(series["values"])
        chips = []
        if len(values) >= 2 and all(isinstance(v, (int, float)) for v in values) and len(records) == len(values):
            nxt = values[-1] + (values[-1] - values[-2])     # one more step of the same size: "Mach 3 too"
            q = next((x for x in self.project.case.parameters() if x.name == series["field"]), None)
            if q is not None and (q.max is None or nxt <= q.max) and (q.min is None or nxt >= q.min):
                text, unit = value_text(q, nxt, self.host.units)
                chips.append(action(series_item(series['label'], f"{text} {unit}".strip()) + " too", "fill",
                                    values={series["field"]: float(nxt) if not q.is_integer else int(nxt)}))
        if "wall" in answers.available_pictures(self.project, records[-1].get("snapshot")):
            chips.append(action("Show Cp on the wall", "result", kind="wall", snapshot=records[-1].get("snapshot")))
        if records[-1].get("dim", 1) > 1:
            chips.append(action("Streamlines", "send", text="streamlines"))
        chips += [action("Finer mesh", "result", kind="finer_mesh"), action("Can you trust it?", "result", kind="trust")]
        data["actions"] = chips
        self._add(Message("app", "series", data))
        if plot is not None:                        # the asked (or first key) number against the swept input
            self._add(Message("app", "picture", {"kind": "xy", **plot, "actions": []}))
        kind = (self.asked or {}).get("kind")
        field = (self.asked or {}).get("field")
        if kind not in answers.PICTURE_KINDS:
            kind, field = "contour", None
        for r in records:
            if kind in answers.available_pictures(self.project, r.get("snapshot")):
                self._picture(kind, field or ("M" if kind == "contour" else None), r)
        if len(records) == len(series["values"]):
            self.series = None
            self.asked = None
        else:
            series["active"] = False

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
        coarse_check = self.checking is not None and self.checking.get("stage") == "coarse"
        if coarse_check:            # the automatic mesh check's run: no run number of the user's, no snapshot
            number = CHECK_RUN_BASE + sum(1 for r in self.runs if r.get("check")) + 1
            snapshot = None
        else:                       # the user's runs are 1, 2, 3, ... whatever checks ran between them
            number = sum(1 for r in self.runs if not r.get("check")) + 1
            snapshot = f"{answers.SNAPSHOT_PREFIX}{number}"
            try:
                save_snapshot(p, snapshot, overwrite=True)
            except (OSError, ValueError):
                snapshot = None
        record = answers.run_record(p, payload, number, snapshot)
        record["mesh_inputs"] = [q.name for q in p.case.parameters() if q.step == "mesh"]
        if record.get("run_s") is None and getattr(self, "last_elapsed", 0.0):
            record["run_s"] = round(self.last_elapsed, 3)
        from aeroflowsim.chat.trust import settling
        settled = settling(payload["result"], (self.asked or {}).get("numbers") or [])
        if settled is not None:
            record["settling"] = settled                # has the answer settled? (the result card's first line)
        orders = next((c.value for c in payload.get("checks", []) if c.name == "Convergence" and c.value is not None),
                      None)
        if orders is not None:
            record["residual_orders"] = round(float(orders), 2)
        if self.continuing is not None and not coarse_check:
            record["continued_from"] = dict(self.continuing)    # "continued from iteration 300 of run 1"
            self.continuing = None
        if self.checking is not None and self.checking.get("stage") == "coarse":
            return self._coarse_done(payload, record)   # the automatic mesh check's coarser run
        if self.repair is not None:                     # this run is the self-repair's retry
            record["repair"] = dict(self.repair)
            self.repair = None
        elif record["status"] == "diverged" and self.self_repair and self._retry(payload, record):
            return "retrying"
        series = self.series if self.series is not None and self.series.get("active") else None
        if series is not None:
            k = len(series.get("runs", []))
            record["series"] = {"field": series["field"], "label": series["label"],
                                "text": series["texts"][k] if k < len(series["texts"]) else ""}
            series.setdefault("runs", []).append(number)
        mesh = p.load_mesh()
        record["dim"] = int(getattr(mesh, "dim", 1))
        asked = (self.asked or {}).get("numbers") or []
        trust = self._trust_data(payload, asked, self.runs + [record], run=number)
        self._result(record, asked, new=True, marks=trust["marks"])
        if self.checking is not None and self.checking.get("stage") == "main":
            self._check_note(record)                    # the coarser mesh's number next to this one
        if self.topic_after and record.get("status") == "converged":
            self.say(self.topic_after, actions=[action("Show the pressure", "result", kind="contour", field="p")])
            self.topic_after = ""
        if series is None or len(series["runs"]) >= len(series["values"]):
            self._add(Message("app", "trust", trust))   # a series: once, for its last run (each run has its ticks)
        if series is not None:
            return                                      # pictures and the comparison come with the series answer
        kind = (self.asked or {}).get("kind")
        if kind in answers.PICTURE_KINDS:
            self._picture(kind, (self.asked or {}).get("field"), record)
        self.asked = None

    def _check_applies(self) -> bool:
        """The automatic mesh check runs when its coarser run is quick: 1D and 2D Euler runs (seconds), or any 2D run
        whose last run in this chat took under 3 x AUTO_CHECK_SECONDS (the coarser mesh has about a third of the
        cells). 3D and the slow viscous runs keep the "Run a finer mesh" button."""
        from aeroflowsim.chat.plan import template_dim
        p = self.project
        if not self.auto_check or p is None or template_dim(p.case) == 3:
            return False
        last = next((float(r["run_s"]) for r in reversed(self.runs) if r.get("run_s") and not r.get("check")), None)
        if last is not None:
            return last / 3.0 < AUTO_CHECK_SECONDS
        return p.values.get("flow_model", "Euler") == "Euler"

    def _launch(self, fresh, check=True):
        """Start the run of the plan; with the automatic mesh check, first the same case on the next COARSER mesh
        (coarser_mesh_inputs: sizes x 2, half the cells or one preset coarser), then the plan's own mesh. The
        difference is a conservative estimate of the plan mesh's own error, and the project ends on the plan's mesh
        (its result is current, as the card showed)."""
        p = self.project
        changes, text = coarser_mesh_inputs(p.case, p.values) if check and self._check_applies() else ({}, "")
        if changes and self.checking is None:
            from aeroflowsim.api import _plain
            asked = (self.asked or {}).get("numbers") or []
            self.checking = _plain({"stage": "coarse", "before": {k: p.values.get(k) for k in changes}, "text": text,
                                    "asked": list(asked), "fresh": bool(fresh)})
            self.host.apply_inputs(changes, "Chat: automatic mesh check (a coarser mesh)")
            self.plan_values = self.last_values = _plain(dict(p.values))
            self._start_progress()
            if self.progress is not None:
                self.progress.data["stage"] = "Mesh check (a coarser mesh first)"
            error = self.host.start_run(True)
        else:
            self._start_progress()
            error = self.host.start_run(fresh)
        if error:
            self._end_progress()
            if self.checking is not None:
                if self.checking.get("stage") == "coarse":
                    self.host.apply_inputs(self.checking["before"], "Chat: back to the plan's mesh")
                self.checking = None
            self.continuing = None
            if self.series is not None and self.series.get("active"):
                self.series["active"] = False           # a series stops here; the user can carry it on
                self.say(error, level="error", actions=[action("Continue the series", "series_continue")])
            else:
                self.say(error, level="error", actions=[action("Open in workbench", "workbench", step="run")])

    def _coarse_done(self, payload, record):
        """The coarser check run finished: its record is kept (a hidden result message: the trust card's mesh study uses
        it, also after reopening), back to the plan's mesh, then the plan's own run."""
        check = self.checking
        record["check"] = True
        if record.get("status") == "stopped":             # Stop means stop: the plan's own run does not start
            self.checking = None
            self.host.apply_inputs(check["before"], "Chat: back to the plan's mesh")
            from aeroflowsim.api import _plain
            self.plan_values = self.last_values = _plain(dict(self.project.values))
            self.say(f"Stopped during the automatic mesh check (the coarser mesh, iteration {record['iterations']:,}). "
                     "The plan's own run has not started; the inputs are back on the plan's mesh.",
                     actions=[action("Run", "run"), action("Turn off automatic mesh checks", "auto_check", on=False)])
            return "stopped"
        self._add(Message("app", "result", {"record": record, "asked": check["asked"], "new": True, "check": True,
                                            "values": record["inputs"], "actions": [], "marks": {}}))
        self.host.apply_inputs(check["before"], "Chat: back to the plan's mesh")
        from aeroflowsim.api import _plain
        self.plan_values = self.last_values = _plain(dict(self.project.values))
        self.checking = {**check, "stage": "main", "coarse": record["run"]}

        def go():
            self._start_progress()
            error = self.host.start_run(True)
            if error:
                self._end_progress()
                self.checking = None
                self.say(error, level="error")
        self.host.later(go)
        return "checking"

    def _check_note(self, record):
        """After the plan's run: its number next to the coarser mesh's, in words, under the result card."""
        from aeroflowsim.chat.trust import mesh_study
        check = self.checking
        self.checking = None
        coarse = next((r for r in self.runs if r["run"] == check.get("coarse")), None)
        if coarse is not None and record.get("status") in ("stopped", "max_iterations"):
            self.check_waiting = check                  # compared once "Continue the run" has converged
            return
        if coarse is None or record.get("status") != "converged":
            return
        study = mesh_study([coarse, record], check["asked"])
        if study.get("change_percent") is None:
            self.say("Mesh check: the coarser mesh gave no number to compare (it did not converge or the number is "
                     "zero).", actions=[action("Turn off automatic mesh checks", "auto_check", on=False)])
            return
        a, b = (answers.readable(v, study["unit"], 4, prefs=self.host.units) for v in study["values"])
        unit = "" if b[1] in ("", "-") else f" {b[1]}"
        change = study["change_percent"]
        why = (f"The same case ran first by itself on a coarser mesh ({study['cells'][0]:,} cells instead of "
               f"{study['cells'][1]:,}). {study['number']} changed by {change:.2g} % between the two meshes. The error "
               "of the finer mesh is smaller than that change once the meshes are fine enough, so this mesh is within "
               f"about {change:.2g} % of a mesh-independent value (a conservative estimate). Green on the trust card "
               "needs at most 1 %.")
        self.say(f"Mesh check: {study['number']} {b[0]}{unit}; on a coarser mesh {a[0]}{unit} ({change:.2g} %).",
                 actions=[action("Why?", "say", text=why,
                                 then=[action("Turn off automatic mesh checks", "auto_check", on=False)])])

    def _retry(self, payload, record) -> bool:
        """Self-repair: a diverged chat run is run again ONCE, from the free stream, with the smart rule's first fix
        for that failure (smart_rules.diagnose: update limit 0.2 for an implicit run without one, else a lower CFL or
        a first-order start). The change is a normal input change (project.yaml, undo), shown on the retry's result
        card and as a tip of its trust card. Returns False when there is no fix to try."""
        from aeroflowsim.smart_rules import diagnose
        p = self.project
        params = payload.get("params") or p.params()
        fix = next((s for s in diagnose(p.case, params, payload["result"]) if s.kind == "input" and s.inputs), None)
        if fix is None:
            return False
        from aeroflowsim.api import _plain
        before = {k: p.values.get(k) for k in fix.inputs}
        self.repair = _plain({"iteration": int(record["iterations"]), "title": fix.title, "text": fix.text,
                              "reason": fix.reason, "inputs": dict(fix.inputs), "before": before})
        for k in fix.inputs:
            self.sources[k] = ("rule", f"self-repair: {fix.reason}")
        self.host.apply_inputs(dict(fix.inputs), f"Chat: self-repair ({fix.title})")
        self.plan_values = self.last_values = _plain(dict(p.values))
        self.say(f"The first try diverged at iteration {record['iterations']:,}. Running it once more from the free "
                 f"stream with {fix.title.lower()}: {fix.text} ({fix.reason})", level="warning")

        def go():
            self._start_progress()
            error = self.host.start_run(True)
            if error:
                self._end_progress()
                self.repair = None
                self.say(error, level="error", actions=[action("Open in workbench", "workbench", step="run")])
        self.host.later(go)
        return True

    def _result(self, record, asked=(), new=False, marks=None):
        p = self.project
        if marks is None:                               # the ticks of this run's trust card, if it had one
            marks = next((m.data.get("marks") for m in reversed(self.messages) if m.kind == "trust"
                          and m.data.get("run") == record.get("run") and m.data.get("marks")), None)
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
        if status != "diverged":                       # what people usually want next
            if record.get("dim", 1) > 1 and "contour" in answers.available_pictures(p, snap):
                actions.append(action("Streamlines", "send", text="streamlines"))
            actions.append(action("Finer mesh", "result", kind="finer_mesh"))
        actions += [action("Can you trust it?", "result", kind="trust"), action("Compare runs", "result", kind="compare"),
                    action("Report", "result", kind="report"), action("Open in workbench", "workbench", step="results")]
        self.last_values = record["inputs"]
        self._add(Message("app", "result", {"record": record, "asked": list(asked), "new": new,
                                            "values": record["inputs"], "actions": actions, "marks": marks or {}}))

    def _trust_data(self, payload, asked=(), records=None, run=None) -> dict:
        from aeroflowsim.api import _plain
        from aeroflowsim.chat.trust import trust_panel
        records = self.runs if records is None else records
        data = trust_panel(self.project, payload, records, asked, self.host.units)
        last = records[-1] if records else {}
        main = next((r for r in records if r.get("run") == last.get("check_of")), {}) if last.get("check_of") else last
        repair = main.get("repair")                     # the run's own fix (also when its mesh check came after it)
        if repair:                                      # the self-repair's change, as a tip (with its undo)
            data["rows"].append({"level": "info", "title": "Automatic fix",
                                 "short": f"The first try diverged at iteration {repair['iteration']:,}; this run "
                                          f"used {repair['title'].lower()} ({repair['text']}).",
                                 "text": repair["reason"],
                                 "action": action("Undo the automatic fix", "fill", values=repair["before"])})
            if data["level"] in ("ok", "info"):
                tips = sum(1 for r in data["rows"] if r["level"] == "info")
                data["level"] = "info"
                data["headline"] = ("Ready to use: one optional improvement." if tips == 1
                                    else f"Ready to use: {tips} optional improvements.")
        for row in data["rows"]:
            act = row.get("action")
            if act and "args" in act:
                act["args"] = _plain(act["args"])
        data["run"] = run if run is not None else (records[-1]["run"] if records else None)
        return data

    def _trust(self, payload, asked=()):
        self._add(Message("app", "trust", self._trust_data(payload, asked)))

    def _picture(self, kind, name, record=None, scene=None, zoom=None, text=""):
        """A picture card. 2D contours carry the Scene (the Results workspace's own settings) and the zoom, so the
        card, a later "zoom on the nose" or "20 levels", the interactive Results panel and Export all show the same."""
        record = record or self._last_run() or {}
        data = {"kind": kind, "field": name, "snapshot": record.get("snapshot"), "run": record.get("run"),
                "actions": [action("Open in workbench", "workbench", step="results")]}
        if kind == "contour" and record.get("dim", 2) > 1:
            from aeroflowsim.gui.results_logic import Scene
            mesh = self.project.load_mesh() if self.project is not None else None
            if scene is None:
                last = self._last_picture()             # a new field keeps the display settings, as the workbench does
                if last is not None:
                    from aeroflowsim.chat.post_commands import apply
                    scene, zoom = apply(last["scene"], {"field": name or "M"}), zoom or last.get("zoom")
            data["scene"] = scene or Scene(field=name or "M", mirror=bool(getattr(mesh, "axisymmetric", False))).to_dict()
            data["zoom"] = zoom or "body"
            data["text"] = text
            sc = data["scene"]
            ideas = [("Streamlines", "streamlines") if not sc.get("streamlines") else ("No streamlines", "no streamlines"),
                     ("Zoom on the nose", "zoom on the nose") if data["zoom"] != "nose" else ("Whole body", "zoom on the body"),
                     ("Temperature", "show the temperature") if sc.get("field") != "T" else ("Mach number", "show the mach number"),
                     ("20 levels", "20 levels") if not sc.get("contour_lines") else ("Export PNG", "export png")]
            data["actions"] = ([action("Show in the Results panel", "post", show=True)]
                               + [action(label, "send", text=text) for label, text in ideas] + data["actions"])
            self.view = data
        message = self._add(Message("app", "picture", data))
        if kind == "contour" and "scene" in data:
            self.host.post({"scene": data["scene"], "zoom": data["zoom"], "snapshot": data["snapshot"]})
        return message

    def _last_picture(self):
        """The last 2D contour card of this chat (the picture a command like "20 levels" changes)."""
        return next((m.data for m in reversed(self.messages) if m.kind == "picture" and m.data.get("scene")), None)

    def _post(self, args):
        """A post-processing command (chat/post_commands.py) or a button of a picture card."""
        from aeroflowsim.chat import post_commands as post
        p = self.project
        if p is None or p.load_results() is None:
            self.say("There is no result yet. Run it first; then pictures, plots and exports work here.",
                     actions=[action("Show the plan", "plan"), action("Run", "run")])
            return
        last = self._last_picture()
        if args.get("show"):
            if last is None:
                self._picture("contour", "M")
            else:
                self.host.post({"scene": last["scene"], "zoom": last.get("zoom", "body"), "snapshot": last["snapshot"],
                                "show": True})
            return
        cmd = args.get("command") or {}
        if cmd.get("export"):
            kind = cmd["export"]
            try:
                if kind == "report":
                    paths = answers.report(p, self.host.units)
                elif kind == "png":
                    paths = [answers.export_picture(p, last or {"kind": "contour", "field": "M"}, self.host.units)]
                else:
                    paths = [answers.export(p, kind)]
            except (ValueError, OSError) as error:
                self.say(str(error), level="error")
                return
            texts = {"csv": "Exported (CSV, cell values)", "vtu": "Exported for ParaView (VTU)",
                     "tecplot": "Exported for Tecplot (ASCII .dat)", "png": "Picture saved (PNG)",
                     "report": "Report written (HTML)"}
            self._add(Message("app", "file", {"text": texts[kind], "paths": [str(x) for x in paths],
                                              "actions": [action("Open", "open", path=str(paths[0])),
                                                          action("Show folder", "open", path=str(paths[0].parent))]}))
            return
        if cmd.get("plot"):
            self._answer(cmd["plot"], cmd.get("field"))
            return
        if cmd.get("tab"):
            error = self.host.post({"tab": cmd["tab"]})
            self.say(error or f"The {cmd['tab']} tab of the Results panel is open (the same tools as the workbench's "
                              "Results step).", level="warning" if error else "info")
            return
        changes = {k: v for k, v in cmd.items() if k not in ("probe",)}
        if not changes:
            if cmd.get("probe"):
                self.say("Move the mouse over the picture in the Results panel to read the values there; a click "
                         "probes the point (every field), a right-click offers a line probe.",
                         actions=[action("Show in the Results panel", "post", show=True)])
            return
        if last is None:                                # the first picture: an axisymmetric result is mirrored
            from aeroflowsim.gui.results_logic import Scene
            base = Scene(mirror=bool(getattr(p.load_mesh(), "axisymmetric", False))).to_dict()
        else:
            base = last["scene"]
        scene = post.apply(base, changes)
        zoom = changes.get("zoom") or (last or {}).get("zoom") or "body"
        if scene.get("streamlines") and not scene.get("stream_points") and not scene.get("stream_seeds"):
            mesh = p.load_mesh()
            scene["stream_points"] = post.default_seeds(mesh, post.zoom_box(mesh, zoom, scene.get("mirror")),
                                                        max(int(scene.get("stream_n", 30)), 10))
        record = next((r for r in self.runs if r.get("snapshot") == (last or {}).get("snapshot")), None)
        self._picture("contour", scene.get("field"), record, scene, zoom,
                      text=post.describe(changes, answers.FIELD_TITLES))

    # ------------------------------------------------------------------------------ answers

    def _answer(self, kind, name=None, numbers=(), snapshot=None):
        p = self.project
        payload = p.load_results() if p is not None else None
        if kind in ("finer_mesh",):
            self._finer_mesh()
            return
        if kind == "validation":
            from aeroflowsim.chat.trust import validation_details
            rows = validation_details(p.case.name) if p is not None else []
            self._add(Message("app", "validation", {"template": p.case.title if p is not None else "", "cases": rows}))
            return
        if payload is None:
            self.asked = {"numbers": list(numbers), "kind": kind, "field": name}
            self.say("There is no result yet. Run it first; I will show that afterwards.",
                     actions=[action("Show the plan", "plan"), action("Run", "run")])
            return
        runs = self.runs
        record = next((r for r in runs if r.get("snapshot") == snapshot), None) if snapshot else None
        record = record or self._last_run()           # the user's last run, never the mesh check's coarser run
        if record is None:                            # a result made in the workbench, before the chat ran anything
            record = answers.run_record(p, payload, 0, None)
        if kind == "numbers":
            self._result(record, numbers or (self.asked or {}).get("numbers") or [])
        elif kind in answers.PICTURE_KINDS:
            available = answers.available_pictures(p, record.get("snapshot"))
            if kind == "wall" and "wall" not in available and "surface" in available:
                kind = "surface"                                      # 3D: the walls coloured by the field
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
        elif kind == "series":
            last = next((m.data for m in reversed(self.messages) if m.kind == "plan" and m.data.get("series")), None)
            series = self.series or (dict(last["series"], runs=[r["run"] for r in runs if r.get("series")])
                                     if last else None)
            if series is None or not series.get("runs"):
                self.say("There is no series in this chat yet. Ask e.g. \"at Mach 1 and Mach 3\".")
                return
            self._series_answer(series)
        elif kind == "compare":
            runs = [r for r in runs if not r.get("check")]    # the user's runs (not the automatic mesh check's)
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
        self.finer_pending = True                       # its run is the mesh study: no automatic coarser check
        self._plan(note=f"Mesh independence check: {text}. {self._kept_note(same_mesh=False)}".strip())

    def _explain(self, text):
        """A question: about THIS result ("why did it diverge?") -> an explanation from its own numbers, checks and
        rules (chat/explain.py); otherwise the documentation sections that answer it."""
        from aeroflowsim.chat.explain import explain_result, explanation_kind
        kind = explanation_kind(text)
        p = self.project
        payload = p.load_results() if (kind and p is not None) else None
        if payload is not None:
            records = self.runs or [answers.run_record(p, payload, 0, None)]
            data = explain_result(kind, p, payload, records, self.host.units)
            from aeroflowsim.api import _plain
            for a in data["actions"]:
                a["args"] = _plain(a.get("args", {}))
            self._add(Message("app", "explanation", data))
            return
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

    # ------------------------------------------------------------------------------ files (chat/attach.py)

    def _attach(self, path):
        """The user attached (or dropped) a file: their own geometry or mesh, copied into the project."""
        from pathlib import Path
        from aeroflowsim.chat import attach as att
        source = Path(str(path or ""))
        kind = att.kind_of(source)
        if not source.is_file():
            self.say(f"There is no file \"{source.name or path}\" any more. Attach it again.", level="error")
            return
        if kind is None:
            self.say(f"\"{source.name}\" is not a file the chat can use. Attach a mesh ("
                     + ", ".join(att.MESH_SUFFIXES) + ") or a 2D geometry (" + ", ".join(att.GEOMETRY_SUFFIXES) + ").",
                     level="error")
            return
        template = att.template_for(kind)
        p = self.project
        if p is not None and p.case.name != template:
            self.say(f"That is a {kind} file, for \"{self.catalogue[template].title}\". One chat holds one simulation: "
                     "start a new chat with it?", actions=[action("New chat with this file", "new_chat",
                                                                  text="", path=str(source))])
            return
        if p is None:
            text = self.pending_text or ""
            self.pending_text = None
            self.attaching = True
            try:
                t = self.catalogue[template]
                project = self.host.create_project(str(t.case.folder), project_name(text, source.stem))
                self.log = ChatLog(project.folder)
                for m in self.messages:
                    if m.kind != "progress":
                        self.log.append(m)
                self.say(f"New simulation from your file: {t.title}. Saved as the project \"{project.name}\" in "
                         f"{project.folder.parent}.")
            finally:
                self.attaching = False
            self.pending_text = text
        try:
            if kind == "mesh":
                self._attach_mesh(source)
            else:
                self._attach_geometry(source)
        except (ValueError, OSError) as error:
            self.say(f"Could not read \"{source.name}\": {error}. Nothing else was changed.", level="error",
                     actions=[action("Open in workbench", "workbench", step="geometry")])

    def _after_file(self):
        """The file is in and its boundaries are named: read the first message (if any), ask what is missing."""
        text, self.pending_text = self.pending_text, None
        if text:
            self._read(text, first=True)
        else:
            self._ask_missing(set())

    def _attach_mesh(self, source):
        from aeroflowsim.chat import attach as att
        p = self.project
        types = att.mesh_boundaries(source)
        rel = p.import_file(source)
        self.host.apply_inputs({"mesh_file": rel, "boundary_map": att.tag_map_text(types)}, "Chat: attached mesh")
        self._tag_card(types, f"\"{source.name}\" has {len(types)} boundaries. Check the type of each (preset from "
                              "its name where it says what it is):")

    def _tag_card(self, types, text):
        from aeroflowsim.chat import attach as att
        rows = []
        for tag, kind in list(types.items())[:att.MAX_ROWS]:
            rows.append({"key": tag, "label": tag, "current": kind or "?",
                         "options": [action(k, "tag_type", tag=tag, type=k) for k in att.EDGE_TYPES]})
        self._add(Message("app", "question", {"text": text, "choices": rows, "tags": dict(types),
                                              "chips": [action("Use these boundary types", "tags_done")]}))

    def _tags(self):
        card = next((m for m in reversed(self.messages) if m.kind == "question" and "tags" in m.data), None)
        return card

    def _tag_type(self, tag, kind):
        from aeroflowsim.chat import attach as att
        card = self._tags()
        if card is None or tag not in card.data["tags"] or kind not in att.EDGE_TYPES:
            return
        card.data["tags"][tag] = kind
        for row in card.data.get("choices", []):
            if row["key"] == tag:
                row["current"] = kind
        self.host.apply_inputs({"boundary_map": att.tag_map_text(card.data["tags"])}, f"Chat: {tag} is {kind}")

    def _tags_done(self):
        card = self._tags()
        missing = [t for t, k in (card.data["tags"] if card else {}).items() if not k]
        if missing:
            self.say("Give a type to: " + ", ".join(missing) + " (the buttons in its row).", level="warning")
            return
        self._after_file()

    def _attach_geometry(self, source):
        from aeroflowsim.geometry_model.project_import import import_into_workspace
        said = (self.pending_text or "").lower()
        axisymmetric = True if "axisymmetric" in said or "axi-symmetric" in said else None
        out = import_into_workspace(self.project, source, axisymmetric=axisymmetric)
        if out["needs_enclosure"]:
            from aeroflowsim.chat import attach as att
            self._add(Message("app", "question", {
                "text": f"\"{source.name}\" is a closed outline: a body. Which fluid domain around it?",
                "chips": [action(label, "enclosure", kind=kind) for label, kind in att.ENCLOSURES]
                + [action("Open in workbench (draw it yourself)", "workbench", step="geometry")]}))
            return
        self._name_edges_or_go(f"\"{source.name}\" is in (format: {out['format']}).")

    def _enclosure(self, kind):
        from aeroflowsim.geometry_model.project_import import add_enclosure
        try:
            add_enclosure(self.project, kind)
        except ValueError as error:
            self.say(str(error), level="error")
            return
        q = next((q for q in self.project.case.parameters() if q.name == "flow_type"), None)
        if q is not None:
            option = next((o for o in q.options if o.lower().startswith("external")), None)
            if option and self.project.values.get("flow_type") != option:
                self.sources["flow_type"] = ("chosen", "")
                self.host.apply_inputs({"flow_type": option}, "Chat: a body in a free stream")
        self._name_edges_or_go("The fluid domain is added; the far field is named farfield.")

    def _name_edges_or_go(self, text):
        """Edges the workspace could not name get a row of type buttons each (inlet / outlet of a duct); then on."""
        from aeroflowsim.chat import attach as att
        edges = att.unnamed_edges(self.project)
        if not edges:
            problems = [t for lv, t in att.geometry_problems(self.project) if lv == "error"]
            if problems:
                self.say(text + " " + " ".join(problems), level="error",
                         actions=[action("Open in workbench", "workbench", step="geometry")])
                return
            self.say(text + " Every boundary has a name.")
            self._after_file()
            return
        guess = att.guess_edge_types(self.project, [e for e, _w in edges])
        rows = [{"key": e, "label": where, "current": guess.get(e, "?"),
                 "options": [action(k, "edge_type", edge=e, type=k) for k in att.EDGE_TYPES]}
                for e, where in edges[:att.MAX_ROWS]]
        self._add(Message("app", "question", {
            "text": text + f" {len(edges)} boundar{'y' if len(edges) == 1 else 'ies'} could not be named from the "
                           "drawing. Each is preset from where it lies (inlet left, outlet right, axis on y = 0, "
                           "walls elsewhere): change any, then press Use these types."
                           + (" (More in the workbench's Geometry step.)" if len(edges) > att.MAX_ROWS else ""),
            "choices": rows, "edges": dict(guess),
            "chips": [action("Use these types", "edges_done"), action("Open in workbench", "workbench", step="geometry")]}))

    def _edge_type(self, edge, kind):
        """A type button of an edge row: remembered on the card; named when the user presses Use these types."""
        from aeroflowsim.chat import attach as att
        card = next((m for m in reversed(self.messages) if m.kind == "question" and "edges" in m.data), None)
        if card is None or edge not in card.data["edges"] or kind not in att.EDGE_TYPES:
            return
        card.data["edges"][edge] = kind
        for row in card.data.get("choices", []):
            if row["key"] == edge:
                row["current"] = kind

    def _edges_done(self):
        from aeroflowsim.chat import attach as att
        card = next((m for m in reversed(self.messages) if m.kind == "question" and "edges" in m.data), None)
        if card is None:
            return
        try:
            att.name_edges(self.project, card.data["edges"])
        except ValueError as error:
            self.say(str(error), level="error")
            return
        self._name_edges_or_go("The boundaries are named.")

    # ------------------------------------------------------------------------------ draw from words (sketch_form.py)

    def _draw(self, text, refine=None):
        """Three candidate outlines from the description: each a sketch form filled by the brain, checked and built by
        AeroFlowSim (chat/sketch_form.py) before it is shown. Nothing is meshed before the user picks one."""
        from aeroflowsim.chat import sketch_form as sf
        from aeroflowsim.chat.brains import BrainCancelled
        if not getattr(self.brain, "can_draw", False):
            self.say("Drawing from words needs an AI brain (Tools > Set up local AI). Without one: pick a shape from the "
                     "library (\"nose cone\", \"NACA 0012\", \"wedge\" ...), attach your CAD or coordinates file, or "
                     "draw it yourself in the workbench's sketcher.",
                     actions=[action("Attach a file", "attach_pick", template="geometry_2d"),
                              action("Set up local AI", "setup_ai"),
                              action("Open the sketcher", "workbench_template", name="geometry_2d")])
            self.pending_text = text
            return
        previous, which = None, None
        if refine is not None and self.drawing is not None:
            which = ordinal(refine)
            if which is not None and which < len(self.drawing["candidates"]):
                previous = self.drawing["candidates"][which]["form"]
            elif refine.strip().lower() not in ("try again", "again", "another", "other ones", "new ones"):
                previous = self.drawing["candidates"][0]["form"] if self.drawing["candidates"] else None
        wanted = sf.wanted_length(text)
        asked = refine or text
        candidates, rejected = [], []
        for k in range(3):
            try:
                raw = self.host.run_brain(lambda k=k: self.brain.draw(asked if previous is not None else text, k,
                                                                      previous))
            except BrainCancelled:
                self.say("Drawing cancelled.", actions=[action("Try again", "draw_again")])
                return
            except Exception as error:      # noqa: BLE001 - a brain or server failure: the next candidate
                rejected.append(f"Candidate {k + 1}: no answer ({str(error)[:100]}).")
                continue
            try:
                import json as _json
                form = _json.loads(raw) if isinstance(raw, str) else raw
                c = sf.check(form, wanted)
                candidates.append({"name": c.name, "length": c.length, "height": c.height, "params": c.params,
                                   "outline": c.outline.round(6).tolist(), "form": c.form, "repaired": c.repaired})
            except (ValueError, TypeError) as error:
                rejected.append(f"Candidate {k + 1}: {error}")
        self.drawing = {"text": text, "candidates": candidates}
        if not candidates:
            self.say("None of the three drawings could be used: " + " ".join(rejected), level="error",
                     actions=[action("Try again", "draw_again"), action("Attach a file", "attach_pick",
                                                                        template="geometry_2d")])
            return
        actions = [action(f"Use {k + 1}", "use_sketch", k=k) for k in range(len(candidates))]
        actions += [action("Try again", "draw_again"), action("Attach a file instead", "attach_pick",
                                                              template="geometry_2d")]
        self._add(Message("app", "sketches", {
            "text": (f"{len(candidates)} drawing{'s' if len(candidates) > 1 else ''} from your words"
                     + (" (changed as asked)" if refine else "") + ". Pick one, or say what to change (\"like the "
                     "second but a lower roof\"). Drawing from words is experimental: these are rough shapes from "
                     "a language model, and many are not usable yet. For a real design attach your CAD file."),
            "candidates": candidates, "rejected": rejected, "actions": actions}))

    # ------------------------------------------------------------------------------ shape families (families.py)

    def _brain_family(self, text):
        """A model picks ONE family name for words the table does not know ("a zeppelin-like thing"), or none."""
        from aeroflowsim.chat import families as fam
        pick = getattr(self.brain, "pick_family", None)
        if pick is None or not getattr(self.brain, "can_draw", False):
            return None
        try:
            name = self.host.run_brain(lambda: pick(text, [f.name for f in fam.FAMILIES]))
        except Exception:           # noqa: BLE001 - no answer: the free drawing as before
            return None
        return fam.by_name(name)

    def _family(self, text, family, more=False):
        """Three exact shapes of the family side by side, labelled in plain words, at their usual size."""
        from aeroflowsim.chat import families as fam
        if family is None:
            family = fam.by_name(self.family["name"])
        variants = fam.ordered(family, text)
        if more:
            shown = [c["name"] for c in self.family["candidates"]]
            variants = [v for v in family.variants if v.label not in shown][:3] or variants
        from aeroflowsim.chat.sketch_form import wanted_length
        candidates = fam.card_candidates(variants, wanted_length(text))       # "4.5 m long": every shape that long
        self.family = {"name": family.name, "text": text, "candidates": candidates, "picked": None}
        actions = [action(f"Use {k + 1}", "use_family", k=k) for k in range(len(candidates))]
        if len(family.variants) > 3:
            actions.append(action("Show more", "family_more"))
        actions += [action("Draw it freely instead (experimental)", "draw_free", text=text),
                    action("Attach a file instead", "attach_pick", template="geometry_2d")]
        self._add(Message("app", "sketches", {
            "family": True,
            "text": (f"{len(candidates)} {family.name} shapes to choose from, drawn exactly by AeroFlowSim at their "
                     "usual size (you never need a number). Pick one; then say \"a bit longer\", \"more like a "
                     "van\" or use the buttons." + (f" {family.note}" if family.note else "")),
            "candidates": candidates, "rejected": [], "actions": actions}))

    def _use_family(self, k):
        """The picked variant becomes the body template's shape (its inputs from the shape library), then the text is
        read for the rest (the speed is asked if it is not given)."""
        if self.family is None or not 0 <= k < len(self.family["candidates"]):
            self.say("That shape is no longer here: describe it again.", level="warning")
            return
        chosen = self.family["candidates"][k]
        text = self.family["text"]
        if self.project is not None:
            self.say("A new shape starts a new simulation: one chat holds one.",
                     actions=[action("New chat", "new_chat", text=text)])
            return
        t = self.catalogue["external_2d"]
        label = re.sub(r"^(?:a|an|the)\s+", "", chosen["name"], flags=re.I)
        project = self.host.create_project(str(t.case.folder), project_name(label[:1].upper() + label[1:], t.title))
        self.log = ChatLog(project.folder)
        for m in self.messages:
            if m.kind != "progress":
                self.log.append(m)
        values = {k2: v for k2, v in chosen["values"].items() if k2 in project.values}
        self.host.apply_inputs(values, f"Chat: {chosen['name']}")
        for key in values:
            self.sources[key] = ("chosen", chosen["name"])
        self.family["picked"] = k
        from aeroflowsim.chat.families import by_name
        self.topic_note = by_name(self.family["name"]).note        # on the plan card: free air, no road
        if values.get("shape") == "Car side profile" and "half_domain" in project.values:
            self._road(True, say=False)                            # a car: on the road by default
        self.say(f"{chosen['name']} is the shape now ({chosen['length']:.3g} m x {chosen['height']:.3g} m), saved as "
                 f"the project \"{project.name}\". Change it with the buttons or in words (\"a bit longer\").",
                 actions=self._family_chips())
        self._read(text, first=True)

    ROAD_NOTE = ("On the road: the road is the line y = 0 under the car, a slip wall (in inviscid flow the same as a "
                 "road moving with the air, as in a wind tunnel's moving belt); the gap under the car is its ride "
                 "height. No wheels.")
    FREE_NOTE = ("In free air: no road and no wheels, so it shows the flow around the shape, not the drag of a car on "
                 "a road.")

    def _road(self, on, say=True):
        """A car on the road (the body template's half domain: its cut at y = 0 is the road) or in free air."""
        p = self.project
        if p is None or "half_domain" not in p.values:
            return
        if p.values.get("half_domain") != on:
            self.host.apply_inputs({"half_domain": bool(on)}, "Chat: " + ("on the road" if on else "in free air"))
        self.sources["half_domain"] = ("chosen", "on the road" if on else "in free air")
        self.topic_note = self.ROAD_NOTE if on else self.FREE_NOTE
        if say:
            self.say(self.topic_note, actions=[action("In free air instead" if on else "On the road instead", "road",
                                                      on=not on)])
            kinds = [m.kind for m in self.messages]
            if max((i for i, k2 in enumerate(kinds) if k2 == "plan"), default=-1) >                     max((i for i, k2 in enumerate(kinds) if k2 == "question"), default=-1):
                self._plan()

    def _family_chips(self):
        from aeroflowsim.chat import families as fam
        family = fam.by_name(self.family["name"])
        chips = []
        for label in fam.CHIPS:
            what, factor = fam.ADJUST[label.lower()]
            if getattr(family, what):
                chips.append(action(label, "family_adjust", what=what, factor=factor))
        if self.project is not None and self.project.values.get("shape") == "Car side profile":
            on = bool(self.project.values.get("half_domain"))
            chips.append(action("In free air instead" if on else "On the road instead", "road", on=not on))
        return chips + [action("Show the sizes", "family_sizes")]

    def _family_words(self, text) -> bool:
        """"a bit longer", "make it lower", "more like a van": applied to the picked shape. True when done."""
        from aeroflowsim.chat import families as fam
        if self.family.get("picked") is None or self.project is None:
            return False
        family = fam.by_name(self.family["name"])
        other = fam.variant_named(family, text) if re.search(r"\b(?:like|instead|rather)\b", text, re.I) else None
        if other is not None:
            values = {k: v for k, v in fam.values_of(other).items() if k in self.project.values}
            self.host.apply_inputs(values, f"Chat: {other.label}")
            for key in values:
                self.sources[key] = ("chosen", other.label)
            self._family_shown(f"{other.label} now.")
            return True
        found = fam.adjustment(text)
        if found is None:
            return False
        self._family_adjust(*found)
        return True

    def _family_adjust(self, what, factor):
        """Longer / Shorter / Taller / Lower: the family's length or height input times the factor (10 % a step)."""
        from aeroflowsim.chat import families as fam
        if self.family is None or self.project is None:
            return
        family = fam.by_name(self.family["name"])
        key = getattr(family, what or "", "")
        if not key or key not in self.project.values:
            self.say("This shape has no such size to change; Show the sizes lists what it has.",
                     actions=[action("Show the sizes", "family_sizes")])
            return
        if what == "height" and family.height_inverse:
            factor = 1.0 / factor                       # a fineness ratio: taller = smaller L / D
        q = next(p for p in self.project.case.parameters() if p.name == key)
        old = float(self.project.values[key])
        if what in family.steps and old > 0:            # absolute steps (a car: the DrivAerNet++ bounds)
            up, down = family.steps[what]
            twice = abs(factor - 1.0) > 0.15            # "a lot longer"
            new = old + (up if factor > 1 else down) * (2 if twice else 1)
        else:
            new = old * factor
        if q.max is not None:
            new = min(new, q.max)
        if q.min is not None:
            new = max(new, q.min)
        self.host.apply_inputs({key: round(new, 6)}, f"Chat: {what} x {factor:.3g}")
        self.sources[key] = ("chosen", f"{what} x {factor:.3g}")
        self._family_shown(f"{'Longer' if what == 'length' and factor > 1 else 'Shorter' if what == 'length' else 'Taller' if factor > 1 else 'Lower'}: "
                           f"{q.label} {value_text(q, new, self.host.units)[0]} {value_text(q, new, self.host.units)[1]}.")

    def _family_shown(self, text):
        """The picked shape as it is now (one exact picture), then the plan if one was shown already."""
        from aeroflowsim.chat import families as fam
        p = self.project
        shape = p.values.get("shape")
        pts, length, height = fam.outline(shape, {k: v for k, v in p.values.items()})
        self._add(Message("app", "sketches", {
            "family": True, "single": True, "text": text,
            "candidates": [{"name": shape, "length": length, "height": height, "outline": pts.round(6).tolist()}],
            "rejected": [], "actions": self._family_chips()}))
        kinds = [m.kind for m in self.messages]
        last_plan = max((i for i, k2 in enumerate(kinds) if k2 == "plan"), default=-1)
        last_question = max((i for i, k2 in enumerate(kinds) if k2 == "question"), default=-1)
        if last_plan > last_question:
            self._plan()

    def _family_sizes(self):
        """The picked shape's sizes as a form (edit them, then Use these values)."""
        p = self.project
        if p is None:
            return
        shape = p.values.get("shape")
        from aeroflowsim.shapes import find_shapes
        prefix = next((stem for stem, s in find_shapes().items() if getattr(s, "name", None) == shape), "")
        form = []
        for q in p.case.parameters():
            if q.name.startswith(prefix + ".") and q.is_number and q.type == "float":
                text, unit = value_text(q, p.values.get(q.name), self.host.units)
                form.append({"key": q.name, "label": q.label, "unit": unit, "value": text})
        self._add(Message("app", "question", {"text": f"The sizes of the {shape.lower()} (change any, then Use these "
                                                      "values):", "choices": [], "form": form,
                                              "chips": [action("Use these values", "fill", form=True)]}))

    def _use_sketch(self, k):
        """The picked candidate becomes the geometry of a geometry_2d project (one sketch operation: editable in the
        workbench's sketcher), then the fluid domain round it is asked, as for an attached outline."""
        from aeroflowsim.geometry_model.operations import SketchGroup
        if self.drawing is None or not 0 <= k < len(self.drawing["candidates"]):
            self.say("That drawing is no longer here: describe it again.", level="warning")
            return
        chosen = self.drawing["candidates"][k]
        text = self.drawing["text"]
        p = self.project
        if p is None or p.case.name != "geometry_2d":
            if p is not None:
                self.say("A drawing starts a new simulation: one chat holds one.",
                         actions=[action("New chat", "new_chat", text=text)])
                return
            self.attaching = True
            try:
                t = self.catalogue["geometry_2d"]
                project = self.host.create_project(str(t.case.folder), project_name(text, chosen["name"]))
                self.log = ChatLog(project.folder)
                for m in self.messages:
                    if m.kind != "progress":
                        self.log.append(m)
                self.say(f"New simulation from your drawing: {t.title}. Saved as the project \"{project.name}\".")
            finally:
                self.attaching = False
            p = self.project
        doc = p.geometry_document()
        doc.add(SketchGroup(**chosen["params"]))
        p.set_geometry_document(doc)
        p.save()
        self.drawing = None
        self.pending_text = text
        from aeroflowsim.chat import attach as att
        self._add(Message("app", "question", {
            "text": f"\"{chosen['name']}\" ({chosen['length']:.3g} m x {chosen['height']:.3g} m) is the geometry now "
                    "(editable in the workbench's sketcher). Which fluid domain around it?",
            "chips": [action(label, "enclosure", kind=kind) for label, kind in att.ENCLOSURES]
            + [action("Open in workbench", "workbench", step="geometry")]}))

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


def coarser_mesh_inputs(case, values) -> tuple[dict, str]:
    """({input: value}, what it does) for a mesh one step COARSER (the automatic mesh check): a size preset one step
    coarser; else half the number of cells; else cell sizes x 2 (the old external_2d default); ({}, "") if none."""
    from aeroflowsim.parameters import is_shown
    params = case.parameters()
    shown = [p for p in params if p.step == "mesh" and is_shown(p, values, params)]
    for p in shown:
        if p.type == "choice" and p.name.endswith("preset"):
            ladder = [o for o in ("Coarse", "Medium", "Fine") if o in p.options]
            current = values.get(p.name)
            if current in ladder and ladder.index(current) > 0:
                new = ladder[ladder.index(current) - 1]
                return {p.name: new}, f"{p.label} {current} -> {new}"
            if current in ladder:
                return {}, ""
    for p in shown:
        if p.type == "int" and ("cells" in p.name.lower() or "cells" in p.label.lower()):
            new = max(int(values.get(p.name, p.default)) // 2, int(p.min or 2))
            if new < values.get(p.name, p.default):
                return {p.name: new}, f"{p.label} {values.get(p.name)} -> {new}"
    sizes = [p for p in shown if p.type == "float" and "size" in p.label.lower() and "growth" not in p.label.lower()
             and "far" not in p.label.lower()]
    if sizes:
        changes = {p.name: min(float(values.get(p.name, p.default)) * 2.0, float(p.max)) for p in sizes}
        return changes, ", ".join(f"{p.label} x 2" for p in sizes)
    return {}, ""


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

    def new_chat(self, text="", path=None):
        self.chats.append(text if path is None else (text, path))

    def open_path(self, path):
        self.opened.append(path)
