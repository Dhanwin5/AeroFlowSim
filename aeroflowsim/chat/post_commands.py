# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Post-processing in the chat: plain words -> a change of the SAME Scene the Results workspace draws (no Qt).

The chat has no picture code of its own. A Scene (gui/results_logic.py: field, colouring, contour lines, colour map
and range, mesh edges, vectors, streamlines, mirror, camera) is what the workbench's Results workspace draws, saves
and restores; a chat message only changes a few of its settings:

    "temperature with 20 levels"   -> field T, contour lines on, 20 levels
    "banded pressure, viridis"     -> field p, banded colouring, colour map viridis
    "Mach from 0.5 to 3"           -> typed colour range 0.5 ... 3 (display units)
    "streamlines" / "no streamlines", "vectors", "mesh edges", "mirror"
    "zoom on the nose" / "the wake" / "the body" / "whole domain"
    "Cp along the wall", "pressure along the axis", "residuals"          -> a plot instead of a contour
    "export csv" / "vtu" / "tecplot" / "png", "report"                   -> a file
    "integrals", "surfaces", "snapshots", "xy plot", "custom field"      -> that tab of the Results panel

`parse()` returns a command (a dict, JSON-able, stored with the chat's picture card) or None when the message is not
about the picture; `apply()` makes the new Scene from the last one; `zoom_box()` gives the region of the mesh to show
(the body framed with about three body lengths around it, or a part of it). Every value in the command is a word or
number from the user's text; the fields come from the result itself (post.fields).
"""

import re

from aeroflowsim.chat.catalogue import field_of

# words -> field names of post/fields.py (checked against the result's own fields before use)
FIELD_WORDS = (("total pressure", "p0"), ("stagnation pressure", "p0"), ("total temperature", "T0"),
               ("pressure coefficient", "Cp"), ("cp", "Cp"), ("mach", "M"), ("temperature", "T"),
               ("pressure", "p"), ("density", "rho"), ("velocity", "speed"), ("speed", "speed"),
               ("schlieren", "schlieren"), ("entropy", "s"), ("vorticity", "vorticity"), ("eddy viscosity", "mu_t"),
               ("nu tilde", "nu_tilde"), ("turbulent viscosity", "mu_t"))
COLOUR_MAPS = ("turbo", "viridis", "plasma", "inferno", "magma", "cividis", "jet", "coolwarm", "RdBu_r", "gray",
               "rainbow", "Spectral")
CMAP_WORDS = {"grey": "gray", "greyscale": "gray", "grayscale": "gray", "black and white": "gray",
              "blue to red": "coolwarm", "diverging": "RdBu_r"}
ZOOM_WORDS = (("whole domain", "all"), ("whole", "all"), ("zoom out", "all"), ("everything", "all"),
              ("far field", "all"), ("nose", "nose"), ("leading edge", "nose"), ("tip", "nose"),
              ("shock", "nose"), ("wake", "wake"), ("base", "tail"), ("trailing edge", "tail"), ("tail", "tail"),
              ("body", "body"), ("zoom in", "body"))
PLOT_WORDS = (("along the wall", "wall"), ("on the wall", "wall"), ("on the walls", "wall"), ("along the walls", "wall"), ("wall pressure", "wall"),
              ("surface pressure", "wall"), ("cp plot", "wall"), ("along the axis", "axis"),
              ("on the axis", "axis"), ("centre line", "axis"), ("center line", "axis"), ("centerline", "axis"),
              ("residual", "residuals"), ("convergence history", "residuals"), ("the mesh", "mesh"),
              ("show the grid", "mesh"))
EXPORTS = (("tecplot", "tecplot"), ("vtu", "vtu"), ("paraview", "vtu"), ("csv", "csv"), ("png", "png"),
           ("picture file", "png"), ("image", "png"), ("report", "report"), ("pdf", "report"))
TABS = (("integral", "Reports"), ("report definition", "Reports"), ("flux", "Reports"), ("force", "Reports"),
        ("surface", "Surfaces"), ("probe line", "Surfaces"), ("line probe", "Surfaces"), ("snapshot", "Snapshots"),
        ("side by side", "Snapshots"), ("xy plot", "XY plot"), ("x-y plot", "XY plot"), ("custom field", "Fields"),
        ("formula", "Fields"), ("animation", "Animation"))
NUMBER = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"


def _said(phrase, low):
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", low) is not None


def _on_off(word, low):
    """True / False / None: "streamlines" on, "no streamlines" / "without streamlines" / "hide ..." off."""
    if not _said(word, low):
        return None
    return not re.search(rf"\b(no|without|hide|remove|off|turn off)\s+(the\s+)?{re.escape(word)}", low)


def parse(text, fields=(), has_result=True) -> dict | None:
    """The picture command in `text`, or None. fields: the result's own field names (others are never set)."""
    low = " ".join(str(text).lower().split())
    cmd = {}
    for phrase, name in FIELD_WORDS:
        if _said(phrase, low) and (not fields or name in fields):
            cmd["field"] = name
            break
    if "field" not in cmd:
        name = field_of(low)
        if name and (not fields or name in fields):
            cmd["field"] = name
    for phrase, kind in PLOT_WORDS:
        if _said(phrase, low) or (phrase in ("residual",) and "residual" in low):
            cmd["plot"] = kind
            break
    m = re.search(rf"({NUMBER})\s*(contour\s+)?(levels|lines|isolines|contours)\b", low)
    if m:
        cmd.update(lines=True, n_levels=max(1, min(100, int(float(m.group(1))))))
    elif _on_off("contour lines", low) is not None or _on_off("isolines", low) is not None:
        cmd["lines"] = bool(_on_off("contour lines", low) or _on_off("isolines", low))
    m = re.search(rf"({NUMBER})\s*(colour\s+|color\s+)?bands\b", low)
    if m:
        cmd.update(colouring="banded", n_bands=max(2, min(64, int(float(m.group(1))))))
    elif _said("banded", low) or _said("bands", low):
        cmd["colouring"] = "banded"
    elif _said("cell values", low) or _said("flat", low):
        cmd["colouring"] = "flat"
    elif _said("smooth", low):
        cmd["colouring"] = "smooth"
    for word, cmap in list(CMAP_WORDS.items()) + [(c.lower(), c) for c in COLOUR_MAPS]:
        if _said(word, low):
            cmd["cmap"] = cmap
            break
    m = re.search(rf"(?:from|between|range)\s+({NUMBER})\s*(?:to|and|-|\.\.\.?)\s*({NUMBER})", low)
    if m and ("field" in cmd or "range" in low or "colour" in low or "color" in low):
        lo, hi = float(m.group(1)), float(m.group(2))
        if hi > lo:
            cmd.update(vmin=lo, vmax=hi)
    if _said("automatic range", low) or _said("auto range", low):
        cmd["auto_range"] = True
    if _said("log scale", low) or _said("logarithmic", low):
        cmd["log"] = True
    for word, key in (("streamlines", "streamlines"), ("vectors", "vectors"), ("arrows", "vectors"),
                      ("mesh edges", "edges"), ("mesh lines", "edges"), ("grid lines", "edges"),
                      ("mirror", "mirror"), ("mirrored", "mirror")):
        state = _on_off(word, low)
        if state is not None and key not in cmd:
            cmd[key] = state
    if _said("streamline", low) and "streamlines" not in cmd:
        cmd["streamlines"] = _on_off("streamline", low)
    if "zoom" in low or _said("frame", low) or _said("show the whole", low) or _said("whole domain", low):
        for phrase, where in ZOOM_WORDS:
            if _said(phrase, low):
                cmd["zoom"] = where
                break
        else:
            cmd["zoom"] = "body"
    elif re.search(r"\b(around|near|at|on)\s+the\s+(nose|wake|tail|base|body|leading edge|trailing edge)\b", low) \
            and "plot" not in cmd:
        for phrase, where in ZOOM_WORDS:
            if re.search(rf"\b(around|near|at|on)\s+the\s+{re.escape(phrase)}\b", low):
                cmd["zoom"] = where
                break
    if re.search(r"\b(export|save|write|download)\b", low):
        for word, kind in EXPORTS:
            if _said(word, low) or (word == "csv" and "spreadsheet" in low):
                cmd["export"] = kind
                break
    elif _said("report", low) and not _said("report definition", low):
        cmd["export"] = "report"
    for word, tab in TABS:
        if word in low and not cmd.get("export"):
            cmd["tab"] = tab
            break
    if _said("probe", low) and "tab" not in cmd:
        cmd["probe"] = True
    if not cmd:
        return None
    if set(cmd) <= {"field"} and not re.search(r"\b(show|plot|draw|contour|picture|colour|color|display|see)\b", low):
        return None                         # a field word alone ("pressure ratio of 3") is not a picture request
    return cmd


SCENE_KEYS = {"lines": "contour_lines", "n_levels": "n_levels", "n_bands": "n_bands", "cmap": "cmap",
              "log": "log_scale", "streamlines": "streamlines", "vectors": "vectors", "edges": "edges",
              "mirror": "mirror", "field": "field"}
COLOURING = {"banded": "Banded", "flat": "Cell values", "smooth": "Smooth (node values)"}


def apply(scene: dict, cmd: dict) -> dict:
    """The new Scene (as a dict, results_logic.Scene.to_dict()) after a command. The camera is set by the view."""
    from aeroflowsim.gui.results_logic import RANGE_AUTO, RANGE_TYPED, Scene
    out = Scene.from_dict(dict(scene or {})).to_dict()
    for key, scene_key in SCENE_KEYS.items():
        if key in cmd:
            out[scene_key] = cmd[key]
    if "colouring" in cmd:
        out["colouring"] = COLOURING[cmd["colouring"]]
    if "n_levels" in cmd:
        out["levels"] = []
    if "vmin" in cmd and "vmax" in cmd:
        out.update(range_mode=RANGE_TYPED, vmin=cmd["vmin"], vmax=cmd["vmax"])
    elif cmd.get("auto_range") or ("field" in cmd and cmd["field"] != (scene or {}).get("field")):
        out.update(range_mode=RANGE_AUTO, vmin=None, vmax=None)
    if cmd.get("streamlines"):
        out.setdefault("stream_n", 30)
    return out


def describe(cmd: dict, field_titles=None) -> str:
    """What the command did, in words for the card ("Temperature, 20 contour lines, zoomed on the nose")."""
    titles = field_titles or {}
    parts = []
    if "field" in cmd:
        parts.append(titles.get(cmd["field"], cmd["field"]))
    if cmd.get("lines"):
        parts.append(f"{cmd.get('n_levels', 12)} contour lines" if "n_levels" in cmd else "contour lines")
    elif cmd.get("lines") is False:
        parts.append("no contour lines")
    if "colouring" in cmd:
        parts.append({"banded": f"{cmd.get('n_bands', 12)} colour bands" if "n_bands" in cmd else "banded",
                      "flat": "cell values", "smooth": "smooth"}[cmd["colouring"]])
    if "cmap" in cmd:
        parts.append(f"colour map {cmd['cmap']}")
    if "vmin" in cmd:
        parts.append(f"colour range {cmd['vmin']:g} to {cmd['vmax']:g}")
    for key, word in (("streamlines", "streamlines"), ("vectors", "velocity vectors"), ("edges", "mesh edges"),
                      ("mirror", "mirrored about the axis"), ("log", "log scale")):
        if key in cmd:
            parts.append(word if cmd[key] else f"no {word}")
    if "zoom" in cmd:
        parts.append({"all": "the whole domain", "body": "framed on the body", "nose": "zoomed on the nose",
                      "wake": "zoomed on the wake", "tail": "zoomed on the base"}[cmd["zoom"]])
    return ", ".join(parts)


# ---------------------------------------------------------------------------------- framing

BODY_TYPES = ("wall", "slip wall", "slip_wall", "no-slip wall", "viscous wall", "isothermal wall", "adiabatic wall")
UPSTREAM, DOWNSTREAM, SIDE = 0.75, 1.5, 0.9      # [body lengths] of the default frame around a body (shock and wake)


def body_box(mesh):
    """(xmin, xmax, ymin, ymax) [m] of the body in a free stream, or None (a nozzle, a duct: the domain is the frame).

    From the mesher's own record (mesh.info["body_bbox"] = [x0, y0, x1, y1], Gmsh external domains) or the wall
    patches; only when the body is small next to the domain (less than a third of it in both directions)."""
    import numpy as np
    bbox = (mesh.info or {}).get("body_bbox") if hasattr(mesh, "info") else None
    if bbox is not None and len(bbox) == 4:
        box = (float(bbox[0]), float(bbox[2]), float(bbox[1]), float(bbox[3]))
    else:
        faces = [np.arange(p.start, p.start + p.count) for p in getattr(mesh, "patches", ())
                 if str(p.type).lower() in BODY_TYPES]
        if not faces:
            return None
        nodes = mesh.nodes[np.unique(mesh.face_nodes[np.concatenate(faces)][:, :2].ravel()), :2]
        box = (float(nodes[:, 0].min()), float(nodes[:, 0].max()), float(nodes[:, 1].min()), float(nodes[:, 1].max()))
    lo, hi = mesh.nodes[:, :2].min(axis=0), mesh.nodes[:, :2].max(axis=0)
    if (box[1] - box[0]) > (hi[0] - lo[0]) / 3.0 or (box[3] - box[2]) > (hi[1] - lo[1]) / 3.0:
        return None                                     # the body fills the domain: show all of it
    return box


def zoom_box(mesh, where="body", mirror=False):
    """(xmin, xmax, ymin, ymax) [m] to show, or None for the whole domain.

    body: the body with about three body lengths of flow around it (UPSTREAM in front for the shock, DOWNSTREAM
    behind for the wake, SIDE above and below); nose / tail: the front / rear 40 % of the body; wake: behind it.
    mirror: the picture shows y < 0 too (an axisymmetric result mirrored about the axis)."""
    if where == "all":
        return None
    box = body_box(mesh)
    if box is None:
        return None
    x0, x1, y0, y1 = box
    length = max(x1 - x0, y1 - y0, 1e-12)
    lo_y = min(float(mesh.nodes[:, 1].min()), 0.0)
    if where == "nose":
        out = [x0 - 0.3 * length, x0 + 0.5 * length, y0 - 0.25 * length, y1 + 0.25 * length]
    elif where == "tail":
        out = [x1 - 0.5 * length, x1 + 0.5 * length, y0 - 0.25 * length, y1 + 0.25 * length]
    elif where == "wake":
        out = [x1 - 0.2 * length, x1 + 2.5 * length, y0 - 0.6 * length, y1 + 0.6 * length]
    else:
        out = [x0 - UPSTREAM * length, x1 + DOWNSTREAM * length, y0 - SIDE * length, y1 + SIDE * length]
    if getattr(mesh, "axisymmetric", False) or (mesh.info or {}).get("half_domain"):
        out[2] = -out[3] if mirror else max(out[2], lo_y)
    return tuple(out)


def default_seeds(mesh, box=None, n=30) -> list:
    """Streamline seeds [[x, y]] [m]: a vertical rake just inside the left edge of the region shown (the flow comes
    from the left in every template), so "streamlines" alone gives a useful picture."""
    import numpy as np
    lo, hi = mesh.nodes[:, :2].min(axis=0), mesh.nodes[:, :2].max(axis=0)
    x0, x1, y0, y1 = box if box is not None else (lo[0], hi[0], lo[1], hi[1])
    y0 = max(y0, float(lo[1]))
    x = x0 + 0.02 * (x1 - x0)
    return [[float(x), float(y)] for y in np.linspace(y0 + 0.01 * (y1 - y0), y1 - 0.01 * (y1 - y0), n)]
