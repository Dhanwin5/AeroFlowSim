# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The "Can you trust it?" panel under every result: plain words, green / amber / red, never more confident than the
software's own checks. Rows:

1. Verdict - the software's own (checks.run_verdict): converged / not converged / stopped / DIVERGED.
2. Residual drop and mass balance - the Convergence and Mass balance checks.
3. Every other validity check with a warning or an error, with "what to try" (smart_rules.diagnose).
4. Theory - where the software has it: the largest difference to the exact / isentropic solution (1D), and the
   computed number next to its theory value (e.g. mdot vs mdot_theory, Isp vs the ideal quasi-1D Isp).
5. Mesh independence - one mesh: "not checked" (amber) with the button "Check with a finer mesh"; two meshes: the
   change of the asked number between them; three or more: the Grid Convergence Index (gci.py, Roache / Celik).
6. Validation - the cases of validation/report.md that test this template, with PASS / SHORTFALL.

The overall colour is the worst row: red for a diverged run or an error-level check, amber for anything not proven
(not converged, a warning, mesh independence not checked), green only when every row is green.
"""

import math
import re

from aeroflowsim.chat.catalogue import matches

GREEN, AMBER, RED = "ok", "warning", "error"
ORDER = {GREEN: 0, AMBER: 1, RED: 2}
THEORY_PAIRS = (("mdot", "mdot_theory", "Mass flow vs isentropic theory"),
                ("Isp_vacuum", "Isp_quasi1D", "Isp vs the ideal quasi-1D nozzle"))
MESH_CHANGE_GOOD = 1.0          # [%] change between two meshes below which the number is called settled (amber above)


def _row(level, title, text, action=None):
    out = {"level": level, "title": title, "text": text}
    if action:
        out["action"] = action
    return out


def validation_rows(template, report_path=None) -> list:
    """[(heading, status, has_shortfall)] of the validation report sections that test this template."""
    from aeroflowsim.discovery import DATA_DIR
    path = report_path or DATA_DIR / "validation" / "report.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for section in re.split(r"\n(?=## )", text):
        heading = section.splitlines()[0][3:].strip() if section.startswith("## ") else ""
        if not heading or not re.search(rf"\b{re.escape(template)}\b", heading + section[:600]):
            continue
        status = heading.rsplit(":", 1)[-1].strip() if ":" in heading else ""
        out.append((heading.rsplit(":", 1)[0].strip(), status, "SHORTFALL" in section))
    return out


def mesh_study(records, asked=()) -> dict:
    """Mesh independence from the chat's runs: the runs whose inputs differ only in mesh inputs and cell count.

    records: run records (answers.run_record), the last one is the run of the panel. Returns
    {"meshes": n, "number": label, "values": [...], "cells": [...], "change_percent": x, "gci": GCIResult|None}."""
    if not records:
        return {"meshes": 0}
    last = records[-1]
    mesh_keys = set(last.get("mesh_inputs") or [])
    same = [r for r in records if r.get("status") != "diverged" and r.get("cells")
            and {k: v for k, v in (r.get("inputs") or {}).items() if k not in mesh_keys}
            == {k: v for k, v in (last.get("inputs") or {}).items() if k not in mesh_keys}]
    by_cells = {}
    for r in same:
        by_cells[r["cells"]] = r                       # the latest run of each mesh
    runs = sorted(by_cells.values(), key=lambda r: r["cells"])
    out = {"meshes": len(runs), "cells": [r["cells"] for r in runs]}
    numbers = last.get("key_numbers") or {}
    key = next((k for k in numbers if matches(k, asked) and numbers[k][0] is not None), None)
    if key is None:
        from aeroflowsim.gui.logic import KEY_RESULTS
        key = next((k for k, _t in KEY_RESULTS if k in numbers), None)
    if key is None or len(runs) < 2:
        return out
    values = [(r.get("key_numbers") or {}).get(key, [None])[0] for r in runs]
    if any(v is None for v in values):
        return out
    from aeroflowsim.chat.answers import label_of
    out.update(number=label_of(key), key=key, values=values, unit=numbers[key][1])
    fine, coarse = values[-1], values[-2]
    out["change_percent"] = 100.0 * abs(fine - coarse) / abs(fine) if fine else None
    if len(runs) >= 3:
        from aeroflowsim.gci import three_mesh
        dim = last.get("dim", 2)
        h = [(1.0 / r["cells"]) ** (1.0 / dim) for r in runs[-3:]][::-1]       # fine, medium, coarse
        try:
            out["gci"] = three_mesh(h, values[-3:][::-1])
        except (ValueError, ZeroDivisionError, FloatingPointError):
            out["gci"] = None
    return out


def trust_panel(project, payload, records, asked=(), prefs=None, report_path=None) -> dict:
    """{"level", "headline", "rows"} for the panel of the project's current result (see the module text)."""
    from aeroflowsim.checks import run_verdict
    from aeroflowsim.chat.answers import FIELD_TITLES, readable
    from aeroflowsim.runner import max_errors
    result = payload["result"]
    checks = list(payload.get("checks", []))
    status, verdict = run_verdict(result, checks)
    rows = []
    level = {"converged": GREEN, "diverged": RED}.get(status, AMBER)
    plain = {"converged": "The run converged (the software's own verdict).",
             "diverged": "The run DIVERGED: its numbers are not results.",
             "stopped": "You stopped the run before it converged: the numbers are the state of that moment.",
             "max_iterations": "The run reached its maximum iterations without converging: the numbers are not final."}
    rows.append(_row(level, "Verdict", plain.get(status, verdict),
                     None if status == "converged" else {"label": "Continue the run", "action": "run"}
                     if status in ("stopped", "max_iterations") else None))
    for c in checks:
        if c.name in ("Convergence", "Mass balance"):
            lv = {"info": GREEN, "warning": AMBER, "error": RED}[c.level]
            rows.append(_row(lv, c.name, c.text(prefs)))
    failed = [c for c in checks if c.level in ("warning", "error") and c.name not in ("Convergence", "Mass balance")]
    for c in failed:
        rows.append(_row(RED if c.level == "error" else AMBER, c.name, c.text(prefs)))
    if not failed:
        rows.append(_row(GREEN, "Validity checks", f"All {len(checks)} checks pass (physics, gas model, mesh quality)."))
    try:
        from aeroflowsim.smart_rules import diagnose
        params = payload.get("params") or project.params()
        for s in diagnose(project.case, params, result):
            rows.append(_row(AMBER if status != "diverged" else RED, f"What to try: {s.title}",
                             f"{s.text} - {s.reason}",
                             {"label": "Apply", "action": "suggestion", "args": {"inputs": dict(s.inputs)}}
                             if s.kind == "input" and s.inputs else None))
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    # theory
    if status != "diverged":
        errors = max_errors(result, payload.get("reference"))
        if errors:
            parts = []
            for name, (err, unit) in errors.items():
                ref = payload["reference"][name].values
                scale = max(abs(float(v)) for v in ref) if len(ref) else 0.0
                share = f" ({100 * err / scale:.2g} % of its largest value)" if scale else ""
                text, shown = readable(err, unit, 3, prefs=prefs)
                shown = "" if shown in ("-", "") else f" {shown}"
                parts.append(f"{FIELD_TITLES.get(name, name)} {text}{shown}{share}")
            rows.append(_row(GREEN, "Theory", "Largest difference to the exact / isentropic solution: "
                             + "; ".join(parts) + ". (Theory is ideal: shocks, 2D effects and viscosity are not in it.)"))
        numbers = result.key_numbers
        for a, b, title in THEORY_PAIRS:
            if a in numbers and b in numbers and numbers[b][0]:
                va, vb = numbers[a][0], numbers[b][0]
                ta, ua = readable(va, numbers[a][1], 4, prefs=prefs)
                tb, ub = readable(vb, numbers[b][1], 4, prefs=prefs)
                diff = 100.0 * (va - vb) / abs(vb)
                rows.append(_row(GREEN, "Theory", f"{title}: {ta} {ua} computed, {tb} {ub} in theory ({diff:+.2g} %)."))
    # mesh independence
    study = mesh_study(records, asked)
    if study.get("meshes", 0) <= 1:
        rows.append(_row(AMBER, "Mesh independence", "Not checked: this is the only mesh. A second, finer mesh "
                         "shows how much the numbers still change.",
                         {"label": "Check with a finer mesh", "action": "result", "args": {"kind": "finer_mesh"}}))
    elif "change_percent" in study and study["change_percent"] is not None:
        values = ", ".join(" ".join(readable(v, study["unit"], 5, prefs=prefs)) for v in study["values"])
        cells = ", ".join(f"{c:,}" for c in study["cells"])
        change = study["change_percent"]
        gci = study.get("gci")
        if gci is not None and math.isfinite(gci.gci_fine):
            lv = GREEN if gci.gci_fine * 100 <= MESH_CHANGE_GOOD and not gci.oscillatory else AMBER
            text = (f"{study['number']} on {study['meshes']} meshes ({cells} cells): {values}. Grid Convergence "
                    f"Index of the finest mesh {100 * gci.gci_fine:.2g} %, observed order {gci.p:.2g}"
                    + (" (oscillating: the GCI is not reliable)" if gci.oscillatory else "") + ".")
        else:
            lv = GREEN if change <= MESH_CHANGE_GOOD else AMBER
            text = (f"{study['number']} changed {change:.2g} % between the last two meshes ({cells} cells: {values})."
                    + ("" if lv == GREEN else " Another finer mesh shows whether it settles."))
        rows.append(_row(lv, "Mesh independence", text,
                         None if lv == GREEN else {"label": "Check with a finer mesh", "action": "result",
                                                   "args": {"kind": "finer_mesh"}}))
    else:
        rows.append(_row(AMBER, "Mesh independence", f"{study['meshes']} meshes, but no number to compare."))
    # validation
    cases = validation_rows(project.case.name, report_path)
    if cases:
        short = [h for h, _s, sf in cases if sf]
        passed = sum(1 for _h, s, _sf in cases if s == "PASS")
        text = (f"This template is tested against published data or theory in {len(cases)} validation case(s); "
                f"{passed} PASS: " + "; ".join(h for h, _s, _sf in cases[:4]) + ("..." if len(cases) > 4 else "") + ".")
        if short:
            text += " Explained shortfall(s) in: " + "; ".join(short[:3]) + " (see the validation report)."
        rows.append(_row(GREEN if passed == len(cases) and not short else AMBER, "Validation", text))
    else:
        rows.append(_row(AMBER, "Validation", "No validation case tests this template yet."))
    worst = max((r["level"] for r in rows), key=ORDER.get)
    headline = {GREEN: "Yes, as far as the software can tell: every check is green.",
                AMBER: "With care: see the amber rows.",
                RED: "No: see the red rows."}[worst]
    if worst == AMBER and status == "converged" and all(r["level"] == GREEN or r["title"] == "Mesh independence"
                                                         for r in rows):
        headline = "Probably: the run and its checks are fine, but mesh independence is not shown yet."
    return {"level": worst, "headline": headline, "rows": rows, "verdict": verdict}
