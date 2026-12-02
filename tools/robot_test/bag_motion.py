"""Speeds, commands and the nearest lidar return around a moment of interest, from a CLOSED bag (§5.2: the chair).

    python3 tools/robot_test/bag_motion.py BAG HH:MM:SS HH:MM:SS        # local wall-clock times; one line per 0.5 s

Per line: odometry speed (what the wheels did), /cmd_vel_nav (what Nav2 asked), /cmd_vel (what reached the robot after
smoother + Collision Monitor), the lidar gap straight ahead (body front, 0.25 m half-width) and the nearest return.
Reading it: Nav2 > 0 but output 0 = Collision Monitor holding the robot; output > 0 but odom ~0 = robot pushing
against something (contact). Lidar returns nearer than 0.21 m are the robot's own posts and are skipped. The
TurtleBot 4 lidar frame is turned +90 deg against base_link (handled here). Written 2026-12-02.
"""
import sys, math, time, datetime, numpy as np, rosbag2_py
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import LaserScan
from nav_msgs.msg import Odometry
from geometry_msgs.msg import TwistStamped


def wall_clock(hms: str) -> float:
    return datetime.datetime.combine(datetime.date.today(), datetime.time.fromisoformat(hms)).timestamp()


bag, t0, t1 = sys.argv[1], wall_clock(sys.argv[2]), wall_clock(sys.argv[3])
r = rosbag2_py.SequentialReader(); r.open(rosbag2_py.StorageOptions(uri=bag, storage_id="mcap"), rosbag2_py.ConverterOptions("cdr","cdr"))
r.set_filter(rosbag2_py.StorageFilter(topics=["/scan","/odom","/cmd_vel","/cmd_vel_nav"]))
last = {"odom": None, "cmd": None, "nav": None}; nxt = 0
while r.has_next():
    tp, data, ts = r.read_next(); ts *= 1e-9
    if ts < t0 or ts > t1: continue
    if tp == "/odom": last["odom"] = deserialize_message(data, Odometry).twist.twist
    elif tp == "/cmd_vel": last["cmd"] = deserialize_message(data, TwistStamped).twist
    elif tp == "/cmd_vel_nav": last["nav"] = deserialize_message(data, TwistStamped).twist
    elif tp == "/scan" and ts >= nxt:
        nxt = ts + 0.5; s = deserialize_message(data, LaserScan)
        a = s.angle_min + np.arange(len(s.ranges))*s.angle_increment; rr = np.array(s.ranges); ok = np.isfinite(rr) & (rr > 0.21)
        # rplidar_link is rotated +90 deg vs base_link on the TurtleBot 4: base angle = a + pi/2
        b = a[ok] + math.pi/2; x = rr[ok]*np.cos(b); y = rr[ok]*np.sin(b)
        front = (x > 0) & (np.abs(y) < 0.25); fr = x[front].min() - 0.189 if front.any() else 9
        rad = np.hypot(x, y).min() - 0.189; ang = math.degrees(math.atan2(y[np.hypot(x,y).argmin()], x[np.hypot(x,y).argmin()]))
        o, c, nv = last["odom"], last["cmd"], last["nav"]
        print(time.strftime("%H:%M:%S", time.localtime(ts)) + f".{int((ts%1)*10)}",
              f"odom v {o.linear.x:+.2f} w {o.angular.z:+.2f}" if o else "", f"| nav v {nv.linear.x:+.2f} w {nv.angular.z:+.2f}" if nv else "",
              f"| out v {c.linear.x:+.2f} w {c.angular.z:+.2f}" if c else "", f"| ahead {100*fr:4.0f} cm | nearest {100*rad:4.0f} cm at {ang:+4.0f} deg", flush=True)
