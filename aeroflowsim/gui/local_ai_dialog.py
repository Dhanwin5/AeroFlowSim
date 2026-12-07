# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tools > Set up local AI: choose the chat's brain with clicks only.

    Your computer        memory, cores, graphics card -> the suggested brain and why (aeroflowsim/chat/hardware.py)
    Brain                Guided (no AI) / Standard (fast, 2.5 GB download) / Large (more reliable, 5 GB download)
    Local AI server      running on this computer? If not: Download the official installer, Run it, Check again
    Model                on the server? If not: Get the model (the server downloads it), with progress and Cancel
    Advanced             the technical model id and the server's port
    Use this brain       saves the choice (the assistant settings); the chat uses it at once

Nothing is downloaded without a click, every download has progress and Cancel, and the messages typed in the chat
never leave this computer. All network code is in aeroflowsim/assistant/ (net.py, used by local_setup.py); this file
has none (tests/test_gui_privacy.py). The assistant package is imported only when this page opens.
"""

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QProgressBar, QPushButton, QRadioButton, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from aeroflowsim.chat.hardware import BRAINS, GUIDED_LABEL, detect, suggest


class _Bridge(QObject):
    progress = Signal(object, str)          # fraction (None: unknown), text
    done = Signal(str, object)              # what finished ("check", "pull", "download"), its result or an error


def downloads_folder() -> Path:
    return Path.home() / "Downloads"


class LocalAIDialog(QDialog):
    def __init__(self, settings, parent=None, hardware=None):
        super().__init__(parent)
        self.setWindowTitle("Set up local AI")
        self.settings = settings
        self.hardware = hardware or detect()
        self.suggestion = suggest(self.hardware)
        self.models = None                   # the server's models (None: no server found)
        self.installer_path = None
        self.cancel_flag = threading.Event()
        self.busy = None                     # the operation running in the background
        self.bridge = _Bridge()
        self.bridge.progress.connect(self.on_progress)
        self.bridge.done.connect(self.on_done)

        # your computer and the suggestion
        computer = QLabel(" - ".join(self.hardware.lines()))
        suggested = BRAINS[self.suggestion.brain]["label"].split(" (")[0] if self.suggestion.brain else GUIDED_LABEL
        self.suggestion_label = QLabel(f"<b>Suggested: {suggested}.</b> {self.suggestion.reason}")
        self.suggestion_label.setWordWrap(True)

        # the brain
        self.choice = QButtonGroup(self)
        brain_box = QGroupBox("Brain of the chat")
        bv = QVBoxLayout(brain_box)
        current = self._current_choice()
        notes = {None: "Rules read your text; buttons and small forms ask the rest. Works on every computer, no "
                       "download.",
                 "standard": f"A language model on this computer reads your text into a form (about "
                             f"{BRAINS['standard']['memory_gb']:.1f} GB of memory while it runs).",
                 "large": f"Reads harder messages more reliably (about {BRAINS['large']['memory_gb']:.0f} GB of "
                          "memory; best with a graphics card)."}
        self.radios = {}
        for key in (None, "standard", "large"):
            label = GUIDED_LABEL if key is None else BRAINS[key]["label"]
            if key == self.suggestion.brain:
                label += "  - suggested"
            radio = QRadioButton(label)
            radio.setObjectName(f"brain_{key or 'guided'}")
            self.choice.addButton(radio)
            self.radios[key] = radio
            note = QLabel(notes[key])
            note.setWordWrap(True)
            note.setContentsMargins(24, 0, 0, 4)
            bv.addWidget(radio)
            bv.addWidget(note)
        self.radios[current].setChecked(True)

        # the server
        self.server_box = QGroupBox("Local AI server (Ollama)")
        sv = QVBoxLayout(self.server_box)
        self.server_status = QLabel()
        self.server_status.setWordWrap(True)
        self.download_button = QPushButton("Download the installer")
        self.download_button.clicked.connect(self.download)
        self.run_installer_button = QPushButton("Run the installer")
        self.run_installer_button.clicked.connect(self.run_installer)
        self.check_button = QPushButton("Check again")
        self.check_button.clicked.connect(self.check)
        row = QHBoxLayout()
        for b in (self.download_button, self.run_installer_button, self.check_button):
            row.addWidget(b)
        row.addStretch(1)
        sv.addWidget(self.server_status)
        sv.addLayout(row)

        # the model
        self.model_box = QGroupBox("Model")
        mv = QVBoxLayout(self.model_box)
        self.model_status = QLabel()
        self.model_status.setWordWrap(True)
        self.pull_button = QPushButton("Get the model")
        self.pull_button.clicked.connect(self.pull)
        row = QHBoxLayout()
        row.addWidget(self.pull_button)
        row.addStretch(1)
        mv.addWidget(self.model_status)
        mv.addLayout(row)

        # progress of a download
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress_text = QLabel()
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel)
        self.progress_row = QWidget()
        pr = QHBoxLayout(self.progress_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.addWidget(self.progress, 1)
        pr.addWidget(self.cancel_button)
        self.progress_row.hide()

        # advanced
        self.advanced_toggle = QToolButton(text="Advanced", checkable=True)
        self.advanced_toggle.setArrowType(Qt.RightArrow)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.advanced = QWidget()
        af = QFormLayout(self.advanced)
        self.model_id = QLineEdit()
        self.model_id.setObjectName("model_id")
        self.model_id.setToolTip("The technical name of the model on the local AI server")
        self.model_id.textEdited.connect(lambda _t: self.refresh(keep_id=True))
        self.port = QSpinBox(minimum=1, maximum=65535)
        self.port.setValue(int(settings.value("assistant/local_port", 11434) or 11434))
        self.port.valueChanged.connect(lambda _v: self.check())
        af.addRow("Model id", self.model_id)
        af.addRow("Server port (on this computer)", self.port)
        self.advanced.hide()
        self.advanced_toggle.toggled.connect(self._show_advanced)

        # buttons
        privacy = QLabel("Your messages never leave this computer. The internet is used only for the downloads above, "
                         "and only when you click them.")
        privacy.setWordWrap(True)
        privacy.setObjectName("muted")
        self.use_button = QPushButton("Use this brain")
        self.use_button.setDefault(True)
        self.use_button.clicked.connect(self.use)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.use_button)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<b>Your computer</b>"))
        layout.addWidget(computer)
        layout.addWidget(self.suggestion_label)
        layout.addWidget(brain_box)
        layout.addWidget(self.server_box)
        layout.addWidget(self.model_box)
        layout.addWidget(self.progress_row)
        layout.addWidget(self.progress_text)
        layout.addWidget(self.advanced_toggle)
        layout.addWidget(self.advanced)
        layout.addWidget(privacy)
        layout.addLayout(buttons)
        self.resize(640, 560)
        for radio in self.radios.values():
            radio.toggled.connect(self.refresh)
        self.refresh()
        self.check()

    # ------------------------------------------------------------------------------ state

    def _current_choice(self):
        """The saved brain (the assistant settings), else the suggestion."""
        enabled = self.settings.value("assistant/enabled", False) in (True, "true", "True", 1, "1")
        model = str(self.settings.value("assistant/local_model", "") or "")
        if enabled and self.settings.value("assistant/provider", "") == "local" and model:
            return next((k for k, b in BRAINS.items() if b["model"] == model), "standard")
        if self.settings.value("assistant/provider", None) == "rules":
            return None
        return self.suggestion.brain

    def chosen(self):
        return next(k for k, r in self.radios.items() if r.isChecked())

    def chosen_model(self) -> str:
        return self.model_id.text().strip()

    def _show_advanced(self, on):
        self.advanced.setVisible(on)
        self.advanced_toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)

    def refresh(self, *_args, keep_id=False):
        key = self.chosen()
        if not keep_id and key is not None:
            self.model_id.setText(BRAINS[key]["model"])
        local = key is not None
        self.server_box.setEnabled(local and self.busy is None)
        self.model_box.setEnabled(local and self.busy is None)
        if self.models is None:
            from aeroflowsim.assistant.local_setup import installer
            found = installer()
            self.server_status.setText(
                "Not found on this computer. The local AI runs in a separate free program, the local AI server "
                "(Ollama). "
                + (f"Download its official installer (about {found[2]:.1f} GB), run it, then press Check again."
                   if found else "Install it as the user guide says (Set up local AI), then press Check again."))
            self.download_button.setVisible(found is not None)
            self.run_installer_button.setVisible(self.installer_path is not None)
            self.model_status.setText("Needs the local AI server first.")
            self.pull_button.setEnabled(False)
        else:
            from aeroflowsim.assistant.local_setup import has_model
            self.server_status.setText("Running on this computer.")
            self.download_button.hide()
            self.run_installer_button.hide()
            if local and has_model(self.models, self.chosen_model()):
                self.model_status.setText("Ready: the model is on this computer.")
                self.pull_button.setEnabled(False)
            elif local:
                size = BRAINS[key]["download_gb"] if BRAINS[key]["model"] == self.chosen_model() else None
                self.model_status.setText("Not on this computer yet." + (f" Download: {size:.1f} GB (the server "
                                                                          "gets it from its official library)."
                                                                          if size else ""))
                self.pull_button.setEnabled(self.busy is None)
        ready = key is None or (self.models is not None and has_model_safe(self.models, self.chosen_model()))
        self.use_button.setEnabled(ready and self.busy is None)
        self.use_button.setText("Use guided mode" if key is None else "Use this brain")

    # ------------------------------------------------------------------------------ background work

    def _start(self, name, work):
        self.busy = name
        self.cancel_flag.clear()
        self.progress.setValue(0)
        self.progress_row.setVisible(name != "check")
        self.progress_text.setText("")

        def run():
            try:
                result = work()
            except Exception as error:      # noqa: BLE001 - shown on the page
                result = error
            self.bridge.done.emit(name, result)
        threading.Thread(target=run, daemon=True, name=f"aeroflowsim-{name}").start()
        self.refresh()

    def check(self):
        if self.busy is not None:
            return
        from aeroflowsim.assistant.local_setup import server_models
        port = self.port.value()
        self._start("check", lambda: server_models(port=port))

    def pull(self):
        from aeroflowsim.assistant.local_setup import pull_model
        model, port = self.chosen_model(), self.port.value()
        self._start("pull", lambda: pull_model(model, self.bridge.progress.emit, self.cancel_flag.is_set, port=port))

    def download(self):
        from aeroflowsim.assistant.local_setup import download_installer

        def progress(done, total):
            self.bridge.progress.emit(done / total if total else None,
                                      f"{done / 1e9:.2f} of {total / 1e9:.2f} GB" if total else f"{done / 1e9:.2f} GB")
        self._start("download", lambda: download_installer(downloads_folder(), progress, self.cancel_flag.is_set))

    def cancel(self):
        self.cancel_flag.set()
        self.progress_text.setText("Cancelling...")

    def on_progress(self, fraction, text):
        if fraction is None:
            self.progress.setRange(0, 0)            # busy indicator while the size is unknown
        else:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(1000 * fraction))
        self.progress_text.setText(text)

    def on_done(self, name, result):
        self.busy = None
        self.progress_row.hide()
        self.progress.setRange(0, 1000)
        if isinstance(result, Exception):
            if name == "check":
                self.models = None
                self.progress_text.setText("")
            else:
                self.progress_text.setText(f"Did not work: {result}")
        elif name == "check":
            self.models = list(result)
            self.progress_text.setText("")
        elif name == "pull":
            self.progress_text.setText("The model is ready." if result else "Cancelled; nothing was kept.")
            if result:
                self.check()
                return
        elif name == "download":
            self.installer_path = result
            self.progress_text.setText(f"Downloaded to {result}. Press Run the installer." if result else
                                       "Cancelled; nothing was kept.")
        self.refresh()

    def run_installer(self):
        if self.installer_path is not None and Path(self.installer_path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.installer_path)))

    # ------------------------------------------------------------------------------ the choice

    def use(self):
        """Save the brain as the assistant settings the chat reads (and the Setup step's assistant panel)."""
        key = self.chosen()
        if key is None:
            self.settings.setValue("assistant/provider", "rules")
        else:
            self.settings.setValue("assistant/enabled", True)
            self.settings.setValue("assistant/provider", "local")
            self.settings.setValue("assistant/local_model", self.chosen_model())
            self.settings.setValue("assistant/local_host", "localhost")
            self.settings.setValue("assistant/local_port", self.port.value())
        self.settings.sync()
        self.accept()

    def closeEvent(self, event):                 # noqa: N802 - Qt name
        self.cancel_flag.set()                   # a running download stops; nothing half-done is kept
        super().closeEvent(event)

    def reject(self):
        self.cancel_flag.set()
        super().reject()


def has_model_safe(models, model) -> bool:
    from aeroflowsim.assistant.local_setup import has_model
    return bool(model) and has_model(models, model)
