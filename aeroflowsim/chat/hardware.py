# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""What this computer can run: memory, processor cores and a graphics card's memory, and the brain to suggest.

Read without any network and without new packages:
* memory: Windows GlobalMemoryStatusEx (ctypes), elsewhere os.sysconf (Linux) or `sysctl hw.memsize` (macOS);
* graphics card: `nvidia-smi` if it is installed (the local AI server uses such a card); otherwise "no separate
  card" (other cards may still work with the server, but are not counted here).

The suggestion (measured 2-4 Dec 2026 on 16 GB laptops, theory manual section 15c):
* a card with at least 4 GB -> Large (more reliable; 9-28 s a message on a card), or Standard for speed;
* no such card but at least 16 GB of memory -> Standard (14-73 s a message on the processor);
* less than 16 GB -> guided mode (no AI): a model would fight the solver for memory.
"""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass

GB = 1024 ** 3
CARD_GB_FOR_LARGE = 4.0         # [GB] graphics-card memory from which the Large brain is suggested
RAM_GB_FOR_STANDARD = 16.0      # [GB] memory from which the Standard brain is suggested without a card
RAM_SLACK = 0.92                # a "16 GB" laptop reports about 15.6 GB: count it as 16

# Brains the setup offers (labels are what users see; the technical model id also under Advanced). The model names
# (Qwen3) and the server's name (Ollama) are shown: the user's decision of 7 Dec 2026, so users can look them up.
BRAINS = {
    "standard": {"label": "Standard: Qwen3 4B (fast, 2.5 GB download)", "model": "qwen3:4b", "download_gb": 2.5,
                 "memory_gb": 3.5},
    "large": {"label": "Large: Qwen3 8B (more reliable, 5 GB download)", "model": "qwen3:8b", "download_gb": 5.2,
              "memory_gb": 6.0},
}
GUIDED_LABEL = "Guided (no AI)"


@dataclass
class Hardware:
    ram_gb: float | None             # total memory [GB] (None: could not be read)
    cores: int | None                # logical processor cores
    card_gb: float | None = None     # memory of the largest NVIDIA card [GB] (None: no such card found)

    def lines(self) -> list:
        """What the setup page shows about this computer, in plain words."""
        ram = f"{self.ram_gb:.0f} GB" if self.ram_gb else "unknown"
        card = (f"graphics card with {self.card_gb:.0f} GB of its own memory" if self.card_gb
                else "no separate graphics card found")
        cores = f"{self.cores} processor cores" if self.cores else "processor cores unknown"
        return [f"Memory: {ram}", cores[0].upper() + cores[1:], card[0].upper() + card[1:]]


@dataclass
class Suggestion:
    brain: str | None                # "standard", "large" or None (guided mode)
    reason: str
    also: str | None = None          # a second sensible choice


def total_ram_gb() -> float | None:
    """Total physical memory [GB], or None."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.ullTotalPhys / GB
            return None
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
            return int(out.stdout.strip()) / GB
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / GB
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None


def card_memory_gb(run=subprocess.run) -> float | None:
    """Memory of the largest NVIDIA graphics card [GB] from nvidia-smi, or None (no card or no nvidia-smi)."""
    if shutil.which("nvidia-smi") is None and run is subprocess.run:
        return None
    try:
        out = run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True,
                  text=True, timeout=10,
                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))   # no console window flashes up
    except (OSError, subprocess.SubprocessError):
        return None
    sizes = []
    for line in (out.stdout or "").splitlines():
        try:
            sizes.append(float(line.strip()) / 1024.0)        # MiB -> GB
        except ValueError:
            continue
    return max(sizes) if sizes else None


def detect() -> Hardware:
    return Hardware(total_ram_gb(), os.cpu_count(), card_memory_gb())


def suggest(hw: Hardware) -> Suggestion:
    """The brain to suggest for this computer (see the module text)."""
    ram = hw.ram_gb or 0.0
    if hw.card_gb and hw.card_gb >= CARD_GB_FOR_LARGE:
        return Suggestion("large", f"Your graphics card has {hw.card_gb:.0f} GB: the Large brain runs on it and reads "
                          "a message in about 10-30 s.", also="standard")
    if ram >= RAM_GB_FOR_STANDARD * RAM_SLACK:
        return Suggestion("standard", f"No graphics card for AI, but {ram:.0f} GB of memory: the Standard brain runs on "
                          "the processor (about 15-75 s a message).")
    return Suggestion(None, f"With {ram:.0f} GB of memory a local AI would compete with the solver for memory. Guided "
                      "mode (no AI) does the same work with buttons.", also="standard")
