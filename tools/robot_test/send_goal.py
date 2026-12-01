"""Send one Nav2 goal (NavigateToPose) to the real robot, print progress every 3 s, and stop it safely.

    python3 tools/robot_test/send_goal.py X Y YAW_DEG [LIMIT_S]      # map frame (room frame of room101_merged)
    python3 tools/robot_test/send_goal.py 17.80 3.30 90 120          # ROBOT_TEST_PLAN 2.1

Prints position, distance left, Nav2 recoveries and how many /cmd_vel commands reached the robot (0 moving =
the Collision Monitor is holding it). Ends the goal itself when:
  * Nav2 reports SUCCEEDED / ABORTED / CANCELED,
  * ARRIVED: the robot has stood still within 15 cm of the goal for 5 s (Nav2's 6 cm parking tolerance is
    often not met on the real robot - 2026-12-01; the final error is printed and the goal cancelled),
  * LIMIT_S (default 120 s) runs out -> the goal is cancelled and the robot stops.
Ctrl-C stops the script; then cancel any goal still running (RViz Cancel, or
`ros2 service call /navigate_to_pose/_action/cancel_goal action_msgs/srv/CancelGoal "{}"`).
Also prints the clearance from the body edge to the nearest lidar point ahead (±60°) and to the side, every
Collision Monitor change (STOP / SLOWDOWN) and, 1 s after each STOP, the lidar's stop gap (ROBOT_TEST_PLAN §3).
Run with the lab DDS profile exported (ROBOT_TEST_PLAN §0.2). Written for the first real-robot test, 2026-12-01.
"""
import math, sys, time
import rclpy
from rclpy.action import ActionClient
from nav2_msgs.action import NavigateToPose
from geometry_msgs.msg import TwistStamped
from sensor_msgs.msg import LaserScan
from nav2_msgs.msg import CollisionMonitorState
from rclpy.qos import qos_profile_sensor_data
import numpy as np

x, y, yaw = float(sys.argv[1]), float(sys.argv[2]), math.radians(float(sys.argv[3]))
limit = float(sys.argv[4]) if len(sys.argv) > 4 else 120.0
rclpy.init()
n = rclpy.create_node("test_goal_sender")
st = {"fb": None, "cmd": 0, "cmd_nonzero": 0}
def on_cmd(m):
    st["cmd"] += 1
    if abs(m.twist.linear.x) > 1e-3 or abs(m.twist.angular.z) > 1e-3:
        st["cmd_nonzero"] += 1
n.create_subscription(TwistStamped, "/cmd_vel", on_cmd, 10)

# ---- clearance from the body edge (footprint radius 0.189 m) to the nearest lidar point, ahead / to the side
BODY_R = 0.189
st["gap_ahead"] = st["gap_side"] = float("nan")
def on_scan(m):
    r = np.asarray(m.ranges, float)
    a = m.angle_min + np.arange(len(r)) * m.angle_increment
    ok = np.isfinite(r) & (r > m.range_min)
    # rplidar_link in base_link: x -0.04, rotated +90 deg (TurtleBot 4)
    bx = -0.04 + r * np.cos(a + math.pi / 2); by = r * np.sin(a + math.pi / 2)
    d = np.hypot(bx, by) - BODY_R; ang = np.degrees(np.arctan2(by, bx))
    ahead = ok & (np.abs(ang) <= 60); side = ok & (np.abs(ang) > 60) & (np.abs(ang) < 120)
    st["gap_ahead"] = float(d[ahead].min()) if ahead.any() else float("nan")
    st["gap_side"] = float(d[side].min()) if side.any() else float("nan")
n.create_subscription(LaserScan, "/scan", on_scan, qos_profile_sensor_data)

# ---- Collision Monitor state changes (STOP / SLOWDOWN / normal) and the gap 1 s after each stop
CM_NAMES = {0: "normal", 1: "STOP", 2: "SLOWDOWN", 3: "APPROACH", 4: "LIMIT"}
st["cm"], st["stop_at"], st["stops"] = None, None, []
def on_cm(m):
    key = (m.action_type, m.polygon_name)
    if key != st["cm"]:
        st["cm"] = key
        print(f"  [{time.strftime('%H:%M:%S')}] Collision Monitor: {CM_NAMES.get(m.action_type, m.action_type)}"
              f" {m.polygon_name}  (gap ahead {st['gap_ahead']*100:.0f} cm, side {st['gap_side']*100:.0f} cm)", flush=True)
        st["stop_at"] = time.time() if m.action_type == 1 else None
n.create_subscription(CollisionMonitorState, "/collision_monitor_state", on_cm, 10)
ac = ActionClient(n, NavigateToPose, "navigate_to_pose")
if not ac.wait_for_server(timeout_sec=10):
    print("navigate_to_pose server not available"); raise SystemExit(1)
g = NavigateToPose.Goal()
g.pose.header.frame_id = "map"
g.pose.header.stamp = n.get_clock().now().to_msg()
g.pose.pose.position.x, g.pose.pose.position.y = x, y
g.pose.pose.orientation.z, g.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
fut = ac.send_goal_async(g, feedback_callback=lambda f: st.__setitem__("fb", f.feedback))
rclpy.spin_until_future_complete(n, fut, timeout_sec=10)
h = fut.result()
if h is None or not h.accepted:
    print("goal REJECTED"); raise SystemExit(1)
print(time.strftime("%H:%M:%S"), f"goal accepted -> ({x:.2f}, {y:.2f}, {math.degrees(yaw):.0f} deg)", flush=True)
res_fut = h.get_result_async()
t0 = last = time.time()
ARRIVE_M, SETTLE_S = 0.15, 5.0
near_since, near_xy = None, None
while not res_fut.done():
    rclpy.spin_once(n, timeout_sec=0.1)
    if time.time() - last >= 3:
        last = time.time(); fb = st["fb"]
        if fb:
            p = fb.current_pose.pose.position
            print(f"  t={time.time()-t0:5.1f}s  at ({p.x:.2f}, {p.y:.2f})  remaining {fb.distance_remaining:.2f} m  "
                  f"recoveries {fb.number_of_recoveries}  /cmd_vel msgs {st['cmd']} (moving {st['cmd_nonzero']})  "
                  f"gap ahead {st['gap_ahead']*100:.0f} cm side {st['gap_side']*100:.0f} cm", flush=True)
    if st["stop_at"] is not None and time.time() - st["stop_at"] >= 1.0:
        st["stops"].append(st["gap_ahead"])
        print(f"  >>> STOPPED by the Collision Monitor: lidar gap body -> nearest point ahead = {st['gap_ahead']*100:.1f} cm "
              f"(tape-measure it now; pass >= 20 cm)", flush=True)
        st["stop_at"] = None
    fb = st["fb"]
    if fb is not None:
        p = fb.current_pose.pose.position
        err = math.hypot(p.x - x, p.y - y)
        if err <= ARRIVE_M:
            if near_since is None:
                near_since, near_xy = time.time(), (p.x, p.y)
            elif math.hypot(p.x - near_xy[0], p.y - near_xy[1]) > 0.02:
                near_since, near_xy = time.time(), (p.x, p.y)       # still creeping: restart the 5 s
            elif time.time() - near_since >= SETTLE_S:
                q = fb.current_pose.pose.orientation
                yaw_now = math.degrees(math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)))
                print(f"ARRIVED (within {ARRIVE_M*100:.0f} cm, stopped {SETTLE_S:.0f} s): final error {err*100:.1f} cm, "
                      f"heading {yaw_now:.0f} deg (goal {math.degrees(yaw):.0f}) after {time.time()-t0:.1f} s - "
                      "Nav2's 6 cm tolerance not met; cancelling the goal", flush=True)
                cf = h.cancel_goal_async(); rclpy.spin_until_future_complete(n, cf, timeout_sec=5); break
        else:
            near_since = None
    if time.time() - t0 > limit:
        print(f"time limit {limit:.0f} s - CANCELLING", flush=True)
        cf = h.cancel_goal_async(); rclpy.spin_until_future_complete(n, cf, timeout_sec=5); break
if st["stops"]:
    print("stop gaps measured by the lidar (cm):", ", ".join(f"{g*100:.1f}" for g in st["stops"]), flush=True)
if res_fut.done():
    codes = {4: "SUCCEEDED", 5: "CANCELED", 6: "ABORTED"}
    print(time.strftime("%H:%M:%S"), "result:", codes.get(res_fut.result().status, res_fut.result().status),
          f"after {time.time()-t0:.1f} s; /cmd_vel msgs {st['cmd']} (moving {st['cmd_nonzero']})", flush=True)
