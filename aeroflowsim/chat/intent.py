# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The intent: the ONE form a brain fills for each chat message, and its review.

    {"intent": "new_case" | "change_inputs" | "run" | "ask_result" | "explain" | "other",
     "template": <a template of the chat, or null>,
     "proposals": [{"field": ..., "value": ..., "unit": ..., "reason": ...}, ...],
     "result_request": {"kind": <one of catalogue.KINDS, or null>, "field": <a field of the result, or null>},
     "series": null | {"field": ..., "values": [...], "unit": ...}}           (optional key)

A SERIES is several values of one input, one run each ("at Mach 1 and Mach 3"). Every value goes through the same
review as a proposal (traced to the text with its written unit); at most MAX_SERIES runs.

A local model is FORCED to write exactly this layout (`layout()` is given to the server as its answer format), and
`parse()` throws away anything else as a whole. Then `review()` checks every part the way the assistant checks its
proposals (aeroflowsim/assistant/review.py): each value against schema.toml, numbers traced to the user's text, gases
and options named in it; a template only if the text names it (catalogue.traceable_template); a result kind only from
the catalogue and a field only from the result's own fields. The brain never writes an answer: the chat's answers are
templates filled from AeroFlowSim's results.
"""

import json
from dataclasses import dataclass, field as dc_field

from aeroflowsim.chat.catalogue import KINDS, asked_numbers, traceable_template

INTENTS = ("new_case", "change_inputs", "run", "ask_result", "explain", "other")
KEYS = {"intent", "template", "proposals", "result_request"}
OPTIONAL = {"series"}
MAX_TEXT = 100_000
MAX_SERIES = 12                 # runs of one series without an extra confirmation (and at most)


class IntentError(ValueError):
    """The brain's answer is not a valid intent; it was discarded as a whole."""


@dataclass
class RawIntent:
    """An intent as a brain wrote it: NOT trusted yet."""

    intent: str
    template: str | None = None
    proposals: list = dc_field(default_factory=list)       # assistant.proposal.Proposal
    kind: str | None = None
    field: str | None = None
    series: dict | None = None      # {"field", "values": [numbers], "unit"} as written; None: no series


@dataclass
class Intent:
    """A reviewed intent: everything in it may be used."""

    intent: str
    template: str | None = None
    review: object = None           # assistant.review.Review of the proposals (None: no template yet)
    kind: str | None = None
    field: str | None = None
    numbers: list = dc_field(default_factory=list)          # key-number names asked about (from the text, by rules)
    notes: list = dc_field(default_factory=list)            # what was refused or not understood, for the user
    series: dict | None = None      # reviewed: {"field", "label", "values": [SI values], "texts": [as written]}


def layout(templates, fields, result_fields) -> dict:
    """JSON schema of the intent for a model server's structured-output option (as assistant/local.py does)."""
    from aeroflowsim.assistant.local import answer_layout
    proposals = answer_layout(fields or ["none"])["properties"]["proposals"]
    nullable = lambda values: {"enum": sorted(set(values)) + [None]}         # noqa: E731
    return {"type": "object",
            "properties": {"intent": {"type": "string", "enum": list(INTENTS)},
                           "template": nullable(templates),
                           "proposals": proposals,
                           "result_request": {"type": "object",
                                              "properties": {"kind": nullable(KINDS),
                                                             "field": nullable(result_fields or [])},
                                              "required": ["kind", "field"], "additionalProperties": False},
                           "series": {"anyOf": [{"type": "null"}, {
                               "type": "object",
                               "properties": {"field": {"enum": sorted(set(fields or ["none"]))},
                                              "values": {"anyOf": [{"type": "null"}, {
                                                  "type": "array", "items": {"type": "number"},
                                                  "maxItems": MAX_SERIES}]},
                                              "unit": {"type": "string"},
                                              "from": {"type": ["number", "null"]},
                                              "to": {"type": ["number", "null"]},
                                              "steps": {"type": ["integer", "null"]}},
                               "required": ["field", "values", "unit", "from", "to", "steps"],
                               "additionalProperties": False}]}},
            "required": sorted(KEYS | OPTIONAL), "additionalProperties": False}


def parse(text) -> RawIntent:
    """Read a brain's answer strictly. Raises IntentError for anything but the layout above."""
    from aeroflowsim.assistant.proposal import AssistantError, parse_provider_json
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise IntentError("The answer is missing or far too long; it was discarded.")
    try:
        data = json.loads(text)
    except ValueError:
        raise IntentError("The answer was not valid JSON; it was discarded.") from None
    if not isinstance(data, dict) or not KEYS <= set(data) <= KEYS | OPTIONAL:
        raise IntentError("The answer did not have the intent layout; it was discarded.")
    intent, template, request = data["intent"], data["template"], data["result_request"]
    if intent not in INTENTS:
        raise IntentError(f"Unknown intent '{intent}'; the answer was discarded.")
    if template is not None and not isinstance(template, str):
        raise IntentError("The template must be a name or null; the answer was discarded.")
    if not isinstance(request, dict) or set(request) != {"kind", "field"}:
        raise IntentError("The result request did not have the form {kind, field}; the answer was discarded.")
    kind, name = request["kind"], request["field"]
    if not (kind is None or isinstance(kind, str)) or not (name is None or isinstance(name, str)):
        raise IntentError("The result request has values of the wrong type; the answer was discarded.")
    try:
        proposals = parse_provider_json(json.dumps({"proposals": data["proposals"]}))
    except AssistantError as error:
        raise IntentError(str(error)) from None
    series = data.get("series")
    if series is not None:
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)     # noqa: E731
        values = series.get("values") if isinstance(series, dict) else None
        ranged = isinstance(series, dict) and all(series.get(k) is not None for k in ("from", "to", "steps"))
        if (not isinstance(series, dict) or not {"field", "values", "unit"} <= set(series)
                or not set(series) <= {"field", "values", "unit", "from", "to", "steps"}
                or not isinstance(series["field"], str) or not isinstance(series["unit"], (str, type(None)))
                or not (ranged or isinstance(values, list))
                or (isinstance(values, list) and not all(number(v) for v in values))
                or (ranged and not (number(series["from"]) and number(series["to"])
                                    and isinstance(series["steps"], int)))):
            raise IntentError("The series did not have the form {field, values | from, to, steps, unit}; the answer "
                              "was discarded.")
    return RawIntent(intent, template, proposals, kind, name, series)


def review_series(raw_series, text, context, from_model=False):
    """(series or None, notes): every value of a series reviewed like a proposal of its input.

    The input must be a number input of the template; each value is traced to the text with its written unit; at
    least 2 and at most MAX_SERIES distinct values. Returns {"field", "label", "values": [SI], "texts": [display]}."""
    from aeroflowsim.assistant.proposal import Proposal
    from aeroflowsim.assistant.review import review_proposals
    if not raw_series or context is None:
        return None, []
    name = raw_series.get("field")
    params = {p.name: p for p in context.editable()}
    p = params.get(name)
    if p is None or not p.is_number:
        return None, [f"A series of '{name}' is not possible: it is not a number input of this template."]
    if raw_series.get("from") is not None and raw_series.get("to") is not None and raw_series.get("steps") is not None:
        return _review_range(raw_series, p, text, context, from_model)
    items = raw_series.get("values") or []
    if len(items) > MAX_SERIES:
        return None, [f"A series of {len(items)} runs is more than {MAX_SERIES}: split it, or use the workbench."]
    values, texts, notes = [], [], []
    for item in items:
        number, unit, reason = item if isinstance(item, tuple) else (item, raw_series.get("unit") or "", "")
        checked = review_proposals(context, [Proposal(name, number, unit, reason or "series")],
                                   from_model=from_model, text=text)
        row = checked.rows[0] if checked.rows else None
        new = row.new if row is not None else (context.values.get(name) if name in checked.unchanged else None)
        if new is None:
            notes += [r.message for r in checked.rejected] or [f"{p.label}: {number} {unit} was not accepted."]
            return None, notes
        if new not in values:
            values.append(new)
            shown_unit = "" if str(unit).strip() in ("-", "1") else unit       # Mach 1, never "Mach 1 -"
            texts.append(f"{number:g} {shown_unit}".strip() if isinstance(number, (int, float)) else str(number))
    if len(values) < 2:
        return None, notes
    return {"field": name, "label": p.label, "values": values, "texts": texts}, notes


def review(raw: RawIntent, text: str, *, context=None, catalogue=None, result_fields=(), from_model=False) -> Intent:
    """Check a brain's intent against the schema, the catalogue and the user's text (see the module text)."""
    from aeroflowsim.assistant.review import review_proposals
    notes = []
    template = raw.template
    if template is not None and catalogue is not None and not traceable_template(template, text, catalogue):
        if from_model:
            notes.append(f"The template '{template}' is not named in your message, so it was not used.")
        template = None
    checked = None
    if context is not None:
        checked = review_proposals(context, raw.proposals, from_model=from_model, text=text)
        notes += [r.message for r in checked.rejected]
    kind = raw.kind if raw.kind in KINDS else None
    if raw.kind is not None and kind is None:
        notes.append(f"'{raw.kind}' is not a result the chat can show.")
    name = raw.field if raw.field in set(result_fields) else None
    intent = raw.intent
    if intent == "change_inputs" and checked is not None and not checked.rows and not checked.unchanged:
        intent = "other" if not kind else "ask_result"
    if intent == "ask_result" and kind is None:
        kind = "numbers"
    series, series_notes = review_series(raw.series, text, context, from_model)
    notes += series_notes
    if series is not None and checked is not None and not any(r.name == series["field"] for r in checked.rows):
        # the series' first value is the first run: make sure it is applied like a proposal
        from aeroflowsim.assistant.review import ReviewRow
        p = next(q for q in context.editable() if q.name == series["field"])
        if context.values.get(p.name) != series["values"][0]:
            checked.rows.append(ReviewRow(p.name, p.label, p.unit, context.values.get(p.name), series["values"][0],
                                          "the first value of the series", series["texts"][0]))
    if series is not None and intent in ("other", "ask_result", "explain"):
        intent = "change_inputs"
    return Intent(intent, template, checked, kind, name, asked_numbers(text), notes, series)


def _review_range(raw, p, text, context, from_model):
    """A sweep "from a to b in n steps": a and b are reviewed like proposals (traced to the text with their written
    unit), n must be written in the text; the values between are computed here (evenly spaced), never taken from a
    model. 2 to MAX_SERIES runs."""
    import re
    from aeroflowsim.assistant.proposal import Proposal
    from aeroflowsim.assistant.review import review_proposals
    steps = raw["steps"]
    if not isinstance(steps, int) or steps < 2 or steps > MAX_SERIES:
        return None, [f"A sweep of {steps} runs is not possible: 2 to {MAX_SERIES} (split a longer one)."]
    if from_model and not re.search(rf"(?<![\d.]){steps}(?![\d.])", text):
        return None, [f"The number of runs ({steps}) is not in your message, so the sweep was not used."]
    unit = raw.get("unit") or ""
    ends = []
    for number in (raw["from"], raw["to"]):
        checked = review_proposals(context, [Proposal(p.name, number, unit, "sweep end")], from_model=from_model,
                                   text=text)
        row = checked.rows[0] if checked.rows else None
        value = row.new if row is not None else (context.values.get(p.name) if p.name in checked.unchanged else None)
        if value is None:
            return None, [r.message for r in checked.rejected] or [f"{p.label}: {number} {unit} was not accepted."]
        ends.append(float(value))
    a, b = ends
    values = [a + k * (b - a) / (steps - 1) for k in range(steps)]
    if p.is_integer:
        values = [int(round(v)) for v in values]
    shown_a, shown_b = float(raw["from"]), float(raw["to"])
    shown_unit = "" if str(unit).strip() in ("-", "1") else unit
    texts = [f"{shown_a + k * (shown_b - shown_a) / (steps - 1):.4g} {shown_unit}".strip() for k in range(steps)]
    return {"field": p.name, "label": p.label, "values": values, "texts": texts, "ranged": True}, []
