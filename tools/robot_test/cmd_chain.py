"""Follow a velocity command through the chain, once a second, to see where motion gets lost.

    python3 tools/robot_test/cmd_chain.py [SECONDS]

controller (/cmd_vel_nav) -> velocity smoother (/cmd_vel_smoothed) -> Collision Monitor (/cmd_vel) -> robot,
and what the robot really does (/odom twist). Each column: mean linear x (m/s) / mean angular z (rad/s) over
the last second, or "-" if nothing arrived. Written 2026-12-01 when the robot would not turn round in tight
spots although Nav2 kept "sending" commands.
"""
import sys, time
from collections import defaultdict
import rclpy
from rclpy.qos import qos_profile_sensor_data
from geometry_msgs.msg import TwistStamped
from nav_msgs.msg import Odometry

dur = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
rclpy.init()
n = rclpy.create_node("cmd_chain_probe")
buf = defaultdict(list)
for topic in ("/cmd_vel_nav", "/cmd_vel_smoothed", "/cmd_vel"):
    n.create_subscription(TwistStamped, topic, lambda m, t=topic: buf[t].append((m.twist.linear.x, m.twist.angular.z)), 10)
n.create_subscription(Odometry, "/odom", lambda m: buf["/odom"].append((m.twist.twist.linear.x, m.twist.twist.angular.z)),
                      qos_profile_sensor_data)
cols = ("/cmd_vel_nav", "/cmd_vel_smoothed", "/cmd_vel", "/odom")
print("  time   " + "  ".join(f"{c:>22s}" for c in cols), flush=True)
end = time.time() + dur
nxt = time.time() + 1
while time.time() < end:
    rclpy.spin_once(n, timeout_sec=0.05)
    if time.time() >= nxt:
        nxt += 1
        row = []
        for c in cols:
            v = buf.pop(c, [])
            if v:
                vx = sum(a for a, _ in v) / len(v); wz = sum(b for _, b in v) / len(v)
                row.append(f"{vx:+.3f} / {wz:+.3f} ({len(v):2d})")
            else:
                row.append(f"{'-':>22s}")
        print(time.strftime("%H:%M:%S ") + "  ".join(f"{r:>22s}" for r in row), flush=True)
