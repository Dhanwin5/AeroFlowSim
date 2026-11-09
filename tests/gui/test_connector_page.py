# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tools > Use with AI assistants: off by default, Save stores the choices, the snippets carry this python, Copy puts
them on the clipboard, Test reports "off" while off and lists the server's tools once allowed."""

import json
import sys

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QPlainTextEdit, QPushButton

from aeroflowsim.api import TOOLS
from aeroflowsim.gui.connector_page import ConnectorDialog
from aeroflowsim.gui.main_window import MainWindow


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "connector.json"
    monkeypatch.setenv("AEROFLOWSIM_CONNECTOR_SETTINGS", str(path))
    return path


def test_off_by_default_and_save(qtbot, tmp_path, settings_file):
    d = ConnectorDialog()
    qtbot.addWidget(d)
    assert not d.allow.isChecked()
    d.allow.setChecked(True)
    d.workspace.setText(str(tmp_path / "ws"))
    d.confirm.setValue(3.0)
    d.accept()
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["allow"] is True and data["confirm_minutes"] == 3.0 and data["workspace"] == str(tmp_path / "ws")
    again = ConnectorDialog()
    qtbot.addWidget(again)
    assert again.allow.isChecked()                     # reopening shows the saved choice


def test_snippets_and_copy(qtbot, settings_file):
    d = ConnectorDialog()
    qtbot.addWidget(d)
    assert [d.tabs.tabText(i) for i in range(d.tabs.count())] == [
        "Claude", "VS Code", "Cursor", "Windsurf", "Claude Code", "Other MCP apps"]     # any MCP app, not only Claude
    desktop = d.findChild(QPlainTextEdit, "snippet_Claude").toPlainText()
    vscode = json.loads(d.findChild(QPlainTextEdit, "snippet_VS Code").toPlainText())
    assert vscode["servers"]["aeroflowsim"]["type"] == "stdio"                         # VS Code's own key: "servers"
    for app in ("Cursor", "Windsurf", "Other MCP apps"):
        entry = json.loads(d.findChild(QPlainTextEdit, f"snippet_{app}").toPlainText())["mcpServers"]["aeroflowsim"]
        assert entry["command"] == sys.executable
    assert json.loads(desktop)["mcpServers"]["aeroflowsim"]["command"] == sys.executable
    copy = [b for b in d.tabs.widget(0).findChildren(QPushButton) if b.text() == "Copy"][0]
    copy.click()
    assert QGuiApplication.clipboard().text() == desktop


def test_test_button_while_off(qtbot, settings_file):
    d = ConnectorDialog()
    qtbot.addWidget(d)
    d.test.click()
    assert "is off" in d.result.text()


def test_test_button_lists_the_tools(qtbot, tmp_path, settings_file):
    pytest.importorskip("mcp")
    d = ConnectorDialog()
    qtbot.addWidget(d)
    d.allow.setChecked(True)
    d.workspace.setText(str(tmp_path / "ws"))
    d.test.click()
    assert f"{len(TOOLS)} tools" in d.result.text(), d.result.text()


def test_tools_menu_has_the_page(qtbot, tmp_path, settings_file):
    w = MainWindow(QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    qtbot.addWidget(w)
    assert "connector" in w.act and "AI assistants" in w.act["connector"].text()


def test_add_to_claude_button_writes_the_plugin_file(qtbot, tmp_path, settings_file, monkeypatch):
    """"Add to Claude": writes AeroFlowSim-Claude-plugin.zip (plugin.json with this program and the workspace, and
    the skill) into the workspace folder, opens that LOCAL folder, and says where to upload it in Claude."""
    import zipfile

    from PySide6.QtGui import QDesktopServices
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()) or True)
    d = ConnectorDialog()
    qtbot.addWidget(d)
    ws = tmp_path / "ws"
    d.workspace.setText(str(ws))
    d.add_claude.click()
    path = ws / "AeroFlowSim-Claude-plugin.zip"
    assert path.is_file() and opened == [ws.as_posix()]
    assert "Customize > Plugins > Add > Upload" in d.result.text()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        manifest = json.loads(z.read(".claude-plugin/plugin.json"))
    assert "skills/aeroflowsim/SKILL.md" in names
    server = manifest["mcpServers"]["aeroflowsim"]
    assert server["command"] == sys.executable
    assert server["args"][-4:] == ["mcp", "--extension", "--workspace", str(ws)]
