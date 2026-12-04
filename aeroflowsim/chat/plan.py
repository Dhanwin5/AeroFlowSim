# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The run plan card: what will run, shown BEFORE anything runs (nothing runs without the user's click).

For the chat's project it lists
  * the inputs that matter to the user (the key inputs, the geometry numbers, the mesh choices), each with its value
    in the display units and WHERE IT CAME FROM: "your text", "you chose", "default", "smart rule" or "earlier";
    defaults the user did not set are listed openly, never hidden;
  * how many other (technical) inputs stay at the template's defaults;
  * the input problems that block the run (the same check as the workbench);
  * smart-rule suggestions with their reasons (aeroflowsim/smart_rules.py), never applied by themselves;
  * a rough estimate of time (and memory for 3D), from the same numbers as the AI connector (api.py).
"""

from aeroflowsim.chat.catalogue import TECHNICAL_GROUPS, key_inputs
from aeroflowsim.parameters import defaults, is_shown

SOURCES = {"text": "from your text", "chosen": "you chose", "default": "default", "rule": "smart rule",
           "earlier": "set earlier", "workbench": "set in the workbench", "finer": "finer mesh (independence check)"}


def value_text(p, value, prefs=None) -> tuple[str, str]:
    """(value, unit) of an input as the user sees it (display units of View > Units)."""
    from aeroflowsim.gui.panel_model import display_text, widget_spec
    if p.type == "bool":
        return ("yes" if value else "no"), ""
    if p.type == "gas":
        try:
            from aeroflowsim.gases import builtin_gas, is_builtin
            return (f"{builtin_gas(value).name} ({value})" if is_builtin(value) else str(value)), ""
        except (ValueError, KeyError, OSError):
            return str(value), ""
    if p.is_number:
        spec = widget_spec(p, prefs)
        return display_text(spec, value), ("" if spec.unit in ("", "-") else spec.unit)
    return str(value), ""


def plan_inputs(case, values) -> list:
    """The inputs listed on the card (shown ones only), in schema order."""
    params = case.parameters()
    listed = {p.name for p in key_inputs(case, values)}
    out = []
    for p in params:
        if not is_shown(p, values, params) or p.type in ("file", "boundaries", "tag_map", "text"):
            continue
        group = (p.group or "").lower()
        if p.name in listed or (p.step == "geometry" and p.is_number and group not in TECHNICAL_GROUPS):
            out.append(p)
        elif p.step == "mesh" and p.type == "choice" and group == "mesh":
            out.append(p)                                    # mesh type, preset: the user should see them
    return out


ROUGH_S_PER_CELL_ITERATION = {1: 1.5e-6, 2: 3e-6, 3: 8e-6}      # [s] the AI connector's numbers (api.py)
VISCOUS_FACTOR = 2.5
LONG_RUN_MINUTES = 10.0                                         # longer: the Run button says so


def estimate(project) -> dict:
    """{"cells", "minutes_at_most", "text", "long"} - rough upper bound: cells x max iterations x measured cost."""
    case, values = project.case, project.values
    cells, dim = None, (2 if getattr(case.schema, "euler_solver", False) else 1)
    mesh = None
    if project.status("mesh") == "ok":
        try:
            mesh = project.load_mesh()
        except (ValueError, OSError):
            mesh = None
    if mesh is not None:
        cells = int(getattr(mesh, "n_cells", 0) or 0) or None
        dim = int(getattr(mesh, "dim", dim))
    elif hasattr(case.module, "estimated_cells"):
        try:
            cells = int(case.estimated_cells(project.params()))
        except (ValueError, TypeError, KeyError, AttributeError):
            cells = None
    elif isinstance(values.get("n_cells"), int):
        cells = values["n_cells"]
    out = {"cells": cells, "minutes_at_most": None, "long": False}
    iterations = values.get("max_iter")
    if cells and iterations:
        per = ROUGH_S_PER_CELL_ITERATION.get(dim, 3e-6) * (VISCOUS_FACTOR if values.get("flow_model", "Euler") != "Euler"
                                                            else 1.0)
        minutes = cells * int(iterations) * per / 60.0
        out["minutes_at_most"] = minutes
        out["long"] = minutes > LONG_RUN_MINUTES
        when = "under a minute" if minutes < 1 else f"up to about {minutes:.0f} min"
        out["text"] = (f"about {cells:,} cells; {when} at most (rough upper bound: maximum iterations x cells x "
                       "measured cost; converged runs stop earlier)")
    elif cells:
        out["text"] = f"about {cells:,} cells"
    else:
        out["text"] = "the mesh size is known after meshing (part of Run)"
    return out


def blocking_problems(project) -> dict:
    """{label: message} of everything that stops a run: bad inputs, and a geometry the template cannot build
    (as the workbench's Geometry step checks it, e.g. a throat wider than the inlet)."""
    labels = {p.name: p.label for p in project.case.parameters()}
    problems = {labels.get(k, k): str(m) for k, m in project.problems().items()}
    if not problems and project.edited_geometry is None:
        from aeroflowsim.geometry_preview import geometry_preview
        try:
            geometry_preview(project.case, project.params_for(("geometry",)))
        except ValueError as error:
            problems["Geometry"] = str(error)
    return problems


def build_plan(project, sources: dict, prefs=None, mesh_for_rules=None) -> dict:
    """The data of a plan card (JSON-able). sources: {input key: (source id, reason)} of this chat."""
    from aeroflowsim.smart_rules import numerics_suggestions
    case, values = project.case, project.values
    base = defaults(case.parameters())
    rows = []
    for p in plan_inputs(case, values):
        source, reason = sources.get(p.name, ("default" if values.get(p.name) == base.get(p.name) else "earlier", ""))
        text, unit = value_text(p, values.get(p.name), prefs)
        rows.append({"key": p.name, "label": p.label, "value": text, "unit": unit, "source": source,
                     "source_text": SOURCES.get(source, source), "reason": reason, "group": p.group or ""})
    listed = {r["key"] for r in rows}
    params = case.parameters()
    others = [p for p in params if p.name not in listed and is_shown(p, values, params) and p.type != "boundaries"]
    changed = [p.label for p in others if values.get(p.name) != base.get(p.name)]
    problems = blocking_problems(project)
    try:
        suggestions = [{"title": s.title, "text": s.text, "reason": s.reason, "inputs": dict(s.inputs)}
                       for s in numerics_suggestions(case, project.params(), mesh_for_rules)
                       if s.kind == "input" and s.inputs and any(values.get(k) != v for k, v in s.inputs.items())]
    except (ValueError, KeyError, TypeError, AttributeError):
        suggestions = []
    from aeroflowsim.api import _plain
    for s in suggestions:
        s["inputs"] = _plain(s["inputs"])
    return {"template": case.name, "title": case.title, "rows": rows,
            "others": {"count": len(others), "changed": changed},
            "problems": problems, "suggestions": suggestions[:4], "estimate": estimate(project),
            "values": _plain(dict(values)), "has_solver": case.has_solver}
