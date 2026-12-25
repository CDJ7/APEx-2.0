# apex_orchestrator

Runs APEx jobs: one order = one TurtleBot 4 trip from the FlexBase drop-off (gravity chute) to a
delivery station (and optionally back with damaged parts), then the next job or the dock, where the
robot must be charging.

**Sites** (`site_setup.py`, ROS parameter / launch argument `site`):

| Site | Map frame | Stations | Router | Used by |
|---|---|---|---|---|
| `room101` (**default**) | room frame of `Connor_Room101/maps/room101_merged.yaml` | Station 1, 2, 3 + drop-off + dock (`apex_bringup/maps/apex_lab/zones.yaml`) | `GraphRouter` on `route_graph.yaml` | orchestrator node, station HMI, `demo_site`, Gazebo `apex_room101` |
| `lab` | lab frame (FlexBase centre) | station A, B + transfer + return bin (`lab.yaml`) | `LoopRouter` | RL environment, old demos (`demo.py`), tilt-tray tests |

Full design, team decisions and results: [`docs/ROUTE_LAYOUT.md`](../../../docs/ROUTE_LAYOUT.md).

## Modules

| Module | ROS? | Role |
|---|---|---|
| `job_machine.py` | no | The state machine in `docs/JOB_STATE_MACHINE.md`. Talks to the world only through `NavPort` and `PlcPort`, so the same code runs on hardware, in Gazebo and headless. |
| `graph_router.py` | no | **Room 101:** shortest path over the route graph's unblocked edges (= the shorter way round the island); second candidate = the other way round. A failed leg blocks the **edge that holds the obstacle** (`block_at`, from the costmap) - or, without that, the edge ahead of the robot - for `blocked_ttl_s`; on a blocked edge the robot leaves away from the obstacle; no path left (both sides, or a spur) → `[]` → the job machine faults `NAV_BLOCKED`. |
| `router.py` | no | `site:=lab`: two-direction routing round the loop corridor. Shorter direction first; a blockage is remembered as a **point in the corridor** for `blocked_ttl_s`, so every later route to any goal avoids it. |
| `site_setup.py` | no | Builds router, poses (zones + aliases `transfer`, `transfer_staging`, `dock`, `return_drop`), zone-arrival test, dock pose and test obstacles for a site. One code path for the node, the HMI and the demos. |
| `sim_nav.py` | no | `KinematicNav`: a headless robot that drives the waypoints at 0.31 m/s, **stops `stop_distance` (0.20 m) from an obstacle** (records the gap), reports BLOCKED after 20 s without progress, docks onto the dock pose and charges (`charger_ok` = False simulates a dead charger). |
| `demo_site.py` | no | **Room 101 scenarios** (normal, blocked top / bottom / both / spur, person crossing, stop distance, damaged return to the drop-off; 8/8 PASS 2026-12-25) - PASS/FAIL table, `--video <dir>` writes an animated GIF per scenario + `results.json` (`docs/sim/`). |
| `config.py` | no | Loads `job_timeouts.yaml` into `Timeouts` / `Policy` / router settings. |
| `demo.py` | no | Headless demos (full, reroute, return, shortfall) over the real PLC client + TCP cell simulator. |
| `nav2_adapter.py` | yes | `NavPort` on TurtleBot4Navigator (Nav2 + Create 3 dock/undock). Uses only the **non-blocking** calls on its own worker thread so the 10 Hz job loop and the PLC heartbeat never stall. `obstacle_on_route()` looks up the latest global costmap (lethal / inscribed cells) along the rest of a route. Before every goal it waits (up to 15 s) for AMCL's `map -> odom` to be fresh again, so the first route after an undock does not go out while the lidar is still restarting (real robot 2026-12-01: that goal failed at once and faulted `NAV_BLOCKED`). |
| `localization_watch.py` | no | `LocalizationWatch`: counts `map -> odom` updates, says whether they are fresh / settled after a gap (`tests/test_localization_watch.py`). |
| `orchestrator_node.py` | yes | ROS node: services, `/apex/job_status`, `/apex/job_events`; PLC access only via apex_plc_bridge. |
| `demo_client.py` | yes | Plays the station worker for the Gazebo demos. |

## The job, step by step

`IDLE → WAIT_PLC_ACK → UNDOCKING → NAV_TO_TRANSFER → FINAL_APPROACH → WAIT_IN_POSITION →
LOADING → NAV_TO_STATION → AWAIT_RECEIPT → (NAV_TO_RETURN → RETURN_DUMP) →
NAV_TO_DOCK → DOCKING → CHARGE_CHECK → IDLE`, with `LOAD_SHORTFALL`, `FAULT` and `RESUME_WAIT` on the side.

* **Station arrival (Room 101):** Nav2 succeeded, **or** it stopped short but the robot's footprint is
  in / partly in the station zone (objects in the zone) → `arrived_in_zone`. Not for the drop-off
  (must line up under the chute) or the dock.
* **Receipt:** `receipt_mode: auto` (team, 2026-11-29 - no laptops at the stations yet): after
  `receipt_auto_s` (15 s) in `AWAIT_RECEIPT` every loaded part counts as delivered OK
  (`receipt_auto` + `receipt_confirmed {auto: true}`; the station books it). `station` = the worker
  confirms in the HMI / REST (the old behaviour; ROS parameter `receipt_mode`).
* **Charging:** after every docking `CHARGE_CHECK` waits for `NavPort.is_charging()` (Nav2 adapter:
  `BatteryState` charging / full or positive current) up to `charge_check` (30 s) → re-dock up to
  `dock_retries` → fault `NOT_CHARGING`. Idle off the dock `idle_dock_s` (5 s) or battery below
  `battery_dock_pct` → back to the dock.
* **Damaged parts go back to `return_spot`** (`zones.yaml`, Room 101: `dropoff`, team 2026-12-25): after the
  receipt the robot drives there (`NAV_TO_RETURN`) and waits in `AWAIT_RETURN_CONFIRM` with `Return_Request`
  set until the operator has taken them off and confirmed the count (`confirm_return`), then docks. The
  drop-off has no bin, so `site_setup` sets `return_is_bin = False` and the job machine
  (`JobMachine(return_bin=False)`) forces `return_mode: manual` even with a tilt tray connected - the tray
  never tips parts onto the floor. `return_spot: none` = taken off at the station (`return_at_station`). A
  fault while waiting resumes into the confirm at the same place. ⚠ RA-25
In `RETURN_DUMP` the robot's tray tilts the damaged parts into the return bin
(`AWAIT_RETURN_CONFIRM` replaces it only with `return_mode: manual`).

* **Tray interlock:** the robot never undocks or starts a route unless the tilt tray reports
  FLAT (`TRAY_NOT_FLAT`). A dump starts only once the robot is still; a failed or stopped dump
  stops the tray motor (`TILT_FAILED` / `TILT_TIMEOUT` / `TILT_REFUSED`); the operator action
  `tray_home` brings the tray back flat. Design: docs/TRANSFER_AND_RETURN.md.

* A job only starts with the cell in AUTO and the battery above `battery_min_start_pct`.
* The robot parks **outside the guarding** under the chute; `AGV_AtTransfer` is a level the
  PLC checks against its own sensor before it confirms.
* Request bits (`Job_Request`, `Load_Request`, `Fault_Reset_Request`, `Job_Cancel`) are held for
  `pulse_hold_s` (0.5 s) so a PLC scan cannot miss them.
* The chute photoeye count is the truth for "loaded". Fewer parts than ordered = `LOAD_SHORTFALL`:
  the robot waits, the operator chooses *send what is in the bin* or *cancel*. Parts that never
  reached the bin are "not loaded"; parts loaded but absent at the station are "missing at
  delivery" (receipt).
* Every active step has a timeout. Any fault cancels navigation, sets `Job_Fault_Station`, and
  waits. **Reset** clears the fault; motion restarts only on **Resume**, at a step chosen to be
  safe (e.g. a pickup that did not finish starts again from the PLC request).
* PLC heartbeat stale > 2 s → `PLC_LINK_LOST`. The station heartbeat goes to the PLC every 0.5 s.
* Idle and not on the dock for `idle_dock_s` (5 s) - e.g. after a cancel at the transfer station
  or a resume - the robot drives back to the dock.

## Rerouting

Nav2 handles local avoidance inside a corridor. A leg counts as blocked when

* Nav2 aborts the goal (`FAILED` / `BLOCKED`), or
* the leg timeout expires: `nav_leg` (180 s), or `nav_leg_per_m` × route length (15 s/m) when that
  is longer - in Gazebo (2026-11-30) a 20 m reroute round the island that was still driving was
  called blocked at a flat 180 s; or
* the robot has moved less than 0.3 m for `nav_stall` (30 s) **and** the navigation port sees an
  obstacle on the rest of the route (`reason: "stalled"`). Nav2's own recoveries (clear costmap,
  spin, wait, retry) would otherwise keep a goal running in front of a barrier until the leg
  timeout - the Gazebo runs on 2026-11-30 showed 3-minute waits per attempt. The leg timeout stays
  as the last limit.

If the robot is already **in / partly in** the target station's zone when a leg would count as
blocked (Nav2 failure, leg timeout or stall), the leg counts as **arrived** instead (team rule;
Gazebo 2026-11-30: `blocked_bottom` was inside Station 1's zone, Nav2 still fine-tuning the pose,
when the leg timed out). Not for the drop-off or the dock, which need the exact pose.

Then the orchestrator:

1. finds **where** the obstacle is: `NavPort.obstacle_on_route(points)` (optional) returns the first
   point along the rest of the route that is blocked - the Nav2 adapter reads the global costmap
   (`global_costmap/costmap`, lethal or inscribed cell), the kinematic simulator its barriers - and
   the router blocks the route edge that holds that point (`GraphRouter.block_at`). Without that
   information it falls back to the edge 0.4 m ahead of the robot (`mark_blocked_ahead`).
   *Why:* Nav2 sees a barrier in its costmap metres before the robot gets there and stops planning
   where it is. In Gazebo the robot stopped at the top-right corner with the barrier 2 m along the
   top edge; "0.4 m ahead" blamed the corner edge `right_n`, and the router sent it along the
   blocked top edge again and again (fixed 2026-11-30, test
   `test_stalled_robot_blocks_the_edge_with_the_barrier_and_reroutes`).
   `block_at` also remembers which end of that edge the robot **drove in from**; a reroute that
   starts on the blocked edge leaves through that end. *Why:* Nav2 moves the robot sideways next to
   a barrier while it tries to get round it; in Gazebo (`stop_distance`) the robot ended up level
   with the obstacle point, and comparing positions sent it back through the wall (fixed 2026-11-30,
   test `test_reroute_from_the_blocked_edge_leaves_the_way_the_robot_came_in`).
2. cancels the goal,
3. asks the router for the remaining routes (the blocked edge is avoided for `blocked_ttl_s`),
4. drives the other way round the FlexBase, or faults `NAV_BLOCKED` if no route is left.

## Run (ROS)

```bash
ros2 launch apex_bringup demo.launch.py scenario:=full           # Gazebo + Nav2
ros2 launch apex_bringup apex.launch.py nav_backend:=kinematic use_sim_time:=false   # no Gazebo
ros2 topic echo /apex/job_status
ros2 service call /apex/operator apex_interfaces/srv/Operator "{action: stop, operator_name: me}"
```

## Run (no ROS)

```bash
cd ros2_ws
PYTHONPATH=$(ls -d src/apex_* | tr '\n' ':') python3 -m apex_orchestrator.demo all
```

## Needs hardware testing

* Parking accuracy under the chute with AMCL only (goal tolerance 6 cm in `nav2_overrides.yaml`);
  fallback is opennav_docking with a fiducial (docs/OPEN_QUESTIONS.md).
* Create 3 dock/undock action timing and failure modes on the real dock.
* Battery drain per trip to set `battery_min_start_pct` / `battery_dock_pct`.
