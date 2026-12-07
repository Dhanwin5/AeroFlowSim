# AeroFlowSim user guide

AeroFlowSim 0.4.1 (2D and 3D Euler; 2D laminar and turbulent; 3D laminar). A GUI-first, open-source CFD solver for nozzle and propulsion aerodynamics, with
built-in validity checks and published validation. This guide shows how to install it, make a first project, use
every step page and the post-processing tools, write a report, and where your files live.

Contents: [Install](#install) · [The AI chat](#the-ai-chat-start-here) · [First project](#first-project) · [The steps](#the-five-steps) ·
[Post-processing](#post-processing-the-results-step-for-2d-flows) · [Report](#the-automatic-report) ·
[Units](#units) · [Keyboard](#keyboard-shortcuts) · [Files](#where-files-live) ·
[Command line](#command-line-and-scripts) · [Troubleshooting](#troubleshooting)

## Install

**Windows installer.** Download `AeroFlowSim-<version>-setup.exe` from the GitHub releases page and run it. It installs for your user only (no administrator
rights) into `%LOCALAPPDATA%\Programs\AeroFlowSim`, adds AeroFlowSim to the Start menu and lets you open a project by
double-clicking the file `project.afsproj` inside its folder. Uninstall from Windows Settings > Apps, or the
"Uninstall AeroFlowSim" Start-menu entry; your projects are never deleted.

The installer is **not code-signed** yet. Windows SmartScreen may say "Windows protected your PC": click
*More info*, then *Run anyway*. The download size is about 250 MB (Qt, VTK, Gmsh, NumPy/SciPy are included).

**macOS installer** (Apple silicon: `AeroFlowSim-<version>-macOS-arm64.dmg`; Intel Macs: `...-macOS-x86_64.dmg`).
Open the .dmg and drag AeroFlowSim onto Applications. The app is **not signed by Apple** yet, so the first time
macOS says it cannot check it: right-click (or Control-click) AeroFlowSim in Applications, choose *Open*, then *Open*
again (on recent macOS: System Settings > Privacy & Security > *Open Anyway*). After that it opens normally. On Intel
Macs the solver runs without its compiled (Numba) kernels, which no longer support them: every feature works and the
results are the same, but runs take several times longer than on Apple silicon. Your
settings, log and own gases are in `~/Library/Application Support/AeroFlowSim`; projects in
`Documents/AeroFlowSim Projects`. Uninstall: drag AeroFlowSim from Applications to the Bin.

**Linux AppImage** (`AeroFlowSim-<version>-x86_64.AppImage`, for Ubuntu 22.04 and newer and similar systems): one
file, nothing to install. Make it runnable and start it:

```bash
chmod +x AeroFlowSim-*-x86_64.AppImage
./AeroFlowSim-*-x86_64.AppImage
```

If it says FUSE is missing, install `libfuse2` (Ubuntu: `sudo apt install libfuse2`) or start it with
`--appimage-extract-and-run`. The command line works the same: `./AeroFlowSim-...AppImage run "My nozzle.afsproj"`.

**With pip** (Windows, macOS or Linux, Python 3.13): everything, including the templates and example projects:

```bash
python3 -m venv aeroflowsim-env
source aeroflowsim-env/bin/activate        # Windows: aeroflowsim-env\Scripts\activate
pip install --pre aeroflowsim                 # --pre: the current versions are alphas
python -m aeroflowsim gui
```

On Linux the Gmsh mesher needs a few system libraries: `sudo apt install libglu1-mesa libxcursor1 libxft2
libxinerama1`.

**From the source code** (any system with Python 3.13):

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m aeroflowsim gui
```

## The AI chat (start here)

Type what you want in plain words; AeroFlowSim sets the simulation up, shows you its plan, runs it when you press
**Run**, and answers with numbers, pictures and how far you can trust them. You never need the workbench (the
Geometry, Mesh, Setup, Run and Results steps), but it is one click away and shows the same project.

**Open it:** press **Start a chat** on the start page, or **Chat** in the tool bar (Ctrl+Shift+C; press it again for
the workbench). The chat works on every computer with no AI at all (**Guided (no AI)**, shown at the top right);
a local AI (Tools > Set up local AI, below) only reads longer sentences better.

### Three example conversations

**1. Thrust of a cold-gas thruster.**

> **You:** Nitrogen nozzle, 10 bar, 300 K, 2 mm throat, 6 mm exit diameter, 8 mm inlet diameter, what thrust?
> **AeroFlowSim:** New simulation: Axisymmetric nozzle (recommended: 2D effects; about a minute), saved as the project
> "Axisymmetric nozzle, N2, 10 bar, 300 K". [Quick 1D estimate instead]
> **AeroFlowSim:** *Run plan:* what will run and the usual time ("1 run, Euler, usually about 30 s, with the automatic
> mesh check"), every key input with its value and where it came from ("from your text", "you chose", "default", all
> editable with **Edit**). **Details** (folded): the size, the time at most if a run does not converge, the other
> settings and the numerics. [Run (about 30 s)] [Edit] [Open in workbench]
> **You:** *(click)* Run - a progress card with **Stop** and **Cancel**, then *Run 1: converged*: the thrust first
> (the number you asked for), then every key number; one line *Mesh check: ...; on a coarser mesh ... (0.5 %)* with
> **Why?**; and **Can you trust it?** (below).

The chat asks only for what your text does not give and has no sensible default (a nozzle's chamber pressure, a
body's Mach number); everything else starts at the template's default and is listed on the plan card. A request about
thrust, Isp, chamber pressure or a throat always starts a nozzle template, never the body in a free stream. Projects are
named from the plan ("Wedge 10°, Mach 2.5", "Nose cone, Mach 1 and 3"); rename them in the chat list. The time on the
card is the usual one, measured on converged runs; a run that does not converge can take up to the time under
**Details**.

**Plain words work too.** `a plane wing at the speed of sound` (a NACA 0012 airfoil at Mach 1),
`what happens to air at twice the speed of sound on a pointed nose` (a nose cone at Mach 2), `a bullet at 900 m/s`,
`a car at 130 km/h` (speeds in km/h, m/s, mph or knots become a Mach number with the free stream's speed of sound;
the plan says the conversion), `i want to see a shock wave` (a 10° wedge at Mach 2, the classic oblique shock),
`how hot does the nose of a spaceship get coming back` (the capsule at Mach 6, with the note that this version has no
high-temperature gas effects, so the nose temperature is an upper bound). When the speed is not given, the chat asks
**How fast does it fly?** with buttons (*Model rocket (about 100 m/s)*, *Speed of sound (Mach 1)*, *Twice the speed
of sound (Mach 2)*) and a box for a typed speed; "supersonic" and "hypersonic" offer Mach 2 and Mach 6 first.

**2. A follow-up.** Type `now at 30 bar`: a new plan (the first run is kept as "Chat run 1"), **Run**, then
`compare`: both runs side by side with the change of every number in %.

**3. Pictures and files.** `show me the Mach number`, `plot the wall pressure`, `residual history`,
`temperature along the axis`, `show the mesh`, `export a csv`, `make a report`. Every result card also has buttons
for these.

An airfoil works the same way: `NACA 0012 at Mach 0.8 and 1.25 degrees angle of attack`, or
`10 degree wedge at Mach 2 in air`.

**4. Several values: a series.** `Draw a 2D nose cone of dia = 1m and length =1 and analyze them at mach 1.2 and
mach 1.5` gives ONE plan card with *2 runs: Mach 1.2, Mach 1.5* and the time for both (also `Mach 1, 2
and 3`, `at 10 and 20 bar`). **Run 2 runs** runs them one after another on the same project; each run is kept
("Chat run 1", "Chat run 2"). The answer is one table (a column per run, a row per key number) and a picture of each
run. **Stop** ends the series after the run it stopped (**Continue the series** runs the rest); a series never
resumes by itself. The smart rules look at every value: a strong-shock start needed only for the highest Mach number
is on the card too ("For Mach 3: ..."). A number written without a unit takes the unit of the same kind of
number in your message (`dia = 1m and length = 1` -> 1 m; the plan says so).

![A series answer](screenshots/chat/chat_series_light.png)

### Pictures and the Results panel

Pictures show the body, not the whole far field: a body in a free stream is framed with about three body lengths of
flow around it (the shock in front, the wake behind), mirrored about the axis for axisymmetric results. Change a
picture in words; it keeps its other settings, as the workbench does:

| Say | It does |
|---|---|
| `temperature`, `pressure`, `Cp`, `total pressure`, `density`, `velocity`, `schlieren` | that field (also your own fields) |
| `20 levels`, `contour lines`, `12 bands`, `banded`, `cell values` | contour lines / colour bands |
| `viridis`, `coolwarm`, `grey`, `Mach from 0.5 to 3`, `automatic range`, `log scale` | colour map and range |
| `streamlines`, `vectors`, `mesh edges`, `mirror` (and `no streamlines` ...) | overlays |
| `zoom on the nose`, `the wake`, `the base`, `the body`, `zoom out` / `whole domain` | the region shown |
| `Cp along the wall`, `pressure along the axis`, `residuals`, `the mesh` | a plot instead |
| `export csv`, `export vtu`, `export tecplot`, `export png`, `report` | a file (Open / Show folder) |
| `integrals`, `surfaces`, `snapshots`, `xy plot`, `custom field` | that tab of the Results panel |

**The Results panel** (button **Results** at the top, or *Show in the Results panel* under a picture) opens next to
the chat: it is the workbench's own Results workspace, with the same views and panels, so nothing needs the
workbench. Zoom with the wheel, pan by dragging, hover to read the values, click to probe a point, right-click for
a line probe or a streamline seed. The Display, Surfaces, Reports, XY plot, Snapshots, Fields and Animation tabs do
everything the Results step does (any field and custom formula, bands, ranges, colour maps, streamlines, line
probes, surface plots, integrals and report definitions, snapshots side by side, export, the report). A chat command
changes its first view. **Hide** closes it.

![The Results panel in the chat](screenshots/chat/chat_results_panel_light.png)

### What it can do, and what it cannot

| It can | It cannot (yet) |
|---|---|
| Quasi-1D nozzles, axisymmetric nozzles (2D Euler), bodies and airfoils in a free stream (2D), 3D bodies and 3D nozzles (say "3D") | A 3D STEP solid from the chat (attach 2D files; 3D CAD in the workbench) |
| Your own 2D drawing or CAD (DXF, STEP, IGES, coordinates) and your own mesh (Gmsh, Fluent ASCII, SU2, CGNS): **Attach** or drop the file | Name boundaries it cannot place itself in more than 12 rows (the workbench's Geometry step does) |
| A series: several values of one input ("at Mach 1 and 3"), or a sweep ("from 5 to 30 bar in 6 steps"), compared in one table and one plot | Two inputs varied at once (a series is one input; run one series, then ask for the next) |
| Explain a result: "why did it diverge?", "why is the thrust lower than theory?", "what limits the accuracy?" | Explain in its own words: the explanations are filled from the run's numbers and checks, with links to the manuals |
| Read numbers with units (bar, kPa, psi, K, degC, mm, in, deg), gases by name, options by name | Guess a number you did not type: anything missing is asked with buttons, defaults are listed openly |
| Run, stop, continue, cancel; keep every run of the chat for comparison | Run anything without your click on **Run** |
| Numbers, contours, wall and axis plots, residuals, mesh, CSV / VTU export, HTML report | Write its own numbers: every number comes from AeroFlowSim's results |
| "Can you trust it?", a finer mesh for mesh independence (the Grid Convergence Index after three meshes) | Several simulations in one chat: one chat is one project (start a **New chat**) |

**Can you trust it?** Under every result, ONE answer first, about the numbers you asked for (else the template's
key numbers), in plain words and one colour:

| Colour | Says | Means |
|---|---|---|
| green | *Ready to use: the drag coefficient Cd is reliable on this mesh.* | every check passes, also on a finer mesh |
| blue | *Ready to use: one optional improvement.* | your number is fine; a tip would make the run better (a finer mesh, a wall resolution that only changes the 0.02 % friction part, ...) |
| amber | *Use with care: the drag coefficient Cd is affected because y+ is 193 at the wall (friction is 10 % of it).* | something touches your number |
| red | *Not usable yet: the run diverged, press "Apply: Lower CFL".* | no result to use; the button tries the fix |

The trust card judges convergence as engineers do: by whether **your number has settled**, from its own history,
not by the residual alone. *Cd settled (0.02 % over the last 600 iterations); the residual stopped at 1e-5, which is
usual for this flow (shocks and wakes)* is green and ready to use. *Cd = 0.921 ± 0.004 (oscillating)* is green when the
band is within 1 % (use the mean). Amber only when the number is still drifting (*Not converged: Cd is still changing*,
with **Continue the run**) or oscillates more than that; red when the run diverged. Runs without such a history (1D)
are judged by the residual, as before. **Continue the run** after Stop carries on from the iteration where it stopped, on the same mesh
(*Continued from iteration 300 of run 1*); it does not run the mesh check again.

Amber and red only appear when a problem touches a number you asked for or a key number; anything else is a blue
tip. The fixes are buttons right under the answer (**Re-mesh for y+ ≈ 1**, **Run a finer mesh**, **Continue the
run**, **Apply: ...**), each giving a plan card first. **Show the N checks** unfolds one short line per check (hover
for the details, e.g. the Grid Convergence Index of the mesh check); the Validation line has **Details**. In the
result card every key number has its mark: **✓ reliable**, **⚠ with care** or **✖ not usable**. Wall y+ appears
only for viscous runs. A diverged run shows no numbers.

![The trust card in its four states](screenshots/chat/chat_trust_blue_light.png)

After every answer, chips offer the usual next step (*Mach number 1.8 too*, *Show Cp on the wall*, *Streamlines*,
*Finer mesh*); the plan card starts with one line saying what will run (*Will run: 2 runs, Euler, up to about 3
min.*); an error says what happened, that your inputs are kept, and which button to press.

**What runs is exactly the plan card.** The card always shows the flow model (Euler, Laminar, Spalart-Allmaras, ...)
and every setting that differs from the template's defaults, each with its source. Choosing a viscous model (for
example with the suggestion's **Use Spalart-Allmaras**) also puts the smart rule's inflation layers on the card: a
first cell for y+ about 1 and enough layers for the boundary layer, so the wall is resolved. If anything changed
after the card (in the workbench, say), **Run** shows a new card instead of running.

**Triangle meshes.** On triangles a blunt body's wake is the hard part: the least-squares gradient there uses only the
3 face neighbours of a cell and is noisy, and behind a sharp rear corner (a flat base, a wedge) the wake is almost
empty, so one implicit step could drive a cell's pressure negative. Before 5 Dec 2026 the nose cone and wedge diverged
and the cylinder and the 15 deg cone at Mach 3 did not converge on the default mesh. The Setup step's **Triangle-mesh
settings (node gradients, update limit 0.2)** (Numerics, ticked in the body, custom-geometry and imported-mesh
templates) now use gradients from node values (as in 3D) and limit each cell's change to 20 % per iteration, on
triangle meshes only; the plan card says so. Structured and quad-dominant meshes keep least squares and no limit; a
gradient you choose or a limit you type always wins. After a divergence, the first fix offered (and the chat's
self-repair) is the update limit, or node gradients when the limit is already on.

**3D in the chat.** Say "3D": `sphere of diameter 1 m in 3D at Mach 2`, `a 3D nozzle with a plume`. A 3D run can take
hours: the plan card shows the time (an upper bound) and the memory it needs, and when either is above your limit
(Tools > Use with AI assistants: 10 min, 70 % of the free memory by default) it says so in amber and **Run** asks once
more (**Run anyway**). The pictures are a slice through the body and the walls coloured by the field.

**Your own files.** Press **Attach...** (or drop the file on the chat):
* a **mesh** (.msh Gmsh / Fluent ASCII, .su2, .cgns): it is copied into a new project; each boundary of the file gets a
  row of type buttons (inlet, outlet, wall, symmetry, axis, farfield), preset where its name says what it is; then
  **Use these boundary types**;
* a **2D drawing or CAD** (.dxf, .step, .iges, coordinates): imported as the Geometry step does. A closed outline (a
  body) asks which fluid domain goes round it (circle, rectangle, C-domain); a duct or nozzle gets its unnamed edges as
  rows preset from where they lie (inlet left, outlet right, axis on y = 0, walls elsewhere). Say "axisymmetric" in
  your message for an axisymmetric geometry.
Nothing comes in without your click or drop; text in a file (boundary or layer names) is only used as names.

**Shapes from plain words.** `air flow around my car`, `draw a car`, `draw a model rocket`, `draw a bird wing`,
`draw an airship`: the chat shows three shapes of that family side by side, drawn exactly by AeroFlowSim at their usual
size: the three rear shapes of the DrivAer generic car, the reference of car aerodynamics (*A saloon (notchback)*,
*A fastback*, *An estate car*); more with **Show more**: an SUV, a van and the Ahmed body (the simple test car). No AI is needed and you never need a number; a length in your words (`4.5 m long`, `0.3 m chord`) scales them.
**Use 1 / 2 / 3** makes it the shape; then **Longer**, **Shorter**, **Taller**, **Lower** (a car: one step
is the range of the DrivAerNet++ variants, +130 / -60 mm in length, +90 / -60 mm in roof height), or in words `a bit longer`,
`a lot lower`, `more like a van`; **Show the sizes** lists its numbers to edit. A car is asked "How fast does it go?"
with road speeds (motorway 130 km/h, town 50 km/h, racing 300 km/h). The car shapes are 2D side views in a free stream
(no wheels; on the road by default: the road is the line under the car, a slip wall, the car at its ride height above it; **In free air instead** is one click; the plan card says which): they show the flow around the shape, not the drag of a car on a road. Families: cars (notchback,
fastback, estateback, SUV, van, Ahmed body), airships, wing sections (NACA 6409 bird-like, 4412 glider, 0012 symmetric), rockets
and bullets. With a local or online AI, other words for these ("a big floating balloon thing") are matched by the AI,
which only chooses the family, never draws.

**Draw from words, freely** (experimental; needs a local or online AI), for a shape outside the families (`draw a kidney bean`). Many drawings are not usable yet (measured: 2-3 of
15 with the Standard model, 5 of 15 with the Large one); for a real design attach your CAD or coordinates file. `draw a car side profile, 4.5 m long`: the AI fills three
drawings (lists of drawing steps: lines, arcs, splines, fillets, a mirror for symmetric bodies), AeroFlowSim checks each
one (closed, not crossing itself, a sensible size, the length you asked for) and builds it with the geometry kernel,
then shows them side by side with their sizes. **Use 1 / 2 / 3** makes the chosen one your geometry (editable in the
workbench's sketcher); **Try again** draws three new ones; `like the second but a lower roof` changes that one. Nothing
is meshed before you pick. Small slips (an "arc" that is straight, a step that goes nowhere, a half outline not ending
on the axis) are repaired and the card says what was repaired; a drawing the geometry kernel cannot build within 30 s
is refused. Small local models give rough shapes: for a real design
attach your CAD file. A shape of the
library (`draw a nose cone`, `a rocket at Mach 2`) uses the library's exact shape instead. In guided mode (no AI) the
chat offers the library, Attach and the sketcher.

**New shapes.** *Rocket body (nose, body, boat-tail)* (a Haack, ogive, power-series or elliptical nose, a cylinder and a
conical boat-tail; fins need the 3D template) and *Nozzle with plenum* (settling chamber, conical contraction, rounded
throat, conical divergence).

**The automatic mesh check.** When the run is quick (1D, 2D Euler: seconds), the chat first runs the same case by
itself on the next coarser mesh (cell sizes x 2), then on the plan's mesh, and the answer says how much the number
changes: *Mesh check: Cd 0.3666 on this mesh (9,033 cells); on a coarser mesh (5,056 cells) 0.3678 (0.33 %): this mesh is
within about 0.33 % of a mesh-independent value.* The difference to a coarser mesh is a conservative estimate of the
mesh error; "Ready to use" (green) needs it within 1 %. The project stays on the plan's mesh. It runs for one planned
run; not for the runs of a series (it would double their number: check one of them with **Run a finer mesh**) and not
for a "Run a finer mesh" run (that run is already a mesh study). 3D and slow viscous runs
keep the button **Run a finer mesh (about N min)**. **Turn off automatic mesh checks** under the check's line switches it
off for the chat.

**Sweeps.** `chamber pressure from 5 to 30 bar in 6 steps` (without "in N steps": 5 runs) is a series of evenly spaced
values: one plan card, one table and a plot of the asked number against the swept input. A chat closed in the middle
of a series offers **Continue the series** when you open it again.

**Why ...?** Ask about the result: *why did it diverge?* (where, the CFL back-offs, what to try, with buttons), *why
is the thrust lower than theory?* (the computed and ideal values and the reasons present in this run: discharge
coefficient, total-pressure loss, viscosity, exit-flow divergence), *what limits the accuracy?* (convergence, mesh
check, wall resolution, validation). Every number is the run's; links open the manual sections.

**Online AI (your own key).** If you turned on the online provider in Tools > Assistant settings (its own opt-in,
your key in the system's key store), the chat can use it as its brain, with the same checks as the local AI. Your
messages then go over the internet to that service (the label says so); projects and results never do.

**Installer.** The tick box *Set up local AI after installing* only opens Tools > Set up local AI at the first start;
the installer downloads nothing.

### The sidebar: your chats

Every chat is a project in `Documents\AeroFlowSim Projects` (its conversation is the file `chat.jsonl` inside, so a
zipped project carries its chat). The sidebar lists the chats, newest first, with a dot: green converged, amber
stopped, red diverged, grey not run yet, blue running. Search finds words in names and messages. Right-click a chat:
**Open**, **Rename** (renames the project folder), **Duplicate**, **Open in workbench**, **Delete** (moves the whole
project folder to the recycle bin after asking; restore it from there).

Changing an input in the workbench while the chat is open is fine: the chat says "Changed in the workbench: ..." when
you come back. Inputs set in the chat are saved at once and can be undone with Edit > Undo in the workbench.

### Privacy

| What | Where it goes |
|---|---|
| Your messages, projects, results | Nowhere. Guided mode reads them inside AeroFlowSim; a local AI runs on this computer (localhost) |
| Feedback (**Useful** / **Not useful** under each answer) | The file `feedback.jsonl` in the project. **Chat > Copy feedback** puts it on the clipboard; you send it yourself if you want |
| The internet | Only for **Set up local AI**, and only when you click *Download the installer* or *Get the model* |

### Set up local AI (optional)

**Tools > Set up local AI** (also on the chat's first card) looks at your computer and suggests a brain:

* **Large (more reliable, 5 GB download)** with a graphics card of 4 GB or more;
* **Standard (fast, 2.5 GB download)** with no such card but 16 GB of memory;
* **Guided (no AI)** below 16 GB, where a model would compete with the solver for memory.

The local AI runs in a separate free program, the local AI server. If it is not installed, press **Download the
installer** (Windows and macOS; progress and Cancel), then **Run the installer**, then **Check again**. Press **Get
the model** (the server downloads it; progress and Cancel), then **Use this brain**. The technical model name and the
server's port are under *Advanced*. On Linux, install the server with its own one-line command (see "The optional
assistant" below for its name), then press Check again.

Measured on a laptop with 32 GB of memory and an 8 GB graphics card, one whole chat session (first message, run,
four follow-ups with two runs) with the Standard brain:

| | First message | Each follow-up | Whole session (incl. two quasi-1D runs) |
|---|---|---|---|
| On the graphics card | 7 s | 3 s | 57 s |
| On the processor only | 27-38 s | 5-16 s | 72-84 s |

Loading the model when the chat opens takes another 2-5 s (in the background). Guided mode answers at once. The
solver's own time is the same with every brain.

### When it misunderstands

* Read the run plan before pressing Run: every value says where it came from (also a value you typed that equals the
  default). **Edit** changes them in a small form.
* A number written without a unit and with no other number of its kind in the message is not guessed: **Not used**
  asks for the unit (`length 1 m`).
* A line **Not used: ...** says what was refused and why (for example a number that was not in your text).
* Write numbers with their unit and name: `throat diameter 2 mm`, `30 bar chamber pressure`, `5 degrees angle of attack`.
* "It did not understand": use a button, or say it differently (`show the Mach number`, `what thrust?`).
* For anything the chat cannot set, press **Open in workbench**: the same project, every input.

## First project

1. Start AeroFlowSim. The start page offers the templates and the example projects (N2 nozzle, NACA 0012
   transonic, Mach 2 wedge, Sod shock tube).
2. **File > New project**, choose *Axisymmetric nozzle (2D Euler)*, give it a name. Projects are saved in
   `Documents\AeroFlowSim Projects` unless you choose another folder.
3. Press **Run** (F5). AeroFlowSim makes the mesh, then solves; the Run step shows the residuals and the monitors
   (thrust, mass flow) live. Stop keeps the flow of that moment; Run again continues from it.
4. Open **Results**: Mach contours, wall pressure against quasi-1D theory, key numbers (thrust, Isp, Cd).

## The five steps

The workflow strip at the bottom shows each step's status: green up to date, amber needs update (an input it depends
on changed), grey not started, red failed. A running job shows its progress and a cancel button in its chip.

- **Geometry** - the template's shape, or your own: import CSV / DAT / DXF / STEP / IGES, sketch with the mouse
  (lines, arcs, splines with snapping, constraints and dimensions), edit (move, rotate, fillet, trim, offset, ...),
  booleans, enclosures (far-field circle, box, C-domain, nozzle plume region), name boundaries by clicking, add
  refinement regions. Every edit can be undone.
- **Mesh** - structured or Gmsh meshes (triangles, quad-dominant, inflation layers); quality fields and checks;
  click a cell for its values.
- **Setup** - gas, operating conditions, the boundary-condition table (one row per named boundary), numerics.
  *Suggested numerics* proposes CFL, first-order start and initial solution, with reasons.
- **Run** - Run / Continue, Start from scratch, Stop. *Start options* holds the **patch regions** (boxes or circles
  with their own p, T, u, v on top of the Initial solution, for a start from scratch) and the switch for starting a
  run on a **new mesh from the old solution interpolated onto it** (on by default; the Run step says when it is
  used). Your **report definitions marked "monitor"** are plotted next to the built-in monitors and written to
  `results/report_<name>.csv` while the run goes on; a continued run continues the file, Start from scratch begins a
  new one.
- **Results** - for 1D flows: field plots against the exact solution, x-t diagram. For 2D flows: the
  post-processing workspace described next.

## Post-processing: the Results step for 2D flows

(3D results use the same workspace; what differs is in *The Results step in 3D* further down.)

On the left are seven panels (tabs on the left edge); on the right one, two or four views of the flow (their cameras
are linked: pan or zoom one and the others follow), and under them the plots and the key numbers.

**Display** - per view: what it shows (the current result, a snapshot, or the difference current minus snapshot
with a blue-white-red colour map), the field (flow fields, derived fields such as Cp, schlieren, vorticity, the shock
indicator, mesh quality, the residual of the last iteration per cell, and your own fields), colouring (smooth from
node values, cell values, or bands), contour lines (number or typed levels, labels), colour map, range (automatic,
typed, over all snapshots, clipped), log scale, colour-bar position and number format, mesh edges, boundaries,
vectors (velocity or a gradient; size, density, equal length, colour by a field), streamlines (from a line or rake
surface or from clicked points, with arrow marks), mirror about the axis, and the 3D revolved view of axisymmetric
results (rotate it with the mouse; Reset view returns to 2D). **Saved scenes** keep all of this plus the camera in
the project; Restore brings a scene back in one click. **Picture**: PNG at 1-8 x the window resolution, transparent
background, paper style (light, whatever the theme); Copy puts it on the clipboard. **Histogram** shows the
distribution of the field (cell count or volume-weighted) with min / mean / max.

In the view: hover for the value under the mouse; click a cell to see all its values in Properties; right-click for
*Probe here*, *Pin a probe here* (a point surface), *Start a line surface here*, *Seed a streamline here*, *Zoom to
fit*, *Reset view*, *Save picture*.

**Surfaces** - named surfaces for plots and integrals: boundaries (always available), lines, rakes (lines with seed
points), points, iso-lines (where a field has a value) and lines x = c / y = c. Create them by typing values (in your
length unit) or by clicking: *Line by two clicks*, *Point by one click*. Rename, edit, delete, show or hide. Surfaces
are geometric, so they survive re-meshing.

**Reports** - *Surface*: area, integral, area- or mass-weighted average, mass flow, flux of mass / momentum / energy,
min, max, standard deviation on any surface (planar: per metre of depth; axisymmetric: the full circle). On a
boundary the mass flow uses the solver's own boundary fluxes, so it equals the solver's number. *Volume*: volume,
mass, volume-weighted average, min, max over the domain, a box or a circle. *Fluxes*: mass, momentum and energy
through every boundary and the net imbalance. *Forces*: pressure force and moment of any walls, body and wind axes,
coefficients with editable reference values, centre of pressure. *Definitions*: "Keep as report definition" turns
any of these into a named quantity of the project, evaluated after every run; *Monitor settings* makes it a live
monitor and, if wanted, a convergence criterion (settled within a tolerance over a window of iterations).

**XY plot** - any fields along one or more surfaces, against x, y, arc length or another field; reference data from
a CSV file (two columns x, y in SI units) as markers; snapshots overlaid as dashed lines; log axes; cell values as
steps. The plot appears in the Plots area; save it as PNG / SVG / PDF (paper style) or CSV, or keep its settings in
the project.

**Snapshots** - save the current result under a name (compressed, with its mesh), rename, delete (asked first),
restore as the current result (you are offered to save the current one first), compare with the current result (four
views: current, snapshot, difference, and a key-number table). The panel shows the project size and warns above
500 MB.

**Fields** - your own field functions: a name and a formula of fields and constants, e.g. `p / 1e5`,
`sqrt(u**2 + v**2)`, `rho * u`. Allowed: + - * / ** %, numbers, field names, `pi e g0 gamma R`, and functions such
as `sqrt exp log log10 abs sin cos tan minimum maximum`. The formula is checked as you type (unknown names, syntax,
adding different units); it can never run other code. Your fields are available everywhere a field is.

**Animation** - play back how the flow developed during the run. While the run is solving, AeroFlowSim keeps
*frames* of the flow (density, velocity and pressure in every cell); the last frame is the final result. For a
steady run the frames show the convergence in pseudo-time: the start-up transient (shocks forming and moving into
place) until the steady state. Press Play; the first / previous / next / last buttons and the slider step through the frames; the label shows
the iteration (or the time of a time-accurate run). Speed (2-30 frames per second), Loop, and the colour range:
*Fixed over all frames* (default: a colour means the same value in every frame) or *Per frame*. Every view that
shows the current result plays the frame with its own Display settings (field, colour map, contour lines, vectors,
streamlines, mirror), so you can watch Mach number and pressure side by side. Leaving the tab shows the final
result again. *Save GIF / MP4* writes the active view's field as an animated GIF (paper style, your units); MP4 is
offered when the ffmpeg program is installed. *Recording* (used by the next run): on by default, *Automatic* keeps
50 to 100 frames spread over the whole run whatever its length, or choose every N iterations. Run again continues
the run and adds frames to the earlier ones; Start from scratch records a new set; with recording off a run keeps
no frames. The frames are stored in `results/animation.npz` next to the result (a few MB) and are out of date
exactly when the result is. Projects run before this feature have no frames: run again to record them.

1D unsteady results (Sod shock tube) have the same playback bar under the field plot: it plays the stored
snapshots (the field against x at up to 200 moments).

**Export** (button under the views): fields as CSV (cell centres or nodes, in your display units), VTU for ParaView
(cell and node data, velocity vector) or Tecplot ASCII; *Save .vtu* is the quick ParaView export.

## The automatic report

**Results > Report...** or **Tools > Project report** writes `results/report/<project>_report.html` (one
self-contained file, pictures included, nothing fetched from the internet) and a PDF: project and fingerprints,
mesh picture and quality, boundary conditions, gas and its sources, numerics, convergence, key numbers, report
definitions, flux balance, validity checks, Mach and pressure pictures and your saved scenes, wall plots and saved
XY plots, comparison with quasi-1D theory (nozzles), snapshots, and how to reproduce the result. In the GUI the
numbers are in your display units; from the command line in SI (the report says which).

## Units

View > Units chooses the display units (default mm, kPa, mg/s, mN). Inputs, tables, plots, colour bars and GUI
exports follow it; everything stored in the project and computed stays SI, and so do the command line, the
validation report and `summary.yaml`.

## Structured grids and meshes from other programs

**Structured C/O-grids.** In the template *Body in free stream*, Mesh step, *Mesh type* **Structured C/O-grid** makes one block of
quadrilaterals that follows the body: a C-grid (wraps round the nose, runs back along the wake) for airfoils with a sharp trailing
edge, an O-grid for smooth closed bodies (cylinder, sphere). Choose Coarse / Medium / Fine or type the cell counts; the first layer height
you type is the exact height of the cell at the wall. A body that does not fit (blunt trailing edge, corners, a flat base) is refused with
the reason. Tutorial: `docs/tutorials/naca0012_c_grid.md`.

**A mesh from another program.** Template *Start from an existing mesh*: pick a Gmsh `.msh` (version 2 or 4), SU2 `.su2`, CGNS or Fluent ASCII
`.msh` file (2D: triangles and quadrilaterals; 3D: tetrahedra, pyramids, prisms, hexahedra, solved in 3D), the unit of its coordinates,
for a 2D file *Planar* or *Axisymmetric*, and the type of each boundary name: press *Table...* next to *Boundary types* for one row per
name with a drop-down (inlet, outlet, wall, axis, farfield, symmetry), or type `name: type`. Names like "wall" or "farfield" (and, in a
Fluent file, the zone types it gives) are suggestions you only confirm. The numbers under the inputs list the names found and the type each
gets. Every boundary of the mesh must have a name. A binary Fluent file is refused with how to write it as ASCII; polyhedral cells are
refused. Tutorial: `docs/tutorials/start_from_a_fluent_mesh.md`.

**Convert or inspect from the command line:**

    python -m aeroflowsim mesh-info mesh.msh
    python -m aeroflowsim mesh-convert mesh.msh mesh.su2 --unit mm --map "outer: farfield, body: wall"

Export writes Gmsh (2.2 or 4.1), SU2 and CGNS, with the patch names as the boundary names, to run the same mesh in SU2 or OpenFOAM.

## 3D geometry and meshing

The template **Body in free stream (3D Euler)** makes 3D meshes: tetrahedra in the volume and, if you want them,
prism layers on the walls, or structured hexahedral blocks (see *Structured blocks* below). Its Geometry step is the
**3D workspace**. The mesh is solved in 3D (see *3D runs and 3D results*) or exported for another solver.

**Geometry step (3D workspace).** The geometry is a list of steps (History tab), replayed from the top. The
template's own body and far field are the first two steps; they follow the geometry inputs (body, diameter,
length, far-field shape and distances). Tool bar:
- *Bodies*: box, cylinder, sphere, cone, revolve (a profile in the x-r plane, or a nozzle wall file `x_mm,r_mm`,
  turned about the x axis) and extrude (an outline in the x-y plane pulled along z). Points are typed in mm as
  `x y; x y; ...`.
- *Import…*: a STEP or IGES solid (unit from the file, or chosen). The file is copied into the project. The import
  replaces the template body; imported as *fluid* (for example the gas inside a nozzle) it replaces the far field too.
- *Edit*: transform (move, rotate, scale, mirror, optionally a copy), boolean (union, subtract, intersect: select a
  face of the body to keep, then Shift-click a face of the tool), fluid / solid, delete.
- *Enclosure…*: a box, cylinder or sphere round the solid bodies (sizes in reference lengths L, the largest extent of
  the bodies), optionally only y >= 0 with a symmetry plane. The bodies are cut out of it.
- *Name boundary…*: the selected faces become one boundary (mesh patch) with a type; walls can have prism layers.
- *Refinement…*: a box, sphere or cylinder in which the cells are at most a given size.
- *Hide*, *Isolate*, *Show all* and *Section* (a plane across x, y or z, moved with the slider) only change the view,
  so you can reach faces inside others (a body inside its enclosure). They are not in the undo list.
- *Suggestions…*: wall cell size, largest cell size and (with prism layers) the first-layer height for y+ = 1, each
  with its reason; nothing is applied until you press Apply.

Mouse: left drag rotates, middle drag (or Shift + left) pans, the wheel zooms; a click selects the face under the
cursor (Shift or Ctrl adds or removes); in *Box select* mode a box dragged left to right takes the faces fully inside
it, right to left the faces it touches. The buttons above the view give the standard views (iso, +x, +y, +z, -x).
Right-click a face for the likely next steps.

The Boundaries tab lists every boundary of the fluid with its type and number of faces; *Accept suggestions* names
unnamed faces (a flat face across the flow at the smallest x: inlet, at the largest x: outlet, on y = 0: symmetry,
anything else: wall). Names stay on their faces when you change something earlier in the history (a size, a moved
body): every face has a stable id, see the theory manual section 13e.

**Mesh step.** Gmsh meshes the surfaces, the prism layers are grown from the walls, Gmsh fills the rest with
tetrahedra. Inputs (Mesh group, sizes in reference lengths L): cell size on the body, largest cell size, size growth
rate, cells per circle on curved faces; prism layers: on / off, first-layer height, number of layers, layer growth
rate. The view shows the boundary faces in their boundary colours; *Colour by* colours them by a quality field of the
cells behind them; *Cut* x / y / z shows the whole cells a plane passes through (move it with the slider);
*Worst cell* zooms to the worst cell of the field. The histogram under the summary shows the field over all cells.
Click a cell (or, with *Click: boundary faces*, a face) for its values in the Properties panel. Quality measures in 3D:
skewness (equivolume for tetrahedra), smallest dihedral angle, non-orthogonality, neighbour volume ratio, aspect ratio,
first-layer height reached; a cell with zero or negative volume is an error. A mesh that takes long can be stopped
with the Cancel cross in the Mesh chip of the workflow strip.

Export: *Export mesh…* writes the mesh for ParaView (.vtu, with the quality fields) or another solver (Gmsh .msh 2.2,
SU2, CGNS), with the boundary names (2D and 3D meshes). From the command line,
`python -m aeroflowsim run "<project>.afsproj"` meshes a 3D project and prints the mesh checks, and
`python -m aeroflowsim export "<project>.afsproj" --mesh out.su2` writes its mesh (.msh, .su2, .cgns or .vtu).

Tutorials: `docs/tutorials/sphere_in_a_box.md`, `docs/tutorials/nozzle_step_to_mesh.md`,
`docs/tutorials/sketch_and_revolve_3d.md`, `docs/tutorials/start_from_a_fluent_mesh.md`.

### Sketching on a plane (3D Geometry step)

*Bodies > Sketch on a plane…* draws a profile with the mouse, with the same tools as the 2D workspace: line and
tangent arc, arcs, spline, rectangle, circle, construction lines, snapping to ends, middles, centres, crossings,
tangents and right angles, typed points (`25`, `25<30`, `@3,4`, `12,5` in mm), constraints and driving dimensions
(Constrain menu; double-click a dimension to change it, the shape follows).

- **The plane.** With one FLAT face selected, the sketch is drawn on that face (and follows it when the body changes
  later, e.g. a box made taller). With nothing selected you choose the XY, YZ or ZX plane and how far it is moved
  along its normal (mm). The page then shows the plane flat, in its own coordinates; the grey lines are the 3D model
  seen on the plane: you can snap to them, not edit them.
- **Every change is one undo step** (Edit > Undo), as everywhere. *Delete* (Del) removes the selected sketch curves;
  each drawn shape is also one step in the History list on the right (suppress or delete it there).
- **Back to 3D**: *Finish sketch*, or *Finish and revolve…* / *Finish and extrude…* to make a solid at once. A sketch
  makes no body by itself; it is drawn red in the 3D view. Edit it later with *Edit sketch* in the History (click the
  sketch step): the solids made from it follow.
- **Revolve a sketch…**: the closed outline turned about the x, y or z axis, or about a line of the sketch (draw it as
  a construction line; it is chosen by itself). Any angle up to 360°; a partial turn gets flat start / end faces
  (symmetry by default). The outline must stay on one side of the axis.
- **Extrude a sketch…**: pulled along the plane's normal by a distance (negative: the other way; *Half each way*), with
  an optional **draft angle** (the sides lean inwards, the far end is smaller).
- **Result**: a new body, *joined* to a body or *cut* from it (a boss or a pocket). Loops inside loops are holes.
- The faces of the solid are named after the sketch edge they come from (e.g. `op5:s1.e3`), so a boundary name you
  give stays on its face when you change the sketch, as long as that edge exists.

*Edit > Shell…* hollows a body into a wall of a given thickness (inside or outside the old outline); the selected
faces become the openings. *Edit > Pattern…* copies bodies in a row or round an axis (optionally joined into one).
Not available: a draft angle on a face of an existing body, and an offset of a whole body (Gmsh, our CAD kernel,
does not offer them; see the gap register).

**Measure.** Select two items (Shift-click: faces, or edges with the Edges filter) and the Properties panel shows the
distance between their centroids, the smallest distance between them (from the drawing), the distance between two
parallel flat faces (exact) and the angle between flat faces, straight edges, or an edge and a face. One item shows
its own length, area or volume.

### Structured blocks (hexahedral meshes) in the 3D Geometry step

The **Blocking** tab of the 3D Geometry step lays blocks over the geometry; the Mesh step then fills every block with
a structured grid of hexahedra instead of tetrahedra and prism layers. For a round body in a free stream:

1. Open the **Blocking** tab, choose **coarse**, **medium** or **fine** and click **Blocks from a template**. The
   template that fits the geometry is chosen for you: an **O-grid around a round body** (sphere, capsule, blunt nose
   in a free stream), an **O-grid around a pointed cone** (the tip is a block corner, so no cell collapses there), or
   a **butterfly O-grid** in a duct or nozzle (a square core along the axis with a ring of blocks out to the wall, cut
   at the inlet, the start of the convergence, the throat and the exit; the cells grow smoothly with the radius), or a
   **wing C-grid** for a wing in a half domain (root on the symmetry plane, span along +y; imported from STEP, e.g.
   the ONERA M6): six blocks per cross-section round the wing and its wake, and beyond a flat tip four cap blocks that
   fill the wing's outline out to the far side (prisms along the tip's sharp trailing edge and along one inner line;
   every other cell a hexahedron). The cells beyond the tip are straight copies of the tip's, so the wall spacing
   carried out there stays well shaped; the only large neighbour-volume ratio is in one row of cells along the tip's
   trailing edge, where the tip itself is only a fraction of a millimetre thick. The
   reasons are shown under the button (body radius, symmetry planes found, where the shock shell or the throat is).
   For a round body the shell of shock-aligned cells is placed outside the bow shock estimated for the Mach number
   of the Setup step; if you change the Mach number later, the tab offers to remake the blocks. Edges in green
   lie on a surface, grey ones are inside the fluid, purple ones are outer edges that follow no surface.
2. Click a block edge in the view to see its length, cells and spacing; change the **cells** (the parallel edges
   follow), the **spacing** (geometric or tanh with the first cell in mm) or **split** the blocks it runs through.
3. Select blocks in the list to highlight them; **Wrap with an O-grid** puts a ring of blocks round them (it passes
   through symmetry planes by itself), **Delete blocks** removes them.
4. **Suggested spacing** lists what the smart rules would change, each with its reason: a jump in cell size where two
   edges continue one grid line, cells that grow too fast along an edge, and for a viscous run the first cell at the
   wall for y+ = 1. Select one and click **Apply the selected suggestion**; nothing changes until you do.
5. Go to the Mesh step and click Generate. Every action above is one Edit > Undo step and is saved with the project.
   After an edit only the blocks it touched are recomputed, so a re-mesh is quick, and the mesh is exactly the one a
   fresh mesh would give.

If you change the body or the enclosure afterwards, the tab says so and offers **Remake the blocks for the new
geometry** (the level is kept). **Remove blocking** goes back to tetrahedra and prism layers.

**Blocks near the body, tetrahedra further out (mixed mesh).** Blocks pay off where the flow has a direction (the
shock layer, the wall); far away tetrahedra are just as good and cost no blocking effort. Select the outer blocks
(for a round body: the ring outside the shock shell) and click **Delete blocks**. Their inner faces are now tied to
no surface: the checks say they are the interface, and the Mesh step fills the rest of the fluid with tetrahedra,
joined to the blocks node for node through one layer of pyramids. Symmetry planes and a flat wall the blocks end on
(a nozzle's base round its exit) are meshed round the blocks automatically. The tetrahedra start at the size of the
block faces and grow by the template's growth rate. Keep the interface away from the wall: where it would cut through
cells clustered at a wall (thin and long), use blocks there too.

**Split here** on an edge that runs outwards from a sphere keeps the new faces round (they follow a sphere through
the split point); the checks warn about any inner face that is flat where it should be round, with its sag in mm.
**Export mesh...** in the Mesh step offers **CGNS structured multi-block** for a blocked mesh: one structured zone per
block with its boundary conditions and the 1-to-1 connections to its neighbours, for structured solvers.

## 3D runs and 3D results

The template **Body in free stream (3D Euler)** (`external_3d`) solves the steady 3D Euler equations. Its Setup step
has the free stream (gas, Mach, p, T, angle of attack, **sideslip**), the reference values (0 = taken from the walls:
the frontal area and the body length, shown under the inputs), the boundary-condition table (filled from the face
names of the 3D workspace) and the Numerics. The 3D defaults differ from 2D on purpose: implicit LU-SGS with
**Green-Gauss** gradients and Venkatakrishnan K = 1 (measured: the least-squares gradient on tetrahedra makes
second-order runs oscillate near strong shocks; see the theory manual, section 13h).

- **Half and quarter domains.** *Half domain* keeps y >= 0 (symmetry plane y = 0); *Quarter domain* also z >= 0. Forces,
  mass flows and thrust are always reported for the **whole** body or nozzle (the Key numbers show the symmetry factor).
  Use the quarter domain for a body of revolution or a nozzle at zero incidence: 4 x fewer cells.
- **Nozzles.** A fluid body whose faces are named inlet / outlet (STEP import, tutorial `nozzle_step_to_mesh.md`) is
  solved as an internal flow: set p0 and T0 of the inlet and the back pressure in the boundary table. Results: mass flow,
  thrust two ways, Isp, Cf, discharge coefficient.
- **Prism layers** are off by default: an Euler (inviscid) run needs none.
- **Blunt body in supersonic flow (sphere, capsule, blunted cone): switch the prism layers on and make them thick enough to reach past the bow shock.** Near the nose the shock is almost parallel to the wall, so these layers are cells aligned with the shock. With plain tetrahedra the shock stands about 5 % too far from the body (measured on the Mach 3 sphere: 0.226 R instead of 0.215 R) and the gas behind it carries a false entropy rise. Example (the validation case): sphere D = 0.1 m at Mach 3, stand-off about 11 mm; 50 layers of 0.6 mm, growth 1.0 (30 mm in total). Estimate of the stand-off / nose radius: 0.143 exp(3.24 / M^2) (Billig). Theory manual section 13m.
- **Memory.** Before every 3D run the check *Run memory* estimates what the run needs (about 4 GB per million cells)
  and warns if that is more than 70 % of the free memory. Use a coarser mesh or a quarter domain then.
- **Stop, Continue, Cancel.** Stop ends the run cleanly after the current iteration; Run then carries on from it
  (iterations numbered on). 3D runs also **autosave** a restart file every 15 minutes (`results/autosave/`); after
  Cancel, a crash or a power cut, Run carries on from the last autosave. A finished run removes it.
- **Mesh only.** For very large meshes meant for another solver, tick *Mesh only (do not solve)* (Solver group) and
  export the mesh from the Mesh step.
- **Meshes from other programs.** *Start from an existing mesh* (`imported_mesh`) reads 3D Gmsh (.msh v2 / v4), SU2
  CGNS and Fluent ASCII files too; every boundary surface needs a tag; choose its type in *Boundary types* (Table...).
  The Mesh step shows the imported mesh with its quality fields and the *Cut* through the cells, and the checks
  include *Run memory* (how much memory the run will need against what is free) before you press Run.
  Files with several cell zones (Gmsh physical volumes, SU2 NZONE, several CGNS zones, Fluent cell zones) keep them.
- **Internal flows** hide the free-stream inputs (Mach, p, T, angles): a nozzle uses the inlet and outlet conditions
  of the boundary table instead.

### The Results step in 3D

A 3D result opens in **the same Results workspace as a 2D one** (section *Post-processing: the Results step for 2D
flows* above): the same tabs on the left (Display, Surfaces, Reports, XY plot, Snapshots, Fields, Animation), one, two
or four linked views, the plots and key numbers under the view and the result card on top. Everything said there
holds; this section lists only what is different because the flow has a third dimension.

**What you see.** In 2D the whole mesh is coloured. In 3D the cells are inside the volume, so a picture is made of
*surfaces* coloured by the field: the **boundaries** you tick (the walls at first) and every **plane**,
**iso-surface** and **clip** you make in the Surfaces tab. A new result shows the walls, coloured by Mach number,
seen from an isometric direction and zoomed on the body (the far field of an external flow is many body lengths
away: *Fit* shows everything, *Zoom to body* comes back).

**Mouse.** Drag = rotate, Shift + drag or middle button = pan, wheel = zoom. Right-click: *Look along* +x, -x, +y,
-y, +z, -z, *Isometric view*, *Zoom to fit*, *Zoom to body*, *Save picture*. With two or four views, all turn
together (one camera).

**Display tab, the 3D rows**

| Setting | What it does |
|---|---|
| Boundaries shown | tick the boundaries to draw and colour (walls by default; tick a symmetry plane, the inlet, ...) |
| Their opacity | 1 = solid; lower it to see a plane or an iso-surface inside or behind the boundaries |
| Outline of the boundaries | the rims of all boundaries as lines in their type colours, so you see the domain |
| Mesh edges | on a boundary: its faces; on a plane or iso-surface: the outlines of the cells it cuts |
| Range: Automatic | the range of the field over what is drawn (as ParaView); *Whole domain* takes every cell |
| Mirror about the symmetry planes | a half or quarter domain is shown whole (reflected about each flat symmetry plane) |
| Vectors | arrows on the drawn surfaces, evenly thinned, at the cells behind the surfaces |
| Streamlines | see below |

Colour map, bands, contour lines with labels, log scale, number format, colour-bar position, saved scenes (with the
camera), the picture export (1 to 8 x resolution, transparent, paper style) and the histogram work as in 2D. The
revolved view is not offered: the result is 3D already.

**Surfaces tab.** *New...* offers the 3D types; lengths in your length unit:

| Type | You give | Used for |
|---|---|---|
| Plane | a point and a normal (along x, y, z, or three typed numbers) | a cut through the flow; mass flow and averages through it; the cut of an XY plot |
| Iso-surface | a field and a value (SI) | e.g. the sonic surface M = 1, a shock as a pressure level |
| Clip | a point and a normal | cuts the domain open: the boundaries on the normal's side stay, the cut is closed by a lid |
| Line, Rake | two points (x, y, z) | XY plots through the volume (exact per cell), streamline seeds |
| Point | one point | a pinned probe, a streamline seed |
| Boundary | one or more boundaries | always available without making them |

By clicking: *Point by one click*, *Line by two clicks* and *Plane by one click* (choose the normal next to the
button: along x, y, z or facing the view), then click **on a drawn surface**: the point under the cursor on that
surface is taken. Right-click on a surface offers the same (*Pin a probe here*, *Start a line surface here*, *Plane
through this point*, *Seed a streamline here*). Ticked planes, iso-surfaces and clips are drawn; lines and points are
marked in magenta. Surfaces are stored in the project as geometry, not as cells: after a new run they show the new
result, after a new mesh they are made again on the new mesh. A plane typed exactly on mesh nodes (z = 0 of a
symmetric mesh) is complete.

**Streamlines.** Tick *Streamlines* and choose where they start (*Seeds from surface*): a **line** or **rake**
(*Number of seeds* points along it), a **plane**, iso-surface, clip or boundary (that many points spread evenly by
area, e.g. over the inlet), or a **point** - alone, or as a **cloud**: type a *Cloud radius* and the seeds fill a
ball round the point. A right-click > *Seed a streamline here* adds single seeds. Each line is followed upstream and
downstream until it leaves through a boundary. Colour them by any field; *Arrow marks* show the direction.

**Reports tab.** Surface integrals work on planes, iso-surfaces, clips and boundaries (area, averages, mass flow,
fluxes; there is a third momentum, *z momentum*); on a boundary, mass flow and fluxes are the solver's own numbers.
A line in 3D has a length and averages but no mass flow (use a plane). Volume regions are a box (x1, y1, z1, x2, y2,
z2) or a sphere (x, y, z, radius). The flux balance lists mass, the three momenta and energy per boundary (and per
zone and interface when the mesh has zones). Forces give Fx, Fy, Fz, drag, lift, side force and the three moments
for the whole body (the symmetry factor is shown); a Cd report equals the solver's Cd.

**XY plot tab.** Choose fields and surfaces as in 2D. *Cut by the plane*: choose one of your planes and the plot
follows the curve where that plane cuts the chosen surfaces - **Cp round a wing section** is the wall cut by a
plane at one span position, drawn in the order of the section (x axis: x, y, z or the distance s along the cut).
Without a cut plane, a line plots exactly per cell and a surface with an area plots the values at its points as
dots.

**Fields tab.** Formulas may use `w` (velocity z) and `z`: `sqrt(u**2 + v**2 + w**2)`, `z * 1000`.

**Hover and probe.** Rest the mouse on a drawn surface: the value of the shown field at that point appears. A click
on a surface shows every field at that point in the Properties panel.

**Animation tab.** 3D runs record frames as 2D runs do, and the playback works the same (fixed or per-frame range,
speed, loop; the iteration is written in the view). A frame holds the **whole** flow field (20 MB per million
cells), so any surface - also one you make after the run - can be played back; to keep the recording under 400 MB,
a large mesh keeps fewer frames (one million cells: 20 instead of up to 100). The tab says how many. *Save GIF /
MP4* saves the active view as you see it (surfaces, camera, settings), in the paper style. The command line
(`export --animation`) has no 3D view: it saves the field on the plane through the middle of the walls.

**Export.** *Save .vtu* (ParaView: every field, the velocity vector, node values) and *Export...* (CSV with x, y, z
and u, v, w per cell or node, VTU, Tecplot). The automatic report shows slices of Mach number and pressure.

**What happens when you ...**

| You | Then |
|---|---|
| reopen the project | surfaces, scenes, report definitions, XY plots and custom fields are there; the result is shown as before |
| stop a run | the Results step shows the stopped state; Run carries on, and the frames continue |
| run again | the same surfaces and scenes show the new result; the frames are those of the new run |
| change an input | the result is marked OUT OF DATE (amber banner); it is still shown, never as current |
| re-mesh | the old result is not painted on the new mesh (a message says so); after the new run every surface is made again on the new mesh. A scene that names a boundary the new mesh no longer has says so in the Display tab |

### Several fluid zones

Commercial codes split a domain into **cell zones** (an inner nozzle, a plume region, a refinement block) that share
their interface faces. In the Geometry step (2D and 3D):

1. Make the bodies: e.g. the enclosure (fluid) and a box or cylinder for the region (role *fluid*).
2. Select the enclosure, then (Shift) the region, and choose **Edit > Fluid zones…**. The last selected wins where the
   bodies overlap. The form names that zone, gives it its own **cell size** (0 = none) or **excludes** it (not solved:
   removed after meshing, its faces become the wall `<zone>_wall`).
3. Mesh: the zones share one surface mesh at the interface (conformal), so mass, momentum and energy pass exactly.

In Results the field **Cell zone** colours the zones; the flux balance lists each zone and each interface. In the Run
step's *Start of a run* dialog a zone can be a start region (its own p, T, u, v). For a nozzle, **Plume / plenum…**
puts a plume region behind the outlet or an inlet plenum in front of the inlet (as its own zone; the nozzle axis must
be the x axis; quarter or full nozzles).

### The 3D nozzle template

**3D nozzle (3D Euler)** (`nozzle_3d`) revolves the conical contour of the axisymmetric nozzle (the same inputs and
defaults) about the x axis: a quarter (default, two symmetry planes) or the full nozzle, with an optional **plume
region** behind the exit (a second zone; its outer boundary is a pressure outlet at the back pressure). Key numbers as
for the axisymmetric nozzle, for the whole nozzle; with a plume region the exit numbers are taken on the exit plane
(the zone interface). Tutorial: `docs/tutorials/nozzle_3d_plume.md`.

### Edges in the 3D Geometry step

Turn on the **Edges** selection filter in the tool bar to pick edges (click; Shift or Ctrl adds). Then *Edit >*
**Edge size…** (a local cell size along the edges, e.g. a nozzle lip), **Fillet…** (round the edges with a radius) or
**Chamfer…** (a flat cut). **Split by plane…** cuts the selected bodies (or all) by a plane into pieces that share the
cut face (then make them zones with Fluid zones). Lengths in the geometry dialogs follow *View > Units*.

## Viscous flow: choosing a flow model and meshing the wall

The Setup step has a **Flow model** group:

- **Euler** (default; old projects): inviscid, slip walls. Shocks, expansions and thrust of an ideal nozzle.
- **Laminar**: Navier-Stokes with the gas's own viscosity and conductivity. For throat or body Reynolds numbers below
  about 1e5 (the N2 cube-sat nozzle at 5 bar has Re_t = 2.1e4: laminar).
- **Spalart-Allmaras** (SA-noft2) and **k-omega SST** (Menter 2003): turbulent flow above about 1e5. SA is robust for
  attached aerodynamic flows; SST is better with adverse pressure gradients and separation. Both are **fully turbulent,
  low-Re wall treatment only: no wall functions, no transition** (the run log says so).

The smart rule *Flow model* suggests a model from the Reynolds number; it never changes anything by itself.

**Walls.** Under a viscous model every wall you have not set becomes a **No-slip wall**, adiabatic. In the boundary table
choose *Isothermal* and a wall temperature for a cooled or heated wall, or a wall velocity for a sliding wall. A wall you
explicitly set to *Slip wall* stays slip (a validity check warns you).

**Meshing for y+ = 1.** Switch on the inflation layers in the Mesh step; the smart rule *First layer height* gives the
height for y+ = 1 at your Reynolds number. After the run, the check *Wall y+* warns when y+ of the first cell exceeds 2
(turbulent models need about 1). Plot *y+ of the first cell along the wall* to see where.

**Results.** Key numbers: Cd split into pressure and friction drag (bodies), wall friction force and heat (nozzles),
y+ max and mean. Fields (Wall group): wall shear stress, skin friction Cf, wall heat flux, Stanton number, y+; viscosity,
eddy viscosity mu_t and mu_t/mu, the turbulence variables and the wall distance. Plots: Cf, heat flux and y+ along the
wall. Run continues a stopped run, turbulence included.

**Convergence.** Viscous runs at low Mach number or on very thin wall cells need many LU-SGS iterations (acoustic
stiffness; low-Mach preconditioning comes next). Expect tens of thousands of iterations.

## Triangle and tetrahedron meshes: robust numerics

Two Numerics inputs make second-order runs on triangles and tetrahedra robust at strong shocks:

- **Gradients: Green-Gauss (node values).** Each gradient uses every cell that shares a node with the cell (about 20 for
  a tetrahedron instead of its 4 face neighbours). It is smoother on irregular cells and exact for linear fields.
  Shock regions no longer stall. Default for 3D; for 2D, *Suggested numerics* in the Run step proposes it when more
  than half of the cells are triangles.
- **Implicit update limit** (0.2 = 20 %). In one LU-SGS iteration no cell's density, energy or pressure changes by more
  than this fraction; larger steps are scaled down. This keeps the pressure positive in strong expansions (the
  near-vacuum wake behind a blunt body), where runs used to diverge. 0 = off (as before). The converged solution does
  not depend on it. The run info counts how often it acted.

The run log (Messages panel, command line) shows the active numerics at every run start, e.g. "Numerics: Implicit LU-SGS,
gradients Green-Gauss (node values), limiter Venkatakrishnan (K = 1), update limit 0.2."

Old projects keep their numerics and their results stay current. Switching an option on marks the results out of date;
Run then continues from the current solution with the new option.

Note: behind a sphere or cylinder the inviscid wake keeps moving a little, so the residual may stop near 1e-4 while
the forces have settled. Look at the Cd / Cl monitors: when they are flat, the forebody result is converged.

## Solver speed and Preferences

The 2D solver uses compiled kernels (Numba) on several CPU cores. **Tools > Preferences > Solver threads**: the default
is the number of physical cores minus one (at most 16), so the window stays responsive; choose fewer to keep cores
free for other work. The thread count changes only the speed, never the results, and applies from the next run
(Continue included). The Run step and the report say how a run was computed (e.g. "Numba, 15 threads").
The very first run on a computer compiles the kernels (about 20-40 s, once); later runs start at once.
On the command line: `python -m aeroflowsim run <case or project> --threads 8`. If Numba is missing, the solver
still works with plain NumPy (10-30 x slower, same results) and says so.

## Time stepping (Numerics)

Steady 2D runs use **Implicit LU-SGS** by default (since the speed stage (LU-SGS)): large time steps, so several times fewer
iterations than the explicit schemes, and the same converged result (the right-hand side is the same second-order
residual). The CFL number input is the START value: the CFL grows as the residual falls, up to 100, and falls again
if the residual rises; after an unphysical step the solver backs off by itself. **SSP-RK3** (explicit, the reference
of earlier versions) and **Jameson 4-stage** stay available; projects saved with them keep them. Continue carries on
with the CFL reached; Start from scratch starts the ramp again. Time-accurate runs (Sod) always use an explicit scheme.

## Keyboard shortcuts

| Keys | Action |
|---|---|
| Ctrl+N / Ctrl+O / Ctrl+S | New, open, save project |
| Ctrl+Z / Ctrl+Y | Undo / redo an input or geometry change |
| F5 / Shift+F5 | Run (continue) / stop |
| Ctrl+T | Light / dark theme |
| F | Fit the view |
| F1 | This user guide |

## Where files live

| What | Where |
|---|---|
| Your projects | `Documents\AeroFlowSim Projects\<name>.afsproj\` (one folder per project) |
| Inputs and settings of a project | `project.yaml` (inputs, surfaces, report definitions, scenes, ...) |
| Geometry, mesh, result | `geometry\`, `mesh\mesh.npz`, `results\run.npz` (exact result) |
| Snapshots | `results\snapshots\<name>\` |
| Report definitions monitored during a run | `results\report_<name>.csv` |
| Report | `results\report\` |
| Custom gases | `%APPDATA%\AeroFlowSim\gases` (copied into a project that uses them) |
| Log file | `%APPDATA%\AeroFlowSim\aeroflowsim.log` |

Zip a project folder to share it: it contains everything needed to reproduce its result exactly.

## Command line and scripts

```
AeroFlowSim.exe run "My nozzle.afsproj"            (from the source: python -m aeroflowsim run ...)
AeroFlowSim.exe run "My nozzle.afsproj" --fresh    start from scratch
AeroFlowSim.exe report "My nozzle.afsproj"
AeroFlowSim.exe export "My nozzle.afsproj" --format tecplot --fields p,M,p0
AeroFlowSim.exe export "My nozzle.afsproj" --surface wall --fields p,Cp
AeroFlowSim.exe export "My nozzle.afsproj" --definitions
AeroFlowSim.exe export "My nozzle.afsproj" --animation flow.gif --field M     (--fps 10, --per-frame-range)
AeroFlowSim.exe snapshot "My nozzle.afsproj" save baseline
```

From Python:

```python
from aeroflowsim.project import Project
from aeroflowsim import post
sol = post.Solution.from_project(Project.open("My nozzle.afsproj"))
print(post.surface_integral(sol, post.Surface.boundary("outlet"), "mass_flow"))      # (value, "kg/s")
print(post.surface_integral(sol, post.Surface.x_line(0.003), "mass_weighted", "p0"))
print(post.flux_balance(sol)["net"])
```

## The optional assistant (off by default)

The assistant turns a description in plain words into proposed values for the boxes of the **Setup** step. It is an
optional typing aid: AeroFlowSim works fully, and identically, with it off or not installed.

**Turn it on:** Tools > Assistant settings > *Turn the assistant on*. Then open the **Assistant** panel in the Setup step,
type for example `Mach 2.4 nitrogen over a 10 degree wedge, 300 bar chamber pressure, 5 bar back pressure`, and press
*Propose*. A table lists every proposed input with its current value, the new value, the unit and the reason. Tick the
rows you want and press *Apply ticked*: all ticked rows change as **one** step, and Ctrl+Z takes them all back. Nothing
changes before you press Apply.

**What it does:** fills inputs that exist in the template (it reads their names, units and ranges from the template, so a new
input is understood at once); checks every value (type, unit, range) before showing it and says why it refused a
proposal; picks a gas from the gas library when you name one ("nitrogen", "helium", "air", "CO2").

**What it never does:** change anything without your tick; touch files, results, settings or the boundary table; run the
solver; type gas properties (the gas comes from the library); put a pressure into a temperature box; invent a number
(a model's numbers must appear in your text); send anything anywhere unless you chose a local or online provider.

The first provider, **Rules (no AI)**, reads phrases such as `Mach 2.4`, `300 bar chamber pressure`, `5 bar back pressure`,
`10 degree wedge`, `angle of attack 4 degrees`, `throat diameter 2 mm`, `500 cells`, `nitrogen`. A pressure or temperature
with no label ("300 bar", "300 K") goes to the total (chamber) value, and the reason says so. Name a shape in full
(for example `wedge`). A radius is never put into a diameter box (type the diameter), and "NACA 0012" is read as a name,
not as a number. What it cannot place is listed under the table.

**A local model (free, private):** install Ollama (ollama.com), then download a model, for example `ollama pull qwen3:8b`
(about 5 GB) or, for a lighter and faster one, `ollama pull qwen3:4b` (about 2.5 GB). Choose **Local model** in
Tools > Assistant settings and type the model name. Both run on a laptop with 16 GB of memory. Measured times per
request: with a graphics card of 4 GB or more, 15-30 s (8B) or 5-13 s (4B); on the processor alone, up to 2 minutes
(8B) or about 15-75 s (4B). The first answer after starting the computer is slower (the model is loaded). Models
smaller than 4B are not recommended: they miss values. AeroFlowSim sends a small model only the inputs that matter for your text, so it fits in its memory.
Always read the table before applying. A model may only use numbers, gases and options your text names, and may only switch on or off what your text mentions; anything else it
suggests is listed as REJECTED under the table, with the reason.

| Provider | Where your text goes | Needs |
|---|---|---|
| **Rules (no AI)** | Nowhere. It is parsed inside AeroFlowSim. | Nothing |
| **Local model** | To a server on THIS computer (for example Ollama on `localhost`). Other addresses are refused. | A model server you already run; its host, port and model name in the settings |
| **Online (your own key)** | Over the internet to the service address you type. Shown as "Online - text leaves this computer". | Its own opt-in tick in the settings, the secure (https) address and model of a service you use, your key (kept in the operating system's keyring, never in a project or a settings file), `pip install keyring` |

What is sent to a model: your description and the *definitions* of the template's inputs (names, units, ranges, help texts).
Never your project files, geometry, results or current input values. No usage statistics, no automatic upload.

**Command line:** `python -m aeroflowsim assist "300 bar chamber pressure, helium" --case "My Nozzle.afsproj" --dry-run`
prints the review table; `--apply` writes the values into the project (a template is read-only: the command then prints the
equivalent `--set` options for `run`). `--provider local --model NAME` and
`--provider online --allow-online --url ... --model ...` choose the other providers;
`python -m aeroflowsim assist-key set` stores the online key in the keyring.

Physics note: see the theory manual, section 15 ("it assists, it never replaces physics").

## Using AeroFlowSim with AI assistants

An AI assistant can drive AeroFlowSim for you: you say in plain English what you want ("thrust and Isp of an N2
thruster, 5 bar, 1 mm throat, area ratio 25"), and the assistant chooses the template, fills the inputs, meshes,
checks, runs, reads the results and writes the report. It works with **any AI app that supports MCP servers on
your computer** (MCP, Model Context Protocol, is the open standard for connecting AI apps to local tools): for example
Claude (desktop app and Claude Code), Cursor, VS Code with GitHub Copilot and Windsurf. Tested so far: Claude. AI
chats in a web browser cannot start a program on your computer. The workflow, the template guide and the honesty
rules are sent by AeroFlowSim's server to every app, so every assistant follows the same rules.
AeroFlowSim itself works fully without it; nothing of it is loaded until you use it.

(Pictures of the page, light and dark: `python tools/connector_screenshots.py` writes them to
`docs/screenshots/connector/`.)

### Set it up (once)

**Any MCP app (VS Code, Cursor, Windsurf, ...):** in AeroFlowSim open **Tools > Use with AI assistants**, tick
**Allow AI connector**, press **Save**, open your app's tab and press **Copy**, and paste it where the tab says:

| App | Where the text goes |
|---|---|
| VS Code (GitHub Copilot, agent mode) | Command Palette > "MCP: Open User Configuration" (`mcp.json`, key `servers`) |
| Cursor | Settings > MCP, or `~/.cursor/mcp.json` (key `mcpServers`) |
| Windsurf | Settings > Cascade > MCP servers > raw config, `~/.codeium/windsurf/mcp_config.json` (key `mcpServers`) |
| Other MCP apps | the app's MCP server settings (common `mcpServers` entry, stdio) |

If the file already lists other servers, add the `aeroflowsim` entry next to them. Restart or refresh the app, then
ask: "List the AeroFlowSim templates".


**Claude (Desktop app):**

1. In AeroFlowSim open **Tools > Use with AI assistants**, the **Claude** tab, and press **Make the Claude plugin file**. It
   writes `AeroFlowSim-Claude-plugin.zip` into your workspace folder and opens the folder.
2. In Claude: **Settings > Customize > Plugins > + Add > Upload**, choose that file, press **Upload**.
3. Start a new chat and ask: "List the AeroFlowSim templates".

Installing the plugin is your permission for Claude to use AeroFlowSim inside the workspace folder; remove or switch
it off in Claude (Customize > Plugins) to stop it. If you move AeroFlowSim or change the workspace folder, make the
file again and upload it again. (Older Claude Desktop versions with Settings > Extensions: double-click
`AeroFlowSim-<version>-claude-windows.mcpb` from the release page instead.)

For Claude Code, other AI apps, or by hand:


1. **Installed program (the installer from the release page):** nothing to install, the connector is included.
   **From source:** in the AeroFlowSim folder, `.venv\Scripts\python.exe -m pip install -e ".[ai]"` (it adds the
   official MCP Python package, `mcp`).
2. Allow it: **Tools > Use with AI assistants > Allow AI connector**, choose the **workspace folder** (default
   `Documents\AeroFlowSim Projects`; the assistant can use nothing outside it) and press **Save**. Or on the command line:
   `python -m aeroflowsim settings --allow-ai-connector on` (installed program: `AeroFlowSim.exe settings
   --allow-ai-connector on`).
3. Press **Test**: it starts the server the way an AI app does and lists its tools ("The server works: 25 tools").
4. Connect your app (the page shows each text ready to **Copy**, with the right path of this computer: the
   installed `AeroFlowSim.exe` with the argument `mcp`, or the python of a source installation):
   * **Claude Desktop:** Settings > Developer > Edit Config opens `claude_desktop_config.json`; add the
     `"aeroflowsim"` entry inside `"mcpServers"`, save, quit and restart Claude Desktop. AeroFlowSim then appears
     among the connectors.
   * **Claude Code:** type `/plugin marketplace add Dhanwin5/AeroFlowSim`, then
     `/plugin install aeroflowsim@aeroflowsim`; it asks once for the AeroFlowSim program (the full path of
     `AeroFlowSim.exe`, or the python of a source installation). The plugin
     brings the **skill** (how to use AeroFlowSim well and honestly) and the server. The server alone:
     `claude mcp add --transport stdio --scope user aeroflowsim -- <python> -m aeroflowsim mcp`.
   * **Other MCP apps:** the `mcpServers` entry of the third tab (stdio).

For the skill in Claude Desktop or claude.ai, add the folder `integrations/claude/skills/aeroflowsim` as a skill
(see your app's documentation on skills); the server works without it, the skill makes the assistant follow the
workflow and honesty rules below.

### What it can do

List and describe templates, gases and shapes; create projects; set inputs with units (checked like typing them);
choose a library shape or import a file from the workspace folder (wall profile, coordinates, DXF, STEP, IGES, mesh
files); mesh; check; run in the background with progress, Stop and Continue; read results with the software's own
verdict; pictures (residuals, contours, wall pressure); compare runs; export (CSV, VTU, Tecplot, mesh files); the HTML
report; the validation report; search this guide, the theory manual and the gap register.

### What it never does

* Never works outside the workspace folder (no `..`, no other drives, no network paths, no links out of it).
* Never deletes or overwrites anything: new projects need new names; exports, pictures and reports get new file names;
  a run replaces only its own project's results, exactly as Run in this window does.
* Never types a value past the checks: unit, range and "only used when" of every input are checked; gas properties
  can only come from the gas library.
* Never runs code, shell commands or anything but AeroFlowSim's own functions; never changes solver settings that are
  not template inputs.
* Never starts a long run without asking: a run estimated above the limit (default 10 minutes, or 70 % of the free
  memory) comes back as "needs confirmation" and the assistant must ask you. One run at a time; a run stops by itself
  after 12 hours.
* Never hides a bad result: the verdict (converged / stopped / max iterations / DIVERGED / out of date) is the
  software's; a diverged run gives no numbers.
* Every call is written to `ai_log.jsonl` in the project folder; reports and `summary.yaml` of such a project say
  "Set up through the AI connector; inputs listed below."

### Privacy

| What | Where it goes |
|---|---|
| The connection between the AI app and AeroFlowSim | Local: the app starts `python -m aeroflowsim mcp` on this computer and talks to it through its standard input and output. No network port, no internet, no statistics. |
| What the assistant reads (template descriptions, input values, result numbers, check messages, pictures, doc snippets) | Into your conversation with the AI provider (for Claude: Anthropic), like anything you type. Do not use it for designs you may not share with that provider; use the desktop app, or a local model with an MCP-capable local app. |
| Project files, meshes and results | Stay on this computer; only the summaries above are read. |
| Your AI plan | The assistant uses your own AI account and plan; AeroFlowSim keeps its answers short (result lines, small tables) to spare it. |

### Troubleshooting

* **"The AeroFlowSim AI connector is off"**: allow it (step 2).
* **"needs the optional package mcp"**: step 1, with the same python the app starts.
* **The server does not appear in Claude Desktop**: check the JSON (commas, double backslashes in Windows paths),
  restart Claude Desktop fully, and read `%APPDATA%\Claude\logs\mcp-server-aeroflowsim.log` (AeroFlowSim writes its
  messages there). If the log shows the connector as off although you allowed it, add
  `"env": {"APPDATA": "C:\Users\<you>\AppData\Roaming"}` to the entry (the app may not pass APPDATA on).
* **A run is refused ("Another run is going on")**: one run at a time; wait, or ask the assistant to stop it.
* **The assistant says a boundary has no name** (custom geometry): name it in the Geometry step of this window; the
  assistant accepts only the names the software can suggest.

## Troubleshooting

- **The run does not converge / the residual stalls.** Look at the *Residual of the last iteration* field in the
  Results view: it shows where. On triangle meshes, at attached shocks and behind blunt bodies the residual can stall
  near 1e-3-1e-4 while the forces have settled: watch the force monitors; when they are flat the result is usable.
  Try Green-Gauss gradients and the implicit update limit (section *Triangle and tetrahedron meshes*). The
  "What to try" button lists fixes.
- **"Results of an older mesh"** - the mesh changed after the run: press Run (it starts from the interpolated old
  solution).
- **The 3D view is empty** - only axisymmetric results can be revolved.
- **SmartScreen warning** - see [Install](#install).
- **Reporting a problem** - Help > Copy diagnostic info copies the version, system, package versions and the last log
  lines (no personal data) for a bug report.
