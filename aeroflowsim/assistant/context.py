# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The schema context: what the assistant is told about a case, built from schema.toml automatically.

A new input in a schema.toml (or a new shape in aeroflowsim/shapes/) is therefore known to the
assistant without any code change. Only the user's text and these FIELD DEFINITIONS go to a model:
never project files, geometry, results or the current values of the inputs.
"""

from dataclasses import dataclass, field

EDITABLE_TYPES = ("float", "int", "bool", "choice", "text", "tag_map", "gas")    # files and boundary tables are never touched
MAX_DESCRIPTION_CHARS = 2000


@dataclass
class SchemaContext:
    """The inputs of one case (list of Parameter) and, for local checks only, their current values."""

    parameters: list
    values: dict = field(default_factory=dict)      # never sent anywhere: used to see which inputs are shown

    def editable(self) -> list:
        """Inputs the assistant may propose a value for, in schema order."""
        return [p for p in self.parameters if p.type in EDITABLE_TYPES]

    def definitions(self, compact_for: str | None = None) -> list[dict]:
        """One small dict per editable input: key, label, unit, type, range, options, description, condition.

        compact_for=<the user's text> gives the short list for a small local model, whose reading window is
        only a few thousand tokens: only the inputs used with the current choices, plus those of an option
        the text names ("wedge" -> the wedge's inputs), and each description cut to its first sentence.
        The full list of external_2d is about 13 000 tokens; the short one about 3 000 (2 Dec 2026 trial)."""
        out = []
        for p in self.editable():
            if compact_for is not None and not self._relevant(p, compact_for):
                continue
            item = {"field": p.name, "label": p.label, "type": p.type}
            if p.is_number:
                item.update(unit=p.unit or "-", min=p.min, max=p.max)
            if p.type == "choice":
                item["options"] = list(p.options)
            if p.type == "gas":
                from aeroflowsim.gases import builtin_ids
                item["options"] = list(builtin_ids())
            if p.help:
                item["description"] = p.help if compact_for is None else first_sentence(p.help)
            if p.show_if is not None:
                item["only_if"] = {p.show_if[0]: p.show_if[1]}
            out.append(item)
        return out

    def _relevant(self, p, text: str) -> bool:
        """Is input p worth sending to a small model? Shown now, or its controlling option is named in text."""
        from aeroflowsim.parameters import is_shown
        if is_shown(p, self.values, self.parameters):
            return True
        other, wanted = p.show_if
        if not isinstance(wanted, str) or not option_named(wanted, text):
            return False
        parent = next((q for q in self.parameters if q.name == other), None)
        return parent is None or parent is p or self._relevant(parent, text)


# Words of an option that say nothing about which option is meant ("NACA 4-digit airfoil": only "naca" counts).
COMMON_OPTION_WORDS = {"airfoil", "aerofoil", "nozzle", "shape", "profile", "body", "digit", "series", "with", "from",
                       "file", "the", "and", "custom", "default", "type", "model", "mesh"}
MAX_SHORT_HELP = 160                                # characters of a description in the short list


def option_named(option: str, text: str) -> bool:
    """True if the text names an option by one of its distinctive words ("NACA 0012" names "NACA 4-digit airfoil")."""
    import re
    said = set(re.findall(r"[a-z]+", str(text).lower()))
    words = {w for w in re.findall(r"[a-z]+", option.lower()) if len(w) >= 3 and w not in COMMON_OPTION_WORDS}
    return bool(words & said)


def first_sentence(text: str) -> str:
    """The first sentence of a help text, at most MAX_SHORT_HELP characters."""
    text = " ".join(str(text).split())
    end = text.find(". ")
    text = text[:end + 1] if end > 0 else text
    return text if len(text) <= MAX_SHORT_HELP else text[:MAX_SHORT_HELP - 3].rstrip() + "..."


SYSTEM_PROMPT = """You help fill in the input form of a CFD program (nozzle and propulsion aerodynamics).
Read the user's description of a case and propose values for the inputs listed below.

Rules:
- Answer with ONE JSON object and nothing else: {"proposals": [{"field": ..., "value": ..., "unit": ..., "reason": ...}]}
- "field" must be one of the listed field keys. Never invent a field.
- "value" is a number, true/false or one of the listed options. Use only numbers the user wrote; never supply a number from memory.
- "unit" is the unit the user wrote (for example bar, mm, K, deg) or the field's unit; use "-" for dimensionless fields and "" for text.
- Gas properties (gamma, gas constant, viscosity, ...) must never be typed: choose the gas by its library id (a "gas" field) instead.
- "reason" is one short sentence quoting the words of the description the value came from.
- If the description does not say something, leave it out. An empty list is a correct answer.
"""


def build_messages(description: str, context: SchemaContext, compact: bool = False) -> list[dict]:
    """The chat messages for a model: the system rules with the field definitions, then the user's text.

    compact=True: the short field list (SchemaContext.definitions) for a small local model."""
    import json
    text = " ".join(str(description).split())[:MAX_DESCRIPTION_CHARS]
    fields = context.definitions(compact_for=text if compact else None)
    system = SYSTEM_PROMPT + "\nFields:\n" + json.dumps(fields, ensure_ascii=False)
    return [{"role": "system", "content": system}, {"role": "user", "content": text}]
