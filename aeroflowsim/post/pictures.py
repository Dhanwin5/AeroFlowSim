# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Paper-style pictures of 2D results with matplotlib only (no Qt, no VTK): used by the report, the command line
and the showcase. Cells are split into triangles (fan from the first corner) and coloured smoothly from the node
values (post/fields.py); boundaries are drawn on top; mirror about y = 0 for axisymmetric / half domains."""

import numpy as np

from aeroflowsim.post.fields import field_info, node_values


def _triangles(mesh):
    cn = mesh.cell_nodes
    counts = (cn >= 0).sum(axis=1)
    tris = []
    for k in range(1, cn.shape[1] - 1):
        use = counts > k + 1
        tris.append(np.column_stack([cn[use, 0], cn[use, k], cn[use, k + 1]]))
    return np.concatenate(tris)


def field_picture(sol, name, cmap="turbo", mirror=False, levels=None, title=None, size=(7.0, 3.6), vmin=None,
                  vmax=None, unit_convert=None, box=None, n_fill=41, edges=False, streamlines=None, log=False):
    """A matplotlib Figure of a field (light paper style). unit_convert(values, unit) -> (values, unit).

    box: (xmin, xmax, ymin, ymax) [m] to show (None: the whole domain; the chat frames the body, see
    chat/post_commands.zoom_box); n_fill: colour levels (41 = smooth, fewer = bands); edges: the mesh lines;
    streamlines: (seeds (k, 2) [m], density) - traced through the node velocity inside the box; log: log colours."""
    from matplotlib.colors import LogNorm
    from matplotlib.figure import Figure
    from matplotlib.tri import Triangulation
    info = field_info(sol, name)
    v = node_values(sol, name)
    unit = info.unit
    if unit_convert is not None:
        v, unit = unit_convert(v, unit)
    xy = sol.mesh.nodes[:, :2]
    tri = _triangles(sol.mesh)
    if box is not None:                # colour range and drawing from the region shown (a body's flow, not 40 m of air)
        x0, x1, y0, y1 = box
        inside = ((xy[:, 0] >= x0) & (xy[:, 0] <= x1) & (np.abs(xy[:, 1]) >= (0.0 if y0 < 0 else y0))
                  & (np.abs(xy[:, 1]) <= max(abs(y0), abs(y1))))
        keep = inside[tri].any(axis=1)
        if keep.any():
            tri = tri[keep]
        shown = v[np.unique(tri)]
    else:
        shown = v
    if box is not None:                # the figure follows the frame's shape (a mirrored body is about as tall as wide)
        height = (max(abs(box[2]), abs(box[3])) * 2.0 if mirror else box[3] - box[2]) / max(box[1] - box[0], 1e-12)
        size = (size[0], float(np.clip(size[0] * 0.82 * height + 1.4, 2.6, 7.5)))
    fig = Figure(figsize=size, dpi=110, layout="constrained")
    fig.set_facecolor("white")
    ax = fig.add_subplot()
    lo = float(np.nanmin(shown)) if vmin is None else vmin
    hi = float(np.nanmax(shown)) if vmax is None else vmax
    band = max(1e-12, 1e-9 * max(abs(lo), abs(hi)))
    if hi - lo < band:                 # a (nearly) uniform field: levels in a band rounding cannot merge
        hi = lo + band
    norm = None
    if log and lo > 0:
        lv = np.geomspace(lo, hi, max(int(n_fill), 2))
        norm = LogNorm(lo, hi)
    else:
        lv = np.linspace(lo, hi, max(int(n_fill), 2))
    copies = [1.0, -1.0] if mirror else [1.0]
    for sign in copies:
        t = Triangulation(xy[:, 0], sign * xy[:, 1], tri)
        cs = ax.tricontourf(t, v, levels=lv, cmap=cmap, extend="both", norm=norm)
        if levels is not None and len(levels):
            ax.tricontour(t, v, levels=sorted(levels), colors="k", linewidths=0.5)
        if edges:
            ax.triplot(t, color="k", lw=0.15, alpha=0.5)
    from matplotlib.collections import LineCollection
    for p in sol.mesh.patches:
        f = sol.mesh.face_nodes[np.arange(p.start, p.start + p.count), :2]
        for sign in copies:
            seg = np.stack([xy[f[:, 0]], xy[f[:, 1]]], axis=1) * np.array([1.0, sign])
            ax.add_collection(LineCollection(seg, colors="k", linewidths=0.8))
    if streamlines is not None:
        _streamlines(ax, sol, tri, streamlines, box, copies)
    ax.set_aspect("equal")
    if box is not None:
        ax.set_xlim(box[0], box[1])
        ax.set_ylim(-max(abs(box[2]), abs(box[3])) if mirror else box[2], box[3])
    ax.set_xlabel("x [m]")
    ax.set_ylabel("r [m]" if sol.axisymmetric else "y [m]")
    bar = fig.colorbar(cs, ax=ax, orientation="horizontal", shrink=0.7, pad=0.02)
    bar.set_label(f"{info.label} [{unit}]" if unit not in ("", "-") else info.label)
    ax.set_title(title or info.label)
    return fig


def _streamlines(ax, sol, tri, streamlines, box, _copies):
    """Streamlines on a regular grid (linear interpolation of the node velocity on the cells' triangles)."""
    from matplotlib.tri import LinearTriInterpolator, Triangulation
    seeds, density = streamlines
    xy = sol.mesh.nodes[:, :2]
    x0, x1, y0, y1 = box if box is not None else (xy[:, 0].min(), xy[:, 0].max(), xy[:, 1].min(), xy[:, 1].max())
    y0 = max(y0, xy[:, 1].min())
    t = Triangulation(xy[:, 0], xy[:, 1], tri)
    gx, gy = np.linspace(x0, x1, 240), np.linspace(y0, y1, 160)
    X, Y = np.meshgrid(gx, gy)
    u = LinearTriInterpolator(t, node_values(sol, "u"))(X, Y)
    v = LinearTriInterpolator(t, node_values(sol, "v"))(X, Y)
    u, v = np.ma.filled(u, np.nan), np.ma.filled(v, np.nan)
    seeds = np.asarray(seeds, dtype=float)[:, :2] if seeds is not None and len(seeds) else None
    if seeds is not None:
        seeds = seeds[(seeds[:, 0] > x0) & (seeds[:, 0] < x1) & (seeds[:, 1] > y0) & (seeds[:, 1] < y1)]
    try:                                    # the upper half only (a mirrored picture: the same lines, not repeated)
        ax.streamplot(gx, gy, u, v, density=density, color="white", linewidth=0.7, arrowsize=0.7,
                      broken_streamlines=False, start_points=seeds if seeds is not None and len(seeds) else None)
    except (ValueError, IndexError):
        return


def mesh_picture(mesh, size=(7.0, 3.2)):
    """The mesh edges (thin) and the named boundaries (coloured, with a legend)."""
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    colours = {"inlet": "#1f77b4", "outlet": "#d62728", "wall": "#222222", "axis": "#7f7f7f", "symmetry": "#9467bd",
               "farfield": "#2ca02c"}
    xy = mesh.nodes[:, :2]
    fig = Figure(figsize=size, dpi=110, layout="constrained")
    ax = fig.add_subplot()
    f = mesh.face_nodes[:, :2]
    ax.add_collection(LineCollection(np.stack([xy[f[:, 0]], xy[f[:, 1]]], axis=1), colors="#b0b0b0", linewidths=0.2))
    for p in mesh.patches:
        g = mesh.face_nodes[np.arange(p.start, p.start + p.count), :2]
        ax.add_collection(LineCollection(np.stack([xy[g[:, 0]], xy[g[:, 1]]], axis=1),
                                         colors=colours.get(p.type, "k"), linewidths=1.6, label=f"{p.name} ({p.type})"))
    ax.autoscale()
    ax.set_aspect("equal")
    ax.legend(fontsize=7, loc="best")
    ax.set_xlabel("x [m]")
    ax.set_ylabel("r [m]" if mesh.axisymmetric else "y [m]")
    ax.set_title(f"Mesh: {mesh.n_cells:,} cells")
    return fig


def slice_picture(sol, name, axis=2, cmap="turbo", unit_convert=None, size=(7.0, 3.6), vmin=None, vmax=None,
                  title=None):
    """3D results: the field on a plane through the middle of the walls (axis 2: the x-y plane at the walls' middle z,
    or just inside a symmetry plane), drawn flat with matplotlib (report and command line; no VTK)."""
    from matplotlib.figure import Figure
    from matplotlib.tri import Triangulation
    from aeroflowsim.post.fields import field_info, node_values
    from aeroflowsim.post.view3d import slice_plane
    mesh = sol.mesh
    lo, hi = mesh.nodes[:, axis].min(), mesh.nodes[:, axis].max()
    walls = [p for p in mesh.patches if p.type == "wall"]
    if walls:
        f = mesh.face_nodes[np.concatenate([p.faces for p in walls])]
        mid = float(np.median(mesh.nodes[f[f >= 0], axis]))
    else:
        mid = 0.5 * (lo + hi)
    level = min(max(mid, lo + 1e-6 * (hi - lo)), hi - 1e-6 * (hi - lo))   # never exactly on a boundary plane
    origin = np.zeros(3)
    origin[axis] = level
    values = node_values(sol, name)
    info = field_info(sol, name)
    unit = info.unit
    if unit_convert is not None:
        values, unit = unit_convert(values, unit)
    s = slice_plane(mesh, values, origin, np.eye(3)[axis])
    a, b = [k for k in range(3) if k != axis]
    fig = Figure(figsize=size, dpi=110, layout="constrained")
    ax = fig.add_subplot()
    if s.n_triangles:
        art = ax.tripcolor(Triangulation(s.points[:, a], s.points[:, b], s.triangles), s.values, cmap=cmap,
                           shading="gouraud", vmin=vmin, vmax=vmax)
        fig.colorbar(art, ax=ax, label=f"{info.label} [{unit or '-'}]")
    names = "xyz"
    ax.set_xlabel(f"{names[a]} [m]")
    ax.set_ylabel(f"{names[b]} [m]")
    ax.set_aspect("equal")
    ax.set_title(f"{info.label}: slice {names[axis]} = {level:.4g} m" + (f"   {title}" if title else ""))
    return fig
