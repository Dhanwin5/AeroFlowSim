# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The conversation of a project, saved inside it: <project>/chat.jsonl.

One JSON object per line. The first line says what the file is and its format version:

    {"type": "meta", "format": 1, "app": "AeroFlowSim chat"}

then one line per message, in order:

    {"type": "message", "role": "user" | "app", "kind": "text" | "plan" | "result" | ..., "data": {...},
     "time": "2026-12-04T18:00:53"}

Pictures are NOT stored: a picture card stores what it shows (kind, field, which run) and is drawn again from the
project's results when the chat is opened, so a zipped project carries its conversation and stays small. Lines are
only ever appended (a crash never loses earlier messages); a line that cannot be read is skipped and reported.

Feedback ("Was this answer useful?") goes to <project>/feedback.jsonl, a local file only: it is never sent anywhere
(CLAUDE.md rule 12). Testers copy it as text and send it themselves.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

CHAT_FILE = "chat.jsonl"
FEEDBACK_FILE = "feedback.jsonl"
FORMAT = 1
MAX_LINE = 200_000              # characters: a longer line is not a message of ours


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Message:
    """One entry of the conversation."""

    role: str                   # "user" (typed or clicked by the user) or "app" (written by AeroFlowSim)
    kind: str                   # "text", "question", "plan", "result", "picture", "trust", "compare", ...
    data: dict = field(default_factory=dict)    # what the card shows (JSON-able; numbers are SI)
    time: str = field(default_factory=now)

    def to_line(self) -> str:
        return json.dumps({"type": "message", "role": self.role, "kind": self.kind, "data": self.data,
                           "time": self.time}, ensure_ascii=False, default=str)


class ChatLog:
    """The chat.jsonl of one project folder."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / CHAT_FILE
        self.problems = []      # lines that could not be read (shown once in the chat)

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> list[Message]:
        """Every readable message. A file from a NEWER format is refused (ValueError): never misread."""
        self.problems = []
        if not self.path.is_file():
            return []
        messages = []
        for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                if len(line) > MAX_LINE:
                    raise ValueError("line too long")
                item = json.loads(line)
                if item.get("type") == "meta":
                    if int(item.get("format", 0)) > FORMAT:
                        raise ValueError(f"chat.jsonl was written by a newer AeroFlowSim (format {item['format']}); "
                                         "update AeroFlowSim to read this conversation.")
                    continue
                if item.get("type") != "message" or not isinstance(item.get("data", {}), dict):
                    raise ValueError("not a message")
                messages.append(Message(str(item["role"]), str(item["kind"]), item.get("data") or {},
                                        str(item.get("time", ""))))
            except ValueError as error:
                if "newer AeroFlowSim" in str(error):
                    raise
                self.problems.append(f"line {number}: {error}")
            except (KeyError, TypeError) as error:
                self.problems.append(f"line {number}: {error}")
        return messages

    def append(self, message: Message):
        """Add one message at the end (the file and its meta line are made on the first message)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        new = not self.path.is_file()
        with open(self.path, "a", encoding="utf-8") as f:
            if new:
                f.write(json.dumps({"type": "meta", "format": FORMAT, "app": "AeroFlowSim chat"}) + "\n")
            f.write(message.to_line() + "\n")


def save_feedback(folder, useful, comment="", about="") -> Path:
    """Append one piece of feedback to <project>/feedback.jsonl (local only, never sent). Returns the file."""
    path = Path(folder) / FEEDBACK_FILE
    line = {"time": now(), "useful": useful, "comment": " ".join(str(comment).split())[:4000],
            "about": " ".join(str(about).split())[:300]}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return path


def feedback_text(folder) -> str:
    """All feedback of a project as plain text, to copy into an e-mail (the tester sends it, never the program)."""
    path = Path(folder) / FEEDBACK_FILE
    if not path.is_file():
        return ""
    out = [f"AeroFlowSim chat feedback - project {Path(folder).name}"]
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        verdict = {True: "useful", False: "not useful"}.get(item.get("useful"), "comment")
        about = f" (about: {item['about']})" if item.get("about") else ""
        out.append(f"- {item.get('time', '')} {verdict}{about}: {item.get('comment', '')}".rstrip(": "))
    return "\n".join(out)
