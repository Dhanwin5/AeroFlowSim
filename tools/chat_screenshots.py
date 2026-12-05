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
post-processing) after "temperature with 20 levels", and the trust panel after "Check with a finer mesh" - each in
the light and the dark theme (chat_series_*, chat_framed_contour_*, chat_results_panel_*, chat_trust_panel_*).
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

    def press(kind, label):
        card = page.card_of(kind)
        next(b for b in card.buttons if b.text() == label).click()
        settle()

    shots = {}

    def shoot(name):
        settle()
        shots.setdefault(name, []).append(window.grab())

    # a first, older chat for the sidebar
    page.send("Quick 1D estimate of a nitrogen thruster at 5 bar")
    press("question", "Use these values")
    page.new_chat()
    shoot("welcome")
    page.send("Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, 6 mm exit diameter, 8 mm inlet diameter, what thrust?")
    shoot("template_question")
    press("question", "Quasi-1D nozzle")
    shoot("missing_inputs")
    press("question", "Use these values")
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
    press("trust", "Check with a finer mesh")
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
    window.runner.shutdown()
    print("Screenshots in", out)


if __name__ == "__main__":
    main()
