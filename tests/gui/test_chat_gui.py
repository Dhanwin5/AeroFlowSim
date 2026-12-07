# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The chat page (gui/chat_window.py) in the main window, with the user's next actions (rule 19): start a chat,
answer with buttons, approve the plan, watch the run, numbers / pictures / trust panel, a follow-up and compare, stop
and continue, cancel, switch to the workbench and back, change an input in the workbench, close and reopen the
program, the sidebar (open, rename, duplicate, delete to the recycle bin), a local AI read in the background with
Cancel, theme and units, feedback. Guided mode (no AI) throughout; no network."""

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from aeroflowsim.gui import chat_window
from aeroflowsim.gui.main_window import MainWindow

RUN_TIMEOUT_MS = 180_000


@pytest.fixture
def projects(tmp_path, monkeypatch):
    """New chats go to a temporary projects folder (never the user's Documents)."""
    folder = tmp_path / "projects"
    folder.mkdir()
    monkeypatch.setattr("aeroflowsim.project.default_projects_dir", lambda: folder)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    return folder


def make_window(qtbot, tmp_path):
    w = MainWindow(QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    qtbot.addWidget(w)
    w.show()
    return w


@pytest.fixture
def window(qtbot, tmp_path, projects):
    w = make_window(qtbot, tmp_path)
    yield w
    w.runner.shutdown()


def chat(window):
    window.set_chat_mode(True)
    return window.chat_page


def type_message(qtbot, page, text):
    page.input.setPlainText(text)
    qtbot.keyClick(page.input, Qt.Key_Return)


def click(page, kind, label):
    """Press the button `label` on the newest card of this kind. "Use these values" when the text gave everything (no
    question after the last plan card): the plan of the current values, as that button shows it."""
    if kind == "question" and label == "Use these values":
        order = [m.kind for m, _c in page.cards]
        q = max((i for i, k in enumerate(order) if k == "question"), default=-1)
        if max((i for i, k in enumerate(order) if k == "plan"), default=-1) > q:
            page.press("plan", {}, "Show the plan")
            return
    card = page.card_of(kind)
    assert card is not None, f"no {kind} card; cards: {[m.kind for m, _c in page.cards]}"
    button = next((b for b in card.buttons if b.text() == label), None) or next(   # "Run" also: "Run (may take ...)"
        (b for b in card.buttons if b.text().startswith(label + " (")), None)
    assert button is not None, f"{label!r} not in {[b.text() for b in card.buttons]}"
    button.click()


def wait_run(qtbot, page):
    qtbot.waitUntil(lambda: not page.session.running, timeout=RUN_TIMEOUT_MS)


def kinds(page):
    return [m.kind for m, _c in page.cards]


# ---------------------------------------------------------------------------------- mode switch

def test_chat_and_workbench_switch(window):
    assert not window.chat_mode() and window.chat_page is None              # the workbench by default
    page = chat(window)
    assert window.chat_mode() and window.act["chat"].isChecked()
    assert not any(d.isVisible() for d in window.docks.values())             # panels belong to the workbench
    assert kinds(page) == ["text"] and len(page.card_of("text").buttons) == 4   # three examples, Set up local AI
    assert page.card_of("text").buttons[-1].text() == "Set up local AI"
    assert page.brain_label.text() == "Guided (no AI)"
    window.set_chat_mode(False)
    assert not window.chat_mode() and window.docks["inputs"].isVisible()
    assert window.settings.value("mode") == "workbench"


def test_the_welcome_page_starts_a_chat(window):
    from PySide6.QtWidgets import QPushButton
    button = window.pages["welcome"].findChild(QPushButton, "startchat")
    button.click()
    assert window.chat_mode() and window.project is None


# ---------------------------------------------------------------------------------- the whole conversation

def test_a_nozzle_chat_from_first_message_to_compare(qtbot, window, projects):
    page = chat(window)
    type_message(qtbot, page, "Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, 6 mm exit, 8 mm inlet, what thrust?")
    assert window.project.case.name == "nozzle_axi"                                  # the recommended template
    click(page, "text", "Quick 1D estimate instead")                                 # a new chat, the 1D template
    p = window.project
    assert p is not None and p.case.name == "quasi1d_nozzle" and p.folder.parent == projects
    assert p.values["p0"] == 1e6 and p.folder.name.startswith("Quasi-1D nozzle, N2, 10 bar")
    assert window.undo.count() >= 1 and not window.unsaved()                         # undoable and saved
    assert page.card_of("question") is None                                          # the text gave what matters
    plan = page.card_of("plan")
    assert plan.view.table["rows"][0] and plan.buttons[0].text().startswith("Run (about ")
    click(page, "plan", "Run")
    assert page.card_of("progress") is not None and window.runner.busy             # one runner, shared
    wait_run(qtbot, page)
    assert page.card_of("progress") is None
    result = page.card_of("result")
    assert result.view.level == "ok" and result.view.table["bold"][0]              # the asked thrust first, bold
    trust = page.card_of("trust")
    assert trust.view.title.startswith("Ready to use") and trust.fold_button.text() == f"▸ Show the {len(trust.view.rows)} checks"
    assert not trust.folded_rows.isVisible()
    trust.fold_button.click()
    assert trust.folded_rows.isVisible() and "✓ reliable" in json.dumps(result.view.table, ensure_ascii=False)
    assert window.project.status("run") == "ok"
    # pictures on demand (three kinds)
    for text in ("show me the Mach number", "plot the wall pressure", "residual history"):
        before = kinds(page).count("picture")
        type_message(qtbot, page, text)
        assert kinds(page).count("picture") == before + 1, text                      # a NEW picture each time
        card = page.card_of("picture")
        label = card.findChild(QLabel, "chatpicture")
        assert label is not None and label.pixmap() is not None and not label.pixmap().isNull(), text
    # a follow-up change keeps the first run, then compare
    type_message(qtbot, page, "now at 30 bar")
    assert window.project.values["p0"] == 3e6 and "Chat run 1" in " ".join(page.card_of("plan").view.lines)
    page.rebuild()                                                                    # old card now out of date
    first = next(c for m, c in page.cards if m.kind == "result" and not m.data.get("check"))
    assert first.view.lines[0].startswith("OUT OF DATE")
    click(page, "plan", "Run")
    wait_run(qtbot, page)
    type_message(qtbot, page, "compare")
    compare = page.card_of("compare")
    assert compare.view.title == "Run 1 and run 2" and compare.view.table["rows"][0][0] == "Total (chamber) pressure"
    # the workbench shows the same project and result
    click(page, "result", "Open in workbench")
    assert not window.chat_mode() and window.current_step == "results"
    # an input changed in the workbench appears in the chat
    window.set_inputs({"T0": 350.0}, "change T0")
    window.set_chat_mode(True)
    assert "Changed in the workbench" in page.card_of("text").view.lines[0]
    # feedback stays on this computer; Chat > Copy feedback
    click(page, "trust", "Useful")
    assert (window.project.folder / "feedback.jsonl").is_file()
    window.copy_feedback()
    assert "useful" in QApplication.clipboard().text()
    # theme and units redraw the cards
    window.set_dark(True)
    assert page.card_of("result") is not None
    window.set_dark(False)


def test_close_and_reopen_the_program(qtbot, tmp_path, projects):
    w = make_window(qtbot, tmp_path)
    page = chat(w)
    type_message(qtbot, page, "quick 1D nozzle at 5 bar")
    click(page, "question", "Use these values")
    folder = w.project.folder
    n = len(page.session.messages)
    w.close()
    w.runner.shutdown()
    again = make_window(qtbot, tmp_path)                       # the program remembers Chat mode
    try:
        assert again.chat_mode()
        rows = again.chat_page.rows
        assert [r.folder for r in rows] == [folder] and rows[0].status == "none"
        again.chat_page.open_chat(folder)
        assert again.project.folder == folder and len(again.chat_page.session.messages) == n
        assert again.chat_page.card_of("plan") is not None
    finally:
        again.runner.shutdown()


# ---------------------------------------------------------------------------------- stop, continue, cancel

def test_stop_and_continue_a_2d_run_then_cancel(qtbot, window):
    page = chat(window)
    page.session.auto_check = False                            # Stop of the plan's own run (the check's: test_chat.py)
    type_message(qtbot, page, "diamond airfoil at Mach 2 in air")
    click(page, "question", "Use these values")
    click(page, "plan", "Run")
    qtbot.waitUntil(lambda: (page.session.progress is not None and page.session.progress.data.get("iteration", 0) > 5),
                    timeout=RUN_TIMEOUT_MS)
    click(page, "progress", "Stop")
    wait_run(qtbot, page)
    result = page.card_of("result")
    assert result.view.title.endswith("stopped by you") or "stopped" in result.view.title.lower()
    stopped_at = page.session.runs[-1]["iterations"]
    click(page, "result", "Continue the run")
    qtbot.waitUntil(lambda: page.session.progress is not None and page.session.progress.data.get("iteration", 0)
                    > stopped_at, timeout=RUN_TIMEOUT_MS)
    click(page, "progress", "Cancel")                          # ends at once, keeps nothing new
    wait_run(qtbot, page)
    assert "Cancelled" in page.card_of("text").view.lines[0]
    assert window.project.load_results()["result"].iterations == stopped_at
    assert not window.runner.busy


# ---------------------------------------------------------------------------------- the sidebar

def test_sidebar_rename_duplicate_delete(qtbot, window, projects, monkeypatch):
    page = chat(window)
    type_message(qtbot, page, "quick 1D nozzle at 5 bar")
    first = window.project.folder
    page.new_chat()
    assert window.project is None and kinds(page) == ["text"]
    type_message(qtbot, page, "NACA 0012 at Mach 0.8")
    second = window.project.folder
    assert [r.folder for r in page.rows] == [second, first]                       # newest first
    page.search.setText("quick")
    assert [r.folder for r in page.rows] == [first]
    page.search.setText("")
    # open the first chat from the sidebar
    page.open_chat(first)
    assert window.project.folder == first and page.session.messages[0].data["text"] == "quick 1D nozzle at 5 bar"
    # rename the open chat: the project folder follows, the chat reopens
    row = next(r for r in page.rows if r.folder == first)
    assert page.rename_chat(row, "My thruster")
    assert window.project.folder == projects / "My thruster.afsproj" and page.session.messages
    # duplicate
    row = next(r for r in page.rows if r.name == "My thruster")
    copy = page.duplicate_chat(row)
    assert copy.name == "My thruster copy.afsproj" and (copy / "chat.jsonl").is_file()
    # delete goes to the recycle bin after a question
    trashed = []
    monkeypatch.setattr(chat_window, "move_to_trash", lambda path: trashed.append(Path(path)) or True)
    row = next(r for r in page.rows if r.folder == copy)
    assert page.delete_chat(row)
    assert trashed == [copy]
    row = next(r for r in page.rows if r.name == "My thruster")
    assert page.delete_chat(row) and window.project is None                       # the open chat: closed first


# ---------------------------------------------------------------------------------- a local AI

class SlowBrain:
    """A model that takes its time (as a local model on a processor does)."""

    name, label, from_model = "slow", "Local AI", True

    def __init__(self, seconds, answer):
        self.seconds, self.answer, self.notes = seconds, answer, []

    def read(self, text, state):
        time.sleep(self.seconds)
        from aeroflowsim.chat.intent import parse
        return parse(json.dumps(self.answer))


def answer(p0):
    return {"intent": "change_inputs", "template": None,
            "proposals": [{"field": "p0", "value": p0, "unit": "bar", "reason": f"{p0} bar"}],
            "result_request": {"kind": None, "field": None}}


def test_a_local_ai_reads_in_the_background_and_cancel_falls_back(qtbot, window):
    page = chat(window)
    type_message(qtbot, page, "quick 1D nozzle")
    click(page, "question", "Use these values")
    page.brain = page.session.brain = SlowBrain(0.3, answer(12))
    type_message(qtbot, page, "now at 12 bar")
    assert window.project.values["p0"] == 1.2e6 and not page.thinking            # read by the (slow) model
    page.brain = page.session.brain = SlowBrain(3.0, answer(40))
    from PySide6.QtCore import QTimer
    seen = {}

    def press_cancel():
        seen["thinking"] = page.thinking and page.thinking_bar.isVisible() and not page.input.isEnabled()
        page.thinking_cancel.click()
    QTimer.singleShot(300, press_cancel)
    type_message(qtbot, page, "now at 20 bar")
    assert seen["thinking"]
    assert window.project.values["p0"] == 2e6                                       # guided mode read it instead
    notes = [m.data.get("text", "") for m in page.session.messages if m.kind == "text"]
    assert any("You cancelled the local AI" in n for n in notes) and page.input.isEnabled()


def test_the_chat_never_imports_qt_free_code_into_the_window_at_start(qtbot, tmp_path):
    """Opening the program in the workbench does not load the chat (nor the assistant package)."""
    import subprocess
    import sys
    code = ("import sys\nfrom PySide6.QtWidgets import QApplication\nfrom PySide6.QtCore import QSettings\n"
            "app = QApplication([])\nfrom aeroflowsim.gui.main_window import MainWindow\n"
            f"w = MainWindow(QSettings(r'{tmp_path / 'x.ini'}', QSettings.IniFormat))\n"
            "print('LOADED', sorted(m for m in sys.modules if m.startswith(('aeroflowsim.chat', 'aeroflowsim.assistant'))))\n"
            "w.runner.shutdown()\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=Path(__file__).resolve().parent.parent.parent)
    assert "LOADED []" in done.stdout, done.stdout + done.stderr


# ---------------------------------------------------------------------------------- Set up local AI

def test_set_up_local_ai_with_clicks_only(qtbot, window, monkeypatch):
    """No server -> Download the installer -> Run it -> Check again -> Get the model -> Use this brain: the chat's
    brain is the local AI. Fake server and downloads (nothing leaves the computer in this test)."""
    from aeroflowsim.assistant import local_setup
    from aeroflowsim.chat.hardware import Hardware
    from aeroflowsim.gui import local_ai_dialog
    state = {"server": False, "models": [], "opened": []}

    def models(host="localhost", port=11434):
        if not state["server"]:
            raise local_setup.AssistantError("Could not reach the server (refused).")
        return list(state["models"])

    def pull(model, on_progress, cancelled, host="localhost", port=11434):
        on_progress(0.5, "pulling (1.25 of 2.50 GB)")
        state["models"].append(model)
        return True

    def download(folder, on_progress, cancelled, platform=None):
        on_progress(10, 20)
        path = Path(folder) / "setup.exe"
        path.write_bytes(b"x")
        return path
    monkeypatch.setattr(local_setup, "server_models", models)
    monkeypatch.setattr(local_setup, "pull_model", pull)
    monkeypatch.setattr(local_setup, "download_installer", download)
    monkeypatch.setattr(local_setup, "installer", lambda platform=None: ("https://example.invalid/x", "setup.exe", 1.2))
    monkeypatch.setattr(local_ai_dialog, "downloads_folder", lambda: Path(window.settings.fileName()).parent)
    monkeypatch.setattr(local_ai_dialog.QDesktopServices, "openUrl", lambda url: state["opened"].append(url))
    page = chat(window)
    dialog = local_ai_dialog.LocalAIDialog(window.settings, window, hardware=Hardware(15.6, 8, 8.0))
    qtbot.addWidget(dialog)
    assert dialog.suggestion.brain == "large" and dialog.radios["large"].isChecked()
    assert "suggested" in dialog.radios["large"].text() and "Qwen3 8B" in dialog.radios["large"].text()   # names shown: the user's decision, 7 Dec 2026
    qtbot.waitUntil(lambda: dialog.busy is None)
    assert "Not found" in dialog.server_status.text() and not dialog.use_button.isEnabled()
    dialog.radios["standard"].setChecked(True)                                   # the faster one
    assert dialog.chosen_model() == "qwen3:4b" and not dialog.advanced.isVisible()   # the id only under Advanced
    dialog.download_button.click()
    qtbot.waitUntil(lambda: dialog.busy is None)
    dialog.run_installer_button.click()
    assert state["opened"] and state["opened"][0].isLocalFile()
    state["server"] = True                                                        # the user installed it
    dialog.check_button.click()
    qtbot.waitUntil(lambda: dialog.busy is None)
    assert dialog.server_status.text().startswith("Running") and dialog.pull_button.isEnabled()
    dialog.pull_button.click()
    qtbot.waitUntil(lambda: dialog.busy is None and "Ready" in dialog.model_status.text())
    assert dialog.use_button.isEnabled()
    dialog.use_button.click()
    assert window.settings.value("assistant/provider") == "local"
    assert window.settings.value("assistant/local_model") == "qwen3:4b"
    page.choose_brain()
    assert page.brain_label.text() == "Local AI" and page.brain.from_model
    # back to guided mode
    window.settings.setValue("assistant/provider", "rules")
    page.choose_brain()
    assert page.brain_label.text() == "Guided (no AI)"


# ---------------------------------------------------------------------------------- tester's chat, 5 Dec 2026

TESTER = "Draw a 2D nose cone of dia = 1m and length =1 and analyze them at mach 1 and mach 3"


def test_the_testers_chat_series_framed_pictures_and_the_results_panel(qtbot, window):
    """The whole chat without the workbench: 2 runs on one card, the table and a picture per run, the trust panel,
    and the Results panel (the workbench's own post-processing) driven by words."""
    page = chat(window)
    type_message(qtbot, page, TESTER)
    page.host.apply_inputs({"max_iter": 150, "surface_size": 0.03}, "test: short runs")
    click(page, "question", "Use these values")
    plan = page.card_of("plan")
    assert any("2 runs: Mach 1, Mach 3" in line for line in plan.view.lines)
    assert "Flow model" in json.dumps(plan.view.table)                    # the physics is on the card
    click(page, "plan", "Apply: Strong-shock start")
    click(page, "plan", "Run 2 runs")
    qtbot.waitUntil(lambda: page.card_of("series") is not None, timeout=2 * RUN_TIMEOUT_MS)
    wait_run(qtbot, page)
    series = page.card_of("series")
    assert series.view.table["headers"] == ["", "Mach 1", "Mach 3"]
    assert [m.data["snapshot"] for m, _c in page.cards if m.kind == "picture"][-2:] == ["Chat run 1", "Chat run 2"]
    assert window.project.values["mach"] == 3.0 and not window.runner.busy
    # the Results panel: the same workspace as the workbench, framed on the body (not the 40 m far field)
    rp = page.results_page
    assert rp is not None and page.results_box.isVisible() and rp.post_area.isVisible()
    view = rp.grid.views[0]
    domain = window.mesh.nodes[:, 1].max() - window.mesh.nodes[:, 1].min()
    assert view.plotter.camera.parallel_scale < 0.2 * domain
    type_message(qtbot, page, "temperature with 20 levels")
    scene = rp.display.scenes[0]
    assert scene.field == "T" and scene.contour_lines and scene.n_levels == 20
    framed = view.plotter.camera.parallel_scale
    type_message(qtbot, page, "zoom on the nose")
    assert view.plotter.camera.parallel_scale < framed
    type_message(qtbot, page, "integrals")
    assert rp.post_tabs.tabText(rp.post_tabs.currentIndex()) == "Reports"
    # the workbench's own Results page is untouched by the chat's panel
    assert window.pages["results"] is not rp
    page.results_button.setChecked(False)
    assert not page.results_box.isVisible()


def test_attach_and_drop_a_mesh_file_in_the_chat(qtbot, window):
    from PySide6.QtCore import QMimeData, QPointF, QUrl
    from PySide6.QtGui import QDropEvent
    page = chat(window)
    assert page.attach_button.isVisible() and page.acceptDrops()
    data = Path(__file__).resolve().parent.parent / "data"
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(data / "sample.su2"))])
    event = QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    page.dropEvent(event)
    assert window.project is not None and window.project.case.name == "imported_mesh"
    card = page.card_of("question")
    assert len(card.view.choices) == 4                                   # one row of type buttons per boundary
    for tag, kind in (("left", "inlet"), ("right", "outlet"), ("bottom", "symmetry"), ("top", "wall")):
        page.press("tag_type", {"tag": tag, "type": kind}, "")
    click(page, "question", "Use these boundary types")
    assert page.card_of("question").view.lines[0].startswith("How fast does it fly?")      # the only missing input: the speed


def test_the_installer_tick_box_opens_set_up_local_ai_once_and_downloads_nothing(tmp_path):
    from aeroflowsim.gui.app import wants_local_ai_setup
    iss = (Path(__file__).resolve().parents[2] / "tools" / "installer" / "aeroflowsim.iss").read_text(encoding="utf-8")
    task = next(line for line in iss.splitlines() if line.startswith('Name: "setuplocalai"'))
    assert "Flags: unchecked" in task and "nothing is downloaded" in task
    ini = next(line for line in iss.splitlines() if line.startswith("Filename:") and "setup_local_ai" in line)
    assert "Tasks: setuplocalai" in ini and "http" not in ini.lower()
    path = tmp_path / "AeroFlowSim.ini"
    path.write_text("[first_start]\nsetup_local_ai=true\n", encoding="utf-8")
    settings = QSettings(str(path), QSettings.IniFormat)
    assert wants_local_ai_setup(settings) is True
    assert wants_local_ai_setup(QSettings(str(path), QSettings.IniFormat)) is False        # only once
    assert wants_local_ai_setup(settings, ["AeroFlowSim", "--setup-local-ai"]) is True


def test_draw_from_words_shows_the_three_candidates_and_the_pick_in_the_window(qtbot, window):
    from aeroflowsim.chat.brains import FixedBrain
    from tests.test_chat import CAR, OGIVE
    page = chat(window)
    page.brain = page.session.brain = FixedBrain([CAR, OGIVE, CAR])
    type_message(qtbot, page, "draw a tent outline, 4.5 m long")          # no family: the free drawing
    card = page.card_of("sketches")
    assert card is not None and [b.text() for b in card.buttons][:4] == ["Use 1", "Use 2", "Use 3", "Try again"]
    picture = card.findChild(QLabel, "chatpicture")
    assert picture is not None and picture.pixmap() is not None and picture.pixmap().width() > 300
    assert window.project is None                                       # nothing is made before the pick
    click(page, "sketches", "Use 2")
    assert window.project.case.name == "geometry_2d"
    assert page.card_of("question").view.lines[0].startswith('"rounded wedge"')


def test_the_car_pick_shows_three_pictures_and_the_pick_becomes_the_shape(qtbot, window):
    """"air flow around my car": three exact car shapes in one picture, Use 3, then the plain speed question."""
    from PySide6.QtWidgets import QLabel
    page = chat(window)
    type_message(qtbot, page, "air flow around my car")
    card = page.card_of("sketches")
    assert card.view.title.startswith("Pick a shape") and window.project is None
    label = card.findChild(QLabel, "chatpicture")
    assert label is not None and label.pixmap() is not None and not label.pixmap().isNull()
    click(page, "sketches", "Use 3")
    assert window.project.values["car_profile.kind"] == "Estateback"
    assert page.card_of("question").view.lines[0].startswith("How fast does it go?")
    click(page, "text", "Longer")
    assert window.project.values["car_profile.length"] == pytest.approx(4.73)       # +130 mm (DrivAerNet++)


def test_the_input_is_centred_on_a_new_chat_and_docked_in_a_conversation(qtbot, window):
    """Layout (the user's specification, 7 Dec 2026): a new, empty chat shows the welcome card, its examples and the
    input together in the middle (one column of at most 800 px); after the first message the input is docked at the
    bottom; New chat brings the centred state back. The same input widget moves: its text and focus are kept."""
    page = chat(window)
    page.new_chat()
    qtbot.waitUntil(lambda: page.centred is True)
    assert page.input_bar.parent() is page.input_slot and page.input_slot.isVisible() and not page.dock.isVisible()
    assert page.column.maximumWidth() == chat_window.COLUMN_WIDTH
    qtbot.wait(300)                                                         # let the layout settle
    welcome = page.cards[0][1].holder
    assert page.column_layout.indexOf(welcome) < page.column_layout.indexOf(page.input_slot)   # input under the card
    gap = page.input_slot.geometry().top() - welcome.geometry().bottom()
    assert 0 < gap <= 24                                                    # ~16 px, no big empty space
    middle = page.scroll.viewport().height() / 2
    group = (welcome.geometry().top() + page.input_slot.geometry().bottom()) / 2
    assert abs(group - middle) < 40                                         # centred vertically
    page.input.setPlainText("draft text")
    page.input.setFocus()
    page.set_centred(False)                                                 # moving keeps the text and the focus
    assert page.input.toPlainText() == "draft text" and page.input.hasFocus()
    page.set_centred(True)
    # the input box grows with the text up to 8 lines, then scrolls
    h3 = page.input.height()
    page.input.setPlainText("\n".join(["line"] * 5))
    h5 = page.input.height()
    page.input.setPlainText("\n".join(["line"] * 20))
    h20 = page.input.height()
    assert h3 < h5 < h20 and h20 == page.input.height()
    page.input.setPlainText("\n".join(["line"] * 30))
    assert page.input.height() == h20                                       # at most 8 lines: then it scrolls
    page.input.clear()
    type_message(qtbot, page, "quick 1D nitrogen nozzle at 5 bar")
    qtbot.waitUntil(lambda: page.centred is False)
    assert page.input_bar.parent() is page.dock_inner and page.dock.isVisible() and not page.input_slot.isVisible()
    assert page.dock_inner.maximumWidth() == chat_window.COLUMN_WIDTH
    page.new_chat()
    qtbot.waitUntil(lambda: page.centred is True)
    assert page.input_bar.parent() is page.input_slot
