# Smoke check of the first-hour requests (2026-12-05)

external_2d with its defaults (Euler, default triangle mesh, triangle update limit, self-repair off); made by tools/smoke_check.py. Not a validation: no reference values.

| Body | Mach | Result | Iterations | Cells | Time [s] | Cd |
|---|---:|---|---:|---:|---:|---:|
| Nose cone (Von Karman, flat base) | 2 | converged | 1,779 | 5056 | 5 | 0.3587 |
| Nose cone (Von Karman, flat base) | 3 | converged | 2,151 | 5056 | 5 | 0.2137 |
| Wedge 10 deg | 2 | converged | 1,710 | 10227 | 8 | 0.2030 |
| Wedge 10 deg | 3 | converged | 1,135 | 10227 | 7 | 0.1143 |
| Cone 15 deg | 2 | converged | 2,162 | 5462 | 6 | 0.4928 |
| Cone 15 deg | 3 | max_iterations | 20,000 | 5462 | 39 | 0.3234 |
| NACA 0012 | 2 | converged | 4,597 | 8931 | 17 | 0.1085 |
| NACA 0012 | 3 | converged | 3,505 | 8931 | 13 | 0.0850 |
| Cylinder | 2 | max_iterations | 20,000 | 11435 | 82 | 1.4314 |
| Cylinder | 3 | diverged | 13,700 | 11435 | 57 | - |

**7 of 10 converged.**
