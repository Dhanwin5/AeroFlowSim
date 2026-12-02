# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later
"""The illustrated user guide: docs/user_guide.md (every word of it) with pictures of the program placed next to the
text they show, written as docs/manual/AeroFlowSim_<version>_user_guide.html and .pdf.

Pictures: docs/manual/images (tools/manual_screenshots.py), docs/manual/user_guide_images
(tools/guide_screenshots.py) and docs/screenshots/* (tools/screenshots.py); the Messages panel of the last ones is cut
off, because it shows the folder the picture was taken in.

Needs the Python packages markdown and pillow, and Google Chrome or Microsoft Edge for the PDF:
    python tools/build_user_guide_pdf.py
"""

import base64
import re
import subprocess
import sys
from pathlib import Path

import markdown
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "manual"
SHOTS = OUT / "user_guide_images"

# (where, anchor, picture, caption): "after" = after the paragraph or list that contains the anchor text,
# "before" = before the line that starts with it. Pictures from docs/screenshots are given as "s:<path>".
FIGURES = [
    ("before", "## The five steps", "images/01_start_page.png",
     "The start page: templates on the left, example projects on the right."),
    ("before", "## The five steps", "images/02_new_project_dialog.png",
     "File > New project: choose a template, a name and the folder."),
    ("before", "## The five steps", "images/06_nozzle_run.png",
     "The Run step: residuals and monitors (thrust, mass flow) while the solver works."),
    ("before", "## The five steps", "images/07_nozzle_results.png",
     "The Results step of the nozzle: Mach contours, wall pressure against quasi-1D theory and the key numbers."),
    ("before", "## Post-processing", "images/03_nozzle_geometry.png",
     "Geometry step of a template: the shape with its named boundaries."),
    ("before", "## Post-processing", "images/20_workspace_2d.png",
     "The 2D geometry workspace: import, sketch, edit, booleans, enclosures and boundary names."),
    ("before", "## Post-processing", "images/22_workspace_sketching.png",
     "Sketching with the mouse: the line follows the cursor, with snapping and typed lengths."),
    ("before", "## Post-processing", "images/21_workspace_boundaries.png",
     "The Boundaries tab: every boundary of the fluid with its type."),
    ("before", "## Post-processing", "images/04_nozzle_mesh.png",
     "Mesh step: the mesh, its quality numbers and the quality histogram."),
    ("before", "## Post-processing", "images/05_nozzle_setup.png",
     "Setup step: gas, operating conditions, boundary-condition table and numerics."),
    ("after", "**Display** - per view", "images/08_results_display.png", "Results, Display tab."),
    ("after", "**Surfaces** - named surfaces", "images/09_results_surfaces.png", "Results, Surfaces tab."),
    ("after", "**Reports** - *Surface*", "images/10_results_reports.png",
     "Results, Reports tab: surface and volume integrals, flux balance, forces."),
    ("after", "**XY plot** - any fields", "images/11_results_xy_plot.png", "Results, XY plot tab."),
    ("after", "**Snapshots** - save", "images/12_results_snapshots.png", "Results, Snapshots tab."),
    ("after", "**Fields** - your own", "images/13_results_fields.png", "Results, Fields tab: your own formulas."),
    ("after", "**Animation** - play back", "images/14_results_animation.png",
     "Results, Animation tab: play the run back frame by frame, save GIF or MP4."),
    ("after", "1D unsteady results (Sod", "user_guide_images/g05_sod_results.png",
     "A 1D result (Sod shock tube): the field against the exact solution, with the playback bar."),
    ("after", "**Results > Report...**", "user_guide_images/g06_report.png",
     "The first page of an automatic report (HTML; a PDF is written next to it)."),
    ("after", "View > Units chooses", "images/16_units_dialog.png", "View > Units: the display units."),
    ("after", "**Structured C/O-grids.**", "user_guide_images/g02_structured_c_grid.png",
     "A structured C-grid round a NACA 0012: quadrilaterals that follow the body and its wake."),
    ("after", "**A mesh from another program.**", "images/50_imported_mesh_inputs.png",
     "Start from an existing mesh: the file, its unit and the boundary types."),
    ("after", "**A mesh from another program.**", "images/51_boundary_type_table.png",
     "Boundary types, Table...: one row per boundary name, with a drop-down for its type."),
    ("after", "**A mesh from another program.**", "images/52_imported_mesh_view.png",
     "The imported mesh in the Mesh step, with its quality numbers."),
    ("before", "Mouse: left drag rotates", "images/30_geometry_3d.png",
     "The 3D geometry workspace: tool bar, the body and its far field, the History list."),
    ("after", "**Mesh step.** Gmsh meshes", "images/31_mesh_3d.png",
     "A 3D mesh: boundary faces in their boundary colours, quality summary and histogram."),
    ("after", "**Mesh step.** Gmsh meshes", "images/32_mesh_3d_cut.png",
     "Cut: the whole cells a plane passes through."),
    ("after", "*Bodies > Sketch on a plane", "images/40_sketch_on_plane.png",
     "Sketching on a plane in 3D: the same tools as the 2D workspace."),
    ("before", "*Edit > Shell", "images/41_sketch_revolved.png", "The sketch revolved into a solid body."),
    ("after", "The **Blocking** tab of the 3D Geometry step", "images/45_blocking_tab.png",
     "The Blocking tab: blocks from a template, edge cells and spacing, O-grid, delete, suggestions."),
    ("before", "If you change the body or the enclosure afterwards", "user_guide_images/g07_blocks_sphere.png",
     "The result: a hexahedral O-grid round a sphere (symmetry planes and wall shown)."),
    ("after", "The template **Body in free stream (3D Euler)** (`external_3d`) solves", "images/33_setup_3d.png",
     "Setup step of a 3D run: free stream, reference values, boundary table and numerics."),
    ("before", "### The Results step in 3D", "s:docs/screenshots/Sphere_3D/run_light_100.png",
     "The Run step of a 3D run: residuals and monitors."),
    ("after", "**What you see.** In 2D", "images/34_results_3d.png",
     "3D results: a symmetry plane and the sonic surface coloured by Mach number, with streamlines."),
    ("after", "**What you see.** In 2D", "user_guide_images/g08_m6_wing.png",
     "Pressure coefficient on the ONERA M6 wing at Mach 0.84 (both halves shown): the lambda shock."),
    ("before", "Colour map, bands, contour lines with labels", "s:docs/screenshots/Sphere_3D/results_display_light_100.png",
     "Display tab of a 3D result."),
    ("before", "By clicking: *Point by one click*", "s:docs/screenshots/Sphere_3D/results_surfaces_light_100.png",
     "Surfaces tab of a 3D result: planes, iso-surfaces, clips, lines and points."),
    ("after", "**Reports tab.** Surface integrals", "s:docs/screenshots/Sphere_3D/results_reports_light_100.png",
     "Reports tab of a 3D result."),
    ("after", "**XY plot tab.** Choose fields", "s:docs/screenshots/Sphere_3D/results_xy_plot_light_100.png",
     "XY plot tab of a 3D result."),
    ("after", "**Animation tab.** 3D runs", "s:docs/screenshots/Sphere_3D/results_animation_light_100.png",
     "Animation tab of a 3D result."),
    ("before", "### The 3D nozzle template", "user_guide_images/g03_nozzle_3d_plume_geometry.png",
     "Two fluid zones: a quarter nozzle (orange) and its plume region (green) behind the exit."),
    ("after", "**3D nozzle (3D Euler)** (`nozzle_3d`)", "user_guide_images/g04_nozzle_3d_plume_mesh.png",
     "The mesh of the 3D nozzle with its plume region."),
    ("after", "The smart rule *Flow model*", "s:docs/screenshots/viscous/setup_light_100.png",
     "Setup step of a viscous run: the Flow model group and the wall boundary conditions."),
    ("after", "**Meshing for y+ = 1.**", "s:docs/screenshots/viscous/mesh_light_100.png",
     "Inflation layers at the wall for y+ = 1."),
    ("after", "**Results.** Key numbers: Cd split", "s:docs/screenshots/viscous/results_light_100.png",
     "Results of a laminar nozzle run."),
    ("after", "The 2D solver uses compiled kernels", "images/61_preferences.png",
     "Tools > Preferences: solver threads."),
    ("before", "## Where files live", "images/15_dark_theme.png", "The dark theme (Ctrl+T)."),
    ("before", "Zip a project folder", "images/60_gas_library.png",
     "Tools > Gas library: built-in gases with their sources, and your own gases."),
    ("after", "**Turn it on:** Tools > Assistant settings", "s:docs/screenshots/assistant/assistant_review_light.png",
     "The Assistant panel of the Setup step: proposed values to tick and apply."),
    ("before", "If the file already lists other servers", "user_guide_images/g01_ai_assistants.png",
     "Tools > Use with AI assistants: allow the connector, choose the workspace folder, copy your app's text."),
]

CSS = """
@page { size: A4; margin: 16mm 14mm 16mm 14mm; }
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1f2937; }
h1 { font-size: 22pt; color: #0e7490; margin: 0 0 6pt; }
h2 { font-size: 16pt; color: #0e7490; border-bottom: 1.5pt solid #0e7490; padding-bottom: 3pt; margin-top: 22pt;
     page-break-before: always; }
h3 { font-size: 12.5pt; color: #155e75; margin-top: 16pt; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f1f5f9; padding: 0 2pt; }
pre { background: #f1f5f9; padding: 6pt 8pt; border-radius: 4pt; font-size: 8.8pt; white-space: pre-wrap;
      page-break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; margin: 6pt 0; font-size: 9.5pt; page-break-inside: avoid; }
th, td { border: 0.6pt solid #cbd5e1; padding: 3pt 6pt; vertical-align: top; text-align: left; }
th { background: #e0f2fe; }
figure { margin: 10pt 0; text-align: center; page-break-inside: avoid; }
figure img { max-width: 100%; max-height: 120mm; border: 0.6pt solid #cbd5e1; }
figcaption { font-size: 9pt; color: #475569; margin-top: 3pt; font-style: italic; }
.cover { text-align: center; padding-top: 70mm; page-break-after: always; }
.cover h1 { font-size: 34pt; }
.cover .sub { font-size: 14pt; color: #475569; margin: 8pt; }
.toc { page-break-after: always; }
.toc ol { font-size: 11pt; line-height: 1.7; }
"""


def picture(src):
    """The picture as an embedded data URL (one self-contained file); screenshots lose their Messages panel."""
    if src.startswith("s:"):
        path = ROOT / src[2:]
        im = Image.open(path).convert("RGB")
        im = im.crop((0, 0, im.width, int(im.height * 0.855)))           # cut off the Messages panel
        SHOTS.mkdir(parents=True, exist_ok=True)
        path = SHOTS / ("s_" + "_".join(Path(src[2:]).parts[-2:]))
        im.save(path)
    else:
        path = OUT / src
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def insert_figures(text):
    lines = text.split("\n")
    extra = {}                                                          # line index -> figures placed before it
    for where, anchor, src, caption in FIGURES:
        hits = [i for i, ln in enumerate(lines) if anchor in ln]
        if not hits:
            raise SystemExit(f"anchor not found: {anchor}")
        i = hits[0]
        if where == "after":
            while i < len(lines) and lines[i].strip():
                i += 1
        html = (f'<figure><img src="{picture(src)}"><figcaption>{caption}</figcaption></figure>')
        extra.setdefault(i, []).append(html)
    out = []
    for i, ln in enumerate(lines + [""]):
        for html in extra.get(i, []):
            out += ["", html, ""]
        if i < len(lines):
            out.append(ln)
    return "\n".join(out)


def browser():
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if Path(p).is_file():
            return p
    raise SystemExit("Chrome or Edge is needed for the PDF")


def main():
    __version__ = re.search(r'__version__ = "([^"]+)"', (ROOT / "aeroflowsim" / "__init__.py").read_text()).group(1)
    text = (ROOT / "docs" / "user_guide.md").read_text(encoding="utf-8")
    text = re.sub(r"^# AeroFlowSim user guide\n", "", text)
    text = re.sub(r"^Contents: .*?\n\n", "", text, flags=re.S | re.M)            # the PDF has its own contents
    text = re.sub(r"(?m)^   ([*-] )", r"    \1", text)     # nested lists need 4 spaces in python-markdown
    body = markdown.markdown(insert_figures(text), extensions=["tables", "fenced_code", "toc", "sane_lists"])
    heads = re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', body)
    toc = "".join(f'<li><a href="#{i}">{t}</a></li>' for i, t in heads)
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>AeroFlowSim {__version__} - User guide</title><style>{CSS}</style></head><body>
<div class="cover"><h1>AeroFlowSim</h1><div class="sub">User guide, version {__version__}</div>
<div class="sub">Free, open-source CFD for nozzle and propulsion aerodynamics</div>
<div class="sub" style="font-size:11pt;margin-top:30mm">Every picture is taken from the program itself.<br>
Installers: github.com/Dhanwin5/AeroFlowSim/releases</div></div>
<div class="toc"><h1>Contents</h1><ol>{toc}</ol></div>
{body}
</body></html>"""
    page = OUT / f"AeroFlowSim_{__version__}_user_guide.html"
    pdf = OUT / f"AeroFlowSim_{__version__}_user_guide.pdf"
    page.write_text(html, encoding="utf-8")
    subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", page.as_uri()], check=True,
                   capture_output=True, timeout=300)
    print(pdf)


if __name__ == "__main__":
    main()
