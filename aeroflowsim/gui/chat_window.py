# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The chat page of the main window (Chat mode): type what you want, AeroFlowSim sets up, runs and answers.

    +-----------+-----------------------------------------------+---------------------------+
    | New chat  |  <project name>   Guided (no AI) [Results] [Workbench]  | Results            [Hide] |
    | [search]  |  cards: your messages, questions, the run plan,        | the workbench's own 2D    |
    | o chat 1  |         progress with Stop / Cancel, results, pictures, | Results workspace: views  |
    | * chat 2  |         "Can you trust it?", files, documentation      | (zoom, pan, probe), the   |
    |   ...     |  [ type here ...                         Send ]        | Display / Surfaces / ...  |
    +-----------+-----------------------------------------------+---------------------------+

The Results panel on the right is a second ResultsPage (gui/steps/results.py): the SAME post-processing workspace as
the workbench (scenes, views, panels, plots, export, report), so the chat never needs the workbench. A picture card
or a chat command ("temperature with 20 levels", "zoom on the nose") sets its Scene (chat/post_commands.py).

The conversation itself is aeroflowsim/chat/session.py (no Qt); what each card shows is gui/chat_logic.py (no Qt);
this module only draws. GuiHost connects the session to the main window, so the chat and the workbench share ONE
Project and ONE job runner: a run started here shows in the workflow strip, an input changed in the workbench is
reported here when the chat is shown again.

A local AI (when the user set one up) reads the message in a background thread; the window keeps working and Cancel
lets guided mode read the message instead. The model is loaded into memory (warm-up) when the chat opens.
"""

import html
import threading
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QLayout,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSplitter, QVBoxLayout, QWidget)

from aeroflowsim.chat.session import ChatSession, Host
from aeroflowsim.gui import chat_logic
from aeroflowsim.gui.theme import STATUS_COLOURS, colour

PICTURE_WIDTH = 640         # [px] largest width of a picture in a card
CARD_WIDTH = 760            # [px] largest width of a card


def move_to_trash(path) -> bool:
    """Move a folder to the recycle bin (Qt; tests replace this function)."""
    from PySide6.QtCore import QFile
    result = QFile.moveToTrash(str(path))
    return bool(result[0] if isinstance(result, tuple) else result)


# ---------------------------------------------------------------------------------- a layout that wraps buttons

class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps to a new line when the row is full (for rows of buttons)."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self.items = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):                    # noqa: N802 - Qt name
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):                        # noqa: N802
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):                        # noqa: N802
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):              # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self):                # noqa: N802
        return True

    def heightForWidth(self, width):            # noqa: N802
        return self._place(width, move=False)

    def setGeometry(self, rect):                # noqa: N802
        super().setGeometry(rect)
        self._place(rect.width(), move=True, x0=rect.x(), y0=rect.y())

    def sizeHint(self):                         # noqa: N802
        return self.minimumSize()

    def minimumSize(self):                      # noqa: N802
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, width, move, x0=0, y0=0):
        x, y, line = x0, y0, 0
        gap = self.spacing()
        for item in self.items:
            hint = item.sizeHint()
            if x > x0 and x + hint.width() > x0 + width:
                x, y, line = x0, y + line + gap, 0
            if move:
                item.setGeometry(QRect(x, y, hint.width(), hint.height()))
            x += hint.width() + gap
            line = max(line, hint.height())
        return y + line - y0


# ---------------------------------------------------------------------------------- the host: the main window

class GuiHost(Host):
    """The chat's view of the main window: its Project, its job runner, its undo stack (session.Host)."""

    def __init__(self, window, page):
        self.window, self.page = window, page

    @property
    def project(self):
        return self.window.project

    @property
    def units(self):
        return self.window.units

    def busy(self):
        return self.window.runner.busy

    def create_project(self, template, name):
        from aeroflowsim.project import Project, default_projects_dir, folder_for
        parent = default_projects_dir()
        parent.mkdir(parents=True, exist_ok=True)
        folder, n = folder_for(name, parent), 2
        while folder.exists():
            folder = folder_for(f"{name} {n}", parent)
            n += 1
        project = Project.create(template, folder)
        self.page.creating = True
        try:
            self.window.load_project(project)
        finally:
            self.page.creating = False
        self.page.session_folder = project.folder
        self.window.log(f"Chat: new project {folder.name}")
        return project

    def apply_inputs(self, values, text):
        """Change inputs as one undoable step (Edit > Undo works in the workbench) and save the project at once: the
        chat has no Save button, and its plan card must match the project on disk."""
        self.window.set_inputs(values, text)
        self.window.auto_mesh_timer.stop()       # the chat's Run makes the mesh; no background re-mesh meanwhile
        self.window.save()

    def start_run(self, fresh=False):
        """Run (mesh first when needed) without dialogs: returns a message when it cannot start."""
        w = self.window
        p = w.project
        if p is None or not p.case.has_solver:
            return "This template has no solver (it only makes meshes)."
        if w.runner.busy:
            return "A job is already running."
        problems = p.problems()
        if problems:
            labels = {q.name: q.label for q in p.case.parameters()}
            return "Fix these inputs first: " + "; ".join(f"{labels.get(k, k)}: {m}" for k, m in problems.items())
        w.run_fresh = bool(fresh)
        if w.mesh is None or p.status("mesh") != "ok":
            w.run_after_mesh = True
            w.generate_mesh()
            if not w.runner.busy:
                w.run_after_mesh = w.run_fresh = False
                return "The mesh could not be started; see the Messages panel of the workbench."
            return None
        errors = [c for c in w.setup_checks() if c.level == "error"]
        if errors:
            w.run_fresh = False
            return "Cannot run this setup: " + " ".join(c.text(w.units) for c in errors)
        _restart, done = (None, 0) if fresh else w.continuation()
        if done and done >= p.params().get("max_iter", done + 1):
            w.run_fresh = False
            return (f"The run already has {done:,} iterations, the maximum (counted over the whole run). Raise "
                    "Maximum iterations (Edit), or run again from scratch.")
        w.start_run()
        return None if w.runner.busy else "The run could not be started; see the Messages panel of the workbench."

    def stop(self):
        self.window.cancel_job()                 # a run stops cleanly between iterations; a mesh is cancelled

    def cancel(self):
        self.window.run_after_mesh = self.window.run_fresh = False
        self.window.runner.terminate()

    def show_workbench(self, step=None):
        self.page.show_workbench(step)

    def new_chat(self, text="", path=None):
        self.page.new_chat(text, path)

    def open_path(self, path):
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def read_intent(self, brain, text, state):
        return self.page.read_in_background(brain, text, state)

    def run_brain(self, work):
        return self.page.run_in_background(work)

    def later(self, work):
        """The next run of a series, once the runner has fully finished the last one (after its ended signal)."""
        def go():
            work()
            self.page.after_change()
        QTimer.singleShot(0, go)

    def post(self, command, sol=None):
        return self.page.show_post(command)


class _Bridge(QObject):
    """Carries the brain thread's answer back to the GUI thread."""

    done = Signal()


# ---------------------------------------------------------------------------------- cards

def _esc(text) -> str:
    return html.escape(str(text))


def _level_colour(level) -> str:
    return {"ok": colour("ok"), "warning": colour("warning"), "error": colour("error"),
            "muted": colour("muted"), "busy": STATUS_COLOURS["busy"], "tip": colour("info_fg")}.get(level, colour("text"))


def table_html(table) -> str:
    """A small HTML table (QLabel rich text: selectable and copyable)."""
    head = "".join(f'<th align="left" style="padding:2px 10px 2px 0; color:{colour("muted")}">{_esc(h)}</th>'
                   for h in table.get("headers", []))
    body = []
    levels, bold = table.get("levels") or [], table.get("bold") or []
    for i, row in enumerate(table.get("rows", [])):
        style = f"color:{_level_colour(levels[i])};" if i < len(levels) and levels[i] == "muted" else ""
        weight = "font-weight:600;" if i < len(bold) and bold[i] else ""
        cells = "".join(f'<td style="padding:2px 10px 2px 0; {style}{weight}">{_esc(c)}</td>' for c in row)
        body.append(f"<tr>{cells}</tr>")
    return f'<table cellspacing="0"><tr>{head}</tr>{"".join(body)}</table>'


class Card(QFrame):
    """One message, drawn from its chat_logic.CardView."""

    def __init__(self, page, message, view):
        super().__init__()
        self.page, self.message, self.view = page, message, view
        self.setObjectName("chatcard")
        self.setProperty("role", view.role)
        self.setProperty("level", view.level)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)     # size set by fit(): width first, then height
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)
        self.fields, self.options, self.buttons = {}, [], []
        self.progress_bar = self.progress_text = None
        if view.title:
            title = QLabel(f"<b>{_esc(view.title)}</b>")
            title.setStyleSheet(f"color: {_level_colour(view.level)};" if view.level in ("ok", "warning", "error", "tip")
                                else "")
            title.setWordWrap(True)
            layout.addWidget(title)
        for line in view.lines:
            label = QLabel(line)
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(label)
        if view.table and view.table.get("rows"):
            table = QLabel(table_html(view.table))
            table.setTextFormat(Qt.RichText)
            table.setTextInteractionFlags(Qt.TextSelectableByMouse)
            table.setObjectName("chattable")
            layout.addWidget(table)
        self.fold_button = self.folded_rows = None
        if view.rows and view.folded:              # the checks, folded under one button (the trust card)
            self.folded_rows = QWidget()
            fv = QVBoxLayout(self.folded_rows)
            fv.setContentsMargins(0, 0, 0, 0)
            for row in view.rows:
                fv.addWidget(self._row(row))
            n = len(view.rows)
            self.fold_button = QPushButton(f"▸ Show the {n} checks")
            self.fold_button.setObjectName("foldbutton")
            self.fold_button.setFlat(True)

            def toggle(_=False, n=n):
                shown = not self.folded_rows.isVisible()
                self.folded_rows.setVisible(shown)
                self.fold_button.setText(("▾ Hide the " if shown else "▸ Show the ") + f"{n} checks")
                self.fit(self.page.available_width())
            self.fold_button.clicked.connect(toggle)
            self.folded_rows.setVisible(False)
        else:
            for row in view.rows:
                layout.addWidget(self._row(row))
        for choice in view.choices:
            layout.addWidget(self._choice(choice))
        if view.form:
            form = QFormLayout()
            form.setContentsMargins(0, 0, 0, 0)
            for f in view.form:
                edit = QLineEdit(f["value"])
                edit.setObjectName(f"field_{f['key']}")
                edit.setMaximumWidth(160)
                edit.returnPressed.connect(self._press_main)
                box = QHBoxLayout()
                box.addWidget(edit)
                box.addWidget(QLabel(f["unit"]))
                box.addStretch(1)
                form.addRow(f["label"], box)
                self.fields[f["key"]] = edit
            layout.addLayout(form)
        if view.progress is not None:
            self.progress_bar = QProgressBar()
            self.progress_bar.setRange(0, 1000)
            self.progress_text = QLabel()
            layout.addWidget(self.progress_bar)
            layout.addWidget(self.progress_text)
            self.update_progress(view.progress)
        if view.picture is not None:
            layout.addWidget(self.page.picture_label(view.picture))
        if self.fold_button is not None:
            layout.addWidget(self.fold_button, 0, Qt.AlignLeft)
            layout.addWidget(self.folded_rows)
        self.details_button = self.details_box = None
        if view.details:                           # the plan's details, folded under one button
            self.details_box = QWidget()
            dv = QVBoxLayout(self.details_box)
            dv.setContentsMargins(0, 0, 0, 0)
            for line in view.details:
                label = QLabel(line)
                label.setTextFormat(Qt.PlainText)
                label.setWordWrap(True)
                label.setTextInteractionFlags(Qt.TextSelectableByMouse)
                dv.addWidget(label)
            self.details_button = QPushButton("▸ Details")
            self.details_button.setObjectName("foldbutton")
            self.details_button.setFlat(True)

            def toggle_details(_=False):
                shown = not self.details_box.isVisible()
                self.details_box.setVisible(shown)
                self.details_button.setText(("▾ " if shown else "▸ ") + "Details")
                self.fit(self.page.available_width())
            self.details_button.clicked.connect(toggle_details)
            self.details_box.setVisible(False)
            layout.addWidget(self.details_button, 0, Qt.AlignLeft)
            layout.addWidget(self.details_box)
        if view.buttons or view.feedback:
            flow = FlowLayout()
            for i, button in enumerate(view.buttons):
                b = QPushButton(button["label"])
                b.setObjectName("chatbutton")
                if i == 0 and view.main_button:
                    b.setDefault(True)
                    b.setProperty("main", True)
                b.clicked.connect(lambda _=False, x=button: self.press(x))
                flow.addWidget(b)
                self.buttons.append(b)
            if view.feedback:
                for text, useful in (("Useful", True), ("Not useful", False)):
                    b = QPushButton(text)
                    b.setObjectName("feedback")
                    b.setToolTip("Feedback for the AeroFlowSim team, saved on this computer only")
                    b.clicked.connect(lambda _=False, u=useful: self.page.feedback(u, view.about))
                    flow.addWidget(b)
                    self.buttons.append(b)
            holder = QWidget()
            holder.setLayout(flow)
            layout.addWidget(holder)

    def _row(self, row):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {_level_colour(row['level'])};")
        dot.setAlignment(Qt.AlignTop)
        text = QLabel(f"<b>{_esc(row['title'])}</b> {_esc(row['text'])}")
        text.setWordWrap(True)
        if row.get("detail") and row["detail"] != row["text"]:
            text.setToolTip(row["detail"])
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        h.addWidget(dot, 0, Qt.AlignTop)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(text)
        if row.get("button"):
            b = QPushButton(row["button"]["label"])
            b.setObjectName("chatbutton")
            b.clicked.connect(lambda _=False, x=row["button"]: self.press(x))
            right.addWidget(b, 0, Qt.AlignLeft)
            self.buttons.append(b)
        h.addLayout(right, 1)
        return box

    def _choice(self, choice):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel(choice["label"]))
        flow = FlowLayout()
        group = QButtonGroup(box)
        group.setExclusive(True)
        for option in choice["buttons"]:
            b = QPushButton(option["label"])
            b.setCheckable(True)
            b.setObjectName("chatoption")
            value = next(iter((option.get("args", {}).get("values") or {}).values()), None)
            b.setChecked(str(value) == choice["current"] or option["label"] == choice["current"])
            group.addButton(b)
            flow.addWidget(b)
            self.options.append((b, option))
        holder = QWidget()
        holder.setLayout(flow)
        v.addWidget(holder)
        return box

    def _press_main(self):
        main = next((b for b in self.view.buttons if (b.get("args") or {}).get("form")), None)
        if main is not None:
            self.press(main)

    def press(self, button):
        args = dict(button.get("args") or {})
        if args.get("form"):                    # "Use these values": the chosen options and the typed numbers
            values = dict(args.get("values") or {})
            for b, option in self.options:
                if b.isChecked():
                    values.update(option["args"].get("values") or {})
            args["values"] = values
            args["texts"] = {k: e.text() for k, e in self.fields.items()}
        self.page.press(button["action"], args, button["label"])

    def fit(self, available):
        """Give the card its width (app cards: the column up to CARD_WIDTH; your messages: their text, up to 70 %),
        then the height its wrapped text needs at that width (so nothing is ever cut off)."""
        if self.view.role == "user":
            longest = max((self.fontMetrics().horizontalAdvance(line) for line in self.view.lines), default=60)
            width = max(80, min(longest + 34, int(0.7 * available), 560))
        else:
            width = max(320, min(CARD_WIDTH, available))
        self.setFixedWidth(width)
        height = self.layout().totalHeightForWidth(width) if self.layout().hasHeightForWidth() else -1
        self.setFixedHeight(max(height, self.layout().totalMinimumSize().height()))

    def update_progress(self, progress):
        if self.progress_bar is not None:
            self.progress_bar.setValue(int(1000 * max(0.0, min(1.0, progress.get("fraction") or 0.0))))
            self.progress_text.setText(progress.get("text", ""))


# ---------------------------------------------------------------------------------- the page

class ChatPage(QWidget):
    """The chat: a sidebar of chats and the conversation of the open project (see the module text)."""

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.host = GuiHost(window, self)
        self.creating = False           # a chat is creating its project (window.load_project must not reset it)
        self.thinking = False           # a model is reading a message
        self.session = None
        self.session_folder = None
        self.cards = []                 # (Message, Card) in order
        self.pictures = {}              # picture cache: key -> (png bytes, title) or error text
        self.brain = None
        self.searching = ""
        self.titles = {n: t.title for n, t in ChatSession(self.host).catalogue.items()}   # template id -> title

        # sidebar
        self.new_button = QPushButton("New chat")
        self.new_button.setObjectName("newchat")
        self.new_button.clicked.connect(lambda: self.new_chat())
        self.search = QLineEdit(placeholderText="Search chats")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh_sidebar)
        self.list = QListWidget()
        self.list.setObjectName("chatlist")
        self.list.itemActivated.connect(lambda item: self.open_chat(item.data(Qt.UserRole)))
        self.list.itemClicked.connect(lambda item: self.open_chat(item.data(Qt.UserRole)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.sidebar_menu)
        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(6, 6, 6, 6)
        sv.addWidget(self.new_button)
        sv.addWidget(self.search)
        sv.addWidget(self.list, 1)

        # conversation
        self.title = QLabel()
        self.title.setObjectName("chattitle")
        self.brain_label = QLabel()
        self.brain_label.setObjectName("brainlabel")
        self.results_button = QPushButton("Results")
        self.results_button.setCheckable(True)
        self.results_button.setToolTip("Show or hide the Results panel: the full post-processing of the workbench "
                                       "(contours, streamlines, probes, plots, reports, export) next to the chat")
        self.results_button.toggled.connect(self.set_results_visible)
        self.workbench_button = QPushButton("Workbench")
        self.workbench_button.setToolTip("Show this project in the workbench (Geometry, Mesh, Setup, Run, Results)")
        self.workbench_button.clicked.connect(lambda: self.show_workbench())
        header = QHBoxLayout()
        header.addWidget(self.title, 1)
        header.addWidget(self.brain_label)
        header.addWidget(self.results_button)
        header.addWidget(self.workbench_button)
        # The message column: centred, at most COLUMN_WIDTH wide (like the big chat apps). Its layout is
        #   [top stretch] [cards ...] [input slot] [bottom stretch]
        # A new, empty chat: both stretches 1 and the input row in the slot, so the welcome card, its example chips
        # and the input sit together in the middle. A conversation: top stretch 0 (cards from the top) and the input
        # row docked under the scroll area (set_centred).
        self.column = QWidget()
        self.column.setObjectName("chatcolumn")
        self.column.setMaximumWidth(COLUMN_WIDTH)
        self.column_layout = QVBoxLayout(self.column)
        self.column_layout.setContentsMargins(16, 12, 16, 12)
        self.column_layout.setSpacing(10)
        self.column_layout.addStretch(0)                # top stretch (1 in the centred empty state)
        self.input_slot = QWidget()                     # holds the input row in the centred empty state
        self.input_slot_layout = QVBoxLayout(self.input_slot)
        self.input_slot_layout.setContentsMargins(0, 6, 0, 0)      # ~16 px under the chips with the spacing
        self.column_layout.addWidget(self.input_slot)
        self.column_layout.addStretch(1)                # bottom stretch
        outer = QWidget()
        ov = QHBoxLayout(outer)
        ov.setContentsMargins(SIDE_MARGIN, 0, SIDE_MARGIN, 0)
        ov.addStretch(1)
        ov.addWidget(self.column, 100)
        ov.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(outer)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.verticalScrollBar().rangeChanged.connect(self._scroll_down)
        self.thinking_label = QLabel()
        self.thinking_cancel = QPushButton("Cancel")
        self.thinking_cancel.clicked.connect(self.cancel_reading)
        self.thinking_bar = QWidget()
        tb = QHBoxLayout(self.thinking_bar)
        tb.setContentsMargins(16, 0, 16, 0)
        tb.addWidget(self.thinking_label, 1)
        tb.addWidget(self.thinking_cancel)
        self.thinking_bar.hide()
        self.input = ChatInput()
        self.input.setObjectName("chatinput")
        self.input.setPlaceholderText("Describe a simulation, change an input (\"now at 30 bar\") or ask for a result "
                                      "- Enter sends, Shift+Enter starts a new line")
        self.input.send.connect(self.send_typed)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send_typed)
        self.attach_button = QPushButton("Attach...")
        self.attach_button.setToolTip("Your own geometry (DXF, STEP, IGES, coordinates) or mesh (Gmsh, Fluent ASCII, "
                                      "SU2, CGNS); you can also drop a file on the chat")
        self.attach_button.clicked.connect(self.pick_file)
        self.setAcceptDrops(True)
        # the input row (Attach + input + Send): ONE widget, moved between the centre of an empty chat and the dock at
        # the bottom of a conversation, so its signals are connected once and its text and focus stay
        self.input_bar = QWidget()
        self.input_bar.setObjectName("chatinputbar")
        row = QHBoxLayout(self.input_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.attach_button, 0, Qt.AlignBottom)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_button, 0, Qt.AlignBottom)
        self.dock = QWidget()                           # the bottom dock: centred, as wide as the message column
        dock_row = QHBoxLayout(self.dock)
        dock_row.setContentsMargins(SIDE_MARGIN, 4, SIDE_MARGIN, 12)
        self.dock_inner = QWidget()
        self.dock_inner.setMaximumWidth(COLUMN_WIDTH)
        self.dock_layout = QVBoxLayout(self.dock_inner)
        self.dock_layout.setContentsMargins(16, 0, 16, 0)
        dock_row.addStretch(1)
        dock_row.addWidget(self.dock_inner, 100)
        dock_row.addStretch(1)
        self.centred = None                             # set_centred decides on the first sync_cards
        talk = QWidget()
        tv = QVBoxLayout(talk)
        tv.setContentsMargins(0, 6, 0, 0)
        hv = QWidget()
        hv.setLayout(header)
        header.setContentsMargins(16, 0, 16, 0)
        tv.addWidget(hv)
        tv.addWidget(self.scroll, 1)
        tv.addWidget(self.thinking_bar)
        tv.addWidget(self.dock)

        # the Results panel (made when first needed: it holds VTK views)
        self.results_page = None
        self.results_box = QWidget()
        self.results_box.setObjectName("chatresults")
        rv = QVBoxLayout(self.results_box)
        rv.setContentsMargins(4, 6, 4, 4)
        top = QHBoxLayout()
        caption = QLabel("<b>Results</b>  - the workbench's post-processing: zoom and pan with the mouse, hover or "
                         "click to probe, right-click for lines and seeds")
        caption.setObjectName("note")
        caption.setWordWrap(True)
        hide = QPushButton("Hide")
        hide.clicked.connect(lambda: self.results_button.setChecked(False))
        top.addWidget(caption, 1)
        top.addWidget(hide)
        rv.addLayout(top)
        self.results_layout = rv
        self.results_box.hide()

        split = QSplitter(Qt.Horizontal)
        split.addWidget(side)
        split.addWidget(talk)
        split.addWidget(self.results_box)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 1)
        split.setSizes([240, 760, 0])
        self.split = split
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)

        self.refit_timer = QTimer(self)
        self.refit_timer.setSingleShot(True)
        self.refit_timer.setInterval(60)
        self.refit_timer.timeout.connect(self.refit)
        window.runner.updated.connect(self.on_job_updated)
        window.runner.ended.connect(self.on_job_ended)      # after MainWindow.on_job_ended (it saves the result)
        self.choose_brain()
        self.follow_project()

    # ------------------------------------------------------------------------------ brain

    def choose_brain(self):
        """Guided mode unless the user set up a local AI (Tools > Set up local AI / Assistant settings)."""
        from aeroflowsim.chat.brains import RulesBrain
        from aeroflowsim.gui.assistant_panel import assistant_enabled
        brain = RulesBrain()
        if assistant_enabled(self.window.settings):
            from aeroflowsim.chat.brains import make_brain
            from aeroflowsim.gui.assistant_panel import read_settings
            try:
                brain = make_brain(read_settings(self.window.settings))
            except Exception as error:      # noqa: BLE001 - a bad setting must not stop the chat: guided mode
                self.window.log(f"Chat: the local AI is not usable ({error}); guided mode is used.", "warning")
        self.brain = brain
        if self.session is not None:
            self.session.brain = brain
        self.brain_label.setText(brain.label)
        self.brain_label.setToolTip("Guided mode: rules read your text, buttons ask the rest (no AI)."
                                    if not brain.from_model else
                                    "A language model on this computer reads your text into a form; AeroFlowSim "
                                    "checks every value and does all the work. Nothing leaves this computer."
                                    if brain.offline else
                                    "An online model (your own key, chosen in Tools > Assistant settings) reads your "
                                    "message into a form: the message goes over the internet to that service. "
                                    "AeroFlowSim checks every value and does all the work; projects and results "
                                    "never leave this computer.")
        if brain.from_model:
            threading.Thread(target=self._warm_up, args=(brain,), daemon=True, name="aeroflowsim-warmup").start()

    @staticmethod
    def _warm_up(brain):
        try:
            brain.warm_up()                  # loads the model into memory, so the first answer is quick
        except Exception:                    # noqa: BLE001 - a warm-up failure shows on the first message instead
            pass

    def read_in_background(self, brain, text, state):
        """Run brain.read in a thread; the window keeps working. Cancel raises BrainCancelled."""
        return self.run_in_background(lambda: brain.read(text, state))

    def run_in_background(self, job):
        """Run job() (a brain's answer) in a thread; the window keeps working. Cancel raises BrainCancelled."""
        from aeroflowsim.chat.brains import BrainCancelled
        box, bridge, loop = {}, _Bridge(), QEventLoop()

        def work():
            try:
                box["raw"] = job()
            except BaseException as error:  # noqa: BLE001 - handed to the GUI thread
                box["error"] = error
            bridge.done.emit()

        bridge.done.connect(loop.quit, Qt.QueuedConnection)
        self.cancel_loop = loop
        self.set_thinking(True)
        threading.Thread(target=work, daemon=True, name="aeroflowsim-brain").start()
        try:
            if "raw" not in box and "error" not in box:
                loop.exec()
        finally:
            self.cancel_loop = None
            self.set_thinking(False)
        if "raw" in box:
            return box["raw"]
        if "error" in box:
            raise box["error"]
        raise BrainCancelled()

    def cancel_reading(self):
        loop = getattr(self, "cancel_loop", None)
        if loop is not None:
            loop.quit()

    def set_thinking(self, on):
        self.thinking = on
        self.thinking_label.setText(f"Reading your message ({self.brain.label.lower()}) ...")
        self.thinking_bar.setVisible(on)
        for w in (self.input, self.send_button, self.attach_button, self.column, self.list, self.new_button):
            w.setEnabled(not on)

    # ------------------------------------------------------------------------------ chats

    def follow_project(self):
        """Show the chat of the window's project (a new, empty chat when no project is open)."""
        if self.creating:
            return
        project = self.window.project
        folder = None if project is None else project.folder
        if self.session is not None and folder is not None and folder == self.session_folder:
            return
        self.session = ChatSession(self.host, self.brain)
        self.session_folder = folder
        if project is not None:
            self.session.open(project)
        if project is not None and not self.session.messages:
            self.session.say(f"This chat works on the project \"{project.name}\" ({project.case.title}). Change an "
                             "input (\"now at 30 bar\"), run it, or ask for a result.",
                             actions=[{"label": "Show the plan", "action": "plan", "args": {}},
                                      {"label": "Run", "action": "run", "args": {}}])
        elif project is None:
            self._welcome()
        self.rebuild()
        self.refresh_sidebar()

    def _welcome(self):
        from aeroflowsim.chat.session import EXAMPLES
        in_chat = "; ".join(t.title for t in self.session.catalogue.values() if t.in_chat)
        from aeroflowsim.chat.store import Message
        self.session.messages.append(Message("app", "text", {
            "text": ("Describe a simulation in plain words: AeroFlowSim sets it up, shows you the plan, runs it when "
                     f"you press Run, and answers with numbers, pictures and how far you can trust them. It can do: "
                     f"{in_chat}. Examples:"),
            "actions": [{"label": e, "action": "send", "args": {"text": e}} for e in EXAMPLES]
                       + ([] if self.brain.from_model else
                          [{"label": "Set up local AI", "action": "setup_ai", "args": {}}])}))

    def new_chat(self, text="", path=None):
        if not self._may_leave():
            return
        if self.window.project is not None and not self.window.close_project():
            return
        self.session, self.session_folder = None, None
        self.follow_project()
        self.input.setFocus()
        if text:
            self.send(text)
        if path:
            self.attach(path)

    # ------------------------------------------------------------------------------ files (Attach, drop)

    def pick_file(self):
        """The Attach button: the user's own geometry or mesh (nothing comes in without this click or a drop)."""
        from PySide6.QtWidgets import QFileDialog
        from aeroflowsim.chat.attach import GEOMETRY_SUFFIXES, MESH_SUFFIXES
        pattern = " ".join("*" + s for s in MESH_SUFFIXES + GEOMETRY_SUFFIXES)
        path, _kind = QFileDialog.getOpenFileName(self, "Attach a geometry or mesh file", str(Path.home()),
                                                  f"Geometry and mesh files ({pattern});;All files (*)")
        if path:
            self.attach(path)

    def attach(self, path):
        if self.thinking:
            return
        if self.session is None:
            self.follow_project()
        if self.session.project is None:            # the welcome card is not part of the stored chat
            self.session.messages = [m for m in self.session.messages if m.role == "user"]
        self.session.act("attach", {"path": str(path)}, f"Attached {Path(path).name}")
        self.after_change()

    def dragEnterEvent(self, event):              # noqa: N802 - Qt name
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):                   # noqa: N802 - Qt name
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if files:
            event.acceptProposedAction()
            self.attach(files[0])

    def open_chat(self, folder):
        if folder is None or (self.session_folder is not None and Path(folder) == self.session_folder):
            return
        if not self._may_leave():
            self.refresh_sidebar()
            return
        self.window.open_project(str(folder))      # load_project -> project_changed -> follow_project

    def _may_leave(self) -> bool:
        if self.window.runner.busy:
            answer = QMessageBox.question(self, "A run is going", "A job is running in this chat. Leaving it stops "
                                          "the job (a 2D run keeps the flow of that moment). Leave anyway?",
                                          QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return False
            self.window.cancel_job()
        return True

    def project_changed(self):
        """The window opened or closed a project (File menu, sidebar, a new chat)."""
        self.follow_project()

    # ------------------------------------------------------------------------------ the sidebar

    def refresh_sidebar(self, *_):
        from aeroflowsim.project import default_projects_dir
        folders = chat_logic.candidate_folders(default_projects_dir(), self.window.recent_projects())
        running = self.session_folder if (self.session is not None and self.session.running) else None
        rows = chat_logic.chat_rows(folders, self.search.text(), running)
        self.list.blockSignals(True)
        self.list.clear()
        for row in rows:
            icon, level = row.icon
            item = QListWidgetItem(_dot_icon(_level_colour(level)), chat_logic.row_text(row, self.titles))
            item.setData(Qt.UserRole, row.folder)
            item.setToolTip(row.tip)
            self.list.addItem(item)
            if self.session_folder is not None and row.folder == self.session_folder:
                item.setSelected(True)
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.rows = rows

    def sidebar_menu(self, pos):
        item = self.list.itemAt(pos)
        if item is None:
            return
        folder = item.data(Qt.UserRole)
        row = next(r for r in self.rows if r.folder == folder)
        menu = QMenu(self)
        menu.addAction("Open", lambda: self.open_chat(folder))
        menu.addAction("Rename...", lambda: self.rename_chat(row))
        menu.addAction("Duplicate", lambda: self.duplicate_chat(row))
        menu.addAction("Open in workbench", lambda: (self.open_chat(folder), self.show_workbench()))
        menu.addSeparator()
        menu.addAction("Delete...", lambda: self.delete_chat(row))
        menu.exec(self.list.mapToGlobal(pos))

    def rename_chat(self, row, name=None):
        if name is None:
            name, ok = QInputDialog.getText(self, "Rename chat", "New name (also the project folder's name):",
                                            text=row.name)
            if not ok:
                return False
        try:
            target = chat_logic.rename_target(row.folder, name)
        except ValueError as error:
            QMessageBox.warning(self, "Rename chat", str(error))
            return False
        if target == row.folder:
            return True
        current = self.session_folder is not None and row.folder == self.session_folder
        if current:
            if self.window.runner.busy:
                QMessageBox.information(self, "Rename chat", "Wait until the job has ended, then rename.")
                return False
            self.window.close_project(ask=False)
        try:
            row.folder.rename(target)
        except OSError as error:
            QMessageBox.warning(self, "Rename chat", f"Could not rename: {error}")
            target = row.folder
        if current:
            self.window.open_project(str(target))
        self.refresh_sidebar()
        return target != row.folder

    def duplicate_chat(self, row):
        from aeroflowsim.project import Project
        target = chat_logic.duplicate_target(row.folder)
        try:
            Project.open(row.folder).duplicate(target)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "Duplicate chat", str(error))
            return None
        self.window.add_recent(target)
        self.refresh_sidebar()
        return target

    def delete_chat(self, row, ask=True):
        if ask and QMessageBox.question(self, "Delete chat", chat_logic.delete_question(row),
                                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return False
        if self.session_folder is not None and row.folder == self.session_folder:
            if not self._may_leave():
                return False
            self.window.close_project(ask=False)
        if not move_to_trash(row.folder):
            QMessageBox.warning(self, "Delete chat", f"Could not move {row.folder} to the recycle bin.")
            self.refresh_sidebar()
            return False
        self.window.log(f"Chat deleted (moved to the recycle bin): {row.folder}")
        self.refresh_sidebar()
        return True

    # ------------------------------------------------------------------------------ messages

    def send_typed(self):
        text = self.input.toPlainText().strip()
        if not text or self.thinking:
            return
        self.input.clear()
        self.send(text)

    def send(self, text):
        if self.session is None:
            self.follow_project()
        if self.session.project is None:            # the welcome card is not part of the stored chat
            self.session.messages = [m for m in self.session.messages if m.role == "user"]
        self.session.send(text)
        self.after_change()

    def press(self, action, args, label):
        if self.thinking or self.session is None:
            return
        if action == "setup_ai":                     # a page of the window, not a step of the conversation
            self.window.show_local_ai()
            return
        if action == "attach_pick":                  # the file dialog (the session gets the chosen file)
            self.pick_file()
            return
        if action == "send" and self.session.project is None:
            self.session.messages = [m for m in self.session.messages if m.role == "user"]
        self.session.act(action, args, label)
        self.after_change()

    def feedback(self, useful, about):
        comment = ""
        if not useful:
            comment, ok = QInputDialog.getText(self, "Feedback", "What was wrong or missing? (optional; saved on this "
                                               "computer only)")
            if not ok:
                return
        self.press("feedback", {"useful": useful, "comment": comment, "about": about},
                   "Useful" if useful else "Not useful")

    def after_change(self):
        self.sync_cards()
        self.title.setText(self._title())
        self.refresh_sidebar()

    def _title(self):
        p = self.window.project
        return "New chat" if p is None else f"{p.name}  ({p.case.title})"

    # ------------------------------------------------------------------------------ cards

    def rebuild(self):
        """Draw every card again (a theme or unit change, another chat)."""
        for _m, card in self.cards:
            card.holder.setParent(None)
            card.holder.deleteLater()
        self.cards = []
        self.setStyleSheet(chat_stylesheet(self.window.dark))
        if self.results_page is not None:
            self.results_page.set_dark(self.window.dark)
        self.sync_cards()
        self.title.setText(self._title())

    def sync_cards(self):
        """Make the cards follow session.messages: remove cards of messages that are gone (the progress card),
        add cards for new ones at the end."""
        messages = self.session.messages if self.session is not None else []
        alive = {id(m) for m in messages}
        for m, card in list(self.cards):
            if id(m) not in alive:
                self.cards.remove((m, card))
                card.holder.setParent(None)
                card.holder.deleteLater()
        shown = {id(m) for m, _c in self.cards}
        for m in messages:
            if id(m) in shown:
                continue
            view = chat_logic.card_view(m, self.window.project, self.window.units)
            card = Card(self, m, view)
            line = QHBoxLayout()
            if view.role == "user":
                line.addStretch(1)
                line.addWidget(card)
            else:
                line.addWidget(card)
                line.addStretch(1)
            holder = QWidget()
            holder.setLayout(line)
            line.setContentsMargins(0, 0, 0, 0)
            card.holder = holder
            if m.kind == "result" and (m.data.get("check") or (m.data.get("record") or {}).get("check")):
                holder.hide()           # the automatic mesh check's run: one line under the answer, not a card
            self.column_layout.insertWidget(self.column_layout.indexOf(self.input_slot), holder)
            self.cards.append((m, card))
            card.fit(self.available_width())
        self.set_centred(self.is_empty_chat())

    def is_empty_chat(self) -> bool:
        """A new chat, or one with no message of the user yet (only the welcome or project card)."""
        return self.session is None or not any(m.role == "user" for m in self.session.messages)

    def set_centred(self, on):
        """The centred empty state (input under the welcome card, all in the middle) or the conversation (input docked
        at the bottom). The same input widget moves: its text and the keyboard focus are kept."""
        on = bool(on)
        if on == self.centred:
            return
        focused = self.input.hasFocus()
        self.centred = on
        if on:
            self.dock_layout.removeWidget(self.input_bar)
            self.input_slot_layout.addWidget(self.input_bar)
        else:
            self.input_slot_layout.removeWidget(self.input_bar)
            self.dock_layout.addWidget(self.input_bar)
        self.input_slot.setVisible(on)
        self.dock.setVisible(not on)
        self.column_layout.setStretch(0, 1 if on else 0)          # the top stretch: centred vertically or from the top
        self.input_bar.show()
        if focused:
            self.input.setFocus()

    def available_width(self) -> int:
        """[px] width a card may use: the centred column (at most COLUMN_WIDTH) minus its margins."""
        return max(320, min(COLUMN_WIDTH, self.scroll.viewport().width() - 2 * SIDE_MARGIN) - 40)

    def refit(self):
        width = self.available_width()
        for _m, card in self.cards:
            card.fit(width)

    def resizeEvent(self, event):                # noqa: N802 - Qt name
        super().resizeEvent(event)
        self.refit_timer.start()

    def _scroll_down(self, _low, high):
        self.scroll.verticalScrollBar().setValue(high)

    def card_of(self, kind):
        """The newest card of this kind (tests)."""
        return next((card for m, card in reversed(self.cards) if m.kind == kind), None)

    def picture_label(self, request):
        """A label with the picture of a card (drawn once, then cached)."""
        import json
        from aeroflowsim.chat import answers
        p = self.window.project
        label = QLabel()
        label.setObjectName("chatpicture")
        if p is None and request["kind"] != "sketches":
            label.setText("No project.")
            return label
        run = (p.steps.get("run") or {}).get("fingerprint") if p is not None else None
        key = (str(p.folder) if p is not None else "", request["kind"], request.get("field"), request.get("snapshot") or run,
               repr(self.window.units), json.dumps(request.get("scene"), sort_keys=True), request.get("zoom"))
        if key not in self.pictures and request["kind"] == "sketches":
            from aeroflowsim.chat.sketch_form import picture_from_data
            self.pictures[key] = (picture_from_data(request["scene"]["candidates"]), "Drawings from your words")
        if key not in self.pictures:
            try:
                self.pictures[key] = answers.picture(p, request["kind"], request.get("field"), request.get("snapshot"),
                                                     self.window.units, request.get("scene"), request.get("zoom"))
            except (ValueError, KeyError, OSError, IndexError, AttributeError, TypeError) as error:
                self.pictures[key] = f"Could not draw this picture: {error}"
        found = self.pictures[key]
        if isinstance(found, str):
            label.setText(found)
            label.setWordWrap(True)
            return label
        pixmap = QPixmap()
        pixmap.loadFromData(found[0], "PNG")
        if pixmap.width() > PICTURE_WIDTH:
            pixmap = pixmap.scaledToWidth(PICTURE_WIDTH, Qt.SmoothTransformation)
        label.setPixmap(pixmap)
        label.setToolTip(found[1])
        return label

    # ------------------------------------------------------------------------------ jobs

    def on_job_updated(self, task):
        if self.session is None:
            return
        message = self.session.job_updated(task)
        if message is not None:
            card = next((c for m, c in self.cards if m is message), None)
            if card is not None:
                card.update_progress(chat_logic.card_view(message).progress)

    def on_job_ended(self, task):
        if self.session is None or self.window.project is None:
            return
        if self.results_page is not None and self.results_box.isVisible():
            self.results_page.refresh()
        if self.session.job_ended(task):
            self.after_change()

    # ------------------------------------------------------------------------------ the Results panel

    def set_results_visible(self, on):
        if on and self.window.results is None:
            self.results_button.blockSignals(True)
            self.results_button.setChecked(False)
            self.results_button.blockSignals(False)
            self.window.log("Chat: no result yet - run first; then the Results panel shows it.")
            return
        if on:
            self.results_panel().refresh()
            self.results_box.show()
            sizes = self.split.sizes()
            if sizes[2] < 200:
                total = sum(sizes)
                self.split.setSizes([sizes[0], max(420, (total - sizes[0]) // 2), max(420, (total - sizes[0]) // 2)])
        else:
            self.results_box.hide()
        self.results_button.blockSignals(True)
        self.results_button.setChecked(on)
        self.results_button.blockSignals(False)
        self.refit_timer.start()

    def results_panel(self):
        """The chat's Results panel: a second instance of the workbench's Results workspace (made on first use)."""
        if self.results_page is None:
            from aeroflowsim.gui.steps.results import ResultsPage
            self.results_page = ResultsPage(self.window)
            self.results_layout.addWidget(self.results_page, 1)
        return self.results_page

    def show_post(self, command):
        """Show a chat picture command in the Results panel: its Scene in view 1, framed as the card is (session.post).
        Returns None, or a message why it cannot be shown."""
        from aeroflowsim.chat.post_commands import zoom_box
        w = self.window
        if w.project is None or w.results is None:
            return "There is no result yet: run first."
        self.set_results_visible(True)
        rp = self.results_panel()
        rp.refresh()
        if not rp.post_area.isVisible():
            return None                          # a 1D result: the panel shows the workbench's 1D plots
        if command.get("tab"):
            for i in range(rp.post_tabs.count()):
                if rp.post_tabs.tabText(i) == command["tab"]:
                    rp.post_tabs.setCurrentIndex(i)
                    return None
            return f"The Results panel has no {command['tab']} tab for this result."
        if command.get("scene") is not None:
            from aeroflowsim.gui.post_panels import SOURCE_CURRENT
            from aeroflowsim.gui.results_logic import Scene
            from aeroflowsim.post.snapshots import list_snapshots
            d = rp.display
            k = d.view_index
            d.scenes[k] = Scene.from_dict(command["scene"])
            snap = command.get("snapshot")
            runs = {r.get("snapshot"): r for r in (self.session.runs if self.session is not None else [])}
            current = (w.project.steps.get("run") or {}).get("fingerprint")
            latest = snap is None or (runs.get(snap) or {}).get("fingerprint") == current
            names = {s["name"] for s in list_snapshots(w.project)}
            d.sources[k] = SOURCE_CURRENT if latest or snap not in names else snap
            d.fill_sources()
            d._load(k)
            rp.draw_view(k, keep_camera=False)
            sol = rp.view_solution(k)
            if sol is not None and sol.mesh.dim == 2:
                box = zoom_box(sol.mesh, command.get("zoom") or "body", d.scenes[k].mirror)
                view = rp.grid.views[k]
                if box is not None:
                    view._show_box(*box, margin=1.02)
                else:
                    view.fit()
        return None

    # ------------------------------------------------------------------------------ modes

    def show_workbench(self, step=None):
        self.window.set_chat_mode(False)
        if step and self.window.project is not None:
            self.window.go_to(step)

    def shown(self):
        """The chat became visible: report what changed in the workbench meanwhile."""
        if self.creating:
            return
        self.follow_project()
        if self.session is not None and self.session.project is not None:
            if self.session.sync():
                self.sync_cards()
        self.refresh_sidebar()
        self.input.setFocus()


def _dot_icon(colour_text) -> QIcon:
    pixmap = QPixmap(14, 14)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(colour_text))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(2, 2, 10, 10)
    painter.end()
    return QIcon(pixmap)


class ChatInput(QPlainTextEdit):
    """The message box: Enter sends, Shift+Enter starts a new line."""

    send = Signal()

    MIN_LINES, MAX_LINES = 3, 8                  # starts 3 lines tall, grows with the text, then scrolls

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)
        self.textChanged.connect(self.fit_height)
        self.fit_height()

    def fit_height(self):
        """Height for the text's lines (wrapped lines count), between MIN_LINES and MAX_LINES."""
        lines = max(1, int(round(self.document().size().height())))   # QPlainTextDocumentLayout: in lines
        shown = min(max(lines, self.MIN_LINES), self.MAX_LINES)
        margins = self.contentsMargins()
        frame = 2 * self.frameWidth() + margins.top() + margins.bottom() + 2 * int(self.document().documentMargin())
        self.setFixedHeight(shown * self.fontMetrics().lineSpacing() + frame)

    def resizeEvent(self, event):                # noqa: N802 - Qt name
        super().resizeEvent(event)               # a new width wraps the text differently
        self.fit_height()

    def keyPressEvent(self, event):              # noqa: N802 - Qt name
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            self.send.emit()
            return
        super().keyPressEvent(event)


COLUMN_WIDTH = 800      # [px] the chat column and the input row are at most this wide, centred
SIDE_MARGIN = 24        # [px] at least this much space left and right of the column


def chat_stylesheet(dark: bool) -> str:
    """Card colours of the theme (added to the window's style sheet)."""
    c = lambda name: colour(name, dark)          # noqa: E731
    return f"""
QFrame#chatcard {{ border: 1px solid {c('border')}; border-radius: 8px; background: {c('base')}; }}
QFrame#chatcard[role="user"] {{ background: {c('info_bg')}; border-color: {c('info_border')}; }}
QFrame#chatcard[level="warning"] {{ border-color: {c('warn_border')}; }}
QFrame#chatcard[level="error"] {{ border-color: {c('err_border')}; }}
QFrame#chatcard[level="ok"] {{ border-left: 3px solid {c('ok')}; }}
QFrame#chatcard[level="tip"] {{ border-color: {c('info_border')}; border-left: 3px solid {c('info_border')}; }}
QPushButton#foldbutton {{ border: none; text-align: left; color: {c('muted')}; padding: 2px 0; }}
QPushButton#chatbutton[main="true"] {{ font-weight: 600; }}
QPushButton#chatoption:checked {{ font-weight: 600; background: {c('info_bg')}; color: {c('info_fg')}; }}
QLabel#chattitle {{ font-size: 13pt; font-weight: 600; }}
QLabel#brainlabel {{ color: {c('muted')}; }}
"""
