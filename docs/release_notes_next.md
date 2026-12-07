# AeroFlowSim 0.5.0 - The AI chat

A GUI-first, open-source CFD solver for nozzle and propulsion aerodynamics, with built-in validity checks and
published validation.

## What is new: ask in plain words, get a trusted answer

Start a chat (start page, or the tool bar's *Chat*) and type what you want, the way you would say it:

- "a nose cone 1 m long, 1 m across, at Mach 1 and Mach 3"
- "how much push does a small gas thruster give"
- "air flow around my car"
- "twice the speed of sound on a pointed nose"

AeroFlowSim then:

1. **Reads it into a plan card**: every value with its source ("from your text" or "default"), the flow model, what
   will run and the usual time ("Run (about 30 s)"). Nothing runs before you press Run. What runs is exactly the card.
2. **Asks only what is missing**, with plain buttons ("How fast does it fly?").
3. **Runs it** (Stop and Cancel at any time). A series ("Mach 1 and Mach 3", "5 to 30 bar in 6 steps") runs one
   after another and answers with one table and a picture of each run.
4. **Answers with the numbers, pictures and "Can you trust it?"**: a plain verdict first ("Ready to use: the drag
   coefficient Cd is reliable on this mesh"), a tick next to every number, the automatic mesh check ("Cd 0.1472; on a
   coarser mesh 0.1482 (0.7 %)"), and every warning with one button that fixes it. Amber or red only when a
   problem touches a number you asked for. Convergence is judged as engineers judge it, by your number: *"Cd settled
   (0.02 % over the last 600 iterations); the residual stopped at 1e-5, which is usual for this flow"* is green, a
   steady oscillation shows its band (*"Cd = 0.921 ± 0.004"*), and amber means the number is still moving.
   *Continue the run* after Stop carries on from where it stopped.
5. **Lets you look closer without the workbench**: contours, streamlines, Cp along the wall, zoom on the nose,
   exports (PNG, CSV, VTU, Tecplot), a report, and a full Results panel next to the chat. *Open in workbench* is
   always there, never needed.

**Works without any AI** (guided mode, buttons and plain-word rules). An optional local AI on your own computer reads
longer sentences: *Tools > Set up local AI* checks your memory and graphics card, suggests **Standard: Qwen3 4B**
(any 16 GB laptop) or **Large: Qwen3 8B**, and installs the free local AI server (**Ollama**) and the model with
your clicks. Every number in an answer comes from AeroFlowSim, never from the AI. An online AI with your own key is
possible as an explicit opt-in.

**Shapes from words.** "Draw a car", "air flow around my car", "a model rocket", "a bird wing", "an airship":
three exact shapes of the family side by side at their usual size, to pick with one click and adjust with *Longer ·
Shorter · Taller · Lower* or plain words ("a bit longer", "more like a van"). New shapes: car side profiles (DrivAer
notchback, fastback, estateback; SUV; van; typical size and ride height, on the road by default), the Ahmed body,
an airship hull, a rocket body (nose, body, boat-tail) and a nozzle with a plenum. Free drawing of any other shape
by the AI is **experimental**: small local models draw rough shapes.

**More**: 3D templates in the chat, attach your own CAD or mesh file, sweeps, explanations ("why did it diverge?"),
self-repair (a diverged run is retried once with the safe setting, shown with *Undo*), a sidebar of chats (each chat
is a project).

## Solver and defaults

- **Triangle meshes in 2D**: node-value gradients and an update limit of 0.2 by default (shown on the plan card,
  editable). The nose cone with a flat base at Mach 2 and 3, the 15 deg cone at Mach 3 and the cylinder at Mach 2
  and 3 now converge on the default mesh; before, they diverged or stalled. Structured and quad meshes are unchanged.
- **Finer default mesh for bodies** (external_2d: surface 0.0025 L, far field 1 L), chosen by a refinement study
  (`validation/results/mesh_study_external_2d.md`): Cd within 0.7 % of the extrapolated value on every first-hour
  body (before up to 2.1 %). Runs take 10-90 s instead of 4-30 s.
- **The "Temperature range" check is measured**: it reports the share of the flow volume outside the gas data's range
  and warns from 5 %. Before, every supersonic run in air above about Mach 2.4 warned because a few cells near the
  nose passed 474 K. It also names cells hotter than the total temperature (a numerical overshoot, found in
  near-vacuum base wakes).

## Validation

`validation/report.md`: **37 of 37 cases pass. Overall: PASS**, with 7 explained shortfalls (the same as in 0.4.0).
23 cases were re-run on this release's code on 6 December 2026 (every 2D supersonic case, the 3D cone, ramp, sphere
and nozzles, the three MMS order-of-accuracy studies); the others come from runs on the same solver code on 5-6
December (every case the new defaults touch was re-run then).

### Validated numbers that moved since 0.4.1 (all still PASS)

| Case | 0.4.1 | 0.5.0 | Error (tolerance) |
|---|---|---|---|
| 15 deg cone, Mach 2, shock angle | 34.2056 deg | 34.2674 deg | PASS |
| 15 deg cone, Mach 2, cone Cp | 0.201871 | 0.202045 | PASS |
| NACA 0012, Mach 0.8, Cl (GCI-extrapolated) | 0.343582 | 0.34163 | 2.955 % (3 %) |
| NACA 0012, Mach 0.8, Cd (GCI-extrapolated) | 0.022198 | 0.0219201 | PASS |
| NACA 0012, Mach 0.5, Cl | 0.183042 | 0.176561 | PASS |
| Prandtl-Meyer, Mach after the corner | 2.36616 | 2.36867 | PASS |
| 10 deg wedge, Mach 2, shock angle | 39.3509 deg | 39.3448 deg | PASS |
| Diamond airfoil, Cd and Cl | | less than 0.3 % change | PASS |
| Cylinder on triangles, Mach 3, stand-off (explained shortfall) | 0.702779 R | 0.704383 R | 8.61 % (5 %) |

Cause: the triangle-mesh defaults (node-value gradients) and, for the last row, the finer default mesh. No reference
or tolerance changed.

## Known limitations

- **NACA 0012 at Mach 0.8 on triangles**: lift plateaus 2.8-3.3 % below the reference on five meshes, so the case
  passes only on its registered meshes (transonic shock capturing on triangles; P1 in the gap register).
- Cd on triangle meshes scatters by about +-0.5 % between mesh sizes; the chat's 1 % "reliable" threshold sits just
  above it.
- Cells hotter than the total temperature in near-vacuum base wakes (a numerical overshoot behind flat bases; not
  on the body's faces).
- A run that stalls (maximum iterations) is not repaired automatically; the chat says so with a fix button.
- Shapes from words: fins and whole wings need 3D; in 2D a rocket is its body and a wing is a section.
- No 3D turbulence; no low-Mach preconditioning (slow convergence below about Mach 0.3); no high-temperature gas
  effects (dissociation).
- Full list: `docs/gap_register.md`.

## Upgrade notes

- As at every release, the version is part of every fingerprint: meshes and results of earlier projects show
  "needs update". Press Run to bring them up to date. Saved results stay readable.
- Projects of the body, custom-geometry and imported-mesh templates saved before may show that the template has
  changed. They keep the inputs they stored (e.g. their mesh sizes); check *Setup > Numerics > Triangle-mesh
  settings* before running them again. New projects get the new defaults.

## Reporting problems

Open an issue with the bug-report template and paste Help > Copy diagnostic info (no personal data). In the chat,
*Useful / Not useful* and *Chat > Copy feedback* collect feedback on this computer only.
