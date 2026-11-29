# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Geometry step of a 3D template: the 3D geometry workspace (bodies, STEP/IGES import, booleans, enclosure, face
names, refinement regions), shown by the Geometry step (gui/steps/geometry.py) for templates with
workspace_settings_3d.

    tool bar        Select / Box select, Bodies (box, cylinder, sphere, cone, revolve, extrude), Import STEP/IGES,
                    Edit (transform, boolean, fluid/solid, delete), Enclosure, Name boundary, Refinement;
                    Hide, Isolate, Show all; Section plane (axis and position)
    view            gui/geometry3d_view.py: click a face (Shift / Ctrl adds), drag a box in Box mode, right-click menu
    History tab     the operations in order: click one to change its settings, suppress or delete it
    Boundaries tab  the boundary names of the faces (mesh patches): accept suggestions, rename, change the type,
                    prism layers on / off
    Dimensions tab  bodies, volumes, areas and the size of the geometry
Every change makes a new history, which the window puts on the undo stack (Edit > Undo). Hide / isolate and the
section plane only change the view (they are not undone). The decisions are in gui/geometry_logic.py (no Qt).
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QSpinBox, QFileDialog, QGridLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPushButton, QScrollArea, QSlider, QSplitter, QTabWidget, QToolBar,
                               QToolButton, QVBoxLayout, QWidget, QHBoxLayout)

from aeroflowsim.geometry_model import replay
from aeroflowsim.geometry_model.boundaries import BOUNDARY_TYPES
from aeroflowsim.geometry_model.operations3d import TEMPLATE_TYPES_3D, ImportSolid
from aeroflowsim.gui import blocking_logic as blocks
from aeroflowsim.gui import geometry_logic as logic
from aeroflowsim.gui.geometry3d_view import Geometry3DView
from aeroflowsim.gui.geometry_forms import OperationDialog, OperationForm
from aeroflowsim.gui.icons import icon
from aeroflowsim.gui.widgets import Banner, ValueTable

IMPORT_FILTER_3D = "STEP or IGES solids (*.step *.stp *.iges *.igs);;STEP (*.step *.stp);;IGES (*.iges *.igs)"
STATE_TEXT = {"ok": "", "template": "", "suppressed": "  (suppressed)", "failed": "  (FAILED)",
              "not run": "  (not run: an earlier step failed)"}
TOOL_ICONS = {"shell_3d": "offset", "pattern_3d": "pattern", "transform_3d": "transform", "boolean_3d": "boolean", "set_role_3d": "role", "fluid_zones_3d": "role", "nozzle_region_3d": "enclosure",
              "edge_size_3d": "refinement", "fillet_3d": "fillet", "chamfer_3d": "chamfer", "split_body_3d": "split",
              "delete_3d": "delete",
              "enclosure_3d": "enclosure", "name_faces": "name", "refinement_3d": "refinement"}


class Geometry3DPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.banner = Banner()
        self.view = Geometry3DView()
        self.view.picked.connect(self.on_picked)
        self.view.box_selected.connect(self.on_box_selected)
        self.view.context_menu.connect(self.on_context_menu)
        self.built = None                 # the replayed geometry (BuiltGeometry3D)
        self.document = None              # the history that self.built shows
        self.selection = []               # [(kind, id)]
        self.visibility = logic.Visibility()
        self.form = None
        self._key = None                  # what self.built was made from (replay only after changes)
        self._logged = set()
        self.start_sketch_session = None  # set by the Geometry step: edit a 3D sketch in the 2D workspace (op id)

        self.toolbar = self._build_toolbar()
        self.history = QListWidget(wordWrap=True)
        self.history.currentRowChanged.connect(self.show_operation)
        self.op_box = QVBoxLayout()
        op_widget = QWidget()
        op_widget.setLayout(self.op_box)
        op_scroll = QScrollArea(widgetResizable=True)
        op_scroll.setWidget(op_widget)
        history_tab = QWidget()
        h = QVBoxLayout(history_tab)
        h.addWidget(QLabel("Steps, replayed from the top. Click one to change it."))
        h.addWidget(self.history, 2)
        h.addWidget(op_scroll, 3)

        self.boundaries = ValueTable(["Boundary", "Type", "Faces", "Prism layers", "Named by"])
        self.boundaries.itemSelectionChanged.connect(self.select_boundary_faces)
        self.boundaries.cellDoubleClicked.connect(lambda row, col: self.change_type() if col == 1 else self.rename())
        boundary_tab = QWidget()
        b = QVBoxLayout(boundary_tab)
        b.addWidget(QLabel("Every boundary face of the fluid needs a name and a type; they become the mesh patches."))
        b.addWidget(self.boundaries, 1)
        grid = QGridLayout()
        for n, (text, slot, tip) in enumerate((
                ("Accept suggestions", self.accept_suggestions,
                 "Name the unnamed faces as suggested (inlet / outlet across the flow, symmetry on y = 0, walls)"),
                ("Rename…", self.rename, "Rename the selected boundary everywhere"),
                ("Type…", self.change_type, "Change the type of the selected boundary"),
                ("Prism layers on/off", self.toggle_inflation, "Prism layers on this wall"))):
            button = QPushButton(text, toolTip=tip)
            button.clicked.connect(slot)
            grid.addWidget(button, n // 2, n % 2)
        b.addLayout(grid)

        self.summary = ValueTable(["Quantity", "Value", "Unit"])
        self.blocking_tab = self._build_blocking_tab()
        self.tabs = QTabWidget()
        self.tabs.addTab(history_tab, "History")
        self.tabs.addTab(boundary_tab, "Boundaries")
        self.tabs.addTab(self.summary, "Dimensions")
        self.tabs.addTab(self.blocking_tab, "Blocking")
        self.tabs.currentChanged.connect(lambda _: self._blocking_mode())
        self.tabs.setMinimumWidth(360)
        splitter = QSplitter()
        splitter.addWidget(self.view)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.banner)
        layout.addWidget(splitter, 1)
        QShortcut(QKeySequence.Delete, self, activated=lambda: self.add_operation("delete_3d"),
                  context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=lambda: self.set_selection([]),
                  context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_F), self.view, activated=self.view.fit, context=Qt.WidgetWithChildrenShortcut)

    # ---- tool bar ------------------------------------------------------------------------------

    def _build_toolbar(self):
        bar = QToolBar()
        bar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        modes = QActionGroup(self)
        self.mode_actions = {}
        for mode, text, icon_name, tip in (("select", "Select", "select", "Click faces (Shift / Ctrl adds)"),
                                           ("box", "Box select", "box_select",
                                            "Drag a box: left to right takes the faces inside, right to left the "
                                            "faces it touches")):
            action = QAction(icon(icon_name), text, self, checkable=True, toolTip=tip)
            action.triggered.connect(lambda _=False, m=mode: self.view.set_mode(m))
            modes.addAction(action)
            bar.addAction(action)
            self.mode_actions[mode] = action
        self.mode_actions["select"].setChecked(True)
        bar.addSeparator()
        self.tool_actions = {}
        bodies = QMenu(self)
        for kind, text, tip in logic.BODIES_3D:
            action = QAction(text, self, toolTip=tip)
            action.triggered.connect(lambda _=False, k=kind: self.add_operation(k))
            bodies.addAction(action)
            self.tool_actions[kind] = action
        self.bodies_button = self._menu_button("Bodies", "body", bodies, "Add a body: box, cylinder, sphere, cone, "
                                               "revolve or extrude")
        bar.addWidget(self.bodies_button)
        self.act_import = QAction(icon("import"), "Import…", self, toolTip="Import a STEP or IGES solid")
        self.act_import.triggered.connect(self.import_file)
        bar.addAction(self.act_import)
        edit = QMenu(self)
        for kind, text, tip in logic.TOOLS_3D:
            action = QAction(icon(TOOL_ICONS[kind]), text, self, toolTip=tip)
            action.triggered.connect(lambda _=False, k=kind: self.add_operation(k))
            self.tool_actions[kind] = action
            if kind in ("transform_3d", "boolean_3d", "set_role_3d", "fluid_zones_3d", "fillet_3d", "chamfer_3d",
                        "split_body_3d", "shell_3d", "pattern_3d", "edge_size_3d", "delete_3d"):
                edit.addAction(action)
        self.edit_button = self._menu_button("Edit", "edit", edit, "Transform, boolean, fluid / solid, delete")
        bar.addWidget(self.edit_button)
        for kind in ("enclosure_3d", "name_faces", "refinement_3d"):
            bar.addAction(self.tool_actions[kind])
        bar.addSeparator()
        self.act_edges = QAction(icon("split_edge"), "Edges", self, checkable=True,
                                 toolTip="Selection filter: pick edges instead of faces (edge size, fillet, chamfer)")
        self.act_edges.toggled.connect(self.set_edge_filter)
        bar.addAction(self.act_edges)
        self.act_hide = QAction(icon("hide"), "Hide", self, toolTip="Hide the selected faces (view only)")
        self.act_hide.triggered.connect(self.hide_selected)
        self.act_isolate = QAction(icon("isolate"), "Isolate", self, toolTip="Show only the selected faces")
        self.act_isolate.triggered.connect(self.isolate_selected)
        self.act_show = QAction(icon("show"), "Show all", self, toolTip="Show every face again")
        self.act_show.triggered.connect(self.show_all)
        for action in (self.act_hide, self.act_isolate, self.act_show):
            bar.addAction(action)
        bar.addSeparator()
        self.act_suggest = QAction(icon("suggestions"), "Suggestions…", self,
                                   toolTip="Suggested cell sizes and first-layer height, each with its reason")
        self.act_suggest.triggered.connect(self.show_suggestions)
        bar.addAction(self.act_suggest)
        bar.addSeparator()
        bar.addWidget(QLabel(" Section "))
        self.section_axis = QComboBox(toolTip="Cut the view with a plane normal to this axis (view only)")
        self.section_axis.addItems(["off", "x", "y", "z"])
        self.section_axis.currentIndexChanged.connect(lambda _: self.redraw())
        self.section_position = QSlider(Qt.Horizontal, minimum=0, maximum=100, value=50, toolTip="Position of the plane")
        self.section_position.setMaximumWidth(120)
        self.section_position.valueChanged.connect(lambda _: self.redraw())
        bar.addWidget(self.section_axis)
        bar.addWidget(self.section_position)
        return bar

    def _menu_button(self, text, icon_name, menu, tip):
        button = QToolButton(text=text, toolTip=tip, popupMode=QToolButton.InstantPopup,
                             toolButtonStyle=Qt.ToolButtonTextBesideIcon)
        button.setIcon(icon(icon_name))
        button.setMenu(menu)
        return button

    def update_icons(self):
        self.view.update_icons()
        self.bodies_button.setIcon(icon("body"))
        self.edit_button.setIcon(icon("edit"))

    def set_dark(self, dark):
        self.view.set_dark(dark)
        self.redraw()

    # ---- showing the geometry ---------------------------------------------------------------------

    @property
    def project(self):
        return self.window.project

    def refresh(self):
        project = self.project
        if project is None:
            self.view.clear()
            return
        try:
            params = project.params_for(("geometry",))
        except ValueError as error:
            self.banner.show_message(f"Geometry problem: {error}", "error")
            self.view.clear("Fix the geometry inputs on the left.")
            self.built, self._key = None, None
            return
        document = project.geometry_document()
        key = (project.folder, document.to_json(), repr(sorted((k, repr(v)) for k, v in params.items())))
        if key != self._key:
            first = self.built is None
            self.built = replay(document, project.replay_context(params))
            self.document, self._key = document, key
            self.selection = [s for s in self.selection if self._exists(s)]
            for level, text in self.built.messages:
                if (level, text) not in self._logged:
                    self.window.log(f"Geometry: {text}", level)
            self._logged = set(self.built.messages)
            self.redraw(keep_camera=not first)
        self._update_banner()
        self._update_lists()
        self._update_blocking()

    def forget(self):
        """Drop the shown geometry (another project was opened)."""
        self.built, self.document, self._key, self.selection = None, None, None, []
        self.visibility.show_all()

    def section(self):
        axis = self.section_axis.currentText()
        return logic.section_plane(self.built, axis, self.section_position.value() / 100.0)

    def redraw(self, keep_camera=True):
        if self.built is None:
            return
        self.view.show_geometry(self.built, self.selection, self.visibility.hidden, self.section(), keep_camera)
        self._draw_blocks()

    def _exists(self, item):
        kind, entity = item
        return entity in {"face": self.built.faces, "body": self.built.bodies, "edge": self.built.edges}.get(kind, {})

    def _update_banner(self):
        built = self.built
        if built is None:
            return
        if built.errors():
            self.banner.show_message(" ".join(built.errors()), "error")
        elif not built.bodies:
            self.banner.show_message("Add a body (Bodies), or import a STEP / IGES solid (Import).", "info")
        elif not built.bodies_with_role("fluid"):
            self.banner.show_message("There is no fluid yet: put an Enclosure round the solid bodies.", "info")
        elif [f for f in built.boundary_faces() if f not in built.names]:
            self.banner.show_message("Some boundary faces have no name: see the Boundaries tab (Accept suggestions).",
                                     "warning")
        else:
            self.banner.hide_message()

    def _update_lists(self):
        built, document = self.built, self.document
        if built is None:
            return
        row = self.history.currentRow()
        self.history.blockSignals(True)
        self.history.clear()
        for op_id, text, state in logic.history_rows_3d(document, built):
            item = QListWidgetItem(f"{op_id}  {text}{STATE_TEXT[state]}")
            if state in ("failed", "not run", "suppressed"):
                item.setForeground(Qt.gray if state != "failed" else Qt.red)
            self.history.addItem(item)
        self.history.blockSignals(False)
        if 0 <= row < self.history.count():
            self.history.setCurrentRow(row)
        self.boundaries.set_rows(logic.boundary_rows_3d(built))
        self.summary.set_rows(logic.summary_rows_3d(built, self.window.units))

    # ---- selection ------------------------------------------------------------------------------

    def set_edge_filter(self, on):
        """Pick edges (on) or faces (off); the selection starts again."""
        self.view.pick_kind = "edge" if on else "face"
        self.set_selection([])

    def on_picked(self, kind, entity, add):
        if self.view.pick_kind == "block":
            self.block_edge = None if not kind else self.block_view.edges[int(entity)]
            self._draw_blocks()
            self._show_block_edge()
            return
        self.set_selection(logic.toggle_selection(self.selection, (kind, entity) if kind else None, add))

    def on_box_selected(self, faces, add):
        items = [("face", f) for f in faces]
        self.set_selection(list(dict.fromkeys((self.selection if add else []) + items)))

    def set_selection(self, selection):
        if self.built is None:
            return
        self.selection = [s for s in selection if self._exists(s)]
        self.redraw()
        self.window.show_properties("Selection" if self.selection else "Nothing selected",
                                    logic.selection_rows_3d(self.built, self.selection, self.window.units))

    def select_boundary_faces(self):
        rows = {i.row() for i in self.boundaries.selectedIndexes()}
        faces = [f for r in sorted(rows) for f in logic.faces_named_3d(self.built, self.boundaries.item(r, 0).text())]
        self.set_selection([("face", f) for f in faces])

    def hide_selected(self):
        self.visibility.hide(logic.faces_of_3d(self.selection, self.built))
        self.set_selection([])

    def isolate_selected(self):
        self.visibility.isolate(logic.faces_of_3d(self.selection, self.built), self.built)
        self.redraw()

    def show_all(self):
        self.visibility.show_all()
        self.redraw()

    def on_context_menu(self, kind, entity, position):
        """Right-click: select what is under the cursor (keeping a selection it belongs to) and offer the next steps."""
        if kind and (kind, entity) not in self.selection:
            self.set_selection([(kind, entity)])
        t = self.tool_actions
        menu = QMenu(self)
        if kind:
            for action in (t["name_faces"], t["refinement_3d"], None, t["transform_3d"], t["boolean_3d"],
                           t["set_role_3d"], t["fluid_zones_3d"], t["delete_3d"], None, self.act_hide, self.act_isolate):
                menu.addSeparator() if action is None else menu.addAction(action)
        else:
            body_menu = menu.addMenu(icon("body"), "Add body")
            for k, _, _ in logic.BODIES_3D:
                body_menu.addAction(t[k])
            for action in (self.act_import, None, t["enclosure_3d"], t["nozzle_region_3d"], t["refinement_3d"]):
                menu.addSeparator() if action is None else menu.addAction(action)
        menu.addSeparator()
        menu.addAction(self.act_show)
        views = menu.addMenu("View")
        for name in ("iso", "+x", "-x", "+y", "+z"):
            views.addAction(name, lambda n=name: self.view.set_view(n))
        menu.addAction(icon("fit"), "Fit view", self.view.fit)
        self.last_menu = menu                     # kept for tests
        menu.popup(position)

    # ---- editing ------------------------------------------------------------------------------

    def commit(self, document, text):
        """Hand a new history to the window (an undoable step)."""
        self.window.edit_geometry(document, text)

    def add_operation(self, kind):
        if self.built is None or self.document is None:
            return
        if kind == "sketch_3d":
            self.new_sketch()
            return
        if kind in ("revolve_sketch", "extrude_sketch"):
            self.add_sketch_solid(kind)
            return
        try:
            op = logic.operation_for_3d(kind, self.selection, self.built)
        except ValueError as error:
            QMessageBox.information(self, "Geometry", str(error))
            return
        if kind not in logic.NO_DIALOG_3D:
            dialog = OperationDialog(op, op.title, parent=self)
            if not dialog.exec():
                return
            op = dialog.result_op
        if op.type == "revolve" and op.params["profile"] == "wall" and not op.params["file"]:
            path, _ = QFileDialog.getOpenFileName(self, "Nozzle wall profile (x_mm,r_mm)", "", "CSV files (*.csv)")
            if not path:
                return
            op.params["file"] = self.project.import_file(path)      # copied into the project, relative path
            op.params["role"] = "fluid"                               # the gas inside the nozzle
        document = self.document.copy()
        new = document.add(op)
        self.commit(document, new.summary())

    # ---- sketches on a plane (edited in the 2D workspace: gui/steps/geometry.py) ------------------------

    def ask_plane(self):
        """The plane of a new sketch: the selected flat face, or a principal plane and its offset (a dialog);
        None when cancelled."""
        faces = [e for k, e in self.selection if k == "face"]
        if len(faces) == 1:
            try:
                return logic.face_plane(self.built, faces[0])
            except ValueError as error:
                QMessageBox.information(self, "Sketch", str(error))
                return None
        from aeroflowsim.geometry_model.sketch_plane import PLANE_TITLES
        titles = list(PLANE_TITLES.values())
        title, ok = QInputDialog.getItem(self, "Sketch on a plane", "Plane (or cancel and pick a flat face first):",
                                         titles, 0, False)
        if not ok:
            return None
        kind = list(PLANE_TITLES)[titles.index(title)]
        offset, ok = QInputDialog.getDouble(self, "Sketch on a plane", "Offset of the plane along its normal [mm]:",
                                            0.0, -1e9, 1e9, 6)
        if not ok:
            return None
        return {"kind": kind, "offset": offset * logic.MM}

    def new_sketch(self):
        plane = self.ask_plane()
        if plane is None:
            return
        document, op_id = logic.new_sketch(self.document, plane)
        self.commit(document, f"new sketch {op_id}")
        self.edit_sketch(op_id)

    def edit_sketch(self, op_id):
        if self.start_sketch_session is not None:
            self.start_sketch_session(op_id)

    def add_sketch_solid(self, kind, sketch_id=None):
        """Revolve or extrude a sketch (the given one, the one selected in the History, or the newest)."""
        if self.document is None:
            return
        try:
            op = logic.sketch_operation_for(kind, self.document, self.selection, self.built, self.history.currentRow())
        except ValueError as error:
            QMessageBox.information(self, "Sketch", str(error))
            return
        if sketch_id:
            op.params["sketch"] = sketch_id
            if kind == "revolve_sketch":
                op.params["axis"] = logic.sketch_operation_for(kind, self.document, [], None,
                                                               self.document.index(sketch_id)).params["axis"]
        dialog = OperationDialog(op, op.title, parent=self)
        if not dialog.exec():
            return
        document = self.document.copy()
        new = document.add(dialog.result_op)
        self.commit(document, new.summary())

    def import_file(self):
        project = self.project
        if project is None or self.document is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import a solid", "", IMPORT_FILTER_3D)
        if not path:
            return
        self.import_path(path)

    def import_path(self, path, ask=True):
        """Copy a STEP / IGES file into the project and add an Import step (ask: show its settings first)."""
        try:
            op = ImportSolid(file=self.project.import_file(path))
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "Import", str(error))
            return
        if ask:
            dialog = OperationDialog(op, f"Import {op.summary()[7:]}", parent=self)
            if not dialog.exec():
                return
            op = dialog.result_op
        document = self.document.copy()
        uses_template = [o for o in document.operations if o.type in TEMPLATE_TYPES_3D and not o.suppressed]
        body = next((o for o in uses_template if o.type == "template_body"), None)
        if body is not None:            # the imported solid replaces the template body (its far field stays, after it)
            body.suppressed = True
            document.add(op, document.index(body.id) + 1)
        else:
            document.add(op)
        if op.params["role"] == "fluid":   # an imported fluid (e.g. the gas inside a nozzle) needs no far field round it
            for o in uses_template:
                if o.type == "template_enclosure_3d":
                    o.suppressed = True
        self.commit(document, op.summary())

    def show_operation(self, row):
        while self.op_box.count():
            widget = self.op_box.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        self.form = None
        if self.document is None or not 0 <= row < len(self.document.operations):
            return
        op = self.document.operations[row]
        self.op_box.addWidget(QLabel(f"<b>{op.id}: {op.title}</b>"))
        if op.type in TEMPLATE_TYPES_3D:
            self.op_box.addWidget(QLabel("The template's geometry: change it with the geometry inputs in the Inputs "
                                         "panel (left).", wordWrap=True))
        elif logic.fields_for(op):
            self.form = OperationForm(op)
            self.op_box.addWidget(self.form)
        else:
            self.op_box.addWidget(QLabel(op.summary(), wordWrap=True))
        buttons = QHBoxLayout()
        row_widget = QWidget()
        row_widget.setLayout(buttons)
        if op.type == "sketch_3d":
            status = {k.split("/", 1)[1]: v for k, v in self.built.sketch_status.items() if k.startswith(op.id + "/")}
            if status:
                self.op_box.addWidget(QLabel("Constraints: " + "; ".join(f"{g} {t}" for g, t in status.items()),
                                             wordWrap=True))
            edit = QPushButton("Edit sketch")
            edit.setToolTip("Draw and change the sketch in the 2D workspace on its plane (the solids made from it "
                            "follow)")
            edit.clicked.connect(lambda: self.edit_sketch(op.id))
            buttons.addWidget(edit)
            for text, kind in (("Revolve…", "revolve_sketch"), ("Extrude…", "extrude_sketch")):
                button = QPushButton(text)
                button.clicked.connect(lambda _=False, k=kind: self.add_sketch_solid(k, op.id))
                buttons.addWidget(button)
        if self.form is not None:
            apply = QPushButton("Apply")
            apply.clicked.connect(lambda: self.apply_operation(op.id))
            buttons.addWidget(apply)
        suppress = QPushButton("Unsuppress" if op.suppressed else "Suppress")
        suppress.setToolTip("Skip this step when the history is replayed (it stays in the list)")
        suppress.clicked.connect(lambda: self.toggle_suppressed(op.id))
        delete = QPushButton("Delete step")
        delete.clicked.connect(lambda: self.delete_operation(op.id))
        buttons.addWidget(suppress)
        buttons.addWidget(delete)
        self.op_box.addWidget(row_widget)
        self.op_box.addStretch(1)

    def apply_operation(self, op_id):
        try:
            op = self.form.operation()
        except ValueError as error:
            self.form.problem.setText(str(error))
            return
        op.id = op_id
        self.commit(logic.replace_operation(self.document, op), f"change {op_id}: {op.summary()}")

    def toggle_suppressed(self, op_id):
        document = self.document.copy()
        op = document.find(op_id)
        op.suppressed = not op.suppressed
        self.commit(document, f"{'suppress' if op.suppressed else 'unsuppress'} {op_id}")

    def delete_operation(self, op_id):
        document = self.document.copy()
        document.remove(op_id)
        self.commit(document, f"delete step {op_id}")

    # ---- suggestions (aeroflowsim/smart_rules.py) ------------------------------------------------------

    def suggestions(self):
        """The 3D smart rules' suggestions for the current geometry and inputs (empty if not possible)."""
        from aeroflowsim import smart_rules
        project = self.project
        if self.built is None or not hasattr(project.case, "size_inputs"):
            return []
        try:
            params = project.params_for(("geometry", "mesh"))
            sizes = project.case.size_inputs(params, self.built)
        except (ValueError, AttributeError):
            return []
        try:
            flow = smart_rules.flow_scales(project.case, project.params_for(("geometry", "mesh", "setup")))
        except (ValueError, AttributeError, KeyError):
            flow = None
        context = smart_rules.SizeContext(params, sizes, params.get("mach", project.values.get("mach")), self.document,
                                          flow)
        return smart_rules.suggestions_3d(self.built, context)

    def show_suggestions(self):
        from aeroflowsim.gui.geometry_forms import SuggestionsDialog
        SuggestionsDialog(self.suggestions(), self.apply_suggestion, self).exec()

    def apply_suggestion(self, suggestion):
        if suggestion.kind == "input":
            self.window.set_inputs(suggestion.inputs, f"suggested {suggestion.title.lower()}")

    # ---- boundaries ------------------------------------------------------------------------------

    def _selected_boundary(self):
        rows = sorted({i.row() for i in self.boundaries.selectedIndexes()})
        if not rows or self.boundaries.item(rows[0], 0).text() == logic.UNNAMED:
            QMessageBox.information(self, "Boundaries", "Select a named boundary in the table first.")
            return None
        return self.boundaries.item(rows[0], 0).text()

    def accept_suggestions(self):
        document = logic.accept_suggestions_3d(self.document, self.built)
        if document is None:
            QMessageBox.information(self, "Suggestions", "Every boundary face already has a name.")
            return
        self.commit(document, "accept the suggested boundary names")

    def rename(self):
        name = self._selected_boundary()
        if name is None:
            return
        new, ok = QInputDialog.getText(self, "Rename boundary", f"New name for '{name}':", text=name)
        if ok and new and new != name:
            try:
                document = logic.rename_boundary_3d(self.document, self.built, name, new)
            except ValueError as error:
                QMessageBox.warning(self, "Rename boundary", str(error))
                return
            self.commit(document, f"rename {name} to {new}")

    def change_type(self):
        name = self._selected_boundary()
        if name is None:
            return
        labels = [label for label, _ in BOUNDARY_TYPES.values()]
        keys = list(BOUNDARY_TYPES)
        current = self.built.names[logic.faces_named_3d(self.built, name)[0]].type
        label, ok = QInputDialog.getItem(self, "Boundary type", f"Type of '{name}':", labels, keys.index(current), False)
        if ok:
            kind = keys[labels.index(label)]
            if kind != current:
                self.commit(logic.set_boundary_type_3d(self.document, self.built, name, kind),
                            f"make {name} a {kind} boundary")

    def toggle_inflation(self):
        name = self._selected_boundary()
        if name is None:
            return
        faces = logic.faces_named_3d(self.built, name)
        kind = self.built.names[faces[0]].type
        if kind != "wall":
            QMessageBox.information(self, "Prism layers", "Prism layers grow from walls only.")
            return
        on = not any(self.built.names[f].inflation for f in faces)
        self.commit(logic.set_boundary_type_3d(self.document, self.built, name, kind, inflation=on),
                    f"prism layers {'on' if on else 'off'} for {name}")

    # ---- Blocking tab (structured multi-block hexahedral mesh; decisions in gui/blocking_logic.py) ------------

    def _build_blocking_tab(self):
        self.block_view = None            # blocks.View of the current document
        self.block_edge = None            # the picked block edge (a, b)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.addWidget(QLabel("Blocks give a structured mesh of hexahedra whose grid lines follow the body. Without a "
                           "blocking the mesh is made of tetrahedra and prism layers.", wordWrap=True))
        row = QHBoxLayout()
        self.block_level = QComboBox()
        self.block_level.addItems(["coarse", "medium", "fine"])
        self.block_level.setCurrentText("medium")
        self.block_level.setToolTip("Cell numbers of the blocked sphere study (coarse 12/28/20, medium 18/42/30, "
                                    "fine 27/63/45 cells around / in the shell / outside it)")
        make = QPushButton(icon("body"), "Blocks from a template")
        make.setToolTip("The layout that fits the geometry:<br><b>" + blocks.TEMPLATES["sphere_ogrid"]["title"] + "</b>: " + blocks.TEMPLATES["sphere_ogrid"]["text"] + "<br><b>" + blocks.TEMPLATES["duct_butterfly"]["title"] + "</b>: " + blocks.TEMPLATES["duct_butterfly"]["text"])
        make.clicked.connect(self.make_blocking)
        self.block_make_button = make
        row.addWidget(make, 1)
        row.addWidget(self.block_level)
        v.addLayout(row)
        self.block_reasons = QLabel(wordWrap=True)
        v.addWidget(self.block_reasons)
        self.block_summary = ValueTable(["Quantity", "Value"])
        v.addWidget(self.block_summary, 1)
        self.block_checks = QLabel(wordWrap=True)
        v.addWidget(self.block_checks)
        self.block_remake = QPushButton("Remake the blocks for the new geometry")
        self.block_remake.clicked.connect(self.remake_blocking)
        self.block_remake.hide()
        v.addWidget(self.block_remake)
        v.addWidget(QLabel("<b>Suggested spacing</b> (smart rules; nothing changes until you apply one)",
                           wordWrap=True))
        self.block_spacing = QListWidget()
        self.block_spacing.setWordWrap(True)
        self.block_spacing.setMinimumHeight(80)
        self.block_spacing.currentRowChanged.connect(
            lambda row: self.block_spacing_apply.setEnabled(0 <= row < len(self._spacing)))
        v.addWidget(self.block_spacing)
        self.block_spacing_apply = QPushButton("Apply the selected suggestion")
        self.block_spacing_apply.setToolTip("Sets the suggested cells and spacing on the edges (one undo step)")
        self.block_spacing_apply.setEnabled(False)
        self.block_spacing_apply.clicked.connect(self.apply_spacing)
        v.addWidget(self.block_spacing_apply)
        self._spacing = []
        v.addWidget(QLabel("<b>Edge</b> (click a block edge in the view; green = on a surface, grey = inside, "
                           "purple = an outer edge on no surface)", wordWrap=True))
        self.block_edge_rows = ValueTable(["Property", "Value"])
        v.addWidget(self.block_edge_rows, 1)
        grid = QGridLayout()
        self.block_cells = QSpinBox(minimum=1, maximum=2000, value=10)
        cells = QPushButton("Set cells")
        cells.setToolTip("Cells along this edge and every edge parallel to it")
        cells.clicked.connect(self.set_block_cells)
        grid.addWidget(QLabel("Cells"), 0, 0)
        grid.addWidget(self.block_cells, 0, 1)
        grid.addWidget(cells, 0, 2)
        self.block_law = QComboBox()
        self.block_law.addItems(["uniform", "geometric", "tanh"])
        self.block_first = QDoubleSpinBox(decimals=4, minimum=0.0001, maximum=1e6, value=1.0, suffix=" mm")
        self.block_first.setToolTip("First cell at the start of the edge (geometric / tanh)")
        law = QPushButton("Set spacing")
        law.clicked.connect(self.set_block_law)
        grid.addWidget(self.block_law, 1, 0)
        grid.addWidget(self.block_first, 1, 1)
        grid.addWidget(law, 1, 2)
        self.block_fraction = QDoubleSpinBox(decimals=3, minimum=0.01, maximum=0.99, value=0.5, singleStep=0.05)
        split = QPushButton("Split here")
        split.setToolTip("Cut every block this edge runs through, at this fraction of its length")
        split.clicked.connect(self.split_blocks)
        grid.addWidget(QLabel("Split at"), 2, 0)
        grid.addWidget(self.block_fraction, 2, 1)
        grid.addWidget(split, 2, 2)
        v.addLayout(grid)
        v.addWidget(QLabel("<b>Blocks</b> (select to highlight; Ctrl / Shift adds)", wordWrap=True))
        self.block_list = QListWidget(selectionMode=QListWidget.ExtendedSelection)
        self.block_list.itemSelectionChanged.connect(self._draw_blocks)
        v.addWidget(self.block_list, 1)
        brow = QHBoxLayout()
        wrap = QPushButton("Wrap with an O-grid")
        wrap.setToolTip("A ring of blocks round the selected ones (passes through symmetry planes by itself)")
        wrap.clicked.connect(self.ogrid_blocks)
        self.block_offset = QDoubleSpinBox(decimals=2, minimum=0.05, maximum=0.45, value=0.25, singleStep=0.05)
        self.block_offset.setToolTip("How far the inner copy shrinks, as a share of the block width")
        delete = QPushButton("Delete blocks")
        delete.setToolTip("Delete the selected blocks (for example the ones inside a solid body)")
        delete.clicked.connect(self.delete_blocks)
        brow.addWidget(wrap)
        brow.addWidget(self.block_offset)
        brow.addWidget(delete)
        v.addLayout(brow)
        v.addWidget(QLabel("<b>Ties</b> of the outer block faces (select a row, then the surface it should follow)",
                           wordWrap=True))
        self.block_ties = ValueTable(["Block", "Side", "Tied to", "Boundary"])
        v.addWidget(self.block_ties, 1)
        trow = QHBoxLayout()
        self.block_surface = QComboBox()
        self.block_surface.setToolTip("The CAD face the selected block face should follow (it takes its boundary name)")
        tie = QPushButton("Tie")
        tie.clicked.connect(self.tie_block_face)
        untie = QPushButton("Untie")
        untie.setToolTip("The face stays flat between its corners")
        untie.clicked.connect(lambda: self.tie_block_face(untie=True))
        trow.addWidget(self.block_surface, 1)
        trow.addWidget(tie)
        trow.addWidget(untie)
        v.addLayout(trow)
        remove = QPushButton("Remove blocking")
        remove.setToolTip("Go back to tetrahedra and prism layers (Edit > Undo brings the blocks back)")
        remove.clicked.connect(self.remove_blocking)
        v.addWidget(remove)
        from PySide6.QtWidgets import QHeaderView
        for table in (self.block_summary, self.block_edge_rows, self.block_ties):
            table.setMinimumHeight(130)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)     # fit the tab: nothing cut off
        self.block_list.setMinimumHeight(110)
        tab = QScrollArea(widgetResizable=True)       # the tab scrolls (up and down) instead of squeezing its tables
        tab.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        from PySide6.QtWidgets import QSizePolicy
        inner.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)        # follow the tab width
        tab.setWidget(inner)
        return tab

    def _blocking_mode(self):
        """Clicks pick block edges while the Blocking tab is open, faces otherwise."""
        on = self.tabs.currentWidget() is self.blocking_tab
        if on:
            self.view.pick_kind = "block"
        elif self.view.pick_kind == "block":
            self.view.pick_kind = "face"
        opacity = 0.25 if on else 1.0              # see-through faces: the blocks inside are visible
        if self.view.surface_opacity != opacity:
            self.view.surface_opacity = opacity
            self.redraw()

    def _update_blocking(self):
        document = self.document
        if document is None:
            return
        self.block_view = blocks.View(document) if document.blocking else None
        bv = self.block_view
        if self.block_edge is not None and (bv is None or self.block_edge not in bv.edges):
            self.block_edge = None
        chosen = set(self.selected_blocks())
        self.block_list.blockSignals(True)
        self.block_list.clear()
        for block, n, zone in (blocks.block_rows(bv) if bv is not None else []):
            item = QListWidgetItem(f"{block}   {n:,} cells   {zone}")
            item.setData(Qt.UserRole, block)
            self.block_list.addItem(item)
            item.setSelected(block in chosen)
        self.block_list.blockSignals(False)
        self._tie_rows = blocks.tie_rows(bv, self.built) if bv is not None else []
        self.block_ties.set_rows([(r[1], r[2], r[3], r[4]) for r in self._tie_rows])
        self.block_surface.clear()
        for face, name, kind in blocks.surface_choices(self.built):
            self.block_surface.addItem(f"{name} ({kind}): {face}", face)
        if bv is None:
            self.block_summary.set_rows([("Blocks", "none (the mesh is tetrahedra + prism layers)")])
            self.block_checks.setText("")
            self.block_remake.hide()
        else:
            self.block_summary.set_rows(bv.summary_rows())
            rows = bv.check_rows()
            stale = blocks.stale_template(document, self.built, self._mach())
            if stale:
                rows = [("warning", stale)] + rows
            self.block_remake.setVisible(bool(stale))
            self.block_checks.setText("<br>".join(("&#9888; " if level != "info" else "") + text
                                                  for level, text in rows) or "Checks: no problems.")
        self._show_spacing()
        self._draw_blocks()
        self._show_block_edge()

    def _show_spacing(self):
        """Fill the Suggested spacing list for the current blocking."""
        try:
            params = self.project.params_for(("geometry", "mesh", "setup"))
        except (ValueError, AttributeError):
            params = {}
        case = getattr(self.project, "case", None)
        try:
            self._spacing = blocks.spacing_suggestions(self.block_view, self.built, case, params)
        except ValueError as error:                 # never let a rule break the page
            self._spacing = []
            self.window.log(f"Spacing suggestions: {error}", "warning")
        self.block_spacing.clear()
        for s in self._spacing:
            item = QListWidgetItem(f"{s.title}\n{s.reason}")
            item.setToolTip(s.reason)
            self.block_spacing.addItem(item)
        if not self._spacing:
            self.block_spacing.addItem("No suggestions: the cell sizes change smoothly along every grid line."
                                       if self.block_view is not None else "Make blocks first.")
        self.block_spacing_apply.setEnabled(False)

    def apply_spacing(self):
        row = self.block_spacing.currentRow()
        if 0 <= row < len(self._spacing):
            chosen = self._spacing[row]
            self._block_commit(lambda: blocks.with_spacing(self.document, chosen), chosen.title)

    def _draw_blocks(self):
        bv = getattr(self, "block_view", None)
        if bv is None or bv.empty or self.built is None:
            return
        selected = [bv.edges.index(self.block_edge)] if self.block_edge in bv.edges else []
        selected += blocks.lines_of_blocks(bv, self.selected_blocks())
        self.view.show_blocks(bv.points, bv.lines, bv.states, selected)

    def _show_block_edge(self):
        bv, edge = self.block_view, self.block_edge
        if bv is None or edge is None:
            self.block_edge_rows.set_rows([("Edge", "none picked")])
            return
        self.block_edge_rows.set_rows(bv.edge_rows(edge))
        self.block_cells.setValue(bv.blocking.count(*edge))

    def _block_commit(self, make, text):
        try:
            document = make()
        except ValueError as error:
            QMessageBox.warning(self, "Blocking", str(error))
            return False
        self.commit(document, text)
        return True

    def _mach(self):
        """The free-stream Mach number of the project (None if the template has none or it is being typed)."""
        try:
            value = self.project.params_for(("setup",)).get("mach")
        except (ValueError, AttributeError):
            return None
        return float(value) if value is not None else None

    def make_blocking(self):
        if self.built is None or self.document is None:
            return
        try:
            suggestion = blocks.suggest(self.built, self.block_level.currentText(), self._mach())
        except ValueError as error:
            QMessageBox.information(self, "Blocking", str(error))
            return
        self.block_reasons.setText("<br>".join(suggestion.reasons))
        self._block_commit(lambda: blocks.with_template(self.document, suggestion),
                           blocks.TEMPLATES[suggestion.name]["title"])
        self.tabs.setCurrentWidget(self.blocking_tab)

    def _need_edge(self):
        if self.block_edge is None:
            QMessageBox.information(self, "Blocking", "Click a block edge in the view first.")
            return False
        return True

    def set_block_cells(self):
        if self._need_edge():
            n = self.block_cells.value()
            self._block_commit(lambda: blocks.with_count(self.document, self.block_edge, n), f"{n} cells on an edge")

    def set_block_law(self):
        if self._need_edge():
            kind, first = self.block_law.currentText(), self.block_first.value()
            self._block_commit(lambda: blocks.with_law(self.document, self.block_edge,
                                                       blocks.law_from_inputs(kind, first_mm=first)),
                               f"{kind} spacing on an edge")

    def split_blocks(self):
        if self._need_edge():
            f = self.block_fraction.value()
            self._block_commit(lambda: blocks.with_round_split(self.document, self.block_edge, f), "Split blocks")

    def selected_blocks(self) -> list:
        lst = getattr(self, "block_list", None)
        return [] if lst is None else [i.data(Qt.UserRole) for i in lst.selectedItems()]

    def ogrid_blocks(self):
        chosen, offset = self.selected_blocks(), self.block_offset.value()
        if not chosen:
            QMessageBox.information(self, "Blocking", "Select the blocks to wrap in the block list first.")
            return
        self._block_commit(lambda: blocks.with_ogrid(self.document, chosen, offset, 4), "Wrap with an O-grid")

    def delete_blocks(self):
        chosen = self.selected_blocks()
        if not chosen:
            QMessageBox.information(self, "Blocking", "Select the blocks to delete in the block list first.")
            return
        self._block_commit(lambda: blocks.with_delete(self.document, chosen), "Delete blocks")

    def tie_block_face(self, untie=False):
        rows = sorted({i.row() for i in self.block_ties.selectedIndexes()})
        if not rows:
            QMessageBox.information(self, "Blocking", "Select an outer block face in the Ties table first.")
            return
        side = self._tie_rows[rows[0]][0]
        surface = None if untie else self.block_surface.currentData()
        self._block_commit(lambda: blocks.with_tie(self.document, side, surface, self.built),
                           "Untie a block face" if untie else "Tie a block face")

    def remake_blocking(self):
        if self.document is not None and self.document.blocking and self.built is not None:
            self._block_commit(lambda: blocks.remade(self.document, self.built, self._mach()), "Remake blocks")

    def remove_blocking(self):
        if self.document is not None and self.document.blocking:
            self._block_commit(lambda: blocks.without_blocking(self.document), "Remove blocking")
