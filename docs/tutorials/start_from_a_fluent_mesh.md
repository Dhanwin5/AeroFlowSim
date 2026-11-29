# Tutorial: start a 3D run from a Fluent mesh

What you learn: importing a 3D mesh made in another program (here a Fluent ASCII `.msh`; Gmsh, SU2 and CGNS work the
same way), choosing the boundary types in the table, checking the mesh, and running the 3D Euler solver on it.

1. **File > New project** from *Start from an existing mesh (2D or 3D Euler)*. Geometry step: *Mesh file > Browse...*,
   pick your `.msh` (the file is copied into the project). *Length unit of the file*: the unit your mesher used; the
   numbers under the inputs show the size of the mesh in that unit and "Mesh type: 3D (from the file)".
   A **binary** Fluent file is refused with how to write it as ASCII (in Fluent: `file/binary-files? no`, or untick
   *Write Binary Files*, then write the mesh again). Polyhedral cells are refused (convert them in the mesher).
2. **Boundary types > Table...**: one row per boundary zone of the file. A zone whose Fluent type says what it is
   (wall, pressure inlet, pressure outlet, symmetry, pressure far field, velocity inlet ...) starts with that type
   ("From the name: ..."); choose the others. OK writes the choice into the input (one Undo step).
3. **Mesh step**: the mesh is read and checked. Look at *Cut* x / y / z to see the cells inside, *Colour by* a quality
   field, and the checks: a cell with zero or negative volume stops the run; *Run memory* tells how much memory the run
   needs against what is free now.
4. **Setup step**: free stream (Mach, pressure, temperature, flow angle and sideslip) and the boundary-condition
   table, as in every template. **Run**, then the Results workspace (planes, iso-surfaces, streamlines, forces).

The Fluent reader rebuilds every cell from its faces, so it does not depend on which side Fluent calls c0 or c1. It
was tested against Fluent files written by AeroFlowSim's own test writer (every cell type, both side conventions,
mixed face sections, cell zones) and a 2D mesh that Fluent accepted; a 3D file written by Fluent itself has not been
tried yet.
