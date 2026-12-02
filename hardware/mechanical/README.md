# APEx 2.0 mechanical engineering

## Mechanical system overview

In transfer mode D, the KUKA retrieves individual parts from storage and places them into a short gravity chute. The funnel guides each part onto the elevated receiving platform of the TurtleBot parked outside the FLEXBASE guarding. The good-part section is fixed. A motor tips the rejected-part section for unloading. Gravity transfer supersedes the earlier conveyor concept.

## Current mechanical design baseline

Revision 2 records the team's physical design decisions and identifies the sketch measurements that still need verification. Use millimeters for mechanical linear dimensions. The software uses its own lab geometry for simulation. [Mechanical measurement reference](MEASUREMENTS/APEx_Mechanical_Measurements.md) · [Software lab geometry](../../ros2_ws/src/apex_bringup/config/lab.yaml)

| Status | Design detail |
|---|---|
| Selected | At the professor's request, the team shortened the chute to **one existing section, nominally 165 mm**. The current funnel master has a **10 mm gap**. |
| Historical | Three joined sections previously gave a nominal 495 mm before interfaces. Print quantities document that earlier work. |
| Proposed | The panel opening is 100 mm wide × 150 mm tall. Location, panel material and guarding require review with responsible laboratory personnel before any physical change. |
| Estimated | The vertical part drop is approximately 180 mm. Revalidate it at the actual receiving pose. The TurtleBot stands clear of the panel with a horizontal standoff still to be measured. |
| To establish in CAD | Position the KUKA closer to the shortened chute. Determine mounting coordinates, orientation, release pose, reach, clearances and motion path from the assembly. The 330 mm change in nominal chute length does not determine arm displacement. |
| To design | The planned support material is 2020 aluminum extrusion, nominally 20 × 20 mm. Chute inclination, member count and lengths, elevations, brackets, connector quantities and attachment locations remain open. |

A team-selected dimension describes design intent. For an as-built value, record the physical measurement and its endpoints. The sketch transcription retains provisional readings and historical concepts, including the earlier support elevations. Section 8 of the measurement reference lists the checks required before fabrication decisions.

## Mechanical directory guide

| Directory | Contents |
|---|---|
| [CAD](CAD/) | Native SolidWorks parts and the APEx assembly, kept together for filename-based references. |
| [STL](STL/) | `TurtleBot/` holds platform and frame exports. `Chute_Funnel/` separates `Original/`, `Optimized/` and `Reference_As_Printed/` models. |
| [3MF](3MF/) | `TurtleBot/Projects/` holds editable projects and `TurtleBot/Sliced/` holds printer instructions. `Chute_Funnel/Original/` and `Chute_Funnel/Optimized/` preserve the corresponding plate projects. |
| [SKETCHES](SKETCHES/) | Original photographs grouped under `TurtleBot/`, `FLEXBASE/` and `Chute_Funnel/`. Use these to trace a measurement to its source. |
| [MEASUREMENTS](MEASUREMENTS/) | The revision-controlled physical design baseline, annotated sketch dimensions and outstanding verification items. |

## CAD revisions and dependencies

`APEx_Chute_Section_ORIGINAL.SLDPRT` is the editable chute design before print optimization. The optimized STL incorporates later geometry changes, including gussets beneath the mounting tabs.

`APEx_Funnel_Master.SLDPRT` contains the current 10 mm gap design and supersedes the 5.5 mm design. The saved references in the funnel body and clip now point to this master in place of the temporary `APEx_Funnel_MasterEXPER.SLDPRT`. The repository also includes `Bad Plate.SLDPRT`, a component referenced by `APEx2.0+.SLDASM`. A full SolidWorks assembly open and rebuild with the local dependencies still requires validation.

## Manufacturer TurtleBot CAD dependencies

The APEx assembly references the original local `025620-OS-GEO_4.SLDASM` by name. Keep that filename unless the dependent SolidWorks references are updated and verified. The team used SolidWorks Find References to confirm that the assembly resolves `025620-OS-GEO_4.STEP` locally. The official download supplies the STEP package. The SolidWorks assembly is a separate local dependency. [Official TurtleBot STEP package](https://github.com/turtlebot/turtlebot4-hardware/blob/master/TurtleBot%204/025620-OS-GEO_4.zip)

Both manufacturer files are excluded from this repository pending redistribution permission. The STEP file also exceeds GitHub's regular per-file size limit. Before consolidation into the public main branch, review redistribution rights and check the uploaded APEx assembly for embedded manufacturer geometry.

## STL revision guidance

Original files are exports of the editable CAD designs. Optimized files incorporate the chute-set print revisions. Use the [optimized individual chute](STL/Chute_Funnel/Optimized/Chute_Section_P1S.stl) for the current optimized section geometry. Reference_As_Printed files are historical reconstructions of previously printed models. Preserve the supplied TurtleBot Frame 1 STL for traceability and review its known non-watertight mesh before future use.

## 3MF and printing guidance

Editable Bambu Studio projects retain the models, plate arrangement and print settings. Sliced `.gcode.3mf` files contain printer-specific instructions. Both historical H2S sliced frame files record bed-temperature warnings. Review those warnings before reuse.

The X1E PETG project prepared two extra chute sections before the single-section decision. If printed, those sections may serve as spares. Preserve the archived projects and sliced files. Original SD card records are still outstanding for Bad Plate, Bad Plate Tipping Support, Plate Base Turtle and any other unarchived prints. Recover the original records when available.

## Source provenance

The P1S source directory records the revisions, print settings and historical reconstructions. The X1E project retains the plate prepared for the two additional sections. These links identify the original commits. [P1S chute optimization and handoff](https://github.com/CDJ7/APEx-2.0/tree/3ccccf73fb128a5ed89513fa7dac803f69ad5357/hardware/chute_set_p1s) · [Original X1E project](https://github.com/CDJ7/APEx-2.0/tree/d30d3b7e9d4f7ac0925a4b60e9091e15507a36e7/hardware/chute_set_x1e)

## Upcoming mechanical work

Build the complete SolidWorks assembly with the exact FLEXBASE structure and KUKA arm, the single chute section, funnel and clip, revised 2020 supports, brackets and fasteners, and the TurtleBot with its elevated receiving platform. Use the assembly to check reach, mounting locations, clearances, interference, transfer alignment and outlet-to-platform drop geometry. Confirm the drop at the actual receiving pose and test representative parts for bounce-out or damage.
