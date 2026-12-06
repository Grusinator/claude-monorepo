# Printing the enclosure

1. **Measure** your solar panel, battery pack, HV module and RAK19007, then set the parameters at
   the top of `flockfence_enclosure.scad` (OpenSCAD → Window → Customizer). The console prints
   the resulting outer sizes.
2. Export the STLs: `powershell -File hardware/enclosure/export.ps1`, or in OpenSCAD set `part`,
   press F6 and then F7.

| Part | Material | Orientation | Notes |
|---|---|---|---|
| top_base, bottom_base | **ASA** (or PETG for a prototype) | open side up | supports only under the strap loops (slot roof) |
| top_lid, bottom_lid | ASA | outside face **down** (smooth face, no supports) | |
| gasket_top / gasket_bottom | TPU 95A | flat | only if you don't use O-ring cord |

| Body (top pod) | Underside (bottom pod: electrode holes, screw counterbores) | Assembly |
|---|---|---|
| ![](img/top_base.png) | ![](img/bottom_base_under.png) | ![](img/assembly.png) |

## Settings (ASA, 0.4 mm nozzle)

- Layer height 0.2 mm, **4 perimeters**, 5 top and 5 bottom layers, 40 % gyroid infill
  (100 % in the strap loops: add a modifier or set the loop region as solid)
- Nozzle 250–260 °C, bed 100–110 °C, **enclosure closed**, no part fan for the first layers
  and at most 30 % after that
- Brim 5 mm on the bases to stop ASA warping
- About 180 g in total for both pods and lids

## Post-processing

1. Push the M3 × 5 mm heat-set inserts into the **6 bosses on the underside of each lid** with a
   soldering iron at about 230 °C. The lids close with M3×25 screws that come up from the
   underside of the pod, so the solar panel can cover the whole lid top.
2. Check the O-ring groove is clean and deburr it. Press in 2 mm NBR/EPDM cord, cut it with
   about 1 mm of overlap, and glue the butt joint with cyanoacrylate.
3. Optional: brush the inside of the walls with thin epoxy, or wipe them with acetone (ASA), to
   seal layer lines against wicking.
4. Leak test before you fit electronics: close the empty pod with a tissue inside, hold it 10 cm
   under water for 5 min, open it, and check the tissue is dry.

## Why ASA?

PLA softens at about 55 °C (a black pod in summer sun gets hotter than that) and creeps under
screw load. PETG works but ages in UV. ASA is UV-stable and impact tolerant, and it stays tough
at −20 °C.
