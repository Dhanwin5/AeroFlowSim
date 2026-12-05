# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The intent: the ONE form a brain fills for each chat message, and its review.

    {"intent": "new_case" | "change_inputs" | "run" | "ask_result" | "explain" | "other",
     "template": <a template of the chat, or null>,
     "proposals": [{"field": ..., "value": ..., "unit": ..., "reason": ...}, ...],
     "result_request": {"kind": <one of catalogue.KINDS, or null>, "field": <a field of the result, or null>}}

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
MAX_TEXT = 100_000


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
                                              "required": ["kind", "field"], "additionalProperties": False}},
            "required": sorted(KEYS), "additionalProperties": False}


def parse(text) -> RawIntent:
    """Read a brain's answer strictly. Raises IntentError for anything but the layout above."""
    from aeroflowsim.assistant.proposal import AssistantError, parse_provider_json
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise IntentError("The answer is missing or far too long; it was discarded.")
    try:
        data = json.loads(text)
    except ValueError:
        raise IntentError("The answer was not valid JSON; it was discarded.") from None
    if not isinstance(data, dict) or set(data) != KEYS:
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
    return RawIntent(intent, template, proposals, kind, name)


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
    return Intent(intent, template, checked, kind, name, asked_numbers(text), notes)
