# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Draw from words: the strict SKETCH FORM a brain may fill, and its check (no Qt).

The brain never writes code or pictures. It fills this JSON form (one outline, drawing steps with numbers):

    {"name": "car side profile", "unit": "m" | "mm",
     "start": [x, y],
     "steps": [{"op": "line",   "to": [x, y]},
               {"op": "arc",    "through": [x, y], "to": [x, y]},          a circle arc through three points
               {"op": "spline", "through": [[x, y], ...], "to": [x, y]},   a smooth curve
               {"op": "fillet", "radius": r}],                             rounds the corner before it (line-line)
     "mirror": "x_axis" | null}                         the steps draw the upper half from y = 0 to y = 0

AeroFlowSim converts it into the geometry workspace's own sketch (operations.SketchGroup: shared points, line / arc /
spline entities), checks it and builds it with the workspace kernel before anything is shown:
    closed          the last step ends at the start (or on y = 0 with the mirror)
    not crossing    no two pieces of the outline cross (sampled curves, exact segment test)
    sensible size   0.5 mm to 1 km, and within a factor 2 of a length the user wrote ("4.5 m long")
    units           only m or mm; every number finite
    builds          the kernel makes one solid face of it (operations.SketchGroup -> replay)
A form that fails is rejected with the reason (shown to the user when no candidate is left). The chosen sketch becomes
the geometry_2d history: editable in the sketcher like any drawn sketch.
"""

import math
from dataclasses import dataclass, field

import numpy as np

UNITS = {"m": 1.0, "mm": 1e-3}
MAX_STEPS = 80
MIN_SIZE, MAX_SIZE = 5e-4, 1000.0         # [m] sensible outline sizes
SIZE_FACTOR = 2.0                          # the outline's length within this factor of a length written in the text
SAMPLES = 24                               # points per arc / spline piece for the crossing check and the picture


class SketchFormError(ValueError):
    """The form is not a usable outline; the message says why in plain words."""


@dataclass
class Candidate:
    """A checked sketch: SketchGroup params [m], its outline (sampled, for the picture) and main sizes."""

    name: str
    params: dict
    outline: np.ndarray                     # (n, 2) [m], closed
    length: float                           # [m] extent in x
    height: float                           # [m] extent in y
    form: dict = field(default_factory=dict)        # the form as given (for "like the second but ...")
    repaired: list = field(default_factory=list)    # mechanical slips repaired before the check (shown)


def layout() -> dict:
    """JSON schema of the form (the model server's structured output, as the intent form)."""
    point = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
    step = {"type": "object", "properties": {
        "op": {"enum": ["line", "arc", "spline", "fillet"]}, "to": {"anyOf": [point, {"type": "null"}]},
        "through": {"anyOf": [point, {"type": "array", "items": point}, {"type": "null"}]},
        "radius": {"type": ["number", "null"]}},
        "required": ["op", "to", "through", "radius"], "additionalProperties": False}
    return {"type": "object", "properties": {
        "name": {"type": "string"}, "unit": {"enum": list(UNITS)}, "start": point,
        "steps": {"type": "array", "items": step, "minItems": 2, "maxItems": MAX_STEPS},
        "mirror": {"enum": ["x_axis", None]}},
        "required": ["name", "unit", "start", "steps", "mirror"], "additionalProperties": False}


def _point(value, scale, what):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value)):
        raise SketchFormError(f"{what} is not a point [x, y] of two numbers.")
    return [float(value[0]) * scale, float(value[1]) * scale]


def _arc_centre(a, b, c):
    """Centre of the circle through three points (None when they are on one line)."""
    (ax, ay), (bx, by), (cx, cy) = a, b, c
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-14 * max(1.0, abs(ax) + abs(bx) + abs(cx)) ** 2:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    return [ux, uy]


def _arc_samples(a, m, b, n=SAMPLES):
    """Points on the circle arc from a through m to b."""
    c = _arc_centre(a, m, b)
    r = math.dist(a, c)
    t0, tm, t1 = (math.atan2(p[1] - c[1], p[0] - c[0]) for p in (a, m, b))
    ccw = (tm - t0) % (2 * math.pi) < (t1 - t0) % (2 * math.pi)
    sweep = (t1 - t0) % (2 * math.pi) if ccw else -((t0 - t1) % (2 * math.pi))
    return [[c[0] + r * math.cos(t0 + sweep * k / n), c[1] + r * math.sin(t0 + sweep * k / n)] for k in range(n + 1)]


def _spline_samples(points, n=SAMPLES):
    """A smooth curve through the points (Catmull-Rom; the kernel's own spline is close to it)."""
    p = np.asarray(points, dtype=float)
    if len(p) == 2:
        return p.tolist()
    ext = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for t in np.linspace(0.0, 1.0, max(n // (len(p) - 1), 4), endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(p[-1])
    return np.asarray(out).tolist()


def _fillet(points, entities, radius):
    """Round the corner at the end of the last line (between it and the line before it) with a tangent arc."""
    if len(entities) < 2 or entities[-1]["type"] != "line" or entities[-2]["type"] != "line":
        raise SketchFormError("A fillet rounds a corner between two lines (a line before and after it).")
    i0, i1 = entities[-2]["p"]
    j0, j1 = entities[-1]["p"]
    corner = np.array(points[i1])
    a, b = np.array(points[i0]), np.array(points[j1])
    u, v = (a - corner), (b - corner)
    la, lb = np.linalg.norm(u), np.linalg.norm(v)
    if la == 0 or lb == 0:
        raise SketchFormError("A fillet needs two lines of non-zero length.")
    u, v = u / la, v / lb
    angle = math.acos(max(-1.0, min(1.0, float(u @ v))))
    if angle < 1e-3 or angle > math.pi - 1e-3:
        raise SketchFormError("A fillet needs a real corner (the two lines are in line).")
    t = radius / math.tan(angle / 2)
    if t >= 0.95 * min(la, lb):
        raise SketchFormError(f"The fillet radius {radius:g} is too large for these lines.")
    p1, p2 = corner + u * t, corner + v * t
    bis = (u + v) / np.linalg.norm(u + v)
    centre = corner + bis * radius / math.sin(angle / 2)
    points[i1] = p1.tolist()
    points.append(p2.tolist())
    k2 = len(points) - 1
    points.append(centre.tolist())
    kc = len(points) - 1
    d1, d2 = p1 - centre, p2 - centre
    cross = float(d1[0] * d2[1] - d1[1] * d2[0])
    entities[-1]["p"] = [k2, j1]
    arc = {"type": "arc", "p": [i1, k2] if cross > 0 else [k2, i1], "c": kc}
    entities.insert(len(entities) - 1, arc)


def tidy(form) -> tuple[dict, list]:
    """(the form with mechanical slips repaired, [what was repaired]) - each repair is shown on the candidate's card:
        * an outline that already ends at its start and also asks for the mirror: the mirror is dropped (it would
          lay a second copy over the first)
        * an arc whose three points are on one line: drawn as a line
        * a step that goes nowhere (its end is where it starts): left out
        * with the mirror, a half that does not start / end on the axis: joined to the axis by straight lines
    Nothing else is changed: a crossing, open or absurd outline is still refused by check()."""
    if not isinstance(form, dict) or not isinstance(form.get("steps"), list):
        return form, []
    form = {**form, "steps": [dict(s) for s in form["steps"] if isinstance(s, dict)]}
    notes, start = [], form.get("start")
    try:
        pts = [list(map(float, start))]
        for s in form["steps"]:
            if s.get("op") in ("line", "arc", "spline") and s.get("to") is not None:
                pts.append(list(map(float, s["to"])))
    except (TypeError, ValueError):
        return form, []
    size = max(max(abs(a - b) for a, b in zip(p, q)) for p in pts for q in pts) if len(pts) > 1 else 0.0
    tol = 1e-6 * size if size else 1e-12
    steps, cur = [], pts[0]
    for k, s in enumerate(form["steps"], 1):
        op, to = s.get("op"), s.get("to")
        if op in ("line", "arc", "spline") and to is not None and math.dist(cur, list(map(float, to))) <= tol:
            notes.append(f"step {k} went nowhere: left out")
            continue
        if op == "arc" and s.get("through") is not None and _arc_centre(cur, list(map(float, s["through"])),
                                                                         list(map(float, to))) is None:
            notes.append(f"the arc of step {k} was straight: drawn as a line")
            s = {**s, "op": "line", "through": None}
        steps.append(s)
        if to is not None:
            cur = list(map(float, to))
    form["steps"] = steps
    if form.get("mirror") == "x_axis":
        if math.dist(cur, pts[0]) <= max(tol, 1e-3 * size):
            form["mirror"] = None
            notes.append("the outline was already closed: drawn as it is, not mirrored")
        else:
            if abs(pts[0][1]) > 1e-3 * size:
                form["start"] = [pts[0][0], 0.0]
                form["steps"] = [{"op": "line", "to": pts[0], "through": None, "radius": None}] + form["steps"]
                notes.append("the half was joined to the axis at its start")
            if abs(cur[1]) > 1e-3 * size:
                form["steps"].append({"op": "line", "to": [cur[0], 0.0], "through": None, "radius": None})
                notes.append("the half was joined to the axis at its end")
    return form, notes


def convert(form) -> tuple[dict, list]:
    """(SketchGroup params [m], sampled outline [m]) of a form; SketchFormError when it is not a closed outline."""
    if not isinstance(form, dict):
        raise SketchFormError("The answer is not a sketch form.")
    unit = form.get("unit", "m")
    if unit not in UNITS:
        raise SketchFormError(f"Unit '{unit}' is not m or mm.")
    scale = UNITS[unit]
    steps = form.get("steps")
    if not isinstance(steps, list) or not 2 <= len(steps) <= MAX_STEPS:
        raise SketchFormError(f"A sketch has 2 to {MAX_STEPS} steps.")
    mirror = form.get("mirror") == "x_axis"
    points = [_point(form.get("start"), scale, "start")]
    entities, cur, fillet = [], 0, None                     # cur: the point the next step starts from
    for n, step in enumerate(steps, 1):
        op = step.get("op") if isinstance(step, dict) else None
        if op == "fillet":                                  # rounds the corner between the line before and after
            r = step.get("radius")
            if not isinstance(r, (int, float)) or isinstance(r, bool) or not math.isfinite(r) or r <= 0:
                raise SketchFormError(f"Step {n}: a fillet needs a positive radius.")
            fillet = float(r) * scale
            continue
        to = _point(step.get("to"), scale, f"step {n} 'to'")
        if fillet is not None and op != "line":
            raise SketchFormError(f"Step {n}: a fillet rounds a corner between two lines; a line must follow it.")
        if op == "line":
            points.append(to)
            entities.append({"type": "line", "p": [cur, len(points) - 1]})
            cur = len(points) - 1
            if fillet is not None:
                _fillet(points, entities, fillet)
                fillet = None
        elif op == "arc":
            mid = _point(step.get("through"), scale, f"step {n} 'through'")
            centre = _arc_centre(points[cur], mid, to)
            if centre is None:
                raise SketchFormError(f"Step {n}: the arc's three points are on one line.")
            points.append(to)
            k_to = len(points) - 1
            points.append(centre)
            k_c = len(points) - 1
            angle = lambda q: math.atan2(q[1] - centre[1], q[0] - centre[0])      # noqa: E731
            a0 = angle(points[cur])
            forward = (angle(mid) - a0) % (2 * math.pi) < (angle(to) - a0) % (2 * math.pi)
            # the kernel's arcs run counter-clockwise from p[0] to p[1] about the centre
            entities.append({"type": "arc", "p": [cur, k_to] if forward else [k_to, cur], "c": k_c, "end": k_to})
            cur = k_to
        elif op == "spline":
            through = step.get("through") or []
            if not isinstance(through, list) or any(not isinstance(q, (list, tuple)) for q in through):
                raise SketchFormError(f"Step {n}: a spline needs 'through': a list of points.")
            inner = [_point(q, scale, f"step {n} spline point") for q in through]
            first = len(points)
            points.extend(inner + [to])
            entities.append({"type": "spline", "p": [cur] + list(range(first, len(points)))})
            cur = len(points) - 1
        else:
            raise SketchFormError(f"Step {n}: '{op}' is not line, arc, spline or fillet.")
    end = points[cur]
    arr = np.array(points)
    size = max(np.ptp(arr[:, 0]), np.ptp(arr[:, 1]), 1e-12)
    if mirror:
        if abs(points[0][1]) > 1e-3 * size or abs(end[1]) > 1e-3 * size:
            raise SketchFormError("With the mirror the outline must start and end on the x axis (y = 0).")
        points[0][1] = points[cur][1] = 0.0
        points, entities = _mirrored(points, entities, cur)
    elif math.dist(points[0], end) > 1e-3 * size:
        raise SketchFormError("The outline is open: the last step does not end at the start.")
    else:
        for e in entities:                                   # close exactly: the last step ends on point 0
            e["p"] = [0 if k == cur else k for k in e["p"]]
    for e in entities:
        e.pop("end", None)
    params = {"points": points, "entities": entities, "constraints": [], "role": "solid"}
    return params, sample(params)


def _mirrored(points, entities, last):
    """The full outline from its upper half drawn from y = 0 to y = 0: the half mirrored about the x axis, in reverse
    order (a mirror turns a counter-clockwise arc clockwise: its ends swap)."""
    n = len(points)
    all_points = points + [[x, -y] for x, y in points]
    out = [dict(e) for e in entities]
    for e in reversed(entities):
        m = {k: v for k, v in e.items() if k != "end"}
        m["p"] = [k + n for k in e["p"]][::-1]
        if "c" in e:
            m["c"] = e["c"] + n
        out.append(m)
    on_axis = {n: 0, last + n: last}                         # the two halves share their points on the axis
    for e in out:
        e["p"] = [on_axis.get(k, k) for k in e["p"]]
    return all_points, out


def sample(params) -> np.ndarray:
    """The outline as points (arcs and splines sampled), in drawing order, for the checks and the picture. The pieces
    are followed through their shared point numbers, starting at point 0."""
    pts = params["points"]
    out, cur = [], 0                                       # every outline starts at point 0
    for e in params["entities"]:
        ends = (e["p"][0], e["p"][1]) if e["type"] == "arc" else (e["p"][0], e["p"][-1])
        if e["type"] == "line":
            seg = [pts[e["p"][0]], pts[e["p"][1]]]
        elif e["type"] == "arc":
            a, b, c = pts[e["p"][0]], pts[e["p"][1]], pts[e["c"]]
            r = math.dist(a, c)
            t0 = math.atan2(a[1] - c[1], a[0] - c[0])
            sweep = (math.atan2(b[1] - c[1], b[0] - c[0]) - t0) % (2 * math.pi) or 2 * math.pi
            seg = [[c[0] + r * math.cos(t0 + sweep * k / SAMPLES), c[1] + r * math.sin(t0 + sweep * k / SAMPLES)]
                   for k in range(SAMPLES + 1)]
        else:
            seg = _spline_samples([pts[k] for k in e["p"]])
        if ends[1] == cur and ends[0] != cur:              # this piece is drawn from its other end
            seg, ends = seg[::-1], ends[::-1]
        out.extend(seg if not out else seg[1:])
        cur = ends[1]
    return np.asarray(out, dtype=float)


def _crossings(outline) -> bool:
    """True when two non-neighbouring pieces of the closed outline cross OR touch (a point of one piece within
    TOUCH x size of another: two arcs meeting at one point pinch the region, and the kernel's triangulation of such a
    face never ends - measured with a small local model's ramp intake)."""
    p = np.asarray(outline, dtype=float)
    a, b = p[:-1], p[1:]
    n = len(a)
    size = float(np.ptp(p, axis=0).max()) or 1.0
    tol = TOUCH * size
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segments_cross(a[i], b[i], a[j], b[j]):
                return True
    for i in range(n):                                     # touching: a point near a piece that is not its own
        d = _point_segment_distance(a[i], a, b)
        near = np.abs((np.arange(n) - i + n // 2) % n - n // 2)
        d[(near <= 1) | (np.arange(n) == (i - 1) % n)] = np.inf
        if d.min() < tol:
            return True
    return False


TOUCH = 1e-4                    # [-] two pieces nearer than this x the outline's size touch (the outline is pinched)


def _point_segment_distance(q, a, b):
    """Distances from the point q to every segment a[k]-b[k]."""
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", q - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-300), 0.0, 1.0)
    return np.hypot(*(a + t[:, None] * ab - q).T)


def _segments_cross(p1, p2, q1, q2) -> bool:
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = orient(q1, q2, p1), orient(q1, q2, p2)
    d3, d4 = orient(p1, p2, q1), orient(p1, p2, q2)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def check(form, wanted_length=None, build=True) -> Candidate:
    """The Candidate of a form, or SketchFormError saying why it cannot be used (see the module text)."""
    form, repaired = tidy(form)
    params, outline = convert(form)
    lo, hi = outline.min(axis=0), outline.max(axis=0)
    length, height = float(hi[0] - lo[0]), float(hi[1] - lo[1])
    size = max(length, height)
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise SketchFormError(f"The outline is {size:.3g} m in size: outside 0.5 mm to 1 km.")
    if wanted_length and not wanted_length / SIZE_FACTOR <= length <= wanted_length * SIZE_FACTOR:
        raise SketchFormError(f"The outline is {length:.3g} m long, but your text says {wanted_length:.3g} m.")
    if min(length, height) < 1e-3 * size:
        raise SketchFormError("The outline has no area (it is a line).")
    if _crossings(outline):
        raise SketchFormError("The outline crosses or touches itself.")
    if build:
        _build(params)
    return Candidate(str(form.get("name") or "sketch")[:60], params, outline, length, height, dict(form), repaired)


BUILD_SECONDS = 30.0            # [s] the kernel build of one drawing must end within this (it takes about 1 s)


def _build(params, seconds=None):
    """Replay the sketch with the workspace kernel in a separate process with a time limit: it must make exactly one
    solid face. A separate process because the kernel's triangulation of a folded or pinched outline can loop for
    ever (measured twice with small local models: two arcs meeting at a point, a spline folding back) and a loop
    inside the kernel cannot be stopped from the same process: the app would hang. The drawing the user picks is
    built again in the app itself, which is safe because this build of the same steps ended."""
    import multiprocessing
    seconds = BUILD_SECONDS if seconds is None else seconds
    ctx = multiprocessing.get_context("spawn")            # same on Windows, Linux and macOS (as tasks.py)
    answers = ctx.Queue()
    process = ctx.Process(target=_build_child, args=(params, answers), daemon=True)
    process.start()
    process.join(seconds)
    if process.is_alive():
        process.terminate()
        process.join(5)
        raise SketchFormError(f"The geometry kernel did not finish building it within {seconds:.0f} s (the outline "
                              "is probably folded or pinched somewhere).")
    try:
        error = answers.get(timeout=5)
    except Exception:               # noqa: BLE001 - the child ended without an answer (crashed)
        raise SketchFormError("The geometry kernel stopped while building it.") from None
    if error:
        raise SketchFormError(error)


def _build_child(params, answers):
    """In the separate process: the build's error text, or "" when it makes one solid face."""
    try:
        _build_here(params)
        answers.put("")
    except SketchFormError as error:
        answers.put(str(error))
    except Exception as error:      # noqa: BLE001
        answers.put(f"The geometry kernel could not build it ({str(error)[:120]}).")


def _build_here(params):
    """Replay the sketch with the workspace kernel (this process): it must make exactly one solid face."""
    from aeroflowsim.geometry_model.document import GeometryDocument, replay
    from aeroflowsim.geometry_model.operations import SketchGroup
    doc = GeometryDocument()
    doc.add(SketchGroup(**params))
    try:
        built = replay(doc)
    except Exception as error:      # noqa: BLE001 - any kernel failure means: not a usable outline
        raise SketchFormError(f"The geometry kernel could not build it ({str(error)[:120]}).") from None
    solids = [f for f in built.faces.values() if f.role == "solid"]
    if len(solids) != 1:
        raise SketchFormError(f"It makes {len(solids)} closed regions instead of one.")


def wanted_length(text) -> float | None:
    """A length the user wrote with "long" / "length" / "chord" ("4.5 m long", "length 300 mm", "0.3 m chord") [m], or None."""
    import re
    low = " ".join(str(text).lower().split())
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mm|cm|m)\b(?=[^.]{0,20}\b(?:long|chord)\b)|(?:length|long|chord)\D{0,12}(\d+(?:\.\d+)?)\s*(mm|cm|m)\b",
                  low)
    if m is None:
        return None
    value, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return float(value) * {"mm": 1e-3, "cm": 1e-2, "m": 1.0}[unit]


def picture_from_data(candidates) -> bytes:
    """The picture of candidates stored in a chat card ({"name", "length", "height", "outline"} dicts)."""
    items = [Candidate(c["name"], {}, np.asarray(c["outline"], dtype=float), c["length"], c["height"])
             for c in candidates]
    return picture(items)


def picture(candidates, labels=None) -> bytes:
    """One PNG with the candidates side by side, each with its main sizes (matplotlib, no VTK)."""
    import io
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    n = max(len(candidates), 1)
    fig = Figure(figsize=(3.0 * n, 2.6), dpi=100, layout="constrained")
    FigureCanvasAgg(fig)
    for k, c in enumerate(candidates):
        ax = fig.add_subplot(1, n, k + 1)
        ax.fill(c.outline[:, 0], c.outline[:, 1], color="#9ecae1", edgecolor="#08519c", lw=1.2)
        ax.set_aspect("equal")
        ax.set_title((labels[k] if labels else f"{k + 1}. {c.name}")[:40], fontsize=9)
        ax.set_xlabel(f"{c.length:.3g} m x {c.height:.3g} m", fontsize=8)
        ax.tick_params(labelsize=7)
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", facecolor="white")
    return buffer.getvalue()
