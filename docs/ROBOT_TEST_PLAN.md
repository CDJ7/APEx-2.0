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
cd ~/apex-2.0 && git pull                                     # latest main
cd ros2_ws && colcon build --symlink-install
source ~/apex-2.0/ros2_ws/install/setup.bash                  # every terminal
ros2 topic list | grep -E "^/(scan|odom|battery_state|dock_status)$"   # robot visible? (4 lines)
```

* Robot charged (> 60 %), **on its dock** (the launch sets the initial pose to the dock).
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

Use RViz *Nav2 Goal* (one goal at a time, spotter next to the robot):

| # | Goal | Pass |
|---|---|---|
| 2.1 | Off the dock to the right edge beside the drop-off (≈ room (17.80, 3.30)) | gets there; no wall contact |
| 2.2 | Up the right edge to the top-right corner (17.80, 5.50) - **the tight `right_n` corridor** | drives through without stopping for good; may slow down |
| 2.3 | Along the top to Station 2 (13.34, 5.85) | reaches the station area |
| 2.4 | Round the left side to Station 1 (8.68, 1.30) | reaches it |
| 2.5 | Along the bottom back to the dock staging (18.44, 2.61) | reaches it |

Watch AMCL the whole way (scan stays on the walls). Note anywhere the robot hesitates, slows to a
crawl or Nav2 reports "failed to make progress".

## 3. The 20 cm stop (Collision Monitor) - Nav2 goals only (20 min)

Use a cardboard box (≥ 30 cm tall so the lidar sees it) on the bottom edge.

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
| 1 Launch + localise | | |
| 2 Nav2 main path | | |
| 3 Stop distance (gaps) | | |
| 4 APEx job | | |

## 6. If something goes wrong

| Symptom | Likely cause / what to try |
|---|---|
| `ros2 topic list` shows no robot topics | network / discovery - `TURTLEBOT_NETWORK.md`; same `ROS_DOMAIN_ID` and RMW on both |
| AMCL scan rotated / offset at the dock | dock pose in `maps/apex_lab/zones.yaml` vs the real dock - re-measure; set pose by hand in RViz meanwhile |
| Robot stops for good in `right_n` | Collision Monitor state in RViz: which polygon? Bag it; that corridor is the tightest (0.42 m from the island) |
| Robot crawls everywhere | SlowZone 0.60 m too large for the corridors (it is **[PROPOSED]**) - note where; try `SlowZone.enabled: False` only with the team's OK |
| Nav2 "failed to make progress" near Station 1 / the dock spur | goal tolerance vs. zone: the job counts "in / partly in the zone" as arrived for stations - check the HMI events |
| Orchestrator waits forever "waiting for PLC tags and Nav2" | cell simulator not running (`cell:=sim`), or bt_navigator not active |
| Undock / dock does nothing | Create 3 `dock` / `undock` actions: `ros2 action list | grep dock` |
