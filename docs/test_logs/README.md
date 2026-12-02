# Real-robot test logs (raw text output)

The raw terminal output of the real-robot tests in Room 101, kept as evidence behind the results in
[`ROBOT_TEST_PLAN.md`](../ROBOT_TEST_PLAN.md) §5.1 (2026-12-01) and §5.2 (2026-12-02). **The results, numbers and
conclusions are in the test plan** - read that first; these files are for checking a detail or re-reading what a
node said at a given moment.

* Copied from the station laptop's `~/apex_bags/`; terminal colour codes removed, nothing else changed.
* ROS log lines carry Unix timestamps (`[1796239420.505]`); `date -d @1796239420` turns one into the lab's local time
  (CST). Script output (`send_goal.py`, monitors) uses local wall-clock time.
* **Not here:** the bags (`~/apex_bags/test_*`, ~1.1 GB - too big for git; same folder on the laptop) and the station
  HMI database. The `tools/robot_test/bag_*.py` scripts read the bags.
* Nothing in these files writes or controls anything; no passwords or keys (checked before committing).

## 2026-12-01 (night) - first run, §5.1

| File | Time (local) | What |
|---|---|---|
| `launch.log` … `launch6.log` | 01:04-03:10 | `robot.launch.py` bring-ups during blocks 1-2 and the fixes found on the way (DDS profile, dock pose, Collision Monitor settings, no reversing) - several launches, some failed at start-up |
| `launch7.log` | 03:11-05:49 | the launch used for block 3 (3.1-3.4) and the Nav2 heartbeat resets that ended the session |
| `bag_s3.log` | 03:05-05:49 | `ros2 bag record` output for block 3 (bag `test_s3_0305`) |
| `hold7.log` | 03:11 | `hold_orchestrator.py` - stop sent |

## 2026-12-02 (day) - second run, §5.2

| File | Time (local) | What |
|---|---|---|
| `launch_1219.log` | 12:19 | first launch - hung on the lifecycle glitch (`failed to send response to /planner_server/change_state`), stopped |
| `launch_1219b.log` | 12:19-13:22 | relaunch used for all of block 3 (3.5-3.7), the goal-finishing and AMCL changes made live (`ros2 param set`), the 3.7 run-1 wedge |
| `launch_1325.log` | 13:23-13:37 | relaunch with the saved config, section 4 (APEx jobs to Stations 2, 1, 3; the chair contact at ~13:33:54) |
| `hold_1219.log` | 12:19 | `hold_orchestrator.py` - held the first launch's orchestrator only (see §0.2) |
| `rviz_1219.log` | 12:20-13:37 | RViz, started with the DDS profile |
| `hmi_1325.log` | 13:24-13:37 | station HMI (`--link ros`): orders 1-3 |
| `bag_1219.log`, `bag_1305.log`, `bag_1335.log` | 12:19-13:37 | `ros2 bag record` output (bags `test_1219`, `test_1305`, `test_1335`) |
| `t35_run1.log`, `t35_run2.log` | 12:25, 12:28 | `send_goal.py` - 3.5 person steps in front (run 2 also shows the robot spinning near the goal) |
| `tol_run1.log` … `tol_run4.log` | 12:45-12:52 | `send_goal.py` - goal-finishing tests: before the fix, critic fix, both fixes (5 goals), critic fix with 6 cm tolerance |
| `t36_run1.log` | 12:54 | `send_goal.py` - 3.6 person alongside |
| `t37_run1.log` | 12:58 | `send_goal.py` - 3.7 run 1 (wedged, aborted) |
| `t37_run2.log`, `t37_run2_fit.log` | 13:18 | 3.7 run 2 after the AMCL fix: `send_goal.py` + localisation monitor (`loc_monitor.py`) |
| `t4_fit.log` | 13:25-13:37 | localisation monitor during the section 4 jobs |
