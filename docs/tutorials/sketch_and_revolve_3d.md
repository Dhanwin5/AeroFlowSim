# Tutorial: sketch a nozzle profile on a plane and revolve it (3D)

What you learn: sketching on a plane in the 3D workspace with the mouse, a driving dimension, revolving the sketch
into a solid, changing the sketch afterwards (the solid follows), and naming its faces.

1. **New project** from the template *Body in free stream (3D Euler)* (File > New project). Geometry step. (The
   template's sphere and far field stay in the History; suppress them there if you want only your own body.)
2. **Bodies > Sketch on a plane…**, choose *XY plane*, offset 0. The page turns flat: you look at the XY plane, x to
   the right, y up. The grey lines are the template's body and far field seen on the plane (to snap to).
3. **Draw the half profile** (y is the radius): *Sketch > Polyline*, click (0, 0), (0, 20), (30, 20), (40, 8),
   (70, 15), (70, 0) and the first point again to close it (the snap marker shows "end" there). Typed points work
   too: click in the view and type `30,20` then Enter. Esc stops the tool.
4. **A driving dimension**: select the line from (0, 20) to (30, 20) (the inlet section), *Constrain > Dimension…*,
   type 32 (mm). The outline follows the new length. Each of these changes is one Undo step.
5. **Finish and revolve…**: the dialog proposes the sketch, the x axis and 360°; OK. The body appears in 3D; the sketch
   is drawn red.
6. **Name the walls**: click the diverging cone (made from the line (40, 8) - (70, 15)), *Name boundary…*, `wall`, type
   wall. Its id is `op4:s1.e4` (revolve step op4, sketch edge e4; the edges are numbered in drawing order): open the sketch again (History > the sketch step > *Edit sketch*), drag a point of the outline (*Drag points*),
   *Finish sketch*: the body changes and the face keeps its name.
7. Undo / Redo walk back through every step; File > Save, close and reopen: the sketch and the solid come back.

What is checked: the volume of a sketched rectangle revolved about x equals Pappus' theorem to 1e-14 %
(`validation/geometry_3d`, rows "Sketched rectangle ... revolved").
