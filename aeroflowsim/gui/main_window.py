# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The main window of the desktop GUI.

Layout:
    menu bar (File, Edit, View, Tools, Help) and toolbar
    centre: the page of the current workflow step (Geometry, Mesh, Setup, Run, Results)
    bottom: the workflow strip (step chips with status colours; a running job shows progress there)
    dockable panels: Inputs (the auto-generated panel of the current step), Properties (derived
    numbers or the clicked cell / boundary), Messages (log), Validity checks

The window owns the state: the open Project (aeroflowsim/project.py), the loaded mesh and results,
the background JobRunner and the undo stack. Pages only display it and call methods here.

Signals and slots in one sentence: a widget *emits a signal* when something happens (a button is
clicked, a job ends) and every function *connected* to it (a "slot") is called, e.g.
    self.runner.ended.connect(self.on_job_ended)
"""

import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QUndoStack
from PySide6.QtWidgets import (QDockWidget, QFileDialog, QInputDialog, QLabel, QMainWindow, QMessageBox,
                               QPlainTextEdit, QStackedWidget, QVBoxLayout, QWidget)

from aeroflowsim.checks import run_mesh_checks
from aeroflowsim.discovery import find_cases
from aeroflowsim.gui import app_info
from aeroflowsim.gases import save_user_gas
from aeroflowsim.gui.dialogs import ProjectPlaceDialog
from aeroflowsim.gui.gas_dialog import CustomGasDialog, GasLibraryDialog
from aeroflowsim.gui.gas_logic import form_from_gas
from aeroflowsim.gui.icons import icon
from aeroflowsim.gui.jobs import JobRunner
from aeroflowsim.gui.logic import auto_rebuild, estimated_cells, is_face_mesh, progress_fraction
from aeroflowsim.gui.panel import BoundaryHandler, GasHandler, InputPanel
from aeroflowsim.gui.panel_model import PanelModel
from aeroflowsim.gui.steps.geometry import GeometryPage
from aeroflowsim.gui.steps.mesh import MeshPage
from aeroflowsim.gui.steps.results import ResultsPage
from aeroflowsim.gui.steps.run import RunPage
from aeroflowsim.gui.steps.setup import SetupPage
from aeroflowsim.gui.steps.welcome import WelcomePage
from aeroflowsim.gui.theme import apply_theme
from aeroflowsim.gui.units_dialog import UnitsDialog
from aeroflowsim.gui.undo import SetGeometry, SetInputs
from aeroflowsim.gui.widgets import CheckList, ValueTable
from aeroflowsim.gui.workflow_strip import SHORTCUTS, TITLES, WorkflowStrip
from aeroflowsim.mesh import Mesh
from aeroflowsim.parameters import STEPS as INPUT_STEPS
from aeroflowsim.parameters import defaults, install_hint, module_available
from aeroflowsim.project import (SUFFIX, WORKFLOW, Project, default_projects_dir, folder_for, is_project,
                                 old_settings_files)
from aeroflowsim.tasks import Job
from aeroflowsim.gui.preferences_dialog import threads_setting
from aeroflowsim.units import QUANTITIES, UnitPreferences

MAX_RECENT = 8


class ProjectGases(GasHandler):
    """Gas inputs of the open project: a gas of the user's library is copied into the project's gases/
    folder; "Custom..." opens the form, saves the new gas in the user's library and copies it in."""

    def __init__(self, window):
        self.window = window

    @property
    def base(self):
        return self.window.project.folder if self.window.project else None

    def choose(self, choice):
        try:
            return self.window.project.import_gas(choice.data)
        except OSError as error:
            QMessageBox.warning(self.window, "Gas", f"The gas file could not be copied: {error}")
            return None

    def new(self, current):
        units = self.window.units
        try:
            form = form_from_gas(current, self.base, units)
        except ValueError:
            form = form_from_gas("N2", prefs=units)
        dialog = CustomGasDialog(form, self.window, units)
        if not dialog.exec() or dialog.result_toml is None:
            return None
        name, text = dialog.result_toml
        try:
            path = save_user_gas(text, name)
            value = self.window.project.import_gas(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self.window, "Custom gas", str(error))
            return None
        self.window.log(f"Custom gas '{name}' saved in your gas library ({path}) and copied into the project.")
        return value

class ProjectBoundaries(BoundaryHandler):
    """The boundary-condition table of the open project: one row per patch of its mesh, starting from the
    template's defaults (case.boundary_defaults) for the current inputs."""

    def __init__(self, window):
        self.window = window

    def rows(self, table, units=None):
        from aeroflowsim.euler.setup import table_rows
        from aeroflowsim.gui.boundary_logic import rows
        project, mesh = self.window.project, self.window.mesh
        if project is None or not is_face_mesh(mesh):
            return None
        try:
            params = project.params_for(("setup",))
        except ValueError:                       # a setup input is being typed: defaults for the others
            params = defaults(project.case.parameters())
        base = project.case.boundary_defaults(params) if hasattr(project.case, "boundary_defaults") else {}
        try:
            effective = table_rows({"boundaries": table}, mesh, base)
        except (ValueError, KeyError):
            effective = table_rows({"boundaries": {}}, mesh, base)
        return rows(table, effective, units)


PANEL_FOR_STEP = {"geometry": "geometry", "mesh": "mesh", "setup": "setup", "run": "setup", "results": "setup"}
AUTO_MESH_DELAY_MS = 500    # wait this long after the last input change before an automatic re-mesh


def make_settings() -> QSettings:
    """Preferences (theme, recent projects, window layout) in a readable INI file in the user's folder."""
    return QSettings(QSettings.IniFormat, QSettings.UserScope, app_info.ORGANISATION, app_info.APPLICATION)


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or make_settings()
        self.setWindowIcon(QIcon(str(app_info.ICON)))
        self.resize(1500, 900)
        self.project = None
        self.mesh = None            # Mesh or Mesh1D shown in the Mesh step
        self.mesh_checks = []       # validity checks of that mesh
        self.results = None         # payload of the last run (result, reference, checks, ...)
        self.auto_mesh_note = ""    # why an out-of-date mesh was not rebuilt automatically
        self.pending = None         # (kind, fingerprint) of the job that is running
        self.run_after_mesh = False
        self.run_fresh = False      # the next run starts from scratch (Start from scratch), not from the result
        self.current_step = None
        self.panels = {}
        self.dark = self.settings.value("theme", "light") == "dark"
        self.units = self.load_units()  # display units (View > Units); everything inside stays SI
        from aeroflowsim.gui import geometry_logic
        geometry_logic.set_length_unit(self.units.unit_for("m"))   # geometry dialogs in the same length unit

        self.runner = JobRunner(self)
        self.runner.updated.connect(self.on_job_updated)
        self.runner.ended.connect(self.on_job_ended)
        self.undo = QUndoStack(self)
        self.undo.cleanChanged.connect(self.update_title)   # a method (not a lambda): Qt disconnects it
                                                             # by itself when the window is deleted

        self.pages = {"welcome": WelcomePage(self), "geometry": GeometryPage(self), "mesh": MeshPage(self),
                      "setup": SetupPage(self), "run": RunPage(self), "results": ResultsPage(self)}
        self.stack = QStackedWidget()
        for page in self.pages.values():
            self.stack.addWidget(page)
        self.strip = WorkflowStrip()
        self.strip.step_clicked.connect(self.go_to)
        self.strip.cancel_requested.connect(self.cancel_job)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.strip)
        self.modes = QStackedWidget()           # Workbench (index 0) or Chat (gui/chat_window.py, made when first shown)
        self.modes.addWidget(central)
        self.setCentralWidget(self.modes)
        self.chat_page = None
        self.dock_visible = {}                  # which panels were open before the chat hid them

        self.build_docks()
        self.build_actions()
        self.geometry_timer = self._single_shot(150, lambda: self.pages["geometry"].refresh())
        self.auto_mesh_timer = self._single_shot(AUTO_MESH_DELAY_MS, self.maybe_auto_mesh)
        state = self.settings.value("window_state")
        if state is not None:
            self.restoreState(state)
        self.set_dark(self.dark, save=False)
        self.show_welcome()
        if self.settings.value("mode", "workbench") == "chat":
            self.set_chat_mode(True, save=False)   # the mode the user left the program in

    def _single_shot(self, ms, slot):
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(ms)
        timer.timeout.connect(slot)
        return timer

    # ================================================================================== building

    def build_docks(self):
        self.inputs = QStackedWidget()
        self.inputs.addWidget(QLabel("  Open or create a project."))
        self.properties_title = QLabel()
        self.properties = ValueTable(["Property", "Value", "Unit"])
        props = QWidget()
        props_layout = QVBoxLayout(props)
        props_layout.setContentsMargins(4, 4, 4, 4)
        props_layout.addWidget(self.properties_title)
        props_layout.addWidget(self.properties)
        self.messages = QPlainTextEdit(readOnly=True)
        self.messages.setMaximumBlockCount(5000)
        self.checks = CheckList()
        self.docks = {}
        for key, title, widget, area in (("inputs", "Inputs", self.inputs, Qt.LeftDockWidgetArea),
                                         ("properties", "Properties", props, Qt.RightDockWidgetArea),
                                         ("checks", "Validity checks", self.checks, Qt.RightDockWidgetArea),
                                         ("messages", "Messages", self.messages, Qt.BottomDockWidgetArea)):
            dock = QDockWidget(title, self)
            dock.setObjectName(f"dock_{key}")     # needed to remember the layout between sessions
            dock.setWidget(widget)
            self.addDockWidget(area, dock)
            self.docks[key] = dock
        self.resizeDocks([self.docks["inputs"]], [420], Qt.Horizontal)
        self.resizeDocks([self.docks["messages"]], [130], Qt.Vertical)

    def _action(self, text, slot, shortcut=None, tip="", checkable=False):
        action = QAction(text, self, checkable=checkable)
        if shortcut:
            action.setShortcuts([QKeySequence(s) for s in ([shortcut] if isinstance(shortcut, str) else shortcut)])
        if tip:
            action.setStatusTip(tip)
            action.setToolTip(f"{tip} ({action.shortcut().toString()})" if shortcut else tip)
        action.triggered.connect(slot)
        return action

    def build_actions(self):
        a = self._action
        self.act = {
            "new": a("&New project...", lambda: self.new_project(), "Ctrl+N", "New project from a template"),
            "open": a("&Open project...", lambda: self.open_project(), "Ctrl+O", "Open a project folder"),
            "save": a("&Save", self.save, "Ctrl+S", "Save the project"),
            "save_as": a("Save &as...", self.save_as, "Ctrl+Shift+S", "Copy the project to a new folder and continue there"),
            "duplicate": a("&Duplicate...", self.duplicate, None, "Make a copy of the project"),
            "import": a("&Import old settings...", self.import_old_settings, None, "Old Streamlit settings file -> project"),
            "folder": a("Show project &folder", self.show_folder, None, "Open the project folder"),
            "close": a("&Close project", self.close_project, "Ctrl+W", "Close the project"),
            "quit": a("&Quit", self.close, "Ctrl+Q", "Quit AeroFlowSim"),
            "reset": a("&Reset all inputs to defaults", self.reset_inputs, None, "Every input back to its default"),
            "fit": a("&Fit view", self.fit_view, "F", "Show the whole drawing"),
            "dark": a("&Dark theme", lambda on: self.set_dark(on), "Ctrl+T", "Switch light / dark", checkable=True),
            "units": a("&Units...", self.choose_units, None, "Units used to show and type numbers (SI inside)"),
            "generate": a("&Generate mesh", lambda: self.generate_mesh(), "Ctrl+G", "Build the mesh"),
            "run": a("&Run", self.run_case, "F5", "Mesh if needed, then solve"),
            "stop": a("&Stop", self.cancel_job, "Shift+F5", "Stop the running job"),
            "chat": a("&Chat", lambda on: self.set_chat_mode(on), "Ctrl+Shift+C",
                      "Chat: describe a simulation in plain words; press again for the workbench", checkable=True),
            "new_chat": a("&New chat", lambda: self.new_chat(), "Ctrl+Shift+N", "Start a new chat (a new project)"),
            "local_ai": a("Set up &local AI...", self.show_local_ai, None,
                          "Choose the chat's brain: guided (no AI) or a local AI on this computer"),
            "copy_feedback": a("Copy &feedback", self.copy_feedback, None,
                               "Put the feedback saved in this project's chat on the clipboard (to send it yourself)"),
            "validation": a("Run &validation suite...", self.run_validation, None, "Run all validation cases"),
            "project_report": a("Project &report (HTML / PDF)...", self.make_report, None,
                                "Write the automatic report of this project"),
            "assistant": a("&Assistant settings...", self.show_assistant_settings, None,
                           "Optional assistant (off by default): provider, local model, online opt-in"),
            "connector": a("Use with &AI assistants...", self.show_connector, None,
                           "Let an AI app (any app that supports MCP) drive AeroFlowSim (off by default; local, no network)"),
            "preferences": a("&Preferences...", self.show_preferences, None,
                             "Settings of this computer: CPU threads of the solver"),
            "gases": a("&Gas library...", self.show_gas_library, None, "Every gas with its values and sources; custom gases"),
            "about": a("&About AeroFlowSim", self.about, None, "Version, licence, how to cite"),
            "guide": a("&User guide", lambda: self.open_local(app_info.USER_GUIDE), "F1", "How to use AeroFlowSim"),
            "licences": a("Third-party &licences", lambda: self.open_local(app_info.THIRD_PARTY), None,
                          "Licences of the software bundled with AeroFlowSim"),
            "diagnostics": a("Copy &diagnostic info", self.copy_diagnostics, None,
                             "Version, system and the last log lines, for a bug report (no personal data)"),
            "manual": a("&Theory manual", lambda: self.open_local(app_info.THEORY_MANUAL), None, "Equations and methods"),
            "devguide": a("&Developer guide", lambda: self.open_local(app_info.DEVELOPER_GUIDE), None, "How the GUI works"),
            "report": a("&Validation report", lambda: self.open_local(app_info.VALIDATION_REPORT), None, "Latest validation results"),
        }
        self.act["dark"].setChecked(self.dark)
        self.act["undo"] = self.undo.createUndoAction(self, "&Undo")
        self.act["undo"].setShortcuts([QKeySequence("Ctrl+Z")])
        self.act["redo"] = self.undo.createRedoAction(self, "&Redo")
        self.act["redo"].setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])

        menu = self.menuBar()
        file_menu = menu.addMenu("&File")
        file_menu.addActions([self.act["new"], self.act["open"]])
        self.recent_menu = file_menu.addMenu("Open &recent")
        file_menu.addSeparator()
        file_menu.addActions([self.act[k] for k in ("save", "save_as", "duplicate")])
        file_menu.addSeparator()
        file_menu.addActions([self.act[k] for k in ("import", "folder", "close")])
        file_menu.addSeparator()
        file_menu.addAction(self.act["quit"])
        edit_menu = menu.addMenu("&Edit")
        edit_menu.addActions([self.act["undo"], self.act["redo"]])
        edit_menu.addSeparator()
        edit_menu.addAction(self.act["reset"])
        view_menu = menu.addMenu("&View")
        for step in WORKFLOW:
            view_menu.addAction(self._action(TITLES[step], lambda _=False, s=step: self.go_to(s), SHORTCUTS[step]))
        view_menu.addSeparator()
        view_menu.addActions([self.act["fit"], self.act["dark"], self.act["units"]])
        panels = view_menu.addMenu("&Panels")
        for dock in self.docks.values():
            panels.addAction(dock.toggleViewAction())
        chat_menu = menu.addMenu("&Chat")
        chat_menu.addActions([self.act["chat"], self.act["new_chat"]])
        chat_menu.addSeparator()
        chat_menu.addActions([self.act["local_ai"], self.act["copy_feedback"]])
        tools_menu = menu.addMenu("&Tools")
        tools_menu.addActions([self.act[k] for k in ("generate", "run", "stop")])
        tools_menu.addSeparator()
        tools_menu.addAction(self.act["project_report"])
        tools_menu.addAction(self.act["validation"])
        tools_menu.addAction(self.act["gases"])
        tools_menu.addAction(self.act["assistant"])
        tools_menu.addAction(self.act["local_ai"])
        tools_menu.addAction(self.act["connector"])
        tools_menu.addSeparator()
        tools_menu.addAction(self.act["preferences"])
        help_menu = menu.addMenu("&Help")
        help_menu.addActions([self.act[k] for k in ("guide", "manual", "devguide", "report")])
        help_menu.addSeparator()
        help_menu.addActions([self.act["diagnostics"], self.act["licences"], self.act["about"]])

        toolbar = self.addToolBar("Main")
        toolbar.setObjectName("toolbar_main")
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(20, 20))
        toolbar.addAction(self.act["chat"])
        toolbar.addSeparator()
        toolbar.addActions([self.act[k] for k in ("new", "open", "save")])
        toolbar.addSeparator()
        # Toolbar Undo/Redo keep short fixed labels; the Edit menu shows what will be undone
        # ("Undo change Throat diameter"), which would make toolbar buttons grow and jump.
        self.icon_actions = {self.act[k]: name for k, name in (
            ("new", "new"), ("open", "open"), ("save", "save"), ("undo", "undo"), ("redo", "redo"),
            ("generate", "mesh"), ("run", "run"), ("stop", "stop"), ("fit", "fit"), ("dark", "theme"), ("chat", "chat"),
            ("import", "import"))}
        for key, slot, signal in (("undo", self.undo.undo, self.undo.canUndoChanged),
                                  ("redo", self.undo.redo, self.undo.canRedoChanged)):
            short = QAction(key.capitalize(), self, enabled=False)
            short.setToolTip(f"{key.capitalize()} the last input change ({self.act[key].shortcut().toString()})")
            short.triggered.connect(slot)
            signal.connect(short.setEnabled)
            toolbar.addAction(short)
            self.icon_actions[short] = key
        toolbar.addSeparator()
        toolbar.addActions([self.act[k] for k in ("generate", "run", "stop")])
        toolbar.addSeparator()
        toolbar.addActions([self.act["fit"], self.act["dark"]])
        self.update_recent_menu()

    def update_icons(self):
        """Give every tool bar action its icon in the colours of the current theme."""
        for action, name in self.icon_actions.items():
            action.setIcon(icon(name))

    # ================================================================================== state helpers

    def templates(self):
        cases, problems = find_cases()
        for name, problem in problems.items():
            self.log(f"Template {name} is broken: {problem}", "error")
        return cases

    def log(self, text, level="info"):
        mark = {"info": "", "warning": "WARNING: ", "error": "ERROR: "}[level]
        self.messages.appendPlainText(f"{mark}{text}")
        import logging
        getattr(logging.getLogger("aeroflowsim"), level if level != "info" else "info")(text)   # also the log file

    def show_properties(self, title, rows):
        self.properties_title.setText(f"<b>{title}</b>")
        self.properties.set_rows(rows)
        self.docks["properties"].raise_()

    def update_title(self, *_):
        if self.project is None:
            self.setWindowTitle("AeroFlowSim")
            return
        star = "*" if self.unsaved() else ""
        self.setWindowTitle(f"{self.project.name}{star} - {self.project.case.title} - AeroFlowSim")

    def unsaved(self) -> bool:
        return self.project is not None and (self.project.dirty or not self.undo.isClean())

    def refresh_status(self):
        if self.project is None:
            return
        statuses = self.project.statuses()
        self.strip.set_statuses(statuses)
        busy = self.runner.busy
        self.act["generate"].setEnabled(not busy)
        self.act["run"].setEnabled(not busy and self.project.case.has_solver)
        self.act["stop"].setEnabled(busy)

    def refresh_all(self):
        self.update_hidden_inputs()
        self.refresh_status()
        self.update_title()
        if self.current_step:
            self.pages[self.current_step].refresh()
        self.update_checks()                     # after the page: the geometry checks use its replayed geometry

    def geometry_checks(self):
        """Validity checks of the workspace geometry (before meshing), or [] for templates without one."""
        from aeroflowsim.checks import run_geometry_checks
        built = self.pages["geometry"].model_built
        if self.project is None or built is None:
            return []
        case = self.project.case
        try:
            make = case.workspace_settings_3d if getattr(built, "dimension", 2) == 3 else case.workspace_settings
            settings = make(self.project.params_for(("geometry", "mesh")), built)
        except (ValueError, AttributeError):
            settings = None
        return run_geometry_checks(built, settings)

    def setup_checks(self):
        """Checks of the current inputs with the current mesh (before a run), e.g. an angle of attack on an
        axisymmetric mesh; [] while there is no 2D mesh or an input is being typed."""
        from aeroflowsim.checks import run_setup_checks
        if self.project is None or not is_face_mesh(self.mesh):
            return []
        try:
            params = self.project.params_for(("setup",))
        except ValueError:
            return []
        return run_setup_checks(self.project.case, params, self.mesh)

    def update_checks(self):
        sections = []
        geometry = self.geometry_checks()
        if geometry:
            sections.append(("Geometry", geometry))
        if self.mesh is not None and self.project is not None:
            note = "" if self.project.status("mesh") == "ok" else " (out of date)"
            sections.append((f"Mesh{note}", self.mesh_checks))
        setup = self.setup_checks()
        if setup:
            sections.append(("Setup", setup))
        if self.results is not None and self.project is not None:
            note = "" if self.project.status("results") == "ok" else " (out of date)"
            sections.append((f"Results{note}", self.results.get("checks", [])))
        self.checks.set_sections(sections, self.units)

    # ================================================================================== navigation

    def show_welcome(self):
        self.current_step = None
        self.checks.set_sections([])             # nothing from a closed project stays on screen
        self.properties_title.setText("")
        self.properties.set_rows([])
        self.docks["inputs"].setWindowTitle("Inputs")
        self.stack.setCurrentWidget(self.pages["welcome"])
        self.pages["welcome"].refresh()
        self.strip.setVisible(False)
        for key in ("save", "save_as", "duplicate", "folder", "close", "reset", "generate", "run", "stop"):
            self.act[key].setEnabled(False)
        self.update_title()

    def go_to(self, step):
        if self.project is None or self.strip.chips[step].status == "disabled":
            return
        self.current_step = step
        self.stack.setCurrentWidget(self.pages[step])
        self.inputs.setCurrentWidget(self.panels[PANEL_FOR_STEP[step]])
        self.docks["inputs"].setWindowTitle(f"Inputs - {TITLES[PANEL_FOR_STEP[step]]}")
        self.strip.set_current(step)
        self.pages[step].refresh()

    def fit_view(self):
        page = self.pages.get(self.current_step)
        view = page.view3d if getattr(page, "is_3d", False) else getattr(page, "view", None)
        if hasattr(view, "fit"):
            view.fit()

    def set_dark(self, dark, save=True):
        self.dark = dark
        apply_theme(dark)
        self.update_icons()
        for page in self.pages.values():
            if hasattr(page, "update_icons"):
                page.update_icons()
            if hasattr(page, "set_dark"):        # pages with several views (Results) handle their own
                page.set_dark(dark)
                continue
            for view in (getattr(page, "view", None), getattr(page, "flow_view", None)):
                if hasattr(view, "set_dark"):
                    view.set_dark(dark)
        if save:
            self.settings.setValue("theme", "dark" if dark else "light")
        self.redraw_for_theme()
        if getattr(self, "chat_page", None) is not None:
            self.chat_page.rebuild()             # card colours belong to the theme

    def redraw_for_theme(self):
        """Things that carry colours inside their content (plots, check list, Details, card) are
        drawn again; everything else follows the new style sheet by itself."""
        for panel in self.panels.values():
            panel.restyle()
        self.update_checks()
        results = self.pages["results"]
        results._shown = None                  # re-create its plots with the new matplotlib colours
        results.card.restyle()
        self.pages["mesh"]._shown = None if not is_face_mesh(self.mesh) else self.pages["mesh"]._shown
        self.pages["run"].redraw()
        if self.current_step:
            self.pages[self.current_step].refresh()

    # ================================================================================== projects

    def recent_projects(self):
        recent = self.settings.value("recent", []) or []
        recent = [recent] if isinstance(recent, str) else list(recent)
        return [p for p in recent if is_project(p)]

    def add_recent(self, folder):
        recent = [str(folder)] + [p for p in self.recent_projects() if Path(p) != Path(folder)]
        self.settings.setValue("recent", recent[:MAX_RECENT])
        self.update_recent_menu()

    def update_recent_menu(self):
        self.recent_menu.clear()
        for path in self.recent_projects():
            self.recent_menu.addAction(Path(path).name, lambda p=path: self.open_project(p))
        self.recent_menu.setEnabled(bool(self.recent_projects()))

    def new_project(self, template=None):
        if not self.maybe_save():
            return
        dialog = ProjectPlaceDialog("New project", parent=self, templates=self.templates(), template=template)
        if not dialog.exec():
            return
        try:
            project = Project.create(dialog.template(), dialog.folder)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "New project", str(error))
            return
        self.load_project(project)

    def create_from_template(self, template):
        """Start page double-click: a new project from this template at once, named "My <template>"
        (numbered if that exists) in the default projects folder."""
        if not template or not self.maybe_save():
            return
        case = self.templates().get(template)
        if case is None:
            return
        folder, n = folder_for(f"My {case.title}"), 2
        while folder.exists():
            folder = folder_for(f"My {case.title} {n}")
            n += 1
        try:
            project = Project.create(template, folder)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "New project", str(error))
            return
        self.log(f"New project {folder.name} from the template '{case.title}'")
        self.load_project(project)

    def open_project(self, folder=None):
        if not self.maybe_save():
            return
        if folder is None:
            start = str(default_projects_dir() if default_projects_dir().is_dir() else Path.home())
            folder = QFileDialog.getExistingDirectory(self, f"Open a project folder (*{SUFFIX})", start)
            if not folder:
                return
        try:
            project = Project.open(folder)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "Open project", str(error))
            return
        self.load_project(project)

    def load_project(self, project):
        """Show a project: panels, mesh, results, statuses."""
        self.close_project(ask=False)
        self.project = project
        self.undo.clear()
        self.build_panels()
        self.mesh = self.results = None
        self.mesh_checks = []
        self.pages["run"].reset()                # no progress text left from another project
        try:
            self.mesh = project.load_mesh()
            if self.mesh is not None:
                self.mesh_checks = run_mesh_checks(project.case, project.params_for(("geometry", "mesh")), self.mesh)
        except (ValueError, OSError) as error:
            self.log(f"The saved mesh could not be read: {error}", "warning")
        for panel in self.panels.values():
            panel.refresh_boundaries()           # the boundary table lists the patches of the loaded mesh
        try:
            self.results = project.load_results()
            if self.results is not None and self.mesh is None and "mesh1d" in self.results:
                self.mesh = self.results["mesh1d"]
        except (ValueError, OSError, KeyError) as error:
            self.log(f"The saved results could not be read: {error}", "warning")
        if self.results is not None:
            self.results["run_s"] = (project.steps.get("run") or {}).get("run_s")
            self.pages["run"].show_history(self.results["result"], self.results["params"].get("tol"))
        self.add_recent(project.folder)
        self.strip.setVisible(True)
        for key in ("save", "save_as", "duplicate", "folder", "close", "reset"):
            self.act[key].setEnabled(True)
        self.log(f"Opened {project.folder}")
        for warning in project.warnings:
            self.log(warning, "warning")
        if project.warnings:
            QMessageBox.information(self, "Project opened", "\n\n".join(project.warnings))
        self.go_to("geometry")
        self.refresh_all()
        self.pages["geometry"].refresh()
        if self.chat_page is not None:
            self.chat_page.project_changed()     # one chat = one project: the chat follows

    def reload_project_results(self):
        """Read the project's mesh and result again (after a snapshot was restored) and refresh every page."""
        project = self.project
        try:
            self.mesh = project.load_mesh()
            self.results = project.load_results()
        except (ValueError, OSError, KeyError) as error:
            self.log(f"The restored result could not be read: {error}", "warning")
            return
        if self.results is not None:
            self.results["run_s"] = (project.steps.get("run") or {}).get("run_s")
            self.pages["run"].show_history(self.results["result"], self.results["params"].get("tol"))
        self.refresh_all()

    def boundary_tag_rows(self, name, text):
        """The rows of the boundary-type table of a tag_map input (the template reads its mesh file)."""
        module = self.project.case.module
        if not hasattr(module, "boundary_tags"):
            raise ValueError("This template has no mesh file whose boundary names could be listed.")
        params = self.project.resolved_values()            # (file names made absolute; the map text may be unfinished)
        return module.boundary_tags(params, text)

    def build_panels(self):
        """The input panels of the open project (one per input step), in the chosen display units."""
        self.remove_panels()
        for step in INPUT_STEPS:
            panel = InputPanel(PanelModel(self.project.case.parameters(), step, self.units), self.project.values,
                               file_handler=lambda name, path: self.project.import_file(path),
                               gas_handler=ProjectGases(self), boundary_handler=ProjectBoundaries(self),
                               tag_handler=self.boundary_tag_rows)
            panel.value_changed.connect(self.on_panel_edit)
            self.panels[step] = panel
            self.inputs.addWidget(panel)
        self.update_hidden_inputs()

    def update_hidden_inputs(self):
        """Hide the inputs the template does not use with the current mesh (e.g. the free stream of a 3D nozzle)."""
        from aeroflowsim.case import get_hidden_inputs
        if self.project is None:
            return
        hidden = get_hidden_inputs(self.project.case, self.project.values, self.mesh)
        for panel in self.panels.values():
            panel.set_hidden(hidden)

    def remove_panels(self):
        for panel in self.panels.values():
            self.inputs.removeWidget(panel)
            panel.hide()
            panel.setParent(None)
            panel.deleteLater()
        self.panels = {}

    # ---- units -----------------------------------------------------------------------------------

    def load_units(self) -> UnitPreferences:
        prefs = UnitPreferences()
        for quantity in QUANTITIES:
            name = self.settings.value(f"units/{quantity}")
            if name:
                try:
                    prefs.set(quantity, name)
                except ValueError:
                    pass                          # an unknown unit in old settings: keep the default
        return prefs

    def set_units(self, prefs: UnitPreferences, save=True):
        """Show and type numbers in these units: panels are rebuilt, pages redrawn (values stay SI)."""
        from aeroflowsim.gui import geometry_logic
        self.units = prefs
        geometry_logic.set_length_unit(prefs.unit_for("m"))   # the geometry dialogs too (2D and 3D)
        if save:
            for quantity, name in prefs.as_dict().items():
                self.settings.setValue(f"units/{quantity}", name)
        if self.project is not None:
            self.build_panels()
            if self.current_step:
                self.inputs.setCurrentWidget(self.panels[PANEL_FOR_STEP[self.current_step]])
            self.pages["results"]._shown = None     # refill tables and plots in the new units
            self.refresh_all()
        if getattr(self, "chat_page", None) is not None:
            self.chat_page.rebuild()             # numbers in the cards in the new units
        self.log("Units: " + ", ".join(f"{q} {n}" for q, n in prefs.as_dict().items()))

    def choose_units(self):
        dialog = UnitsDialog(self.units, self)
        if dialog.exec():
            self.set_units(dialog.preferences())

    def close_project(self, ask=True):
        if self.project is None:
            return True
        if ask and not self.maybe_save():
            return False
        if self.runner.busy:
            self.runner.cancel()
        self.remove_panels()
        self.project = self.mesh = self.results = None
        self.undo.clear()
        self.show_welcome()
        if self.chat_page is not None:
            self.chat_page.project_changed()
        return True

    def maybe_save(self) -> bool:
        """Ask to save unsaved input changes. False = the user cancelled."""
        if not self.unsaved():
            return True
        answer = QMessageBox.question(self, "Unsaved changes", f"Save the changes to {self.project.name}?",
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if answer == QMessageBox.Cancel:
            return False
        if answer == QMessageBox.Save:
            self.save()
        return True

    def save(self):
        if self.project is None:
            return
        self.project.save()
        self.undo.setClean()
        self.update_title()
        self.strip.show_message(f"Saved {self.project.modified[11:16]}")

    def _ask_place(self, title):
        dialog = ProjectPlaceDialog(title, name=f"{self.project.name} copy", parent=self)
        dialog.location.setText(str(self.project.folder.parent))
        return dialog.folder if dialog.exec() else None

    def save_as(self):
        folder = self._ask_place("Save project as")
        if folder:
            self.project.save_as(folder)
            self.undo.setClean()
            self.add_recent(folder)
            self.update_title()
            self.log(f"Saved as {folder}")

    def duplicate(self):
        folder = self._ask_place("Duplicate project")
        if not folder:
            return
        copy = self.project.duplicate(folder)
        self.add_recent(folder)
        self.log(f"Duplicated to {folder}")
        if QMessageBox.question(self, "Duplicate", f"Open the copy {copy.name} now?") == QMessageBox.Yes:
            self.open_project(str(folder))

    def show_preferences(self):
        """Tools > Preferences: solver CPU threads (a setting of this computer; applies from the next run)."""
        from aeroflowsim.gui.preferences_dialog import THREADS_KEY, PreferencesDialog
        dialog = PreferencesDialog(threads_setting(self.settings), self)
        if dialog.exec():
            n = dialog.threads()
            self.settings.setValue(THREADS_KEY, n)
            self.log(f"Preferences: solver threads {n if n else 'default'} (from the next run).")

    def show_assistant_settings(self):
        """Tools > Assistant settings: turn the optional assistant on or off (the Setup panel follows)."""
        from aeroflowsim.gui.assistant_settings import AssistantSettingsDialog
        dialog = AssistantSettingsDialog(self.settings, self)
        if dialog.exec():
            self.pages["setup"].assistant.refresh()

    def show_connector(self):
        """Tools > Use with AI assistants: allow the AI connector, copy the client snippets, test the server."""
        from aeroflowsim.gui.connector_page import ConnectorDialog
        ConnectorDialog(self).exec()

    def show_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project.folder)))

    def import_old_settings(self):
        files = old_settings_files()
        if not files:
            QMessageBox.information(self, "Import old settings", "No old settings files were found.")
            return
        labels = [f"{f.parents[1].name} / {f.stem}" for f in files]
        label, ok = QInputDialog.getItem(self, "Import old settings", "Settings file to turn into a project:",
                                         labels, 0, False)
        if not ok or not self.maybe_save():
            return
        source = files[labels.index(label)]
        folder = folder_for(f"{source.parents[1].name} {source.stem}")
        n = 2
        while folder.exists():
            folder = folder_for(f"{source.parents[1].name} {source.stem} {n}")
            n += 1
        try:
            project = Project.from_old_settings(source, folder)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "Import old settings", str(error))
            return
        self.log(f"Imported {source} as {folder} (the old file is unchanged)")
        self.load_project(project)

    # ================================================================================== inputs and undo

    def on_panel_edit(self, name, value):
        """Slot: the user changed an input in a panel -> an undoable command."""
        old = self.project.values.get(name)
        label = next((p.label for p in self.project.case.parameters() if p.name == name), name)
        self.undo.push(SetInputs(self, {name: (old, value)}, f"change {label}"))

    def set_inputs(self, values, text):
        """Change several inputs as one undoable step (e.g. an applied suggestion)."""
        changes = {k: (self.project.values.get(k), v) for k, v in values.items() if self.project.values.get(k) != v}
        if changes:
            self.undo.push(SetInputs(self, changes, text))

    def reset_inputs(self):
        if self.project is None:
            return
        base = defaults(self.project.case.parameters())
        changes = {k: (self.project.values[k], v) for k, v in base.items() if self.project.values.get(k) != v}
        for p in self.project.case.parameters():        # keep the project's own copies of default files
            if p.type == "file":
                changes.pop(p.name, None)
        if changes:
            self.undo.push(SetInputs(self, changes, "reset inputs to defaults"))

    def apply_values(self, values):
        """Put values into the project and every panel (used by undo/redo commands)."""
        for name, value in values.items():
            self.project.set_value(name, value)
        for panel in self.panels.values():
            panel.set_values(values)
            panel.refresh_boundaries()           # their defaults follow inputs such as p0 and the free stream
        steps = {p.step for p in self.project.case.parameters() if p.name in values}
        if "geometry" in steps:
            self.geometry_timer.start()
        if steps & {"geometry", "mesh"}:
            self.auto_mesh_note = ""
            self.auto_mesh_timer.start()
        self.refresh_all()

    def edit_geometry(self, document, text):
        """Slot of the geometry workspace: a new history -> an undoable command."""
        old = self.project.geometry_document()
        if document.to_dict()["operations"] != old.to_dict()["operations"] or document.blocking != old.blocking or                 document.axisymmetric != old.axisymmetric:
            self.undo.push(SetGeometry(self, old, document, text))

    def apply_geometry(self, document):
        """Use a geometry history (called by undo/redo commands)."""
        self.project.set_geometry_document(document)
        self.auto_mesh_note = ""
        self.auto_mesh_timer.start()
        self.refresh_all()
        if self.current_step != "geometry":
            self.pages["geometry"].refresh()

    # ================================================================================== jobs

    def maybe_auto_mesh(self):
        """Rebuild an out-of-date mesh by itself when it is small (as the old GUI did)."""
        project = self.project
        if project is None or self.runner.busy or self.mesh is None or project.status("mesh") != "outdated":
            return
        try:
            params = project.params_for(("geometry", "mesh"))
        except ValueError:
            return
        if project.edited_geometry is None:
            estimate = estimated_cells(project.case, params)
        else:                                    # an edited geometry: estimate from the workspace drawing
            from aeroflowsim.workspace_mesh import estimate_cells
            built = self.pages["geometry"].model_built
            try:
                if getattr(built, "dimension", 2) == 3:
                    from aeroflowsim.workspace_mesh3d import estimate_cells_3d
                    estimate = estimate_cells_3d(built, project.case.workspace_settings_3d(params, built))
                else:
                    estimate = estimate_cells(built, project.case.workspace_settings(params, built))
            except (ValueError, AttributeError):
                return
        if auto_rebuild(estimate):
            self.generate_mesh(auto=True)
        else:
            self.auto_mesh_note = (f"It would have about {estimate:,} cells: press Generate mesh "
                                   "(automatic rebuilding only below 50,000 cells).")
            self.refresh_all()

    def generate_mesh(self, auto=False):
        project = self.project
        if project is None or self.runner.busy:
            return
        try:
            params = project.params_for(("geometry", "mesh"))
        except ValueError as error:
            self.run_after_mesh = False
            if not auto:
                QMessageBox.warning(self, "Cannot mesh yet", str(error))
            return
        missing = [name for name in project.case.requires if not module_available(name)]
        if missing:
            QMessageBox.warning(self, "Missing package", f"This template needs {', '.join(missing)}. Install it with: "
                                f"{install_hint(missing[0])}")
            return
        self.pending = ("mesh", project.fingerprint("mesh"), params)
        edited = project.edited_geometry
        self.runner.submit(Job("mesh", str(project.case.folder), params, str(project.mesh_dir),
                               geometry=None if edited is None else edited.to_dict(), folder=str(project.folder)))
        self.strip.set_busy("mesh", None, "meshing")
        self.log(("Automatic re-mesh" if auto else "Meshing") + f" ({project.case.title})")
        self.refresh_all()

    def continuation(self):
        """(run.npz, iterations done) when Run carries on from the current result (same mesh), else (None, 0)."""
        if (self.project is None or self.results is None or not is_face_mesh(self.mesh)
                or self.project.status("mesh") != "ok"):
            return None, 0
        return self.project.continuation(self.mesh, self.results)

    def run_from_scratch(self):
        """Start the run again from iteration 1 (the Initial solution input), after asking."""
        project = self.project
        if project is None or self.runner.busy or not project.case.has_solver:
            return
        _path, done = self.continuation()
        if done and QMessageBox.question(
                self, "Start from scratch",
                f"Start again from iteration 1 with the Initial solution ({project.values.get('initialisation', '')})?\n\n"
                f"The current solution ({done:,} iterations) is replaced when the new run is saved; until then it "
                "stays as it is.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.run_fresh = True
        self.run_case()

    def run_case(self, *_):
        project = self.project
        if project is None or self.runner.busy or not project.case.has_solver:
            return
        problems = project.problems()
        if problems:
            labels = {p.name: (p.label, p.step) for p in project.case.parameters()}
            text = "\n".join(f"- {labels[k][0]}: {msg}" for k, msg in problems.items())
            QMessageBox.warning(self, "Inputs to fix", f"Please fix these inputs first:\n{text}")
            self.go_to(labels[next(iter(problems))][1])
            self.run_fresh = False
            return
        if self.mesh is None or project.status("mesh") != "ok":
            self.run_after_mesh = True
            self.go_to("run")
            self.generate_mesh()
            return
        self.start_run()

    def start_run(self):
        project = self.project
        params = project.params()
        errors = [c for c in self.setup_checks() if c.level == "error"]
        fresh, self.run_fresh = self.run_fresh, False
        if errors:                               # e.g. an angle of attack on an axisymmetric mesh
            QMessageBox.warning(self, "Cannot run this setup", "\n\n".join(c.text(self.units) for c in errors))
            self.log(" ".join(f"{c.name}: {c.message}" for c in errors), "error")
            self.go_to("setup")
            self.refresh_all()
            return
        restart, done = (None, 0) if fresh else self.continuation()
        if done and done >= params.get("max_iter", done + 1):
            QMessageBox.information(self, "Maximum iterations reached",
                                    f"The run already has {done:,} iterations, and Maximum iterations is "
                                    f"{params['max_iter']:,} (counted over the whole run). Raise Maximum iterations "
                                    "(Setup step, Numerics) to continue it, or press Start from scratch.")
            self.go_to("setup")
            return
        mesh = str(project.mesh_dir / "mesh.npz") if is_face_mesh(self.mesh) else self.mesh
        extras = project.run_extras(self.mesh, fresh=fresh or restart is not None) if is_face_mesh(self.mesh) else None
        self.pending = ("run", project.fingerprint("run"), params)
        self.runner.submit(Job("run", str(project.case.folder), params, str(project.results_dir), mesh=mesh,
                               restart=None if restart is None else str(restart), extras=extras,
                               threads=threads_setting(self.settings) or None))
        self.pages["run"].start(self.results["result"] if restart is not None else None)
        self.strip.set_busy("run", 0.0, "starting")
        if restart is not None:
            self.log(f"Run continued from iteration {done + 1:,} ({project.case.title})")
        elif extras and extras.get("interpolate") is not None:
            self.log(f"Run started from the previous solution interpolated onto the new mesh ({project.case.title}); "
                     "press Start from scratch to begin from the Initial solution instead")
        else:
            reason = " (start from scratch)" if fresh else ""
            patches = len((extras or {}).get("init_patches") or [])
            extra = f" with {patches} patch region(s)" if patches else ""
            self.log(f"Run started from the initial solution{extra}{reason} ({project.case.title})")
        from aeroflowsim.euler.setup import numerics_note
        note = numerics_note(params, self.mesh if self.mesh is not None and hasattr(self.mesh, "cell_types") else None)
        if note:
            self.log(note)
        self.go_to("run")
        self.refresh_all()

    def cancel_job(self):
        if self.runner.busy:
            self.run_after_mesh = False
            self.run_fresh = False
            self.runner.cancel()

    def on_job_updated(self, task):
        if task.job.kind == "run" and task.iterations:
            fraction = progress_fraction(task.job.params, task.iterations[-1], task.residuals[-1])
            self.strip.set_busy("run", fraction, f"{100 * fraction:.0f}%")
        self.pages["run"].show_task(task)

    def on_job_ended(self, task):
        kind, fingerprint, params = self.pending or (task.job.kind, None, task.job.params)
        self.pending = None
        self.strip.set_idle()
        project = self.project
        if project is None:
            return
        seconds = f"{task.elapsed_s:.2f} s"
        if task.status == "finished" and kind == "mesh":
            payload = task.payload
            mesh = Mesh.load(payload["mesh_path"]) if "mesh_path" in payload else payload["mesh"]
            project.record_mesh(mesh, {"build_s": round(payload.get("build_s", 0.0), 3)}, fingerprint=fingerprint)
            self.undo.setClean()                  # making a mesh saves the project (see project.py)
            self.mesh = mesh
            self.update_hidden_inputs()
            for panel in self.panels.values():
                panel.refresh_boundaries()       # the table lists the patches of the new mesh
            self.mesh_checks = run_mesh_checks(project.case, params, mesh)
            self.log(f"Mesh ready: {mesh.n_cells:,} cells in {seconds}")
            errors = [c for c in self.mesh_checks if c.level == "error"]
            for check in errors:
                self.log(f"{check.name}: {check.message}", "error")
            if self.run_after_mesh:
                self.run_after_mesh = False
                if errors:
                    self.run_fresh = False
                    QMessageBox.warning(self, "Mesh check failed", "The mesh has an error-level check; the solver "
                                        "will not run. See Validity checks.")
                else:
                    self.refresh_all()
                    self.start_run()
                    return
        elif task.status == "finished" and kind == "run":
            payload = dict(task.payload)
            project.record_run(payload, self.mesh, fingerprint=fingerprint)
            self.undo.setClean()
            self.results = payload
            result = payload["result"]
            done = "converged" if result.converged else "finished, NOT converged"
            if (getattr(result, "info", None) or {}).get("status") == "stopped":
                done = "stopped by you (NOT converged; the flow of that moment is kept and can be continued)"
            self.log(f"Run {done}: {result.iterations:,} iterations, {payload.get('run_s', 0):.3g} s")
            self.pages["run"].show_task(task, force=True)
            self.refresh_all()
            self.go_to("results")
            return
        elif task.status == "stopped":
            self.log(f"Run stopped by you after {seconds}: no new results.")
        elif task.status == "cancelled":
            self.run_after_mesh = False
            self.log(f"{kind.capitalize()} cancelled after {seconds}.")
        elif task.status == "failed":
            self.run_after_mesh = False
            project.record_failure(kind, task.error, fingerprint=fingerprint)
            self.undo.setClean()
            self.log(f"{kind.capitalize()} failed: {task.error}", "error")
            if task.details:
                self.messages.appendPlainText(task.details)
        self.refresh_all()
        self.auto_mesh_timer.start()             # inputs may have changed while the job ran

    # ================================================================================== tools and help

    def show_gas_library(self):
        GasLibraryDialog(self, self.units).exec()
        for panel in self.panels.values():          # a new custom gas appears in the dropdowns at once
            panel.set_values({})

    def open_example(self, folder):
        """Open a COPY of an example project (in the projects folder), so the shipped example stays as it is."""
        from aeroflowsim.examples import copy_example
        try:
            target = copy_example(folder)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Example", str(error))
            return
        self.open_project(str(target))

    def copy_diagnostics(self):
        from PySide6.QtGui import QGuiApplication
        from aeroflowsim.diagnostics import diagnostic_text
        text = diagnostic_text(self.devicePixelRatioF())
        QGuiApplication.clipboard().setText(text)
        self.log("Diagnostic information copied to the clipboard (paste it into a bug report)")
        return text

    def make_report(self):
        """Write the HTML and PDF report of the project (in the user's display units) and offer to open it."""
        from aeroflowsim.post.report import write_report
        if self.project is None:
            return
        if self.results is None:
            QMessageBox.information(self, "Project report", "Run the project first: the report describes its result.")
            return
        if self.maybe_unsaved_report():
            self.save()
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            paths = write_report(self.project, prefs=self.units)
        except (ValueError, OSError) as error:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Project report", f"The report could not be written: {error}")
            return
        QApplication.restoreOverrideCursor()
        self.log("Report written: " + ", ".join(str(p) for p in paths))
        text = "The report was written to\n" + "\n".join(map(str, paths)) + "\n\nOpen the HTML report?"
        if QMessageBox.question(self, "Project report", text) == QMessageBox.Yes:
            self.open_local(paths[0])

    def maybe_unsaved_report(self) -> bool:
        """True if the project has unsaved post-processing settings (the report reads the saved project)."""
        return bool(self.project is not None and self.project.dirty)

    def run_validation(self):
        if not app_info.VALIDATION_SCRIPT.is_file():
            QMessageBox.information(self, "Validation", "The validation suite is only in a full source checkout.")
            return
        if getattr(self, "validation", None) is not None:
            return
        self.validation = QProcess(self)
        self.validation.setWorkingDirectory(str(app_info.VALIDATION_SCRIPT.parents[1]))
        self.validation.setProcessChannelMode(QProcess.MergedChannels)
        self.validation.readyReadStandardOutput.connect(
            lambda: self.messages.appendPlainText(bytes(self.validation.readAllStandardOutput()).decode(errors="replace").rstrip()))
        self.validation.finished.connect(self._validation_done)
        self.log("Validation suite started (this takes a few minutes; you can keep working).")
        self.validation.start(sys.executable, [str(app_info.VALIDATION_SCRIPT)])

    def _validation_done(self, code, _status):
        self.validation = None
        self.log(f"Validation suite finished (exit code {code}).", "info" if code == 0 else "error")
        if QMessageBox.question(self, "Validation", "Validation finished. Open the report?") == QMessageBox.Yes:
            self.open_local(app_info.VALIDATION_REPORT)

    # ================================================================================== chat

    def chat_mode(self) -> bool:
        return self.chat_page is not None and self.modes.currentWidget() is self.chat_page

    def set_chat_mode(self, on, save=True):
        """Switch between the Chat and the Workbench. Both show the same project; the panels (docks) and the workflow
        strip belong to the workbench and are hidden in the chat."""
        if on == self.chat_mode():
            self.act["chat"].setChecked(on)
            return
        if on:
            if self.chat_page is None:
                from aeroflowsim.gui.chat_window import ChatPage
                self.chat_page = ChatPage(self)
                self.modes.addWidget(self.chat_page)
            self._workbench_state = self.saveState()
            self.dock_visible = {k: d.isVisible() for k, d in self.docks.items()}
            for dock in self.docks.values():
                dock.hide()
            self.modes.setCurrentWidget(self.chat_page)
            self.chat_page.shown()
        else:
            self.modes.setCurrentIndex(0)
            for key, dock in self.docks.items():
                dock.setVisible(self.dock_visible.get(key, True))
            if self.project is not None:
                self.refresh_all()
        self.act["chat"].setChecked(on)
        self.act["fit"].setEnabled(not on)
        if save:
            self.settings.setValue("mode", "chat" if on else "workbench")

    def new_chat(self, text=""):
        self.set_chat_mode(True)
        self.chat_page.new_chat(text)

    def show_local_ai(self):
        """Tools > Set up local AI (imports the assistant package only now)."""
        from aeroflowsim.gui.local_ai_dialog import LocalAIDialog
        dialog = LocalAIDialog(self.settings, self)
        if dialog.exec():
            if self.chat_page is not None:
                self.chat_page.choose_brain()
            self.log(f"Chat brain: {dialog.use_button.text().replace('Use ', '')}"
                     + (f" ({dialog.chosen_model()})" if dialog.chosen() else ""))
            for page in self.pages.values():          # the Setup step's assistant panel reads the same settings
                panel = getattr(page, "assistant", None)
                if panel is not None and hasattr(panel, "refresh"):
                    panel.refresh()

    def copy_feedback(self):
        from PySide6.QtWidgets import QApplication
        from aeroflowsim.chat.store import feedback_text
        if self.project is None:
            QMessageBox.information(self, "Copy feedback", "Open a chat (project) first.")
            return
        text = feedback_text(self.project.folder)
        if not text:
            QMessageBox.information(self, "Copy feedback", "There is no feedback in this chat yet (the Useful / Not "
                                    "useful buttons under results).")
            return
        QApplication.clipboard().setText(text)
        self.log("Chat feedback copied to the clipboard (nothing was sent).")

    def open_local(self, path):
        """Open a local document with the system's viewer (no network)."""
        if Path(path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            QMessageBox.information(self, "Not found", f"{path} is not available in this installation.")

    def about(self):
        box = QMessageBox(self)
        box.setWindowTitle("About AeroFlowSim")
        box.setIconPixmap(QIcon(str(app_info.ICON)).pixmap(96, 96))
        box.setText(app_info.about_html())
        box.exec()

    # ================================================================================== closing

    def closeEvent(self, event):
        if not self.maybe_save():
            event.ignore()
            return
        self.settings.setValue("window_state", self.saveState() if self.chat_page is None or
                               self.modes.currentWidget() is not self.chat_page else self._workbench_state)
        self.settings.setValue("mode", "chat" if self.chat_mode() else "workbench")
        self.geometry_timer.stop()          # no delayed redraw after the views are closed
        self.auto_mesh_timer.stop()
        self.runner.shutdown()
        for page in self.pages.values():
            for view in (getattr(page, "view", None), getattr(page, "flow_view", None), getattr(page, "grid", None),
                         getattr(page, "view3d", None)):
                if hasattr(view, "close_view"):
                    view.close_view()
                elif hasattr(view, "close_views"):
                    view.close_views()
        super().closeEvent(event)
