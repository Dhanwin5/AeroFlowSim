# Roadmap: the development stages of AeroFlowSim

AeroFlowSim is built in stages, each named by its topic. Every stage has one file here: the plan (context, decisions
already made, the work in parts, the checks, a "Done when" list) followed by its progress log. A plan is written to be
finished in one Claude Code session without follow-up prompts: paste everything below the first line into a new
session.

The session that finishes a stage writes the plan of the next one (CLAUDE.md rule 19), with everything it found that
belongs to it (anomalies, measured numbers, open points from the gap register), so findings never have to be carried
between sessions by hand.

| Stage | File | What it does | Status |
|---|---|---|---|
| Shapes, grids and mesh import | `shapes_grids_mesh_import.md` | Remaining shapes, structured C/O-grids, mesh import / export | done |
| Post-processing and alpha release | `post_processing_and_alpha.md` | Post-processing at Fluent level, MMS verification, wider validation, report, installer, 2D alpha release (v0.2.0a1) | done |
| AI assistant | `ai_assistant.md` | Optional AI assistant: providers (Rules, Local model, Online), schema context, Setup panel, `assist` command | done |
| Speed | `speed.md` | Numba kernels, multi-core, implicit LU-SGS; residual stalls; wall-clock targets (v0.2.0a2) | done |
| 3D geometry and meshing | `3d_geometry_and_meshing.md` | 3D geometry workspace (STEP), tetrahedra, prism inflation | done |
| 3D Euler solver | `3d_euler_solver.md` | The Euler solver on 3D meshes, 3D templates, 3D results, 3D mesh import (multiple zones moved on) | done |
| Robust second order | `robust_second_order.md` | Second order on triangles and tetrahedra at strong shocks: node-value gradients, per-cell update limit | done |
| Viscous flow (laminar + RANS) | `laminar_viscous.md` | Laminar Navier-Stokes and RANS (Spalart-Allmaras, k-omega SST), 2D, axisymmetric and 3D: walls, skin friction, heat flux, cube-sat nozzle losses | done (see its ledger for what moved on) |
| AI connector | `ai_connector.md` | MCP server + skill: Claude or any MCP app sets up, runs and reports AeroFlowSim projects safely | done |
| Full 3D release | `full_3d_release.md` | Shock position on tetrahedra, multiple zones, 3D Results panels, 3D nozzle template, ONERA M6, release v0.3.0 | released as 0.3.0 but NOT at the 2D standard: see `docs/audit_3d_vs_2d.md` (4 failing 3D validation cases, 3D Results far below 2D) |
| 3D accuracy on tetrahedra | `3d_accuracy_on_tetrahedra.md` | Diagnose and fix shock position and throat mass flow on tetrahedra (first of five stages to 3D at the 2D standard) | done except the sphere: cone, ramp, 3D nozzle pass; the sphere moved to the next stage |
| 3D shock stability on tetrahedra | `3d_shock_stability.md` | The Mach 3 sphere: cause found (shock-layer resolution on tetrahedra + a biased stand-off ruler; no flux defect), shock-aligned prism layers, exact stagnation-point rows, tolerances from a recipe | see its ledger (entries 2-5) |
| 3D Results workspace | `3d_results_workspace.md` | The 3D Results step becomes the 2D Results workspace (every row of audit section 2) | done (15 Nov 2026; see its ledger) |
| 3D geometry sketching and 3D mesh import | `3d_geometry_sketching_and_mesh_import.md` | Mouse sketch on a plane with the 2D tools and constraints feeding revolve / extrude; shell, pattern, draft; Fluent 3D import; a 3D "start from an existing mesh" template (audit sections 3 and 4) | done (29 Nov 2026; see its ledger) |
| 3D turbulence validation and release | `3d_turbulence_validation_and_release.md` | 3D SA / SST validation, corrected docs, 3D walk-through tests, the release (fifth of five stages to 3D at the 2D standard) | **next** |
| Structured blocking | `structured_blocking.md` | Multi-block hexahedral meshes at ICEM CFD Hexa level (blocks, association, O-grids, edge laws, quality) with a beginner-friendly workflow; the sphere on a blocked O-grid | asked for by the user 13 Nov 2026; place in the order = user's decision (suggested: after the 3D Results workspace) |
| Wing tip blocking | `wing_tip_blocking.md` | Finish the wing C-grid template: blocks beyond a flat tip with a sharp trailing edge (C-O or capped topology chosen by measurement), ONERA M6 three-level study | next in structured blocking (mixed meshes done 20 Nov 2026) |
| AI chat, Part 1 | `ai_chat.md` | ChatGPT-like chat inside AeroFlowSim: type a request, approve a run plan, get numbers, pictures and a "Can you trust it?" panel without the workbench; sidebar of chats; guided mode without AI; local AI setup for 16 GB laptops | done (4 Dec 2026; see its ledger) |
| AI chat, Part 2 | `ai_chat_part2.md` | 3D templates, own geometry and imported meshes in the chat, parametric sweeps, explaining results, the online provider in the chat, the installer's local-AI tick box; first: testers' feedback and the diverging external_2d default | done (5 Dec 2026; see its ledger) |
| AI chat, Part 3 | `ai_chat_part3.md` | Testers' second round, 3D STEP solids and grids of runs in the chat, the brains measured on the new intents | **next** (after testers' second round) |
| Low-Mach preconditioning | `low_mach_preconditioning.md` | Weiss-Smith preconditioning: accurate, fast steady flows at any Mach number | after 3D reaches the 2D standard |

Earlier stages (desktop GUI, geometry workspace, gas library and units, 2D Euler solver) were planned before this
folder existed; their results are in the gap register and the CHANGELOG. Where the later stages fit: `next_steps.md`
(priority: the path to 3D, speed -> 3D geometry and meshing -> 3D Euler solver). After that: low-Mach
preconditioning, adaptive mesh refinement, parametric studies and batch runs, unsteady flow.

## Which model

Opus for stages that add numerical methods or need many design decisions; Sonnet for well-defined building and
wiring (GUI, file formats, workflows, integrations, docs). Each stage file names its model near the top.

| Stage | Model | Why |
|---|---|---|
| Post-processing and alpha release | Opus | one very large session with many decisions, plus verification numerics (MMS, Taylor-Maccoll, GCI) |
| Speed | Opus | implicit time stepping and its stability: where subtle bugs hide |
| Shapes, grids and mesh import | Sonnet | shapes, transfinite grids and mesh-file formats: well defined, follows existing patterns |
| 3D geometry and meshing | Opus | many design decisions: 3D CAD handling, picking, mesh quality in 3D |
| 3D Euler solver | Opus | new numerics in 3D (BCs, LU-SGS on mixed cells, verification) and the 3D Results step |
| Robust second order | Opus | diagnosis of a numerical instability, one hypothesis at a time |
| Viscous flow (laminar + RANS) | Opus | viscous fluxes, turbulence models, wall BCs, MMS for Navier-Stokes |
| Full 3D release | Opus | simplex shock accuracy, zone topology, 3D turbulent validation |
| 3D accuracy on tetrahedra | Opus | simplex-mesh numerics, controlled diagnosis |
| 3D shock stability on tetrahedra | Opus | new shock-capturing numerics, full re-validation |
| 3D Results workspace | Sonnet | GUI building on the existing 2D workspace |
| 3D geometry sketching and 3D mesh import | Opus | a sketch plane in 3D, new solid operations with stable ids, a new file reader |
| Low-Mach preconditioning | Opus | changes the equations' eigenstructure |
| AI assistant | Sonnet | integration and GUI around a clear rule (the assistant only fills inputs) |
| AI connector | Sonnet | protocol plumbing and safety rules around the existing engine |
| AI chat, Part 1 | Opus | many design decisions (intent form, review, trust panel, chat inside the main window) |
| AI chat, Part 2 | Opus | sweeps and 3D cost decisions, file attachments, a diverging default to diagnose |
| AI chat | Opus | many design decisions (intent design for small models, trust panel, shared project between chat and workbench) |
| Adaptive mesh refinement | Opus | mesh data structures, conservation, solution transfer |
| Parametric studies | Sonnet | workflow on top of the existing engine |
| Unsteady flow | Opus | dual time stepping numerics and their verification |

Small follow-ups in any session (a fix, docs, commit and push, questions) are fine on Sonnet. Do not switch model
in the middle of an Opus stage's main work: the handover costs more than it saves.
