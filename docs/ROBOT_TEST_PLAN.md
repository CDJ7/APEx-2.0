# APEx 2.0 — First real-robot test in Room 101 (test plan)

Written 2026-11-30 for the team's first test of the full stack on the real TurtleBot 4:
`robot.launch.py` (AMCL on `room101_merged` + Nav2 + the APEx stack with the **cell simulator**
standing in for the PLC). Nothing here touches the KUKA, the FlexBase PLC or any safety circuit -
`cell:=sim` is the default and must stay that way tonight.

Work top to bottom. Each block has a **pass** line; if a block fails, note what happened (and save
the bag, §0.3), then go on with the next block that does not depend on it. Times are rough.

**State before tonight** (see [`ROUTE_LAYOUT.md`](ROUTE_LAYOUT.md) §8, [`SIMULATION.md`](SIMULATION.md) §7 and [`DEV_NOTES.md`](DEV_NOTES.md) §5):
all logic tests pass, the 7 Room 101 scenarios pass headless, Gazebo + Nav2 runs work end to end
(normal delivery round with dock + charge check, a person in the corridor), and
`robot.launch.py` starts cleanly without a robot (dry run). It has **never run with the real
robot**.

---

## 0. Before you start (10 min)

### 0.1 People and safety

* One person is the **spotter** for every driving test: stands near the robot, can lift it or press
  the Create 3 power button, and calls "stop". Software STOP (station F12) is **not** an E-stop (RA-19).
* Clear the main path of bags and cables; keep the doors closed or watched.
* The robot stays out of the FlexBase guarding; nobody operates the KUKA during these tests.
* **⚠ RA-23 (new today): the 20 cm stop is now direction-aware** - it stops for things 20 cm
  **ahead** (or behind when reversing), and may turn on the spot. Something stepping in **beside**
  a robot driving straight is only slowed (SlowZone 0.60 m) until it is in front; the bumper is the
  last layer. Keep feet out of the robot's side while it drives.
* **W A S D driving (station Drive & Map page, `teleop_wasd.py`) does NOT go through the collision
  monitor** - it publishes `cmd_vel` directly. The stop-zone tests in §3 must use **Nav2 goals**.

### 0.2 Laptop and robot

```bash
source /opt/ros/jazzy/setup.bash                              # every terminal
export ROS_DOMAIN_ID=0 RMW_IMPLEMENTATION=rmw_fastrtps_cpp    # every terminal, as in TURTLEBOT_NETWORK.md
export FASTRTPS_DEFAULT_PROFILES_FILE=~/APEx-2.0/ros2_ws/src/apex_bringup/config/fastdds_lab_laptop.xml  # every terminal (see below)
cd ~/apex-2.0 && git pull                                     # latest main
cd ros2_ws && colcon build --symlink-install
source ~/apex-2.0/ros2_ws/install/setup.bash                  # every terminal
ros2 topic list | grep -E "^/(scan|odom|battery_state|dock_status)$"   # robot visible? (4 lines)
```

* **Restart the robot's software first** if it has been up for more than a day (seen 2026-12-01: after
  3 days the robot stopped publishing `/scan` and `/odom`, even locally):
  `ssh -t ubuntu@192.168.0.3 'sudo systemctl restart turtlebot4'`, then wait ~60 s.
* Robot charged (> 60 %), **on its dock** (the launch sets the initial pose to the dock).
* **Start the lidar by hand while docked.** The TurtleBot 4 `power_saver` stops the RPLIDAR
  when the robot starts up on, or returns to, its dock, so there is no `/scan` and AMCL never
  publishes `map` (Nav2 aborts with "transform from base_link to map did not become available"):
  `ros2 service call /start_motor std_srvs/srv/Empty`, then `ros2 topic hz /scan` ≈ 7 Hz.
  It stays on until the next docking.
  **⚠ Stop it again before the first undock** (`ros2 service call /stop_motor std_srvs/srv/Empty`):
  on undock the power saver sends its own start, and a second start while the lidar is already
  spinning kills the driver (2026-12-01: `Cannot start scan: '80008000'`, `rplidar_composition: process
  has died` - no `/scan` until the robot's service is restarted). AMCL only goes without scans for
  the few seconds of the undock. After a normal re-dock the power saver handles stop/start itself.
* **DDS profile in every terminal** (the `export FASTRTPS_DEFAULT_PROFILES_FILE` line above; `robot.launch.py`
  sets it for its own nodes anyway). Without it the robot sends each `/tf` and `/scan` sample to all three of
  the laptop's addresses (lab router, robot-recovery cable address, campus Wi-Fi), once per subscribing
  process; under Nav2 that saturated the Pi's Wi-Fi on 2026-12-01 (5.6 MB/s → 0.7 MB/s with the profile).
  The profile pins the laptop's lab address 192.168.0.2 - if that changes, edit the file.
* **Create 3 clock**: `/odom` must not lag. On the robot, odometry arrived 133 ms old (2026-12-01) and the
  Collision Monitor kept failing its transforms. Resync it from the Pi (no sudo, robot standing still, no goal
  active): `ssh ubuntu@192.168.0.3 'curl -X POST http://192.168.186.2/api/restart-ntpd'` - after ~2 min it was ~30 ms.
* **Manual Nav2 tests (§2, §3): hold the orchestrator** - start `python3 tools/robot_test/hold_orchestrator.py`
  before the launch. Helpers for goals and the localisation check: [`tools/robot_test/`](../tools/robot_test/README.md).
  **It holds only ONE orchestrator and then exits** - if the launch has to be restarted (e.g. the lifecycle hang in
  §6), start it again before the relaunch (2026-12-02: it stopped the first, hung launch; the relaunched
  orchestrator was free and tried to dock the robot right after the undock - it faulted `NAV_BLOCKED` at once, which
  held it too). Section 4 needs the orchestrator **free** - relaunch without the hold script.
* **Lidar power saver (2026-12-02):** after the robot-service restart it did **not** stop the lidar on docking and
  did **not** start it after undocking (neither by our stop/undock nor by the orchestrator's undock). Always check
  `ros2 topic hz /scan` after an undock; if it is 0, one `/start_motor` is safe (the lidar is stopped).
* **Station HMI** runs from the team's venv: `. ~/apex-venv/bin/activate` (made with `--system-site-packages`, so it
  sees rclpy) - the system Python has no PySide6 / fastapi.
* `ros2 topic hz` piped into `grep` / `tail` prints nothing when killed by `timeout` (buffered) - write it to a file
  (`timeout -s INT 8 ros2 topic hz /scan > f.txt`).
* Clock offset on the station *Sensors* page < 0.1 s (otherwise AMCL / TF drop data).
* `ros2 topic hz /scan` ≈ 5-10 Hz from the laptop.

### 0.3 Record everything

In a separate terminal, for every block from §2 on:

```bash
mkdir -p ~/apex_bags && cd ~/apex_bags
ros2 bag record -o test_$(date +%H%M) /tf /tf_static /scan /odom /amcl_pose /cmd_vel /cmd_vel_nav /cmd_vel_smoothed \
  /collision_monitor/stop_zone /collision_monitor/slow_zone \
  /plan /apex/job_status /apex/job_events /battery_state /dock_status
```

(Missing topics are fine - `ros2 bag` waits for them.) Bags, the launch terminal output and a phone
video are what is needed to fix anything afterwards.

---

## 1. Launch and localise (15 min)

```bash
ros2 launch apex_bringup robot.launch.py              # site:=room101 cell:=sim tilt:=none keepout:=true (defaults)
rviz2 -d $(ros2 pkg prefix nav2_bringup)/share/nav2_bringup/rviz/nav2_default_view.rviz   # second terminal
```

| Check | Pass |
|---|---|
| Launch output: `Activating amcl`, `Creating VelocityPolygon` (StopZone), `Activating bt_navigator`, no `process has died` | all present within ~60 s |
| Orchestrator: `Publishing Initial Pose` a few times (every 2 s), then quiet | stops once AMCL answers |
| RViz: the laser scan lies on the walls of `room101_merged` around the dock | scan on the walls (± 5 cm) |
| RViz: add `/collision_monitor/stop_zone` (PolygonStamped) | a small octagon round the robot when still; a box ahead when driving |
| Keepout: `/keepout_filter_mask` shows the island + the path | mask over the map, same place |

If the scan is offset from the walls: *2D Pose Estimate* on the dock in RViz and note it - the dock
pose in `zones.yaml` may need correcting (DEV_NOTES §6: tape-check FlexBase + dock).

## 2. Nav2 alone - drive the main path (20 min)

First undock: `ros2 service call /stop_motor std_srvs/srv/Empty` (see §0.2), then
`ros2 action send_goal /undock irobot_create_msgs/action/Undock {}`; check `ros2 topic hz /scan` ≈ 7 Hz again.

**The orchestrator sends an idle robot back to the dock** 5 s after it leaves it (`idle_dock_s`,
team rule "go to the dock whenever no delivery runs"). For these manual goals it must be held: press
**STOP** (F12) in the station HMI, or leave a fault standing (2026-12-01: its return goal right after the
undock failed and it faulted `NAV_BLOCKED`). In FAULT it does not touch RViz goals. Do **not** Reset
until the robot is back on the dock (before §4).

Use RViz *Nav2 Goal* (one goal at a time, spotter next to the robot):

| # | Goal | Pass |
|---|---|---|
| 2.1 | Off the dock to the right edge beside the drop-off (≈ room (17.80, 3.30)) | gets there; no wall contact |
| 2.2 | Up the right edge to the top-right corner (17.80, 5.50) - **the tight `right_n` corridor** | drives through without stopping for good; may slow down |
| 2.3 | Along the top to Station 2 (13.34, 5.85) | reaches the station area |
| 2.4 | Round the left side to Station 1 (8.68, 1.30) | reaches it |
| 2.5 | Along the bottom back to the dock staging (18.40, 2.37) | reaches it |

Watch AMCL the whole way (scan stays on the walls). Note anywhere the robot hesitates, slows to a
crawl or Nav2 reports "failed to make progress".

## 3. The 20 cm stop (Collision Monitor) - Nav2 goals only (20 min)

Use a cardboard box (≥ 30 cm tall so the lidar sees it) on the bottom edge.

**Set-up (as for §2, 2026-12-01):** `hold_orchestrator.py` started before the launch, robot off the dock,
pose checked with `scan_check.py`, bag recording. Send every goal with
`python3 tools/robot_test/send_goal.py X Y YAW_DEG 120`. Good straight run on the bottom edge (clearance 0.75 m):
start near (17.0, 2.26) facing west, goal (11.0, 2.26, 180). **Nav2 plans round a box it already sees** - for a
stop test, send the goal first and slide the box into the path ~1 m in front of the moving robot (3.1, 3.2, 3.5),
or put it where Nav2 cannot pass (3.7). The stop zone now uses the **lidar only** (OAK-D depth off on the real
robot, §5.1): **3.2 is expected to show no stop** - spotter ready to lift the robot; the bumper is the last
layer.

| # | Test | Pass |
|---|---|---|
| 3.1 | Goal straight through the box (box in the middle of the corridor, nothing to drive round it) | robot stops, gap body → box **≥ 0.20 m** (measure with a tape, 3 times) |
| 3.2 | Same with a low object (≈ 10 cm, under the lidar) | OAK-D depth stops it ≥ 0.20 m - **or** note that it does not (blind spot, ⚠ RA) |
| 3.3 | Robot stopped facing the box; goal **behind** the robot | it turns on the spot and drives away (no latch) |
| 3.4 | Robot parked ≈ 0.3 m from a wall, side-on; goal that needs a turn | it turns on the spot (octagon 0.25 m) |
| 3.5 | Person steps in front at ≈ 1 m while it drives | slows, stops ≥ 0.20 m, continues after the person leaves |
| 3.6 | Person walks **alongside** (≈ 0.3 m to the side) | slows (SlowZone); does not stop - **expected** with RA-23; note how it feels |
| 3.7 | Box at the corridor edge so Nav2 squeezes **past its end** (Gazebo: 0.165 m side gap) | measure the closest side gap; < 0.15 m → tell the team (stop box may need to be wider, ⚠ RA-23) |

Record the measured gaps here; they go into `ROUTE_LAYOUT.md` §5 afterwards.

## 4. The APEx job, end to end with the cell simulator (40 min)

```bash
cd ~/apex-2.0/station && python3 -m apex_station.app --link ros     # station HMI
```

| # | Test | Pass |
|---|---|---|
| 4.1 | HMI *Orders*: one order to **Station 2** | undocks → drop-off staging → final approach → (simulated load) → Station 2 → waits 15 s (auto receipt) → docks → **charging confirmed** (`CHARGE_CHECK` passes) |
| 4.2 | Orders to Station 1 and Station 3 | same; the HMI live map shows the robot in the right place |
| 4.3 | **Blocked route**: box across the top edge (between the top-right corner and Station 2), order to Station 2 | robot stops at the box; within ~30 s of no progress the top edge turns red on the HMI map; it reroutes the other way round and delivers |
| 4.4 | Box across the **Station 2 spur** | clean `NAV_BLOCKED` fault, robot stops; HMI Reset → next order works |
| 4.5 | Press **STOP** (F12) mid-drive | robot halts, job faulted; Reset + Resume needed (nothing restarts by itself) |
| 4.6 | Battery: note `battery_state` before and after 4.1-4.3 | numbers written down (for `battery_dock_pct`) |

Known limits tonight: the drop-off line-up under the chute is still TBD (the final approach goes to
the drawn pose); the tilt tray is not fitted (`tilt:=none`, damaged parts use the manual return).

## 5. After the test (10 min)

* Copy `~/apex_bags/*`, the launch output (`ros2 launch ... 2>&1 | tee launch.log` next time) and
  the measured gaps somewhere the team (and the next coding session) can read them.
* Fill in below and commit, or paste into the next session:

| Block | Result | Notes |
|---|---|---|
| 1 Launch + localise | **Pass** (2026-12-01, after fixes) | dock pose re-measured (18 cm / 6° off); robot software restart, lidar power saver, DDS profile, Create 3 clock - see §5.1 |
| 2 Nav2 main path | **Pass** (2026-12-01) - all five goals reached, back at dock staging (not docked) | slow in `right_n` and at the island's west end; 6 cm parking tolerance not always met (2.3); 60 s stuck turning round in the Station 1 spur (2.5) - §5.1 |
| 3 Stop distance (gaps) | **3.1 borderline** (2026-12-01): always stops; tape 19.5 / 21.0 / 20.0 cm at 0.15 m/s (1 of 3 below 20 cm); 20.1 cm from 0.25 m/s (SlowZone caps to 0.15 first) - see §5.1 | Nav2 goals steer round the box; tested with `tools/robot_test/creep.py`. 3.2 run: **NO STOP for a 13 cm object (blind spot below the lidar, ⚠ RA-23)**; 3.3 **PASS** (after no-reverse fix: turns on the spot, drives away); 3.4 **PASS** (turns beside a wall; goal aborted at the end by a Nav2 planner stall - open item); **2026-12-02 (§5.2): 3.5 PASS** (tape 20 / 23 cm on clean approaches; 16 / 10 cm when the tester stepped into the robot; resumed after every stop), **3.6 PASS** (tester 24-50 cm beside it: slowed, never stopped, felt fine), **3.7 run 1 FAIL → run 2 PASS** after the AMCL fix (run 1: AMCL dragged 30-60 cm by the boxes, robot wedged; run 2: through the 103 cm gap, side gap 24 cm by lidar) |
| 4 APEx job | **2026-12-02 (§5.2): 4.1 PASS, 4.2 PASS (Station 1, Station 3) - but the robot TOUCHED A CHAIR in the Station 3 zone** (part below the lidar, ⚠ RA-23) | 4.3-4.6 not run yet - next session starts at 4.3 |

### 5.1 Results of the first run, 2026-12-01 (night)

Laptop + robot as in §0; `robot.launch.py` defaults (`site:=room101 cell:=sim tilt:=none keepout:=true`);
orchestrator held in FAULT (`tools/robot_test/hold_orchestrator.py`); goals with
`tools/robot_test/send_goal.py`; bag `~/apex_bags/test_0152`, launch logs `~/apex_bags/launch*.log`.

**Block 2 - Nav2 alone, goal by goal (start: off the dock at (18.87, 2.32), facing west):**

| # | Goal | Result | Time | Notes |
|---|---|---|---|---|
| 2.1 | (17.80, 3.30) right edge by the drop-off | **Pass** - SUCCEEDED | 12 s | smooth turn + 1.5 m; 0 recoveries |
| 2.2 | (17.80, 5.50) up `right_n` | **Pass** - SUCCEEDED | 22 s | **~0.08 m/s through `right_n`** (y 3.6-4.4; SlowZone 0.60 m vs island 0.42 m away), 0.2 m/s above it; never stopped |
| 2.3 | (13.34, 5.85) Station 2 approach | **Pass** (area reached in 18 s) | - | **never met the 6 cm goal tolerance**: stood 9-10 cm off, "Failed to make progress" + spin / wait recoveries for 100 s, cancelled. Speed along the top 0.26 m/s |
| 2.4 | (8.68, 1.30) Station 1 | **Pass** - SUCCEEDED (met 6 cm) | 41 s | cut the top-left corner diagonally (plain Nav2 goal, no route waypoints); slow (~0.09 m/s) by the island's west end |
| 2.5 | (18.40, 2.37) dock staging | **Pass** - SUCCEEDED | 114 s | **60 s stuck at Station 1**: facing into the spur, MPPI sent only tiny commands until a spin recovery turned it 90°; then the bottom edge at 0.26 m/s. Left at staging, **not docked** |

Localisation: AMCL held during the drives - live scan vs map 72-85 % of points within 10 cm, best extra shift
≤ 4 cm / 0° at every check (`tools/robot_test/scan_check.py`) - **except after 2.5**: along the bottom edge it
slipped **22 cm in x** (the robot really stood at (18.76, 2.40), 22 cm nearer the dock than "SUCCEEDED" said;
54 % within 10 cm). Long featureless edge -> AMCL drifts along it. Corrected by hand; matters for docking and
the drop-off line-up. Battery after block 2: 39 % (from 91 %). Controller loop sometimes 5-14 Hz instead of 20 Hz
right after an optimizer reset (RViz was the busiest process, 45 % CPU).

**Block 3 - the 20 cm stop (Collision Monitor, lidar only):**

A Nav2 goal straight at the box (bottom edge, robot at (16.9, 2.2) → (11.0, 2.26)) **steered round it** (the
corridor is wide; the planner sees the box first) - the stop zone never acted. 3.1 was therefore run with
`tools/robot_test/creep.py`: a constant 0.15 m/s straight ahead on `/cmd_vel_nav` (smoother → Collision Monitor →
robot), box 151 cm from the front bumper, run capped at 1.45 m. Robot at (11.0, 2.26) facing west.

| Run | Speed | STOP triggered at (lidar gap) | Gap at rest (lidar) | Gap at rest (tape) | Result |
|---|---|---|---|---|---|
| 3.1-1 | 0.15 m/s | 18.4 cm | 14.6 cm | **19.5 cm** | **FAIL** (by 0.5 cm) |
| 3.1-2 | 0.15 m/s | 19.9 cm | 16.5 cm | **21.0 cm** | PASS |
| 3.1-3 | 0.15 m/s | 18.9 cm | 15.7 cm | **20.0 cm** | PASS (on the line) |
| 3.1-4 (extra) | 0.25 m/s, capped to 0.15 by the SlowZone at 38 cm | 18.7 cm | 15.6 cm | **20.1 cm** | PASS (on the line) |

**By tape: 2 of 3 pass, mean 20.2 cm - borderline, no margin at 0.15 m/s.** The tape reads ~4.6 cm more than
the lidar figure every time (the bumper front is ~4.6 cm behind the 0.189 m footprint edge the script assumes), so
`creep.py` lidar gaps are conservative by about that much.

The robot always stops (the Collision Monitor works, lidar only), but it gives away 3.5-5.5 cm after the box enters the stop box: the
forward stop box ends exactly at body + 0.20 m (0.39 m), leaving no margin for seeing the box (one scan ≈ 0.14 s,
`min_points: 4`, scan age not corrected - `base_shift_correction: False`) and braking (≈ 3-4 cm from 0.15 m/s).
Gazebo (almost no latency) gave 20.3-21.6 cm. Run 4 (extra, at Nav2 cruise ≈ 0.25 m/s, cap 1.40 m) showed the
SlowZone (`limit`, 0.15 m/s inside 0.60 m) brakes the robot to 0.15 m/s before the stop box is reached, so cruise
speed gives the same stop gap as 0.15 m/s (20.1 cm) - the SlowZone cap is part of the stop distance and must stay.
**⚠ RA-23 - team decision:** lengthen the forward (and backward) stop box by the measured overshoot + margin
(e.g. 0.39 → ~0.50 m), and/or cap speed near obstacles harder. Lidar gaps assume the bumper front at 0.189 m from
the centre (footprint) - the tape values decide.

**3.2 - low object (13 cm tall, under the lidar at ~19 cm), 2026-12-01:** `creep.py 0.10 1.25 20`, object 151 cm
from the front bumper, run capped at 1.25 m so it could not reach it. **NO STOP** - the Collision Monitor never
changed state (no SlowZone, no StopZone) and the lidar saw nothing straight ahead the whole run; the robot
ended on the distance cap ~24 cm short of the object. **Confirmed blind spot: objects lower than the lidar
(~19 cm) are not seen by the stop zone** (OAK-D depth is off on the real robot - no depth cloud). The
Create 3 bumper is the only layer for them. **⚠ RA-23 / RA (new): keep the floor of the route clear of low
objects (housekeeping rule), and enable OAK-D depth when the depthai driver publishes a cloud.**

**3.3 - goal behind the robot after a stop (box ~20 cm in front), 2026-12-01: PASS after the no-reverse fix.**
First try: MPPI backed up (TurtleBot 4 default `vx_min -0.35`), the Create 3 stopped reversing after 7 cm, Nav2
"Failed to make progress" for 60 s. With `vx_min 0` (below) the robot turned ~100° on the spot away from the box
- no latch from the stop zone - then (after re-localising, the AMCL pose was wrong, see note) drove to the goal
1.5 m behind its start, (16.80, 2.04, 0°): **SUCCEEDED in 8.5 s**, every command forward / turning, SlowZone only
briefly. Notes: (a) AMCL had been ~10 m off (wrong area given for the pose) - re-localised by fitting the scan to
the map near the spotter's position (best fit 52 %, `scan_check` median 5 cm). (b) Twice the goal was aborted at
once ("Transform data too old ... map to odom", Collision Monitor "invalid source" 1-2 s) when 2-3 new ROS nodes
were started on the laptop at the same moment as the goal; `send_goal.py` started alone worked every time. Likely the
DDS discovery burst stalls the robot's data over Wi-Fi - start probes a few seconds before a goal, not with it.

**3.4 - turn beside a wall, 2026-12-01: PASS (turn); goal itself ABORTED by a Nav2 hiccup at the end.** Robot
placed by hand side-on, wall on its left, tape 30 cm (lidar 29 cm), re-localised with `relocalise.py` (fit 81 %),
at (18.70, 2.03) facing south. Goal 1.5 m west (17.26, 2.07, 180°): it turned ~90° on the spot without touching or
stalling (SlowZone cap for 1 s, side gap 28 → 58 → 109 cm) and drove to within 12 cm of the goal in 9 s. At 14 s
bt_navigator aborted: "Timed out while waiting for action server to acknowledge goal request for
compute_path_to_pose". 40 s before, the lifecycle manager had missed the planner_server's heartbeat for 4 s
("CRITICAL FAILURE: SERVER planner_server IS DOWN") and reset + restarted all of Nav2 by itself (all on the
laptop, during the re-localise / scan_check runs). Open item: why the planner stalls (controller also runs at only
~7.6 of 20 Hz all session) - check before section 4.

**Session end (2026-12-01 ~05:50):** 3.5 not run - Nav2 became unstable (see §6, "heartbeat" row): three self-resets,
each right after a new ROS node started on the laptop. Launch and bag stopped cleanly (bag `~/apex_bags/test_s3_0305`,
650 MB, on the laptop - not in git). Robot left off the dock near (17.2, 1.8) at ~30 % battery, lidar stopped
(`/stop_motor`), power saver on - **put it on the dock by hand to charge.** Next session: relaunch with RViz using
the DDS profile, check the heartbeat problem is gone, dock / charge, then 3.5 → 3.7 and section 4.

**Fixed during the run (all in the repo):**

| Problem | Cause | Fix |
|---|---|---|
| No `/scan`, `/odom` even on the robot | robot software up 3 days, wedged | restart `turtlebot4` service (§0.2) |
| 3.3: robot stood still for a goal behind it, "Failed to make progress" | MPPI chose to reverse (TurtleBot 4 default `vx_min -0.35`); the Create 3 (safety_override "none") only backs up a few cm, then ignores reverse | `vx_min: 0.0` + smoother `min_velocity` x 0 in `nav2_robot.yaml` (team OK, ⚠ RA-23); set live with `ros2 param set` |
| No `map` frame, Nav2 aborts | power saver stops the lidar on the dock | `/start_motor` while docked; **`/stop_motor` before undocking** (a 2nd start killed the driver) |
| Scan 18 cm / 6° off the walls | dock pose in `zones.yaml` was off | dock `stop` (19.00, 2.31, −5.4°), staging (18.40, 2.37); `room101_dock.yaml` too |
| TF in bursts, Nav2 bring-up timed out | laptop's 3 IPs: robot sent everything 3× per subscriber, Wi-Fi saturated (5.6 MB/s) | `config/fastdds_lab_laptop.xml` (192.168.0.2 only) → 0.5-0.7 MB/s |
| Odom 133 ms old on arrival | Create 3 clock behind the Pi | `curl -X POST http://192.168.186.2/api/restart-ntpd` on the Pi → ~30 ms |
| Collision Monitor blocked all motion (1) | `base_shift_correction` needs odom for "now" - always late | `config/nav2_robot.yaml`: `base_shift_correction: False` (team OK, ⚠ RA-23) |
| Collision Monitor blocked all motion (2) | OAK-D depth source configured, but the robot publishes no depth cloud | `nav2_robot.yaml`: `depth.enabled: False` (team OK, ⚠ RA-23: nothing below the lidar is seen) |
| Return-to-dock goal right after undock failed → `NAV_BLOCKED` | goal sent before AMCL had a fresh scan | Nav2 adapter waits for fresh `map -> odom` before every goal (`localization_watch.py`) - **not yet run on the robot** |
| RViz "Reset/Shutdown" took Nav2 down | Nav2 panel buttons | use only *Nav2 Goal* / *Cancel* |

### 5.2 Results of the second run, 2026-12-02 (day)

Same set-up as §5.1. Robot service restarted (up 29 h), Create 3 clock resynced (`/odom` 61 ms old on arrival),
battery 98 % on the dock. **Every terminal and RViz with the DDS profile** (§0.2). Launch logs
`~/apex_bags/launch_1219b.log` (§3) and `launch_1325.log` (§4); bags `~/apex_bags/test_1219` (§3 up to 3.7 run 1),
`test_1305` (3.7 run 2, section 4), `test_1335` (end); per-goal output `~/apex_bags/t35_*.log`, `t36_*`, `t37_*`,
`tol_run*.log`, localisation `t37_run2_fit.log`, `t4_fit.log` - the text logs are in git under
[`docs/test_logs/`](test_logs/README.md) (both runs); the bags stay on the laptop.

**Nav2 heartbeat resets (the reason §5.1 stopped): gone.** With RViz started with the DDS profile, ~20 new ROS
nodes were started against the running Nav2 over 2.5 h (`scan_check`, `relocalise`, `send_goal`, probes, the station
HMI) - not one `CRITICAL FAILURE ... heartbeat`. The first launch hung once on the known lifecycle glitch
(`failed to send response to /planner_server/change_state`); Ctrl-C + relaunch worked (§6).

**3.5 - person steps in front (Nav2 goal west along the bottom edge, then east):**

| Run | Stops | Tape (robot front → tester) | Result |
|---|---|---|---|
| 1 (west, (17.0, 2.26) → (11.0, 2.26)) | 3 stops; Nav2 replanned round the tester after each and **reached the goal (SUCCEEDED, 40 s)** | **20 cm**, **23 cm** (clean approaches); 16 cm and 10 cm - **the tester stepped toward the robot** on purpose to see how fast it stops | **PASS** |
| 2 (east, back to (17.0, 2.26)) | stopped once, lidar 22 cm (≈ 26-27 cm by tape) | - | **stop PASS**; the goal itself was not finished - see "goal finishing" below |

**Goal finishing (found in 3.5 run 2, fixed live, now in `nav2_robot.yaml`).** 0.3 m from the goal, with the goal
behind its final heading, the robot spun on the spot for 60-120 s (up to 11 recoveries) and was cancelled. Not lost
(AMCL fine): within 0.5 m of a goal MPPI's GoalAngleCritic (turn to the final heading) fought GoalCritic (go to the
point, which lay behind) and the robot may not reverse (§5.1 fix). Same cause as §5.1 2.3 / 2.5 (Station 2 tolerance,
60 s stuck in the Station 1 spur). Fix: `GoalAngleCritic.threshold_to_consider 0.5 → 0.15` + `xy_goal_tolerance
0.06 → 0.15` (AMCL wobbles 5-10 cm, so 6 cm was met by chance). Short turn-round goals: before 0 of 3; critic fix
only 1 of 4; **both 5 of 5 in 7-14 s**. Precise parking under the chute is left to docking (the team will move the
dock to the drop-off, below).

**3.6 - person walks alongside** (goal west, tester ~30 cm beside the robot from x 17 to 12): side gap 24-50 cm by
lidar, SlowZone on/off (≤ 0.15 m/s near the tester), **never stopped, reached the goal in 34 s - PASS.** Tester:
"felt fine, at no point did it feel like it would stop".

**3.7 - squeeze past boxes** (boxes on the wall side of the bottom corridor at x ≈ 14.5-15.0, **103 cm free** to the
FlexBase; goal east (11.0 → 17.0, 2.26)):

* **Run 1 - FAIL (robot wedged, goal ABORTED after 59 s).** It veered toward the FlexBase, stopped twice with the
  box ahead (lidar 20.7 / 19.0 cm - the stop itself worked), then turned on the spot to get round it (octagon:
  things may come within ~6 cm when turning), edged north until the gap ahead was 13 cm, and the planner found no
  path ("failed to create plan"). **Cause: AMCL drift caused by the boxes.** `bag_loc_fit.py` on the bag: correction
  needed 5-20 cm / 2-5° in the open corridor, then, as the boxes filled the scan, 15 cm (12:59:13) → 32 cm → **42 cm /
  8° at the first stop** → up to 68 cm / 15° after the spinning. The box faces, parallel to the FlexBase's mapped
  south face, pulled AMCL (TurtleBot 4 default: `likelihood_field`, `sigma_hit 0.2`, `z_rand 0.5`, no beam skipping)
  toward the FlexBase; with the keepout margin (~0.2 m south / ~0.5 m west of the FlexBase) the robot thought the
  103 cm gap was ~40 cm. Wedged nose-in, it could not back out (no reversing; spin recovery failed).
* **Fix (AMCL, `nav2_robot.yaml`, now loaded by `robot.launch.py`):** `likelihood_field_prob` + `do_beamskip: true`
  (beams most particles cannot explain - boxes, people - are dropped), `sigma_hit 0.1`, `z_hit 0.8`, `z_rand 0.2`.
* **Run 2 - PASS** (same boxes, fix live): through the gap in 24 s, no stop, SlowZone past the boxes, **closest side
  gap 24 cm by lidar** (pass ≥ 15 cm). `loc_monitor.py`: sideways error ≤ 5 cm, heading ≤ 2°, along the corridor up
  to 20 cm (few features along a long straight edge), back to 7-10 cm at the end.
* The robot's real position when wedged (spotter: "basically at 14.0, 2.2") vs AMCL (14.63, 2.88): `relocalise.py`
  put it at (15.0, 2.22) - the spotter's x was rough. `relocalise.py` only searches ± 0.4 m: if its fit lands on
  the edge of the search, try again from `scan_check`'s suggested shift.

**Section 4 - APEx job (relaunched with the saved config; orchestrator free; station HMI from `~/apex-venv`):**

| # | Order | Result | Notes |
|---|---|---|---|
| 4.1 | Station 2 | **PASS** (~3 min) | undock by the orchestrator (lidar kept running), right edge → drop-off staging → LOADING (cell sim) → Station 2 → 15 s auto receipt → 7-waypoint route → dock → **CHARGE_CHECK passed** (+0.21 A), IDLE, no fault. Largest localisation correction 27 cm, usually 0-7 cm; no Nav2 failures |
| 4.2a | Station 1 | **PASS** | 8-waypoint route; stopped 10 cm from the station pose; **no spinning in the Station 1 spur** (stuck 60 s on 2026-12-01) - goal-finishing fix confirmed; docked, charging, IDLE |
| 4.2b | Station 3 | **Delivered, docked, charging - but the robot TOUCHED A CHAIR** standing in the Station 3 zone (not in the map) ⚠ RA-23 | see below |

**The chair (13:33:52-56, `bag_motion.py` on `test_1305`).** Lidar gap straight ahead to the chair 51 → 38 → 30 cm
while the SlowZone capped it to 0.15 m/s; at **26-30 cm by lidar** the wheels stalled (commanded 0.10-0.12 m/s,
odometry 0.03 m/s) - **contact while the lidar still saw > 25 cm of space**; the Collision Monitor stopped it only
at 20 cm, after the contact. The part it touched was **not in the lidar's plane (~19 cm above the floor)** -
most likely the legs / casters of an office chair's star base sticking out beyond the column the lidar sees.
**Same blind spot as 3.2, now in a real job.** Shortly before (13:33:10-43, near (17.3-17.8, 4.4-4.8)) the robot
hesitated - turned round twice and went back west before continuing - not analysed yet.

**Battery:** 98 % → 53 % in ~1 h of §3 driving (many short goals); a whole delivery took ~1-2 %. 48 % at the end,
on the dock, charging.

**Session end (2026-12-02 ~13:40):** robot **on the dock, charging**, lidar spinning, robot service up since 11:25.
Launch, bag, RViz, HMI stopped cleanly. **Next session: 4.3** (box across the top edge, order to Station 2 - the
first real test of rerouting), 4.4-4.6. Clear chairs from the stations and the route first.

**Fixed / changed during the run (in the repo):**

| Problem | Cause | Fix |
|---|---|---|
| Robot spun near the goal for 60-120 s | GoalAngleCritic vs GoalCritic with no reversing; 6 cm tolerance below AMCL accuracy | `nav2_robot.yaml`: `GoalAngleCritic.threshold_to_consider 0.15`, `xy_goal_tolerance 0.15` |
| AMCL dragged 30-60 cm by unmapped boxes; robot wedged (3.7) | default AMCL sensor model trusts every beam | `nav2_robot.yaml` `amcl:` section (beam skipping, tighter model), merged by `robot.launch.py` via `localization_params(overrides=...)` |
| Hard to tell *when* things went wrong | - | `tools/robot_test/loc_monitor.py`, `bag_loc_fit.py`, `bag_motion.py` |

## 6. If something goes wrong

| Symptom | Likely cause / what to try |
|---|---|
| `ros2 topic list` shows no robot topics | network / discovery - `TURTLEBOT_NETWORK.md`; same `ROS_DOMAIN_ID` and RMW on both |
| AMCL scan rotated / offset at the dock | dock pose in `maps/apex_lab/zones.yaml` vs the real dock - re-measure; set pose by hand in RViz meanwhile |
| Robot stops for good in `right_n` | Collision Monitor state in RViz: which polygon? Bag it; that corridor is the tightest (0.42 m from the island) |
| Robot crawls everywhere | SlowZone 0.60 m too large for the corridors (it is **[PROPOSED]**) - note where; try `SlowZone.enabled: False` only with the team's OK |
| Nav2 "failed to make progress" near Station 1 / the dock spur | goal tolerance vs. zone: the job counts "in / partly in the zone" as arrived for stations - check the HMI events |
| Orchestrator waits forever "waiting for PLC tags and Nav2" | cell simulator not running (`cell:=sim`), or bt_navigator not active |
| Launch log stops after `lifecycle_manager_navigation: Configuring controller_server`, with `failed to send response to /controller_server/change_state (timeout)` | a lifecycle reply was lost during start-up (DDS discovery race, seen 2026-12-01); the lifecycle manager does not retry. Ctrl-C and launch again |
| Nav2 aborts: "transform from base_link to **odom** did not become available"; AMCL "Message Filter dropping message ... earlier than all the data in the transform cache" | robot Wi-Fi saturated - DDS profile not in use. The launch log must show `DDS profile: .../fastdds_lab_laptop.xml`; check the robot's send rate: `ssh ubuntu@192.168.0.3 "cat /proc/net/dev"` twice, 5 s apart (wlan0 TX should be ≲ 1 MB/s) |
| No `/scan` after undocking; robot log `Cannot start scan: '80008000'` / `rplidar_composition: process has died` | lidar started twice (by hand, then by the power saver on undock) - restart the robot's service (§0.2) and stop the lidar before undocking next time |
| Nav2 aborts: "transform from base_link to map did not become available" | no `/scan` - the robot's power saver stopped the lidar on the dock (§0.2: `/start_motor`) |
| `lifecycle_manager_navigation: CRITICAL FAILURE: SERVER controller_server (or planner_server) IS DOWN after not receiving a heartbeat for 4000 ms`, Nav2 resets itself; `send_goal.py`: "navigate_to_pose server not available" | seen 2026-12-01 after ~3 h of one launch: **starting any new ROS node on the laptop** (probe scripts, `send_goal.py`) made Nav2 lose a server's bond heartbeat ~5 s later, every time (servers idle, 0 % CPU; /dev/shm fine). Suspects: RViz started **without** the DDS profile (3 interfaces → discovery bursts partly over Wi-Fi) and discovery state built up over many resets / probe runs. Fix tried: none yet - **stop the launch, start RViz with the profile, relaunch**, then check whether a new node still knocks Nav2 over. A reset stops the robot (fails safe) |
| Nav2 goal aborts at once: "Transform data too old when converting from map to odom"; Collision Monitor "invalid source" for 1-2 s | 2-3 new ROS nodes started at the same moment as the goal (discovery burst stalls the robot's data) - start probes a few seconds before a goal |
| Robot stands still for a goal behind it, "Failed to make progress" | Nav2 trying to reverse; the Create 3 only backs up a few cm - `vx_min: 0.0` in `nav2_robot.yaml` (check it is loaded: `ros2 param get /controller_server FollowPath.vx_min`) |
| Robot spins / rocks on the spot close to the goal, recoveries pile up | goal-finishing settings not loaded - `ros2 param get /controller_server FollowPath.GoalAngleCritic.threshold_to_consider` must be 0.15 and `general_goal_checker.xy_goal_tolerance` 0.15 (`nav2_robot.yaml`, §5.2) |
| Robot heads into a gap that is clearly wide enough and wedges itself; `scan_check` median ≥ 10 cm | AMCL pulled off by unmapped objects - check `ros2 param get /amcl do_beamskip` is `True` (§5.2); `relocalise.py X Y publish` near the real position; watch `loc_monitor.py` |
| Robot stalls against something the lidar does not show (odom ≈ 0 while `/cmd_vel` > 0) | object below / outside the lidar plane (chair base, low box) - blind spot, ⚠ RA-23. Lift / stop the robot; `bag_motion.py` afterwards. Keep floors clear |
| The orchestrator sends the robot to the dock during a manual test after a relaunch | `hold_orchestrator.py` held the previous launch's orchestrator and exited - start it again before every relaunch (§0.2) |
| Undock / dock does nothing | Create 3 `dock` / `undock` actions: `ros2 action list | grep dock` |
