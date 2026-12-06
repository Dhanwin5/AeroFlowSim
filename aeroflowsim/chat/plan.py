# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The run plan card: what will run, shown BEFORE anything runs (nothing runs without the user's click).

For the chat's project it lists
  * the inputs that matter to the user (the key inputs, the geometry numbers, the mesh choices), each with its value
    in the display units and WHERE IT CAME FROM: "your text", "you chose", "default", "smart rule" or "earlier";
    defaults the user did not set are listed openly, never hidden;
  * the flow model (physics: always a row), and EVERY other input that differs from the template's default as its own
    row with its source (so the card shows everything that will run differently from the defaults);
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
        elif p.name in PHYSICS_INPUTS:
            out.append(p)                                    # the physics that runs: never only in "other settings"
    return out


PHYSICS_INPUTS = ("flow_model",)


def changed_inputs(case, values, listed) -> list:
    """Shown inputs not on the card yet whose value differs from the template's default (schema order)."""
    params = case.parameters()
    base = defaults(params)
    return [p for p in params if p.name not in listed and is_shown(p, values, params)
            and p.type not in ("file", "boundaries", "tag_map", "text") and values.get(p.name) != base.get(p.name)]


ROUGH_S_PER_CELL_ITERATION = {1: 1.5e-6, 2: 3e-6, 3: 8e-6}      # [s] the AI connector's numbers (api.py)
VISCOUS_FACTOR = 2.5
LONG_RUN_MINUTES = 10.0                                         # longer: the Run button says so
# The REALISTIC time shown first ("usually about 20 s"): measured, not the upper bound. 2D Euler: the mesh study of
# 6 Dec 2026 (validation/results/mesh_study_external_2d.json, 50 converged runs, implicit LU-SGS with Numba): median
# 4.1e-7 s per cell-iteration and a median of 2,190 iterations to convergence. 1D and 3D keep the rough cost above
# (no measured set yet), with the same typical iteration count. Plus meshing and start-up.
TYPICAL_S_PER_CELL_ITERATION = {1: 1.5e-6, 2: 4.1e-7, 3: 8e-6}  # [s]
TYPICAL_ITERATIONS = 2200
START_SECONDS = 4.0                                             # [s] meshing, start-up, writing the result


def duration_text(seconds) -> str:
    """'about 20 s', 'about 3 min', 'about 1.5 h' (rounded so it reads as an estimate)."""
    seconds = float(seconds)
    if seconds < 60:
        return f"about {max(5, int(5 * round(seconds / 5)))} s"
    if seconds < 3600:
        return f"about {max(1, round(seconds / 60)):.0f} min"
    return f"about {seconds / 3600:.1f} h"


def cost_limits():
    """(minutes, share of the free memory) above which Run needs a second click: the same limits as the AI connector
    (Tools > Use with AI assistants; connector/settings.py), so a run costs the same confirmation everywhere."""
    try:
        from aeroflowsim.connector.settings import load_settings
        s = load_settings()
        return float(s.confirm_minutes), float(s.memory_fraction)
    except Exception:           # noqa: BLE001 - no settings file yet: the defaults
        return 10.0, 0.7


def template_dim(case) -> int:
    """1, 2 or 3: the dimension of a template's runs before its mesh exists."""
    if hasattr(case.module, "workspace_settings_3d"):
        return 3
    return 2 if getattr(case.schema, "euler_solver", False) else 1


def estimate(project) -> dict:
    """{"cells", "minutes_at_most", "text", "long", "memory_gb", "memory_share", "costly", "cost_text"} - a rough
    upper bound: cells x max iterations x measured cost; memory from compute.run_memory_estimate against the free
    memory now. costly: above the user's limits (cost_limits): the plan says so in amber and Run asks again."""
    case, values = project.case, project.values
    cells, dim = None, template_dim(case)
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
        typical = TYPICAL_S_PER_CELL_ITERATION.get(dim, 3e-6) * (VISCOUS_FACTOR if values.get("flow_model", "Euler")
                                                                != "Euler" else 1.0)
        out["typical_s"] = START_SECONDS + cells * min(int(iterations), TYPICAL_ITERATIONS) * typical
        out["text"] = (f"about {cells:,} cells; usually {duration_text(out['typical_s'])} a run (the measured cost "
                       f"of converged runs; the maximum is {int(iterations):,} iterations)")
    elif cells:
        out["text"] = f"about {cells:,} cells"
    else:
        out["text"] = "the mesh size is known after meshing (part of Run)"
    out["dim"] = dim
    if cells and dim >= 2:
        from aeroflowsim.compute import free_memory_bytes, run_memory_estimate
        need, free = run_memory_estimate(cells, dim), free_memory_bytes()
        out["memory_gb"] = need / 1e9
        if free:
            out["memory_share"] = need / free
        if dim == 3 or need > 1e9:
            out["text"] += f"; about {need / 1e9:.2g} GB of memory" + (f" ({100 * need / free:.0f} % of the free "
                                                                       f"memory)" if free else "")
    minutes, share = cost_limits()
    # the time limit for 3D runs only (a 2D run's upper bound, max. iterations x cells, is minutes where the real run
    # takes seconds; a series checks its total in the session); the memory limit for every run
    too_long = dim == 3 and (out.get("minutes_at_most") or 0) > minutes
    too_big = (out.get("memory_share") or 0) > share
    out["costly"] = bool(too_long or too_big)
    if out["costly"]:
        parts = ([f"may take up to {out['minutes_at_most']:.0f} min (your limit: {minutes:g} min)"] if too_long else [])             + ([f"needs about {100 * out['memory_share']:.0f} % of the free memory (your limit: {100 * share:.0f} %)"]
               if too_big else [])
        out["cost_text"] = ("This run " + " and ".join(parts) + ". A coarser mesh or fewer iterations (Edit) makes it "
                            "cheaper; Run asks once more. Limits: Tools > Use with AI assistants.")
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


def plan_suggestions(project, changes=None, mesh_for_rules=None, prefix="") -> list:
    """The smart rules' suggestions for the run (or, with `changes`, for a run with those inputs changed, e.g. the
    next value of a series), as JSON-able dicts with the button text and what comes with them (wall layers)."""
    from aeroflowsim.api import _plain
    from aeroflowsim.smart_rules import numerics_suggestions, wall_layers
    case, values = project.case, project.values
    params = {**project.params(), **(changes or {})}
    try:
        found = [{"title": s.title, "text": s.text, "reason": prefix + s.reason, "inputs": dict(s.inputs)}
                 for s in numerics_suggestions(case, params, mesh_for_rules)
                 if s.kind == "input" and s.inputs and any(values.get(k) != v for k, v in s.inputs.items())]
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    for s in found:
        s["inputs"] = _plain(s["inputs"])
        if "flow_model" in s["inputs"]:
            layers, why = wall_layers(case, {**params, **s["inputs"], "inflation": False})
            if layers:
                s["also"] = why
        s["button"] = ("Use " + ", ".join(str(v) for v in s["inputs"].values()) if len(s["inputs"]) == 1
                       else f"Apply: {s['title']}")
    return found


def build_plan(project, sources: dict, prefs=None, mesh_for_rules=None) -> dict:
    """The data of a plan card (JSON-able). sources: {input key: (source id, reason)} of this chat."""
    case, values = project.case, project.values
    base = defaults(case.parameters())
    rows = []
    for p in plan_inputs(case, values):
        source, reason = sources.get(p.name, ("default" if values.get(p.name) == base.get(p.name) else "earlier", ""))
        text, unit = value_text(p, values.get(p.name), prefs)
        rows.append({"key": p.name, "label": p.label, "value": text, "unit": unit, "source": source,
                     "source_text": SOURCES.get(source, source), "reason": reason, "group": p.group or ""})
    listed = {r["key"] for r in rows}
    for p in changed_inputs(case, values, listed):
        source, reason = sources.get(p.name, ("earlier", ""))
        text, unit = value_text(p, values.get(p.name), prefs)
        rows.append({"key": p.name, "label": p.label, "value": text, "unit": unit, "source": source,
                     "source_text": SOURCES.get(source, source), "reason": reason, "group": "Changed settings"})
    listed = {r["key"] for r in rows}
    params = case.parameters()
    others = [p for p in params if p.name not in listed and is_shown(p, values, params) and p.type != "boundaries"]
    changed = []
    problems = blocking_problems(project)
    suggestions = plan_suggestions(project, mesh_for_rules=mesh_for_rules)
    numerics_rules = []
    if "auto_update_limit" in values:
        from aeroflowsim.euler.setup import effective_update_limit
        mesh = mesh_for_rules
        if mesh is None and project.status("mesh") == "ok":
            try:
                mesh = project.load_mesh()
            except (ValueError, OSError):
                mesh = None
        from aeroflowsim.euler.setup import effective_gradient
        known = mesh if hasattr(mesh, "cell_types") else None
        limit, why = effective_update_limit(project.params(), known)
        gradient, gwhy = effective_gradient(project.params(), known)
        if why.startswith("automatic") or gwhy.startswith("automatic"):
            numerics_rules.append(f"Triangle mesh: gradients from node values and an update limit of {limit:g} (a cell "
                                  f"changes by at most {100 * limit:.0f} % per iteration). The robust settings for "
                                  "triangles: without them a blunt body's wake can stall or diverge (Setup step, "
                                  "Numerics: untick \"Triangle-mesh settings\" to use least squares and no limit).")
    from aeroflowsim.api import _plain
    return {"template": case.name, "title": case.title, "rows": rows,
            "others": {"count": len(others), "changed": changed},
            "problems": problems, "suggestions": suggestions[:4], "estimate": estimate(project),
            "numerics_rules": numerics_rules,
            "values": _plain(dict(values)), "has_solver": case.has_solver}
