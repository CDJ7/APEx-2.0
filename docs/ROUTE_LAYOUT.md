# APEx 2.0 — Main path, zones and routing in Room 101

**Stage:** Learning-Based Navigation / real-room navigation. **Status: checkpoint 1 - DRAFT,
waiting for the team's answers (§6).** No navigation code is written until the team approves
this page.

The team drew the robot's main path and the stations on the real Room 101 map
(`docs/maps/apex_layout_drawn.png`). This page records how that drawing became a route graph,
zones and stop poses, every measurement behind them, and what is still to decide. It is also
the plan for the later parts (default routing, 20 cm stop policy, OAK-D vision, rerouting,
simulation tests).

| | |
|---|---|
| ![as drawn](maps/apex_layout_drawn.png) | ![cleaned](../ros2_ws/src/apex_bringup/maps/apex_lab/apex_lab_labeled.png) |
| as drawn by the team | cleaned: straight path, zones, stop poses (arrows) |

Full-size side by side: [`maps/apex_layout_drawn_side_by_side.png`](maps/apex_layout_drawn_side_by_side.png) ·
drawing over the cleaned path: [`maps/apex_layout_drawn_overlay.png`](maps/apex_layout_drawn_overlay.png).

---

## 1. Files

| File | What | Edited by |
|---|---|---|
| `docs/maps/apex_layout_drawn.png` | the team's hand drawing on the merged-map figure | team |
| `docs/maps/apex_layout_drawn_measured.json` | the drawing registered to the map; every colour stroke in room coordinates | generated (`route_layout --drawing`) |
| `ros2_ws/src/apex_bringup/maps/apex_lab/route_graph.yaml` | **the main path**: nodes, straight edges with ids (`bottom`, `right_n`, `s2_spur`, …), `kind: loop|spur`, robot radius / stop distance / mask settings | by hand, reviewed with the team |
| `…/maps/apex_lab/zones.yaml` | drop-off, stations 1-3, dock: drawn station area, robot standing polygon, approach pose, stop pose | by hand, reviewed with the team |
| `…/maps/apex_lab/preferred_path_mask.{pgm,yaml}` | Nav2 costmap filter mask: free along the path, up to 35 % of lethal off it | generated |
| `…/maps/apex_lab/route_report.json` | clearance per edge and pose | generated |
| `…/maps/apex_lab/apex_lab_labeled.png` | for people (docs, station GUI) - navigation never reads it | generated |
| `…/maps/apex_lab/preferred_path_mask_preview.png` | what the mask costs, in colour | generated |
| `apex_bringup/route_layout.py` | the tool: `ros2 run apex_bringup route_layout [--drawing <png>] [--check]` | code |
| `ros2_ws/tests/test_route_layout.py` | graph connected, loop is one cycle, every edge and pose on free floor with clearance, stop poses ≥ 20 cm from the station, mask never lethal, generated files fresh, drawing registration | code |

**The existing map is never modified.** Everything is in the frame of the map the robot
localises on - `apex_mapping/Connor_Room101/maps/room101_merged.yaml` (the 96 %-seen map from
the dock-anchored run 20261127_1717): the **room frame**, origin at the floor's lower-left corner,
x along the long wall, metres, 0.05 m/pixel, 413 × 219 pixels, origin (−0.5, −0.5). The route
graph, zones and mask are separate layers on top.

After editing `route_graph.yaml` or `zones.yaml`:

```bash
ros2 run apex_bringup route_layout          # or: python3 ros2_ws/src/apex_bringup/apex_bringup/route_layout.py
python3 -m pytest ros2_ws/tests/test_route_layout.py -q
```

## 2. How the drawing was read

1. **Registration.** The drawing is a screenshot of the merged-map figure (matplotlib, axes
   extent = map extent). The plot frame was found at pixels x 74.5-1258.5, y 72.5-700.5
   (57.34 px per metre, the same in x and y), then shifted by (−1, −1) px for the best fit.
   **94.5 % of the dark pixels in the screenshot land on walls / objects of the map** - the
   drawing and the map line up to about 2 cm (one screenshot pixel = 1.7 cm; a map cell is 5 cm).
   The terminal icon at (5.2, 4.1) is grey, not one of the colours, and is ignored.
2. **Strokes** (room frame, m - `apex_layout_drawn_measured.json`):

   | Colour | Meaning | x | y | centre |
   |---|---|---|---|---|
   | cyan | main path | 8.51-18.71 | 1.25-7.09 | - |
   | blue | Station 1 | 8.12-9.40 | 0.55-0.85 | (8.76, 0.70) |
   | red | Station 2 | 12.66-14.11 | 6.69-7.02 | (13.37, 6.88) |
   | magenta | Station 3 | 18.97-19.27 | 6.55-7.34 | (19.11, 6.95) |
   | green | drop-off / receive | 16.88-17.35 | 3.10-3.50 | (17.11, 3.29) |

   Cyan centre lines (median of the stroke): bottom edge y 2.26 · left edge x 9.50 · top edge
   y 5.30 at the west end rising to 5.52 at the east end · right edge x 17.84 (y 2.26-7.09) ·
   Station 2 spur x 13.34 up to y 6.54 · Station 3 spur y 6.95 out to x 18.71 · Station 1 spur
   x 8.68 down to y 1.25 (the bottom edge runs on west to x 8.51 to reach it).
3. **Your reading vs the measurement:** all within 0.1 m, except the **left edge clearance**:
   the left island block's west face is at x 10.08 (not 10.0), so the drawn left edge (x 9.50)
   has **0.55 m** to it, not 0.4 m. That is still only 0.16 m more than the 0.39 m the stop rule
   needs (radius 0.19 + 0.20), so it would run in the slowdown zone - the proposal to move it
   west stands (§3, Q3).
4. **Island blocks** (from the map): west block x 10.08-12.05, middle block x 12.3-14.38, east
   block x 14.62-17.28 (with clutter at its east end), all y ≈ 3.03-4.53.
5. **The blue circle icon** at (19.1, 2.5) is the dock marker of the merged-map figure: the
   team's dock pose is room (19.03, 2.49), yaw −11.45° (`Connor_Room101/blueprint/room101_dock.yaml`).
   So it is the **dock**, not the robot.

## 3. The cleaned layout (draft)

Straightened into axis-parallel segments with square corners. Moves from the drawing:

| Segment | Drawn | Cleaned | Move | Why |
|---|---|---|---|---|
| left edge | x 9.50 | **x 9.00** | 0.50 m west | proposed by the team for clearance - **needs your OK (> 0.3 m)** |
| top edge | y 5.30-5.52 (sloped) | y 5.50 | ≤ 0.20 m | straight; the free space between the island (top 4.53) and the bench row (≈ 6.55) is centred at ≈ 5.54 |
| right edge | x 17.84 | x 17.80 | 0.04 m | centred between the island's east end (17.28) and the objects on the east wall (18.32) |
| bottom edge | y 2.26 | y 2.26 | 0 | kept as drawn. The free space below the island is centred at ≈ 1.8 (0.46 m lower) - not moved, it needs your OK and the drawn line already has 0.75 m clearance |
| spurs | ends at 1.25 / 6.54 / 18.71 | stop poses at 1.30 / 6.25 / 18.55 | ≤ 0.29 m | stop poses keep the robot's body ≥ 0.20 m from the drawn station mark |
| dock spur | not drawn | DOCK_J (17.80, 2.61) → staging (18.44, 2.61) | - | **proposal** - the robot has to get to its dock |

### Route graph (room frame, m)

```
        S2_A (13.34,5.85)           S3_J (17.80,6.95) ── S3_A (18.15,6.95) → Station 3 stop (18.55,6.95, 0°)
          │ s2_spur                   │ s3_up
TL (9.00,5.50) ── top_w ── S2_J (13.34,5.50) ── top_e ── TR (17.80,5.50)
  │                                                         │ right_n
  │ left                                                 DROP_J (17.80,3.30)  ← drop-off stop (90°)
  │                                                         │ right_m
  │                                                       DOCK_J (17.80,2.61) ── dock_spur ── DOCK_A (18.44,2.61) → dock
  │                                                         │ right_s
BL (9.00,2.26) ───────────── bottom ─────────────────── BR (17.80,2.26)
  │ s1_link
S1_J (8.68,2.26) ── s1_spur ── S1_A (8.68,1.70) → Station 1 stop (8.68,1.30, −90°)
```

Loop edges (one cycle round the island): `bottom`, `right_s`, `right_m`, `right_n`, `top_e`,
`top_w`, `left`. Spurs (dead ends): `s1_link`+`s1_spur`, `s2_spur`, `s3_up`+`s3_spur`, `dock_spur`.

### Zones

| Zone | Drawn mark (station area) | Approach | Stop | Facing |
|---|---|---|---|---|
| Drop-off (green) | x 16.90-17.35, y 3.10-3.50 - overlaps the east end of the east block | on the loop, (17.80, 3.30) | (17.80, 3.30) | 90° along the lane **[Q2]** |
| Station 1 (blue) | x 8.10-9.40, y 0.55-0.85 (bottom wall) | (8.68, 1.70) | (8.68, 1.30) | −90° (the station) |
| Station 2 (red) | x 12.65-14.10, y 6.70-7.00 (bench row) | (13.34, 5.85) | (13.34, 6.25) | 90° (the station) |
| Station 3 (magenta) | x 18.95-19.25, y 6.55-7.35 (east wall) | (18.15, 6.95) | (18.55, 6.95) | 0° (the station) |
| Dock | room101_dock.yaml | staging (18.44, 2.61) | (19.03, 2.49) | −11.45° (Create 3 docks itself) |

Each zone's `polygon` (in `zones.yaml`) is a 0.70 × 0.70 m square round the stop pose - the
robot (Ø 0.38 m) with 0.16 m margin each side.

## 4. Clearance report

Clearance = distance from the path centre line to the nearest occupied map cell. The stop rule
needs **0.39 m** (Nav2 footprint radius 0.19 m + 0.20 m stop distance) or the robot would stop on
its own path; **0.49 m** is called comfortable (+0.10 m margin). `route_report.json` has the
details (point of minimum clearance, nearest obstacle, clearance to unseen floor).

| Edge | Length | Clearance | Status | Tightest at | Against |
|---|---|---|---|---|---|
| bottom | 8.80 m | 0.75 m | ok | (10.65, 2.26) | west block, south face |
| right_s | 0.35 m | 1.08 m | ok | (17.80, 2.61) | objects on the east wall |
| right_m | 0.69 m | 0.63 m | ok | (17.80, 3.25) | objects on the east wall (18.38, 3.58) |
| **right_n** | 2.20 m | **0.50 m** | ok - **tightest edge** | (17.80, 3.88) | objects on the east wall (18.32, 3.88); island east end 0.52 m the other side |
| top_e | 4.46 m | 0.94 m | ok | (17.80, 5.50) | east-wall objects |
| top_w | 4.34 m | 1.25 m | ok | (11.69, 5.50) | bench row |
| left (x 9.00) | 3.24 m | 1.05 m | ok | (9.00, 3.88) | west block (10.08) |
| *left as drawn (x 9.50)* | *3.15 m* | *0.55 m* | *ok, but in the slowdown zone* | *(9.50, 3.86)* | *west block* |
| s1_link / s1_spur | 0.32 / 0.56 m | 1.25 m | ok | | |
| s2_spur | 0.35 m | 1.30 m | ok | | |
| s3_up / s3_spur | 1.45 / 0.35 m | 0.78 m | ok | (17.80, 6.95) | object at (17.12, 7.33) |
| dock_spur | 0.64 m | 0.81 m | ok | | |

| Pose | Clearance | Note |
|---|---|---|
| drop-off stop (17.80, 3.30) | 0.63 m to the map; **0.26 m** from the robot's body to the drawn green mark | if the drop-off is a conveyor end the robot must get closer than 20 cm - see Q2 |
| Station 1 / 2 / 3 stop | 1.00 / 0.86 / 0.72 m to the map | ≥ 0.20 m from the robot's body to the drawn station mark (tested) |
| dock staging | 0.81 m | |
| dock | 0.21 m | the robot touches the dock - the Create 3 docks itself; the stop rule must not block docking (Part 3) |

**Tightest spots:** the right edge north of the drop-off (0.50 m each side), then the
drop-off stop itself. With a 0.35 m inflation radius the planner still fits there (it needs
0.19 m for the footprint); the Part 3 tuning must keep the stop zone from triggering on a
robot that is centred in this gap.

## 5. Preferred-path mask

`preferred_path_mask.yaml` is a Nav2 **KeepoutFilter** mask on the same grid as the map:
0 extra cost within 0.30 m of a path edge, rising over 0.60 m to **35 % of lethal** (cost 89 of
254) everywhere else. Never lethal, so the planner can leave the path for a detour but prefers
it. Checked in the Nav2 Jazzy source: map_server's scale mode turns a grey p into occupancy
100·(255−p)/255 (with `free_thresh 0`, `occupied_thresh 1`), `CostmapFilter::getMaskCost` turns
occupancy o into cost o·254/100, and `KeepoutFilter` writes it wherever it is higher than the
existing cost.

![mask](../ros2_ws/src/apex_bringup/maps/apex_lab/preferred_path_mask_preview.png)

## 6. Questions for the team (checkpoint 1)

1. **FlexBase:** which island block is the FlexBase cell - west (x 10.1-12.1), middle
   (12.3-14.4) or east (14.6-17.3)? The FlexBase 6 ft is 1.83 × 1.02 m; the blocks measure about
   2.0 × 1.5 m in the map (the guarding + clutter). Its keepout zone goes round that block.
2. **Drop-off (green):** (a) is it where the parts are **loaded onto the robot** as well as where
   damaged parts are dropped? (b) **Conveyor or gravity chute?** The current design
   (`TRANSFER_AND_RETURN.md`, decided 2026-11-19) is KUKA → gravity chute → funnel → tray, and
   damaged parts tilted off into a separate return bin. The drawing has one zone for receiving
   and damaged parts, and the task says "conveyor". (c) The stop pose: (17.80, 3.30) facing
   north along the lane (proposed), or facing west toward the island? If the tray has to go
   under a conveyor end / funnel, the robot's body will be closer than 20 cm to it - the stop
   rule then needs a precise-docking exception there (an `opennav_docking` final approach with
   the collision monitor's stop zone reduced only for that pose). That is a safety change, so it
   is your call **⚠ RA**.
3. **Left edge:** move it from x 9.50 to **x 9.00** (0.50 m west, clearance 0.55 → 1.05 m)?
4. **Bottom edge:** keep it at y 2.26 as drawn (0.75 m clearance), or centre it at y ≈ 1.8?
5. **Dock:** OK to add the dock spur from the right edge (DOCK_J (17.80, 2.61) → staging
   (18.44, 2.61)) - it is not in the drawing?
6. **Station stop poses:** stop 0.20 m (+ robot radius) short of the drawn mark, facing it
   (S1 (8.68, 1.30) facing south, S2 (13.34, 6.25) facing north, S3 (18.55, 6.95) facing east) - or
   do the stations need the robot side-on (worker reaches the tray from the side)?
7. **Station names:** "Station 1/2/3" replace "station A/B" everywhere (configs, orchestrator,
   station HMI, REST API, database)? Is the drop-off also where the operator receives parts at
   the cell, i.e. "receive" = the old transfer + return combined?

## 7. What changes after approval (plan for Parts 2-5)

* **Three stations + drop-off everywhere:** `zones.yaml` becomes the source of poses for the
  orchestrator (replacing `lab.yaml` poses `station_a/b`, `transfer`, `return_drop`, `dock`),
  the station HMI (order destinations, map), the REST API and the docs. `lab.yaml`'s
  FlexBase island model is re-anchored on the block from Q1 (`room.flexbase_in_room`).
* **Part 2 - default routing:** Nav2's **Route Server (`nav2_route`) is in Jazzy** - checked in
  the Nav2 `jazzy` branch (version 1.3.14, Nov 2026): it reads a **GeoJSON** route graph, scores
  edges with plugins (distance, blocked / penalised edges at run time), can re-route on a
  blockage and runs operations on nodes / edges. Plan: export `route_graph.yaml` +
  `zones.yaml` to GeoJSON (generated, never edited by hand), run the Route Server next to Nav2,
  ask it for the route to a zone's approach node, follow it, then drive to the stop pose. First
  step on the laptop: `apt-cache policy ros-jazzy-nav2-route` (the binary must be in the apt
  release, not only in the source branch). Fallback if it is not: A* over the same graph in the
  orchestrator, sent with `navigateThroughPoses` / TurtleBot4Navigator - the graph file stays
  the same either way.
* **Part 3 - 20 cm stop:** Nav2 Collision Monitor (footprint + 0.20 m stop polygon, slowdown
  polygon, RPLIDAR + OAK-D depth sources), every limit in YAML; blind-spot analysis (RPLIDAR
  A1M8 minimum range 0.15 m, scan plane height, what the depth camera / bumper / cliff and IR
  sensors cover).
* **Part 4 - vision:** person / moving / static classification with an on-camera DepthAI model,
  fused with lidar tracks, published on a ROS topic; people → stop and wait, never reroute;
  static objects → wait (10 s) then mark the edge blocked.
* **Part 5 - rerouting:** blocked edges, graph replan, off-path detours using the mask, clean
  fault when nothing is left, expiry / operator clearing, reroute log, blocked edges on the GUI map.
* **Tests:** the seven Gazebo scenarios, with pictures / videos added to this page at
  checkpoint 2.
