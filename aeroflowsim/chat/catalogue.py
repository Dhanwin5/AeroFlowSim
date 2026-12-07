# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the chat knows, read from the templates themselves (zero code per template):

* **Templates in the chat:** a template whose folder has a `chat.toml` (words that name it, one short note). The file
  is not physics and not part of the template's fingerprint, so adding or editing it never makes results out of date.
  Other templates are named in the chat as "open it in the workbench for now".
* **Template chooser:** counts the template's words (chat.toml, its title, and for a template with a shape library
  the names of its shapes) in the message. One best template: chosen. A tie: the user picks with buttons. A template's
  choice is always traceable to words of the message (the same test checks a brain's choice).
* **Key inputs:** the inputs a chat asks for when the message does not give them: the gas, and the numbers and
  choices of the operating conditions (step "setup", outside the technical groups such as Numerics) and the
  geometry's top-level choice. Everything else keeps its default and is listed openly on the run plan card.
* **Result requests:** a fixed catalogue (numbers, contour, wall, residuals, axis, mesh, compare, export, report,
  trust, finer mesh) and the words that ask for each, and the words that name key numbers and fields.
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from aeroflowsim.discovery import CASES_DIR, find_cases
from aeroflowsim.parameters import is_shown

CHAT_FILE = "chat.toml"
# Groups whose inputs are technical: never asked in the chat (defaults, listed on the plan card, editable there).
TECHNICAL_GROUPS = {"numerics", "solver", "mesh", "flow model", "boundary conditions", "inflation layers",
                    "prism layers", "reference values", "domain", "far field", "mesh file"}
ASKED_TYPES = ("float", "int", "gas", "choice")
STOP_WORDS = {"the", "and", "with", "flow", "from", "into", "through", "inside", "case", "steady", "your", "own",
              "of", "a", "an", "in", "or", "for", "to", "by", "on", "default", "gas", "compared", "its"}


@dataclass
class ChatTemplate:
    name: str                   # folder name, e.g. "nozzle_axi"
    title: str                  # schema.toml name
    note: str                   # one line for its button
    words: list                 # lower-case words / phrases that name it
    in_chat: bool               # True: has chat.toml (set up and run in the chat)
    case: object                # the Case
    preferred: bool = False     # chat.toml "preferred": chosen when it ties with others (they become "instead" chips)
    instead: str = ""           # chat.toml "instead": the chip that picks this template instead ("Quick 1D estimate")
    ask: list | None = None     # chat.toml "ask": the key inputs asked when the text does not give them (the others
                                # keep their sensible defaults, editable on the plan card); None: ask every key input


def _chat_toml(folder) -> dict | None:
    path = Path(folder) / CHAT_FILE
    if not path.is_file():
        return None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8")).get("chat", {})
    except (tomllib.TOMLDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def title_words(title: str) -> list:
    return [w for w in re.findall(r"[a-z0-9][a-z0-9\-]*", title.lower()) if w not in STOP_WORDS and len(w) >= 2]


def templates(cases_dir=None) -> dict[str, ChatTemplate]:
    """Every template with a solver, in discovery order: {name: ChatTemplate}."""
    out = {}
    for name, case in find_cases(Path(cases_dir or CASES_DIR))[0].items():
        if not case.has_solver:
            continue
        info = _chat_toml(case.folder)
        words = [str(w).lower() for w in (info or {}).get("words", []) if isinstance(w, str)]
        words += [w for w in title_words(case.title) if w not in words]
        out[name] = ChatTemplate(name, case.title, str((info or {}).get("note", "")), words, info is not None, case,
                                 bool((info or {}).get("preferred", False)), str((info or {}).get("instead", "")),
                                 [str(k) for k in (info or {})["ask"]] if isinstance((info or {}).get("ask"), list)
                                 else None)
    return out


def _said(phrase: str, text: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


def shape_options(case) -> list:
    """The shape library's options of a template with a 'shape' input (empty for other templates)."""
    p = next((q for q in case.parameters() if q.name == "shape" and q.type == "choice"), None)
    return list(p.options) if p is not None else []


def template_score(t: ChatTemplate, text: str) -> tuple[int, list]:
    """(score, the words of the text that name the template)."""
    from aeroflowsim.assistant.context import option_named
    low = " ".join(text.lower().split())
    found = [w for w in t.words if _said(w, low)]
    shapes = [option for option in shape_options(t.case) if option_named(option, low)]
    found += shapes[:1]                     # the shape library names the body once, however many shapes fit the words
    dimension_words = {w for words in DIMENSION_WORDS.values() for w in words}
    found = [w for w in found if w not in dimension_words]     # "3D" alone names no template, it only decides below
    score = len(found)
    said = next((d for d, words in DIMENSION_WORDS.items() if any(_said(w, low) for w in words)), None)
    if found and said is not None:          # "in 3D" / "2D" decides between the 2D and the 3D template of a body
        score += DIMENSION_BONUS if template_dimension(t) == said else -DIMENSION_BONUS
    elif found and template_dimension(t) == 3:
        score -= DIMENSION_BONUS            # a 3D run (minutes to hours) only when the text asks for 3D
    return max(score, 0), found


DIMENSION_WORDS = {3: ("3d", "3-d", "three dimensional", "three-dimensional"),
                   2: ("2d", "2-d", "two dimensional", "two-dimensional")}
DIMENSION_BONUS = 2


def template_dimension(t) -> int:
    """2 or 3 (3D templates end in _3d; the 1D ones count as 2 here: "2D" never names them, "3D" never either)."""
    return 3 if t.name.endswith("_3d") else 2


@dataclass
class Choice:
    chosen: str | None          # the template, when one is clearly named
    candidates: list            # tied best templates in the chat (to ask with buttons)
    elsewhere: str | None       # a template NOT in the chat that the text names better (open it in the workbench)
    words: list                 # the words that chose it
    alternatives: list = None   # the tied templates not chosen because `chosen` is preferred (offered as chips)


def choose_template(text: str, catalogue: dict) -> Choice:
    """The template a message names (see the module text)."""
    scores = {name: template_score(t, text) for name, t in catalogue.items()}
    chat = {n: s for n, s in scores.items() if catalogue[n].in_chat and s[0] > 0}
    other = {n: s for n, s in scores.items() if not catalogue[n].in_chat and s[0] > 0}
    best = max((s[0] for s in chat.values()), default=0)
    best_other = max(other.items(), key=lambda kv: kv[1][0], default=None)
    if best_other is not None and best_other[1][0] > best:
        return Choice(None, [], best_other[0], best_other[1][1])
    tied = [n for n, s in chat.items() if s[0] == best and best > 0]
    if len(tied) > 1 and propulsion(text):        # "chamber pressure", "thrust", "Isp": never a body in a free stream
        tied = [n for n in tied if "nozzle" in catalogue[n].words] or tied
    if len(tied) == 1:
        return Choice(tied[0], tied, None, chat[tied[0]][1])
    preferred = [n for n in tied if catalogue[n].preferred]
    if len(preferred) == 1:                         # the recommended one; the others as "instead" chips
        return Choice(preferred[0], tied, None, chat[preferred[0]][1], [n for n in tied if n != preferred[0]])
    return Choice(None, tied, None, [])


PROPULSION_WORDS = ("chamber pressure", "thrust", "isp", "specific impulse", "throat", "thruster", "mass flow",
                    "expansion ratio", "area ratio", "exit pressure")


def propulsion(text) -> bool:
    """The text asks about a nozzle's own numbers (thrust, Isp, chamber pressure, throat)."""
    low = " ".join(str(text).lower().split())
    return any(_said(w, low) for w in PROPULSION_WORDS)


def traceable_template(name: str, text: str, catalogue: dict) -> bool:
    """A brain's template choice is allowed only if the message names it (at least one of its words)."""
    t = catalogue.get(name)
    return t is not None and t.in_chat and template_score(t, text)[0] > 0


# ---------------------------------------------------------------------------------- key inputs

def key_inputs(case, values) -> list:
    """The inputs the chat asks for when the message does not give them (in schema order; shown ones only)."""
    params = case.parameters()
    out = []
    for p in params:
        if p.type not in ASKED_TYPES or not is_shown(p, values, params):
            continue
        group = (p.group or "").lower()
        if group in TECHNICAL_GROUPS or p.step == "mesh":
            continue
        if p.step == "geometry" and not (p.type == "choice" and p.show_if is None):
            continue                                # geometry numbers: defaults, listed on the plan card
        out.append(p)
    return out


# ---------------------------------------------------------------------------------- result requests

KINDS = ("numbers", "contour", "wall", "residuals", "axis", "mesh", "compare", "csv", "vtu", "report", "trust",
         "finer_mesh", "surface")
KIND_TITLES = {"numbers": "Key numbers", "contour": "Contour", "wall": "Wall pressure", "residuals": "Residuals",
               "axis": "Along the axis", "mesh": "Mesh", "compare": "Compare runs", "csv": "Export CSV",
               "vtu": "Export for ParaView", "report": "Report", "trust": "Can you trust it?",
               "finer_mesh": "Check with a finer mesh", "surface": "On the walls (3D)"}
# Words that ask for each kind (checked in this order; the first that matches wins).
KIND_WORDS = (
    ("finer_mesh", ("finer mesh", "mesh independence", "mesh independent", "grid independence", "mesh study",
                    "refine the mesh", "mesh convergence", "gci")),
    ("trust", ("trust", "reliable", "accurate", "valid", "believe", "confidence", "how good")),
    ("compare", ("compare", "comparison", "difference", "versus", "before and after")),
    ("report", ("report", "pdf", "html")),
    ("vtu", ("paraview", "vtu", "vtk", "tecplot")),
    ("csv", ("csv", "spreadsheet", "excel", "export")),
    ("residuals", ("residual", "convergence history", "converge")),
    ("axis", ("along the axis", "on the axis", "centreline", "centerline", "line probe", "probe", "axis")),
    ("wall", ("wall pressure", "pressure along the wall", "along the wall", "pressure distribution", "cp along",
              "surface pressure", "wall", "cp distribution")),
    ("mesh", ("mesh", "grid", "cells")),
    ("contour", ("contour", "field", "picture", "plot", "show", "map", "colour", "color", "image", "view")),
    ("numbers", ("number", "numbers", "result", "results", "value", "what is", "what's", "how much", "how big")),
)
# Words that name a field of the flow (picture of that field).
FIELD_WORDS = (("schlieren", "schlieren"), ("pressure coefficient", "Cp"), ("mach", "M"), ("temperature", "T"),
               ("density", "rho"), ("velocity", "speed"), ("speed", "speed"), ("total pressure", "p0"),
               ("entropy", "s"), ("pressure", "p"))
# Words that name key numbers: (word, prefixes of key-number names). Generic over templates: a template that reports
# a key number with one of these names is understood without code.
NUMBER_WORDS = (("specific impulse", ("Isp",)), ("isp", ("Isp",)), ("thrust coefficient", ("Cf",)),
                ("thrust", ("F_vacuum", "F_at_p_back", "F_", "thrust")),
                # plain words (the walk-through, 7 Dec 2026: "how much push does a small gas thruster give")
                ("push", ("F_vacuum", "F_at_p_back", "F_", "thrust")),
                ("pushes", ("F_vacuum", "F_at_p_back", "F_", "thrust")),
                ("force", ("F_vacuum", "F_at_p_back", "F_", "thrust")),
                ("efficiency", ("Isp",)), ("efficient", ("Isp",)),
                ("how much gas", ("mdot",)), ("gas flow", ("mdot",)), ("gas use", ("mdot",)),
                ("propellant", ("mdot",)), ("flow rate", ("mdot",)),
                ("mass flow", ("mdot",)), ("mass-flow", ("mdot",)), ("discharge", ("discharge", "Cd_nozzle")),
                ("exit mach", ("M_exit",)), ("exit pressure", ("p_exit",)), ("exit temperature", ("T_exit",)),
                ("exit velocity", ("u_exit",)), ("lift", ("Cl", "lift")), ("drag", ("Cd", "drag")),
                ("moment", ("Cm",)), ("shock", ("x_shock", "shock")))


def request_kind(text: str) -> str | None:
    """The result request a message makes, or None."""
    low = " ".join(text.lower().split())
    for kind, words in KIND_WORDS:
        if any(_said(w, low) for w in words):
            return kind
    if asked_numbers(low):
        return "numbers"
    return None


def field_of(text: str) -> str | None:
    low = " ".join(text.lower().split())
    for word, name in FIELD_WORDS:
        if _said(word, low):
            return name
    return None


def asked_numbers(text: str) -> list:
    """Key-number name prefixes the text asks about ("what thrust?" -> F_vacuum, F_at_p_back, ...)."""
    low = " ".join(text.lower().split())
    found = []
    for word, prefixes in NUMBER_WORDS:
        if _said(word, low):
            found += [p for p in prefixes if p not in found]
    return found


def matches(name: str, prefixes) -> bool:
    return any(name == p or name.startswith(p) for p in prefixes)
