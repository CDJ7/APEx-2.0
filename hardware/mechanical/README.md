# APEx 2.0 mechanical engineering

## December 6 integrated design

Mohammad Haj-Hussein completed the preliminary **APEx_Master_Assembly.SLDASM** layout using the manufacturer FLEXBASE assembly. The team reports suppressing or removing the Epson, its old mounting plate and associated fasteners, placing the KUKA KR 6 R900-2 for direct mounting, and positioning the optimized chute, funnel and clip. Three local CAD views record the end elevation, side elevation and transfer detail. The filename and views are confirmed. Final mates, datum edges, clearances and robot motion still require native CAD and installed-cell checks.

| Interface | December 6 design | Verification needed |
|---|---|---|
| Guard panel | 100 × 150 mm CAD opening with reported 150 mm horizontal and vertical offsets | Confirm datum edges, axis directions and panel material. Obtain instructor/lab approval and guarding review before physical modification. An approved replacement panel or alternate outlet may be required. |
| Gravity chute | One 165 mm U-channel, 96 × 33 mm outer profile, 3 mm walls and approximately 90 × 30 mm clear channel | Measure bag dimensions, mass, friction and slope. Verify support stiffness, release pose and clearance. |
| Funnel | 100 × 150 mm to 70 × 60 mm loft, 3 mm shell, separate M3-clearance clip. Approximate 64 × 54 mm clear outlet is inferred. | Measure clear outlet, docking offset and outlet-to-platform drop. Target at most approximately 100 mm. Test for catching, bridging and bounce. |
| TurtleBot upper structure | Kerollos Awad's aluminum extrusion frame carries a fixed receiving surface on a 508 × 558.8 mm platform and a separate 152.4 × 203.2 mm hinged plate. Damaged payload target 1.5 kg, tilt target 45–60°. | Measure bracket pivots, plate mass, loaded center of gravity, tip margin, frame deflection and disposal-bin alignment. Sprint 2's 509 × 968 × 449 mm bounding box belongs to its earlier assembly. |

For sliding onset, the simplified model requires tan(θ) > μs. Sprint 2 Appendix C assumes μs of 0.20, 0.30, 0.40, 0.50 and 0.60, giving threshold slopes of 11.3°, 16.7°, 21.8°, 26.6° and 31.0°. Flexible bags require measured trials. The earlier modular connector measured 30 × 18 × 6 mm with approximately 8.1 × 12.1 × 3.2 mm pockets and 8 × 12 × 3 mm tabs. Printed fit remains to be measured.

## Sprint 2 prototype evidence

Appendix G of the team's Sprint 2 Rev6 submission documents manufactured parts. Each link preserves the original embedded photograph. G1 shows the earlier modular configuration. G2–G5 document separate parts awaiting fit and integration tests.

- [G1. Modular chute](PHOTOS/Sprint2/modular-chute.jpg)
- [G2. Funnel interface](PHOTOS/Sprint2/funnel-interface.jpg)
- [G3. Vertical support](PHOTOS/Sprint2/vertical-support.jpg)
- [G4. Receiving tray front](PHOTOS/Sprint2/receiving-tray-front.jpg)
- [G5. Receiving tray rear](PHOTOS/Sprint2/receiving-tray-rear.jpg)

The P1S handoff reconstructed sliced toolpaths, added four 45° gussets and two chamfers, and reoriented the funnel. Its seven-part plate uses four STL component types. Estimated filament changed from 282.6 to 274.0 g, supports from about 83 to 31.5 g, print time from 10 h 38 min to 13 h 52 min and funnel bed contact from about 154 to 8,644 mm². The separate X1E PETG project carries two chute sections. Check orientation or segment oversized parts against the P1S 256 mm cube. Export inch-modeled parts in millimeters and check a known dimension to catch a 25.4× scale error.

## Mechanical system overview

In transfer mode D, the KUKA retrieves individual parts from storage and places them into a short gravity chute. The funnel guides each part onto the elevated receiving platform of the TurtleBot parked outside the FLEXBASE guarding. The good-part section is fixed. A motor tips the rejected-part section for unloading. Gravity transfer supersedes the earlier conveyor concept.

## December 1 mechanical baseline (historical)

Revision 2 records the team's physical design decisions and identifies the sketch measurements that still need verification. Use millimeters for mechanical linear dimensions. The software uses its own lab geometry for simulation. [Mechanical measurement reference](MEASUREMENTS/APEx_Mechanical_Measurements.md) · [Software lab geometry](../../ros2_ws/src/apex_bringup/config/lab.yaml)

| Status | Design detail |
|---|---|
| Selected | At the professor's request, the team shortened the chute to **one existing section, nominally 165 mm**. The current funnel master has a **10 mm gap**. |
| Historical | Three joined sections previously gave a nominal 495 mm before interfaces. Print quantities document that earlier work. |
| Proposed | The panel opening is 100 mm wide × 150 mm tall. Location, panel material and guarding require review with responsible laboratory personnel before any physical change. |
| Estimated | The vertical part drop is approximately 180 mm. Revalidate it at the actual receiving pose. The TurtleBot stands clear of the panel with a horizontal standoff still to be measured. |
| To establish at the time | Position the KUKA closer to the shortened chute. Determine mounting coordinates, orientation, release pose, reach, clearances and motion path from the assembly. The 330 mm change in nominal chute length does not determine arm displacement. |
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
| [KUKA references](REFERENCES/KUKA/) and [FLEXBASE references](REFERENCES/FLEXBASE/) | Equipment identification, manufacturer acquisition routes, model specifications and open checks. Original KUKA files and validation screenshots are catalogued for authorized local use. |
| [FLEXBASE photos](PHOTOS/FLEXBASE/) | Index of eight local survey photographs, with engineering use and publication status. |

## CAD revisions and dependencies

`APEx_Chute_Section_ORIGINAL.SLDPRT` is the editable chute design before print optimization. Use the [optimized SolidWorks part](CAD/APEx_Chute_Section_OPTIMIZED.SLDPRT) as the preferred editable chute for the cell assembly. The team reports a successful native rebuild and geometry check with four reinforcement gussets and two smaller base-plate wedges. The installation still calls for one nominal 165 mm section.

`APEx_Funnel_Master.SLDPRT` contains the current 10 mm gap design and supersedes the 5.5 mm design. The saved references in the funnel body and clip now point to this master in place of the temporary `APEx_Funnel_MasterEXPER.SLDPRT`. The repository also includes `Bad Plate.SLDPRT`, a component referenced by `APEx2.0+.SLDASM`. A full SolidWorks assembly open and rebuild with the local dependencies still requires validation.

### Native chute reinforcement parameters

The native SolidWorks revision adds material at the mounting saddles. The gussets brace the mounting tabs and the wedges reinforce the saddle base plates. Their sloped faces reduce unsupported overhangs during printing. The original native chute channel, pin bores, connector interfaces and overall dimensions are retained.

| Parameter | Value |
|---|---|
| Nominal chute length | 165 mm |
| Reinforcement gussets | 4 |
| Gusset thickness | 3 mm |
| Gusset triangular legs | Approximately 19.519 × 19.519 mm |
| Gusset slope | 45° |
| Base plate reinforcement wedges | 2 |
| Wedge cross-section | 3 × 3 mm |
| Wedge slope | 45° |
| Wedge extrusion width | 20.5 mm |
| Longitudinal pattern spacing | 105 mm |
| Pattern instances | 2, including the seed features |
| Added solid volume | 2,470.378 mm³ |
| Increase in solid volume | 2.87% |

| SolidWorks feature name used during development | Purpose |
|---|---|
| `Gusset_1` | Adds the first reinforcement gusset. |
| `Gusset_2` | Adds the opposite gusset on the same saddle. |
| `Gusset_Pattern` | Replicates both gussets onto the second saddle. |
| `Base_Plate_Wedge` | Adds the small wedge beneath the first saddle base plate. |
| `Base_Plate_Wedge_Pattern` | Replicates the wedge onto the second saddle. |

The parameters describe the native CAD revision. The feature names come from the team's modeling workflow. The saved native feature tree and sketch constraints have not been independently parsed. The team reports that the independently examined STL matches the repository export by Git blob ID. Actual mounting compatibility and print performance still require physical verification. [Optimized native CAD](CAD/APEx_Chute_Section_OPTIMIZED.SLDPRT) · [Corresponding STL](STL/Chute_Funnel/Optimized/APEx_Chute_Section_OPTIMIZED.STL) · [Earlier reconstructed print geometry and optimization handoff](https://github.com/CDJ7/APEx-2.0/blob/3ccccf73fb128a5ed89513fa7dac803f69ad5357/hardware/chute_set_p1s/HANDOFF.md)

## Manufacturer TurtleBot CAD dependencies

The APEx assembly references the original local `025620-OS-GEO_4.SLDASM` by name. Keep that filename unless the dependent SolidWorks references are updated and verified. The team used SolidWorks Find References to confirm that the assembly resolves `025620-OS-GEO_4.STEP` locally. The official download supplies the STEP package. The SolidWorks assembly is a separate local dependency. [Official TurtleBot STEP package](https://github.com/turtlebot/turtlebot4-hardware/blob/master/TurtleBot%204/025620-OS-GEO_4.zip)

Both manufacturer files are excluded from this repository pending redistribution permission. The STEP file also exceeds GitHub's regular per-file size limit. Before consolidation into the public main branch, review redistribution rights and check the uploaded APEx assembly for embedded manufacturer geometry.

## STL revision guidance

Original files are exports of the editable CAD designs. Optimized files incorporate the chute-set print revisions. The earlier [optimized print mesh](STL/Chute_Funnel/Optimized/Chute_Section_P1S.stl) records the P1S print geometry. Reference_As_Printed files are historical reconstructions of previously printed models. Preserve the supplied TurtleBot Frame 1 STL for traceability and review its known non-watertight mesh before future use.

### Chute mesh comparison

The team's local mesh analysis compared the original export, the [new native export](STL/Chute_Funnel/Optimized/APEx_Chute_Section_OPTIMIZED.STL) and the earlier optimized print mesh. The original and new exports each had one connected component, consistent winding and a watertight surface.

| Mesh | Overall extents (mm) | Volume (mm³) | Triangles |
|---|---|---:|---:|
| Original export | 165 × 102 × 53.019 | 86,151.344 | 684 |
| Optimized native export | 165 × 102 × 53.019 | 88,621.722 | 724 |
| Earlier optimized print mesh | 165.002 × 102.040 × 53.078 | 89,010.090 | 16,224 |

The native revision adds 2,470.378 mm³ (2.87%) over the original. The reported native pin bore is 5.5 mm versus 5.7 mm previously reported for the reconstructed mesh. Verify fit against the actual pin and mating hardware. Verify print orientation and slicing for this new STL before manufacturing.

## 3MF and printing guidance

Editable Bambu Studio projects retain the models, plate arrangement and print settings. Sliced `.gcode.3mf` files contain printer-specific instructions. Both historical H2S sliced frame files record bed-temperature warnings. Review those warnings before reuse.

The X1E PETG project prepared two extra chute sections before the single-section decision. If printed, those sections may serve as spares. Preserve the archived projects and sliced files. Original SD card records are still outstanding for Bad Plate, Bad Plate Tipping Support, Plate Base Turtle and any other unarchived prints. Recover the original records when available.

## Source provenance

The P1S source directory records the revisions, print settings and historical reconstructions. The X1E project retains the plate prepared for the two additional sections. These links identify the original commits. [P1S chute optimization and handoff](https://github.com/CDJ7/APEx-2.0/tree/3ccccf73fb128a5ed89513fa7dac803f69ad5357/hardware/chute_set_p1s) · [Original X1E project](https://github.com/CDJ7/APEx-2.0/tree/d30d3b7e9d4f7ac0925a4b60e9091e15507a36e7/hardware/chute_set_x1e)

## Upcoming mechanical work

The team demonstrated articulation of the manufacturer arm locally. The December 6 preliminary layout is available locally. Verify the fit of the verified station structure and arm, the single chute section, funnel and clip, revised 2020 supports, brackets and fasteners, and the TurtleBot with its elevated receiving platform. Use the assembly to check reach, mounting locations, clearances, interference, transfer alignment and outlet-to-platform drop geometry. Confirm the drop at the actual receiving pose and test representative parts for bounce-out or damage.
