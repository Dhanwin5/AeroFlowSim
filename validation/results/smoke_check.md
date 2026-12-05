# Smoke check of the first-hour requests (2026-12-05)

external_2d with its defaults (Euler, default triangle mesh, triangle update limit, self-repair off); made by tools/smoke_check.py. Not a validation: no reference values.

| Body | Mach | Result | Iterations | Cells | Time [s] | Cd |
|---|---:|---|---:|---:|---:|---:|
| Nose cone (Von Karman, flat base) | 2 | converged | 2,479 | 9033 | 11 | 0.3666 |
| Nose cone (Von Karman, flat base) | 3 | converged | 2,556 | 9033 | 12 | 0.2148 |
| Wedge 10 deg | 2 | converged | 2,422 | 18223 | 21 | 0.2059 |
| Wedge 10 deg | 3 | converged | 1,962 | 18223 | 18 | 0.1138 |
| Cone 15 deg | 2 | converged | 4,565 | 9863 | 18 | 0.5155 |
| Cone 15 deg | 3 | converged | 3,678 | 9863 | 15 | 0.3272 |
| NACA 0012 | 2 | converged | 2,203 | 16101 | 17 | 0.0929 |
| NACA 0012 | 3 | converged | 2,334 | 16101 | 17 | 0.0851 |
| Cylinder | 2 | converged | 7,797 | 21456 | 63 | 1.4317 |
| Cylinder | 3 | converged | 11,648 | 21456 | 92 | 1.3435 |

**10 of 10 converged.**
