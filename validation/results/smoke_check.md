# Smoke check of the first-hour requests (2026-12-05)

external_2d with its defaults (Euler, default triangle mesh, triangle update limit, self-repair off); made by tools/smoke_check.py. Not a validation: no reference values.

| Body | Mach | Result | Iterations | Cells | Time [s] | Cd |
|---|---:|---|---:|---:|---:|---:|
| Nose cone (Von Karman, flat base) | 2 | converged | 1,723 | 5056 | 5 | 0.3678 |
| Nose cone (Von Karman, flat base) | 3 | converged | 1,342 | 5056 | 4 | 0.2138 |
| Wedge 10 deg | 2 | converged | 1,478 | 10227 | 9 | 0.2051 |
| Wedge 10 deg | 3 | converged | 1,573 | 10227 | 9 | 0.1143 |
| Cone 15 deg | 2 | converged | 3,832 | 5462 | 9 | 0.5060 |
| Cone 15 deg | 3 | converged | 1,453 | 5462 | 5 | 0.3254 |
| NACA 0012 | 2 | converged | 1,808 | 8931 | 8 | 0.0927 |
| NACA 0012 | 3 | converged | 2,456 | 8931 | 9 | 0.0850 |
| Cylinder | 2 | converged | 7,347 | 11435 | 30 | 1.4449 |
| Cylinder | 3 | converged | 5,912 | 11435 | 27 | 1.3452 |

**10 of 10 converged.**
