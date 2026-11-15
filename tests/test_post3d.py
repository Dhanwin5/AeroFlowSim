# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""3D post-processing numbers without a window (3D Results workspace stage): surfaces as triangles, values at
points, lines cut cell by cell, integrals, the flux balance, XY curves and streamlines - each on a field with a known
answer (rule 20: test a measurement on a known field before trusting it on a real case)."""

import numpy as np
import pytest

from aeroflowsim.gases.library import gas_model
from aeroflowsim.post import sampling
from aeroflowsim.post.fields import FieldError, available_fields, custom_field_problem, field_info, field_values
from aeroflowsim.post.integrals import flux_balance, region_cells, surface_integral, volume_integral
from aeroflowsim.post.solution import Solution
from aeroflowsim.post.streamlines import trace
from aeroflowsim.post.surfaces import Surface, evaluate_surface, surfaces_from, type_labels
from aeroflowsim.post.surfaces3d import cut_by_plane, point_cloud, seed_points, spread_points
from aeroflowsim.post.xy import XYPlot, curves, x_choices
from aeroflowsim.simple_meshes import BOX_KINDS, box_mesh_3d

VEL = np.array([100.0, 30.0, -20.0])     # uniform velocity [m/s]
RHO = 1.2                                # [kg/m³]


def pressure(x):
    """A pressure that is linear in space [Pa]."""
    return 1e5 * (1.0 + 0.2 * x[:, 0] - 0.1 * x[:, 1] + 0.05 * x[:, 2])


def solution(kind="tetrahedra", n=6, warp=0.0, **more):
    mesh = box_mesh_3d(n, kind, warp=warp)
    c = mesh.cell_centres
    one = np.ones(len(c))
    fields = {"rho": RHO * one, "u": VEL[0] * one, "v": VEL[1] * one, "w": VEL[2] * one, "p": pressure(c)}
    return Solution(mesh, fields, gas_model("air"), **more)


def interior(sol):
    """Cells with no boundary face (their least-squares gradient of a linear field is exact)."""
    return np.all(sol.geom.slot_other < sol.geom.n_cells, axis=1)


# ---- the containing cell, values at points, lines ----------------------------------------------------------

@pytest.mark.parametrize("kind", BOX_KINDS)
def test_every_point_is_found_in_the_cell_that_contains_it(kind):
    sol = solution(kind, warp=0.03)
    pts = np.random.default_rng(1).uniform(0.02, 0.98, (300, 3))
    cells = sampling.locate(sol, pts)
    assert (cells >= 0).all()
    beyond, _ = sampling.cell_violation(sol.geom, pts, cells)
    assert (beyond <= 1e-9).all()                           # behind every face plane of its cell
    assert list(sampling.locate(sol, [[1.5, 0.5, 0.5], [0.5, -0.2, 0.5]])) == [-1, -1]


@pytest.mark.parametrize("kind", BOX_KINDS)
def test_a_linear_field_is_reproduced_exactly_at_points_inside(kind):
    sol = solution(kind)
    pts = np.random.default_rng(2).uniform(0.02, 0.98, (400, 3))
    cells = sampling.locate(sol, pts)
    ok = interior(sol)[cells]
    assert ok.sum() > 20
    assert sampling.values_at(sol, "p", pts[ok]) == pytest.approx(pressure(pts[ok]), rel=1e-11)
    assert sampling.values_at(sol, "p", pts, mode=sampling.CELL) == pytest.approx(field_values(sol, "p")[cells])


@pytest.mark.parametrize("kind", BOX_KINDS)
def test_a_line_is_cut_into_one_piece_per_cell_and_covers_itself(kind):
    sol = solution(kind, warp=0.03)
    start, end = (0.03, 0.11, 0.07), (0.97, 0.83, 0.91)
    pieces = sampling.cut_line(sol, start, end)
    assert np.sum(pieces.t1 - pieces.t0) == pytest.approx(1.0, abs=1e-12)        # no gap, no overlap
    assert pieces.t0[1:] == pytest.approx(pieces.t1[:-1], abs=1e-12)
    assert len(np.unique(pieces.cells)) == len(pieces.cells)                     # a convex cell is crossed once
    middle = pieces.points(0.5 * (pieces.t0 + pieces.t1))
    assert (sampling.locate(sol, middle) == pieces.cells).all()
    data = evaluate_surface(sol, Surface.line(start, end))
    assert data.lengths.sum() == pytest.approx(np.linalg.norm(np.subtract(end, start)), rel=1e-12)


def test_a_line_through_the_outside_keeps_only_the_part_inside():
    sol = solution("hexahedra")
    pieces = sampling.cut_line(sol, (-0.5, 0.31, 0.47), (1.5, 0.31, 0.47))
    assert pieces.t0.min() == pytest.approx(0.25) and pieces.t1.max() == pytest.approx(0.75)
    assert len(pieces.cells) == 6


# ---- surfaces as triangles --------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", BOX_KINDS)
def test_plane_boundary_and_clip_have_their_exact_areas(kind):
    sol = solution(kind)
    plane = evaluate_surface(sol, Surface.plane((0.37, 0.5, 0.5), (1, 0, 0)))
    assert plane.areas.sum() == pytest.approx(1.0, rel=1e-12)
    assert np.allclose(plane.points[:, 0], 0.37) and np.allclose(plane.normals, (1, 0, 0))
    tilted = evaluate_surface(sol, Surface.plane((0.5, 0.5, 0.5), (1, 1, 0)))
    assert tilted.areas.sum() == pytest.approx(np.sqrt(2.0), rel=1e-12)
    walls = evaluate_surface(sol, Surface.boundary(*[p.name for p in sol.mesh.patches]))
    assert walls.areas.sum() == pytest.approx(6.0, rel=1e-12) and walls.on_boundary
    outward = np.einsum("ij,ij->i", walls.normals, walls.centres - 0.5)
    assert (outward > 0).all()                               # a boundary's normal points out of the domain
    clip = evaluate_surface(sol, Surface.clip((0.37, 0.5, 0.5), (1, 0, 0)))
    assert clip.areas.sum() == pytest.approx(1.0 + 4 * 0.63 + 1.0, rel=1e-12)     # far face, four sides, the lid
    assert clip.points[:, 0].min() == pytest.approx(0.37)
    assert not clip.on_boundary and (clip.faces >= 0).any() and (clip.faces < 0).any()


@pytest.mark.parametrize("kind", ["hexahedra", "tetrahedra", "prisms"])
def test_a_plane_exactly_through_mesh_nodes_is_whole(kind):
    sol = solution(kind, n=4)                                 # x = 0.5 is a plane of nodes; x = 0 and 1 are the walls
    for x in (0.5, 0.0, 1.0, 0.25):
        plane = Surface.plane((x, 0.3, 0.3), (1, 0, 0))
        assert evaluate_surface(sol, plane).areas.sum() == pytest.approx(1.0, rel=1e-12), x
        assert surface_integral(sol, plane, "mass_flow")[0] == pytest.approx(RHO * VEL[0], rel=1e-12)


def test_a_plane_through_nodes_that_are_only_nearly_on_it_is_whole():
    sol = solution("tetrahedra", n=4)                        # a mesher stores z = 0 as 1e-17 or -1e-15
    on_wall = sol.mesh.nodes[:, 2] == 0.0
    sol.mesh.nodes[on_wall, 2] = np.random.default_rng(3).uniform(-2e-15, 2e-15, on_wall.sum())
    for z in (0.0, 0.5 + 3e-16):
        plane = evaluate_surface(sol, Surface.plane((0.3, 0.3, z), (0, 0, 1), f"z = {z}"))
        assert plane.areas.sum() == pytest.approx(1.0, rel=1e-9), z


def test_every_triangle_of_a_plane_lies_in_its_cell_and_the_points_are_shared():
    sol = solution("tetrahedra", warp=0.03)
    d = evaluate_surface(sol, Surface.plane((0.41, 0.5, 0.5), (1, 0.2, 0.1)))
    assert (sampling.locate(sol, d.centres) == d.cells).all()
    assert len(d.points) < 0.75 * 3 * d.n                    # neighbours share their points (smooth shading)
    assert d.values(sol.mesh.nodes[:, 0]) == pytest.approx(d.points[:, 0], abs=1e-12)   # any node field, by blending


def test_mesh_edges_on_a_plane_are_the_outlines_of_the_cut_cells():
    sol = solution("hexahedra", n=4)                          # the plane x = 0.3 cuts 16 cubes: a 4 x 4 grid of squares
    d = evaluate_surface(sol, Surface.plane((0.3, 0.5, 0.5), (1, 0, 0)))
    edges = d.cell_edges()
    a, b = d.points[edges[:, 0]], d.points[edges[:, 1]]
    assert np.linalg.norm(a - b, axis=1).sum() == pytest.approx(40 * 0.25)   # the 40 sides of the 16 squares, no more
    middle = 0.5 * (a + b)[:, 1:] / 0.25                      # every piece lies ON a grid line: no triangle diagonals
    assert (np.abs(middle - np.round(middle)).min(axis=1) < 1e-12).all()
    faces = evaluate_surface(sol, Surface.boundary(sol.mesh.patches[0].name))
    assert len(faces.cell_edges()) == 40 and faces.n == 32    # quadrilateral faces: two triangles, no diagonal drawn


def test_an_iso_surface_follows_its_field_and_its_normal_points_uphill():
    sol = solution("prisms")
    d = evaluate_surface(sol, Surface.iso("p", 1.05e5))
    assert d.n > 0
    from aeroflowsim.post.fields import node_values
    assert d.values(node_values(sol, "p")) == pytest.approx(1.05e5, rel=1e-12)
    grad = np.array([0.2, -0.1, 0.05])
    assert (d.normals[d.areas > 1e-9] @ grad > 0).all()


def test_surface_definitions_are_stored_and_checked_per_dimension():
    plane = Surface.plane((0.1, 0.2, 0.3), (0, 0, 2), "mid")
    again = Surface.from_dict(plane.to_dict())
    assert again == plane and again.describe("mm", 1000.0) == "Plane z = 300 mm"
    assert surfaces_from([plane.to_dict(), {"name": "x", "type": "nonsense"}]) == [plane]
    sol = solution("hexahedra", n=3)
    assert plane.problem(sol) == ""
    assert "2D" in Surface.x_line(0.5).problem(sol)           # a 2D-only type on a 3D result
    assert "zero" in Surface.plane((0, 0, 0), (0, 0, 0)).problem(sol)
    assert list(type_labels(3)) == ["boundary", "plane", "iso", "clip", "line", "rake", "point"]
    assert "plane" not in type_labels(2) and "x_line" in type_labels(2)
    assert Surface.line((0, 0, 0), (1, 1, 1)).describe() == "Line (0, 0, 0) to (1, 1, 1) m"


# ---- integrals ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", BOX_KINDS)
def test_mass_flow_through_a_plane_is_exact_for_uniform_flow(kind):
    sol = solution(kind)
    across = Surface.plane((0.37, 0.5, 0.5), (1, 0, 0), "across")
    assert surface_integral(sol, across, "mass_flow") == (pytest.approx(RHO * VEL[0], rel=1e-12), "kg/s")
    tilted = Surface.plane((0.5, 0.5, 0.5), (1, 1, 0), "tilted")
    assert surface_integral(sol, tilted, "mass_flow")[0] == pytest.approx(RHO * (VEL[0] + VEL[1]), rel=1e-12)
    back = Surface.plane((0.37, 0.5, 0.5), (-1, 0, 0), "back")       # the normal the other way: the sign changes
    assert surface_integral(sol, back, "mass_flow")[0] == pytest.approx(-RHO * VEL[0], rel=1e-12)
    assert surface_integral(sol, across, "area") == (pytest.approx(1.0), "m²")
    assert surface_integral(sol, across, "mass_weighted", "u")[0] == pytest.approx(VEL[0])
    assert surface_integral(sol, across, "flux", quantity="z_momentum")[0] == pytest.approx(RHO * VEL[2] * VEL[0])
    assert surface_integral(sol, across, "std_dev", "rho")[0] == pytest.approx(0.0, abs=1e-12)


def test_average_of_a_linear_field_on_a_plane_inside():
    sol = solution("hexahedra", n=8)
    plane = Surface.plane((0.5, 0.5, 0.44), (0, 0, 1))
    d = evaluate_surface(sol, plane)
    ok = interior(sol)[d.cells]                               # away from the walls the reconstruction is exact
    values = sampling.values_at(sol, "p", d.centres[ok], d.cells[ok])
    assert values == pytest.approx(pressure(d.centres[ok]), rel=1e-12)
    assert surface_integral(sol, plane, "area_weighted", "p")[0] == pytest.approx(
        1e5 * (1 + 0.2 * 0.5 - 0.1 * 0.5 + 0.05 * 0.44), rel=2e-3)
    assert surface_integral(sol, plane, "integral", "p")[1] == "Pa m²"


def test_a_line_in_3d_has_a_length_and_an_average_but_no_mass_flow():
    sol = solution("tetrahedra")
    line = Surface.line((0.1, 0.5, 0.5), (0.9, 0.5, 0.5), "probe line")
    assert surface_integral(sol, line, "area") == (pytest.approx(0.8), "m")
    assert surface_integral(sol, line, "area_weighted", "u")[0] == pytest.approx(VEL[0])
    assert surface_integral(sol, line, "integral", "rho") == (pytest.approx(RHO * 0.8), "kg/m³ m")
    with pytest.raises(ValueError, match="needs a surface with an area"):
        surface_integral(sol, line, "mass_flow")
    point = Surface.point((0.4, 0.5, 0.6), "probe")
    assert surface_integral(sol, point, "max", "u")[0] == pytest.approx(VEL[0])


def test_regions_in_3d_are_boxes_and_spheres():
    sol = solution("hexahedra", n=8)
    half = {"type": "box", "min": (0, 0, 0), "max": (0.5, 1, 1)}
    assert volume_integral(sol, "volume", region=half) == (pytest.approx(0.5), "m³")
    assert volume_integral(sol, "mass", region=half)[0] == pytest.approx(0.5 * RHO)
    ball = region_cells(sol, {"type": "circle", "centre": (0.5, 0.5, 0.5), "radius": 0.3})
    assert 0 < ball.sum() < sol.mesh.n_cells
    with pytest.raises(ValueError, match="3 coordinates"):
        region_cells(sol, {"type": "box", "min": (0, 0), "max": (1, 1)})


def uniform_boundary_flux(sol):
    """The exact flux x area (5, B) of the uniform flow through every boundary face."""
    g = sol.geom
    n, A = g.normals[g.boundary_faces], g.flux_areas[g.boundary_faces]
    p = pressure(g.face_centres[g.boundary_faces]) * 0 + 1e5
    un = n @ VEL
    h0 = 3.5 * 1e5 / RHO + 0.5 * VEL @ VEL
    return np.array([RHO * un, *(RHO * VEL[i] * un + p * n[:, i] for i in range(3)), RHO * un * h0]) * A


def test_flux_balance_in_3d_has_three_momenta_and_energy_last():
    sol = solution("hex-prism")
    sol = solution("hex-prism", series={"boundary_flux": uniform_boundary_flux(sol)})
    fb = flux_balance(sol)
    assert fb["columns"] == ("Boundary", "Type", "Mass [kg/s]", "x-momentum [N]", "y-momentum [N]", "z-momentum [N]",
                             "Energy [W]")
    assert all(len(row) == 7 for row in fb["rows"]) and len(fb["net"]) == 5
    assert fb["net"] == pytest.approx(np.zeros(5), abs=1e-6)          # what enters a box of uniform flow leaves it
    inflow = sum(-r[2] for r in fb["rows"] if r[2] < 0)
    assert inflow == pytest.approx(RHO * (VEL[0] + VEL[1] + abs(VEL[2])))
    energy_in = sum(-r[-1] for r in fb["rows"] if r[-1] < 0)
    assert energy_in == pytest.approx(inflow * (3.5 * 1e5 / RHO + 0.5 * VEL @ VEL))
    wall = Surface.boundary(sol.mesh.patches[0].name)
    local = sol.patch_faces(wall.patches[0])
    assert surface_integral(sol, wall, "mass_flow")[0] == pytest.approx(sol.boundary_flux[0, local].sum())
    assert surface_integral(sol, wall, "flux", quantity="energy")[0] == pytest.approx(sol.boundary_flux[4, local].sum())


# ---- fields ---------------------------------------------------------------------------------------------------

def test_fields_of_a_3d_result():
    sol = solution("tetrahedra")
    names = [i.name for i in available_fields(sol)]
    assert "w" in names and "z" in names and "aspect_ratio" not in names
    assert field_info(sol, "v").label == "Velocity y" and field_info(sol, "z").unit == "m"
    assert field_values(sol, "z") == pytest.approx(sol.mesh.cell_centres[:, 2])
    assert field_values(sol, "speed") == pytest.approx(np.linalg.norm(VEL))
    sol.custom_fields = {"q": {"formula": "0.5 * rho * (u**2 + v**2 + w**2)"}, "height": {"formula": "z * 1000"}}
    assert field_values(sol, "q") == pytest.approx(0.5 * RHO * VEL @ VEL)
    assert field_info(sol, "q").unit == "Pa"
    assert custom_field_problem(sol, "bad", "w + z") != ""               # m/s + m: different units
    from aeroflowsim.simple_meshes import rectangle_mesh
    flat = Solution(rectangle_mesh(3, 3), {k: np.ones(9) for k in ("rho", "u", "v", "p")}, gas_model("air"))
    assert "w" not in [i.name for i in available_fields(flat)] and "z" not in [i.name for i in available_fields(flat)]
    with pytest.raises(FieldError):
        field_info(flat, "z")
    assert "Unknown name 'w'" in custom_field_problem(flat, "a", "w * 2")


def test_the_shock_indicator_uses_all_three_velocity_components():
    sol = solution("hexahedra", n=4)                          # V . grad p / (c |grad p|) with grad p = (0.2, -0.1, 0.05) e5
    grad = np.array([0.2, -0.1, 0.05])
    inside = interior(sol)
    c = np.sqrt(1.4 * field_values(sol, "p") / RHO)
    expected = (VEL @ grad) / (np.linalg.norm(grad) * c)
    assert field_values(sol, "mach_normal")[inside] == pytest.approx(expected[inside], rel=1e-9)


# ---- XY curves ------------------------------------------------------------------------------------------------

def test_a_wall_cut_by_a_plane_gives_the_section_in_the_order_of_the_curve():
    sol = solution("tetrahedra")
    walls = Surface.boundary(*[p.name for p in sol.mesh.patches], name="walls")
    cut = Surface.plane((0.5, 0.5, 0.41), (0, 0, 1), "z = 0.41")
    surfaces = {"walls": walls, cut.name: cut}
    data = evaluate_surface(sol, walls)
    curve = cut_by_plane(data, cut.start, cut.normal)
    assert np.allclose(curve.points[:, 2], 0.41) and len(curve.segments) > 20
    (c,) = curves(sol, XYPlot(fields=["x"], surfaces=["walls"], cut_plane=cut.name, x_axis="s"), surfaces)
    assert c.style == "line" and not np.isnan(c.x).any()      # one closed curve: the square section of the box
    assert c.x[-1] == pytest.approx(4.0, rel=1e-12)           # its perimeter
    assert np.all(np.diff(c.x) > 0)
    assert c.y.min() == pytest.approx(0.0, abs=1e-12) and c.y.max() == pytest.approx(1.0)
    (cloud,) = curves(sol, XYPlot(fields=["p"], surfaces=["walls"]), surfaces)
    assert cloud.style == "points" and len(cloud.x) == len(data.points)
    with pytest.raises(ValueError, match="not one of the plane surfaces"):
        curves(sol, XYPlot(fields=["p"], surfaces=["walls"], cut_plane="walls"), surfaces)
    assert list(x_choices(sol)) == ["x", "y", "z", "s"]


def test_a_line_through_the_volume_plots_exactly_per_cell():
    sol = solution("hexahedra", n=8)
    line = Surface.line((0.3, 0.5, 0.52), (0.7, 0.5, 0.52), "line")
    (c,) = curves(sol, XYPlot(fields=["p"], surfaces=["line"], x_axis="x"), {"line": line})
    assert c.x[0] == pytest.approx(0.3) and c.x[-1] == pytest.approx(0.7)
    points = np.column_stack([c.x, np.full(len(c.x), 0.5), np.full(len(c.x), 0.52)])
    assert c.y == pytest.approx(pressure(points), rel=1e-12)


# ---- streamline seeds and streamlines ---------------------------------------------------------------------------

def test_seed_points_are_spread_and_repeatable():
    sol = solution("tetrahedra")
    plane = Surface.plane((0.5, 0.5, 0.5), (1, 0, 0), "mid")
    seeds = seed_points(sol, plane, 16)
    assert 8 <= len(seeds) <= 16 and np.allclose(seeds[:, 0], 0.5)
    assert (seed_points(sol, plane, 16) == seeds).all()        # no random numbers
    assert np.ptp(seeds[:, 1]) > 0.5 and np.ptp(seeds[:, 2]) > 0.5
    data = evaluate_surface(sol, plane)
    assert len(spread_points(data, 0)) == 0
    rake = Surface.rake((0, 0, 0), (1, 0, 0), 5, "rake")
    assert len(seed_points(sol, rake, 20)) == 5 and len(seed_points(sol, Surface.line((0, 0, 0), (1, 0, 0)), 7)) == 7
    cloud = point_cloud((0.5, 0.5, 0.5), 0.1, 50)
    assert len(cloud) == 50 and np.linalg.norm(cloud - 0.5, axis=1).max() <= 0.1
    assert np.abs(cloud.mean(axis=0) - 0.5).max() < 0.02
    assert len(seed_points(sol, Surface.point((0.5, 0.5, 0.5)), 30, radius=0.0)) == 1
    assert len(seed_points(sol, Surface.point((0.5, 0.5, 0.5)), 30, radius=0.1)) == 30


@pytest.mark.parametrize("kind", BOX_KINDS)
def test_streamlines_of_uniform_flow_are_straight_and_end_on_the_boundary(kind):
    sol = solution(kind, n=8, warp=0.02)
    seeds = np.array([[0.31, 0.42, 0.63], [0.5, 0.5, 0.5], [0.12, 0.8, 0.33], [2.0, 0.5, 0.5]])
    lines = trace(sol, seeds)
    assert len(lines) == 3                                    # the seed outside the mesh gives no line
    d = VEL / np.linalg.norm(VEL)
    for line, seed in zip(lines, seeds):
        r = line.points - seed
        assert np.abs(r - np.outer(r @ d, d)).max() < 1e-12   # every point on the straight line through the seed
        assert np.all(np.diff(r @ d) > 0)                     # in the direction of the flow
        assert line.points[line.seed] == pytest.approx(seed)
        for end in (line.points[0], line.points[-1]):         # both ends reach a wall of the unit box
            assert min(end.min(), 1.0 - end.max()) < 0.01
        assert (sampling.locate(sol, line.points[1:-1]) == line.cells[1:-1]).all()
    forward = trace(sol, seeds[:1], direction="forward")[0]
    assert forward.seed == 0 and forward.points[0] == pytest.approx(seeds[0])


@pytest.mark.parametrize("kind", ["hexahedra", "tetrahedra", "hex-prism"])
def test_streamlines_of_a_solid_body_rotation_are_circles(kind):
    sol = solution(kind, n=10, warp=0.02)
    c = sol.geom.cell_centres
    omega = 2.0                                               # [rad/s] about the z axis through (0.5, 0.5)
    V = np.column_stack([-omega * (c[:, 1] - 0.5), omega * (c[:, 0] - 0.5), np.zeros(len(c))])
    G = np.zeros((len(c), 3, 3))
    G[:, 0, 1], G[:, 1, 0] = -omega, omega
    seeds = np.array([[0.8, 0.5, 0.3], [0.5, 0.7, 0.7]])
    for line, seed in zip(trace(sol, seeds, direction="forward", velocity=(V, G), max_steps=400), seeds):
        radius = np.hypot(line.points[:, 0] - 0.5, line.points[:, 1] - 0.5)
        angle = np.unwrap(np.arctan2(line.points[:, 1] - 0.5, line.points[:, 0] - 0.5))
        turns = (angle[-1] - angle[0]) / (2.0 * np.pi)
        assert len(line.points) == 401 and turns > 5.0
        # Runge-Kutta 4: the radius grows by (omega dt)^6 / 144 per step, omega dt = half a cell / radius
        step = 0.5 * sol.geom.cell_size.max() / radius[0]
        assert np.abs(radius / radius[0] - 1.0).max() < 400 * step ** 6 / 144.0 * 1.5
        assert np.abs(line.points[:, 2] - seed[2]).max() < 1e-12


# ---- animation frames of a 3D run ----------------------------------------------------------------------------

def test_the_frame_recorder_counts_five_variables_in_3d_and_stays_inside_its_memory_limit():
    from aeroflowsim.post.animation import MAX_BYTES, FrameRecorder, frame_budget, frame_solution, recorder_for
    big = FrameRecorder(n_cells=1_000_000, n_vars=5)
    assert big.frame_bytes == 20e6 and big.cap == 20 and big.cap * big.frame_bytes <= MAX_BYTES
    assert FrameRecorder(n_cells=1_000_000).cap == 25         # 2D: four variables
    assert frame_budget(46_000, 5)["max_frames"] == 100 and frame_budget(1_000_000, 5)["max_frames"] == 20
    sol = solution("tetrahedra", n=3)
    rec = recorder_for({"record": True, "every": 0}, sol.mesh)
    assert rec.frame_bytes == 4.0 * 5 * sol.mesh.n_cells
    W = sol.W
    for it in range(1, 301):                                  # a long run: thinned to at most 100 frames
        if rec.due(it):
            rec.add(it, 0.0, W * (1.0 + 1e-3 * it))
    anim = rec.animation(301, 0.0, W)
    assert 50 <= anim.n <= 101 and set(anim.fields) == {"rho", "u", "v", "w", "p"}
    frame = frame_solution(sol, anim, 1)
    assert frame.mesh is sol.mesh and frame.W.shape == (5, sol.mesh.n_cells)
    assert field_values(frame, "speed") == pytest.approx(np.linalg.norm(VEL) * (1.0 + 1e-3 * anim.iterations[1]), rel=1e-6)
