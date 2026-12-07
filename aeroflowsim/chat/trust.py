# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The "Can you trust it?" card under every result: ONE answer first, about the numbers the user asked for (else the
template's key results that are not zero), then the checks, folded.

    green  "Ready to use: the drag coefficient Cd is reliable on this mesh."
    blue   "Ready to use: one optional improvement."          (tips only)
    amber  "Use with care: <number> is affected because <reason>."
    red    "Not usable yet: <reason>, press "<fix>"."

Colour rule: amber and red ONLY for a problem that touches an asked or key number (the verdict, the convergence and
mass balance, a failed check, wall resolution when friction is a real part of the number, a mesh change of that
number above 1 %). Anything that does not change it is a blue tip with a button: friction that is 0.02 % of Cd, only
one mesh so far, validation shortfalls, smart-rule ideas. The checks:

1. The run - the software's own verdict (checks.run_verdict); the Convergence and Mass balance checks when they warn.
2. Every other validity check that warns; Wall y+ (viscous runs only) split by the friction share of the number.
3. What to try (smart_rules.diagnose) for a run that did not converge.
4. Theory - where the software has it (1D exact / isentropic solution; mdot and Isp vs theory).
5. Mesh check - one mesh: a tip "Run a finer mesh"; two meshes: the change of a non-zero key number; three or more:
   the Grid Convergence Index (gci.py, Roache / Celik), named only in the detail text.
6. Validation - one line ("9 validation cases for this template, 9 pass") with Details.

`marks` gives each key number its tick (ok) or warning for the result card.
"""

import math
import re

from aeroflowsim.chat.catalogue import matches

GREEN, TIP, AMBER, RED = "ok", "info", "warning", "error"
ORDER = {GREEN: 0, TIP: 1, AMBER: 2, RED: 3}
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


NOISE = 1e-3    # a number below 1e-3 of the largest of its kind is zero for the mesh study (round-off, not a value)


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
    if len(runs) < 2:
        return out
    from aeroflowsim.gui.logic import KEY_RESULTS

    def series_of(k):
        return [(r.get("key_numbers") or {}).get(k, [None])[0] for r in runs]

    def usable(k):
        """A number the change can be measured on: in every run, and not zero (a symmetric body's Cl = 0 has no
        relative change; 5 Dec 2026 tester chat: "2 meshes, but no number to compare" with Cd +0.58 %)."""
        values = series_of(k)
        if any(v is None for v in values):
            return False
        big = max(abs(v) for v in values)
        if big == 0.0:
            return False
        # Zero next to the numbers of the same kind (coefficients with coefficients, N/m with N/m): below NOISE x the
        # largest of them it is the solver's round-off and discretisation noise, not a value (7 Dec 2026 user test:
        # a symmetric wedge at alpha 0 gave Cl -6.7e-5 and -1.6e-4 next to Cd 0.206, "1.4e+02 %").
        unit = numbers[k][1] if numbers[k][1] not in ("", "-") else "-"
        same_kind = [o for o, _t in KEY_RESULTS if o in numbers] if unit == "-" else list(numbers)
        others = [abs(v) for r in runs for o in same_kind
                  for v in [((r.get("key_numbers") or {}).get(o) or [None, None])[0]]
                  if v is not None and ((numbers[o][1] if numbers[o][1] not in ("", "-") else "-") == unit)]
        if others and big < NOISE * max(others):
            return False
        return True

    candidates = ([k for k in numbers if matches(k, asked)] + [k for k, _t in KEY_RESULTS if k in numbers]
                  + [k for k in numbers if not k.startswith(("y_plus", "wall_time", "positivity", "cfl"))])
    key = next((k for k in candidates if k in numbers and usable(k)), None)
    if key is None:
        return out
    values = series_of(key)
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


FIX_WALL = {"label": "Re-mesh for y+ ≈ 1", "action": "wall_layers", "args": {}}
FIX_FINER = {"label": "Run a finer mesh", "action": "result", "args": {"kind": "finer_mesh"}}
FIX_CONTINUE = {"label": "Continue the run", "action": "run", "args": {}}
DETAILS = {"label": "Details", "action": "result", "args": {"kind": "validation"}}
FRICTION_TIP = 1.0              # [%] friction share of an asked drag number below which a y+ problem is only a tip
SPLITS = {"Cd": (("Cd", "Cd_friction"), ("drag", "drag_friction")), "drag": (("drag", "drag_friction"),),
          "Fx": (("Fx", "drag_friction"),)}     # number -> (total, friction part) pairs that give its friction share
FRICTION_KEYS = ("drag_friction", "Cd_friction", "wall_heat")


def _duration(seconds) -> str:
    """'40 s', '3 min', '2.5 h' (the expected time on a button)."""
    if seconds < 90:
        return f"{max(seconds, 1):.0f} s"
    if seconds < 5400:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.2g} h"


def _explain(name):
    return {"label": "What does it mean?", "action": "explain", "args": {"text": name}}


def _share(numbers, total, part):
    """Percentage of numbers[total] that numbers[part] is (None if not both)."""
    a, b = (numbers.get(total) or [None])[0], (numbers.get(part) or [None])[0]
    return 100.0 * abs(b) / abs(a) if a and b is not None else None


def _plain_name(key) -> str:
    """'Cd' -> 'the drag coefficient Cd' (words for the headline)."""
    from aeroflowsim.chat.answers import label_of
    label = label_of(key)
    return "the " + label[0].lower() + label[1:]


def targets_of(numbers, asked=()) -> list:
    """The numbers the answer is about: those the user asked for, else the template's key results that are not zero
    (Cd of a symmetric body, not Cl = 0), else every number."""
    from aeroflowsim.gui.logic import KEY_RESULTS
    named = [k for k in numbers if matches(k, asked) and numbers[k][0] is not None]
    if named:
        return named
    keys = [k for k, _t in KEY_RESULTS if k in numbers and numbers[k][0] not in (None, 0, 0.0)]
    coefficients = [abs(numbers[k][0]) for k in keys if numbers[k][1] in ("", "-")]
    if coefficients:          # numerical noise next to the real coefficient (a sphere's Cl = 1e-5 next to Cd = 0.9)
        keys = [k for k in keys if numbers[k][1] not in ("", "-") or abs(numbers[k][0]) >= 1e-3 * max(coefficients)]
    return keys or [k for k in numbers if numbers[k][0] is not None][:1]


def _row(level, title, short, text="", action=None, affects=None, why=""):
    """One check. level: ok / info (a tip: improves, but changes no asked number) / warning / error. short: one line;
    text: the detail (tooltip). affects: {number key or "all": mark level} for the ticks next to the key numbers;
    why: the reason in the headline's words."""
    out = {"level": level, "title": title, "short": short, "text": text or short}
    if action:
        out["action"] = action
    if affects:
        out["affects"] = affects
    if why:
        out["why"] = why
    return out


SETTLED = 1e-3                  # the answer has settled: it changed less than 0.1 % over the window
OSCILLATION_BAND = 0.01         # an oscillation is fine when its band is within 1 % of its mean (amber above)
WINDOW_SHARE, MIN_WINDOW = 0.2, 300   # the window: the last 20 % of the iterations, at least 300
OSCILLATION_TURNS = 6           # at least this many turning points in the window: an oscillation (three periods)
RANK = {"settled": 0, "oscillating": 1, "oscillating_wide": 2, "changing": 3}
NEAR_ZERO = 1e-2                # judging whether the answer settled: a number below 1 % of the largest of its kind is
                                # near zero (the symmetric wedge's start-up Cl, +-1.5e-3 next to Cd 0.2, 7 Dec 2026)
OSCILLATION_MAX = 0.10          # a band wider than +-10 % of the mean is not an oscillation but the flow still forming


def _judge(values, coefficient):
    """One monitor's history -> {"state", "change_percent", "window", "mean", "band", "band_percent", "level"} or None
    (the run is shorter than the window)."""
    import numpy as np
    n = max(MIN_WINDOW, int(WINDOW_SHARE * len(values)))
    if len(values) < n:
        return None
    last = values[-n:]
    mean = float(last.mean())
    band = float(last.max() - last.min())
    size = max(abs(mean), 0.01) if coefficient else max(abs(mean), 1e-300)
    change = band / size
    state = "settled"
    if change > SETTLED:
        steps = np.diff(last)
        steps = steps[steps != 0.0]
        turns = int(np.sum(np.sign(steps[1:]) != np.sign(steps[:-1]))) if len(steps) > 1 else 0
        half = len(last) // 2
        drift = abs(float(last[half:].mean() - last[:half].mean()))
        if turns >= OSCILLATION_TURNS and drift < 0.1 * band and change <= 2.0 * OSCILLATION_MAX:
            state = "oscillating" if change <= 2.0 * OSCILLATION_BAND else "oscillating_wide"   # +- half the band
        else:
            state = "changing"
    return {"state": state, "change_percent": 100.0 * change, "band_percent": 50.0 * change, "window": int(n),
            "mean": mean, "band": band, "level": GREEN if RANK[state] <= 1 else AMBER}


def settling(result, asked=()) -> dict | None:
    """Has the ANSWER settled? The chat's engineering judgement of convergence, as users of the big commercial codes
    judge it: from the history of the asked number (else of the key numbers that are not zero) that the solver records
    every iteration (result.series["monitor_<name>"]), not from the residual alone - many flows reach a steady answer
    while the residual stalls (shocks, wakes), and an oscillating flow has a steady mean but no steady value. Over the
    last 20 % of the iterations (at least 300), with c = (max - min) / max(|mean|, 0.01 for coefficients):
        "settled"           c <= 0.1 %                                                     green
        "oscillating"       turns up and down >= 6 times, the two half-window means differ by less than a tenth of
                            the band, and the band is within +-1 % of the mean: mean +- half the band     green
        "oscillating_wide"  the same with a wider band                                     amber
        "changing"          otherwise (a trend: still drifting)                            amber
    The chat's trust card and result card only: the solver's stopping rule, checks.py, summary.yaml and the validation
    are unchanged. Returns the worst of the judged numbers {"key", "label", "unit", "state", "level", "change_percent",
    "band_percent", "window", "mean", "band", "keys"} or None: no history of the asked number (1D runs, other numbers),
    or a run shorter than the window - then the card judges as before (the residual verdict)."""
    import numpy as np
    from aeroflowsim.checks import COEFFICIENTS
    info = getattr(result, "info", None) or {}
    series = getattr(result, "series", None) or {}
    names = [n for n in list(info.get("all_monitors") or []) + list(info.get("converge_on") or [])
             if f"monitor_{n}" in series]
    names = list(dict.fromkeys(names))
    if not names:
        return None
    labels = info.get("monitor_labels") or {}
    histories = {}
    for n in names:
        values = np.asarray(series[f"monitor_{n}"], dtype=float)
        if len(values) and not np.all(np.isfinite(values[-max(MIN_WINDOW, int(WINDOW_SHARE * len(values))):])):
            return None                             # non-finite numbers: no judgement (the verdict decides)
        histories[n] = values
    key_monitors = [n for n in (info.get("all_monitors") or []) if n in histories] or list(histories)

    def unit_of(n):
        u = (labels.get(n) or [n, ""])[1] if len(labels.get(n) or []) > 1 else ""
        return "-" if u in ("", "-") or n in COEFFICIENTS else u

    def size_of(n):
        v = histories[n][-MIN_WINDOW:]
        return max(abs(float(v.mean())), 1e-300) if len(v) else 0.0

    def zero(n):
        same = [size_of(o) for o in histories if unit_of(o) == unit_of(n)]
        return size_of(n) < NEAR_ZERO * max(same)

    wanted = [n for n in histories if matches(n, asked)] if asked else []
    if asked and not wanted:
        return None                                 # the asked number has no history: judged as before
    chosen = [n for n in wanted if not zero(n)] or [n for n in key_monitors if not zero(n)]
    if not chosen:
        return None
    judged = []
    for n in chosen:
        j = _judge(histories[n], n in COEFFICIENTS)
        if j is None:
            return None                             # too short to judge
        label = (labels.get(n) or [None])[0]
        if not label:
            from aeroflowsim.chat.answers import label_of
            label = label_of(n)
        judged.append({"key": n, "label": label, "unit": unit_of(n), **j})
    worst = max(judged, key=lambda j: RANK[j["state"]])         # the first of the worst (the asked one first)
    return {**worst, "keys": [j["key"] for j in judged]}


def _short_name(data):
    return data["key"] if data["key"] in ("Cd", "Cl", "Cm", "Cy") else data["label"]


def settling_text(data, prefs=None) -> str:
    """'Cd settled (0.02 % over the last 600 iterations)', 'Cd = 0.921 +- 0.004 (oscillating, +-0.43 % over the
    last 600 iterations)' or 'Cd still changing (0.8 % over the last 600 iterations)'."""
    if not data:
        return ""
    from aeroflowsim.chat.answers import readable
    name, n = _short_name(data), data["window"]
    if data["state"] == "settled":
        return f"{name} settled ({data['change_percent']:.2g} % over the last {n:,} iterations)"
    if data["state"] in ("oscillating", "oscillating_wide"):
        mean = readable(data["mean"], data["unit"], 4, prefs=prefs)
        half = readable(0.5 * data["band"], data["unit"], 2, prefs=prefs)
        unit = "" if mean[1] in ("", "-") else f" {mean[1]}"
        return (f"{name} = {mean[0]} \u00b1 {half[0]}{unit} (oscillating, \u00b1{data['band_percent']:.2g} % over the "
                f"last {n:,} iterations{'; use the mean' if data['state'] == 'oscillating' else ''})")
    return f"{name} still changing ({data['change_percent']:.2g} % over the last {n:,} iterations, a steady trend)"


def _loss_measured(records, asked, targets) -> bool:
    """Two meshes compared, on a target number, and it changed less than MESH_CHANGE_GOOD (the total-pressure loss's
    effect on the answer is measured and small)."""
    if not records:
        return False
    study = mesh_study(records, asked)
    return (study.get("change_percent") is not None and study.get("key") in targets
            and study["change_percent"] <= MESH_CHANGE_GOOD)


def trust_panel(project, payload, records, asked=(), prefs=None, report_path=None) -> dict:
    """{"level", "headline", "rows", "marks", "targets"} of the trust card (see the module text).

    One answer first, about the numbers the user asked for (else the key results): green "Ready to use: ... is
    reliable on this mesh", blue "Ready to use: one optional improvement", amber "Use with care: ... is affected
    because ...", red "Not usable yet: ..., ...". Amber and red only for problems that touch those numbers; anything
    that does not change them is a blue tip. Every amber, red or blue row has ONE fix button. marks: {key number:
    ok / warning / error} for the ticks in the result card."""
    from aeroflowsim.checks import run_verdict
    from aeroflowsim.chat.answers import FIELD_TITLES, readable
    from aeroflowsim.runner import max_errors
    result = payload["result"]
    checks = list(payload.get("checks", []))
    params = payload.get("params") or project.params()
    viscous = params.get("flow_model", "Euler") != "Euler"
    if not viscous:                                 # y+ rows only for viscous runs
        checks = [c for c in checks if c.name != "Wall y+"]
    status, verdict = run_verdict(result, checks)
    numbers = {k: v for k, v in (result.key_numbers or {}).items()}
    targets = targets_of(numbers, asked)
    name = _plain_name(targets[0]) if targets else "the results"
    rows = []
    fixes = []
    try:
        from aeroflowsim.smart_rules import diagnose
        for s in diagnose(project.case, params, result):
            if s.kind == "input" and s.inputs:
                fixes.append((s, {"label": f"Apply: {s.title}", "action": "suggestion",
                                  "args": {"inputs": dict(s.inputs), "reason": s.reason}}))
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    # 1. the run itself, judged as engineers judge convergence: has the asked (else key) number settled? From its own
    # history (settling); the residual is the second line. Without such a history: the software's verdict, as before.
    settled = settling(result, asked) if status != "diverged" else None
    lead = settling_text(settled, prefs)
    orders = next((c.value for c in checks if c.name == "Convergence" and c.value is not None), None)
    residuals = [float(x) for x in list(getattr(result, "residuals", None) or []) if math.isfinite(float(x))]
    stopped_at = residuals[-1] if residuals else None
    engineering_ok = settled is not None and settled["level"] == GREEN
    handled = ("Convergence", "Monitors settled", "Run status") if settled is not None else ()
    if status == "diverged":
        fix = fixes[0][1] if fixes else _explain("diverged")
        rows.append(_row(RED, "Diverged", "The run diverged: it has no results.", action=fix, affects={"all": RED},
                         why="the run diverged"))
    elif settled is None:                           # no history of the number: the software's verdict, as before
        if status == "converged":
            rows.append(_row(GREEN, "Converged", "The run converged (the software's own verdict)."))
        else:
            text = {"stopped": "You stopped the run before it converged: the numbers are those of that moment and may "
                               "still change.",
                    "max_iterations": "The run reached its maximum iterations without converging: the numbers may "
                                      "still change."}.get(status, verdict)
            rows.append(_row(AMBER, "Not converged: the numbers may still change", text, action=FIX_CONTINUE,
                             affects={"all": AMBER}, why="the run has not converged yet"))
    elif engineering_ok:
        if status == "converged":
            second = (f"the residual dropped {orders:.1f} orders of magnitude (converged)" if orders is not None
                      else "the run converged")
        else:
            second = (f"the residual stopped at {stopped_at:.0e}, which is usual for this flow (shocks and wakes)"
                      if stopped_at is not None else "the residual criterion was not reached")
            if status == "stopped":
                second += f"; you stopped the run at iteration {int(result.iterations):,}, after it had settled"
        rows.append(_row(GREEN, "Converged" if status == "converged" else f"{_short_name(settled)} settled",
                         f"{lead}; {second}."))
    else:
        name_s = _short_name(settled)
        moving = "oscillates too much" if settled["state"] == "oscillating_wide" else "is still changing"
        what = {"stopped": f"You stopped the run while {name_s} {moving}",
                "max_iterations": f"The run reached its maximum iterations while {name_s} {moving}",
                "converged": f"The residual converged, but {name_s} {moving}"}.get(status, f"{name_s} {moving}")
        rows.append(_row(AMBER, f"Not converged: {name_s} {moving}",
                         f"{lead}. {what}: its value may still move. Continue the run until it settles.",
                         action=FIX_CONTINUE, affects={"all": AMBER}, why=f"{name_s} {moving}"))
        rows[-1]["about"], rows[-1]["moving"] = settled["key"], moving
    for c in checks:
        if c.name in ("Convergence", "Mass balance") and c.level != "info" and c.name not in handled:
            lv = RED if c.level == "error" else AMBER
            rows.append(_row(lv, c.name, c.text(prefs), action=FIX_CONTINUE if c.name == "Convergence"
                             else _explain(c.name), affects={"all": lv},
                             why="the residual has not dropped far enough" if c.name == "Convergence"
                             else "mass is not conserved well enough"))
    # 2. the other checks
    for c in [c for c in checks if c.level in ("warning", "error") and c.name not in ("Convergence", "Mass balance")
              and not (c.name in handled and c.level == "warning")]:
        lv = RED if c.level == "error" else AMBER
        if c.name == "Wall y+":
            yp = (numbers.get("y_plus_max") or [None])[0]
            y_text = f"y+ is {yp:.3g}" if yp is not None else "the first cell is too high"
            friction = {k: AMBER for k in FRICTION_KEYS if k in numbers}
            shares = [(t, next((x for x in (_share(numbers, a, b) for a, b in SPLITS[t]) if x is not None), None))
                      for t in targets if t in SPLITS]
            shares = [(t, x) for t, x in shares if x is not None]
            if shares and max(x for _t, x in shares) < FRICTION_TIP:
                t, x = max(shares, key=lambda p: p[1])
                rows.append(_row(TIP, "Wall resolution", f"Friction is only {x:.2g} % of {_plain_name(t)[4:]}, but "
                                 f"{y_text}: the friction part itself is not reliable.", c.text(prefs), FIX_WALL,
                                 affects=friction))
            else:
                share = (f" (friction is {max(x for _t, x in shares):.2g} % of it)" if shares else "")
                rows.append(_row(lv, "Wall resolution", f"{y_text[0].upper() + y_text[1:] if y_text[0] != 'y' else y_text}: the wall shear and heat "
                                 "flux are not resolved.", c.text(prefs), FIX_WALL,
                                 affects={**friction, **{t: lv for t in targets}},
                                 why=f"{y_text} at the wall{share}"))
        elif c.name == "Total-pressure loss" and lv == AMBER and _loss_measured(records, asked, targets):
            # A nozzle's exit total-pressure loss (numerical at a sharp throat corner, or a weak internal shock) is
            # in the computed numbers already; what it does to the ASKED number is what the mesh check measures. When
            # that number changes less than MESH_CHANGE_GOOD between two meshes, the loss does not make it unusable:
            # a blue tip (like the temperature-range case). One mesh only: amber as before. checks.py is unchanged.
            study = mesh_study(records, asked)
            rows.append(_row(TIP, "Total-pressure loss",
                             f"The exit total pressure is {c.value:.2g} % below the inlet; its effect on "
                             f"{_plain_name(study['key'])} is small: {study['change_percent']:.2g} % between two "
                             "meshes. A finer mesh at the throat lowers it.", c.text(prefs), _explain(c.name)))
        else:
            rows.append(_row(lv, c.name, c.text(prefs), action=_explain(c.name), affects={"all": lv},
                             why=f"the check \"{c.name}\" {'failed' if lv == RED else 'warns'}"))
    # a small region outside the gas data's temperature range (checks.temperature_range, info with a share > 0): a
    # blue tip, not amber - above about Mach 2.4 in air the stagnation region always passes 474 K (6 Dec 2026)
    for c in checks:
        if c.name == "Temperature range" and c.level == "info" and c.unit == "%" and (c.value or 0.0) > 0.0:
            rows.append(_row(TIP, "Gas model range", f"{c.value:.2g} % of the flow is outside the gas data's "
                             "temperature range (constant cp more than 2 % off there): a small local region.",
                             c.text(prefs), _explain(c.name)))
    if (status == "converged" or engineering_ok) and not any(r["level"] in (AMBER, RED) for r in rows):
        others = [c for c in checks if not (c.name in handled and c.level == "warning")]   # the residual: row 1
        rows.append(_row(GREEN, "Checks", f"All {len(others)} {'other ' if len(others) < len(checks) else ''}validity "
                                          "checks pass (physics, gas, mesh quality)."))
    # 3. what to try (a diverged or unfinished run): tips with their own button
    for s, act in fixes[(1 if status == "diverged" else 0):]:
        if status != "converged" and not engineering_ok:
            rows.append(_row(TIP, f"Try: {s.title}", s.text, f"{s.text} - {s.reason}", act))
    # 4. theory
    if status != "diverged":
        errors = max_errors(result, payload.get("reference"))
        if errors:
            parts = []
            for key, (err, unit) in errors.items():
                ref = payload["reference"][key].values
                scale = max(abs(float(v)) for v in ref) if len(ref) else 0.0
                share = f" ({100 * err / scale:.2g} % of its largest value)" if scale else ""
                text, shown = readable(err, unit, 3, prefs=prefs)
                shown = "" if shown in ("-", "") else f" {shown}"
                parts.append(f"{FIELD_TITLES.get(key, key)} {text}{shown}{share}")
            rows.append(_row(GREEN, "Theory", "Close to the exact / isentropic solution.",
                             "Largest difference to the exact / isentropic solution: " + "; ".join(parts)
                             + ". (Theory is ideal: shocks, 2D effects and viscosity are not in it.)"))
        for a, b, title in THEORY_PAIRS:
            if a in numbers and b in numbers and numbers[b][0]:
                va, vb = numbers[a][0], numbers[b][0]
                ta, ua = readable(va, numbers[a][1], 4, prefs=prefs)
                tb, ub = readable(vb, numbers[b][1], 4, prefs=prefs)
                diff = 100.0 * (va - vb) / abs(vb)
                rows.append(_row(GREEN, "Theory", f"{title}: {diff:+.2g} %.",
                                 f"{title}: {ta} {ua} computed, {tb} {ub} in theory ({diff:+.2g} %)."))
    # 5. mesh check
    if status != "diverged":
        study = mesh_study(records, asked)
        if study.get("meshes", 0) <= 1:
            last_s = float((records[-1] if records else {}).get("run_s") or 0.0)
            fix = dict(FIX_FINER, label=f"Run a finer mesh (about {_duration(2.0 * last_s)})") if last_s else FIX_FINER
            rows.append(_row(TIP, "Mesh check", f"Only one mesh so far: a finer mesh shows how much "
                             f"{name[4:] if name.startswith('the ') else name} still changes.", action=fix))
        elif study.get("change_percent") is not None:
            values = ", ".join(" ".join(x for x in readable(v, study["unit"], 5, prefs=prefs) if x not in ("", "-"))
                               for v in study["values"])
            cells = ", ".join(f"{c:,}" for c in study["cells"])
            change = study["change_percent"]
            gci = study.get("gci")
            asked_number = study["key"] in targets
            if gci is not None and math.isfinite(gci.gci_fine):
                good = gci.gci_fine * 100 <= MESH_CHANGE_GOOD and not gci.oscillatory
                amount = 100 * gci.gci_fine
                detail = (f"{study['number']} on {study['meshes']} meshes ({cells} cells): {values}. Grid Convergence "
                          f"Index (GCI) of the finest mesh {amount:.2g} %, observed order {gci.p:.2g}"
                          + (" (oscillating: the GCI is not reliable)" if gci.oscillatory else "") + ".")
                short = f"{study['number']}: mesh uncertainty about {amount:.2g} % ({study['meshes']} meshes)."
            else:
                good = change <= MESH_CHANGE_GOOD
                amount = change
                detail = f"{study['number']} changed {change:.2g} % between the last two meshes ({cells} cells: {values})."
                short = f"{study['number']} changes {change:.2g} % from the coarser mesh."
            lv = GREEN if good else (AMBER if asked_number else TIP)
            rows.append(_row(lv, "Mesh check", short, detail, None if good else FIX_FINER,
                             affects={study["key"]: AMBER} if lv == AMBER else None,
                             why=f"it still changes {amount:.2g} % with the mesh"))
        else:
            rows.append(_row(TIP, "Mesh check", "Two meshes, but no common non-zero number to compare.",
                             action=FIX_FINER))
    # 6. validation
    cases = validation_rows(project.case.name, report_path)
    if cases:
        short = [h for h, _s, sf in cases if sf]
        passed = sum(1 for _h, s, _sf in cases if s == "PASS")
        text = f"{len(cases)} validation case{'s' if len(cases) != 1 else ''} for this template, {passed} pass"
        if short:
            text += f" ({len(short)} with an explained shortfall)"
        rows.append(_row(GREEN if passed == len(cases) and not short else TIP, "Validation", text + ".",
                         action=DETAILS))
    else:
        rows.append(_row(TIP, "Validation", "No validation case tests this template yet."))
    # the answer
    worst = max((r["level"] for r in rows), key=ORDER.get)
    if worst == RED:
        first = next(r for r in rows if r["level"] == RED)
        fix = (first.get("action") or {}).get("label", "")
        headline = (f"Not usable yet: {first.get('why', first['short'].rstrip('.'))}"
                    + (f", press \"{fix}\"." if fix and fix != "What does it mean?" else ", see the checks."))
    elif worst == AMBER:
        first = next(r for r in rows if r["level"] == AMBER)
        affected = [k for k in targets if (first.get("affects") or {}).get(k) or "all" in (first.get("affects") or {})]
        who = _plain_name(affected[0]) if affected else name
        headline = f"Use with care: {who} is affected because {first.get('why', first['short'].rstrip('.'))}."
        if first.get("about") and first["about"] in targets[:1]:    # the number itself: "Cd is still changing"
            headline = f"Use with care: {_plain_name(first['about'])} {first['moving']}."
    elif worst == TIP:
        tips = sum(1 for r in rows if r["level"] == TIP)
        headline = ("Ready to use: one optional improvement." if tips == 1
                    else f"Ready to use: {tips} optional improvements.")
    else:
        headline = f"Ready to use: {name} is reliable on this mesh."
    marks = {}
    for key in numbers:
        level = GREEN
        for r in rows:
            aff = r.get("affects") or {}
            for lv in (aff.get(key), aff.get("all")):
                if lv and ORDER[lv] > ORDER[level]:
                    level = lv
        marks[key] = level
    return {"level": worst, "headline": headline, "rows": rows, "verdict": verdict, "marks": marks,
            "targets": targets}


def validation_details(template, report_path=None) -> list:
    """[{"case", "status", "shortfall"}] of the validation cases of a template (the trust panel's Details)."""
    return [{"case": h, "status": s or "?", "shortfall": sf} for h, s, sf in validation_rows(template, report_path)]
