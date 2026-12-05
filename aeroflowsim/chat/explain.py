# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Explaining a result in words: "why did it diverge?", "why is the thrust lower than theory?", "how accurate is it?".

The answers are TEMPLATES filled from AeroFlowSim's own numbers and checks (the run's key numbers, checks.py,
smart_rules.diagnose, the trust panel's mesh study, the validation report) plus links to the matching sections of
the user guide and theory manual (api.search_docs). A model may only choose WHICH explanation (the kind); it never
writes the text and no number comes from it (tested with a fake model).

Kinds:
    diverged    what happened (the verdict, where the first cell went negative, the CFL back-offs) and what to try
    theory      the computed number next to its ideal value, and the physical reasons present in this result
                (discharge coefficient below 1, total-pressure loss to the exit, viscous losses, divergence of the
                exit flow) - each with its own number from the run
    accuracy    what limits the accuracy: convergence, mesh dependence (the trust panel's study), wall resolution,
                validation of the template
"""

import re

KINDS = ("diverged", "theory", "accuracy")
WORDS = {"diverged": ("diverg", "blew up", "blow up", "crash", "negative pressure", "negative density", "nan",
                      "fail", "unstable"),
         "theory": ("theory", "theoretical", "ideal", "isentropic", "expected", "lower than", "higher than",
                    "less than", "more than", "differ", "why is the thrust", "why is the isp", "why is the mass"),
         "accuracy": ("accura", "how good", "how exact", "uncertain", "error bar", "how much can i trust",
                      "how reliable", "limit the accuracy", "limits the accuracy")}


def explanation_kind(text) -> str | None:
    """The kind a question asks for, or None (then the documentation search answers it)."""
    low = " ".join(str(text).lower().split())
    if not re.search(r"\b(why|how|what|explain|reason)\b", low) and "?" not in low:
        return None
    for kind in ("diverged", "theory", "accuracy"):
        if any(w in low for w in WORDS[kind]):
            return kind
    return None


def explain_result(kind, project, payload, records, prefs=None) -> dict:
    """{"kind", "title", "points": [text], "actions": [button], "docs": [hit]} - every number from the run."""
    from aeroflowsim.chat import answers
    maker = {"diverged": _diverged, "theory": _theory, "accuracy": _accuracy}[kind]
    out = maker(project, payload, records, prefs)
    out["kind"] = kind
    query = {"diverged": "diverged what to try", "theory": "thrust isentropic ideal losses",
             "accuracy": "mesh independence grid convergence index"}[kind]
    out["docs"] = answers.explain(query, 2)
    return out


def _button(label, act, **args):
    return {"label": label, "action": act, "args": args}


def _diverged(project, payload, records, prefs):
    from aeroflowsim.checks import run_verdict
    from aeroflowsim.smart_rules import diagnose
    result = payload["result"]
    status, verdict = run_verdict(result, payload.get("checks", []))
    info = result.info or {}
    points, actions = [], []
    if status != "diverged":
        points.append(f"This run did not diverge: the software's verdict is \"{verdict}\".")
        return {"title": "It did not diverge", "points": points, "actions": actions}
    points.append(f"The run diverged at iteration {int(result.iterations):,}: a cell's density or pressure became "
                  "negative, so the numbers are not results.")
    if info.get("cfl_reductions"):
        points.append(f"Before that the solver lowered the CFL number {int(info['cfl_reductions'])} time(s), to "
                      f"{float(info.get('cfl_final', 0.0)):.2g}: the time step was not the cause.")
    for s in diagnose(project.case, payload.get("params") or project.params(), result):
        if s.title == "Where it failed":
            points.append(f"Where: {s.text}. {s.reason}")
        elif s.kind == "input" and s.inputs:
            points.append(f"Try: {s.title} ({s.text}) - {s.reason}")
            actions.append(_button(f"Apply: {s.title}", "suggestion", inputs=dict(s.inputs), reason=s.reason))
    return {"title": "Why it diverged", "points": points, "actions": actions[:3]}


def _theory(project, payload, records, prefs):
    from aeroflowsim.chat.answers import label_of, readable
    from aeroflowsim.chat.trust import THEORY_PAIRS
    numbers = payload["result"].key_numbers or {}
    params = payload.get("params") or project.params()
    points = []
    for a, b, title in THEORY_PAIRS:
        if a in numbers and b in numbers and numbers[b][0]:
            va, vb = numbers[a][0], numbers[b][0]
            ta, ua = readable(va, numbers[a][1], 4, prefs=prefs)
            tb, ub = readable(vb, numbers[b][1], 4, prefs=prefs)
            points.append(f"{title}: {ta} {ua} computed, {tb} {ub} in theory ({100 * (va - vb) / abs(vb):+.3g} %).")
    if not points:
        return {"title": "No theory value", "actions": [],
                "points": ["This result has no ideal (theory) value to compare with; the validation cases of the "
                           "template compare it with published data (Can you trust it? > Validation > Details)."]}
    reasons = []
    cd = (numbers.get("discharge_coefficient") or [None])[0]
    if cd is not None:
        reasons.append(f"Discharge coefficient {cd:.4g}: {100 * (1 - cd):.2g} % less mass flow than the ideal 1D "
                       "throat, because the sonic line is curved (2D effect at the throat).")
    p0e, p0 = (numbers.get("p0_exit") or [None])[0], params.get("p0")
    if p0e is not None and p0:
        reasons.append(f"Total pressure at the exit {100 * p0e / p0:.4g} % of the chamber's: "
                       + ("losses in shocks or numerical dissipation." if p0e / p0 < 0.995 else
                          "almost no loss, as for an isentropic expansion."))
    if params.get("flow_model", "Euler") != "Euler":
        reasons.append(f"Viscous run ({params.get('flow_model')}): wall friction and the boundary layer's "
                       "displacement lower the thrust and Isp; theory has no viscosity.")
    else:
        reasons.append("Inviscid (Euler) run: no friction, so the difference to theory is 2D flow (curved sonic "
                       "line, exit-flow divergence) and the mesh.")
    if "Isp_vacuum" in numbers and "Isp_quasi1D" in numbers:
        reasons.append("The ideal quasi-1D Isp assumes uniform, axial exit flow; a conical or bell exit turns part of "
                       f"the flow outwards ({label_of('Isp_vacuum')} counts only the axial part).")
    return {"title": "Why it differs from theory", "points": points + reasons, "actions": []}


def _accuracy(project, payload, records, prefs):
    from aeroflowsim.chat.trust import trust_panel
    panel = trust_panel(project, payload, records, (), prefs)
    points = [panel["headline"]]
    actions = []
    for row in panel["rows"]:
        if row["title"] in ("Convergence", "Mesh check", "Wall resolution", "Validation", "Not converged"):
            points.append(f"{row['title']}: {row.get('text', row.get('short', ''))}")
            if row.get("action") and row["level"] != "ok":
                actions.append(row["action"])
    return {"title": "What limits the accuracy", "points": points, "actions": actions[:3]}
