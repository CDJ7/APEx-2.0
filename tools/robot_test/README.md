# tools/robot_test - helpers for testing on the real TurtleBot 4

Small scripts written during the first real-robot test in Room 101 (2026-12-01,
[`docs/ROBOT_TEST_PLAN.md`](../../docs/ROBOT_TEST_PLAN.md)). They run on the station laptop against the
running `robot.launch.py`. Run them in a terminal with the usual setup lines (ROBOT_TEST_PLAN §0.2):

```bash
source /opt/ros/jazzy/setup.bash && source ~/APEx-2.0/ros2_ws/install/setup.bash
export ROS_DOMAIN_ID=0 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export FASTRTPS_DEFAULT_PROFILES_FILE=~/APEx-2.0/ros2_ws/src/apex_bringup/config/fastdds_lab_laptop.xml
```

| Script | What | When |
|---|---|---|
| `hold_orchestrator.py` | Waits for the orchestrator and sends `stop` at once (FAULT `OPERATOR_STOP`), so it does not send the robot back to the dock | start it **before** `robot.launch.py` for manual Nav2 tests (§2, §3) |
| `send_goal.py X Y YAW_DEG [LIMIT_S]` | One Nav2 goal with progress every 3 s; counts `/cmd_vel` commands (0 moving = Collision Monitor holding the robot); ends at SUCCEEDED, at **ARRIVED** (still for 5 s within 15 cm - Nav2's 6 cm tolerance is often not met) or cancels at the time limit | every manual goal |
| `scan_check.py` | Live scan vs map at AMCL's pose: % of points within 5 / 10 cm of a wall and the best small correction | after a launch, after setting a pose, after a drive |
| `relocalise.py X Y [publish]` | Finds the pose (any heading) near a rough position by fitting the scan to the map, skipping positions inside walls; `publish` sends it to AMCL on `/initialpose` | AMCL lost / wrong and only the robot's rough position is known |
| `creep.py [SPEED MAX_DIST TIMEOUT]` | Drives straight ahead at a constant speed on `/cmd_vel_nav` (through the smoother and Collision Monitor) so only the stop zone can stop it; prints the lidar stop gap (tape reads ~4.6 cm more) | stop-distance tests 3.1 / 3.2 / 3.5 (Nav2 goals steer round the box) |
| `cmd_chain.py [SECONDS]` | Mean velocity each second on `/cmd_vel_nav` → `/cmd_vel_smoothed` → `/cmd_vel` → `/odom`: shows where motion is lost | robot not moving although Nav2 sends commands |
| `loc_monitor.py [SECONDS]` | Every 2 s: the shift (± 0.6 m, ± 20°) that best fits the live scan (returns > 0.7 m) to the map at AMCL's pose. A few cm is normal; a **growing** correction = AMCL drifting | during goals / jobs near unmapped objects (2026-12-02: found the 3.7 drift; with the AMCL fix ≤ 5 cm sideways) |
| `bag_loc_fit.py BAG HH:MM:SS HH:MM:SS [STEP_S] [--map MAP.yaml]` | The same per recorded scan, from a **closed** bag (`--map` = `room101_merged.yaml`, so no launch is needed) | after a run: *when* did localisation go wrong? |
| `bag_motion.py BAG HH:MM:SS HH:MM:SS` | Every 0.5 s from a closed bag: odom speed, Nav2's command, the command after the Collision Monitor, lidar gap ahead + nearest return (own posts < 0.21 m skipped). Nav2 > 0 but output 0 = monitor holding; output > 0 but odom ≈ 0 = **pushing against something** | after a stop or a contact (2026-12-02: the chair at Station 3) |

A bag that is still being recorded cannot be read - stop the recorder (Ctrl-C) and start a new one first. Times
are the laptop's local wall clock on the day of the run (as printed by `send_goal.py`).

Start probe scripts a few seconds **before** sending a goal, not at the same moment: starting 2-3 new ROS nodes
together stalled the robot's data over Wi-Fi for 1-2 s and Nav2 aborted the goal (2026-12-01, test 3.3).

Safety: these send real motion goals. A spotter stays with the robot; the time limit and Ctrl-C (then
cancel the goal) are soft stops, not an E-stop (RA-19). Nothing here writes PLC tags.

Not tested automatically (they need the robot); the logic they rely on is in the packages' tests.
