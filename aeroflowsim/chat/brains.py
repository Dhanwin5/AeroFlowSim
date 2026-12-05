# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The brains of the chat: they turn one message into one intent form (intent.py), nothing more.

* **Guided (no AI)** - `RulesBrain`: keyword rules. Reads the numbers, gas and options of a message with the
  assistant's Rules provider (aeroflowsim/assistant/rules.py), the template and the result request with the
  catalogue's words. Always available, needs nothing; what it cannot read, the chat asks with buttons and small forms.
* **Local AI** - `LocalBrain`: a language model on THIS computer (Ollama, localhost only), forced to answer in the
  intent layout. Small models are reliable at exactly this (turning a sentence into a strict form) and not as agents,
  so the brain never chooses tools or writes answers (theory manual, section 15c).

Both answers go through intent.review(): a model's numbers must be in the text, its gas / options / switches named in
it, its template named in it. Network code: none here (the local brain uses assistant/local.py, which uses net.py).
"""

import json
import re
from dataclasses import dataclass, field

from aeroflowsim.chat.catalogue import KINDS, choose_template, field_of, request_kind
from aeroflowsim.chat.intent import INTENTS, RawIntent, layout, parse

EXPLAIN_WORDS = ("why", "explain", "what does", "how does", "how do", "what is a", "what are", "meaning", "help",
                 "what can you", "can you", "how to", "tell me about", "limit", "limits")
RUN_WORDS = ("run", "go", "start", "solve", "again", "yes", "do it", "continue", "carry on")


def _said(phrase, low):
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", low) is not None


@dataclass
class BrainState:
    """What a brain is told besides the message: never project files, results or values (only names)."""

    catalogue: dict                         # catalogue.templates()
    template: str | None = None             # the chat's template (None: a new chat)
    context: object = None                  # assistant.context.SchemaContext of that template (None: no template yet)
    has_result: bool = False
    result_fields: list = field(default_factory=list)


class BrainCancelled(Exception):
    """The user pressed Cancel while the local AI was reading (the chat then reads the message in guided mode)."""


class Brain:
    name = "base"
    label = "Base"
    from_model = False
    offline = True

    def read(self, text: str, state: BrainState) -> RawIntent:
        raise NotImplementedError


class RulesBrain(Brain):
    """Guided mode: keyword rules, no AI."""

    name, label = "guided", "Guided (no AI)"

    def read(self, text, state):
        from aeroflowsim.assistant.rules import RulesProvider
        low = " ".join(text.lower().split())
        provider = RulesProvider()
        proposals = provider.propose(text, state.context) if state.context is not None else []
        self.notes = list(provider.notes)
        kind = request_kind(low)
        choice = choose_template(text, state.catalogue)
        named = choice.chosen or choice.elsewhere
        explain = any(_said(w, low) for w in EXPLAIN_WORDS) and not proposals
        if state.template is None:
            intent = "new_case" if (named or choice.candidates or proposals) else ("explain" if explain else "other")
        elif named and named != state.template and choice.words and not proposals and not kind:
            intent = "new_case"
        elif explain and not kind:
            intent = "explain"
        elif proposals:
            intent = "change_inputs"
        elif kind:
            intent = "ask_result"
        elif any(_said(w, low) for w in RUN_WORDS):
            intent = "run"
        elif explain:
            intent = "explain"
        else:
            intent = "other"
        template = named if intent == "new_case" else state.template
        name = field_of(low) if kind in ("contour", "axis", None) else None
        if name is not None and state.result_fields and name not in state.result_fields:
            name = None
        series = None
        found = getattr(provider, "series", {}) or {}
        if len(found) > 1:
            self.notes.append("Several inputs have more than one value (" + ", ".join(found) + "): one series at a "
                              "time - run one, then ask for the next.")
        elif found:
            (key, items), = found.items()
            if isinstance(items, dict):            # a range: "from 5 to 30 bar in 6 steps"
                series = {"field": key, "values": None, "unit": items["unit"], "from": items["from"],
                          "to": items["to"], "steps": items["steps"]}
            else:
                series = {"field": key, "values": list(items), "unit": ""}   # items: (number, unit, reason) as read
        return RawIntent(intent, template, proposals, kind, name, series)


SYSTEM = """You fill in ONE form for a CFD program (nozzle and propulsion aerodynamics). Read the user's message and
answer with ONE JSON object in the given layout, nothing else.

"intent": new_case = describes a new simulation; change_inputs = changes values of the current simulation;
run = asks to run it; ask_result = asks for a result, number or picture; explain = asks a question about the program
or the physics; other = anything else.
"template": one of the listed templates if the message names one, else null.
"proposals": values for the listed fields, as {"field", "value", "unit", "reason"}. Use only numbers the user wrote;
never a number from memory. "unit" is the unit the user wrote; "-" for dimensionless. A gas only if the user names it.
Leave out what the message does not say; an empty list is correct.
"result_request": {"kind", "field"}: kind = one of the listed result kinds if the message asks for one, else null;
field = one of the listed result fields if the message names one, else null.
"series": several values of ONE field, one run each ("at Mach 1 and Mach 3" -> {"field": "mach", "values": [1, 3],
"unit": "-", "from": null, "to": null, "steps": null}; "from 5 to 30 bar in 6 steps" -> {"field": "p0", "values": null,
"unit": "bar", "from": 5, "to": 30, "steps": 6}); the first value also goes into "proposals". null if the message gives
one value per field.
"""


class LocalBrain(Brain):
    """A language model on this computer (Ollama on localhost), forced to answer in the intent layout."""

    name, label, from_model = "local", "Local AI", True

    def __init__(self, model: str, host="localhost", port=11434):
        from aeroflowsim.assistant.local import LocalModelProvider
        self.provider = LocalModelProvider(model, host, port)     # refuses any address that is not this computer
        self.model = self.provider.model
        self.notes = []

    def messages(self, text, state):
        from aeroflowsim.assistant.context import MAX_DESCRIPTION_CHARS
        text = " ".join(str(text).split())[:MAX_DESCRIPTION_CHARS]
        templates = [{"template": n, "title": t.title} for n, t in state.catalogue.items() if t.in_chat]
        fields = state.context.definitions(compact_for=text) if state.context is not None else []
        system = (SYSTEM + "\nTemplates: " + json.dumps(templates) + "\nCurrent template: " + json.dumps(state.template)
                  + "\nResult kinds: " + json.dumps(list(KINDS)) + "\nResult fields: " + json.dumps(state.result_fields)
                  + "\nFields: " + json.dumps(fields, ensure_ascii=False))
        return [{"role": "system", "content": system}, {"role": "user", "content": text}], fields

    def read(self, text, state):
        messages, fields = self.messages(text, state)
        templates = [n for n, t in state.catalogue.items() if t.in_chat]
        answer = self.provider.ask(messages, layout(templates, [f["field"] for f in fields], state.result_fields))
        self.notes = []
        return parse(answer)

    def warm_up(self):
        self.provider.warm_up()


class OnlineBrain(LocalBrain):
    """The assistant's online provider (your own key, its own explicit opt-in): the same intent form and the same
    review as the local brain; the message leaves this computer (the chat says so next to the brain's name)."""

    name, label, from_model, offline = "online", "Online AI (your own key)", True, False

    def __init__(self, settings):
        from aeroflowsim.assistant.config import make_provider
        self.provider = make_provider(settings, "online")       # refuses without the opt-in or a stored key
        self.model = self.provider.model
        self.notes = []

    def read(self, text, state):
        messages, fields = self.messages(text, state)
        templates = [n for n, t in state.catalogue.items() if t.in_chat]
        answer = self.provider.ask(messages, layout(templates, [f["field"] for f in fields], state.result_fields))
        self.notes = []
        return parse(answer)

    def warm_up(self):
        pass


class FixedBrain(Brain):
    """Answers with a fixed text as if a model wrote it (tests and demonstrations: no network, no model)."""

    name, label, from_model = "fixed", "Fixed answer", True

    def __init__(self, answers):
        self.answers = list(answers) if isinstance(answers, (list, tuple)) else [answers]
        self.notes = []

    def read(self, text, state):
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return parse(answer if isinstance(answer, str) else json.dumps(answer))


def make_brain(settings):
    """The brain the user chose (assistant settings): the local model when the assistant is on with a local model;
    the online provider only with its own explicit opt-in (Tools > Assistant settings) and a stored key; else
    guided mode."""
    if settings is not None and settings.enabled and settings.provider == "local" and settings.local_model:
        return LocalBrain(settings.local_model, settings.local_host, settings.local_port)
    if settings is not None and settings.enabled and settings.provider == "online" and settings.online_opt_in:
        return OnlineBrain(settings)
    return RulesBrain()


__all__ = ["Brain", "BrainCancelled", "BrainState", "RulesBrain", "LocalBrain", "OnlineBrain", "FixedBrain",
           "make_brain", "INTENTS"]
