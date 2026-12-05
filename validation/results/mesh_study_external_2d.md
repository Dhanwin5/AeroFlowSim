# Mesh refinement study of the external_2d defaults

Made by tools/mesh_study.py: surface and far-field cell sizes x factor (1 = the template default), everything else the default (Euler, triangle-mesh settings). GCI of the three finest meshes (gci.three_mesh, h = (1/cells)^(1/2)); 'from extrapolated' = (Cd - Cd_ext) / Cd_ext.

## Nose cone (Von Karman, flat base), Mach 2 - Cd extrapolated 0.36914, observed order 3.5, GCI fine 0.86 % (oscillating)

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 3,422 | converged | 1,198 | 3 | 0.36038 | -2.37 % |
| 1.41 | 4,143 | converged | 2,008 | 3 | 0.36924 | +0.03 % |
| 1 | 5,056 | converged | 1,723 | 3 | 0.36779 | -0.37 % |
| 0.707 | 6,578 | converged | 1,601 | 4 | 0.36478 | -1.18 % |
| 0.5 | 9,033 | converged | 2,479 | 8 | 0.36662 | -0.68 % |

## Nose cone (Von Karman, flat base), Mach 3 - Cd extrapolated 0.2148, observed order 19, GCI fine 0.0022 %

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 3,422 | converged | 1,370 | 2 | 0.21289 | -0.89 % |
| 1.41 | 4,143 | converged | 1,317 | 3 | 0.21154 | -1.52 % |
| 1 | 5,056 | converged | 1,342 | 3 | 0.21377 | -0.48 % |
| 0.707 | 6,578 | converged | 2,428 | 6 | 0.21472 | -0.04 % |
| 0.5 | 9,033 | converged | 2,556 | 10 | 0.21480 | -0.00 % |

## Wedge 10 deg, Mach 2 - Cd extrapolated 0.20566, observed order 7, GCI fine 0.15 % (oscillating)

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 6,796 | converged | 1,382 | 5 | 0.20535 | -0.15 % |
| 1.41 | 8,264 | converged | 1,387 | 6 | 0.20800 | +1.14 % |
| 1 | 10,227 | converged | 1,478 | 7 | 0.20511 | -0.27 % |
| 0.707 | 13,414 | converged | 1,699 | 9 | 0.20638 | +0.35 % |
| 0.5 | 18,223 | converged | 2,422 | 16 | 0.20590 | +0.12 % |

## Wedge 10 deg, Mach 3 - Cd extrapolated 0.11376, observed order 28, GCI fine 0.0069 % (oscillating)

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 6,796 | converged | 1,224 | 4 | 0.11394 | +0.15 % |
| 1.41 | 8,264 | converged | 1,475 | 6 | 0.11435 | +0.52 % |
| 1 | 10,227 | converged | 1,573 | 7 | 0.11425 | +0.43 % |
| 0.707 | 13,414 | converged | 1,595 | 9 | 0.11426 | +0.43 % |
| 0.5 | 18,223 | converged | 1,962 | 14 | 0.11377 | +0.01 % |

## Cone 15 deg, Mach 2 - Cd extrapolated 0.51667, observed order 7.6, GCI fine 0.27 %

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 3,591 | converged | 2,537 | 4 | 0.50576 | -2.11 % |
| 1.41 | 4,366 | converged | 1,236 | 3 | 0.50495 | -2.27 % |
| 1 | 5,462 | converged | 3,832 | 8 | 0.50604 | -2.06 % |
| 0.707 | 7,150 | converged | 2,729 | 7 | 0.51285 | -0.74 % |
| 0.5 | 9,863 | converged | 4,565 | 15 | 0.51555 | -0.22 % |

## Cone 15 deg, Mach 3 - Cd extrapolated 0.32588, observed order 5.1, GCI fine 0.52 % (oscillating)

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 3,591 | converged | 3,129 | 5 | 0.32490 | -0.30 % |
| 1.41 | 4,366 | converged | 1,575 | 3 | 0.32707 | +0.36 % |
| 1 | 5,462 | converged | 1,453 | 4 | 0.32537 | -0.16 % |
| 0.707 | 7,150 | converged | 2,176 | 6 | 0.32899 | +0.96 % |
| 0.5 | 9,863 | converged | 3,678 | 13 | 0.32725 | +0.42 % |

## NACA 0012, Mach 2 - Cd extrapolated 0.092866, observed order 9.4, GCI fine 0.023 % (oscillating)

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 5,985 | converged | 1,294 | 4 | 0.09300 | +0.15 % |
| 1.41 | 7,232 | converged | 2,616 | 8 | 0.09317 | +0.32 % |
| 1 | 8,931 | converged | 1,808 | 7 | 0.09272 | -0.15 % |
| 0.707 | 11,643 | converged | 1,957 | 10 | 0.09294 | +0.08 % |
| 0.5 | 16,101 | converged | 2,203 | 14 | 0.09288 | +0.02 % |

## NACA 0012, Mach 3 - Cd extrapolated 0.085236, observed order 6.2, GCI fine 0.18 % (oscillating)

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 5,985 | converged | 1,256 | 4 | 0.08538 | +0.17 % |
| 1.41 | 7,232 | converged | 1,315 | 4 | 0.08506 | -0.21 % |
| 1 | 8,931 | converged | 2,456 | 8 | 0.08496 | -0.32 % |
| 0.707 | 11,643 | converged | 2,938 | 13 | 0.08490 | -0.40 % |
| 0.5 | 16,101 | converged | 2,334 | 14 | 0.08511 | -0.15 % |

## Cylinder, Mach 2 - Cd extrapolated 1.4263, observed order 6.3, GCI fine 0.48 %

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 7,047 | converged | 2,822 | 8 | 1.44015 | +0.97 % |
| 1.41 | 8,927 | converged | 18,621 | 53 | 1.45403 | +1.95 % |
| 1 | 11,435 | converged | 7,347 | 27 | 1.44486 | +1.30 % |
| 0.707 | 15,317 | converged | 5,072 | 26 | 1.44202 | +1.11 % |
| 0.5 | 21,456 | converged | 7,797 | 54 | 1.43170 | +0.38 % |

## Cylinder, Mach 3 - Cd extrapolated 1.3464, observed order 3.5, GCI fine 0.27 % (oscillating)

| Size factor | Cells | Result | Iterations | Time [s] | Cd | From extrapolated |
|---:|---:|---|---:|---:|---:|---:|
| 2 | 7,047 | converged | 3,813 | 12 | 1.33861 | -0.58 % |
| 1.41 | 8,927 | converged | 3,881 | 15 | 1.33882 | -0.56 % |
| 1 | 11,435 | converged | 5,912 | 23 | 1.34516 | -0.09 % |
| 0.707 | 15,317 | converged | 3,645 | 20 | 1.34120 | -0.39 % |
| 0.5 | 21,456 | converged | 11,648 | 81 | 1.34351 | -0.21 % |
