# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The chat window's logic without Qt (gui/chat_window.py only draws what this module decides).

* `card_view(message, ...)` turns a chat Message (aeroflowsim/chat/store.py) into a CardView: a title, text lines,
  a table, coloured rows, buttons, option rows, a small form, a picture request. One function per card kind, so a
  new card kind is one new function here and nothing in the drawing code.
* The sidebar: every chat is a project with a chat.jsonl. `chat_rows()` lists them newest first, with a status icon
  (the last run's verdict), the first message as a preview and a search over names and messages. Rename and
  duplicate work on the project folder; delete goes to the recycle bin (Qt's QFile.moveToTrash, in the window,
  after a confirmation whose text is made here).
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from aeroflowsim.chat.store import CHAT_FILE

# status of a chat in the sidebar: (icon, level) - the level gives the colour (theme tokens ok / warning / error)
STATUS_ICONS = {"converged": ("●", "ok"), "stopped": ("◐", "warning"), "max_iterations": ("◐", "warning"),
                "diverged": ("✖", "error"), "failed": ("✖", "error"), "running": ("▶", "busy"),
                "none": ("○", "muted")}
STATUS_TIPS = {"converged": "Last run converged", "stopped": "Last run stopped before converging",
               "max_iterations": "Last run reached its maximum iterations", "diverged": "Last run diverged",
               "failed": "Last run failed", "running": "Running now", "none": "Not run yet"}
LEVELS = ("info", "ok", "warning", "error")


@dataclass
class CardView:
    """What one card shows. `buttons` are dicts {label, action, args}; the first may be drawn as the main button."""

    role: str                                   # "user" or "app"
    kind: str
    title: str = ""
    level: str = "info"                         # info / ok / warning / error: the card's colour
    lines: list = field(default_factory=list)   # paragraphs of text
    table: dict | None = None                   # {"headers": [...], "rows": [[...]], "levels": [...], "bold": [...]}
    rows: list = field(default_factory=list)    # trust rows: {"level", "title", "text", "button"}
    choices: list = field(default_factory=list)  # {"label", "current", "buttons"} option rows of a question
    form: list = field(default_factory=list)    # {"key", "label", "value", "unit"} number fields of a question
    buttons: list = field(default_factory=list)
    main_button: bool = False                   # the first button is the main one (Run, Use these values)
    picture: dict | None = None                 # {"kind", "field", "snapshot"}: drawn by answers.picture()
    progress: dict | None = None                # {"fraction", "text"} of the live progress card
    paths: list = field(default_factory=list)   # files written (exports, report)
    folded: bool = False                        # the rows are folded under a "Show the N checks" button
    details: list = field(default_factory=list)  # paragraphs folded under "Details" (shown on a click)
    feedback: bool = False                      # show the small "useful? / not useful" buttons
    about: str = ""                             # what the feedback is about


def _plain(text) -> str:
    return " ".join(str(text).split())


def card_view(message, project=None, prefs=None) -> CardView:
    """The view of one message. project: the chat's project (for "out of date" labels), prefs: display units."""
    data = message.data or {}
    if message.role == "user":
        if message.kind == "click":
            return CardView("user", "click", lines=[f"▸ {data.get('text', '')}"])
        return CardView("user", "text", lines=[str(data.get("text", ""))])
    maker = _MAKERS.get(message.kind, _text)
    return maker(data, project, prefs)


def _text(data, _project, _prefs):
    level = data.get("level", "info")
    return CardView("app", "text", level=level if level in LEVELS else "info", lines=[str(data.get("text", ""))],
                    buttons=list(data.get("actions", [])))


def _question(data, _project, _prefs):
    view = CardView("app", "question", lines=[str(data.get("text", ""))])
    for chip in data.get("chips", []):
        view.buttons.append(chip)
        if chip.get("args", {}).get("note"):
            view.lines.append(f"{chip['label']}: {chip['args']['note']}")
    view.choices = [{"label": c["label"], "current": c.get("current", ""), "buttons": c.get("options", [])}
                    for c in data.get("choices", [])]
    view.form = list(data.get("form", []))
    view.main_button = any(b.get("args", {}).get("form") for b in view.buttons[:1])
    return view


def _plan(data, _project, _prefs):
    view = CardView("app", "plan", title=f"Run plan: {data.get('title', '')}")
    if data.get("summary"):
        view.lines.append("Will run: " + data["summary"] + ".")
    if data.get("series_text"):
        view.lines.append(data["series_text"])
    if data.get("note"):
        view.lines.append(data["note"])
    rows = [[r["label"], f"{r['value']} {r['unit']}".strip(), r["source_text"]] for r in data.get("rows", [])]
    view.table = {"headers": ["Input", "Value", "From"], "rows": rows,
                  "levels": ["info" if r["source"] != "default" else "muted" for r in data.get("rows", [])]}
    # the details, folded: the visible card is what will run, the key inputs with their source, the time and Run
    estimate = (data.get("estimate") or {}).get("text")
    if estimate:
        view.details.append(f"Size and time: {estimate}.")
    if data.get("upper_bound"):
        view.details.append(data["upper_bound"])
    others = data.get("others", {})
    if others.get("count"):
        changed = others.get("changed") or []
        text = f"{others['count']} other settings (numerics, mesh details, boundaries) at the template's defaults"
        if changed:
            text = (f"{others['count']} other settings; changed from the defaults: " + ", ".join(changed[:6])
                    + (", ..." if len(changed) > 6 else ""))
        view.details.append(text + " (Edit or Open in workbench).")
    if data.get("unused"):                              # the local AI's refused proposals: folded, never a warning
        view.details.append(f"AI suggestions not used ({len(data['unused'])}): " + " ".join(data["unused"]))
    for rule in data.get("numerics_rules", []):
        view.details.append(rule)
    if data.get("cost_warning"):
        view.rows.append({"level": "warning", "title": "Cost", "text": data["cost_warning"], "button": None})
        view.level = "warning"
    for label, problem in (data.get("problems") or {}).items():
        view.rows.append({"level": "error", "title": label, "text": problem, "button": None})
        view.level = "error"
    for s in data.get("suggestions", []):
        text = f"{s['text']} ({s['reason']})" + (f" With it: {s['also']}" if s.get("also") else "")
        view.rows.append({"level": "info", "title": f"Suggestion: {s['title']}", "text": text,
                          "button": {"label": s.get("button") or "Apply", "action": "suggestion",
                                     "args": {"inputs": s["inputs"], "reason": s["reason"]}}})
    view.buttons = list(data.get("actions", []))
    view.main_button = bool(view.buttons) and view.buttons[0]["action"] == "run"
    return view


def _progress(data, _project, _prefs):
    parts = [data.get("stage") or "Working"]
    if data.get("iteration"):
        parts.append(f"iteration {data['iteration']:,}")
    if data.get("residual") is not None:
        parts.append(f"residual {data['residual']:.2e}")
    if data.get("elapsed"):
        parts.append(f"{data['elapsed']:.0f} s")
    return CardView("app", "progress", title="Running", lines=["Stop keeps the flow of that moment (a 2D run can be "
                                                              "continued); Cancel ends it at once and keeps nothing."],
                    progress={"fraction": data.get("fraction") or 0.0, "text": " - ".join(parts)},
                    buttons=list(data.get("actions", [])))


VERDICT_LEVEL = {"converged": "ok", "diverged": "error"}
MARKS = {"ok": "✓ reliable", "info": "✓ reliable", "warning": "⚠ with care", "error": "✖ not usable"}


def _result(data, project, prefs):
    from aeroflowsim.chat.answers import freshness, number_rows
    record = data.get("record") or {}
    status = record.get("status", "")
    title = f"Run {record.get('run')}: {record.get('verdict', status)}" if record.get("run") else \
        f"Result: {record.get('verdict', status)}"
    if data.get("check") or record.get("check"):        # the automatic mesh check's run: one folded line
        cells = f", {record['cells']:,} cells" if record.get("cells") else ""
        return CardView("app", "result", title=f"Mesh check: the same case on a coarser mesh (run {record.get('run')}"
                                                  f"{cells}, {record.get('verdict', status)})", level="info", folded=True)
    view = CardView("app", "result", title=title, level=VERDICT_LEVEL.get(status, "warning"))
    settled = record.get("settling") if status != "diverged" and not data.get("check") else None
    if settled and settled.get("level"):            # judged as engineers judge it: has the answer settled?
        view.level = settled["level"]
        if status in ("stopped", "max_iterations") and settled["level"] == "ok":
            from aeroflowsim.chat.trust import _short_name
            title = f"Run {record.get('run')}: {_short_name(settled)} settled ({record.get('verdict', status)})"
            view.title = title
    if project is not None:
        state = freshness(project, record)
        if state == "out_of_date":
            view.lines.append("OUT OF DATE: inputs changed after this run. Run again for current numbers.")
            view.level = "warning"
        elif state == "earlier":
            kept = f" (kept as \"{record['snapshot']}\")" if record.get("snapshot") else ""
            view.lines.append(f"An earlier run{kept}; the project now has a newer result.")
    if record.get("repair"):
        r = record["repair"]
        view.lines.append(f"The first try diverged at iteration {r['iteration']:,}; re-ran with {r['title'].lower()} "
                          f"({r['text']}) - {r['reason']}")
    facts = []
    if record.get("settling") and status != "diverged":  # the answer first: has the asked number settled?
        from aeroflowsim.chat.trust import settling_text
        view.lines.append(settling_text(record["settling"], prefs) + ".")
    if record.get("continued_from"):                    # "Continue the run": where this run carried on from
        c = record["continued_from"]
        of = f" of run {c['run']}" if c.get("run") else ""
        view.lines.append(f"Continued from iteration {c['from']:,}{of} (the same mesh; not started again).")
    if record.get("iterations"):
        facts.append(f"{record['iterations']:,} iterations" + (" in all" if record.get("continued_from") else ""))
    if record.get("residual_orders") is not None:     # the residual: the second line, after the answer
        facts.append(f"residual down {record['residual_orders']:.1f} orders")
    if record.get("run_s"):
        facts.append(f"{record['run_s']:.3g} s")
    if record.get("cells"):
        facts.append(f"{record['cells']:,} cells")
    if facts:
        view.lines.append(", ".join(facts) + ".")
    rows = number_rows(record, data.get("asked", []), prefs)
    marks = data.get("marks") or {}
    if rows:
        view.table = {"headers": ["Result", "Value", "Unit"] + (["Trust"] if marks else []),
                      "rows": [[r["label"], r["value"], r["unit"]] + ([MARKS.get(marks.get(r["key"]), "")
                                                                       if not r["setup"] else ""] if marks else [])
                               for r in rows],
                      "bold": [r["asked"] for r in rows], "levels": ["muted" if r["setup"] else "info" for r in rows]}
    elif status == "diverged":
        view.lines.append("No numbers: a diverged run has no results. See \"Can you trust it?\" for what to try.")
    view.buttons = list(data.get("actions", []))
    view.main_button = bool(view.buttons) and view.buttons[0]["action"] == "run"
    return view


def _trust(data, _project, _prefs):
    """The trust card: ONE answer (the headline, coloured), the fixes as buttons, the checks folded underneath."""
    level = data.get("level", "warning")
    view = CardView("app", "trust", title=data.get("headline", ""), level="tip" if level == "info" else level)
    seen = set()
    for row in data.get("rows", []):
        button = row.get("action")
        if button is not None:
            button = {"label": button["label"], "action": button["action"], "args": button.get("args", {})}
            if row["level"] in ("error", "warning", "info") and button["label"] not in seen and len(seen) < 3:
                seen.add(button["label"])
                view.buttons.append(button)          # the fixes, visible without unfolding
        view.rows.append({"level": "tip" if row["level"] == "info" else row["level"], "title": row["title"],
                          "text": row.get("short", row["text"]), "detail": row.get("text", ""), "button": button})
    view.folded = True
    view.feedback, view.about = True, f"trust panel of run {data.get('run')}"
    return view


def _picture(data, _project, _prefs):
    from aeroflowsim.chat.answers import FIELD_TITLES
    from aeroflowsim.chat.catalogue import KIND_TITLES
    run = f" (run {data['run']})" if data.get("run") else ""
    name = FIELD_TITLES.get(data.get("field")) if data.get("kind") in ("contour", "axis") else None
    if name and data.get("kind") == "axis":
        name = f"{name} along the axis"
    if data.get("kind") == "xy":
        return CardView("app", "picture", title=data.get("title", "Plot"),
                        picture={"kind": "xy", "field": None, "snapshot": None, "zoom": None,
                                 "scene": {k: data[k] for k in ("points", "xlabel", "ylabel", "title") if k in data}},
                        buttons=list(data.get("actions", [])))
    view = CardView("app", "picture", title=(name or KIND_TITLES.get(data.get("kind"), "Picture")) + run,
                    picture={"kind": data.get("kind"), "field": data.get("field"), "snapshot": data.get("snapshot"),
                             "scene": data.get("scene"), "zoom": data.get("zoom")},
                    buttons=list(data.get("actions", [])))
    if data.get("text") and data.get("text") != name:
        view.lines.append(str(data["text"]).capitalize() + ".")
    if data.get("scene"):
        view.lines.append("Change it in words (\"20 levels\", \"streamlines\", \"zoom on the nose\", \"temperature\", "
                          "\"export png\") or with the mouse in the Results panel.")
    return view


def _compare(data, _project, _prefs):
    a, b = data.get("a"), data.get("b")
    view = CardView("app", "compare", title=f"Run {a} and run {b}")
    rows, levels = [], []
    for r in data.get("inputs", []):
        rows.append([r["label"], f"{r['a']} {r['unit']}".strip(), f"{r['b']} {r['unit']}".strip(), "input"])
        levels.append("muted")
    for r in data.get("numbers", []):
        rows.append([r["label"], f"{r['a']} {r['unit']}".strip(), f"{r['b']} {r['unit']}".strip(), r["change"]])
        levels.append("info")
    view.table = {"headers": ["", f"Run {a}", f"Run {b}", "Change"], "rows": rows, "levels": levels}
    verdicts = data.get("verdicts") or []
    if verdicts and any(v and "converged" not in str(v).lower() for v in verdicts):
        view.lines.append("Careful: not both runs converged (" + " / ".join(map(str, verdicts)) + ").")
        view.level = "warning"
    return view


def _series(data, _project, _prefs):
    """A series' answer: one column per run, one row per key number."""
    columns = list(data.get("columns", []))
    view = CardView("app", "series", title=f"{len(columns)} runs: " + ", ".join(columns))
    rows, bold = [], []
    for r in data.get("rows", []):
        rows.append([r["label"] + (f" [{r['unit']}]" if r.get("unit") else "")] + list(r["values"]))
        bold.append(bool(r.get("asked")))
    view.table = {"headers": [""] + columns, "rows": rows, "bold": bold, "levels": ["info"] * len(rows)}
    view.buttons = list(data.get("actions", []))
    verdicts = data.get("verdicts") or []
    if verdicts and any(v and "converged" not in str(v).lower() for v in verdicts):
        view.lines.append("Careful: not every run converged (" + " / ".join(map(str, verdicts)) + ").")
        view.level = "warning"
    if not data.get("complete", True):
        view.lines.append("Not every run of the series has run yet.")
        view.level = "warning"
    return view


def _validation(data, _project, _prefs):
    view = CardView("app", "validation", title=f"Validation cases: {data.get('template', '')}")
    cases = data.get("cases", [])
    view.table = {"headers": ["Case", "Result", ""],
                  "rows": [[c["case"], c["status"], "explained shortfall" if c["shortfall"] else ""] for c in cases],
                  "levels": ["ok" if c["status"] == "PASS" else "warning" for c in cases]}
    view.lines.append("From validation/report.md: each case compares AeroFlowSim with published data or theory. An "
                      "explained shortfall is a known difference whose cause is written in the report.")
    from aeroflowsim.discovery import DATA_DIR
    view.buttons = [{"label": "Open the validation report", "action": "open",
                     "args": {"path": str(Path(DATA_DIR) / "validation" / "report.md")}}]
    return view


def _explanation(data, _project, _prefs):
    """An explanation of this result: points from its own numbers and checks, then the documentation to read."""
    from aeroflowsim.discovery import DATA_DIR
    view = CardView("app", "explanation", title=data.get("title", "Explanation"))
    view.lines = [f"• {p}" for p in data.get("points", [])]
    for hit in data.get("docs", []):
        view.lines.append(f"Read: {hit['section']} ({hit['file']})")
        path = Path(DATA_DIR) / hit["file"]
        if not any(b["args"].get("path") == str(path) for b in view.buttons):
            view.buttons.append({"label": f"Open {Path(hit['file']).name}", "action": "open", "args": {"path": str(path)}})
    view.buttons = list(data.get("actions", [])) + view.buttons
    view.feedback, view.about = True, f"explanation ({data.get('kind')})"
    return view


def _sketches(data, _project, _prefs):
    """Drawings from words: the candidates side by side (one picture), each with its main sizes; Use 1 / 2 / 3."""
    cands = data.get("candidates", [])
    # "Experimental" (the user's decision, 6 Dec 2026): measured, only 2-3 of 15 drawings of the 4B model and 5 of 15
    # of the 8B model were usable, so the card says so in its title.
    if data.get("family"):                      # exact shapes of a family (chat/families.py): not experimental
        title = "Your shape" if data.get("single") else f"Pick a shape: {len(cands)} to choose from"
    else:
        title = f"Experimental: {len(cands)} drawings to choose from"
    view = CardView("app", "sketches", title=title, lines=[data.get("text", "")])
    for k, c in enumerate(cands if not data.get("single") else []):
        view.lines.append(f"{k + 1}. {c['name']}: {c['length']:.3g} m long, {c['height']:.3g} m high"
                          + (f" (repaired: {'; '.join(c['repaired'])})" if c.get("repaired") else ""))
    if data.get("rejected"):
        view.lines.append("Not shown: " + " ".join(data["rejected"]))
    view.picture = {"kind": "sketches", "field": None, "snapshot": None, "zoom": None,
                    "scene": {"candidates": [{k: c[k] for k in ("name", "length", "height", "outline")} for c in cands]}}
    view.buttons = list(data.get("actions", []))
    view.main_button = False
    view.feedback, view.about = True, ("shape families" if data.get("family") else "drawing from words")
    return view


def _file(data, _project, _prefs):
    return CardView("app", "file", title=data.get("text", "File written"), lines=list(data.get("paths", [])),
                    paths=list(data.get("paths", [])), buttons=list(data.get("actions", [])))


def _docs(data, _project, _prefs):
    from aeroflowsim.discovery import DATA_DIR
    view = CardView("app", "docs", title="From the documentation")
    for hit in data.get("hits", []):
        view.lines.append(f"{hit['section']} ({hit['file']}): {_plain(hit['snippet'])[:400]}")
        path = Path(DATA_DIR) / hit["file"]
        if not any(b["args"].get("path") == str(path) for b in view.buttons):
            view.buttons.append({"label": f"Open {Path(hit['file']).name}", "action": "open", "args": {"path": str(path)}})
    return view


_MAKERS = {"text": _text, "question": _question, "plan": _plan, "progress": _progress, "result": _result,
           "trust": _trust, "picture": _picture, "compare": _compare, "file": _file, "docs": _docs,
           "series": _series, "validation": _validation, "explanation": _explanation, "sketches": _sketches}


# ---------------------------------------------------------------------------------- the sidebar

@dataclass
class ChatRow:
    folder: Path
    name: str
    preview: str            # the first message
    when: datetime          # last change of the chat
    status: str             # key of STATUS_ICONS
    template: str = ""

    @property
    def icon(self):
        return STATUS_ICONS[self.status]

    @property
    def tip(self):
        return f"{self.name}\n{STATUS_TIPS[self.status]}\n{self.folder}"


def _read_lines(path: Path) -> list:
    out = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def chat_row(folder: Path) -> ChatRow | None:
    """The sidebar row of a project with a chat (None: no chat in it)."""
    path = Path(folder) / CHAT_FILE
    if not path.is_file():
        return None
    lines = _read_lines(path)
    preview, status, template = "", "none", ""
    for item in lines:
        data = item.get("data") or {}
        if not preview and item.get("role") == "user" and item.get("kind") == "text":
            preview = _plain(data.get("text", ""))[:120]
        if item.get("kind") == "result" and data.get("new"):
            record = data.get("record") or {}
            status = record.get("status") if record.get("status") in STATUS_ICONS else "none"
            template = record.get("template", template)
    if not template:
        template = _project_template(Path(folder))
    name = folder.name[:-len(".afsproj")] if folder.name.endswith(".afsproj") else folder.name
    return ChatRow(Path(folder), name, preview, datetime.fromtimestamp(path.stat().st_mtime), status, template)


def _project_template(folder: Path) -> str:
    """The template id written in project.yaml ("" if it cannot be read)."""
    import yaml
    try:
        data = yaml.safe_load((folder / "project.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return ""
    return str(data.get("template", "")) if isinstance(data, dict) else ""


def row_text(row: ChatRow, titles=None, now=None) -> str:
    """Two lines of a sidebar row: the name, then when / which template / the last run."""
    title = (titles or {}).get(row.template, row.template)
    second = " - ".join(x for x in (when_text(row.when, now), title, STATUS_TIPS[row.status].replace("Last run ", ""))
                        if x)
    return row.name + "\n" + second


def chat_rows(folders, query="", running=None) -> list:
    """Sidebar rows of the given project folders that have a chat, newest first. query: a search over the chat's
    name and every message typed in it (case ignored). running: the folder of a chat whose run is going."""
    rows, seen = [], set()
    words = [w for w in query.lower().split() if w]
    for folder in folders:
        folder = Path(folder)
        key = str(folder.resolve()).lower() if folder.exists() else str(folder).lower()
        if key in seen:
            continue
        seen.add(key)
        row = chat_row(folder)
        if row is None:
            continue
        if words:
            haystack = (row.name + " " + " ".join(
                _plain((i.get("data") or {}).get("text", "")) for i in _read_lines(folder / CHAT_FILE)
                if i.get("role") == "user")).lower()
            if not all(w in haystack for w in words):
                continue
        if running is not None and Path(running) == folder:
            row.status = "running"
        rows.append(row)
    return sorted(rows, key=lambda r: r.when, reverse=True)


def candidate_folders(projects_dir, recent=()) -> list:
    """Project folders that may hold a chat: those in the projects folder, then the recently opened ones."""
    out = []
    projects_dir = Path(projects_dir)
    if projects_dir.is_dir():
        out += sorted(p for p in projects_dir.iterdir() if p.is_dir() and p.name.endswith(".afsproj"))
    out += [Path(p) for p in recent if Path(p).is_dir()]
    return out


def when_text(when: datetime, now=None) -> str:
    """"14:05" today, "Yesterday", "Mon", or "3 Dec" further back."""
    now = now or datetime.now()
    days = (now.date() - when.date()).days
    if days <= 0:
        return when.strftime("%H:%M")
    if days == 1:
        return "Yesterday"
    if days < 7:
        return when.strftime("%a")
    return f"{when.day} {when.strftime('%b')}"


def clean_name(text: str) -> str:
    """A valid project name from what the user typed ('' when nothing usable is left)."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(text)).strip(" .")
    return name[:-len(".afsproj")] if name.lower().endswith(".afsproj") else name


def rename_target(folder: Path, new_name: str) -> Path:
    """The new folder of a renamed chat (its project). Raises ValueError for an empty or taken name."""
    name = clean_name(new_name)
    if not name:
        raise ValueError("Please type a name.")
    target = Path(folder).parent / f"{name}.afsproj"
    if target.exists() and target.resolve() != Path(folder).resolve():
        raise ValueError(f"There is already a project called \"{name}\".")
    return target


def duplicate_target(folder: Path) -> Path:
    """A free folder next to it: "<name> copy", "<name> copy 2", ..."""
    folder = Path(folder)
    base = folder.name[:-len(".afsproj")] if folder.name.endswith(".afsproj") else folder.name
    n, target = 2, folder.parent / f"{base} copy.afsproj"
    while target.exists():
        target = folder.parent / f"{base} copy {n}.afsproj"
        n += 1
    return target


def delete_question(row: ChatRow) -> str:
    return (f"Delete the chat \"{row.name}\"?\n\nThis moves the whole project folder (inputs, mesh, results and the "
            f"chat) to the recycle bin:\n{row.folder}\n\nYou can restore it from there.")
