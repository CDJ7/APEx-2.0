"""Straight creep test of the Collision Monitor's 20 cm stop (ROBOT_TEST_PLAN §3.1 / 3.2 / 3.5).

    python3 tools/robot_test/creep.py [SPEED_M_S] [MAX_DIST_M] [TIMEOUT_S]      # defaults 0.15 2.0 20

Why: a Nav2 goal plans round a box it can see, so in a wide corridor the stop zone never acts (2026-12-01,
the robot steered round the box). This drives STRAIGHT ahead with a constant command published on
/cmd_vel_nav - the same chain Nav2 uses: velocity smoother -> Collision Monitor -> /cmd_vel -> robot - so the
Collision Monitor alone has to stop it. (W A S D teleop bypasses the monitor; this does not.)

Safety limits: refuses to start if something is already within 0.60 m straight ahead; ends after MAX_DIST_M of
odometry travel, TIMEOUT_S, or 3 s after the Collision Monitor has stopped the robot; publishes zero velocity on
every exit (also Ctrl-C). Nav2 must be idle (no goal running) - the controller also publishes /cmd_vel_nav.
Spotter at the robot: this is not an E-stop.

Prints the straight-ahead gap (body front -> nearest lidar point within the stop box's 0.25 m half-width) and,
1 s after the stop, the gap to tape-measure (pass >= 0.20 m).
Calibration (2026-12-01, 3 runs): the tape read ~4.6 cm MORE than this lidar gap every time - the real bumper
front is ~4.6 cm behind the 0.189 m footprint edge used here. The tape decides; lidar gaps are conservative.
"""
import math, sys, time
import numpy as np
import rclpy
from rclpy.qos import qos_profile_sensor_data
from geometry_msgs.msg import TwistStamped
from nav_msgs.msg import Odometry
from sensor_msgs.msg import LaserScan
from nav2_msgs.msg import CollisionMonitorState

speed = float(sys.argv[1]) if len(sys.argv) > 1 else 0.15
max_dist = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
timeout = float(sys.argv[3]) if len(sys.argv) > 3 else 20.0
assert 0.0 < speed <= 0.25 and 0.0 < max_dist <= 3.0, "speed (0, 0.25] m/s, distance (0, 3] m"
FRONT, HALF_W = 0.189, 0.25            # footprint front edge; stop box half-width (nav2_room101.yaml)

rclpy.init()
n = rclpy.create_node("creep_test")
pub = n.create_publisher(TwistStamped, "/cmd_vel_nav", 10)
st = {"gap": None, "odom": None, "start": None, "cm": 0, "cm_name": "", "stop_t": None, "v": 0.0, "out": None}


def on_scan(m):
    r = np.asarray(m.ranges, float)
    a = m.angle_min + np.arange(len(r)) * m.angle_increment
    ok = np.isfinite(r) & (r > m.range_min)
    bx = -0.04 + r * np.cos(a + math.pi / 2); by = r * np.sin(a + math.pi / 2)   # rplidar_link -> base_link
    sel = ok & (bx > 0) & (np.abs(by) <= HALF_W)
    st["gap"] = float((bx[sel] - FRONT).min()) if sel.any() else float("inf")


def on_odom(m):
    p = m.pose.pose.position
    st["odom"] = (p.x, p.y); st["v"] = m.twist.twist.linear.x
    if st["start"] is None:
        st["start"] = (p.x, p.y)


def on_cm(m):
    if m.action_type != st["cm"]:
        names = {0: "normal", 1: "STOP", 2: "SLOWDOWN", 3: "APPROACH", 4: "LIMIT"}
        print(f"  [{time.strftime('%H:%M:%S')}] Collision Monitor: {names.get(m.action_type, m.action_type)} "
              f"{m.polygon_name}  (gap ahead {st['gap']*100:.1f} cm)", flush=True)
        st["stop_t"] = time.time() if m.action_type == 1 else None
    st["cm"] = m.action_type


def on_out(m):
    st["out"] = m.twist.linear.x


n.create_subscription(LaserScan, "/scan", on_scan, qos_profile_sensor_data)
n.create_subscription(Odometry, "/odom", on_odom, qos_profile_sensor_data)
n.create_subscription(CollisionMonitorState, "/collision_monitor_state", on_cm, 10)
n.create_subscription(TwistStamped, "/cmd_vel", on_out, 10)


def send(v):
    msg = TwistStamped(); msg.header.stamp = n.get_clock().now().to_msg(); msg.header.frame_id = "base_link"
    msg.twist.linear.x = v
    pub.publish(msg)


def stop_robot():
    for _ in range(10):
        send(0.0); rclpy.spin_once(n, timeout_sec=0.05)


t_wait = time.time() + 5
while (st["gap"] is None or st["odom"] is None) and time.time() < t_wait:
    rclpy.spin_once(n, timeout_sec=0.1)
if st["gap"] is None or st["odom"] is None:
    print("no /scan or /odom - not starting"); raise SystemExit(1)
if st["gap"] < 0.60:
    print(f"something is already {st['gap']*100:.0f} cm straight ahead (< 60 cm) - not starting"); raise SystemExit(1)
st["start"] = st["odom"]
print(time.strftime("%H:%M:%S"), f"creeping straight at {speed:.2f} m/s (max {max_dist:.1f} m / {timeout:.0f} s); "
      f"straight-ahead gap {st['gap']*100:.0f} cm", flush=True)
t0 = last = time.time(); reason = "?"; stop_gap = None
try:
    while True:
        send(speed)
        rclpy.spin_once(n, timeout_sec=0.05)
        dist = math.hypot(st["odom"][0] - st["start"][0], st["odom"][1] - st["start"][1])
        if time.time() - last >= 1.0:
            last = time.time()
            print(f"  t={time.time()-t0:4.1f}s  travelled {dist:.2f} m  speed {st['v']:+.2f} m/s  "
                  f"out /cmd_vel {st['out'] if st['out'] is not None else float('nan'):+.2f}  "
                  f"gap ahead {st['gap']*100:.1f} cm", flush=True)
        if st["stop_t"] is not None and stop_gap is None and time.time() - st["stop_t"] >= 1.0:
            stop_gap = st["gap"]
            print(f"  >>> STOPPED by the Collision Monitor - lidar gap body front -> obstacle = {stop_gap*100:.1f} cm "
                  f"(tape-measure now; pass >= 20 cm)", flush=True)
        if st["stop_t"] is not None and time.time() - st["stop_t"] >= 3.0:
            reason = "Collision Monitor stop held 3 s"; break
        if dist >= max_dist:
            reason = f"distance limit {max_dist:.1f} m reached - NO STOP"; break
        if time.time() - t0 >= timeout:
            reason = f"time limit {timeout:.0f} s - NO STOP"; break
except KeyboardInterrupt:
    reason = "Ctrl-C"
finally:
    stop_robot()
dist = math.hypot(st["odom"][0] - st["start"][0], st["odom"][1] - st["start"][1])
print(time.strftime("%H:%M:%S"), f"ended: {reason}; travelled {dist:.2f} m; final straight-ahead gap "
      f"{st['gap']*100:.1f} cm" + (f"; stop gap {stop_gap*100:.1f} cm -> {'PASS' if stop_gap >= 0.20 else 'FAIL'} (>= 20 cm)"
                                   if stop_gap is not None else ""), flush=True)
