# APEx 2.0 — Room 101: main path, stations, routing, stopping and rerouting

**Stage:** Learning-Based Navigation / real-room navigation (team brief of 2026-11-29: "Annotated lab
map, main path, and obstacle / rerouting policies").

**Status (2026-11-30)**

| Part | What | Status |
|---|---|---|
| 1 | Map cleanup + annotation: route graph, zones, stop poses, preferred-path mask, labeled map | ✅ **approved at checkpoint 1** (team answers in §2) |
| 2 | Default routing on the main path, three stations + drop-off + dock everywhere | ✅ built + tested headless (orchestrator, station HMI, REST, launch files) |
| 3 | 20 cm stop policy (Collision Monitor, lidar + OAK-D depth), slowdown zone, inflation | ⚙️ **configured** (`nav2_room101.yaml`), checked by tests and in the headless sim; **not run with Nav2 yet** |
| 4 | Vision: person / moving / static classification on the OAK-D | ⏳ not started (needs DepthAI on the robot); headless "person crosses" scenario only checks stop-and-wait |
| 5 | Rerouting: blocked edges, replan, clean fault, expiry, log, GUI | ✅ graph replan / fault / expiry / log / GUI built. ⏳ off-path detour with the mask, operator "clear edge" button |
| — | 7 Gazebo scenarios (checkpoint 2) | ✅ **7/7 pass headless** (8/8 with `damaged_return`, 2026-12-25); **Gazebo + Nav2 + Collision Monitor runs pass** for normal, blocked top / bottom / both / spur, person, stop distance (2026-11-30, §8) - real robot next ([`ROBOT_TEST_PLAN.md`](ROBOT_TEST_PLAN.md)) |

Everything below is in the frame of the map the robot localises on - the team's merged Room 101
map `apex_mapping/Connor_Room101/maps/room101_merged.yaml` (**room frame**: origin at the floor's
lower-left corner, x along the long wall, metres, 0.05 m/pixel, 413 × 219 px, origin (−0.5, −0.5)).
**That map is never modified** - every new thing is a separate layer on top of it.

---

## 1. The drawing and the result

| | |
|---|---|
| ![as drawn](maps/apex_layout_drawn.png) | ![cleaned](../ros2_ws/src/apex_bringup/maps/apex_lab/apex_lab_labeled.png) |
| the team's drawing (cyan path, green drop-off, blue / red / magenta stations, dock circle) | cleaned: straight path with edge ids, zones, stop poses (arrows), FlexBase keepout (hatched) |

Drawing on top of the cleaned path: [`maps/apex_layout_drawn_overlay.png`](maps/apex_layout_drawn_overlay.png) ·
side by side: [`maps/apex_layout_drawn_side_by_side.png`](maps/apex_layout_drawn_side_by_side.png) ·
mask: [`preferred_path_mask_preview.png`](../ros2_ws/src/apex_bringup/maps/apex_lab/preferred_path_mask_preview.png).

### How the drawing was read (`route_layout --drawing`)

* The drawing is a screenshot of the merged-map figure. The plot frame was found at pixels
  x 74.5–1258.5, y 72.5–700.5 (**57.34 px/m**), shifted (−1, −1) px for the best fit: **94.5 %** of
  the screenshot's dark pixels land on walls / objects of the map → the drawing lines up to ~2 cm.
* Strokes (room frame, m; `docs/maps/apex_layout_drawn_measured.json`):

  | Colour | Meaning | x | y | centre |
  |---|---|---|---|---|
  | cyan | main path | 8.51–18.71 | 1.25–7.09 | – |
  | blue | Station 1 | 8.12–9.40 | 0.55–0.85 | (8.76, 0.70) |
  | red | Station 2 | 12.66–14.11 | 6.69–7.02 | (13.37, 6.88) |
  | magenta | Station 3 | 18.97–19.27 | 6.55–7.34 | (19.11, 6.95) |
  | green | drop-off | 16.88–17.35 | 3.10–3.50 | (17.11, 3.29) |

* Island blocks in the map: west x 10.08–12.05, middle 12.3–14.38, **east (FlexBase) 14.80–16.80
  × 3.10–4.25** (with clutter to 17.28 at its north-east end).
* The blue circle at (19.1, 2.5) is the dock marker: the measured dock pose is (19.00, 2.31, −5.4°) (re-measured on the real robot 2026-12-01; was (19.03, 2.49, −11.45°))
  (`Connor_Room101/blueprint/room101_dock.yaml`).

## 2. Team decisions (checkpoint 1, 2026-11-29)

| Question | Answer | Where it went |
|---|---|---|
| Which block is the FlexBase? | **The east block, left of the drop-off** | `lab.yaml` `room.flexbase_in_room: [15.80, 3.68, 0]` (centre of the block in the map, [TBD: tape-check]); keepout polygon in `route_graph.yaml` |
| Drop-off zone | **Loads parts onto the TurtleBot from the gravity chute.** The robot may face any direction as long as it is lined up with the drop zone - **exact line-up to be specified later** | `zones.yaml` `dropoff`: stop pose on the lane beside the mark (17.80, 3.30) until then; zone = mark + lane |
| Dock | **The circle on the right wall.** Whenever no delivery is in progress, or the battery is low, the robot goes there and **must be charging** | `zones.yaml` `dock`; job machine: idle → dock, `CHARGE_CHECK` after every docking (§4) |
| Arrival at a station | The robot only has to get **in or partly in** the zone (depending on what stands in it) and **wait a little** - no laptops at the stations yet | zone polygons; `in_zone` arrival; `receipt_mode: auto`, **`receipt_auto_s: 15`** |
| Left edge (drawn x 9.50, 0.55 m from the block) | **Move to x 9.00** (1.05 m clearance) | `route_graph.yaml` |
| Wait time at a station | **15 s** | `job_timeouts.yaml` |
| Damaged parts | **A separate bin spot**, marked later; **until then back to the drop-off** (team 2026-12-25) | `return_spot: dropoff` in `zones.yaml` → the robot brings damaged parts to the drop-off and waits (`AWAIT_RETURN_CONFIRM`, tray flat) until the operator has taken them off and confirmed the count; then it docks. Bin spot marked → add a zone, set `return_spot` to it. `return_spot: none` = taken off at the station (old behaviour). ⚠ RA-25 |
| Simulation | Walls may be edited, the **map's dimensions must not change**; sim names should reflect the new map | Gazebo world `apex_room101` built from the map (same size / origin) |
| Bottom edge | kept at y 2.26 as drawn (0.75 m clearance) | `route_graph.yaml` |

## 3. The layout (files and numbers)

### Files (`ros2_ws/src/apex_bringup/maps/apex_lab/`)

| File | What | Edited by |
|---|---|---|
| `route_graph.yaml` | nodes, straight edges with ids (`kind: loop` / `spur`), robot radius 0.19, stop distance 0.20, mask settings, **FlexBase keepout polygon** | hand, reviewed by the team |
| `zones.yaml` | drop-off, Station 1-3, dock: drawn station area, standing polygon, approach + stop pose | hand, reviewed by the team |
| `scenarios.yaml` | test obstacles (room frame) and which are present in each scenario | hand |
| `preferred_path_mask.{pgm,yaml}` | Nav2 KeepoutFilter mask: 0 on the path → 35 % of lethal off it; FlexBase keepout lethal | `route_layout` |
| `route_report.json` | clearance per edge / pose | `route_layout` |
| `apex_lab_labeled.png`, `preferred_path_mask_preview.png` | pictures for people / the station GUI | `route_layout` |

Code: `apex_bringup/route_layout.py` (drawing measurement, clearance, mask, pictures),
`apex_bringup/site.py` (loads graph + zones; zone arrival; pure Python),
`apex_orchestrator/graph_router.py`, `apex_orchestrator/site_setup.py`,
`apex_bringup/generate_site.py` (Gazebo worlds), `apex_orchestrator/demo_site.py` (headless scenarios).

### Route graph (room frame, m)

```
        S2_A (13.34,5.85)           S3_J (17.80,6.95) ── S3_A (18.15,6.95) → Station 3 stop (18.55,6.95, 0°)
          │ s2_spur                   │ s3_up
TL (9.00,5.50) ── top_w ── S2_J (13.34,5.50) ── top_e ── TR (17.80,5.50)
  │                                                         │ right_n
  │ left                [FlexBase keepout 14.50-16.85 x 2.80-4.55]   DROP_J (17.80,3.30) ← drop-off stop (90°)
  │                                                         │ right_m
  │                                                       DOCK_J (17.80,2.61) ── dock_spur ── DOCK_A (18.40,2.37) → dock (19.00,2.31,−5.4°)
  │                                                         │ right_s
BL (9.00,2.26) ───────────── bottom ─────────────────── BR (17.80,2.26)
  │ s1_link
S1_J (8.68,2.26) ── s1_spur ── S1_A (8.68,1.70) → Station 1 stop (8.68,1.30, −90°)
```

### Clearance (`route_report.json`)

Need **0.39 m** from the path centre line to anything (robot radius 0.19 + stop distance 0.20),
0.49 m comfortable. No edge fails.

| Edge | Length | Clearance | | Edge | Length | Clearance |
|---|---|---|---|---|---|---|
| bottom | 8.80 m | 0.75 m | | left (x 9.00) | 3.24 m | 1.05 m |
| right_s | 0.35 m | 1.08 m | | s1_link / s1_spur | 0.32 / 0.56 m | 1.25 m |
| right_m | 0.69 m | 0.63 m | | s2_spur | 0.35 m | 1.30 m |
| **right_n** | 2.20 m | **0.50 m (tightest)** | | s3_up / s3_spur | 1.45 / 0.35 m | 0.78 m |
| top_e | 4.46 m | 0.94 m | | dock_spur | 0.64 m | 0.81 m |
| top_w | 4.34 m | 1.25 m | | | | |

Stop poses: Station 1 / 2 / 3 keep the robot's body ≥ 0.20 m from the drawn station mark (tested);
the drop-off stop is 0.26 m from the green mark - the final line-up under the chute will be closer
than 20 cm and needs a docking-style exception there (**⚠ RA**, team decision when the drop zone is
specified).

### Preferred-path mask

Nav2 **KeepoutFilter**, same grid as the map: no extra cost within 0.30 m of a path edge, rising
over 0.60 m to **35 % of lethal** (cost 89 / 254) elsewhere - never lethal, so the planner can leave
the path for a detour - and the **FlexBase keepout polygon lethal**. Checked against the Nav2 Jazzy
source: map_server scale mode turns grey p into occupancy 100·(255−p)/255 (`free_thresh 0`,
`occupied_thresh 1`), `CostmapFilter::getMaskCost` maps occupancy o to cost o·254/100, KeepoutFilter
writes it where higher than the existing cost.

## 4. Default routing and the job (Part 2)

* **Router:** `GraphRouter` (A* / Dijkstra over `route_graph.yaml`). The robot joins the graph at the
  nearest point of the nearest edge; the goal hangs on its zone's approach node; the shortest path over
  unblocked edges wins (= the **shorter way round the island**); the second candidate is the best path
  avoiding the first one's loop edges (= the other way round). Waypoints go to Nav2 as
  `navigateThroughPoses` via TurtleBot4Navigator (`nav2_adapter.py`), then the stop pose.
* **Nav2 Route Server:** `nav2_route` **is in Jazzy** (1.3.14 in the `jazzy` branch, also in the
  RoboStack Jazzy packages); it reads GeoJSON graphs. Our own router was chosen for now because it is
  testable without ROS, shares one code path with the station's built-in simulation, and the job
  machine needs edge-level blocking + clean faults anyway. Moving to the Route Server later only
  needs a GeoJSON export of the same `route_graph.yaml`.
* **Poses come from `zones.yaml`, never from code.** Aliases for the job machine: `transfer` /
  `transfer_staging` = drop-off stop / approach, `dock` = dock staging (the base docks itself from
  there), `return_drop` = the zone named by `return_spot` (default: a `return_bin` zone if there is one, else the
  drop-off; `none` = no return trip). The tilting tray is only used when the return spot is a `return_bin`
  zone - at the drop-off the return is always manual (`SiteSetup.return_is_bin`, `JobMachine(return_bin=)`).
* **The job** (`job_machine.py`, unchanged steps + two new ones):
  undock → drop-off (gravity chute loads, PLC handshake mode D) → station (shorter way) → **arrived when
  the footprint is in / partly in the zone** (also when Nav2 stopped short because of objects in it) →
  wait **15 s** (`receipt_mode: auto`) → booked as delivered → next job or **dock → `CHARGE_CHECK`**:
  the battery must report charging within `charge_check` (30 s), else re-dock (`dock_retries` 2), then
  fault `NOT_CHARGING`. Idle and off the dock for `idle_dock_s` (5 s), or battery below
  `battery_dock_pct` → back to the dock.
* **Three stations everywhere:** station HMI destinations Station 1 / 2 / 3 (`station.yaml`), REST
  `/api/destinations`, orchestrator `site:=room101` (default), `demo_client`, launch files.
  `site:=lab` keeps the original lab.yaml loop (stations A / B, tilt-tray return) for the RL environment
  and the old demos.

## 5. Stopping 20 cm from objects (Part 3)

`ros2_ws/src/apex_bringup/config/nav2_room101.yaml` (merged on top of TurtleBot 4's `nav2.yaml` by
`sim.launch.py` / `robot.launch.py` when `site:=room101`):

| Polygon | Shape | Action | Value |
|---|---|---|---|
| `StopZone` | velocity polygon (shape follows the commanded velocity) | stop | **forward**: box **0.39 m ahead** = footprint 0.19 + **0.20**, 0.25 m each side; **backward**: the same box behind; **turning in place** (\|vx\| ≤ 0.02 m/s): octagon 0.25 m (body + 6 cm). Tests: 0.39 = `robot_radius + stop_distance` in `route_graph.yaml`, and every velocity matches exactly one shape (Nav2 keeps the last shape on a gap). **⚠ RA-23** |
| `SlowZone` | circle | slowdown | radius 0.60 m, 40 % speed - **[PROPOSED, team to confirm]** |
| `FootprintApproach` | footprint | approach | TurtleBot 4 default, kept |

Sources: `scan` (RPLIDAR, 0.15–2.0 m height filter) and `depth` (OAK-D point cloud,
`oakd/rgb/preview/depth/points` in simulation; the real robot's DepthAI topic **[CONFIRM]**), 0.03–0.40 m.
Inflation 0.35 m (`cost_scaling_factor` 4): the planner still fits the 0.50 m gaps on the right edge.

**Why direction-aware (team decision 2026-11-30).** The first version was a 0.39 m circle. In Gazebo the
robot drives the 1.10 m wide `right_n` corridor about 0.42 m from the island; once anything (the island
itself after a small drift, a person beside it) came inside the circle, the stop also blocked turning and
backing up, so Nav2's recoveries could not free it and the robot stood there until the job timed out
(`blocked_top`, `person`). Inflation 0.55 m to keep it centred was tried and made other legs fail
(dock spur unplannable, `top_w` / `left` timeouts) and was reverted. With the velocity polygon the robot
still stops 20 cm short of anything **in its direction of travel**, but may turn on the spot and back
away. What it gives up: an object that comes within 0.20 m **beside** a robot driving straight no
longer stops it (side box edge 0.06 m from the body) - the Create 3 bumper is what stays underneath
(⚠ RA-23).

**Blind spots** (to check on the robot - **⚠ RA**):

| Gap | Why | Covered by |
|---|---|---|
| Objects lower than the lidar plane (≈ 0.19 m above the floor on the TurtleBot 4 standard - shell 3 cm + lidar 9.9 cm above the Create 3 body, `turtlebot4_description`) | the scan is a single plane | OAK-D depth (forward ~70° only) + Create 3 **bumper** |
| Objects closer than the RPLIDAR A1M8 minimum range (0.15 m from the lidar ≈ 0 m from the body at the front, the lidar sits near the centre) | min range | the stop zone acts earlier (0.39 m); bumper |
| Behind and beside the robot below the lidar | camera faces forward | bumper, IR cliff sensors (drops only), slow reverse speed |
| Glass, black / shiny surfaces | lidar + stereo depth both struggle | CAD walls in the map (glass is solid there), bumper |
| Table tops / overhangs above the robot | lidar plane under them | depth (up to 0.40 m), map |

Docking: the Create 3 docks itself (action on the base); the stop zone would otherwise block the last
centimetres - check that the dock action does not go through the Collision Monitor on the real robot.

Headless check (`demo_site`): the kinematic robot stops **0.203–0.216 m** from the obstacle in every
scenario (rule 0.20 m + at most one 0.1 s step at 0.31 m/s).

## 6. Rerouting (Part 5) and what is still open

* **Blocked edge:** no progress for 20 s (`progress_checker`/kinematic `blocked_timeout_s`) or a Nav2
  failure → the edge just ahead of the robot is **blocked for `blocked_ttl_s`** (120 s,
  `job_timeouts.yaml` `router:`) → replan over the remaining edges (the other way round the island). If
  the robot stands on the blocked edge it leaves it away from the obstacle.
* **Nothing left** (both sides, or a spur - spurs are dead ends) → clean fault **`NAV_BLOCKED`**, the
  parts stay on the robot, the GUI shows the fault and the **blocked edges in red** on the Room 101 map;
  operator Reset → Resume retries.
* **Expiry:** blocked edges expire after `blocked_ttl_s`.
* **Log:** every `route`, `direction_blocked` (with the blocked edge ids), `rerouting`,
  `arrived_in_zone`, `receipt_auto`, `charging`, `redock` event is in the station's job-event log.
* **Not yet:** the off-path detour through free space with the preferred-path mask (Part 5 step 3),
  an operator "clear blocked edge" button, the vision-based person / static decision (Part 4: today any
  obstacle that stays > 20 s blocks the edge; a person who walks on is just waited for). A spur blocked
  next to its junction is attributed to the loop edge in front of the robot - the result (fault) is the
  same.

## 7. Simulation results (headless, checkpoint-2 scenarios)

`python3 -m apex_orchestrator.demo_site --video docs/sim` - real job machine, real PLC client + cell
simulator (mode D), real route graph + zones, **kinematic robot** (follows the waypoints at 0.31 m/s,
stops 0.20 m from obstacles, BLOCKED after 20 s). Not Nav2, not Gazebo physics. Results:
[`sim/results.json`](sim/results.json).

| # | Scenario | Result | Sim time | Notes |
|---|---|---|---|---|
| 1 | normal: Station 1, 2, 3 | ✅ 3 delivered, 3 auto receipts, docked + charging | 258 s | routes: drop-off via right; S1 via bottom; S2 via top; S3 via right |
| 2a | top edge blocked → Station 2 | ✅ rerouted round the bottom; stopped 0.216 m from the barrier | 213 s | blocked `top_e` |
| 2b | bottom edge blocked → Station 1 | ✅ rerouted round the top; stopped 0.210 m | 214 s | blocked `bottom` |
| 3 | both blocked → Station 2 | ✅ clean `NAV_BLOCKED` fault, blocked `top_e` + `bottom` shown | 110 s | off-path detour not built yet |
| 4 | Station 2 spur blocked | ✅ clean `NAV_BLOCKED` fault | 159 s | blocked attributed to `top_e`, `top_w` (§6) |
| 5 | person crosses the right edge | ✅ stopped 0.215 m, waited, continued, **no reroute** | 86 s | moving box, no vision yet |
| 6 | wall across the bottom edge | ✅ **stopped 0.203 m** from it, rerouted | 193 s | measured stop distance |
| 7 | everything blocked | = 3 | | |

| Normal run | Top edge blocked |
|---|---|
| ![normal](sim/normal.gif) | ![blocked top](sim/blocked_top.gif) |
| **Both sides blocked → fault** | **Person crosses → stop, wait, go** |
| ![blocked both](sim/blocked_both.gif) | ![person](sim/person.gif) |
| **Stop 20 cm from a wall** | **Spur blocked → fault** |
| ![stop distance](sim/stop_distance.gif) | ![spur](sim/blocked_spur.gif) |

Bottom edge blocked: [`sim/blocked_bottom.gif`](sim/blocked_bottom.gif).

## 8. Gazebo + Nav2 results (2026-11-30)

Run in the cloud sandbox with a RoboStack ROS 2 Jazzy install (Gazebo Harmonic, TurtleBot 4 sim,
Nav2 1.3.13 with `nav2_room101.yaml`, AMCL on `room101_merged`, the APEx stack with the cell
simulator, `receipt_mode:=auto`) by `tools/run_gazebo_scenarios.py`; pictures by
`tools/render_gazebo_run.py`. The sandbox runs the simulation at ≈ 0.45 × real time, so the
sensor-rate checks were relaxed for the sim only (`tools/sim_sensor_rates.sh`) - **not** on the robot.
Pictures: [`sim/gazebo/`](sim/gazebo/) (robot = AMCL pose; stop labels = gap body → obstacle).

| Scenario | Result | Sim time | What happened |
|---|---|---|---|
| normal | ✅ 3 delivered, 3 auto receipts, docked, **charging confirmed** | 1050 s | the bottom edge was called "no progress" twice where the corridor is tight (expired, job went on) - watch for hesitation there on the real robot |
| blocked_top | ✅ delivered to Station 2 the other way round | 1011 s | blocked `top_e`, 20 m detour, leg limit 15 s/m |
| blocked_bottom | ✅ delivered to Station 1 the other way round | 790 s | stalled at the barrier, `bottom` blocked, turned back and went round the top |
| blocked_both | ✅ clean `NAV_BLOCKED` | 287 s | `top_e` + `right_n` blocked → no route → fault, robot stopped |
| blocked_spur | ✅ clean `NAV_BLOCKED` | 662 s | `s2_spur` blocked after trying both ways round |
| person | ✅ delivered, **no reroute** | 270 s | slowed / stopped for the person (closest 0.53 m), continued after it left |
| stop_distance | ✅ delivered after rerouting | 959 s | head-on approach: closest **0.23 m**; then Nav2 tried to slip past the box's end and came **0.165 m side-on** - outside the forward stop box, the RA-23 trade-off (§5) |

Fixes made because of these runs (all with tests): direction-aware StopZone (the circle latched in
`right_n`); leg timeout 15 s per metre of route (a 20 m detour was called blocked while driving);
reroute leaves a blocked edge the way the robot came in (it went back through the wall); a leg that
ends inside the station zone counts as arrived (timeout while Nav2 fine-tuned the pose); the initial
pose is re-sent every 2 s instead of flooding AMCL; a goal rejected during a cancel is re-sent.

Known sim limits: the blocking logic is conservative - an extra edge is sometimes marked for 60 s
(e.g. `s2_spur` during blocked_top); the job still finishes. Wall-clock times are ≈ 2.2 × the sim times.

| Normal | Top edge blocked | Stop distance |
|---|---|---|
| ![normal](sim/gazebo/normal.png) | ![blocked top](sim/gazebo/blocked_top.png) | ![stop distance](sim/gazebo/stop_distance.png) |
| **Person** | **Both blocked** | **Spur blocked** |
| ![person](sim/gazebo/person.png) | ![both](sim/gazebo/blocked_both.png) | ![spur](sim/gazebo/blocked_spur.png) |
| **Bottom edge blocked** | | |
| ![blocked bottom](sim/gazebo/blocked_bottom.png) | | |

Run them yourself (Ubuntu 24.04 + Jazzy):

```bash
cd ros2_ws && colcon build --symlink-install && source install/setup.bash
python3 ../tools/run_gazebo_scenarios.py normal blocked_top person --out /tmp/gz --timeout 2400   # headless runs + json
python3 ../tools/render_gazebo_run.py /tmp/gz/normal.json                                        # -> gif + png
ros2 launch apex_bringup sim.launch.py scenario:=blocked_top rviz:=true    # or by hand, with RViz
ros2 launch apex_bringup apex.launch.py receipt_mode:=auto                 # second terminal: APEx stack
(cd station && python3 -m apex_station.app --link ros)                     # third: orders to Station 1/2/3
```

World `worlds/apex_room101[_<scenario>].sdf` (`generate_site.py`): the map's walls and objects as
boxes, a FlexBase box, the chute + funnel (visual), zone patches, scenario obstacles; map frame =
world frame, so AMCL on `room101_merged.yaml` lines up 1:1.

## 9. Open items

1. Drop-off line-up under the chute (team will specify) → stop pose + the < 20 cm docking exception **⚠ RA**.
2. Return-bin spot (team will mark) → `return_bin` zone + `return_spot: <zone>`; until then damaged parts go
   back to the drop-off and the operator takes them off there (2026-12-25, ⚠ RA-25).
3. SlowZone size / ratio (proposed 0.60 m, 40 %).
4. OAK-D: DepthAI topic names on the real robot; person detector model + frame rate on the camera (Part 4).
5. Off-path detour with the mask; operator "clear edge" in the GUI (Part 5).
6. Tape-check the FlexBase centre (15.80, 3.68) and the dock pose.
7. ~~Run the scenarios in Gazebo + Nav2~~ done (§8) → **real-robot test** ([`ROBOT_TEST_PLAN.md`](ROBOT_TEST_PLAN.md)), measured stop gaps go into §5.
8. ⚠ RA-23: side clearance while passing an obstacle's end was 0.165 m in Gazebo - decide on the real robot whether the stop box needs to be wider than 0.25 m half-width.
