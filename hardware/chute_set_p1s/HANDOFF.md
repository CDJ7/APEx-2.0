# Handoff: APEx chute set, ready to print on Bambu Lab printers

> **For the teammate:** start a new Claude session on this repository and paste:
> *"Read `hardware/chute_set_p1s/HANDOFF.md` and help me print this chute set on my Bambu Lab
> \<printer model\>."* Everything Claude needs is in this file and the files it points to.

## 1. What this is

The APEx 2.0 parts-transfer chute set, all **PLA, 3D-printed**:

| Part | Qty | Purpose |
|---|---|---|
| Funnel_Body | 1 | Hopper that catches parts from the KUKA and guides them into the chute |
| Chute_Section | 1 | 165 mm C-channel chute (96 × 33 mm, 3 mm walls) with two clevis mounting tabs on the back |
| Funnel_Clip | 1 | 90 mm L-strip with 2 holes 60 mm apart; clamps the funnel's end flange |
| Chute_Connector | **4** | 30 × 18 × 6 mm blocks whose two pockets fit over the keys at the chute ends |

The first version was printed on a **P1S** from `full_print-2section---PRINTED.gcode.3mf`. That
file was reviewed, corrected, re-sliced in Bambu Studio and sent to print on **2026-12-01**.

## 2. Where the files are

- **Repository:** `CDJ7/APEx-2.0`
- **Branch:** `claude/friendly-lovelace-wnr3np`. Not merged into `main` yet; check out or pull
  this branch.
- **Folder:** `hardware/chute_set_p1s/`

| Path | What it is | Use it for |
|---|---|---|
| `hardware/chute_set_p1s/APEx_chute_plate_P1S.3mf` | All 7 parts, oriented and laid out on one 256 × 256 mm plate | **Open this in Bambu Studio** on any 256 mm printer |
| `hardware/chute_set_p1s/stl/Funnel_Body_P1S.stl` | Funnel in its print orientation (110.3 × 235.8 × 97.1 mm) | Single-part printing, other printers |
| `hardware/chute_set_p1s/stl/Chute_Section_P1S.stl` | Chute with gussets, upright (53.1 × 102.0 × 165.0 mm) | ″ |
| `hardware/chute_set_p1s/stl/Funnel_Clip_P1S.stl` | 19.0 × 90.0 × 13.0 mm | ″ |
| `hardware/chute_set_p1s/stl/Chute_Connector_P1S.stl` | 30.0 × 18.0 × 6.0 mm, **print 4** | ″ |
| `hardware/chute_set_p1s/reference_as_printed/*.stl` | The original geometry as first printed, for comparison only | Don't print these |
| `hardware/chute_set_p1s/README.md` | Full engineering report: audit, orientation study, numbers, checklist | Background |
| `hardware/chute_set_p1s/img/before_after.png` | Before/after renders | Quick visual |
| `hardware/chute_set_p1s/source/` | Python scripts that rebuild everything | Making changes (§7) |

**All STLs are already in their correct print orientation. Never use Bambu Studio's
auto-orient on them.**

## 3. Corrections made, and why

The original upload was a *sliced* file with no 3D model inside, so the parts were rebuilt from
the printed toolpaths. The rebuild is accurate to about ±0.1 mm across the bed; sloped faces keep
their 0.2 mm layer steps. Then:

| # | Part | Correction | Why |
|---|---|---|---|
| 1 | Funnel_Body | **Re-oriented to lie flat on the outer face of a side wall.** Bed contact went from ~154 mm² to **8,644 mm²**. Shape unchanged. | It used to balance on a thin edge (likely to come loose), and 37 % of its plastic was support. The sliding floor now prints vertically with layer lines along the slide direction, so it's smoother for parts. |
| 2 | Chute_Section | **Added 4 × 45° gussets** (3 mm thick, 20 × 20 mm) under the clevis fins, plus **2 small 45° chamfers** under the tab base plates. | The fins used to need tree supports up to 125 mm tall. A 45° slope prints without support and also stiffens the fins at the pin. The pin holes and the slot between the fins are untouched. |
| 3 | All parts | **Undid the 0.15 mm first-layer shrink** (elephant-foot compensation) that was baked into the old print file | Gives back the true bottom outline. Bambu Studio applies the compensation again when you slice. |
| 4 | All parts | Rebuilt as **single watertight solids** | Imports cleanly with no repair needed |
| 5 | Plate | Re-laid out ≥ 10 mm from the bed edges and ≥ 10 mm apart, clear of the P1S front-left exclusion zone | The funnel used to sit 2 mm from the bed edge |
| 6 | Settings | Per-part settings (§4): support only on the funnel, brim on the chute, 3 wall loops on the structural parts | Walls on structural parts are solid instead of partly hollow; less support waste |

**Not changed:** holes, clevis pin holes (Ø 5.7 mm), connector keys and pockets, chute channel,
funnel interior and wall thickness (3 mm). Nothing was scaled.

**Actual Bambu Studio result on the P1S** (sliced by the team):

| | Original file | Corrected |
|---|---|---|
| Total filament | 282.6 g | **274.0 g** |
| Support (waste) | ~83 g | **31.5 g** (−62 %) |
| Plastic in the parts | ~199 g | 242.5 g (solid 3-loop walls) |
| Print time | 10 h 38 m | **13 h 52 m** |
| Funnel bed contact | ~154 mm² | 8,644 mm² |

The extra time is the price of reliability: the funnel lying on its large flat wall, and the solid
walls on the chute and clip. The team chose to print it this way.

## 4. Bambu Studio settings (any Bambu printer, 0.4 mm nozzle)

Set the **global** (plate) settings first, then add the per-object ones by right-clicking a part
in the object list and choosing **Add settings**.

| Setting | Global | Funnel_Body | Chute_Section | Funnel_Clip | Connectors |
|---|---|---|---|---|---|
| Filament | Bambu PLA Basic | | | | |
| Layer height | 0.20 mm | | | | |
| Wall loops | 2 | | **3** | **3** | |
| Top / bottom shells | 5 / 4 | | | | |
| Infill | 15 % gyroid | | | 20 % | |
| Support | **Off** | **On: Tree (auto), threshold 30°, top Z distance 0.2, on build plate only OFF** | | | |
| Brim | Auto | | **Outer brim only, 5 mm** | | |
| Outer wall speed | default | | **150 mm/s** | | |
| Seam | Aligned; paint the seam onto outside edges, away from the inside of the funnel and chute | | | | |
| Plate | Textured PEI | | | | |

**Checks after slicing:**
- The chute shows **no supports**. Its tabs have 45° undersides that print on their own.
- The funnel has tree supports only under its upper side wall and a few inside the outlet end.

## 5. Printing on different Bambu Lab printers

Build volumes are from Bambu's published specs. Check your exact model.

| Printer | Build volume (mm) | Use the 3MF plate? | Notes |
|---|---|---|---|
| **P1S** | 256 × 256 × 256 | **Yes, as is** | Tested setup. Open the door or prop the lid for PLA. |
| **P1P** | 256 × 256 × 256 | Yes | Open frame, so PLA cooling is fine. Avoid drafts on the tall chute. |
| **X1 Carbon / X1E** | 256 × 256 × 256 | Yes | Same as the P1S. Lidar first-layer check is optional. Vent the chamber for PLA. |
| **P2S** (if available) | ~256 × 256 × 256 | Yes | Confirm the volume and exclusion zones in Bambu Studio. |
| **A1** (bed-slinger) | 256 × 256 × 256 | Yes, but see notes | The bed moves in Y, so the **165 mm chute** sways. Keep the 5 mm brim and drop the chute's outer wall to ~120 mm/s. **Better: put the chute on its own plate**, standing with its long footprint along Y. |
| **A1 mini** | 180 × 180 × 180 | **No** | The **funnel (110 × 236 mm footprint) doesn't fit in any orientation**. The chute, clip and connectors fit (chute 53 × 102 × 165). The funnel needs a larger printer, or to be split (§8). |
| **H2D / larger** | ≥ 300 mm class | Yes | Plenty of room. You can also split it into two plates and run them in parallel. |

**Switching printers in Bambu Studio:**
1. Open the 3MF.
2. Change the printer in the left panel (and the plate type if needed).
3. Accept the profile change.
4. If parts sit outside the bed or in an exclusion zone, use **Arrange (A)**. Arranging only
   moves and rotates parts on the bed. **Do not use Auto-orient.**
5. Re-check §4, because per-object settings can reset when the profile changes.
6. **Other nozzle sizes:** with a 0.6 mm nozzle, use 2 wall loops everywhere. 3 mm walls are
   2 × 0.6 mm loops per side plus infill. This prints faster with the same orientation.

## 6. Print checklist

**Before**
- [ ] Clean the textured PEI plate (soap and water or IPA).
- [ ] At least **300 g** of PLA on the spool.
- [ ] Vent the enclosed printers.

**During**
- [ ] Watch the first layer: the chute's brim and the funnel's large flat base must stick down
      evenly.

**After**
- [ ] Let the plate cool before removing the parts.
- [ ] Clip the funnel's tree supports out from inside (flush cutters).
- [ ] Test-fit **one connector** on the chute end keys. The key undersides print without
      support, so trim lightly if the fit is tight.
- [ ] Push a pin or bolt through the clevis tab holes.
- [ ] **Check that the new gussets under the clevis fins don't clash with whatever the tabs mount
      to.** This is the only geometry change that affects mounting.

## 7. For Claude: how to modify or regenerate

Everything is reproducible from `hardware/chute_set_p1s/source/`. Python 3 with
`numpy shapely trimesh manifold3d scipy` is needed.

1. `parse_gcode.py <plate_1.gcode> segments.pkl` reads the toolpaths from the **original** sliced
   file (`Metadata/plate_1.gcode` inside the `.gcode.3mf`). That file is **not** in the repo; ask
   the team for it if you need it.
2. `recon_layers.py segments.pkl layers.pkl` rebuilds the per-layer cross-sections.
3. `build_optimized.py layers.pkl <outdir>` applies all the corrections. The gusset angle and
   size, fin positions and the funnel orientation are named constants at the top.
4. `make_plate.py <outdir> <outdir>` lays out the plate and writes the 3MF. Edit `LAYOUT` and
   `BED` for other printers.
5. `orient.py`, `orient_contact.py` hold the orientation study (support and bed-contact
   scoring).
6. `proxy_slice.sh`, `p1s_proxy.ini` run a PrusaSlicer CLI stand-in for comparisons only. Real
   numbers come from Bambu Studio (§3).

**Key facts for any change**
- **Units:** mm.
- **Clevis fins:** y = 130.0–133.0 and 153.5–156.5; fin tip x = 52.7; web back face x = 72.77;
  tab undersides z = 20.0 and 125.0. All in the original print frame.
- **Funnel print orientation:** "down" vector (−0.966, 0, −0.259) in the original frame.

## 8. Open items and options

1. **Funnel split** (not done, needs team approval). Splitting the funnel into a trough and a
   hood would make it print almost without support. It's also the only way to print it on an
   **A1 mini**. It changes the assembly (bolts or heat-set inserts at the joint).
2. **Faster print** (optional). Go back to 2 wall loops on the chute and clip: saves ~25 g and
   about 1 h. The walls end up partly hollow, as in the original print.
3. **Original CAD.** Ask the team to make the same changes in their CAD (gussets, and export the
   funnel lying on its side wall) for exact flat faces instead of 0.2 mm layer steps.
4. **Not yet confirmed:** gusset clearance with the mounting hardware, and connector fit, after
   the first print.
