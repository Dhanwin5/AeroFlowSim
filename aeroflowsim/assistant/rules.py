# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Provider 1, "Rules (no AI)": a keyword and number parser. Always available, needs no model.

How it reads "Mach 2.4 nitrogen over a 10 degree wedge, 300 bar chamber pressure, 5 bar back pressure":

1. Gas: a gas name or formula in the text ("nitrogen", "N2", "helium", "air") -> the library gas id.
2. Choices: an option of a drop-down named in full in the text ("wedge") -> that option.
3. Numbers: every number (with its unit, if any) is matched to the input whose LABEL words appear next to
   it ("back pressure", "throat diameter", "angle of attack", "cells"). The labels come from schema.toml,
   so a new input is understood without code. The unit must be a unit of the input's quantity (a pressure
   is never put into a temperature); a number with no label words at all is only placed for a pressure
   ("300 bar" -> total pressure) or a temperature ("300 K" -> total temperature), and the reason says so.
   Label words that are said once for several numbers count for each of them at half weight ("a nose cone of
   dia = 1 m and length = 1": "nose cone" belongs to the length too), but only next to a number that has at least
   one label word of its own.
4. A number written without a unit for an input that has one ("length = 1") takes the unit of another number of the
   same quantity in the message ("dia = 1m" -> m), and the reason says so; with no such number it is not placed
   and the note asks for the unit.
5. Several numbers for one input ("at mach 1 and mach 3", "at Mach 1, 2 and 3", "at 10 and 20 bar") are a SERIES
   (one run each): the first is the proposal, all of them are in `series` {input: [(number, unit, reason)]}.
6. Plain words (assistant/plain_words.py): a speed said in words or with a speed unit ("twice the speed of sound",
   "300 km/h") is the Mach number, with the conversion in the reason; a plain shape word ("plane wing", "pointed
   nose", "spaceship") is the shape option. `plain` lists the inputs read this way.
A number that cannot be placed is reported in `notes`, never guessed or dropped. Every number comes from the user's
text.
"""

import re

from aeroflowsim.assistant.context import SchemaContext
from aeroflowsim.assistant.provider import AssistantProvider
from aeroflowsim.assistant.proposal import Proposal
from aeroflowsim.assistant.units_map import AMBIGUOUS_UNIT_WORDS, LOWER, dimension_of, find_unit
from aeroflowsim.parameters import is_shown

NUMBER = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
UNIT_NAMES = sorted({u for u in LOWER} | {"bars", "kpas"}, key=len, reverse=True)
QUANTITY = re.compile(r"(?<![\w.])(?P<num>" + NUMBER + r")\s*(?P<unit>" + "|".join(re.escape(u) for u in UNIT_NAMES)
                      + r")?(?![A-Za-z0-9°/²])", re.IGNORECASE)

STOP = {"and", "with", "then", "while", "but", "plus", "also", "use", "using", "over", "around", "through", "into"}
FILL = {"of", "at", "is", "are", "to", "the", "a", "an", "about", "approximately", "equals", "set", "by", "in", "for",
        "on", "its", "as", "be", "from", "roughly", "near"}
SYNONYMS = {"chamber": "total", "stagnation": "total", "reservoir": "total", "plenum": "total", "supply": "total",
            "ambient": "static", "atmospheric": "static", "aoa": "alpha", "incidence": "alpha", "dia": "diameter",
            "diam": "diameter", "backpressure": "back", "cell": "cell", "mesh": "cell"}
GENERIC = {"number", "pressure", "temperature", "diameter", "length", "angle", "ratio", "size", "flow", "rate", "mass",
           "value", "maximum", "min", "minimum", "max"}
THRESHOLD = 0.8                 # a number is placed on an input only with at least this much label evidence
SUBJECT_WEIGHT = 0.5            # label words said elsewhere in the message count at this fraction of their weight
LIST_GAP = re.compile(r"^\s*(?:,|and|or|&|,\s*and|,\s*or)?\s*$", re.IGNORECASE)   # between items of a list
MAX_WORDS = 4                   # label words looked at on each side of a number
BARE_DEFAULTS = {"pressure": ("p0", "p_inf"), "temperature": ("T0", "T_inf")}
# Words that name a different quantity from each other: a radius is never put into a diameter input.
EXCLUSIVE = [{"radius", "diameter"}, {"total", "static"}]
# A number right after one of these words is a name, not a quantity ("NACA 0012" is not Mach 12).
DESIGNATION_WORDS = {"naca"}

GAS_WORDS = {"nitrogen": "N2", "oxygen": "O2", "argon": "Ar", "helium": "He", "krypton": "Kr", "xenon": "Xe",
             "hydrogen": "H2", "carbon dioxide": "CO2", "steam": "H2O", "water vapour": "H2O", "water vapor": "H2O",
             "air": "air", "n2": "N2", "o2": "O2", "h2": "H2", "co2": "CO2", "h2o": "H2O", "r236fa": "R236fa",
             "r-236fa": "R236fa", "r 236fa": "R236fa", "236fa": "R236fa"}


def unit_of_text(text):
    """The Unit a unit word names ('bars' = bar), or None."""
    return (find_unit(text) or find_unit(text.rstrip("sS"))) if text else None


def unit_of(match):
    """The Unit written after a number ('bars' = bar), or None."""
    text = match.group("unit")
    return (find_unit(text) or find_unit(text.rstrip("sS"))) if text else None


def canonical(word: str) -> str:
    """A word in a comparable form: synonyms joined, plurals removed ('cells' -> 'cell')."""
    word = SYNONYMS.get(word, word)
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):     # not "radius"
        word = word[:-1]
    return SYNONYMS.get(word, word)


def tokens_of(*texts) -> list[str]:
    """Significant label words of an input's label and key, canonical form."""
    words = []
    for text in texts:
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            if word not in FILL and word not in STOP and canonical(word) not in words:
                words.append(canonical(word))
    return words


def side_words(segment: str, side: str) -> list[str]:
    """Label words next to a number: from the number outwards, up to the next punctuation or 'and'/'with'."""
    parts = re.split(r"[,;:.()\n]", segment)
    part = parts[-1] if side == "left" else parts[0]
    words = re.findall(r"[a-z0-9]+", part.lower())
    if side == "left":
        words.reverse()
    out = []
    for word in words:
        if word in STOP:
            break
        if word in FILL:
            continue
        out.append(canonical(word))
        if len(out) == MAX_WORDS:
            break
    return out


def word_weight(token: str) -> float:
    return 0.4 if token in GENERIC else 1.0


def is_designation(text: str, match) -> bool:
    """True for a number that names something instead of measuring it: '0012' (a leading zero), 'NACA 2412'."""
    number = match.group("num").lstrip("+-")
    if len(number) > 1 and number[0] == "0" and number[1].isdigit():
        return True
    before = re.findall(r"[a-z0-9]+", text[:match.start()].lower())
    return bool(before) and before[-1] in DESIGNATION_WORDS


def score(field_tokens, words, subject=()) -> tuple[float, list[str]]:
    """Label evidence of `words` for an input: matched weight, minus a little for label words not mentioned.

    subject: the words of the whole message; a label word found there but not next to the number counts at
    SUBJECT_WEIGHT (only if the number has a label word of its own). No evidence at all if the words name a different
    quantity than the label (radius / diameter)."""
    for group in EXCLUSIVE:
        said, label = group & set(words), group & set(field_tokens)
        if said and label and not said & label:
            return 0.0, []
    matched = [t for t in field_tokens if t in words]
    missing = [t for t in field_tokens if t not in words]
    total = sum(map(word_weight, matched))
    if matched:
        shared = [t for t in missing if t in subject]
        total += SUBJECT_WEIGHT * sum(map(word_weight, shared))
        missing = [t for t in missing if t not in subject]
    return total - 0.05 * sum(map(word_weight, missing)), matched


class RulesProvider(AssistantProvider):
    name = "rules"
    label = "Rules (no AI)"

    def propose(self, description: str, context: SchemaContext) -> list[Proposal]:
        self.notes, self.series, self.plain = [], {}, set()
        text = re.sub(r"\bM\s*=\s*(?=\d)", "mach ", " ".join(str(description).split()))
        proposals = []
        merged = dict(context.values)                       # current values + the choices proposed so far
        proposals += self._gas(text, context, merged)
        proposals += self._choices(text, context, merged)
        proposals += self._plain_shape(text, context, merged, proposals)
        found, text = self._plain_speeds(text, context, merged)
        proposals += found
        text, sweep = self._range(text)
        proposals += self._numbers(text, context, merged)
        if sweep is not None:
            # the range's end value stood in for it ("from 5 to 30 bar" -> "30 bar"): the input it was placed on
            # carries the sweep; the first run is the start value
            placed = next((pr for pr in proposals if pr.reason.startswith(f'"{sweep["shown"]}"')), None)
            if placed is None:
                self.notes.append(f'Could not place the range "{sweep["text"]}": say what it is, e.g. "chamber '
                                  f'pressure {sweep["text"]}".')
            else:
                start = Proposal(placed.field, sweep["from"], placed.unit,
                                 f'"{sweep["text"]}" next to the label words (first run: the start value)')
                proposals[proposals.index(placed)] = start
                self.series = {placed.field: {"from": sweep["from"], "to": sweep["to"], "steps": sweep["steps"],
                                              "unit": placed.unit, "text": sweep["text"]}}
        return proposals

    RANGE = re.compile(r"\b(?:from|between)\s+(?P<a>" + NUMBER + r")\s*(?P<ua>[a-zA-Z°/²]+)?\s+(?:to|and|-)\s+(?P<b>"
                       + NUMBER + r")\s*(?P<ub>[a-zA-Z°/²]+)?(?:\s+in\s+(?P<n>\d+)\s+(?:steps|runs|values|points))?",
                       re.IGNORECASE)
    DEFAULT_STEPS = 5

    def _range(self, text):
        """A sweep "from 5 to 30 bar in 6 steps" / "between 1 and 3": the text with the range replaced by its end
        value (so the label words place it like any number) and {"from", "to", "steps", "text", "shown"}."""
        m = self.RANGE.search(text)
        if m is None:
            return text, None
        unit = m.group("ub") or m.group("ua") or ""
        if unit and unit_of_text(unit) is None:
            unit = ""
        a, b = float(m.group("a")), float(m.group("b"))
        if a == b:
            return text, None
        steps = int(m.group("n")) if m.group("n") else self.DEFAULT_STEPS
        shown = f"{m.group('b')} {unit}".strip()
        return (text[:m.start()] + " " + shown + " " + text[m.end():],
                {"from": a, "to": b, "steps": steps, "text": m.group(0).strip(), "shown": shown})

    # ---------------------------------------------------------------------------------- gas, choices

    def _gas(self, text, context, merged):
        fields = [p for p in context.editable() if p.type == "gas"]
        found = {}
        for word, gas_id in GAS_WORDS.items():
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", text, re.IGNORECASE):
                found.setdefault(gas_id, word)
        if not fields or not found:
            return []
        if len(found) > 1:
            self.notes.append("Several gases are named (" + ", ".join(found.values()) + "): name one.")
            return []
        (gas_id, word), = found.items()
        merged[fields[0].name] = gas_id
        return [Proposal(fields[0].name, gas_id, "", f'"{word}" is the library gas {gas_id}')]

    def _choices(self, text, context, merged):
        proposals = []
        lowered = text.lower()
        bare = re.sub(r"\b(a|an|the)\s+", "", lowered)     # "nozzle with a plenum" = "nozzle with plenum"
        used = set()                                        # one word names one option ("sphere": the body, not the
                                                            # far-field shape that is also called Sphere)
        for _ in range(2):                                  # a second pass for choices that appear after another choice
            for p in context.editable():
                if p.type != "choice" or any(q.field == p.name for q in proposals):
                    continue
                if p.show_if is not None and not is_shown(p, merged, context.parameters):
                    continue
                hits = {}
                for option in p.options:
                    phrase = re.sub(r"\(.*?\)", "", option).strip().lower()
                    variants = (phrase, re.sub(r"^circular\s+", "", phrase),     # "cylinder" = "Circular cylinder"
                                re.sub(r"\s+body$", "", phrase))                 # "rocket" = "Rocket body"
                    for said in variants:
                        if len(said) >= 3 and (re.search(rf"(?<![a-z0-9-]){re.escape(said)}(?![a-z0-9-])", lowered)
                                               or re.search(rf"(?<![a-z0-9-]){re.escape(said)}(?![a-z0-9-])",
                                                            bare)):
                            hits[option] = said
                            break
                for option in list(hits):                   # "blunted cone" hides "cone"
                    if any(other != option and hits[option] in hits[other] for other in hits):
                        del hits[option]
                hits = {o: ph for o, ph in hits.items() if ph not in used}
                if len(hits) == 1:
                    (option, phrase), = hits.items()
                    used.add(phrase)
                    merged[p.name] = option
                    proposals.append(Proposal(p.name, option, "", f'"{phrase}" is an option of {p.label}'))
                elif len(hits) > 1:
                    self.notes.append(f"{p.label}: several options are named ({', '.join(hits)}): name one.")
        return proposals

    # ---------------------------------------------------------------------------------- plain words

    def _plain_shape(self, text, context, merged, proposals):
        """A plain shape word ("plane wing", "pointed nose", "spaceship") when no option is named in full."""
        from aeroflowsim.assistant.plain_words import shape_words
        shape = next((p for p in context.editable() if p.name == "shape" and p.type == "choice"), None)
        if shape is None or any(pr.field == "shape" for pr in proposals):
            return []
        found = shape_words(text)
        if found is None or found[0] not in shape.options:
            return []
        option, extra, meaning, words = found
        merged["shape"] = option
        out = [Proposal("shape", option, "", f'"{words}": {meaning}')]
        names = {p.name: p for p in context.parameters}
        for key, value in extra.items():
            if key in names:
                merged[key] = value
                unit = names[key].unit if names[key].is_number and names[key].unit not in ("-", "") else ""
                out.append(Proposal(key, value, unit, f'"{words}": {meaning}'))
        self.plain |= {pr.field for pr in out}
        return out

    def _plain_speeds(self, text, context, merged):
        """Speeds in words or with a speed unit -> the Mach number (a series if several). Returns (proposals, the text
        with those words blanked, so their numbers are not read again)."""
        from aeroflowsim.assistant.plain_words import speeds
        mach = next((p for p in context.editable() if p.name == "mach" and p.is_number), None)
        if mach is None:
            return [], text
        gas = next((merged.get(p.name) for p in context.parameters if p.type == "gas"), None) or "air"
        T = merged.get("T_inf") if isinstance(merged.get("T_inf"), (int, float)) else 288.15
        found = speeds(text, gas if isinstance(gas, str) else "air", float(T))
        if not found:
            return [], text
        for _m, _w, _r, (a, b) in sorted(found, key=lambda f: -f[3][0]):
            text = text[:a] + " " * (b - a) + text[b:]
        values = []
        for value, _w, reason, _span in found:
            if value not in [v for v, _u, _r in values]:
                values.append((value, "", reason))
        merged["mach"] = values[0][0]
        self.plain.add("mach")
        if len(values) > 1:
            self.series["mach"] = values
        return [Proposal("mach", values[0][0], "", values[0][2])], text

    # ---------------------------------------------------------------------------------- numbers

    def _numbers(self, text, context, merged):
        matches = [m for m in QUANTITY.finditer(text) if not is_designation(text, m)]
        fields = [p for p in context.editable() if p.is_number and is_shown(p, merged, context.parameters)]
        by_name = {p.name: p for p in fields}
        field_tokens = {p.name: tokens_of(p.label, p.name.replace(".", " ").replace("_", " ")) for p in fields}
        subject = {canonical(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in FILL and w not in STOP}

        def around(i, with_unit=True):
            """Label words next to number i: (left words, right words)."""
            m = matches[i]
            before = text[matches[i - 1].end() if i else 0:m.start()]
            after = text[m.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)]
            if not with_unit and m.group("unit"):
                after = f"{m.group('unit')} {after}"
            return side_words(before, "left"), side_words(after, "right")

        def candidates(i, interpretations):
            """[(score, i, input, how, matched)] for number i; interpretations: [(how, quantity, penalty)]."""
            out = []
            for how, quantity, penalty in interpretations:
                left, right = around(i, how is True)
                words = left + right
                adjacent = set(left[:1] + right[:1])
                for p in fields:
                    if dimension_of(p.unit) != quantity:
                        continue
                    value, matched = score(field_tokens[p.name], words, subject)
                    if matched and not adjacent & set(matched):
                        value *= 0.5            # the label words are not next to the number: weak evidence
                    elif matched and set(matched) == set(field_tokens[p.name]):
                        value = max(value, THRESHOLD)   # the input's whole label next to it ("diameter 1 m")
                    if matched and value >= THRESHOLD:
                        out.append((value - penalty, i, p, how, matched))
            return out

        def choose(pairs, chosen, taken_fields):
            for value, i, p, how, matched in sorted(pairs, key=lambda t: -t[0]):
                if i not in chosen and p.name not in taken_fields:
                    taken_fields.add(p.name)
                    chosen[i] = (p, how, f'"{matches[i].group(0).strip()}" next to "{" ".join(matched)}"')

        # 1. numbers with their written unit (or none for dimensionless inputs)
        pairs = []
        for i, m in enumerate(matches):
            unit = unit_of(m)
            # A unit word that is also an ordinary word ("in") may be a plain number; "2 mm" is always a length.
            ambiguous = unit is not None and m.group("unit").lower() in AMBIGUOUS_UNIT_WORDS
            ways = ([(True, unit.quantity, 0.0), (False, "dimensionless", 0.01)]
                    if ambiguous and unit.quantity not in BARE_DEFAULTS
                    else [(True, unit.quantity, 0.0)] if unit else [(False, "dimensionless", 0.01)])
            pairs += candidates(i, ways)
        chosen, taken_fields = {}, set()
        choose(pairs, chosen, taken_fields)
        # 2. a number written without a unit for an input that has one ("length = 1") takes the unit of a number of
        #    the same quantity in the message ("dia = 1m"); placed numbers only, so "m" was really meant as metres
        written = {}
        for i in sorted(chosen):
            if chosen[i][1] is True and unit_of(matches[i]) is not None:
                written.setdefault(unit_of(matches[i]).quantity, (unit_of(matches[i]), matches[i].group(0).strip()))
        bare = [i for i, m in enumerate(matches) if i not in chosen and not m.group("unit")]
        choose([c for i in bare for c in candidates(i, [("sibling", q, 0.02) for q in written])], chosen, taken_fields)
        # 3. lists: numbers joined only by commas / "and" / "or" ("Mach 1, 2 and 3", "at 10 and 20 bar")
        groups, current = [], [0] if matches else []
        for i in range(1, len(matches)):
            if LIST_GAP.match(text[matches[i - 1].end():matches[i].start()]):
                current.append(i)
            else:
                groups.append(current)
                current = [i]
        if current:
            groups.append(current)
        group_of = {i: g for g in groups for i in g}
        series = {}                                     # input -> [(number index, how, reason)] after the first
        best = {}
        for value, i, p, how, matched in sorted(pairs, key=lambda t: -t[0]):
            best.setdefault(i, (p, how, matched))
        for i, m in enumerate(matches):
            if i in chosen:
                continue
            g = group_of[i]
            placed = [j for j in g if j in chosen]
            if placed:                                  # an item of a list whose other item was placed
                p, how = chosen[placed[0]][0], chosen[placed[0]][1]
                unit = unit_of(m)
                if i in best and best[i][0].name != p.name:
                    continue                                # its own label words name another input
                if unit is not None:
                    if unit.quantity != dimension_of(p.unit):
                        continue                            # "10 bar, 300 K": not a list of one quantity
                    how = True
                else:
                    with_unit = [unit_of(matches[j]) for j in g if unit_of(matches[j]) is not None
                                 and unit_of(matches[j]).quantity == dimension_of(p.unit)]
                    how = ("list", with_unit[-1]) if with_unit else how
                series.setdefault(p.name, []).append((i, how, f'"{m.group(0).strip()}" in a list for {p.label}'))
            elif i in best and best[i][0].name in taken_fields:   # the same input named again: "mach 1 and mach 3"
                p, how, matched = best[i]
                series.setdefault(p.name, []).append((i, how, f'"{m.group(0).strip()}" next to "{" ".join(matched)}"'))
        listed = {j for items in series.values() for j, _h, _r in items}
        for i, (p, how, reason) in list(chosen.items()):    # the first item of "at 10 and 20 bar" gets the unit too
            if how is False and dimension_of(p.unit) != "dimensionless":
                continue
            if not matches[i].group("unit") and p.name in series and dimension_of(p.unit) != "dimensionless":
                later = [h for _j, h, _r in series[p.name] if isinstance(h, tuple)]
                if later:
                    chosen[i] = (p, later[0], reason)
        # 4. a pressure or temperature with no label at all
        for i, m in enumerate(matches):
            unit = unit_of(m)
            if i in chosen or i in listed or unit is None or unit.quantity not in BARE_DEFAULTS:
                continue
            left, right = around(i)
            if any(t not in GENERIC for t in left + right if any(t in field_tokens[p.name] for p in fields)):
                continue                                    # label words that name another input: do not guess
            for name in BARE_DEFAULTS[unit.quantity]:
                if name in by_name and name not in taken_fields:
                    taken_fields.add(name)
                    chosen[i] = (by_name[name], True, f'"{m.group(0).strip()}" has no label: taken as the '
                                                      f'{by_name[name].label.lower()}')
                    break
        # a list whose first item had no label but a later one did ("at 10 and 20 bar chamber pressure")
        for g in groups:
            placed = [j for j in g if j in chosen]
            for j in g:
                if j in chosen or j in listed or not placed:
                    continue
                p = chosen[placed[0]][0]
                unit = unit_of(matches[j])
                if j in best and best[j][0].name != p.name:
                    continue
                if unit is None and dimension_of(p.unit) != "dimensionless":
                    with_unit = [unit_of(matches[k]) for k in g if unit_of(matches[k]) is not None
                                 and unit_of(matches[k]).quantity == dimension_of(p.unit)]
                    if not with_unit:
                        continue
                    how = ("list", with_unit[-1])
                elif unit is not None and unit.quantity != dimension_of(p.unit):
                    continue
                else:
                    how = unit is not None
                series.setdefault(p.name, []).append((j, how, f'"{matches[j].group(0).strip()}" in a list for {p.label}'))
                listed.add(j)

        def proposal(i, p, how, reason):
            m = matches[i]
            number = float(m.group("num"))
            if p.is_integer and number == int(number):
                number = int(number)
            if isinstance(how, tuple):                      # ("list", unit): the unit written at the end of the list
                unit = how[1]
                reason += f"; unit {unit.name} of the list"
            elif how == "sibling":
                unit, shown = written[dimension_of(p.unit)]
                reason += f'; unit {unit.name} as in "{shown}"'
            else:
                unit = unit_of(m) if how else None
            return Proposal(p.name, number, unit.name if unit else "", reason)

        proposals = []
        for i, m in enumerate(matches):
            if i in listed:
                continue
            if i not in chosen:
                shown = m.group(0).strip()
                left, _right = around(i)
                if m.group("unit"):
                    self.notes.append(f'Could not place "{shown}": say what it is, e.g. "throat diameter {shown}".')
                elif left and any(t in field_tokens[p.name] for p in fields for t in left[:1]):
                    named = " ".join(reversed(left[:2]))
                    self.notes.append(f'Could not place "{named} {shown}": give its unit, e.g. "{named} {shown} m".')
                continue
            p, how, reason = chosen[i]
            if p.name not in series:
                proposals.append(proposal(i, p, how, reason))
                continue
            items = [proposal(j, p, h, r) for j, h, r in sorted([(i, how, reason)] + series[p.name],
                                                                   key=lambda t: t[0])]
            proposals.append(items[0])                      # the first value in the text: the first run
            self.series[p.name] = [(q.value, q.unit, q.reason) for q in items]
        order = {p.name: k for k, p in enumerate(context.parameters)}
        return sorted(proposals, key=lambda pr: order.get(pr.field, 0))
