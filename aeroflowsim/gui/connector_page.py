# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tools > Use with AI assistants: allow the AI connector, choose its workspace folder, copy the snippet for Claude
Desktop, Claude Code or any MCP client, and test that the server starts.

Off by default. This dialog only stores choices (aeroflowsim/connector/settings.py) and shows text to copy: it never
edits another program's configuration files and contains no network code. The Test button starts the server in a
separate process (aeroflowsim/connector/selftest.py), the way an AI client does.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTabWidget,
                               QVBoxLayout, QWidget)

from aeroflowsim.connector import snippets
from aeroflowsim.connector.settings import load_settings, save_settings

INTRO = ("An AI assistant (any app that supports MCP) can set up, mesh, check, run and "
         "report AeroFlowSim projects for you. It works only through the template inputs, the same checks and the "
         "same solver as this window, only inside the workspace folder below, never deletes anything, and asks you "
         "before long runs. The connection is local (the app starts AeroFlowSim on this computer). What the "
         "assistant reads - numbers, tables, pictures - becomes part of your conversation with the AI provider. "
         "Off until you allow it here.")


class ConnectorDialog(QDialog):
    def __init__(self, parent=None, settings_path=None):
        super().__init__(parent)
        self.settings_path = settings_path
        self.s = load_settings(settings_path)
        self.setWindowTitle("Use with AI assistants")
        self.setMinimumWidth(640)

        intro = QLabel(INTRO)
        intro.setWordWrap(True)
        self.allow = QCheckBox("Allow AI connector")
        self.allow.setChecked(self.s.allow)
        self.workspace = QLineEdit(str(self.s.workspace_path()))
        browse = QPushButton("Choose...")
        browse.clicked.connect(self._choose_folder)
        row = QHBoxLayout()
        row.addWidget(self.workspace, 1)
        row.addWidget(browse)
        self.confirm = QDoubleSpinBox()
        self.confirm.setRange(0.1, 10000.0)
        self.confirm.setSuffix(" min")
        self.confirm.setValue(self.s.confirm_minutes)
        form = QFormLayout()
        form.addRow(self.allow)
        form.addRow("Workspace folder", row)
        form.addRow("Ask before runs longer than", self.confirm)

        # "Add to Claude": write the Claude plugin file of this computer (program path + workspace + skill) into the
        # workspace folder and show it; the user uploads it in Claude > Customize > Plugins > Add > Upload.
        self.add_claude = QPushButton("Make the Claude plugin file")
        self.add_claude.setObjectName("add_to_claude")
        self.add_claude.setToolTip("Writes AeroFlowSim-Claude-plugin.zip into the workspace folder. In Claude: Customize "
                                   "> Plugins > Add > Upload, choose that file. Installing it is your permission for "
                                   "Claude to use AeroFlowSim inside the workspace folder.")
        self.add_claude.clicked.connect(self._add_to_claude)

        self.tabs = QTabWidget()
        python = None                                   # snippets: this Python, or the installed program itself
        program = snippets.server_entry()["command"]
        # One tab per AI app (any app that speaks MCP works; these are the common ones with their exact format)
        # Tabs in alphabetical order ("Other" last); no app is put first or given a button outside its own tab.
        self._add_tab("Claude", snippets.claude_desktop_json(python),
                      "Claude desktop app: easiest is the button below (then in Claude: Customize > Plugins > Add > "
                      "Upload). By hand (older versions): add this to "
                      f"{snippets.desktop_config_location()} (Settings > Developer > Edit Config), then restart.",
                      extra=self.add_claude)
        self._add_tab("Claude Code", "\n".join(snippets.claude_code_plugin_commands()) + "\n\n# or the server alone:\n"
                      + snippets.claude_code_command(python),
                      "Plugin (skill + server): type the two /plugin lines in Claude Code. Server alone: run the "
                      "claude mcp add line in a terminal.\n" + program)
        self._add_tab("Cursor", snippets.cursor_json(python), snippets.APP_NOTES["Cursor"])
        self._add_tab("VS Code", snippets.vscode_json(python), snippets.APP_NOTES["VS Code"])
        self._add_tab("Windsurf", snippets.windsurf_json(python), snippets.APP_NOTES["Windsurf"])
        self._add_tab("Other MCP apps", snippets.generic_json(python),
                      "Any other AI app that supports MCP servers on this computer (stdio): the common mcpServers "
                      "entry. See your app's documentation for where it goes. Tick 'Allow AI connector' above.")

        self.test = QPushButton("Test: start the server and list its tools")
        self.test.clicked.connect(self._run_test)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addLayout(form)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.test)
        layout.addWidget(self.result)
        layout.addWidget(buttons)

    def _add_tab(self, title, text, note, extra=None):
        page = QWidget()
        box = QVBoxLayout(page)
        label = QLabel(note)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        edit = QPlainTextEdit(text)
        edit.setReadOnly(True)
        edit.setObjectName(f"snippet_{title}")
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(text))
        box.addWidget(label)
        box.addWidget(edit, 1)
        box.addWidget(copy, 0, Qt.AlignRight)
        if extra is not None:
            box.addWidget(extra)
        self.tabs.addTab(page, title)

    def _add_to_claude(self):
        """Write the plugin file into the workspace folder, open that folder, and say what to do in Claude."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from aeroflowsim.connector.plugin_file import write_plugin_file
        self.apply()                                   # the workspace shown is the one written into the plugin
        workspace = self.s.workspace_path()
        try:
            path = write_plugin_file(workspace, workspace)
        except OSError as error:
            self.result.setText(f"Could not write the plugin file: {error}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))     # show the (local) folder
        self.result.setText(f"Plugin file made: {path}\nIn Claude: Customize > Plugins > Add > Upload, choose this "
                            "file, then Upload. Then ask Claude: \"List the AeroFlowSim templates\".")

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Workspace folder of the AI connector", self.workspace.text())
        if folder:
            self.workspace.setText(folder)

    def apply(self):
        self.s.allow = self.allow.isChecked()
        self.s.workspace = self.workspace.text().strip()
        self.s.confirm_minutes = float(self.confirm.value())
        save_settings(self.s, self.settings_path)

    def accept(self):
        self.apply()
        super().accept()

    def _run_test(self):
        from aeroflowsim.connector.selftest import run_selftest
        self.apply()                                  # test what is shown
        self.result.setText("Starting the server...")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            QApplication.processEvents()
            out = run_selftest()
        finally:
            QApplication.restoreOverrideCursor()
        if out.get("ok"):
            self.result.setText(f"The server works: {len(out['tools'])} tools ({', '.join(out['tools'][:6])}, ...).")
        else:
            self.result.setText(f"Not working: {out.get('error', '')}")
