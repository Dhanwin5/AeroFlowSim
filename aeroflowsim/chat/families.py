# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shape families for "draw ..." and plain sentences ("air flow around my car"): the words pick a FAMILY, AeroFlowSim
draws its shapes exactly from the shape library (aeroflowsim/shapes/, rule 17, every shape tested).

Measured on 6 Dec 2026: a small local model asked to draw a car freely drew a rectangle and a triangle, and no model
drew a usable wing section. So the brain no longer draws for these: the plain words (or, for words the table does not
know, a model choosing ONE family name from the list) pick the family, and the chat shows three variations of it as
exact pictures, labelled in plain words, at the usual size of each (the user never needs a number). The pick becomes
the external_2d template's shape and inputs; "Longer / Shorter / Taller / Lower" and words such as "a bit longer" or
"more like a van" adjust it. Shapes outside the families keep the experimental free drawing (chat/sketch_form.py).
"""

import re
from dataclasses import dataclass, field

SCALE = 1.1                     # one "Longer" / "Taller" click: +10 %


@dataclass
class Variant:
    label: str                  # plain words: "A family saloon"
    shape: str                  # the shape library's name (the external_2d option)
    inputs: dict                # {input key: value} on top of the shape's defaults (keys "<stem>.<key>")
    words: tuple = ()           # words that ask for this one ("van", "suv")


@dataclass
class Family:
    name: str
    words: str                  # a regular expression of the words that name the family
    variants: list              # the first three are shown; the rest come with "Show more" or by name
    length: str = ""            # input that "Longer" / "Shorter" scales
    height: str = ""            # input that "Taller" / "Lower" scales (or its inverse, see `height_inverse`)
    height_inverse: bool = False    # True: "Taller" divides (a fineness ratio L / D)
    speed: tuple = ()           # the speed button the chat offers first (label, Mach or None, m/s or None)
    note: str = ""
    extra: list = field(default_factory=list)
    speeds: list = field(default_factory=list)  # the speed buttons of the family instead of Mach 1 / Mach 2
    steps: dict = field(default_factory=dict)   # {"length" | "height": (step up, step down) [m]}: absolute steps


CAR = Family(
    "car", r"\b(?:car|cars|saloon|sedan|hatchback|fastback|notchback|estate|suv|van|minivan|automobile|vehicle|"
           r"ahmed|drivaer)\b",
    # the DrivAer generic car's three rear shapes first (the reference of car aerodynamics; shapes/car_profile.toml)
    [Variant("A saloon (notchback)", "Car side profile",
             {"car_profile.kind": "Notchback", "car_profile.length": 4.6, "car_profile.height": 1.42},
             ("saloon", "sedan", "notchback", "family car")),
     Variant("A fastback (sloping roof)", "Car side profile",
             {"car_profile.kind": "Fastback", "car_profile.length": 4.6, "car_profile.height": 1.42},
             ("fastback", "hatchback", "hatch", "coupe", "sports car")),
     Variant("An estate car (estateback)", "Car side profile",
             {"car_profile.kind": "Estateback", "car_profile.length": 4.6, "car_profile.height": 1.45},
             ("estate", "estateback", "wagon", "station wagon")),
     Variant("An SUV", "Car side profile",
             {"car_profile.kind": "SUV", "car_profile.length": 4.6, "car_profile.height": 1.70},
             ("suv", "4x4", "jeep", "crossover")),
     Variant("A van", "Car side profile",
             {"car_profile.kind": "Van", "car_profile.length": 5.0, "car_profile.height": 1.95},
             ("van", "minivan", "people carrier", "bus")),
     Variant("The Ahmed body (the simple test car)", "Ahmed body (simplified car)",
             {"ahmed_body.slant_angle": 25.0}, ("ahmed", "test car", "simplified car"))],
    length="car_profile.length", height="car_profile.height",
    # one step = the DrivAerNet++ morphing bounds (Elrefaie et al. 2024, arXiv 2406.09624, Table 5): car length
    # -60 to +130 mm, roof height -60 to +90 mm, the range of its 8,000 realistic variants of one car
    steps={"length": (0.13, -0.06), "height": (0.09, -0.06)},
    speed=("Motorway speed (130 km/h)", None, 130 / 3.6),
    speeds=[("Motorway speed (130 km/h)", None, 130 / 3.6), ("Town speed (50 km/h)", None, 50 / 3.6),
            ("Racing car (300 km/h)", None, 300 / 3.6)],
    note="On the road by default (the road under the car is a slip wall, at its ride height); \"In free air\" is one "
         "click. A 2D side view: no wheels.")

AIRSHIP = Family(
    "airship", r"\b(?:airship|blimp|zeppelin|dirigible)\b",
    [Variant("A typical airship", "Airship hull", {"airship.fineness_ratio": 4.0, "airship.length": 60.0}),
     Variant("A short, round airship", "Airship hull", {"airship.fineness_ratio": 3.0, "airship.length": 40.0},
             ("blimp", "round")),
     Variant("A long, slender airship", "Airship hull", {"airship.fineness_ratio": 6.0, "airship.length": 120.0},
             ("zeppelin", "slender", "long"))],
    length="airship.length", height="airship.fineness_ratio", height_inverse=True,
    speed=("Airship speed (100 km/h)", None, 100 / 3.6))

WING = Family(
    "wing", r"\b(?:glider|bird|wing|wings|airfoil|aerofoil)\b",
    [Variant("A bird-like wing (thin, strongly curved: NACA 6409)", "NACA 4-digit airfoil",
             {"naca4.digits": "6409", "naca4.chord": 0.3}, ("bird",)),
     Variant("A glider wing (NACA 4412)", "NACA 4-digit airfoil", {"naca4.digits": "4412", "naca4.chord": 1.0},
             ("glider",)),
     Variant("A symmetric wing (NACA 0012)", "NACA 4-digit airfoil", {"naca4.digits": "0012", "naca4.chord": 1.0},
             ("symmetric", "plane", "aircraft"))],
    length="naca4.chord",
    speed=("Glider speed (100 km/h)", None, 100 / 3.6))

MISSILE = Family(
    "missile", r"\b(?:missile|bullet|projectile|shell|rocket|rockets)\b",
    [Variant("A model rocket (ogive nose, body, boat-tail)", "Rocket body (nose, body, boat-tail)",
             {"rocket_body.kind": "Tangent ogive", "rocket_body.nose_length": 0.12, "rocket_body.diameter": 0.04,
              "rocket_body.body_length": 0.45, "rocket_body.boattail_length": 0.0,
              "rocket_body.base_diameter": 0.04}, ("model rocket", "rocket")),
     Variant("A missile (von Karman nose, long body)", "Rocket body (nose, body, boat-tail)",
             {"rocket_body.kind": "Von Karman (LD-Haack)", "rocket_body.nose_length": 0.6,
              "rocket_body.diameter": 0.2, "rocket_body.body_length": 2.4, "rocket_body.boattail_length": 0.0,
              "rocket_body.base_diameter": 0.2}, ("missile",)),
     Variant("A bullet (ogive nose with a cylinder)", "Nose cone (ogive, Haack, power series)",
             {"nose_cone.kind": "Tangent ogive", "nose_cone.length": 0.02, "nose_cone.base_diameter": 0.009,
              "nose_cone.afterbody_length": 0.012}, ("bullet", "shell", "projectile"))],
    note="Fins are not part of a 2D (axisymmetric) body: a finned rocket needs the 3D template.",
    speed=("Model rocket (about 100 m/s)", None, 100.0))

FAMILIES = [CAR, AIRSHIP, WING, MISSILE]
ADJUST = {"longer": ("length", SCALE), "shorter": ("length", 1 / SCALE), "taller": ("height", SCALE),
          "higher": ("height", SCALE), "lower": ("height", 1 / SCALE), "flatter": ("height", 1 / SCALE),
          "thicker": ("height", SCALE), "thinner": ("height", 1 / SCALE)}
CHIPS = ("Longer", "Shorter", "Taller", "Lower")


def by_name(name):
    return next((f for f in FAMILIES if f.name == name), None)


def match(text):
    """The family whose words the text says (the first in FAMILIES order: a car before a wing), or None."""
    low = " ".join(str(text).lower().split())
    for family in FAMILIES:
        if re.search(family.words, low):
            return family
    return None


def ordered(family, text):
    """The family's variants with the one the text names first ("an SUV" -> SUV first), three shown."""
    low = " ".join(str(text).lower().split())
    named = [v for v in family.variants if any(re.search(rf"\b{re.escape(w)}\b", low) for w in v.words)]
    rest = [v for v in family.variants if v not in named]
    return (named + rest)[:3] if named else family.variants[:3]


def variant_named(family, text):
    """The variant a later message asks for ("more like a van"), or None."""
    low = " ".join(str(text).lower().split())
    return next((v for v in family.variants if any(re.search(rf"\b{re.escape(w)}\b", low) for w in v.words)), None)


def adjustment(text):
    """("length" | "height", factor) of "a bit longer", "make it taller", or None. "a lot" = two steps, "a bit" one."""
    low = " ".join(str(text).lower().split())
    for word, (what, factor) in ADJUST.items():
        if re.search(rf"\b{word}\b", low):
            if re.search(r"\b(?:a lot|much|far)\b", low):
                factor = factor ** 2
            return what, factor
    return None


def values_of(variant):
    """The template inputs of a variant: the shape and its inputs on top of the shape's defaults."""
    from aeroflowsim.parameters import defaults
    from aeroflowsim.shapes import shape_by_name
    shape = shape_by_name(variant.shape)
    stem = next(iter(variant.inputs), "").split(".")[0] if variant.inputs else ""
    base = {f"{stem}.{k}": v for k, v in defaults(shape.inputs).items()} if stem else {}
    return {"shape": variant.shape, **base, **variant.inputs}


def outline(shape_name, values):
    """(outline (N, 2), length, height) of a shape for the picture: the library's exact profile (an axisymmetric
    body drawn whole, as it is meshed and seen)."""
    import numpy as np
    from aeroflowsim.shapes import shape_by_name
    shape = shape_by_name(shape_name)
    stem = next((k.split(".")[0] for k in values if "." in k), "")
    inputs = {k.split(".", 1)[1]: v for k, v in values.items() if k.startswith(stem + ".")}
    from aeroflowsim.parameters import defaults
    prof = shape.profile({**defaults(shape.inputs), **inputs})
    pts = np.vstack([prof.points, prof.points[:1]])
    size = np.ptp(prof.points, axis=0)
    return pts, float(size[0]), float(size[1])


def scaled(shape_name, values, factor):
    """The values with every length of the shape (unit m, or its "scale") times `factor` (its proportions kept)."""
    from aeroflowsim.shapes import shape_by_name
    shape = shape_by_name(shape_name)
    stem = next((k.split(".")[0] for k in values if "." in k), "")
    out = dict(values)
    for p in shape.inputs:
        key = f"{stem}.{p.name}"
        if key in out and (p.unit == "m" or p.name == "scale") and isinstance(out[key], (int, float)):
            out[key] = round(float(out[key]) * factor, 9)
    return out


def card_candidates(variants, wanted_length=None):
    """The candidates of the pick card: {"name", "length", "height", "outline", "values"} (exact library shapes).
    wanted_length [m]: a length the text gives ("4.5 m long"): each shape scaled to it, proportions kept."""
    out = []
    for v in variants:
        values = values_of(v)
        pts, length, height = outline(v.shape, values)
        if wanted_length and length > 0 and abs(wanted_length / length - 1.0) > 1e-6:
            values = scaled(v.shape, values, wanted_length / length)
            pts, length, height = outline(v.shape, values)
        out.append({"name": v.label, "length": length, "height": height, "outline": pts.round(6).tolist(),
                    "values": values, "shape": v.shape})
    return out
