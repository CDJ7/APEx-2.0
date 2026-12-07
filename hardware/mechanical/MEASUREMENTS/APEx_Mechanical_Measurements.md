# APEx 2.0 — Mechanical measurement reference

**Revision 2 is the December 1 measurement record.** The December 6 layout uses a target drop of at most approximately 100 mm. The 180 mm estimate below remains historical. See the [current mechanical baseline](../README.md) for panel offsets, plate dimensions and outstanding measurements.

**Status:** Current mechanical design baseline (team decisions) and draft measurement transcription for review. Not a released fabrication drawing.

**Revision:** 2 — single-section chute update, communicated by the team on December 1, 2026. This revision supersedes the previous three-section chute concept. Historical sketch records, CAD, STL and print files remain preserved.

All linear dimensions are in millimeters (mm). Angles are in degrees. Values transcribed from sketches are recorded measurements or concepts, not independently verified as-built dimensions. Do not scale drawings or assume unlabelled endpoints. The current design decisions below take precedence over older estimates; original sketch images remain unchanged.

## Source records

- [TurtleBot receiving plate and tipping mechanism](../SKETCHES/TurtleBot/TurtleBot_Receiving_Plate_and_Tipping_Mechanism.jpeg) (IMG_9159.jpeg)
- [FLEXBASE layout and drop-off zone](../SKETCHES/FLEXBASE/FLEXBASE_Layout_and_Dropoff_Zone.jpeg) (IMG_9160.jpeg)
- [Chute, funnel and FLEXBASE integration](../SKETCHES/Chute_Funnel/APEx_Chute_Funnel_FLEXBASE_Integration.jpeg) (IMG_9161.jpeg)
- Team clarifications in the APEx 2.0 ChatGPT workspace, December 1, 2026: TurtleBot does not sit flush against the panel; estimated part drop is approximately 180 mm; funnel master is the updated 10 mm gap design; following professor feedback, the intended chute is now one existing section rather than three joined sections. KUKA placement and the 2020 extrusion support design must be revised accordingly.

## 1. Current design decisions

| Parameter | Value | Status |
|---|---:|---|
| Part drop height | ~180 mm | Prior current estimate retained provisionally; re-evaluate after the single-section layout is established and verify at actual receiving pose |
| Panel opening | 100 wide × 150 tall | Proposed; confirm location, panel material and safety approval before fabrication |
| Funnel master gap | 10 | Team-confirmed design revision; replaces earlier 5.5 gap |
| TurtleBot-to-panel standoff | TBD | Nonzero; exact horizontal distance not measured here |
| Installed chute sections | 1 | Current design decision; supersedes three-section concept |
| Nominal individual chute length | 165 | Existing chute section; verify effective installed length and interfaces in CAD |
| Installed chute nominal length | 165 | One section; excludes the funnel and any interface overlap or mounting features |
| Chute inclination | TBD | Previous concept was 45°; final angle must be checked against transfer geometry |
| Chute connector quantity | TBD | Four connectors belonged to the previous print list; determine actual mounting/interface needs |
| Funnel body and clip | 1 each (planned) | Existing concept retained; verify fit in revised layout |
| KUKA mounting and release position | TBD | KUKA must be positioned closer to the shortened chute; confirm reach and clearance |
| Chute support structure | 20 × 20 nominal aluminum extrusion (2020) | Retain as planned support material; revised layout, lengths, brackets and mounting locations TBD |

### Current change record: shortened chute

The professor requested that the long chute concept be shortened. The team has selected one existing 165 mm nominal chute section instead of three joined sections. The earlier nominal length of 495 mm becomes 165 mm, a reduction of 330 mm (two thirds) before accounting for interfaces. This is a change to the intended installed configuration, not a change to the geometry of the individual chute model.

The revised design requires the KUKA arm to be closer to the chute entry / funnel region so it can deliver parts reliably. Exact arm mounting coordinates, orientation, release pose, reach envelope, clearances and motion path have not been established. Check these with the actual KUKA model and FLEXBASE layout; do not derive a fixed arm displacement from the 330 mm chute reduction alone.

The earlier 2020 extrusion support concept was intended for the longer chute. Redesign the support layout, member lengths, attachment points and brackets for the single-section configuration during Task 3; verify rigidity, load paths and interference. Do not treat the historical 500 mm and 150 mm support elevations as current specifications. Recheck the outlet position and approximate 180 mm vertical part drop, robot standoff, landing alignment and guarding before fabrication or operation.

Retain existing CAD, STL, 3MF and sketch files, including the two additional chute sections prepared during Task 1. They are valid records of earlier work and may serve as spares if produced. Their existence does not imply that three sections will be installed. No new print, deletion, CAD modification or material purchase is authorized by this change record.

## 2. FLEXBASE station layout (IMG_9160, top-down)

| Dimension | Value | Note |
|---|---:|---|
| Entire three-station layout length | 7470 | Includes both end elevators and both interstation gaps |
| Individual station length | 1800 | Three stations shown |
| Interstation gap | 520 | Two shown |
| End elevator extension | 515 | Each end |
| Overall depth | 995 | As annotated |
| Depth segments | 570, 375, 50 | Sum to 995; confirm endpoints before detailed CAD |

Length consistency: 2 × 515 + 3 × 1800 + 2 × 520 = 7470.

## 3. Drop-off zone and receiving platform (IMG_9160)

| Parameter | Value | Note |
|---|---:|---|
| Drop-off zone | 445 × 360 | Sketch footprint, not a measured robot body envelope |
| Left-wall gap | 70 | Recorded in sketch |
| Grate gap | 30 | Recorded in sketch |
| Chute-to-ground height | 1045 | Historical sketch datum |
| Elevated TurtleBot height | 908.8 | Historical sketch datum; verify at actual platform |
| Original calculated drop | 136.2 | 1045 − 908.8; superseded estimate |
| Current estimated drop | ~180 | Team estimate before chute shortening; provisional pending revised release/landing datums |
| Horizontal panel standoff | TBD | Robot is not flush with panel |

Additional front/side-view annotations on IMG_9160: 1290, 790, 130, 590, 240, 280, 390, 100, 80; front-view 70, 200, 515; drop-off inset 80, 100, 30. These are transcribed as drawn; measurement endpoints and the reading of the smaller labels need confirmation before using them as constraints. Do not combine the elevations without checking their datums.

The receiving plate concept (IMG_9159) has a fixed good-part section, a motor-driven bad-part section, a shaft, a motor holder and a rounded load-support feature. The sketch supplies no numerical plate, shaft or motor dimensions; use the actual CAD files and physical measurements instead.

## 4. Historical chute and funnel concept (IMG_9161)

The following dimensions describe the original three-section arrangement, not the revised single-section installation. The current baseline in Section 1 governs. Only individually applicable component dimensions or explicitly retained requirements may be reused after verification.

| Parameter | Value | Note |
|---|---:|---|
| Chute angle | 45° | Historical preliminary support concept; final angle TBD |
| Isometric horizontal run | 350 | Historical long-chute sketch concept |
| Implied rise | 350 | Historical diagonal calculation |
| Diagonal length | 495 | Historical; rounded from sqrt(350² + 350²) = 494.975 |
| Individual chute section length | 165 | Existing nominal component length; one section now planned |
| Upper support height | 500 | Historical; redesign and confirm support datum |
| Lower/outlet elevation | 150 | Historical; re-evaluate outlet and confirm datum |
| Chute sections | 3 | Historical sketch print list; one section is now planned for installation |
| Chute connectors | 4 | Historical sketch print list; final installed quantity TBD |
| Funnel bodies | 1 | Sketch print list |
| Funnel clips | 1 | Sketch print list |
| Funnel gap | 10 | Current master design; team clarification |

Other earlier concept annotations: top-down span 700 and depth 310; KUKA height 690 and base connection 160 (labels require confirmation); side-view horizontal span 350 and ramp height 500; funnel profile shows 100 width, 150 height, and 80 horizontal dimension, with 30 offset and separate 150, 50, 150 vertical labels. These are preliminary sketch readings; verify endpoints and current relevance rather than using as production dimensions.

## 5. Panel opening (IMG_9161, lower-left front view)

| Parameter | Value | Note |
|---|---:|---|
| Panel height | 960 | Sketch annotation |
| Opening width | 100 | Current proposed opening |
| Opening height | 150 | Current proposed opening |
| Opening lower edge to panel bottom | 150 | Apparent sketch offset; verify endpoints |
| Opening left offset | 150 | Apparent sketch offset; verify endpoints |

**Safety gate:** Do not cut or otherwise modify a machine guard based on this sketch alone. Confirm panel material, opening location, safe reach distances and interlock/guarding implications with the responsible lab staff; use an approved modification or replacement panel.

## 6. Funnel clip and fasteners (IMG_9161, left-side view)

| Item | Value |
|---|---|
| Clip length | 90 mm |
| Holes | 2 × Ø3.4 mm |
| Sketched hole offset | 15 mm (verify datum) |
| Sketched thickness/edge annotation | 5 mm (verify endpoint) |
| Screws | 2 × M3 × 25 mm |
| Hex nuts | 2 × M3 |
| Flat washers | 4 × M3 |

## 7. Updated internal FLEXBASE measurements (IMG_9161, bottom-middle top-down view)

The following numeric labels are legible. Interpretations below are provisional, not released CAD constraints. Confirm all reference points against the actual station or the sketch author.

| Label (mm) | Apparent meaning in sketch | Status |
|---:|---|---|
| 76.2 | Spacing between adjacent horizontal lines/slots | Confirm slot centers or edges |
| 234 | Front edge to lower mounting/slot datum | Confirm datum |
| 56 | Local offset from that datum to chute reference line | Confirm endpoints |
| 178 | Front edge to chute reference line | Confirm whether centerline |
| 735 | Horizontal dimension below chute | Confirm endpoints; do not assume physical chute length |
| 165.1 | Horizontal segment toward funnel-side panel | Confirm endpoints |
| 1470 | Long horizontal dimension along lower internal layout | Confirm endpoints |
| 8.5 | Front edge/frame detail | Confirm feature and whether gap or thickness |
| 12.7 | Slot detail at right | Confirm feature and diameter or width |

234 − 178 = 56 is numerically consistent, but does not establish the reference surfaces. The 735 annotation is not automatically the same length as the earlier 495 diagonal concept. The superseded three-section concept gave 495 mm nominal length before interfaces; the revised design uses one 165 mm nominal section. Neither 735 nor 495 is the current installed chute length. Verify the effective geometry in CAD.

## 8. Verification required before Task 3 fabrication decisions

- Confirm the nine internal dimension endpoints above and any smaller uncertain sketch annotations.
- Measure the actual TurtleBot-to-panel horizontal standoff and outlet-to-receiving-platform vertical distance at the intended drop-off pose.
- Confirm that the ~180 mm drop estimate works for representative parts without bounce-out, damage, or interference.
- Confirm the panel opening location and safety-approved guarding approach before any physical modification.
- Confirm the exact FLEXBASE and KUKA models and revised mounting/release locations; check reach, clearances and collision-free transfer for the single-section chute.
- Redesign the 20 × 20 extrusion supports for the revised chute; determine angle, elevations, extrusion cut lengths, attachment points, bracket and connector quantities only after the geometry is established.
- Recheck the funnel outlet location and the estimated 180 mm drop after shortening the chute; confirm reliable delivery at the actual TurtleBot receiving pose.
- Verify current CAD geometry and physical fit; do not substitute this transcription for CAD drawings or tolerance specifications.
