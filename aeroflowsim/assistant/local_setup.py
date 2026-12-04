# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Setting up the local AI (Tools > Set up local AI): is the local AI server running, which models does it have,
get a model, get the server's installer. Every function runs only after the user's click on that page.

Network (all through net.py, the only network code; CLAUDE.md rule 12):
* the local server on THIS computer (localhost): its list of models (GET /api/tags) and getting a model
  (POST /api/pull - the SERVER downloads the model from its own official library, AeroFlowSim only asks it to);
* the server's official installer, downloaded over HTTPS from its official address when the user clicks Download
  (the one internet connection AeroFlowSim itself makes, decided by the user on 3 Dec 2026).
Nothing else; nothing is sent about the user or their projects.
"""

import sys
from pathlib import Path

from aeroflowsim.assistant import net
from aeroflowsim.assistant.config import is_local_host
from aeroflowsim.assistant.proposal import AssistantError

DEFAULT_HOST, DEFAULT_PORT = "localhost", 11434

# The local AI server's official installers (the vendor's own download addresses; they redirect to its official
# release files over HTTPS). Linux has no installer file: the user guide gives the vendor's one-line install command.
INSTALLERS = {"win32": ("https://ollama.com/download/OllamaSetup.exe", "local-ai-server-setup.exe", 1.2),
              "darwin": ("https://ollama.com/download/Ollama.dmg", "local-ai-server.dmg", 0.2)}   # (url, file, GB)


def _base(host, port) -> str:
    if not is_local_host(host):
        raise AssistantError("The local AI server must be on this computer (localhost).")
    host = f"[{host.strip('[]')}]" if ":" in host.strip("[]") else host
    return f"http://{host}:{int(port)}"


def server_models(host=DEFAULT_HOST, port=DEFAULT_PORT) -> list:
    """Names of the models the local server has (raises AssistantError when no server answers)."""
    answer = net.get_json(_base(host, port) + "/api/tags", use_proxy=False, timeout=3.0)
    models = answer.get("models") if isinstance(answer, dict) else None
    if not isinstance(models, list):
        raise AssistantError("The program on that port is not the local AI server.")
    return [str(m.get("name", "")) for m in models if isinstance(m, dict) and m.get("name")]


def has_model(models, model) -> bool:
    """True if `model` ("name:tag") is among the server's models ("name" alone means "name:latest")."""
    want = model if ":" in model else f"{model}:latest"
    return any((m if ":" in m else f"{m}:latest") == want for m in models)


def pull_model(model, on_progress=lambda fraction, text: None, cancelled=lambda: False, host=DEFAULT_HOST,
               port=DEFAULT_PORT) -> bool:
    """Ask the local server to get `model` (it downloads it from its official library). Progress: fraction 0-1 (None
    while unknown) and the server's status text. Returns False when cancelled. Raises AssistantError."""
    def line(item):
        total, done = item.get("total"), item.get("completed")
        fraction = (done / total) if isinstance(total, (int, float)) and total and isinstance(done, (int, float)) \
            else None
        status = str(item.get("status", ""))
        if total:
            status = f"{status} ({(done or 0) / 1e9:.2f} of {total / 1e9:.2f} GB)"
        on_progress(fraction, status)
    finished = net.post_lines(_base(host, port) + "/api/pull", {"model": model, "stream": True}, line, cancelled,
                              use_proxy=False, timeout=600)
    if finished and not has_model(server_models(host, port), model):
        raise AssistantError("The server finished, but the model is not in its list.")
    return finished


def installer(platform=None):
    """(url, file name, size in GB) of the server's installer for this system, or None (Linux: see the user guide)."""
    return INSTALLERS.get(platform or sys.platform)


def download_installer(folder, on_progress=lambda done, total: None, cancelled=lambda: False, platform=None):
    """Download the installer into `folder`; returns its path, or None when cancelled. Raises AssistantError."""
    found = installer(platform)
    if found is None:
        raise AssistantError("There is no installer file for this system; see the user guide (Set up local AI).")
    url, name, _size = found
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    return path if net.download(url, path, on_progress, cancelled) else None
