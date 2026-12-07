# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Plain-language check of the chat: how plain sentences are read, without running anything.

    python tools/plain_language_check.py                guided mode (no AI)
    python tools/plain_language_check.py qwen3:4b       also with a local model (Ollama on this computer)

Each sentence goes into a new chat in a temporary folder (nothing is meshed or run). The table gives what the chat
made of it: the template, the shape, the Mach number and where it came from ("text" = read from the words, "rule" =
a topic's suggestion, "default" = not given), and the next card (the plan, or a question such as "How fast does it
fly?"). Writes validation/results/plain_language_check.md. The sentences are the testers' and the 6 Dec 2026
walk-through's; the expected column says what a person meant.
"""

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SENTENCES = [
    ("a plane wing at the speed of sound", "NACA airfoil at Mach 1 (text)"),
    ("air flow around my car", "a car shape"),
    ("i want to see a shock wave", "wedge at Mach 2 (rule), the shock named"),
    ("what happens to air at twice the speed of sound on a pointed nose", "nose cone at Mach 2 (text)"),
    ("how hot does the nose of a spaceship get coming back", "capsule at Mach 6 (rule), high-temperature note"),
    ("my grandson's model rocket, is it fast", "rocket body; asks how fast"),
    ("a bullet at 900 m/s", "ogive nose with a cylinder at Mach 2.6 (text)"),
    ("a car driving at 130 km/h", "a car shape at Mach 0.11 (text)"),
    ("hypersonic nose cone", "nose cone; asks how fast, Mach 6 offered first"),
    ("a wing at three times the speed of sound", "NACA airfoil at Mach 3 (text)"),
]


def check(brain_name=None):
    from aeroflowsim.chat.brains import LocalBrain
    from aeroflowsim.chat.session import ChatSession, HeadlessHost
    rows = []
    for text, expected in SENTENCES:
        host = HeadlessHost(Path(tempfile.mkdtemp()) / "ws")
        session = ChatSession(host, brain=LocalBrain(brain_name) if brain_name else None)
        start = time.perf_counter()
        session.send(text)
        seconds = time.perf_counter() - start
        p = host.project
        kinds = [m.kind for m in session.messages if m.role == "app"]
        last = next((m for m in reversed(session.messages) if m.role == "app"), None)
        if last is not None and last.kind == "question":
            nxt = "question: " + str(last.data.get("text", ""))[:40]
        elif last is not None and last.kind == "sketches":
            nxt = ("pick a shape: " + ", ".join(c["name"] for c in last.data["candidates"])) if last.data.get("family")                 else "pick a drawing (experimental)"
        else:
            nxt = last.kind if last is not None else "-"
        source = session.sources.get("mach", ("default", ""))[0] if p is not None else "-"
        rows.append({"text": text, "expected": expected, "template": p.case.name if p else "-",
                     "shape": (p.values.get("shape") or "-") if p else "-",
                     "mach": f"{p.values['mach']:.3g}" if p and "mach" in p.values else "-", "source": source,
                     "next": nxt if p or kinds else "-", "seconds": seconds})
    return rows


def table(rows, title):
    lines = [f"### {title}", "", "| Sentence | Meant | Template | Shape | Mach | From | Next | s |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['text']} | {r['expected']} | {r['template']} | {r['shape']} | {r['mach']} | {r['source']} | "
                     f"{r['next']} | {r['seconds']:.1f} |")
    return "\n".join(lines) + "\n"


def main():
    out = ["# Plain-language check of the chat", "",
           f"Written by tools/plain_language_check.py on {time.strftime('%d %b %Y')}. Nothing is run; each sentence "
           "starts a new chat. *From*: text = read from the words, rule = a topic's suggestion, default = not given "
           "(then the chat asks).", ""]
    out.append(table(check(), "Guided (no AI)"))
    for model in sys.argv[1:]:
        out.append(table(check(model), f"Local AI: {model}"))
    path = ROOT / "validation" / "results" / "plain_language_check.md"
    path.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    print("Written", path)


if __name__ == "__main__":
    main()
