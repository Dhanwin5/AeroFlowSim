# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The history of blocking edits: an ordered list of small operations, replayed to get the Blocking.

Exactly like the geometry history (geometry_model/document.py): the blocking is not stored as a result but as the
recipe that makes it. Undo and redo swap one list for another, editing an earlier step (say the position of a split)
re-runs the later ones, and because new vertices and blocks are named after the operation that makes them
("k3.v2"), the later steps still find what they refer to.

An operation is a plain dict  {"id": "k3", "type": "split", "suppressed": false, ...settings}.  Types:

    block           lo, hi                              one block (box) round the geometry
    template        name, settings                      a ready layout from templates.py
    split           edge [a, b], fraction, onto         cut the blocks crossed by the edge's class; onto = a helper
                                                        surface the new vertices and the new inner faces are tied to
    helper          name, spec                          a helper surface (shapes.from_spec), e.g. a sphere shell
    delete          blocks
    merge           pairs [[keep, remove], ...]
    ogrid           blocks, through [[vertex ids], ...], offset, n_radial
    move            vertex, position
    count           edge [a, b], n                      cells along the edge and its linked edges
    law             edge [start, end], law, linked      spacing law (spacing.py), None = uniform
    associate       side [vertex ids], surface, patch, patch_type
    associate_edge  edge [a, b], curve, span
    auto_associate  tolerance                           tie the outer sides to the nearest surfaces (needs the geometry)
    zone            blocks, zone

A geometry stores its blocking history in geometry/history.json under "blocking" (document.py; the file format
number goes up to 3 only when a blocking exists, so every older project is saved exactly as before).
"""

import copy

import numpy as np

from aeroflowsim.blocking import association
from aeroflowsim.blocking.model import Blocking

DEFAULTS = {
    "block": {"lo": [0.0, 0.0, 0.0], "hi": [1.0, 1.0, 1.0]},
    "template": {"name": "", "settings": {}},
    "split": {"edge": [], "fraction": 0.5, "onto": None},
    "helper": {"name": "", "spec": {}},
    "delete": {"blocks": []},
    "merge": {"pairs": []},
    "ogrid": {"blocks": [], "through": [], "offset": 0.25, "n_radial": 4},
    "move": {"vertex": "", "position": [0.0, 0.0, 0.0]},
    "count": {"edge": [], "n": 8},
    "law": {"edge": [], "law": None, "linked": True},
    "associate": {"side": [], "surface": None, "patch": None, "patch_type": None},
    "associate_edge": {"edge": [], "curve": "", "span": None},
    "auto_associate": {"tolerance": association.AUTO_TOLERANCE, "replace": False},
    "zone": {"blocks": [], "zone": "fluid"},
}
TITLES = {"block": "Block", "template": "Blocking template", "split": "Split blocks", "helper": "Helper surface", "delete": "Delete blocks",
          "merge": "Merge vertices", "ogrid": "Wrap with an O-grid", "move": "Move vertex", "count": "Cell count",
          "law": "Edge spacing", "associate": "Tie face to surface", "associate_edge": "Tie edge to curve",
          "auto_associate": "Tie faces automatically", "zone": "Cell zone"}


def make(kind, op_id="", suppressed=False, **settings) -> dict:
    """A checked operation dict (ValueError for an unknown type or setting)."""
    if kind not in DEFAULTS:
        raise ValueError(f"unknown blocking operation '{kind}'")
    unknown = sorted(set(settings) - set(DEFAULTS[kind]))
    if unknown:
        raise ValueError(f"{TITLES[kind]}: unknown setting(s) {', '.join(unknown)}")
    return {"id": op_id, "type": kind, "suppressed": bool(suppressed), **copy.deepcopy(DEFAULTS[kind]),
            **copy.deepcopy(settings)}


def _apply(blocking, op, geometry):
    kind, k = op["type"], op["id"]
    if kind == "block":
        blocking.add_block(op["lo"], op["hi"], op=k)
    elif kind == "template":
        from aeroflowsim.blocking import templates
        templates.apply(blocking, op["name"], op["settings"], op=k)
    elif kind == "split":
        made = blocking.split(*op["edge"], fraction=float(op["fraction"]), op=k)
        if op["onto"]:
            tie_split(blocking, made, op["onto"])
    elif kind == "helper":
        from aeroflowsim.blocking.shapes import from_spec
        if not op["name"]:
            raise ValueError("a helper surface needs a name")
        from_spec(op["spec"])                          # checked here, so a bad spec fails at its own step
        blocking.helpers[op["name"]] = copy.deepcopy(op["spec"])
    elif kind == "delete":
        blocking.delete(op["blocks"])
    elif kind == "merge":
        blocking.merge([tuple(p) for p in op["pairs"]])
    elif kind == "ogrid":
        blocking.ogrid(op["blocks"], through=[tuple(t) for t in op["through"]], offset=float(op["offset"]),
                       n_radial=int(op["n_radial"]), op=k)
    elif kind == "move":
        blocking.move_vertex(op["vertex"], op["position"])
    elif kind == "count":
        blocking.set_count(*op["edge"], int(op["n"]))
    elif kind == "law":
        blocking.set_law(*op["edge"], op["law"], linked=bool(op["linked"]))
    elif kind == "associate":
        blocking.associate(op["side"], op["surface"], op["patch"], op["patch_type"])
    elif kind == "associate_edge":
        blocking.associate_edge(*op["edge"], op["curve"], op["span"])
    elif kind == "auto_associate":
        if geometry is None:
            return "the geometry is not available here, so the faces were not tied automatically"
        association.associate_automatically(blocking, geometry, float(op["tolerance"]), bool(op["replace"]))
    elif kind == "zone":
        blocking.set_zone(op["blocks"], op["zone"])
    return None


def tie_split(blocking, made, helper):
    """Tie what a split made to a helper surface: the new vertices are moved onto it and every side made only of new
    vertices (the new inner faces) follows it. Without this the new faces stay flat between their corners and sag
    away from the round surface they should follow (on the sphere O-grid by up to 0.3 R, ledger 8)."""
    from aeroflowsim.blocking.shapes import from_spec
    if helper not in blocking.helpers:
        raise ValueError(f"there is no helper surface '{helper}' (add it before the split)")
    shape = from_spec(blocking.helpers[helper])
    new = set(made["vertices"].values())
    for v in sorted(new):
        blocking.move_vertex(v, shape.project(np.atleast_2d(blocking.vertices[v]))[0])
    for key in blocking.sides():
        if set(key) <= new:
            blocking.side_assoc[key] = {"surface": helper, "patch": "", "type": "wall"}


class BlockingHistory:
    """The ordered list of blocking operations of one geometry (empty = the geometry has no blocking)."""

    def __init__(self, operations=(), dim=3, axisymmetric=False, next_number=None):
        self.operations = []
        for op in operations:
            settings = {k: v for k, v in op.items() if k not in ("id", "type", "suppressed")}
            self.operations.append(make(op["type"], op.get("id", ""), op.get("suppressed", False), **settings))
        self.dim, self.axisymmetric = int(dim), bool(axisymmetric)
        numbers = [int(op["id"][1:]) for op in self.operations if op["id"][:1] == "k" and op["id"][1:].isdigit()]
        self.next_number = max(next_number or 1, max(numbers, default=0) + 1)

    def __bool__(self):
        return bool(self.operations)

    def __eq__(self, other):
        return isinstance(other, BlockingHistory) and self.to_dict() == other.to_dict()

    def add(self, kind, index=None, **settings) -> dict:
        """Append (or insert) an operation; it gets the next id "k<n>"."""
        op = make(kind, f"k{self.next_number}", **settings)
        self.next_number += 1
        self.operations.insert(len(self.operations) if index is None else index, op)
        return op

    def find(self, op_id) -> dict:
        for op in self.operations:
            if op["id"] == op_id:
                return op
        raise KeyError(op_id)

    def change(self, op_id, **settings):
        """Replace settings of an operation (checked)."""
        old = self.find(op_id)
        kept = {k: v for k, v in old.items() if k in DEFAULTS[old["type"]]}
        self.operations[self.operations.index(old)] = make(old["type"], op_id, old["suppressed"],
                                                           **{**kept, **settings})

    def remove(self, op_id):
        self.operations.remove(self.find(op_id))

    def copy(self) -> "BlockingHistory":
        return BlockingHistory.from_dict(self.to_dict())

    def to_dict(self) -> dict:
        return {"dim": self.dim, "axisymmetric": self.axisymmetric, "next_number": self.next_number,
                "operations": copy.deepcopy(self.operations)}

    @classmethod
    def from_dict(cls, data) -> "BlockingHistory":
        data = data or {}
        return cls(data.get("operations", []), data.get("dim", 3), data.get("axisymmetric", False),
                   data.get("next_number"))

    def replay(self, geometry=None) -> tuple:
        """(Blocking, messages [(level, text)], id of the operation that failed or ""). Like the geometry replay, the
        first failing operation stops it (later ones depend on it) and becomes a message, never a crash."""
        blocking = Blocking(self.dim, self.axisymmetric)
        messages, failed = [], ""
        for op in self.operations:
            if op["suppressed"]:
                continue
            try:
                note = _apply(blocking, op, geometry)
                if note:
                    messages.append(("warning", f"{TITLES[op['type']]} ({op['id']}): {note}."))
            except Exception as error:
                text = str(error) or type(error).__name__
                messages.append(("error", f"{TITLES[op['type']]} ({op['id']}) failed: {text}"))
                failed = op["id"]
                break
        return blocking, messages, failed
