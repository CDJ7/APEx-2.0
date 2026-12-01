# APEx chute set — DfAM review and P1S manufacturing package

**Input:** `full_print-2section---PRINTED.gcode.3mf` (Bambu Studio 02.06.00.51, P1S 0.4 mm,
Bambu PLA Basic). **Output:** the files in this folder, ready to import into Bambu Studio.

![Before and after](img/before_after.png)

## 0. Read this first: what the input contained

The uploaded file is a **sliced** project (`.gcode.3mf`). Its `3D/3dmodel.model` holds **no mesh
geometry**, only the G-code and thumbnails. The original CAD/STL was not in it.

So the geometry was **reconstructed from the printed toolpaths**:

1. Every extrusion move of each object (3.26 million segments, arcs interpolated) was parsed per
   layer (`source/parse_gcode.py`).
2. Each layer's solid cross-section was rebuilt as the union of the extrusions, each widened by
   half its line width. Infill voids are filled, but every hole that has an outer wall running
   round it is kept as a real hole (`source/recon_layers.py`).
3. The layers were stacked into watertight solids (`source/build_optimized.py`).

**Accuracy of the reconstruction**
- **XY:** about ±0.05–0.1 mm, taken from the outer-wall centre-lines plus half the 0.42 mm line
  width. The original used no hole or contour compensation.
- **Z:** quantized to the 0.20 mm layers. Sloped faces are stair-stepped exactly as they were
  sliced before.
- The first layer had Bambu's 0.15 mm elephant-foot compensation baked in. This was undone (§3).

The reconstructed as-printed models are in `reference_as_printed/`.

## 1. Original model audit

**Parts on the plate:** 4 × Chute_Connector, Funnel_Body, Chute_Section, Funnel_Clip.

**Totals from Bambu Studio's own slice data in the file:** 10 h 38 m, 282.55 g (93.2 m), 825
layers, max Z 165 mm.

| Part | Size (X×Y×Z mm, as printed) | Model plastic | Support | First-layer contact |
|---|---|---|---|---|
| Funnel_Body | 99.9 × 220.0 × 94.2 | 89.0 cm³ | **52.8 cm³ (37 %)** | **≈154 mm²** (a thin C-shaped sliver) |
| Chute_Section | 53.0 × 102.0 × 165.0 | 55.4 cm³ | **13.5 cm³ (20 %)** | 472 mm² |
| Funnel_Clip | 19.0 × 90.0 × 13.0 | 6.3 cm³ | 0 | 1,548 mm² |
| Chute_Connector (×4) | 30.0 × 18.0 × 6.0 | 1.7 cm³ each | 0 | 525 mm² |
| **Total support** | | | **66.3 cm³ ≈ 83 g ≈ 30 % of all plastic** | |

**Problems found**

| # | Finding | Severity |
|---|---|---|
| A1 | **Funnel_Body balanced on a ≈154 mm² edge**, tilted, 94 mm tall. High risk of detaching or wobbling; 37 % of its plastic is support. | High |
| A2 | **The funnel's sloped floor printed at ~28°** from horizontal, so the surface parts slide on has 0.2 mm stair-steps at a ~0.38 mm pitch. Its underside was carried on support. | Medium (function) |
| A3 | **Chute_Section clevis fins** (4 fins, 3.0 mm thick, sticking out 20 mm, flat undersides at Z 20 and Z 125) needed tree supports, **one of them 125 mm tall**. About 12 of the 13.5 cm³ of chute support is under these fins. | High |
| A4 | **Chute_Section is 165 mm tall** on a 473 mm² C-shaped footprint, with no brim. Tall and slender, so it can wobble or knock over late in the print. | Medium |
| A5 | **Funnel_Body sat at Y = 253.8 mm** (with its brim, 255.99 mm) on a 256 mm bed: right at the edge of the build area. | Medium |
| A6 | **All walls are 3.0 mm thick.** With 2 wall loops (0.42 + 0.45 mm per side), each wall has a ~1.3 mm core of 15 % sparse infill, so it is partly hollow. That's fine for the funnel, but weak for the structural chute and clip. | Low/Medium |
| A7 | Grid infill (the nozzle crosses its own lines, which can catch on tall parts) and an "aligned" seam with no painting. The seam can land on the sliding surfaces. | Low |
| A8 | Bambu Studio raised a **"bed temperature higher than filament" warning** (level 3): PLA at 55 °C in an enclosed P1S chamber risks heat creep. | Low (process) |
| A9 | Overhangs that remain but print fine: 3 mm ledges under the chute-end **connector keys** (Z 4.2 and 153.2), Ø5.7 mm horizontal clevis pin holes (bridgeable), and 2.8 mm tab base-plate ledges. | Info |

**Checks that passed** (on the reconstructed geometry)
- **Wall thickness:** no feature thinner than 1.2 mm on any part (0.00 % of cross-section area
  below 0.8 mm). All walls are ≥ 3 line widths.
- **Bodies:** each part is a single connected body.
- **Mating features:** clearances and keys were left as printed.
- **Cannot be checked:** non-manifold edges, inverted normals, self-intersections and holes in
  the *original CAD export*. That mesh is not in the file. Bambu Studio sliced it without error,
  which suggests it was valid.

**Design intent identified.** These features were preserved untouched:
- The funnel: open hopper (a sloped floor that bends, two tapered side walls, and an end
  flange/rail with 2 bolt holes).
- The chute: C-channel, 96 × 33 mm, 3 mm walls, R3 inside fillets, 165 mm long.
- 2 clevis tabs on the back of the chute, each 2 fins with a Ø5.7 mm cross-pin hole.
- 4 connector keys (12 × 8 × 3 mm) at the chute ends, which match the 8 × 12 mm pockets in the
  connectors.
- The clip: 90 mm L-strip, 2 holes 60 mm apart.

## 2. Orientation study

The study used two models:
- **A voxel support model:** 1 mm or 0.5 mm voxels and a 45° self-support rule. It isn't fooled
  by the 0.2 mm stair-steps.
- **An exact first-layer contact area**, from a section 0.15 mm above the lowest point.

It covered **600 orientations** on a Fibonacci sphere, plus every face-aligned pose. The best
candidates were then sliced (see §6 for the slicer used).

**Funnel_Body** (the part that matters)

| Pose | Bed contact | Height | Proxy slice: material / support / time | Verdict |
|---|---|---|---|---|
| Original (tilted) | ≈154 mm² | 94 mm | 206 g / 58 % / 9 h 16 m | fragile base, stepped slide surface |
| Floor down / panel down | 50–70 mm² | 94–148 mm | 189–229 g / 50–56 % / 10–13 h | worse |
| Standing on the outlet end | 453 mm² | 220 mm | 193 g / 47 % / 8 h 28 m | very tall, poor contact |
| Lowest support found ("corner" pose) | **10 mm²** | 160 mm | 154 g / 31 % / 7 h 19 m | **rejected:** balances on a corner |
| **Side wall flat on the bed (chosen)** | **8,644 mm²** | **97 mm** | **162 g / 43 % / 9 h 36 m** | **most reliable** |

**Why the side-wall pose**
- **Bed adhesion:** contact grows 56×, so there is no risk of the part coming loose.
- **Height:** the part is only 97 mm tall.
- **Sliding surface:** the floor now prints **vertically**, with layer lines running **along**
  the direction parts slide. The stair-steps from the old pose are gone.
- **Material:** −21 % on this part.

**The cost:** the opposite side wall (tilted ~21° from flat) is carried on tree support, which
touches the inside of the funnel's side walls. These are not the main sliding surface. Print
time is about the same (+4 % on this part).

**Chute_Section** stays **upright**.
- **On its back:** the clevis tabs would face the bed.
- **On a flange:** the other flange becomes a 33 × 165 mm overhang.
- **Opening down:** the web becomes a 96 mm bridge.
- **Upright:** no overhang remains once the gussets are added (§3), and the slide surfaces are
  smooth vertical walls.

**Funnel_Clip and connectors** stay **flat**. They need no support and have full-face contact,
and their holes print vertical and round.

## 3. Modifications made

| # | Part | Change | Why | Effect on geometry |
|---|---|---|---|---|
| M1 | All | First layer outline restored by +0.15 mm (undoes the elephant-foot compensation baked into the G-code) | Gives back the designed bottom outline. Bambu Studio applies its compensation again when slicing. | footprint +0.15 mm per side on layer 1 only |
| M2 | All | Rebuilt as **one closed manifold solid** each: enclosed micro-voids from the reconstruction removed. Edge-only contacts between layers welded with local 0.03 mm slabs inside the outline. | Watertight, importable, no slicer repair needed | volume change ≤ 0.3 % |
| M3 | Chute_Section | **4 × 45° gussets** under the clevis fins: 3.0 mm thick (same as the fins), 20.07 mm run and 20.07 mm drop, fused 0.25 mm into the web. Plus **2 × 45° chamfers** (2.97 mm) under the tab base plates between the fins. | Makes every clevis surface self-supporting, so the tree supports (including the 125 mm one) are no longer needed. The gussets also brace the fins in bending at the pin. They sit **below** the fins, leaving the pin holes and the slot between the fins clear. | +2.58 cm³ (86.43 → 89.01 cm³). Overhang area needing support 404 → 96 mm². The 96 mm² left is the 3 mm connector-key ledges, which print fine unsupported. |
| M4 | Funnel_Body | **Re-oriented:** the outer face of one side wall lies on the bed (down = (−0.966, 0, −0.259) in the original frame) | §2 | geometry unchanged |
| M5 | Plate | Re-laid out on the bed. All parts are ≥ 10 mm apart (room for a brim) and ≥ 10 mm from the bed edges, and clear of the P1S front-left exclusion zone (18 × 28 mm). | Fixes A5, and keeps the funnel's tree supports away from the chute | — |

**Not changed:** all mounting holes, the clevis pin holes, the connector keys and pockets, the
chute's inside channel, the funnel's internal shape, and all wall thicknesses. The parts were
not scaled.

## 4. Files

| File | What it is |
|---|---|
| `APEx_chute_plate_P1S.3mf` | **Open this in Bambu Studio.** All 7 parts (4 connectors) laid out and oriented on one P1S plate, in mm, each object named. Every mesh is a closed 2-manifold (each edge shared by exactly 2 triangles; checked on the written file). |
| `stl/Funnel_Body_P1S.stl` | The funnel in its print orientation (110.3 × 235.8 × 97.1 mm) |
| `stl/Chute_Section_P1S.stl` | The chute with gussets, upright (53.1 × 102.0 × 165.0 mm) |
| `stl/Funnel_Clip_P1S.stl` | 19.0 × 90.0 × 13.0 mm |
| `stl/Chute_Connector_P1S.stl` | 30.0 × 18.0 × 6.0 mm. **Print 4.** |
| `reference_as_printed/*.stl` | The geometry as it was printed, reconstructed from the G-code (for comparison) |
| `source/` | Parametric source for every step, documented below |
| `img/before_after.png` | Before/after renders |

**What's in `source/`**
- `parse_gcode.py`: reads the G-code toolpaths.
- `recon_layers.py`: rebuilds each layer's cross-section.
- `build_optimized.py`: all the modifications. Gusset size and angle, fin positions and the
  funnel orientation are named constants at the top of the file.
- `make_plate.py`: plate layout and 3MF writer.
- `orient.py`, `orient_contact.py`: the orientation study.
- `p1s_proxy.ini`, `proxy_slice.sh`: the slicer test (§6).

To rebuild, run `parse_gcode.py` → `recon_layers.py` → `build_optimized.py` → `make_plate.py`.
It needs Python 3 with `numpy shapely trimesh manifold3d scipy`.

**About editable CAD:** a true parametric CAD file of the *original* parts cannot be recovered
from G-code. For the team's own CAD, the same changes are:
1. Add a 45° triangular gusset, 3 mm thick and 20 mm × 20 mm, under each clevis fin, and a
   3 mm 45° chamfer under each tab base plate.
2. Export with the funnel lying on its side wall.

Making the change in CAD gives exact planar faces instead of the 0.2 mm reconstruction steps.

## 5. Recommended Bambu Studio settings (P1S, 0.4 mm)

| Setting | Funnel_Body | Chute_Section | Funnel_Clip | Connectors | Reason |
|---|---|---|---|---|---|
| Printer / plate | Bambu Lab P1S 0.4; Textured PEI | ← | ← | ← | |
| Filament | **Bambu PLA Basic** | ← | ← | ← | Light loads, indoor, best dimensional accuracy. Switch to PETG only if the parts will run warm (> 45 °C) or take impacts. |
| Layer height | 0.20 mm (first layer 0.20) | ← | ← | ← | |
| Wall loops | **2** | **3** | **3** | 2 | 3 loops make the 3 mm structural walls fully solid (A6). The funnel isn't load-bearing. |
| Top / bottom shells | 5 / 4 layers | ← | ← | ← | |
| Infill | 15 % **gyroid** | 15 % gyroid | 20 % gyroid | 15 % gyroid | Gyroid lines don't cross, so the nozzle doesn't catch on tall parts (A7). |
| Supports | **On: Tree (auto)**, threshold 30°, top Z distance 0.2 mm, 2 interface layers, **on build plate only: OFF** | **Off** | Off | Off | Funnel: the upper side wall needs support from inside the part. Chute: the gussets removed the need (the 3 mm key ledges print unsupported). |
| Brim | Auto (none needed: 8,644 mm² contact) | **Outer brim 5 mm** | none | none | 165 mm tall on 473 mm² (A4) |
| Orientation | **As in the 3MF. Do not use auto-orient.** | ← | ← | ← | |
| Seam | Aligned; **paint the seam onto outside edges**, away from the inside floor and channel | ← | Aligned | Aligned | Keeps seam bumps off the sliding surfaces |
| Speeds | Profile defaults; slow down for overhangs **ON** | **outer wall 150 mm/s** | defaults | defaults | Less wobble at the top of the 165 mm chute |
| Cooling | PLA defaults (part fan 100 % after the first layers) | ← | ← | ← | **Open the P1S front door or prop the lid** for PLA (A8) |
| Elephant-foot compensation | 0.15 mm (default) | ← | ← | ← | Applied again after M1 |

## 6. Before / after comparison

**Slicing test.** Bambu Studio could not be installed in this environment (GitHub downloads are
blocked). The plates were sliced with **PrusaSlicer 2.7.2 CLI** using `source/p1s_proxy.ini`, a
profile set to the original's settings: P1S bed, 0.4 mm nozzle, 0.2 mm layers, 2 walls, 15 %
grid infill, PLA 1.26 g/cm³, organic tree support at 30°, P1S-like speeds and accelerations.

- **Calibration:** on the original plate the proxy reports 314.5 g and 12 h 39 m, against
  Bambu's 282.55 g and 10 h 39 m. That is **+11 % material and +19 % time**.
- **Use these figures to compare options, not as absolute values.**

| Plate, same settings as the original | Original | Optimized | Change |
|---|---|---|---|
| Filament (proxy) | 314.5 g | 267.8 g | **−15 %** |
| Support share of extrusion (proxy) | 47.3 % | 34.2 % | **−13 points** |
| Print time (proxy) | 12 h 39 m | 12 h 39 m | ≈ same |
| **Estimated in Bambu Studio** (proxy ÷ calibration) | 282.6 g / 10 h 39 m (actual) | **≈ 241 g / ≈ 10 h 38 m** | ≈ −15 % filament |
| Funnel bed contact | ≈154 mm² | 8,644 mm² | **×56** |
| Funnel height | 94.2 mm | 97.1 mm | — |
| Tallest support column | 125 mm (chute) | 0 on the chute; the funnel's are inside the part, < 97 mm | |
| Funnel's largest Y on the bed | 253.8 mm (of 256) | 245.8 mm | 10 mm margin |

**With the recommended settings in §5:** about 290 g in the proxy, which calibrates to **≈ 260 g
and ≈ 11 h in Bambu**. That is an **estimate, not a slice result**. The extra time and
plastic go into the 3-loop solid walls of the chute and clip.

**Geometry per part**

| Part | Volume before → after | Bounding box before → after (mm, print frame) | Watertight / bodies after |
|---|---|---|---|
| Funnel_Body | 133.43 → 133.43 cm³ | 99.9×220.0×94.2 → 110.3×235.8×97.1 (re-oriented) | yes / 1 |
| Chute_Section | 86.43 → 89.01 cm³ (+2.58 gussets) | 53.0×102.0×165.0 → 53.1×102.0×165.0 | yes / 1 |
| Funnel_Clip | 12.96 → 12.96 cm³ | 19.0×90.0×13.0 → unchanged | yes / 1 |
| Chute_Connector | 2.61 → 2.61 cm³ | 30.0×18.0×6.0 → unchanged | yes / 1 |

## 7. Manufacturing readiness checklist

- [x] Every part is one closed, consistently oriented manifold solid (checked on the STLs and on
      the indexed meshes written into the 3MF).
- [x] Units are mm, at the original scale (nothing scaled).
- [x] Everything fits the P1S 256³ volume. The tallest part is 165 mm. All parts are clear of the
      bed edges and the front-left exclusion zone, ≥ 10 mm apart.
- [x] Walls ≥ 1.2 mm everywhere (3 mm nominal), fine for a 0.4 mm nozzle.
- [x] Chute and clevis tabs are self-supporting (45° gussets). The remaining ≤ 3 mm ledges and
      the Ø5.7 mm holes are printable without support.
- [x] The funnel has a large flat base (8,644 mm²). Support is limited to the upper side wall.
- [x] All functional interfaces are preserved: holes, pin holes, connector keys and pockets.
- [x] Recommended settings documented per part (§5).
- [ ] **Slice in Bambu Studio** (not possible here). Check that supports appear only under the
      funnel's upper side wall, and that time and weight are near the estimates.
- [ ] **Confirm the gussets don't clash with whatever the clevis tabs mount to.** They take up
      the space directly below each fin.
- [ ] Test-fit one connector on the chute keys after the first print. The key undersides are
      printed without support.

## 8. Assumptions and open uncertainties

1. **Geometry source.** All geometry comes from the G-code. It reproduces what was printed, not
   the CAD intent, to ±0.1 mm in XY and 0.2 mm steps in Z on sloped faces.
2. **Gussets.** The space below the clevis fins is assumed unused by the mounting hardware. The
   pin holes and the slot between the fins are untouched.
3. **Funnel sliding surface.** The floor is taken to be the main surface parts slide on. The
   inner side walls (which get support marks in the new pose) are assumed secondary.
4. **Possible further step, not made.** Splitting the funnel into a trough and a hood would allow
   almost support-free printing. That changes the assembly, so it was not done without your
   approval.
