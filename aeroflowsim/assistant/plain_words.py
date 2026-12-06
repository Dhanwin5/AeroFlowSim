# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Plain words: how people say speeds and shapes when they do not write "Mach 2, shape = nose cone".

Used by the Rules reader (assistant/rules.py, so guided mode understands them) and by the chat's template chooser.
Everything here is a fixed table, read from the user's own words; nothing is guessed:

* **Speeds said in words** - "the speed of sound" = Mach 1, "twice / three times the speed of sound" = Mach 2 / 3,
  "half the speed of sound" = Mach 0.5. The Mach number is traced to those words ("from your text").
* **Speeds with a unit** - "300 km/h", "90 m/s", "200 mph", "150 knots": converted to a Mach number with the speed of
  sound of the free stream, a = sqrt(gamma R T) (the gas and the static temperature of the case; air at 288.15 K by
  default). The reason says the conversion.
* **Speed words without a number** - "supersonic", "hypersonic", "model rocket": NOT a number. The chat asks "How fast
  does it fly?" and offers a fitting button first (Mach 2, Mach 6, about 100 m/s).
* **Shape words** - "plane wing" = a NACA 4-digit airfoil, "pointed nose" = a nose cone, "spaceship coming back" /
  "re-entry" = the sphere-cone capsule, "bullet" = an ogive nose with a cylinder.
* **Topics** - "a shock wave" with no body = the classic oblique-shock picture: a 10 deg wedge at Mach 2; a spaceship
  coming back = the capsule at Mach 6 with an honest note (no high-temperature gas effects in this version). These
  values are suggestions of a rule (shown as such on the plan card), never "from your text".
"""

import math
import re

# ------------------------------------------------------------------------------------------------------------ speeds

MULTIPLES = {"half": 0.5, "once": 1.0, "twice": 2.0, "double": 2.0, "two times": 2.0, "three times": 3.0,
             "triple": 3.0, "four times": 4.0, "five times": 5.0, "six times": 6.0, "seven times": 7.0,
             "eight times": 8.0, "ten times": 10.0}
SPEED_OF_SOUND = re.compile(
    r"(?P<mult>(?:\d+(?:\.\d+)?\s*(?:times|x))|" + "|".join(re.escape(k) for k in sorted(MULTIPLES, key=len,
                                                                                         reverse=True))
    + r")?\s*(?:the\s+)?" + r"(?P<sound>speed\s+of\s+sound|sound\s+speed|sonic\s+speed)", re.IGNORECASE)

SPEED_UNITS = {"km/h": 1 / 3.6, "kmh": 1 / 3.6, "kph": 1 / 3.6, "km per hour": 1 / 3.6, "kilometres per hour": 1 / 3.6,
               "kilometers per hour": 1 / 3.6, "m/s": 1.0, "metres per second": 1.0, "meters per second": 1.0,
               "mph": 0.44704, "miles per hour": 0.44704, "knots": 0.514444, "knot": 0.514444, "kn": 0.514444}
SPEED = re.compile(r"(?<![\w.])(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>" + "|".join(
    re.escape(u) for u in sorted(SPEED_UNITS, key=len, reverse=True)) + r")(?![A-Za-z])", re.IGNORECASE)

# speed words with no number: the chat asks, offering this first (label, Mach or None, metres per second or None)
SPEED_HINTS = [(re.compile(r"\bhypersonic\b", re.I), ("Hypersonic (Mach 6)", 6.0, None)),
               (re.compile(r"\bsupersonic\b", re.I), ("Supersonic (Mach 2)", 2.0, None)),
               (re.compile(r"\bmodel\s+rocket\b", re.I), ("Model rocket (about 100 m/s)", None, 100.0)),
               (re.compile(r"\b(?:car|cars|saloon|sedan|hatchback|suv|van)\b", re.I),
                ("Motorway speed (130 km/h)", None, 130 / 3.6)),
               (re.compile(r"\bsubsonic\b", re.I), ("Subsonic (Mach 0.5)", 0.5, None))]
SPEED_OPTIONS = [("Speed of sound (Mach 1)", 1.0, None), ("Twice the speed of sound (Mach 2)", 2.0, None)]


def sound_speed(gas="air", T=288.15) -> float:
    """[m/s] a = sqrt(gamma R T) of a library gas (air if it is not a library gas)."""
    from aeroflowsim.gases.library import gas_model
    try:
        model = gas_model(gas)
    except Exception:           # noqa: BLE001 - a custom gas file not found here: the speed of sound of air
        model = gas_model("air")
    return float(model.sound_speed(T))


def speeds(text, gas="air", T=288.15) -> list:
    """[(Mach, the words, reason, (start, end))] of every speed said in the text, in order."""
    out = []
    for m in SPEED_OF_SOUND.finditer(text):
        mult = (m.group("mult") or "").strip().lower()
        if not mult:
            factor = 1.0
        elif mult in MULTIPLES:
            factor = MULTIPLES[mult]
        else:
            factor = float(re.match(r"\d+(?:\.\d+)?", mult).group(0))
        words = m.group(0).strip()
        out.append((factor, words, f'"{words}" = Mach {factor:g}', m.span()))
    for m in SPEED.finditer(text):
        number = float(m.group("num").replace(",", "."))
        unit = m.group("unit").lower()
        v = number * SPEED_UNITS[unit]                            # [m/s]
        a = sound_speed(gas, T)
        mach = v / a
        words = m.group(0).strip()
        out.append((round(mach, 4), words, f'"{words}" = {v:.4g} m/s = Mach {mach:.3g} (speed of sound {a:.4g} m/s '
                                           f'at {T:.5g} K)', m.span()))
    return sorted(out, key=lambda s: s[3][0])


def speed_hint(text):
    """The first fitting speed button for a text that names no speed ("supersonic", "model rocket"), or None."""
    for pattern, hint in SPEED_HINTS:
        if pattern.search(text):
            return hint
    return None


def typed_speed(text, gas="air", T=288.15):
    """(Mach, reason) of a speed typed in a box: "300 km/h", "90 m/s", "1.5", "Mach 2", "twice the speed of sound";
    None if it is not a speed."""
    text = " ".join(str(text).split())
    found = speeds(text, gas, T)
    if found:
        return found[0][0], found[0][2]
    m = re.fullmatch(r"(?:mach\s*)?(\d+(?:[.,]\d+)?)", text, re.I)
    if m:
        value = float(m.group(1).replace(",", "."))
        return value, f'"{text}" = Mach {value:g}'
    return None


# ------------------------------------------------------------------------------------------------------------ shapes

NOSE_CONE = "Nose cone (ogive, Haack, power series)"
CAPSULE = "Sphere-cone capsule"
NACA4 = "NACA 4-digit airfoil"
WEDGE = "Wedge"

# (pattern, shape option, extra inputs, the words' meaning) - the first that matches wins
SHAPE_WORDS = [
    (r"\b(?:space\s*ship|spacecraft|space\s+capsule|re-?\s*entry|capsule)\b", CAPSULE, {},
     "a capsule coming back from space"),
    (r"\bbullet\b", NOSE_CONE, {"nose_cone.kind": "Tangent ogive", "nose_cone.afterbody_length": 2.0},
     "a bullet: an ogive nose with a cylinder behind it"),
    (r"\b(?:pointed|pointy|sharp)\s+nose\b|\bnose\s+(?:of\s+a\s+)?(?:rocket|missile)\b", NOSE_CONE, {},
     "a pointed nose: a nose cone"),
    (r"\b(?:plane|aeroplane|airplane|aircraft|glider)\s+wing\b|\bwing\s+(?:section|profile)\b|\bwing\b", NACA4, {},
     "a wing: a NACA 4-digit airfoil (0012 unless you give the digits)"),
]


def shape_words(text):
    """(shape option, extra inputs, meaning, the words) of the first plain shape word in the text, or None."""
    for pattern, option, extra, meaning in SHAPE_WORDS:
        m = re.search(pattern, text, re.I)
        if m:
            return option, dict(extra), meaning, m.group(0)
    return None


# ------------------------------------------------------------------------------------------------------------ topics

HOT_WORDS = re.compile(r"\b(?:hot|heat|heating|temperature|burn|burns|melt)\b", re.I)
SHOCK_WORDS = re.compile(r"\bshock\s*(?:wave|waves)?\b|\bsonic\s+boom\b", re.I)
REENTRY = "a capsule coming back flies hypersonic: Mach 6 to start (change it on the plan card)"
REENTRY_NOTE = ("No high-temperature gas effects in this version (no dissociation or ionisation of the air): the nose "
                "temperature is the ideal-gas stagnation value, T0 = T (1 + (gamma - 1)/2 M^2), an upper bound of the "
                "real one.")
SHOCK = "the classic oblique-shock picture: a 10 deg wedge at Mach 2"


def topic(text, shape=None, has_speed=False):
    """Rule values for a plain topic: {"shape", "inputs": {input: value}, "reason", "note"} or None. shape: the
    shape the text already names (then a shock topic adds only the speed)."""
    if shape == CAPSULE or (shape is None and re.search(SHAPE_WORDS[0][0], text, re.I)):
        if has_speed:
            return {"shape": CAPSULE, "inputs": {}, "reason": "", "note": REENTRY_NOTE if HOT_WORDS.search(text)
                    else ""}
        return {"shape": CAPSULE, "inputs": {"mach": 6.0}, "reason": REENTRY, "note": REENTRY_NOTE}
    if SHOCK_WORDS.search(text) and not re.search(r"\bshock\s+tube\b", text, re.I):
        out = {"shape": shape or WEDGE, "inputs": {}, "reason": SHOCK, "note": ""}
        if (shape or WEDGE) == WEDGE:
            out["inputs"]["wedge.half_angle"] = 10.0
        if not has_speed:
            out["inputs"]["mach"] = 2.0
        return out
    return None


CAR_WORDS = re.compile(r"\b(?:car|cars|saloon|sedan|hatchback|suv|van|lorry|truck)\b", re.I)
