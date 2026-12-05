# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check every proposal against the schema before the user sees it.

A proposal becomes a row of the review table only when:
  - its field is an input of the case that the assistant may touch (not a file or a boundary table);
  - the value has the right kind (number, true/false, one of the options, a built-in library gas);
  - the unit belongs to the input's quantity and is converted to the input's unit;
  - the value is inside the input's [min, max] (parameters.clean_value, the same check as typing it);
  - the input is used with the current choices (show_if), counting the other proposals;
  - for a language model: the number appears in the user's own text, and the field is not a gas property;
    the text does not call that number a different quantity (a radius is not a diameter);
    a gas or drop-down option it picks, or an on/off input it switches, is named in the text;
  - an input without a unit never takes a number the user wrote only with a unit ("2 mm" is not a ratio).
Everything else is REJECTED with a message; nothing is dropped silently. Nothing here changes a project.
"""

import math
import re
from dataclasses import dataclass, field

from aeroflowsim.assistant.context import SchemaContext
from aeroflowsim.assistant.proposal import Proposal
from aeroflowsim.assistant.units_map import (AMBIGUOUS_UNIT_WORDS, dimension_of, find_unit, readings_of,
                                             to_schema_unit)
from aeroflowsim.parameters import clean_value, is_shown

NUMBER = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
# Gas properties come from the gas library, never from a model (hard rule 6).
GAS_PROPERTY_WORDS = {"gamma", "viscosity", "conductivity", "prandtl", "molar", "cp", "cv", "sutherland", "gas constant"}


@dataclass
class ReviewRow:
    name: str            # input key
    label: str
    unit: str            # the input's unit (schema.toml)
    old: object
    new: object          # clean value, in the input's unit
    reason: str
    typed: str           # what was proposed, as written: "300 bar"


@dataclass
class Rejection:
    proposal: Proposal
    message: str


@dataclass
class Review:
    rows: list = field(default_factory=list)          # ReviewRow, in the order of the inputs
    rejected: list = field(default_factory=list)      # Rejection
    unchanged: list = field(default_factory=list)     # input keys whose proposed value equals the current one


def _same(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-12, abs_tol=0.0)
        except (TypeError, ValueError):
            return False
    return a == b


def _is_gas_property(p) -> bool:
    words = f"{p.name} {p.label}".lower().replace("_", " ")
    return any(re.search(rf"\b{re.escape(w)}\b", words) for w in GAS_PROPERTY_WORDS)


def _convert(p, proposal: Proposal):
    """Proposal -> clean value in the input's unit. Raises ValueError with a message for the user."""
    value = proposal.value
    if p.type == "bool":
        if not isinstance(value, bool):
            raise ValueError("must be true or false.")
        return clean_value(p, value)
    if isinstance(value, bool):
        raise ValueError("a true/false value is not allowed here.")
    if p.is_number:
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("must be a number.")
        return clean_value(p, to_schema_unit(value, proposal.unit, p.unit))
    if not isinstance(value, str):
        raise ValueError("must be text.")
    # A gas or option has no unit. Small models often repeat the value in the unit slot ("N2", unit "N2"; 4 Dec
    # 2026 trial): that is noise, not a different value. Any other unit text is still refused.
    if proposal.unit not in ("", "-", None) and str(proposal.unit).strip().lower() != value.strip().lower():
        raise ValueError(f"this input has no unit, but the proposal gives '{proposal.unit}'.")
    if p.type == "gas":
        from aeroflowsim.gases import builtin_ids
        ids = {i.lower(): i for i in builtin_ids()}
        if value.strip().lower() not in ids:
            raise ValueError(f"only the built-in library gases can be chosen ({', '.join(builtin_ids())}).")
        return clean_value(p, ids[value.strip().lower()])
    if p.type == "choice":
        options = {o.lower(): o for o in p.options}
        value = options.get(value.strip().lower(), value)
    return clean_value(p, value)


def _readings(match, text: str, dimension: str) -> list:
    """The values a number the user wrote can mean, in the input's unit. Written with a unit of this quantity
    ("10 bar"), it means only that ("10 bar" is never 10 MPa: a model that converts it wrongly to 1e7 Pa must be
    caught; 4 Dec 2026 trial). Written without one, it may be read in any unit of the quantity."""
    number = float(match.group())
    after = UNIT_AFTER.match(text, match.end())
    word = after.group(1) if after else ""
    unit = (find_unit(word) or find_unit(word.rstrip("sS"))) if word else None
    if unit is not None and unit.quantity == dimension and word.lower() not in AMBIGUOUS_UNIT_WORDS:
        return [float(unit.to_si(number))]
    return readings_of(number, dimension)


def _traceable(p, value, text: str) -> bool:
    """True if a number the user wrote, read in its written unit (or, without one, in some unit of this input's
    quantity), equals the value."""
    dimension = dimension_of(p.unit)
    for match in NUMBER.finditer(text):
        for reading in _readings(match, text, dimension):
            if math.isclose(reading, float(value), rel_tol=1e-6, abs_tol=1e-12):
                return True
    return False


def _other_quantity_named(p, value, text: str) -> str | None:
    """For a model: the word, if every time the user wrote this number it names a different quantity than the input
    ("2 mm throat radius" is not a throat DIAMETER of 2 mm; 3 Dec 2026 trial). The same rule as the Rules helper
    (rules.EXCLUSIVE): radius / diameter, total / static. The words are those next to the number, up to the next
    punctuation or 'and' (rules.side_words)."""
    from aeroflowsim.assistant.rules import EXCLUSIVE, side_words, tokens_of
    label = set(tokens_of(p.label, p.name))
    matches = list(NUMBER.finditer(text))
    dimension = dimension_of(p.unit)
    found = None
    for i, match in enumerate(matches):
        if not any(math.isclose(r, float(value), rel_tol=1e-6, abs_tol=1e-12)
                   for r in readings_of(float(match.group()), dimension)):
            continue
        before = text[matches[i - 1].end() if i else 0:match.start()]
        after = text[match.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)]
        said = set(side_words(before, "left") + side_words(after, "right"))
        conflict = None
        for group in EXCLUSIVE:
            if group & said and group & label and not group & said & label:
                conflict = sorted(group & said)[0]
        if conflict is None:
            return None                              # written at least once for this quantity, or with no clue
        found = conflict
    return found


def _named_in_text(p, value, text: str) -> bool:
    """For a model: is this gas or drop-down option named in the user's text?

    A gas by its name or formula ("nitrogen", "N2"); an option by one of its distinctive words ("NACA 0012" names
    "NACA 4-digit airfoil", "wedge" names "Wedge"). A model may not pick a gas or an option the user did not ask for
    (2 Dec 2026 trial: it set gas = air "as the standard gas" for a request that named no gas)."""
    from aeroflowsim.assistant.context import COMMON_OPTION_WORDS, option_named
    if p.type == "bool":
        # An on/off input by a distinctive word of its label: "closed trailing edge" names "Closed (sharp) trailing
        # edge". 3 Dec 2026 trial: a model switched it off for "NACA 0012 at Mach 0.8", which never mentioned it.
        from aeroflowsim.assistant.rules import GENERIC, tokens_of
        label = [t for t in tokens_of(p.label) if len(t) >= 3]
        distinctive = [t for t in label if t not in GENERIC and t not in COMMON_OPTION_WORDS] or label
        return bool(set(distinctive) & set(tokens_of(text)))
    if p.type == "gas":
        from aeroflowsim.assistant.rules import GAS_WORDS
        words = [w for w, gas_id in GAS_WORDS.items() if gas_id == value] + [str(value)]
        return any(re.search(rf"(?<![A-Za-z0-9]){re.escape(w)}(?![A-Za-z0-9])", text, re.IGNORECASE) for w in words)
    return option_named(str(value), text)


UNIT_AFTER = re.compile(r"\s*([A-Za-z°µ][A-Za-z°µ/²^0-9]*)")


def _written_only_with_unit(value, text: str) -> str | None:
    """The unit, if every time the user wrote this number it carried a clear physical unit ("2 mm"), else None.

    Such a number is a length, pressure, ... and never the value of an input without a unit (a ratio, a Mach
    number): "2 mm throat radius" must not become a radius RATIO of 2 (2 Dec 2026 trial)."""
    units = []
    for match in NUMBER.finditer(text):
        if not math.isclose(float(match.group()), float(value), rel_tol=1e-9, abs_tol=1e-12):
            continue
        after = UNIT_AFTER.match(text, match.end())
        word = after.group(1) if after else ""
        unit = find_unit(word) or (find_unit(word.rstrip("sS")) if word else None)
        if unit is None or word.lower() in AMBIGUOUS_UNIT_WORDS:
            return None                              # written at least once as a plain number
        units.append(word)
    return units[0] if units else None


def review_proposals(context: SchemaContext, proposals, *, from_model=False, text="") -> Review:
    """Check proposals; returns the rows to show and the rejections. `text` is the user's description."""
    review = Review()
    known = {p.name: p for p in context.parameters}
    editable = {p.name for p in context.editable()}
    accepted = {}                                    # input key -> (new value, Proposal)
    for proposal in proposals:
        def reject(message, proposal=proposal):
            review.rejected.append(Rejection(proposal, message))

        p = known.get(proposal.field)
        if p is None:
            reject(f"'{proposal.field}' is not an input of this case.")
        elif proposal.field not in editable:
            reject(f"'{p.label}' cannot be filled by the assistant (files and boundary tables are set by hand).")
        elif proposal.field in accepted:
            reject(f"'{p.label}' was proposed twice; only the first proposal is used.")
        elif from_model and _is_gas_property(p):
            reject(f"'{p.label}' is a gas property: choose the gas from the gas library instead of typing numbers.")
        else:
            try:
                new = _convert(p, proposal)
            except ValueError as error:
                reject(f"'{p.label}': {error}")
                continue
            if from_model and p.is_number and not _traceable(p, new, text):
                reject(f"'{p.label}' = {proposal.value} {proposal.unit}: that number is not in your text. "
                       "The assistant may not supply numbers from memory.")
                continue
            other = _other_quantity_named(p, new, text) if from_model and p.is_number else None
            if other:
                reject(f"'{p.label}' = {proposal.value} {proposal.unit}: you wrote that number as a {other}, "
                       "a different quantity.")
                continue
            if (from_model and p.type in ("gas", "choice", "bool") and not _same(context.values.get(p.name), new)
                    and not _named_in_text(p, new, text)):            # the current value is no choice: "unchanged"
                shown = ("on" if new else "off") if p.type == "bool" else new
                reject(f"'{p.label}' = {shown}: your text does not name it. The assistant may not choose "
                       "a gas or an option, or switch something on or off, that you did not ask for.")
                continue
            if p.is_number and dimension_of(p.unit) == "dimensionless" and text:
                written = _written_only_with_unit(proposal.value, text)
                if written:
                    reject(f"'{p.label}' has no unit, but you wrote {proposal.value:g} {written}: "
                           "a value with a unit cannot go into it.")
                    continue
            accepted[proposal.field] = (new, proposal)

    merged = {**context.values, **{name: new for name, (new, _) in accepted.items()}}
    for p in context.parameters:
        if p.name not in accepted:
            continue
        new, proposal = accepted[p.name]
        if not is_shown(p, merged, context.parameters):
            other, wanted = p.show_if
            review.rejected.append(Rejection(proposal, f"'{p.label}' is not used with the current choices "
                                                       f"(it needs {other} = {wanted})."))
        elif p.name in context.values and _same(context.values[p.name], new):
            review.unchanged.append(p.name)
        else:
            typed = f"{proposal.value} {proposal.unit}".strip() if proposal.unit not in ("", "-") else str(proposal.value)
            review.rows.append(ReviewRow(p.name, p.label, p.unit, context.values.get(p.name), new,
                                         proposal.reason, typed))
    return review
