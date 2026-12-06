# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Results on demand in the chat. Every number and picture here comes from the project's saved results, through the
same code the workbench, the report and the AI connector use (checks.run_verdict, post/pictures.py, post/export.py,
post/report.py, api.search_docs). Nothing here reads anything a brain wrote.

* `run_record()` - what a result card stores in chat.jsonl: verdict, key numbers (SI), cells, inputs, run number,
  the snapshot that keeps this run (post/snapshots.py), the fingerprint (to label it out of date later).
* `number_rows()` - the key numbers in the user's display units; the ones the user asked about first.
* `picture()` - PNG of a contour, wall distribution, residual history, line along the axis or the mesh.
* `compare_rows()` - two runs side by side, and the inputs that differ.
* `export()`, `report()` - files in the project's results folder (new names every time).
* `explain()` - matching sections of the user guide / theory manual / gap register, with where they come from.
"""

import io
import math
from pathlib import Path

import numpy as np

from aeroflowsim.chat.catalogue import matches

SNAPSHOT_PREFIX = "Chat run "
FIELD_TITLES = {"M": "Mach number", "p": "Pressure", "T": "Temperature", "rho": "Density", "p0": "Total pressure",
                "Cp": "Pressure coefficient", "speed": "Velocity", "schlieren": "Schlieren", "u": "Velocity x"}
PICTURE_KINDS = ("contour", "wall", "residuals", "axis", "mesh", "surface")


def _num(value, digits=8):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return float(f"{value:.{digits}g}") if math.isfinite(value) else None


def readable(value, unit, digits=4, prefs=None) -> tuple[str, str]:
    """(text, unit) as the workbench writes a number (gui.logic.readable, display units), but never "2.165e+04":
    numbers from 1,000 up to a million are written out (21650)."""
    from aeroflowsim.gui.logic import readable as workbench
    text, shown = workbench(value, unit, digits, prefs=prefs)
    if "e+0" in text:
        try:
            number = float(text)
        except ValueError:
            return text, shown
        if 1e3 <= abs(number) < 1e6:
            text = f"{number:.0f}"
    return text, shown


def label_of(name: str) -> str:
    """A readable name of a key number ("F_vacuum" -> "Thrust (vacuum)"), from the workbench's own labels."""
    from aeroflowsim.gui.logic import KEY_RESULTS
    labels = dict(KEY_RESULTS)
    labels.update({"mdot_theory": "Mass flow (isentropic theory)", "M_throat": "Throat Mach number",
                   "T_exit": "Exit temperature", "u_exit": "Exit velocity", "area_ratio": "Area ratio",
                   "Cf": "Thrust coefficient Cf", "lift": "Lift per unit span", "drag": "Drag per unit span",
                   "mdot_inlet": "Mass flow at the inlet", "mdot_throat": "Mass flow at the throat",
                   "mdot_exit": "Mass flow at the exit", "d_inlet": "Inlet diameter", "d_throat": "Throat diameter",
                   "d_exit": "Exit diameter", "length": "Nozzle length", "x_throat": "Throat position",
                   "A_ref": "Reference area", "L_ref": "Reference length", "q_inf": "Free-stream dynamic pressure",
                   "Fx": "Force x", "Fy": "Force y"})
    return labels.get(name, name.replace("_", " "))


# Key numbers that describe the set-up or the run rather than the flow: listed last, under "more".
SETUP_NUMBERS = ("d_inlet", "d_throat", "d_exit", "length", "x_throat", "A_ref", "L_ref", "q_inf", "wall_time",
                 "positivity_events", "cfl_final", "Fx", "Fy")


def run_record(project, payload, run_number, snapshot=None) -> dict:
    """The JSON-able summary of a finished run that a result card stores."""
    from aeroflowsim.api import _plain
    from aeroflowsim.checks import run_verdict
    result = payload["result"]
    status, verdict = run_verdict(result, payload.get("checks", []))
    numbers = {} if status == "diverged" else {k: [_num(v), u] for k, (v, u) in result.key_numbers.items()}
    record = project.steps.get("run") or {}
    return {"run": run_number, "status": status, "verdict": verdict, "iterations": int(result.iterations),
            "run_s": _num((project.steps.get("run") or {}).get("run_s") or (result.info or {}).get("wall_time_s"), 4),
            "key_numbers": numbers, "cells": (project.steps.get("mesh") or {}).get("cells"),
            "fingerprint": record.get("fingerprint"), "snapshot": snapshot, "inputs": _plain(dict(project.values)),
            "template": project.case.name}


def number_rows(record, asked=(), prefs=None) -> list:
    """[{"label", "value", "unit", "asked", "setup"}] in display units; asked numbers first, set-up numbers last."""
    rows = []
    for name, (value, unit) in (record.get("key_numbers") or {}).items():
        if value is None:
            continue
        text, shown = readable(value, unit, 4, prefs=prefs)
        rows.append({"key": name, "label": label_of(name), "value": text, "unit": "" if shown in ("-", "") else shown,
                     "asked": matches(name, asked), "setup": name in SETUP_NUMBERS})
    return sorted(rows, key=lambda r: (not r["asked"], r["setup"]))


def freshness(project, record) -> str:
    """"current", "out_of_date" (the run of this card, but inputs changed since) or "earlier" (an older run)."""
    current = (project.steps.get("run") or {}).get("fingerprint")
    if record.get("fingerprint") and record["fingerprint"] != current:
        return "earlier"
    return "current" if project.status("run") == "ok" else "out_of_date"


# ---------------------------------------------------------------------------------- pictures

def _solution(project, snapshot=None):
    """The post-processing Solution of the current result, or of a snapshot ON ITS OWN MESH (a finer-mesh run)."""
    from aeroflowsim.post.solution import Solution
    if not snapshot:
        return Solution.from_project(project)
    return Solution.from_payload(_mesh(project, snapshot), _payload(project, snapshot), case=project.case,
                                 base=project.folder, name=snapshot, custom_fields=getattr(project, "custom_fields", {}))


def _payload(project, snapshot=None):
    if snapshot:
        from aeroflowsim.post.snapshots import snapshot_path
        from aeroflowsim.result_io import load_run
        return load_run(snapshot_path(project, snapshot))
    return project.load_results()


def _mesh(project, snapshot=None):
    if snapshot:
        from aeroflowsim.post.snapshots import snapshot_mesh
        return snapshot_mesh(project, snapshot)
    return project.load_mesh()


def picture_fields(project, snapshot=None) -> list:
    """Fields that can be shown as a picture: [(name, label)] (2D: the flow fields; 1D: the solution fields)."""
    payload = _payload(project, snapshot)
    if payload is None:
        return []
    result = payload["result"]
    order = ["M", "p", "T", "rho", "p0", "Cp", "speed", "schlieren", "u"]
    if "mesh1d" in payload or not hasattr(_mesh(project, snapshot), "patches"):
        return [(k, f.label) for k, f in result.fields.items()]
    names = [n for n in order if n in result.fields or n in ("Cp", "speed", "schlieren")]
    if "Cp" in names and "q_inf" not in result.key_numbers:
        names.remove("Cp")
    return [(n, FIELD_TITLES.get(n, n)) for n in names]


def _picture_3d(sol, kind, name, convert, scene=None, zoom=None):
    """3D results off-screen (matplotlib, no VTK): "contour" = the field on the slice through the middle of the walls
    (post/pictures.slice_picture), framed on the body like a 2D picture; "surface" = the walls coloured by the field,
    seen from the side and from 30 deg above (post/view3d.patch_surface)."""
    from aeroflowsim.post.fields import field_info, node_values
    if scene:
        name = scene.get("field") or name
    if kind == "contour":
        from aeroflowsim.chat.post_commands import zoom_box
        from aeroflowsim.post.pictures import slice_picture
        fig = slice_picture(sol, name, axis=2, cmap=(scene or {}).get("cmap", "turbo"), unit_convert=convert)
        box = zoom_box(sol.mesh, zoom or "body")
        if box is not None:
            ax = fig.axes[0]
            ax.set_xlim(box[0], box[1])
            ax.set_ylim(box[2], box[3])
        return _png(fig), fig.axes[0].get_title()
    from matplotlib.figure import Figure
    from aeroflowsim.post.view3d import patch_surface
    walls = [p.name for p in sol.mesh.patches if p.type == "wall"]
    if not walls:
        raise ValueError("This 3D result has no wall to colour.")
    values = node_values(sol, name)
    info = field_info(sol, name)
    unit = info.unit
    if convert:
        values, unit = convert(values, unit)
    surf = patch_surface(sol.mesh, walls, values)
    fig = Figure(figsize=(7.0, 4.2), dpi=110, layout="constrained")
    ax = fig.add_subplot(projection="3d")
    art = ax.plot_trisurf(surf.points[:, 0], surf.points[:, 1], surf.points[:, 2], triangles=surf.triangles,
                          cmap=(scene or {}).get("cmap", "turbo"), linewidth=0.0, antialiased=False)
    art.set_array(surf.values[surf.triangles].mean(axis=1))
    span = np.ptp(surf.points, axis=0).max() / 2
    mid = surf.points.min(axis=0) + np.ptp(surf.points, axis=0) / 2
    for setter, c in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), mid):
        setter(c - span, c + span)
    ax.view_init(elev=30, azim=-60)
    ax.set_xlabel("x [m]")
    ax.set_ylabel("y [m]")
    ax.set_zlabel("z [m]")
    fig.colorbar(art, ax=ax, shrink=0.7, label=f"{info.label} [{unit}]" if unit not in ("", "-") else info.label)
    title = f"{info.label} on the walls"
    ax.set_title(title)
    return _png(fig), title


def available_pictures(project, snapshot=None) -> list:
    """The picture kinds this result has (for the chips under a result)."""
    payload = _payload(project, snapshot)
    if payload is None:
        return []
    result = payload["result"]
    series = getattr(result, "series", {}) or {}
    mesh = _mesh(project, snapshot)
    two_d = hasattr(mesh, "patches")
    if two_d and getattr(mesh, "dim", 2) == 3:          # 3D: a slice through the body, the walls, the residuals
        return ["contour", "surface"] + (["residuals"] if len(result.residuals) else [])
    kinds = ["contour"]
    if two_d and "wall_x" in series and ("wall_p" in series or "wall_Cp" in series):
        kinds.append("wall")
    if len(result.residuals):
        kinds.append("residuals")
    if two_d:
        kinds += ["axis", "mesh"]
    return kinds


def _png(fig) -> bytes:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    FigureCanvasAgg(fig)
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=110, facecolor="white")
    return buffer.getvalue()


def _convert(prefs):
    if prefs is None:
        return None

    def convert(values, unit):
        if prefs.unit_for(unit) is None:
            return values, unit
        shown, name = prefs.display(np.asarray(values), unit)
        return np.asarray(shown), name
    return convert


def picture(project, kind, field=None, snapshot=None, prefs=None, scene=None, zoom=None) -> tuple[bytes, str]:
    """(PNG bytes, title) of a picture of the project's result (or of a snapshot = an earlier run).

    2D contours draw the chat's Scene (gui/results_logic.Scene as a dict: the same settings the Results workspace
    draws: field, colouring, contour lines, colour map and range, mesh edges, streamlines, mirror) framed by
    `zoom` (chat/post_commands.zoom_box: "body" = the body with about three body lengths around it, the default)."""
    from matplotlib.figure import Figure
    if kind == "xy" and isinstance(scene, dict) and "points" in scene:
        return xy_picture(scene)
    payload = _payload(project, snapshot)
    if payload is None:
        raise ValueError("There is no result yet: run it first.")
    result = payload["result"]
    mesh = _mesh(project, snapshot)
    two_d = hasattr(mesh, "patches")
    convert = _convert(prefs)
    if kind == "residuals":
        fig = Figure(figsize=(7.0, 3.2), dpi=110, layout="constrained")
        ax = fig.add_subplot()
        series = getattr(result, "series", {}) or {}
        names = [k for k in series if k.startswith("residual_")]
        if names:
            for k in names:
                ax.semilogy(np.arange(1, len(series[k]) + 1), series[k], lw=1.2, label=k[len("residual_"):])
            ax.legend(fontsize=7)
        else:
            ax.semilogy(np.arange(1, len(result.residuals) + 1), result.residuals, lw=1.5)
        ax.set_xlabel("iteration")
        ax.set_ylabel("normalised residual")
        ax.grid(alpha=0.3)
        title = "Convergence history (residuals)"
        ax.set_title(title)
        return _png(fig), title
    if kind == "mesh":
        if not two_d:
            raise ValueError("A picture of the mesh is for 2D results; this is a 1D mesh of cells along x.")
        from aeroflowsim.post.pictures import mesh_picture
        fig = mesh_picture(mesh)
        return _png(fig), f"Mesh: {mesh.n_cells:,} cells"
    if kind == "wall":
        series = getattr(result, "series", {}) or {}
        if "wall_x" not in series:
            raise ValueError("This result has no wall distribution.")
        fig = Figure(figsize=(7.0, 3.2), dpi=110, layout="constrained")
        ax = fig.add_subplot()
        x = np.asarray(series["wall_x"])
        if "wall_Cp" in series:
            y, label, title = np.asarray(series["wall_Cp"]), "Cp", "Pressure coefficient Cp along the wall"
            ax.invert_yaxis()
        else:
            y, unit = np.asarray(series["wall_p"]), "Pa"
            if convert:
                y, unit = convert(y, unit)
            label, title = f"wall pressure [{unit}]", "Pressure along the wall"
        xs, xunit = (convert(x, "m") if convert else (x, "m"))
        order = np.argsort(xs) if "wall_Cp" not in series else np.arange(len(xs))
        ax.plot(xs[order], y[order], ".", ms=3)
        ax.set_xlabel(f"x [{xunit}]")
        ax.set_ylabel(label)
        ax.grid(alpha=0.3)
        ax.set_title(title)
        return _png(fig), title
    name = field or "M"
    if not two_d:                                   # 1D: the field along x, with the exact / isentropic reference
        if name not in result.fields:
            name = next(iter(result.fields))
        f = result.fields[name]
        values, unit = np.asarray(f.values), f.unit
        x = np.asarray(payload["mesh1d"].x if "mesh1d" in payload else mesh.x)
        if len(x) != len(values):
            x = 0.5 * (x[1:] + x[:-1])
        if convert:
            values, unit = convert(values, unit)
            x, xunit = convert(x, "m")
        else:
            xunit = "m"
        fig = Figure(figsize=(7.0, 3.2), dpi=110, layout="constrained")
        ax = fig.add_subplot()
        ax.plot(x, values, lw=1.8, label="AeroFlowSim")
        reference = payload.get("reference") or {}
        if name in reference:
            ref = np.asarray(reference[name].values)
            if convert:
                ref, _u = convert(ref, f.unit)
            ax.plot(x[:len(ref)], ref, "--", lw=1.2, label="theory (isentropic / normal shock)")
            ax.legend(fontsize=8)
        ax.set_xlabel(f"x [{xunit}]")
        ax.set_ylabel(f"{f.label} [{unit}]" if unit not in ("", "-") else f.label)
        ax.grid(alpha=0.3)
        title = f"{f.label} along the nozzle"
        ax.set_title(title)
        return _png(fig), title
    sol = _solution(project, snapshot)
    if mesh.dim == 3 and kind in ("contour", "surface"):
        return _picture_3d(sol, kind, field or "M", convert, scene, zoom)
    if kind == "axis":
        from aeroflowsim.post.fields import field_info
        from aeroflowsim.post.sampling import values_at
        lo, hi = mesh.nodes[:, 0].min(), mesh.nodes[:, 0].max()
        y0 = 0.0 if mesh.nodes[:, 1].min() <= 1e-12 else 0.5 * (mesh.nodes[:, 1].min() + mesh.nodes[:, 1].max())
        x = np.linspace(lo, hi, 400)
        pts = np.column_stack([x, np.full_like(x, y0 + 1e-9 * max(hi - lo, 1e-12)), np.zeros_like(x)])
        v = np.asarray(values_at(sol, name, pts), dtype=float)
        info = field_info(sol, name)
        unit = info.unit
        if convert:
            v, unit = convert(v, unit)
            x, xunit = convert(x, "m")
        else:
            xunit = "m"
        fig = Figure(figsize=(7.0, 3.2), dpi=110, layout="constrained")
        ax = fig.add_subplot()
        ax.plot(x, v, lw=1.6)
        ax.set_xlabel(f"x [{xunit}]")
        ax.set_ylabel(f"{info.label} [{unit}]" if unit not in ("", "-") else info.label)
        ax.grid(alpha=0.3)
        where = "the axis" if y0 == 0.0 else "the centre line"
        title = f"{info.label} along {where}"
        ax.set_title(title)
        return _png(fig), title
    from aeroflowsim.chat.post_commands import default_seeds, zoom_box
    from aeroflowsim.gui.results_logic import BANDED, RANGE_TYPED, Scene, contour_levels
    from aeroflowsim.post.fields import field_info, node_values
    from aeroflowsim.post.pictures import field_picture
    sc = Scene.from_dict(scene or {"field": name, "mirror": bool(sol.axisymmetric)})
    if field:
        sc.field = field
    name = sc.field
    mirror = bool(sc.mirror) if scene is not None else bool(sol.axisymmetric)
    box = zoom_box(mesh, zoom or "body", mirror)
    info = field_info(sol, name)
    values, _u = (convert(node_values(sol, name), info.unit) if convert else (node_values(sol, name), info.unit))
    vmin = vmax = None
    if sc.range_mode == RANGE_TYPED and sc.vmin is not None and sc.vmax is not None and sc.vmax > sc.vmin:
        vmin, vmax = sc.vmin, sc.vmax
    lines = None
    if sc.contour_lines:
        xy = mesh.nodes[:, :2]
        inside = np.ones(len(xy), bool) if box is None else (
            (xy[:, 0] >= box[0]) & (xy[:, 0] <= box[1]) & (xy[:, 1] <= box[3]) & (xy[:, 1] >= min(box[2], 0.0)))
        shown = np.asarray(values)[inside] if inside.any() else np.asarray(values)
        lines = contour_levels(sc, float(np.nanmin(shown)) if vmin is None else vmin,
                               float(np.nanmax(shown)) if vmax is None else vmax)
    seeds = None
    if sc.streamlines:
        seeds = (sc.stream_points or default_seeds(mesh, box, max(sc.stream_n, 10)), 1.0)
    fig = field_picture(sol, name, cmap=sc.cmap, mirror=mirror, unit_convert=convert, box=box, vmin=vmin, vmax=vmax,
                        levels=lines, n_fill=(max(sc.n_bands, 2) + 1) if sc.colouring == BANDED else 41,
                        edges=sc.edges, streamlines=seeds, log=sc.log_scale)
    return _png(fig), fig.axes[0].get_title()


# ---------------------------------------------------------------------------------- compare, export, report, docs

def compare_rows(a, b, prefs=None, case=None) -> dict:
    """Two run records side by side: {"numbers": [...], "inputs": [...]} in display units."""
    numbers = []
    na, nb = a.get("key_numbers") or {}, b.get("key_numbers") or {}
    for name in [k for k in na if k in nb and k not in SETUP_NUMBERS]:
        (va, unit), (vb, _u) = na[name], nb[name]
        if va is None or vb is None:
            continue
        ta, shown = readable(va, unit, 4, prefs=prefs)
        tb, _s = readable(vb, unit, 4, prefs=prefs)
        change = f"{100.0 * (vb - va) / abs(va):+.3g} %" if va else ""
        numbers.append({"label": label_of(name), "a": ta, "b": tb, "unit": "" if shown in ("-", "") else shown,
                        "change": change})
    inputs = []
    params = {p.name: p for p in case.parameters()} if case is not None else {}
    ia, ib = a.get("inputs") or {}, b.get("inputs") or {}
    from aeroflowsim.chat.plan import value_text
    for key in ia:
        if key in ib and ia[key] != ib[key] and key in params:
            p = params[key]
            ta, unit = value_text(p, ia[key], prefs)
            tb, _u = value_text(p, ib[key], prefs)
            inputs.append({"label": p.label, "a": ta, "b": tb, "unit": unit})
    return {"numbers": numbers, "inputs": inputs, "a": a.get("run"), "b": b.get("run"),
            "verdicts": [a.get("verdict"), b.get("verdict")]}


# Key numbers that only matter for viscous runs (left out of a series table of inviscid runs, where they are zero)
VISCOUS_NUMBERS = ("drag_friction", "Cd_friction", "y_plus_max", "y_plus_mean", "wall_heat")


def series_table(records, series, prefs=None, asked=()) -> dict:
    """The answer to a series: one column per run ("Mach 1", "Mach 3"), one row per key number, every number from
    the runs' own records, in ONE display unit per row (the unit of the row's largest value).

    Returns {"label", "columns", "runs", "verdicts", "rows": [{"label", "unit", "values", "asked"}]}."""
    from aeroflowsim.chat.session import series_item
    columns = [series_item(series['label'], (r.get('series') or {}).get('text') or t)
               for r, t in zip(records, list(series.get("texts", [])) + [""] * len(records))]
    names = []
    for r in records:
        for name in (r.get("key_numbers") or {}):
            if name not in names and name not in SETUP_NUMBERS:
                names.append(name)
    viscous = any((r.get("inputs") or {}).get("flow_model", "Euler") != "Euler" for r in records)
    rows = []
    for name in names:
        if name in VISCOUS_NUMBERS and not viscous:
            continue
        values = [((r.get("key_numbers") or {}).get(name) or [None, ""])[0] for r in records]
        unit = next(((r.get("key_numbers") or {}).get(name) or [None, ""])[1] for r in records
                    if (r.get("key_numbers") or {}).get(name))
        if all(v is None for v in values):
            continue
        big = max((abs(v) for v in values if v is not None), default=0.0)
        _t, shown = readable(big if big else 0.0, unit, 4, prefs=prefs)
        scale = None
        if big:
            text_big, _s = readable(big, unit, 12, prefs=prefs)
            try:
                scale = float(text_big) / big
            except ValueError:
                scale = None
        texts = []
        for v in values:
            if v is None:
                texts.append("-")
            elif scale is None:
                texts.append(readable(v, unit, 4, prefs=prefs)[0])
            else:
                texts.append(f"{v * scale:.4g}")
        rows.append({"key": name, "label": label_of(name), "unit": "" if shown in ("-", "") else shown,
                     "values": texts, "asked": matches(name, asked)})
    rows.sort(key=lambda r: not r["asked"])
    return {"label": series["label"], "columns": columns, "runs": [r["run"] for r in records],
            "verdicts": [r.get("verdict") or r.get("status") for r in records],
            "snapshots": [r.get("snapshot") for r in records], "rows": rows,
            "complete": len(records) == len(series.get("values", records))}


def series_points(records, series, table, prefs=None) -> dict | None:
    """The XY plot of a finished series: the asked number (else the first key number of the table) against the swept
    input, both in display units, every point a run's own number. None when the swept input is not a number."""
    from aeroflowsim.chat.plan import value_text
    if not table.get("rows") or len(records) < 2:
        return None
    row = next((r for r in table["rows"] if r.get("asked")), table["rows"][0])
    xs, ys = [], []
    case = None
    for r in records:
        x = (r.get("inputs") or {}).get(series["field"])
        y = ((r.get("key_numbers") or {}).get(row["key"]) or [None])[0]
        if isinstance(x, (int, float)) and y is not None:
            xs.append(float(x))
            ys.append(float(y))
    if len(xs) < 2:
        return None
    unit_x = unit_y = ""
    try:
        from aeroflowsim.discovery import load_case
        case = load_case(f"cases/{records[0].get('template')}") if records[0].get("template") else None
    except Exception:           # noqa: BLE001 - no case: SI values
        case = None
    q = next((p for p in case.parameters() if p.name == series["field"]), None) if case is not None else None
    if q is not None:
        shown = [value_text(q, x, prefs) for x in xs]
        xs = [float(str(t).replace(",", "")) for t, _u in shown]
        unit_x = shown[0][1]
    unit = ((records[0].get("key_numbers") or {}).get(row["key"]) or [None, ""])[1]
    if prefs is not None and prefs.unit_for(unit) is not None:
        ys = [float(prefs.display(y, unit)[0]) for y in ys]
        unit_y = prefs.display(1.0, unit)[1]
    else:
        unit_y = "" if unit in ("", "-") else unit
    return {"points": {"x": xs, "y": ys}, "xlabel": f"{series['label']}" + (f" [{unit_x}]" if unit_x else ""),
            "ylabel": row["label"] + (f" [{unit_y}]" if unit_y else ""), "title": f"{row['label']} against "
            f"{series['label'].lower()}", "run": None, "snapshot": None, "field": None}


def xy_picture(request) -> tuple[bytes, str]:
    """(PNG, title) of an XY card (points from the runs, see series_points)."""
    from matplotlib.figure import Figure
    pts = request["points"]
    fig = Figure(figsize=(7.0, 3.4), dpi=110, layout="constrained")
    ax = fig.add_subplot()
    ax.plot(pts["x"], pts["y"], "o-", lw=1.6)
    ax.set_xlabel(request.get("xlabel", ""))
    ax.set_ylabel(request.get("ylabel", ""))
    ax.grid(alpha=0.3)
    ax.set_title(request.get("title", ""))
    return _png(fig), request.get("title", "")


def _unique(path: Path) -> Path:
    from aeroflowsim.api import _unique as unique
    return unique(path)


def export(project, fmt) -> Path:
    """Export the current result: csv (cell values; 1D: fields.csv), vtu (ParaView) or tecplot (ASCII .dat). A new
    file every time."""
    from aeroflowsim.post import export as ex
    if project.load_results() is None:
        raise ValueError("There is no result yet: run it first.")
    folder = project.results_dir / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    mesh = project.load_mesh()
    if mesh is None or not hasattr(mesh, "patches"):
        source = project.results_dir / "fields.csv"
        if fmt != "csv" or not source.is_file():
            raise ValueError("A 1D result is exported as CSV (fields.csv of the run).")
        path = _unique(folder / "fields.csv")
        path.write_bytes(source.read_bytes())
        return path
    sol = _solution(project)
    if fmt == "vtu":
        return Path(ex.fields_vtu(sol, _unique(folder / "fields.vtu")))
    if fmt == "tecplot":
        return Path(ex.fields_tecplot(sol, _unique(folder / "fields.dat")))
    return Path(ex.fields_csv(sol, _unique(folder / "fields_cell.csv"), location="cell"))


def export_picture(project, picture_data, prefs=None) -> Path:
    """The chat's current picture (a picture card's data: kind, field, snapshot, scene, zoom) as a PNG file."""
    png, _title = picture(project, picture_data.get("kind", "contour"), picture_data.get("field"),
                          picture_data.get("snapshot"), prefs, picture_data.get("scene"), picture_data.get("zoom"))
    folder = project.results_dir / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    path = _unique(folder / f"{picture_data.get('field') or picture_data.get('kind', 'picture')}.png")
    path.write_bytes(png)
    return path


def report(project, prefs=None) -> list:
    """The automatic HTML report of the project (the same as Tools > Project report)."""
    from aeroflowsim.post.report import write_report
    return [Path(p) for p in write_report(project, _unique(project.results_dir / "report_chat"), formats=("html",),
                                          prefs=prefs)]


def explain(text, max_results=3) -> list:
    """Matching sections of the documentation: [{"file", "section", "snippet"}] (shown with their source)."""
    from aeroflowsim.api import search_docs
    stop = {"what", "does", "how", "why", "the", "is", "a", "an", "of", "to", "do", "you", "can", "me", "about", "tell",
            "explain", "please", "this", "it", "are", "and", "in", "for", "with"}
    import re
    words = [w for w in re.findall(r"[a-z0-9+]+", text.lower()) if w not in stop and len(w) > 1]
    for n in range(len(words), 0, -1):                 # fewer words until something matches
        hits = search_docs(" ".join(words[:n]), max_results)
        if hits:
            return hits
    return []
