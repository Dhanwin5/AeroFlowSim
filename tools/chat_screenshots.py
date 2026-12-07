# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Screenshots of the chat (Chat mode) in the light and the dark theme.

    python tools/chat_screenshots.py            writes docs/screenshots/chat/*.png

Plays a real conversation in guided mode (no AI, nothing contacted) in a temporary projects folder: the welcome card,
the template question, the run plan, the result with the "Can you trust it?" panel, a picture, and a follow-up with
the comparison of two runs. The sidebar shows the chats. Shows no AI company or model name.

A second conversation is the testers' kind of request (a nose cone "at mach 1.2 and mach 1.5"): the series answer
(one table, a picture per run), the contour framed on the body, the Results panel in the chat (the workbench's own
post-processing) after "temperature with 20 levels", and the trust panel after "Run a finer mesh" - each in
the light and the dark theme (chat_series_*, chat_framed_contour_*, chat_results_panel_*, chat_trust_panel_*).

The four states of the trust card (chat_trust_green_*, _blue_*, _amber_*, _red_*) are drawn by the real trust_panel()
of a nose-cone project from made-up key numbers and checks (as in tests/test_chat.py), so each state is shown exactly:
green (Cd settled on two meshes), blue (friction 0.02 % of Cd with y+ 193, one mesh), amber (friction 10 % of the
drag), red (diverged). They show the card design, not a computed result.
"""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    from PySide6.QtCore import QEventLoop, QSettings, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    import aeroflowsim.project as project_module
    from aeroflowsim.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    out = ROOT / "docs" / "screenshots" / "chat"
    out.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp())
    (temp / "projects").mkdir()
    project_module.default_projects_dir = lambda: temp / "projects"
    for name in ("question", "information", "warning"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Yes))
    window = MainWindow(QSettings(str(temp / "s.ini"), QSettings.IniFormat))
    window.resize(1500, 950)
    window.show()
    window.set_chat_mode(True)
    page = window.chat_page

    def settle(ms=400):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def wait_run():
        while page.session.running:
            settle(200)

    if "families" in sys.argv[1:]:              # only the shape-family screenshots (the car pick)
        family_shots(window, page, out, settle)
        window.runner.shutdown()
        print("Screenshots in", out)
        return

    if "layout" in sys.argv[1:]:                # only the two layouts: centred empty chat, docked conversation
        layout_shots(window, page, out, settle, wait_run)
        window.runner.shutdown()
        print("Screenshots in", out)
        return

    if "settled" in sys.argv[1:]:               # only the trust card judged by the settled answer (green / amber)
        trust_states(window, page, out, settle, only=("settled", "drifting"))
        window.runner.shutdown()
        print("Screenshots in", out)
        return

    if "draw" in sys.argv[1:]:                  # only the Draw-from-words screenshots
        draw_shots(window, page, out, settle)
        window.runner.shutdown()
        print("Screenshots in", out)
        return

    def press(kind, label):
        if kind == "question" and label == "Use these values" and page.card_of("plan") is not None and                 [m.kind for m, _c in page.cards][::-1].index("plan") < ([m.kind for m, _c in page.cards][::-1]
                                                                        + ["question"]).index("question"):
            return                                  # the text gave everything: the plan is already there
        card = page.card_of(kind)
        next(b for b in card.buttons if b.text() == label or b.text().startswith(label + " (")).click()
        settle()

    shots = {}

    def shoot(name):
        settle()
        shots.setdefault(name, []).append(window.grab())

    # a first, older chat for the sidebar
    page.send("Quick 1D estimate of a nitrogen thruster at 5 bar")
    page.new_chat()
    shoot("welcome")
    page.send("Quick 1D estimate: nitrogen nozzle, 10 bar, 300 K, 2 mm throat, 6 mm exit diameter, 8 mm inlet diameter, "
              "what thrust?")
    shoot("plan")
    press("plan", "Run")
    wait_run()
    shoot("result_and_trust")
    page.send("show me the Mach number")
    shoot("picture")
    page.send("now at 30 bar")
    press("plan", "Run")
    wait_run()
    page.send("compare")
    shoot("compare")

    for dark in (False, True):
        theme = "dark" if dark else "light"
        window.set_dark(dark, save=False)
        page.rebuild()
        settle(600)
        page.scroll.verticalScrollBar().setValue(page.scroll.verticalScrollBar().maximum())
        settle(300)
        window.grab().save(str(out / f"chat_conversation_{theme}.png"))
        if not dark:
            for name, images in shots.items():
                images[0].save(str(out / f"chat_{name}_{theme}.png"))

    # the testers' kind of request: a series, framed pictures, the Results panel, the trust panel
    window.set_dark(False, save=False)
    page.new_chat()
    page.send("Draw a 2D nose cone of dia = 1m and length =1 and analyze them at mach 1.2 and mach 1.5")
    press("question", "Use these values")
    press("plan", "Run 2 runs")
    while page.card_of("series") is None or page.session.running:
        settle(300)
    first_picture = next(m for m in page.session.messages if m.kind == "picture")
    page.send("temperature with 20 levels")
    press("trust", "Run a finer mesh")
    press("plan", "Run")
    wait_run()

    def card_of_message(message):
        return next(c for m, c in page.cards if m is message)

    def show(card, panel):
        page.set_results_visible(panel)
        settle(500)
        page.scroll.ensureWidgetVisible(card.holder, 0, 40)
        settle(300)

    for dark in (False, True):
        theme = "dark" if dark else "light"
        window.set_dark(dark, save=False)
        page.rebuild()
        page.split.setSizes([200, 820, 0])
        settle(600)
        show(page.card_of("series"), False)
        window.grab().save(str(out / f"chat_series_{theme}.png"))
        show(card_of_message(first_picture), False)
        window.grab().save(str(out / f"chat_framed_contour_{theme}.png"))
        page.set_results_visible(True)
        page.split.setSizes([180, 640, 680])
        page.show_post({"scene": page.session._last_picture()["scene"], "zoom": "body",
                        "snapshot": page.session._last_picture()["snapshot"]})
        show(page.card_of("picture"), True)
        window.grab().save(str(out / f"chat_results_panel_{theme}.png"))
        show(page.card_of("trust"), False)
        window.grab().save(str(out / f"chat_trust_panel_{theme}.png"))
    trust_states(window, page, out, settle)
    window.runner.shutdown()
    print("Screenshots in", out)


def draw_shots(window, page, out, settle):
    """Draw from words: three candidates side by side (made-up sketch forms through the real check: the tool runs with
    no AI), then the chosen one as the geometry with the fluid-domain question - light and dark."""
    from aeroflowsim.chat.brains import FixedBrain
    sys.path.insert(0, str(ROOT / "tests"))
    from test_chat import CAR, OGIVE
    hatch = {"name": "hatchback", "unit": "m", "start": [0, 0], "mirror": None, "steps": [
        {"op": "line", "to": [4.2, 0], "through": None, "radius": None},
        {"op": "line", "to": [4.2, 1.1], "through": None, "radius": None},
        {"op": "spline", "through": [[3.4, 1.45], [2.0, 1.5]], "to": [1.0, 0.95], "radius": None},
        {"op": "line", "to": [0, 0.7], "through": None, "radius": None},
        {"op": "line", "to": [0, 0], "through": None, "radius": None}]}
    for dark in (False, True):
        theme = "dark" if dark else "light"
        window.set_dark(dark, save=False)
        page.new_chat()
        page.brain = page.session.brain = FixedBrain([CAR, hatch, OGIVE])
        page.send("draw a tent outline, 4.5 m long")         # no family: the free drawing (experimental)
        settle(600)
        page.scroll.ensureWidgetVisible(page.card_of("sketches").holder, 0, 20)
        settle(300)
        window.grab().save(str(out / f"chat_draw_candidates_{theme}.png"))
        page.press("use_sketch", {"k": 0}, "Use 1")
        settle(600)
        window.grab().save(str(out / f"chat_draw_picked_{theme}.png"))


def family_shots(window, page, out, settle):
    """The car pick: "air flow around my car" -> three exact car shapes (no AI needed), then the picked one with its
    Longer / Shorter / Taller / Lower buttons and the plain speed question - light and dark."""
    for dark in (False, True):
        theme = "dark" if dark else "light"
        window.set_dark(dark, save=False)
        page.new_chat()
        page.send("air flow around my car")
        settle(700)
        page.scroll.ensureWidgetVisible(page.card_of("sketches").holder, 0, 20)
        settle(300)
        window.grab().save(str(out / f"chat_car_pick_{theme}.png"))
        page.press("use_family", {"k": 2}, "Use 3")
        settle(700)
        page.scroll.verticalScrollBar().setValue(page.scroll.verticalScrollBar().maximum())
        settle(300)
        window.grab().save(str(out / f"chat_car_picked_{theme}.png"))


def layout_shots(window, page, out, settle, wait_run):
    """The chat's two layouts (light and dark): a new, empty chat with the welcome card, its examples and the input
    centred (chat_layout_empty_*), and a conversation with the input docked at the bottom (chat_layout_docked_*)."""
    window.resize(1500, 950)
    for dark in (False, True):
        theme = "dark" if dark else "light"
        window.set_dark(dark, save=False)
        page.new_chat()
        settle(500)
        window.grab().save(str(out / f"chat_layout_empty_{theme}.png"))
        page.input.setPlainText("quick 1D nitrogen nozzle at 5 bar")
        page.send_typed()
        settle(500)
        page.input.setPlainText("now at 10 bar")               # text in the docked input, as while typing
        settle(300)
        window.grab().save(str(out / f"chat_layout_docked_{theme}.png"))
        page.input.clear()


def trust_states(window, page, out, settle, only=None):
    """The trust card in its four states (made-up numbers through the real trust_panel; see the module text), and
    judged by the settled answer: a stalled residual with a settled Cd (green, chat_trust_settled_*) and a drifting Cd
    (amber, chat_trust_drifting_*)."""
    import numpy as np
    from types import SimpleNamespace

    from aeroflowsim.checks import CheckResult
    from aeroflowsim.chat.store import Message
    from aeroflowsim.chat.trust import trust_panel
    page.new_chat()
    page.send("nose cone of diameter 1 m and length 1 m at Mach 1.5")
    project = window.project
    report = Path(tempfile.mkdtemp()) / "report.md"
    report.write_text("## 15 deg cone at Mach 2 (external_2d): PASS\n", encoding="utf-8")

    def state(friction, model, y_plus, cds, status="converged", history=None, residual=1e-9):
        drag, cd = 51303.9, cds[-1] if cds else 0.9207
        numbers = {"Cd": (cd, "-"), "Cl": (0.0, "-"), "drag": (drag, "N"), "drag_pressure": (drag - friction, "N"),
                   "drag_friction": (friction, "N"), "y_plus_max": (y_plus, "-")}
        result = SimpleNamespace(key_numbers=numbers if status != "diverged" else {}, info={"status": status},
                                 converged=status == "converged", fields={}, residuals=[1.0])
        checks = [CheckResult("Convergence", "info", "The residual dropped 9 orders.")]
        if history is not None:                 # the monitor history the solver records (made up: the rule is shown)
            result.series = {"monitor_Cd": history, "monitor_Cl": 0.0 * history}
            result.info.update(all_monitors=["Cd", "Cl"], converge_on=["Cd", "Cl"], monitor_window=500,
                               monitor_tol=1e-4, monitor_labels={"Cd": ["Drag coefficient Cd", "-"],
                                                                 "Cl": ["Lift coefficient Cl", "-"]})
            result.residuals = list(np.geomspace(1.0, residual, len(history)))
            result.iterations = len(history)
            orders = -float(np.log10(residual))
            checks = [CheckResult("Convergence", "warning", f"The residual dropped only {orders:.1f} orders of "
                                  "magnitude.", orders, "orders"),
                      CheckResult("Run status", "warning", "The run reached its maximum iterations.")]
        if y_plus > 2:
            checks.append(CheckResult("Wall y+", "warning", f"y+ of the first cell reaches {y_plus:.3g}.", y_plus, "-"))
        records = [{"run": k + 1, "status": "converged", "cells": 6000 + 2000 * k, "mesh_inputs": ["surface_size"],
                    "dim": 2, "inputs": {"m": 1}, "key_numbers": {"Cd": [c, "-"]}} for k, c in enumerate(cds)]
        data = trust_panel(project, {"result": result, "checks": checks,
                                     "params": {**project.params(), "flow_model": model}}, records, report_path=report)
        data["run"] = 1
        return data

    states = {"green": state(0.0, "Euler", 0.0, (0.9157, 0.9210)),
              "blue": state(10.1, "Spalart-Allmaras", 193.0, ()),
              "amber": state(5130.0, "Spalart-Allmaras", 193.0, (0.9157, 0.9210)),
              "red": state(0.0, "Euler", 0.0, (), status="diverged")}
    it = np.arange(3000)
    states["settled"] = state(0.0, "Euler", 0.0, (0.9157, 0.9210), status="max_iterations",
                              history=0.921 + 0.05 * np.exp(-it / 150.0), residual=1e-5)
    states["drifting"] = state(0.0, "Euler", 0.0, (0.9157, 0.9210), status="max_iterations",
                               history=0.9 + 1e-5 * it, residual=1e-3)
    if only:
        states = {k: v for k, v in states.items() if k in only}
    for dark in (False, True):
        theme = "dark" if dark else "light"
        window.set_dark(dark, save=False)
        for name, data in states.items():
            page.session.messages = [m for m in page.session.messages if m.kind != "trust"]
            page.session.messages.append(Message("app", "trust", data))
            page.rebuild()
            card = page.card_of("trust")
            card.fold_button.click()                    # the checks unfolded, so every row shows
            settle(400)
            page.scroll.ensureWidgetVisible(card.holder, 0, 20)
            settle(300)
            card.grab().save(str(out / f"chat_trust_{name}_{theme}.png"))


if __name__ == "__main__":
    main()
