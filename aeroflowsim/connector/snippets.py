# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The configuration text a user copies into an AI client (the GUI page shows it with a Copy button; AeroFlowSim never
edits another program's configuration files).

Formats checked against the current official documentation (November 2026):
  * Claude Desktop: claude_desktop_config.json, {"mcpServers": {name: {"command", "args", "env"}}}
    (modelcontextprotocol.io, "Connect to local MCP servers"); file in %APPDATA%\\Claude (Windows),
    ~/Library/Application Support/Claude (macOS), ~/.config/Claude (Linux).
  * Claude Code: `claude mcp add --transport stdio --scope user <name> -- <command> <args>` (code.claude.com/docs/en/mcp), or the plugin in
    integrations/claude (skill + server) from the marketplace at the repository root.
  * Any other MCP client: the same {"mcpServers": ...} JSON (the common format), stdio transport.
"""

import json
import sys

SERVER_NAME = "aeroflowsim"


def installed_program() -> bool:
    """True inside the installed program (AeroFlowSim.exe / .app / AppImage, built by PyInstaller): there is no
    python to give an AI app, the program itself serves the connector with  AeroFlowSim mcp ."""
    return bool(getattr(sys, "frozen", False))


EXTENSION_NAME = "AeroFlowSim-claude.mcpb"        # bundled by tools/build_installer.py into <program>/claude/


def extension_file():
    """The one-click Claude Desktop extension shipped with the installed program (tools/build_mcpb.py), or None
    (a source installation: build it with  python tools/build_mcpb.py )."""
    from pathlib import Path
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return None
    path = Path(base) / "claude" / EXTENSION_NAME
    return path if path.is_file() else None


def server_entry(python=None) -> dict:
    """How an AI app starts the server: `<python> -m aeroflowsim mcp` (a Python installation), or `<program> mcp`
    (the installed program, when `python` is None)."""
    if python is None and installed_program():
        return {"command": sys.executable, "args": ["mcp"]}
    return {"command": str(python or sys.executable), "args": ["-m", "aeroflowsim", "mcp"]}


def claude_desktop_json(python=None) -> str:
    return json.dumps({"mcpServers": {SERVER_NAME: server_entry(python)}}, indent=2)


def generic_json(python=None) -> str:
    return json.dumps({"mcpServers": {SERVER_NAME: {"type": "stdio", **server_entry(python)}}}, indent=2)


def vscode_json(python=None) -> str:
    """VS Code (GitHub Copilot agent mode): mcp.json, top-level key "servers" (code.visualstudio.com, MCP configuration
    reference). Command Palette: "MCP: Open User Configuration"."""
    return json.dumps({"servers": {SERVER_NAME: {"type": "stdio", **server_entry(python)}}}, indent=2)


def cursor_json(python=None) -> str:
    """Cursor: ~/.cursor/mcp.json (all projects) or .cursor/mcp.json (one project), key "mcpServers"."""
    return json.dumps({"mcpServers": {SERVER_NAME: server_entry(python)}}, indent=2)


def windsurf_json(python=None) -> str:
    """Windsurf: ~/.codeium/windsurf/mcp_config.json (Windows: %USERPROFILE%\\.codeium\\windsurf\\mcp_config.json),
    key "mcpServers"."""
    return json.dumps({"mcpServers": {SERVER_NAME: server_entry(python)}}, indent=2)


# Where each app keeps the file, and how to open it (shown on the page next to the text to copy)
APP_NOTES = {
    "VS Code": "VS Code (GitHub Copilot, agent mode): Command Palette > \"MCP: Open User Configuration\", paste this "
               "(merge into \"servers\" if the file has other servers), save; then start AeroFlowSim from the MCP "
               "server list or the Copilot chat tools.",
    "Cursor": "Cursor: Settings > MCP (or the file ~/.cursor/mcp.json for all projects), paste this (merge into "
              "\"mcpServers\" if the file has other servers), save, and enable AeroFlowSim.",
    "Windsurf": "Windsurf: Settings > Cascade > MCP servers > edit the raw config (the file "
                "~/.codeium/windsurf/mcp_config.json), paste this (merge into \"mcpServers\"), save and refresh.",
}


def claude_code_command(python=None) -> str:
    entry = server_entry(python)
    command = f'"{entry["command"]}"' if " " in entry["command"] else entry["command"]
    return f"claude mcp add --transport stdio --scope user {SERVER_NAME} -- {command} " + " ".join(entry["args"])


def claude_code_plugin_commands() -> list[str]:
    return ["/plugin marketplace add Dhanwin5/AeroFlowSim", "/plugin install aeroflowsim@aeroflowsim"]


def desktop_config_location() -> str:
    if sys.platform == "win32":
        return r"%APPDATA%\Claude\claude_desktop_config.json"
    if sys.platform == "darwin":
        return "~/Library/Application Support/Claude/claude_desktop_config.json"
    return "~/.config/Claude/claude_desktop_config.json"
